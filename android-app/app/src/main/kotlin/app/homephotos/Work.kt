package app.homephotos

import android.app.Notification
import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.PendingIntent
import android.content.Context
import android.content.Intent
import android.content.pm.ServiceInfo
import androidx.core.app.NotificationCompat
import androidx.work.BackoffPolicy
import androidx.work.Constraints
import androidx.work.CoroutineWorker
import androidx.work.ExistingPeriodicWorkPolicy
import androidx.work.ExistingWorkPolicy
import androidx.work.ForegroundInfo
import androidx.work.NetworkType
import androidx.work.OneTimeWorkRequestBuilder
import androidx.work.PeriodicWorkRequestBuilder
import androidx.work.WorkManager
import androidx.work.WorkerParameters
import androidx.work.workDataOf
import app.homephotos.core.End
import app.homephotos.core.State
import java.util.concurrent.TimeUnit
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.coroutineScope
import kotlinx.coroutines.delay
import kotlinx.coroutines.flow.distinctUntilChangedBy
import kotlinx.coroutines.flow.filter
import kotlinx.coroutines.flow.mapNotNull
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext

/**
 * Automatic backup: soon after a new photo appears and once an hour as a safety net. The system stops long work after a while;
 * the next run goes on from the last part the device has.
 */
class BackupWorker(context: Context, params: WorkerParameters) : CoroutineWorker(context, params) {
    override suspend fun getForegroundInfo() = info(null)

    override suspend fun doWork(): Result {
        val home = applicationContext.home
        val again = tags.contains(AGAIN)
        if (again && home.owed == 0) return Result.success()
        val chosen = tags.contains(CHOSEN) || again && home.owed == Home.OWED_CHOSEN
        if (home.link.value == null || !(home.decided || chosen)) return Result.success()
        if (tags.contains(NEW_PHOTO)) watch(applicationContext)     // a trigger works once
        if (home.paused && !chosen) return Result.success()
        if (again && !withContext(Dispatchers.IO) { home.mayGo() }) return later(home)     // quietly, without a notification of work
        try {
            setForeground(info(null))
        } catch (_: IllegalStateException) {
            // Not allowed from the background without the battery exception; the run is then just shorter.
        }
        val end = coroutineScope {
            val show = launch {
                home.backup.filter { it.running }.mapNotNull { it.progress }.distinctUntilChangedBy { it.done }.collect { p ->
                    val n = p.file?.name ?: return@collect
                    manager().notify(RUNNING, info(applicationContext.getString(R.string.sending, p.done + 1, p.total, n)).notification)
                }
            }
            val end = withContext(Dispatchers.IO) {
                while (chosen && home.isBusy && !isStopped) delay(3000)     // its turn comes after the running backup
                val first = home.backUp(chosen = chosen, stop = ::isStopped)
                if (first == End.UNREACHABLE && home.findAgain()) home.backUp(chosen = chosen, stop = ::isStopped) else first
            }
            show.cancel()
            end
        }
        if (end != null || home.watched.value != null) report(home)
        return later(home)
    }

    /** What the device did not take goes once more when Studio says that it is well. Without Studio it waits for the user. */
    private fun later(home: Home): Result {
        val n = inputData.getInt(TRY, 0)
        if (home.owed != 0 && home.studio.value != null && n < if (home.watched.value != null) 50 else 4)
            again(applicationContext, n + 1, if (tags.contains(AGAIN)) ExistingWorkPolicy.APPEND_OR_REPLACE else ExistingWorkPolicy.KEEP)
        return Result.success()
    }

    private fun manager() = applicationContext.getSystemService(NotificationManager::class.java)

    private fun info(text: String?): ForegroundInfo {
        val n = notification(applicationContext, "running", NotificationManager.IMPORTANCE_LOW, R.string.channel_running,
            applicationContext.getString(R.string.backing_up), text).setOngoing(true).setOnlyAlertOnce(true).build()
        return ForegroundInfo(RUNNING, n, ServiceInfo.FOREGROUND_SERVICE_TYPE_DATA_SYNC)
    }

    /** Being away from home is normal and stays quiet; anything that would leave photos unprotected does not. */
    private fun report(home: Home) {
        val c = applicationContext
        val failed = withFailures(home)
        val status = home.backup.value
        val days = (System.currentTimeMillis() / 1000 - status.checked) / 86400
        val text = when {
            home.watched.value != null -> c.getString(home.watched.value!!.text)
            status.trouble == Trouble.HALTED -> c.getString(R.string.trouble_halted)
            status.trouble == Trouble.NO_STORAGE -> c.getString(R.string.trouble_storage)
            status.trouble == Trouble.NO_ACCESS -> c.getString(R.string.trouble_access)
            status.trouble == Trouble.DIFFERENT_DEVICE -> c.getString(R.string.trouble_different)
            status.trouble == Trouble.REJECTED -> c.getString(R.string.trouble_rejected)
            failed > 0 -> c.resources.getQuantityString(R.plurals.failed_files, failed, failed)
            status.checked > 0 && days >= 7 -> c.resources.getQuantityString(R.plurals.no_backup_days, days.toInt(), days.toInt())
            else -> null
        }
        if (text == null) return manager().cancel(PROBLEM)
        manager().notify(PROBLEM, notification(c, "problem", NotificationManager.IMPORTANCE_DEFAULT, R.string.channel_problem,
            c.getString(R.string.backup_problem), text).setOnlyAlertOnce(true).setAutoCancel(true).build())
    }

