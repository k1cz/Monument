package app.homephotos

import android.app.ActivityManager
import android.app.Application
import android.graphics.Bitmap
import android.graphics.BitmapFactory
import android.graphics.ImageDecoder
import android.net.Uri
import app.homephotos.core.Behind
import app.homephotos.core.Cut
import app.homephotos.core.CutoutFailed
import app.homephotos.core.Dates
import app.homephotos.core.DeviceException
import app.homephotos.core.EditFailed
import app.homephotos.core.Item
import app.homephotos.core.Journal
import app.homephotos.core.Leveled
import app.homephotos.core.LocalFile
import app.homephotos.core.Problem
import app.homephotos.core.Stopped
import app.homephotos.core.Studio
import app.homephotos.core.Tint
import app.homephotos.core.Tune
import app.homephotos.core.autoTune
import java.io.File
import java.io.IOException
import java.io.InputStream
import kotlin.math.roundToInt
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.Job
import kotlinx.coroutines.delay
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.flow.combine
import kotlinx.coroutines.flow.conflate
import kotlinx.coroutines.flow.distinctUntilChanged
import kotlinx.coroutines.flow.update
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext

/** [picture] is the changed photo, or all of it before cutting. [phase] is what is being done right now, null when nothing is. */
data class Retouched(val photo: Bitmap? = null, val picture: Bitmap? = null, /** The picture is of the whole photo, for the frame. */ val whole: Boolean = false, val looks: Map<Tint, Bitmap> = emptyMap(),
                     val mask: Bitmap? = null, val other: Bitmap? = null, val phase: Int? = null, val part: Float = 0f, val saving: Boolean = false, val note: Int? = null, val trouble: Int? = null)

/**
 * Changes one photo and saves the result as a new one; the original is never touched. Everything is counted in the phone, only the foreground
 * is found by Studio. It lives as long as its page.
 */
class PhotoWork(private val home: Home, private val scope: CoroutineScope, val item: Item, private val trouble: (DeviceException) -> StudioTrouble, private val say: (Int) -> Unit) {
    private val _state = MutableStateFlow(Retouched())
    val state = _state.asStateFlow()
    private val _edit = MutableStateFlow(Retouch())
    val edit = _edit.asStateFlow()
    val framing = MutableStateFlow(false)
    /** What is in the last saved copy. */
    private var saved = Retouch()
    val changed get() = _edit.value.let { it.copy(before = null) != saved && !it.same }

    @Volatile private var closed = false
    private var drawing: Job? = null
    private var finding: Job? = null
    private var job: String? = null         // the mark of the open photo in Studio
    private var layers: Pair<List<Any?>, Backdrop>? = null

    val ratio get() = _state.value.photo?.let { it.width.toFloat() / it.height } ?: item.ratio

    init {
        open()
    }

    fun open() {
        drawing?.cancel()
        drawing = scope.launch {
            _state.update { it.copy(trouble = null) }
            try {
                load()
            } catch (e: IOException) {
                home.journal.add("Retouch: ${Journal.brief(e)}")
                _state.update { it.copy(trouble = R.string.retouch_no_photo) }
                return@launch
            }
            combine(_edit, framing, _state) { e, whole, s -> Triple(e, whole, s.mask to s.other) }.distinctUntilChanged().conflate().collect { (e, whole, _) ->
                val picture = withContext(Dispatchers.Default) { draw(e, whole) }
                _state.update { it.copy(picture = picture, whole = whole) }
            }
        }
    }

    private suspend fun load() {
        val link = home.link.value ?: throw IOException("No device")
        val photo = picture(home.context as Application, link, item, SHOWN, SHOWN).fit(SHOWN)
        val small = photo.fit(LOOK)
        val looks = withContext(Dispatchers.Default) {
            Tint.entries.associateWith { render(small, 0, Retouch(Tune(it)), Leveled(small.width.toFloat() / small.height, 0f).whole, null, small.width, small.height) }
        }
        _state.update { it.copy(photo = photo, looks = looks) }
    }

    private fun draw(e: Retouch, whole: Boolean): Bitmap {
        val photo = _state.value.photo!!
        val frame = if (whole) Leveled(ratio, e.angle).whole else cut(e)
        val k = SHOWN / maxOf(frame.width, frame.height)
        val (w, h) = maxOf(1, (frame.width * k).roundToInt()) to maxOf(1, (frame.height * k).roundToInt())
        return render(photo, 0, e, frame, backdrop(e, photo, LAYERS), w, h, open = whole)
    }

