package app.homephotos

import android.content.ActivityNotFoundException
import android.content.Context
import android.content.Intent
import android.net.Uri
import android.os.Environment
import android.text.format.Formatter
import android.widget.Toast
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.FilledTonalButton
import androidx.compose.material3.Icon
import androidx.compose.material3.LinearProgressIndicator
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.DisposableEffect
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.platform.LocalView
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.unit.dp
import androidx.core.net.toUri
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import app.homephotos.core.Item
import app.homephotos.core.Journal
import app.homephotos.core.Stopped
import app.homephotos.core.isLog
import java.io.IOException
import java.io.OutputStream
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.Job
import kotlinx.coroutines.currentCoroutineContext
import kotlinx.coroutines.delay
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.isActive
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext

private const val GALLERY = "com.sec.android.gallery3d"
private const val SPARE = 300_000_000L       // room that is left in the phone

private val Item.file get() = name.substringAfterLast('/').substringAfterLast('\\')

/** Was this video shot in Log? One on the device is asked about only when the user stays at it, and only once. */
@Composable
fun shotInLog(model: Model, item: Item): Boolean {
    var log by remember(item.id) { mutableStateOf(false) }
    LaunchedEffect(item.id) {
        if (!item.video) return@LaunchedEffect
        val local = item.local
        val logs = model.home.link.value?.logs
        if (local == null) {
            if (logs == null) return@LaunchedEffect
            if (withContext(Dispatchers.IO) { logs.unknown(item.id) }) {
                delay(700)
                if (model.home.isBusy) return@LaunchedEffect
            }
        }
        log = withContext(Dispatchers.IO) {
            try {
                if (local != null) local.file.isLog() else logs!!.check(item.id)
            } catch (_: IOException) {
                false       // asked again the next time
            }
        }
    }
    return log
}

@Composable
fun LogButton(onClick: () -> Unit) = FilledTonalButton(onClick) {
    Icon(painterResource(R.drawable.ic_tune), null, Modifier.padding(end = 8.dp).size(18.dp))
    Text(stringResource(R.string.log_chip))
}

/** A video in the phone that another app can open. */
data class InPhone(val uri: Uri, val mime: String, val name: String)

/** The original being saved to the phone. [there] is set when it is whole. */
data class LogSave(val id: Long, val size: Long, val done: Long = 0, val there: InPhone? = null, val trouble: Int? = null) {
    val running get() = there == null && trouble == null
}

/** Saves originals from the device among the phone's videos, one at a time and only when the user asks. */
class LogSaving(private val home: Home, private val scope: CoroutineScope) {
    val state = MutableStateFlow<LogSave?>(null)
    private var job: Job? = null

    /** Blocks. The same video in the phone, whatever folder it is in. */
    fun find(item: Item, size: Long): InPhone? {
        item.local?.file?.let { return InPhone(it.key.toUri(), it.mime, it.name) }
        val name = item.file.substringBeforeLast('.')
        return home.phone.videos().find { it.size == size && it.name.startsWith(name, ignoreCase = true) }?.let { InPhone(it.key.toUri(), it.mime, it.name) }
            ?: state.value?.takeIf { it.id == item.id }?.there
    }

    fun save(item: Item, size: Long) {
        if (state.value?.running == true) return
        val before = job
        val trouble = when {
            home.isBusy -> R.string.log_busy
            Environment.getExternalStorageDirectory().usableSpace < size + SPARE -> R.string.log_full
            else -> null
        }
        state.value = LogSave(item.id, size, trouble = trouble)
        if (trouble != null) return
        job = scope.launch {
            before?.join()      // the one that was stopped has to finish its last part
            val end = try {
                state.value?.copy(there = withContext(Dispatchers.IO) { write(item, size) })
            } catch (e: IOException) {
                home.journal.add("Saving a video to the phone failed, ${Journal.brief(e)}")
                state.value?.copy(trouble = R.string.log_failed)
            } catch (_: Stopped) {
                null
            }
            if (isActive) state.value = end
        }
    }

    fun stop() {
        job?.cancel()
        state.value = null
    }

    /** What went wrong the last time is not news any more. */
    fun forget() {
        if (state.value?.trouble != null) state.value = null
    }

