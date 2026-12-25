package app.homephotos

import android.app.ActivityManager
import android.content.Context
import android.graphics.Bitmap
import android.graphics.BitmapFactory
import android.graphics.Matrix
import android.media.ExifInterface
import app.homephotos.core.EditFailed
import app.homephotos.core.Item
import app.homephotos.core.Problem
import app.homephotos.core.Redated
import app.homephotos.core.Turned
import java.io.ByteArrayInputStream
import java.io.ByteArrayOutputStream
import java.util.concurrent.ConcurrentHashMap
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.Job
import kotlinx.coroutines.delay
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.flow.update
import kotlinx.coroutines.isActive
import kotlinx.coroutines.launch
import kotlinx.coroutines.sync.Mutex
import kotlinx.coroutines.sync.withLock
import kotlinx.coroutines.withContext

/** Turns a JPEG clockwise. Null when it does not fit in the memory or cannot be read. */
fun turnJpeg(context: Context, jpeg: ByteArray, by: Int): Turned? {
    val size = BitmapFactory.Options().apply { inJustDecodeBounds = true }
    BitmapFactory.decodeByteArray(jpeg, 0, jpeg.size, size)
    if (size.outWidth <= 0) return null
    val memory = ActivityManager.MemoryInfo().also { context.getSystemService(ActivityManager::class.java).getMemoryInfo(it) }
    if (8L * size.outWidth * size.outHeight > memory.availMem - memory.threshold) return null      // the picture and its turned copy
    return try {
        val picture = BitmapFactory.decodeByteArray(jpeg, 0, jpeg.size) ?: return null
        // The camera may only have written down how it was held.
        val m = Matrix()
        val held = ExifInterface(ByteArrayInputStream(jpeg)).getAttributeInt(ExifInterface.TAG_ORIENTATION, ExifInterface.ORIENTATION_NORMAL)
        when (held) {
            ExifInterface.ORIENTATION_FLIP_HORIZONTAL -> m.postScale(-1f, 1f)
            ExifInterface.ORIENTATION_ROTATE_180 -> m.postRotate(180f)
            ExifInterface.ORIENTATION_FLIP_VERTICAL -> m.postScale(1f, -1f)
            ExifInterface.ORIENTATION_TRANSPOSE -> { m.postRotate(90f); m.postScale(-1f, 1f) }
            ExifInterface.ORIENTATION_ROTATE_90 -> m.postRotate(90f)
            ExifInterface.ORIENTATION_TRANSVERSE -> { m.postRotate(270f); m.postScale(-1f, 1f) }
            ExifInterface.ORIENTATION_ROTATE_270 -> m.postRotate(270f)
        }
        val side = held in ExifInterface.ORIENTATION_TRANSPOSE..ExifInterface.ORIENTATION_ROTATE_270
        val (width, height) = if (side) picture.height to picture.width else picture.width to picture.height
        m.postRotate(by.toFloat())
        val turned = Bitmap.createBitmap(picture, 0, 0, picture.width, picture.height, m, true)
        if (turned != picture) picture.recycle()
        val out = ByteArrayOutputStream(jpeg.size)
        val ok = turned.compress(Bitmap.CompressFormat.JPEG, 95, out)
        turned.recycle()
        if (ok) Turned(out.toByteArray(), width, height) else null
    } catch (_: OutOfMemoryError) {
        null
    }
}

/** A photo waits to be turned [by] so many degrees from how it looked in [version]. The screen shows it turned already. */
data class Turning(val version: Long, val by: Int)

data class Editing(val done: Int, val total: Int)

/** One queue for changes that take the device some work. They go one by one, never next to a backup, and only while the app runs. */
class Editor(private val home: Home, private val scope: CoroutineScope, private val say: (Int) -> Unit) {
    private val _turning = MutableStateFlow(emptyMap<Long, Turning>())
    val turning = _turning.asStateFlow()
    private val _state = MutableStateFlow<Editing?>(null)
    /** Null when nothing is being changed. */
    val state = _state.asStateFlow()

    private val turn = Mutex()
    private var worker: Job? = null
    @Volatile private var stopped = false