    private fun backdrop(e: Retouch, photo: Bitmap, size: Int): Backdrop? {
        val s = _state.value
        val mask = s.mask ?: return null
        if (e.behind == Behind.NOTHING) return null
        val blur = e.blur.takeIf { e.behind == Behind.BLUR }
        val key = listOf(photo, mask, blur, s.other, size)
        layers?.takeIf { it.first == key }?.let { return it.second }
        return backdrop(photo, mask, blur, s.other, size).also { if (size == LAYERS) layers = key to it }
    }

    fun cut(e: Retouch = _edit.value): Cut = e.cut ?: Leveled(ratio, e.angle).largest(e.shape.of(ratio) ?: ratio)

    // ---- what the user does ----
    fun tune(what: (Tune) -> Tune) = _edit.update { it.copy(tune = what(it.tune)) }
    /** Sets the sliders by the photo inside the frame; for the second time puts them back. */
    fun auto() {
        val photo = _state.value.photo ?: return
        val now = _edit.value
        _edit.value = if (now.before != null) now.copy(tune = now.before.copy(tint = now.tune.tint, strength = now.tune.strength, corners = now.tune.corners), before = null) else {
            val c = cut(now)
            val k = 256 / maxOf(c.width, c.height)
            val b = render(photo, 0, now.copy(tune = Tune()), c, null, maxOf(1, (c.width * k).roundToInt()), maxOf(1, (c.height * k).roundToInt()))
            val tune = autoTune(IntArray(b.width * b.height).also { b.getPixels(it, 0, b.width, 0, 0, b.width, b.height) }, now.tune)
            _state.update { it.copy(note = if (tune.copy(tint = Tint.NONE, corners = 0).plain) R.string.retouch_auto_nothing else null) }
            now.copy(tune = tune, before = now.tune)
        }
    }
    fun shape(s: Shape) = _edit.update { it.copy(shape = s, cut = if (s == Shape.FREE) it.cut else null) }
    fun level(angle: Float) = _edit.update { it.copy(angle = angle, cut = it.cut?.let { c -> Leveled(ratio, angle).keep(c) }) }
    fun move(x: Float, y: Float) = _edit.update { it.copy(cut = Leveled(ratio, it.angle).move(cut(it), x, y)) }
    fun pull(sx: Int, sy: Int, x: Float, y: Float) = _edit.update { it.copy(cut = Leveled(ratio, it.angle).pull(cut(it), sx, sy, x, y, it.shape.of(ratio))) }
    fun behind(b: Behind) = _edit.update { it.copy(behind = b) }
    fun blur(v: Int) = _edit.update { it.copy(blur = v) }
    fun color(c: Int) = _edit.update { it.copy(behind = Behind.COLOR, color = c) }
    fun startOver() {
        _edit.value = Retouch()
    }

    /** Another photo to put behind the foreground. */
    fun other(from: Uri) = scope.launch {
        try {
            val picture = withContext(Dispatchers.IO) { decode(ImageDecoder.createSource(home.context.contentResolver, from), OTHER) }
            _state.update { it.copy(other = picture, trouble = null) }
            behind(Behind.PHOTO)
        } catch (e: IOException) {
            home.journal.add("Retouch, background: ${Journal.brief(e)}")
            _state.update { it.copy(trouble = R.string.retouch_format) }
        }
    }

    // ---- the foreground, found by Studio ----
    fun find() {
        val studio = home.studio.value ?: return
        if (finding?.isActive == true || _state.value.phase != null) return
        finding = scope.launch {
            _state.update { it.copy(phase = R.string.retouch_studio_load, part = 0f, trouble = null, note = null) }
            val why = try {
                val mask = search(studio)
                _state.update { it.copy(mask = mask) }
                null
            } catch (e: CutoutFailed) {
                home.journal.add("Cutout: ${e.why}")
                e.text
            } catch (e: DeviceException) {
                trouble(e).text
            } catch (e: IOException) {
                home.journal.add("Cutout: ${Journal.brief(e)}")
                R.string.retouch_not_found
            }
            _state.update { it.copy(phase = null, trouble = why) }
        }
    }