    private suspend fun write(item: Item, size: Long): InPhone {
        val device = home.link.value?.device ?: throw IOException("Not paired")
        val context = currentCoroutineContext()
        val uri = saveToGallery(home.context, item.file, "video/mp4") { out ->
            val counted = Counted(out) { done -> if (context.isActive) state.value = state.value?.copy(done = done) }
            device.download(item.id, counted, stop = { !context.isActive })
            if (counted.done != size) throw IOException("The video is not whole")
        }
        return InPhone(uri, "video/mp4", item.file)
    }

    private class Counted(private val to: OutputStream, private val say: (Long) -> Unit) : OutputStream() {
        var done = 0L
            private set

        override fun write(b: Int) = write(byteArrayOf(b.toByte()))
        override fun write(b: ByteArray, off: Int, len: Int) {
            to.write(b, off, len)
            done += len
            say(done)
        }
    }
}

/** Straight to the video in Samsung Gallery, or as close to it as this phone allows. */
private fun Context.openInGallery(video: InPhone) {
    fun say(text: String) = Toast.makeText(this, text, Toast.LENGTH_LONG).show()
    fun go(intent: Intent?): Boolean = try {
        intent?.let { startActivity(it) } != null
    } catch (_: ActivityNotFoundException) {
        false
    } catch (_: SecurityException) {
        false
    }
    fun view() = Intent(Intent.ACTION_VIEW).setDataAndType(video.uri, video.mime).addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION)
    when {
        go(view().setPackage(GALLERY)) -> {}
        go(packageManager.getLaunchIntentForPackage(GALLERY)) -> say(getString(R.string.log_find, video.name))
        go(view()) -> say(getString(R.string.log_missing))
        else -> say(getString(R.string.log_nothing))
    }
}

/** Says what Gallery does with such a video and opens it there. One that is only on the device is saved to the phone first. */
@Composable
fun LogDialog(model: Model, item: Item, onDismiss: () -> Unit) {
    val context = LocalContext.current
    val saving = model.logged
    val state = saving.state.collectAsStateWithLifecycle().value?.takeIf { it.id == item.id }
    var size by remember { mutableStateOf<Long?>(null) }
    var here by remember { mutableStateOf<InPhone?>(null) }
    LaunchedEffect(Unit) { saving.forget() }
    LaunchedEffect(state?.there) {
        withContext(Dispatchers.IO) {
            val s = item.local?.file?.size ?: model.home.link.value?.logs?.size(item.id) ?: 0
            here = saving.find(item, s)
            size = s
        }
    }
    val running = state?.running == true
    if (running) {
        val view = LocalView.current
        DisposableEffect(Unit) {
            view.keepScreenOn = true
            onDispose { view.keepScreenOn = false }
        }
    }
    fun size(bytes: Long) = Formatter.formatShortFileSize(context, bytes)
    val video = here
    val whole = size
    AlertDialog({ if (!running) onDismiss() }, title = { Text(stringResource(R.string.log_title)) }, text = {
        Column(Modifier.verticalScroll(rememberScrollState()), Arrangement.spacedBy(8.dp)) {
            if (running) {
                Text(stringResource(R.string.log_saving, size(state.done), size(state.size)))
                LinearProgressIndicator({ if (state.size > 0) state.done.toFloat() / state.size else 0f }, Modifier.fillMaxWidth())
                return@Column
            }
            state?.trouble?.let { Text(stringResource(it), color = MaterialTheme.colorScheme.error) }
            if (state?.there != null) Text(stringResource(R.string.log_saved), color = MaterialTheme.colorScheme.primary)
            if (whole != null && video == null) Text(stringResource(R.string.log_away, size(whole)))
            Text(stringResource(R.string.log_how))
            Text(stringResource(R.string.log_copy))
            if (model.home.link.collectAsStateWithLifecycle().value != null) {
                if (item.local == null) Text(stringResource(R.string.log_backup)) else Text(stringResource(R.string.log_unsafe), color = MaterialTheme.colorScheme.error)
            }
        }
    }, confirmButton = {
        if (running) TextButton(saving::stop) { Text(stringResource(R.string.stop)) }
        else if (whole != null && video == null) TextButton({ saving.save(item, whole) }) { Text(stringResource(R.string.log_save)) }
        else TextButton({ video?.let { onDismiss(); context.openInGallery(it) } }, enabled = video != null) { Text(stringResource(R.string.log_open)) }
    }, dismissButton = { if (!running) TextButton(onDismiss) { Text(stringResource(R.string.cancel)) } })
}