    fun turn(items: List<Item>, by: Int) {
        _turning.update { now -> now + items.filter { it.mine && !it.video }.associate { i -> i.id to Turning(now[i.id]?.version ?: i.version, (now[i.id]?.by ?: 0) + by) } }
        if (worker?.isActive != true) worker = scope.launch { turnAll() }
    }

    /** What is being saved right now is finished. */
    fun stop() {
        stopped = true
        dates.clear()
        _turning.update { emptyMap() }
    }

    private suspend fun turnAll() = turn.withLock {
        stopped = false
        var done = 0
        var failed: Problem? = null
        try {
            while (true) {
                val (id, _) = _turning.value.entries.firstOrNull() ?: break
                // two taps in a row are one change
                var by: Int
                do {
                    by = _turning.value[id]?.by ?: 0
                    delay(900)
                } while (by != (_turning.value[id]?.by ?: 0))
                if (by % 360 == 0) {
                    _turning.update { it - id }
                    continue
                }
                _state.value = Editing(done, done + _turning.value.size)
                val problem = work { link -> link.turner.turn(id, by) }
                done++
                home.changed()
                if (problem == null) {
                    val version = withContext(Dispatchers.IO) { home.link.value?.catalog?.item(id)?.version }
                    _turning.update { now ->
                        val rest = (now[id]?.by ?: by) - by
                        if (rest == 0 || version == null) now - id else now + (id to Turning(version, rest))
                    }
                } else {
                    failed = problem
                    // A silent device is not asked for the rest.
                    _turning.update { if (problem == Problem.SILENT) emptyMap() else it - id }
                }
            }
        } finally {
            _state.value = null
        }
        if (done > 0) say(failed?.text ?: R.string.turned)
    }

    private suspend fun work(what: (Link) -> Unit): Problem? = withContext(Dispatchers.IO) {
        while (home.isBusy && isActive) delay(2000)
        val link = home.link.value ?: return@withContext Problem.SILENT
        try {
            link.device.wake()
            what(link)
            null
        } catch (e: EditFailed) {
            home.journal.add("Change of a photo failed: ${e.problem}")
            e.problem
        }
    }

    /** Photos that wait for another date. Of several quick changes of one photo only the last is sent. */
    private val dates = ConcurrentHashMap<Long, Long>()
    private var dating: Job? = null

    /** Wall times for photos. */
    fun redate(new: Map<Long, Long>) {
        dates += new
        if (dating?.isActive != true) dating = scope.launch { setDates() }
    }

    private suspend fun setDates() = turn.withLock {
        stopped = false
        var done = 0
        var wrong = 0
        var held = 0
        try {
            while (dates.isNotEmpty()) {
                val now = dates.toMap()
                dates.clear()
                fun show(n: Int) {
                    _state.value = Editing(done + n, done + now.size + dates.size)
                }
                show(0)
                var result: Redated? = null
                work { link -> result = link.redate.set(now, { stopped }, ::show) }
                wrong += result?.wrong ?: now.size
                held += result?.held ?: 0
                done += now.size
                home.changed()
                if (result?.silent != false) {      // the others would only wait for the same silence
                    wrong += dates.size
                    done += dates.size
                    dates.clear()
                }
            }
        } finally {
            _state.value = null
        }
        if (wrong > 0) home.journal.add("Dates: $wrong of $done not saved, $held of them turned or edited")
        if (done > 0) say(if (wrong == 0) R.string.date_saved else if (wrong == held) R.string.date_held_some else R.string.date_failed)
    }
}

private val Problem.text get() = when (this) {
    Problem.SILENT -> R.string.turn_silent
    Problem.REFUSED -> R.string.change_failed
    Problem.NOT_ALLOWED -> R.string.turn_not_allowed
    Problem.EDITED_ELSEWHERE -> R.string.turn_edited
    Problem.TOO_LARGE -> R.string.turn_too_large
    Problem.NOT_ORIGINAL -> R.string.turn_not_original
    Problem.ORIGINAL_CHANGED -> R.string.turn_original
}