    private suspend fun <T> ask(what: () -> T): T = withContext(Dispatchers.IO) { what() }

    private suspend fun search(studio: Studio): Bitmap {
        // the mark has to be known even when the page is left meanwhile, otherwise the photo would stay open in Studio
        val mark = ask { studio.cutoutStart(item.id, home.pairing?.who?.serial.orEmpty()).also { job = it; if (closed) leave() } }
        var silent = 0
        while (true) {
            val (phase, part) = try {
                ask { studio.cutoutState(mark) }.also { silent = 0 }
            } catch (e: DeviceException) {
                if (e.status != 0 || ++silent > 5) throw e      // a moment without the Wi-Fi is not the end of the work
                null to 0f
            }
            if (phase == "done") break
            if (phase == "error" || phase == "stopped") throw CutoutFailed("failed")
            if (phase != null) _state.update { it.copy(phase = PHASES[phase] ?: R.string.retouch_studio_find, part = part) }
            delay(1000)
        }
        return ask {
            val file = File.createTempFile("mask", ".png", home.context.cacheDir)
            try {
                studio.cutoutMask(mark, file)
                val size = BitmapFactory.Options().apply { inJustDecodeBounds = true }
                BitmapFactory.decodeFile(file.path, size)
                var less = 1
                while (maxOf(size.outWidth, size.outHeight) / less > MASK) less *= 2
                BitmapFactory.decodeFile(file.path, BitmapFactory.Options().apply { inSampleSize = less }) ?: throw IOException("Not a mask")
            } finally {
                file.delete()
            }
        }
    }

    private fun leave() {
        val mark = job ?: return
        val studio = home.studio.value ?: return
        job = null
        scope.launch(Dispatchers.IO) {
            try {
                studio.cutoutStop(mark)
            } catch (_: DeviceException) {
                // it was over already, or the computer is off
            }
        }
    }

    /** The page is gone. A copy that is just being saved gets saved. */
    fun close() {
        closed = true
        drawing?.cancel()
        finding?.cancel()
        leave()
    }

    // ---- saving ----
    /** Saves a new photo, [toDevice] or among the photos of this phone. */
    fun save(toDevice: Boolean) {
        val e = _edit.value
        val s = _state.value
        val link = home.link.value ?: return
        if (s.phase != null || e.same) return
        _state.update { it.copy(phase = R.string.retouch_load, part = 0f, saving = true, trouble = null, note = null) }
        scope.launch {
            val dir = File(home.context.cacheDir, "retouch")
            val (note, why) = try {
                withContext(Dispatchers.IO) {
                    dir.deleteRecursively()
                    dir.mkdirs()
                    val source = dir.resolve("original")
                    val turn = item.local?.let { l -> l.file.open().use { from -> source.outputStream().use { from.copyTo(it) } }; 0 }
                        ?: link.turner.original(item.id, source) { false }
                    _state.update { it.copy(phase = R.string.retouch_draw) }
                    val (made, smaller) = make(e, s, source, turn, dir)
                    _state.update { it.copy(phase = R.string.retouch_send) }
                    val spot = if (item.local == null) link.library.spot(item.id) else null
                    if (e.behind != Behind.CUT) dress(made, source, item.shot, spot)
                    if (toDevice) {
                        home.put(Made(made, made.mime), item.shot?.let { Dates.fromWall(it) } ?: 0) ?: return@withContext null to R.string.retouch_busy
                    } else saveToGallery(home.context as Application, made.name, made.mime) { out -> made.inputStream().use { it.copyTo(out) } }
                    (if (smaller) R.string.retouch_smaller else if (toDevice) R.string.retouch_sent else R.string.retouch_saved) to null
                }
            } catch (x: EditFailed) {
                null to if (x.problem == Problem.EDITED_ELSEWHERE) R.string.retouch_edited else R.string.retouch_failed
            } catch (x: IOException) {
                home.journal.add("Retouch, saving: ${Journal.brief(x)}")
                null to if (toDevice && x is DeviceException) R.string.retouch_not_sent else R.string.retouch_failed
            } catch (_: Stopped) {
                null to R.string.retouch_failed
            } catch (_: OutOfMemoryError) {
                home.journal.add("Retouch, saving: no memory")
                null to R.string.retouch_memory
            } finally {
                withContext(Dispatchers.IO) { dir.deleteRecursively() }
            }
            if (note != null) saved = e.copy(before = null)
            _state.update { it.copy(phase = null, saving = false, note = note, trouble = why) }
            if (closed) (note ?: why)?.let(say)
            if (note != null && toDevice) withContext(Dispatchers.IO) { home.refresh() }
        }
    }

