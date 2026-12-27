package app.homephotos

import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.PendingIntent
import android.appwidget.AppWidgetManager
import android.appwidget.AppWidgetProvider
import android.content.ComponentName
import android.content.Context
import android.content.Intent
import android.graphics.Bitmap
import android.graphics.BitmapFactory
import android.view.View
import android.widget.RemoteViews
import androidx.core.app.NotificationCompat
import androidx.work.CoroutineWorker
import androidx.work.ExistingPeriodicWorkPolicy
import androidx.work.ExistingWorkPolicy
import androidx.work.OneTimeWorkRequestBuilder
import androidx.work.PeriodicWorkRequestBuilder
import androidx.work.WorkManager
import androidx.work.WorkerParameters
import app.homephotos.core.Item
import java.io.File
import java.io.IOException
import java.time.Duration
import java.time.LocalDate
import java.time.LocalTime
import java.time.ZonedDateTime
import java.time.format.DateTimeFormatter
import java.time.format.FormatStyle
import java.util.concurrent.TimeUnit
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.delay
import kotlinx.coroutines.withContext

/**
 * Photos from earlier years for the widget and the morning notification. Pictures for today and tomorrow are kept in the phone, so that they
 * are there also away from home. At most a few are read from the device in a day, one after another.
 */
class Memories(private val context: Context) {
    private val home = context.home
    private val dir = context.noBackupFilesDir.resolve(DIR)

    class Memory(val item: Item, val day: LocalDate, val file: File)

    /** What is ready to be shown on that day. */
    fun ready(day: LocalDate): List<Memory> = picks(day).filter { it.file.exists() }

    fun any(day: LocalDate) = picks(day).isNotEmpty()
    fun count(day: LocalDate) = home.link.value?.library?.memories(day)?.size ?: 0

    private fun picks(day: LocalDate): List<Memory> = home.link.value?.library?.picks(day, MOST).orEmpty()
        .map { Memory(it, it.date!!, dir.resolve("${it.id}.${it.version}.jpg")) }

    suspend fun prepare(today: LocalDate, stopped: () -> Boolean) {
        val wanted = listOf(today, today.plusDays(1)).flatMap(::picks)
        dir.listFiles()?.filter { f -> wanted.none { it.file == f } }?.forEach(File::delete)
        val link = home.link.value ?: return
        dir.mkdirs()
        for (m in wanted) {
            if (m.file.exists()) continue
            if (stopped() || home.isBusy || home.halted) return
            try {
                val whole = picture(home.context, link.device, m.item, SIDE, SIDE)
                val part = dir.resolve("part")
                part.outputStream().use { whole.compress(Bitmap.CompressFormat.JPEG, 88, it) }
                part.renameTo(m.file)
            } catch (_: IOException) {
                return      // away from home, or the device needs a rest; it is tried again next time
            }
            delay(PAUSE)
        }
    }

    companion object {
        const val DIR = "memories"
        private const val MOST = 4
        private const val SIDE = 900
        private const val PAUSE = 1000L

        /** "Before three years", with the date. */
        fun title(c: Context, day: LocalDate, today: LocalDate): String {
            val years = today.year - day.year
            val date = day.format(DateTimeFormatter.ofLocalizedDate(FormatStyle.MEDIUM).withLocale(c.resources.configuration.locales[0]))
            return if (years < 1) date else c.resources.getQuantityString(R.plurals.years_ago, years, years) + " · " + date
        }

        fun open(c: Context): PendingIntent = PendingIntent.getActivity(c, 1, Intent(c, MainActivity::class.java).putExtra("tab", "memories"),
            PendingIntent.FLAG_IMMUTABLE or PendingIntent.FLAG_UPDATE_CURRENT)
    }
}

/** A photo from earlier years on the home screen. Another one comes every three hours. */
class MemoriesWidget : AppWidgetProvider() {
    override fun onUpdate(context: Context, manager: AppWidgetManager, ids: IntArray) = MemoriesWorker.refresh(context)