    private fun withFailures(home: Home) = home.link.value?.backup?.counts()?.get(State.FAILED) ?: 0

    companion object {
        private const val RUNNING = 1
        private const val PROBLEM = 2
        private const val NEW_PHOTO = "new-photo"
        private const val CHOSEN = "chosen"
        private const val AGAIN = "again"
        private const val TRY = "try"

        private fun notification(c: Context, channel: String, importance: Int, name: Int, title: String, text: String?): NotificationCompat.Builder {
            c.getSystemService(NotificationManager::class.java)
                .createNotificationChannel(NotificationChannel(channel, c.getString(name), importance))
            val open = PendingIntent.getActivity(c, 0, Intent(c, MainActivity::class.java).putExtra("tab", "backup"),
                PendingIntent.FLAG_IMMUTABLE or PendingIntent.FLAG_UPDATE_CURRENT)
            return NotificationCompat.Builder(c, channel).setSmallIcon(R.drawable.ic_backup).setContentTitle(title)
                .setContentText(text).setStyle(NotificationCompat.BigTextStyle().bigText(text)).setContentIntent(open)
                .setCategory(Notification.CATEGORY_PROGRESS)
        }

        private fun network(c: Context) = if (c.home.mobileData) NetworkType.CONNECTED else NetworkType.UNMETERED

        /** Brings the planned work in line with the settings. */
        fun schedule(c: Context) {
            val wm = WorkManager.getInstance(c)
            if (!c.home.auto || c.home.link.value == null) {
                wm.cancelUniqueWork("hourly")
                wm.cancelUniqueWork("watch")
                return
            }
            wm.enqueueUniquePeriodicWork("hourly", ExistingPeriodicWorkPolicy.UPDATE,
                PeriodicWorkRequestBuilder<BackupWorker>(1, TimeUnit.HOURS)
                    .setConstraints(Constraints.Builder().setRequiredNetworkType(network(c)).setRequiresBatteryNotLow(true).build()).build())
            watch(c, ExistingWorkPolicy.REPLACE)
        }

        private fun watch(c: Context, policy: ExistingWorkPolicy = ExistingWorkPolicy.APPEND_OR_REPLACE) {
            val on = Constraints.Builder().setRequiredNetworkType(network(c))
                .setTriggerContentUpdateDelay(20, TimeUnit.SECONDS).setTriggerContentMaxDelay(5, TimeUnit.MINUTES)
            Phone.COLLECTIONS.forEach { on.addContentUriTrigger(it, true) }
            WorkManager.getInstance(c).enqueueUniqueWork("watch", policy,
                OneTimeWorkRequestBuilder<BackupWorker>().addTag(NEW_PHOTO).setConstraints(on.build())
                    .setBackoffCriteria(BackoffPolicy.EXPONENTIAL, 1, TimeUnit.MINUTES).build())
        }

        /** The button: any network will do, the user is asking for it right now. */
        fun now(c: Context) {
            c.home.resume()
            WorkManager.getInstance(c).enqueueUniqueWork("now", ExistingWorkPolicy.KEEP, OneTimeWorkRequestBuilder<BackupWorker>().build())
        }

        /** Asks Studio after a while, less and less often, and sends what is owed when the device is well. Right away with [n] = 0. */
        fun again(c: Context, n: Int, policy: ExistingWorkPolicy = ExistingWorkPolicy.REPLACE) {
            val minutes = if (n == 0) 0L else minOf(3L * n, 30)
            WorkManager.getInstance(c).enqueueUniqueWork(AGAIN, policy, OneTimeWorkRequestBuilder<BackupWorker>().addTag(AGAIN)
                .setInputData(workDataOf(TRY to n)).setInitialDelay(minutes, TimeUnit.MINUTES)
                .setConstraints(Constraints.Builder().setRequiredNetworkType(network(c)).build()).build())
        }

        /** Sends what the user picked by hand, through the same queue. */
        fun chosen(c: Context) {
            c.home.resume(stayPaused = true)
            WorkManager.getInstance(c).enqueueUniqueWork("chosen", ExistingWorkPolicy.APPEND_OR_REPLACE,
                OneTimeWorkRequestBuilder<BackupWorker>().addTag(CHOSEN).build())
        }
    }
}