    private val File.mime get() = if (extension == "png") "image/png" else "image/jpeg"

    /** Makes the file, and says whether it had to be smaller than the original because of the memory. */
    private fun make(e: Retouch, s: Retouched, source: File, turn: Int, dir: File): Pair<File, Boolean> {
        val memory = ActivityManager.MemoryInfo().also { home.context.getSystemService(ActivityManager::class.java).getMemoryInfo(it) }
        // the photo and the result, with something left for the rest
        val most = ((memory.availMem - memory.threshold) / 12).coerceIn(LEAST, MOST)
        var full = 0L
        val photo = decode(ImageDecoder.createSource(source), most) { full = it }
        val side = turn % 180 != 0
        val width = if (side) photo.height else photo.width
        val height = if (side) photo.width else photo.height
        val long = maxOf(width, height)
        val back = if (e.behind == Behind.NOTHING || s.mask == null) null else {
            val k = minOf(1f, SAVED_LAYERS / long.toFloat())
            val upright = Leveled(width.toFloat() / height, 0f)
            val small = render(photo, turn, Retouch(), upright.whole, null, maxOf(1, (width * k).roundToInt()), maxOf(1, (height * k).roundToInt()))
            backdrop(small, s.mask, e.blur.takeIf { e.behind == Behind.BLUR }, s.other, SAVED_LAYERS)
        }
        val frame = cut(e)
        val out = render(photo, turn, e, frame, back, maxOf(1, (frame.width * long).roundToInt()), maxOf(1, (frame.height * long).roundToInt()))
        val png = e.behind == Behind.CUT
        val name = item.name.substringAfterLast('/').substringAfterLast('\\').substringBeforeLast('.').ifBlank { "${item.id}" }
        val file = dir.resolve(name + "_" + home.context.getString(R.string.retouch_file) + if (png) ".png" else ".jpg")
        file.outputStream().use { if (!out.compress(if (png) Bitmap.CompressFormat.PNG else Bitmap.CompressFormat.JPEG, 94, it)) throw IOException("Not saved") }
        return file to (full > most)
    }

    private companion object {
        const val SHOWN = 1100
        const val LOOK = 160
        const val LAYERS = 600
        const val SAVED_LAYERS = 1000
        const val MASK = 2048
        const val OTHER = 8_000_000L
        const val LEAST = 2_000_000L
        const val MOST = 60_000_000L
        val PHASES = mapOf("load" to R.string.retouch_studio_load, "wait" to R.string.retouch_studio_wait, "download" to R.string.repair_download)
    }
}

private class Made(private val file: File, override val mime: String) : LocalFile {
    override val key = file.path
    override val name: String = file.name
    override val size = file.length()
    override val modified = file.lastModified() / 1000
    override val takenAt: Long? = null
    override fun open(): InputStream = file.inputStream()
    override fun unchanged() = file.length() == size
}

/** Nothing would be different. A frame around the whole photo counts as a change, it is hardly ever set by chance. */
val Retouch.same get() = tune.plain && angle == 0f && cut == null && behind == Behind.NOTHING && (shape == Shape.FREE || shape == Shape.ORIGINAL)

private fun Bitmap.fit(size: Int): Bitmap {
    val k = size / maxOf(width, height).toFloat()
    val b = if (config == Bitmap.Config.ARGB_8888) this else copy(Bitmap.Config.ARGB_8888, false)
    return if (k >= 1) b else Bitmap.createScaledBitmap(b, maxOf(1, (width * k).roundToInt()), maxOf(1, (height * k).roundToInt()), true)
}

private val CutoutFailed.text get() = when (why) {
    "no_ai" -> R.string.repair_no_ai
    "format" -> R.string.retouch_studio_format
    "gone" -> R.string.repair_gone
    "old" -> R.string.repair_old
    else -> R.string.retouch_not_found
}
