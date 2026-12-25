package app.homephotos

import android.app.ActivityManager
import android.app.ApplicationExitInfo
import android.content.Context
import android.os.Build
import android.os.Handler
import android.os.Looper
import android.os.SystemClock
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts.CreateDocument
import androidx.annotation.RequiresApi
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.navigationBarsPadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.material3.Button
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.produceState
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.unit.dp
import androidx.core.content.edit
import app.homephotos.core.Journal
import java.io.IOException
import java.time.Instant
import java.time.LocalDate
import java.time.temporal.ChronoUnit
import java.util.concurrent.atomic.AtomicBoolean
import kotlin.concurrent.thread
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext

/** Writes down what ended the app and lets the system go on with it. */
fun Journal.keepCrashes() {
    val usual = Thread.getDefaultUncaughtExceptionHandler()
    Thread.setDefaultUncaughtExceptionHandler { t, e ->
        add("The app crashed\n${Journal.describe(e)}")
        usual?.uncaughtException(t, e)
    }
}

/** The system remembers why it closed the app, even when the app could not write anything itself. */
fun Journal.addExits(context: Context) {
    if (Build.VERSION.SDK_INT < Build.VERSION_CODES.R) return
    val prefs = context.getSharedPreferences("exits", Context.MODE_PRIVATE)
    val seen = prefs.getLong("seen", 0)
    val new = context.getSystemService(ActivityManager::class.java).getHistoricalProcessExitReasons(null, 0, 0).filter { it.timestamp > seen }
    new.sortedBy { it.timestamp }.forEach { e ->
        val why = when (e.reason) {
            ApplicationExitInfo.REASON_ANR -> "it did not respond"
            ApplicationExitInfo.REASON_CRASH_NATIVE -> "a crash in a system library"
            ApplicationExitInfo.REASON_LOW_MEMORY -> "the phone ran out of memory"
            ApplicationExitInfo.REASON_EXCESSIVE_RESOURCE_USAGE -> "it used too much of the phone"
            else -> return@forEach      // closed by the user, updated, or a crash that is written down already
        }
        add("The system closed the app at ${Instant.ofEpochMilli(e.timestamp).truncatedTo(ChronoUnit.SECONDS)}: $why${mainThread(e)}")
    }
    new.maxOfOrNull { it.timestamp }?.let { prefs.edit { putLong("seen", it) } }
}

/** Only places in the code are taken from the long report of the system. */
@RequiresApi(Build.VERSION_CODES.R)
private fun mainThread(e: ApplicationExitInfo): String = try {
    if (e.reason != ApplicationExitInfo.REASON_ANR) "" else e.traceInputStream?.bufferedReader()?.useLines { lines ->
        lines.dropWhile { !it.startsWith("\"main\"") }.drop(1).takeWhile { it.isNotBlank() }.map { it.trim() }
            .filter { it.startsWith("at ") }.take(25).joinToString("") { "\n    $it" }
    }.orEmpty()
} catch (_: IOException) {
    ""
}

/** Notices when the screen stops moving, which the system reports only after the user gives up. Works while the app is on the screen. */
class Watch(private val journal: Journal) {
    private var running: Thread? = null

    fun start() {
        if (running != null) return
        val main = Handler(Looper.getMainLooper())
        running = thread(name = "watch", isDaemon = true) {
            try {
                while (true) {
                    val asked = SystemClock.uptimeMillis()
                    val answered = AtomicBoolean()
                    main.post { answered.set(true) }
                    Thread.sleep(STUCK)
                    if (answered.get()) continue
                    val where = Looper.getMainLooper().thread.stackTrace.take(25).joinToString("") { "\n    at $it" }
                    while (!answered.get()) Thread.sleep(200)
                    journal.add("The screen was stuck for ${(SystemClock.uptimeMillis() - asked) / 1000} s$where")
                }
            } catch (_: InterruptedException) {
                // the app left the screen
            }
        }
    }

    fun stop() {
        running?.interrupt()
        running = null
    }

    private companion object {
        const val STUCK = 3000L
    }
}

fun aboutPhone(context: Context) = "${context.getString(R.string.app_name)} " +
    "${context.packageManager.getPackageInfo(context.packageName, 0).versionName}, Android ${Build.VERSION.RELEASE}, ${Build.MANUFACTURER} ${Build.MODEL}"

fun notesName() = "home-photos-log-${LocalDate.now()}.txt"

@Composable
fun NotesButton(model: Model) = TextButton({ model.pages += Page.Notes }) { Text(stringResource(R.string.notes)) }

@Composable
fun NotesScreen(model: Model) = Column(Modifier.navigationBarsPadding()) {
    val context = LocalContext.current
    var cleared by remember { mutableIntStateOf(0) }
    val lines by produceState<List<String>?>(null, cleared) {
        value = withContext(Dispatchers.IO) { model.home.journal.text().entries() }
    }
    val save = rememberLauncherForActivityResult(CreateDocument("text/plain")) { uri -> uri?.let { model.saveNotes(it) } }
    Header(stringResource(R.string.notes), model::back) {
        if (!lines.isNullOrEmpty()) TextButton({ model.home.journal.clear(); cleared++ }) { Text(stringResource(R.string.clear)) }
    }
    LazyColumn(Modifier.weight(1f).padding(horizontal = 16.dp), verticalArrangement = Arrangement.spacedBy(10.dp)) {
        item { Text(stringResource(R.string.notes_text), color = MaterialTheme.colorScheme.onSurfaceVariant) }
        if (lines?.isEmpty() == true) item { Text(stringResource(R.string.notes_empty), Modifier.padding(top = 16.dp)) }
        items(lines.orEmpty()) { Text(it, style = MaterialTheme.typography.bodySmall) }
    }
    if (!lines.isNullOrEmpty()) Row(Modifier.fillMaxWidth().padding(16.dp), Arrangement.spacedBy(12.dp)) {
        OutlinedButton({ save.launch(notesName()) }, Modifier.weight(1f)) { Text(stringResource(R.string.notes_save)) }
        Button({ model.shareNotes { context.startActivity(it) } }, Modifier.weight(1f)) { Text(stringResource(R.string.send)) }
    }
}

/** From the newest; a crash has more lines and they stay together. */
private fun String.entries(): List<String> = lines().filter { it.isNotBlank() }.fold(mutableListOf<String>()) { all, l ->
    all.apply { if (l[0].isDigit() || isEmpty()) add(l) else this[lastIndex] += "\n$l" }
}.asReversed()