    companion object {
        fun ids(c: Context): IntArray = AppWidgetManager.getInstance(c).getAppWidgetIds(ComponentName(c, MemoriesWidget::class.java))

        /** With nothing to show, [later] says that there is something, only not in the phone yet. */
        fun draw(c: Context, memory: Memories.Memory?, today: LocalDate, later: Boolean = false) {
            val views = RemoteViews(c.packageName, R.layout.memories)
            val picture = memory?.let { BitmapFactory.decodeFile(it.file.path) }
            views.setOnClickPendingIntent(android.R.id.background, Memories.open(c))
            views.setViewVisibility(R.id.memory_empty, if (picture == null) View.VISIBLE else View.GONE)
            views.setViewVisibility(R.id.memory_text, if (picture == null) View.GONE else View.VISIBLE)
            views.setImageViewBitmap(R.id.memory_photo, picture)
            if (picture != null) views.setTextViewText(R.id.memory_text, Memories.title(c, memory.day, today))
            else views.setTextViewText(R.id.memory_empty, c.getString(if (later) R.string.widget_later else R.string.widget_empty))
            AppWidgetManager.getInstance(c).updateAppWidget(ids(c), views)
        }
    }
}

/** Changes the photo in the widget, and in the morning tells what happened on this day. */
class MemoriesWorker(context: Context, params: WorkerParameters) : CoroutineWorker(context, params) {
    override suspend fun doWork(): Result = withContext(Dispatchers.IO) {
        val c = applicationContext
        val memories = Memories(c)
        val today = LocalDate.now()
        val placed = MemoriesWidget.ids(c).isNotEmpty()
        val morning = MORNING in tags && c.home.morning
        if (!placed && !c.home.morning) {
            WorkManager.getInstance(c).cancelUniqueWork("memories")
            return@withContext Result.success()
        }
        fun show() = memories.ready(today).let { ready ->
            if (placed) MemoriesWidget.draw(c, ready.getOrNull(LocalTime.now().hour / HOURS % maxOf(1, ready.size)), today, memories.any(today))
            ready
        }
        show()      // what is here already goes first, the device may be slow or far
        memories.prepare(today) { isStopped }
        val ready = show()
        if (morning) {
            morning(c)      // the next one
            ready.firstOrNull { it.day.year < today.year }?.let { tell(c, it, memories.count(today), today) }
        }
        Result.success()
    }

    private fun tell(c: Context, m: Memories.Memory, count: Int, today: LocalDate) {
        if (count == 0) return
        val picture = BitmapFactory.decodeFile(m.file.path)
        val manager = c.getSystemService(NotificationManager::class.java)
        manager.createNotificationChannel(NotificationChannel("memories", c.getString(R.string.memories), NotificationManager.IMPORTANCE_LOW))
        manager.notify(NOTICE, NotificationCompat.Builder(c, "memories").setSmallIcon(R.drawable.ic_memories).setContentTitle(Memories.title(c, m.day, today))
            .setContentText(c.resources.getQuantityString(R.plurals.memories_count, count, count)).setLargeIcon(picture)
            .setStyle(NotificationCompat.BigPictureStyle().bigPicture(picture).bigLargeIcon(null as Bitmap?))
            .setContentIntent(Memories.open(c)).setAutoCancel(true).setVisibility(NotificationCompat.VISIBILITY_PRIVATE).build())
    }

    companion object {
        const val MORNING = "morning"
        const val NOTICE = 3
        private const val HOURS = 3
        private val AT = LocalTime.of(8, 0)

        /** Right away and then every three hours. */
        fun refresh(c: Context) {
            val wm = WorkManager.getInstance(c)
            wm.enqueueUniqueWork("memories-now", ExistingWorkPolicy.REPLACE, OneTimeWorkRequestBuilder<MemoriesWorker>().build())
            wm.enqueueUniquePeriodicWork("memories", ExistingPeriodicWorkPolicy.KEEP,
                PeriodicWorkRequestBuilder<MemoriesWorker>(HOURS.toLong(), TimeUnit.HOURS).setInitialDelay(HOURS.toLong(), TimeUnit.HOURS).build())
        }

        /** Plans the next morning, or takes it back when the user does not want it. */
        fun morning(c: Context) {
            val wm = WorkManager.getInstance(c)
            if (!c.home.morning) {
                wm.cancelUniqueWork(MORNING)
                return
            }
            wm.enqueueUniqueWork(MORNING, ExistingWorkPolicy.APPEND_OR_REPLACE, OneTimeWorkRequestBuilder<MemoriesWorker>().addTag(MORNING)
                .setInitialDelay(untilMorning(ZonedDateTime.now()).toMillis(), TimeUnit.MILLISECONDS).build())
        }

        fun untilMorning(now: ZonedDateTime): Duration {
            val today = now.with(AT)
            return Duration.between(now, if (today > now) today else now.toLocalDate().plusDays(1).atTime(AT).atZone(now.zone))
        }
    }
}
