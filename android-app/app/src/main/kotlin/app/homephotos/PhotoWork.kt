package app.homephotos

import android.app.ActivityManager
import android.app.Application
import android.graphics.Bitmap
import android.graphics.BitmapFactory
import android.graphics.ImageDecoder
import android.graphics.Matrix
import android.net.Uri
import app.homephotos.core.Beauty
import app.homephotos.core.Behind
import app.homephotos.core.Cut
import app.homephotos.core.Dates
import app.homephotos.core.Day
import app.homephotos.core.Deep
import app.homephotos.core.Depth
import app.homephotos.core.DeviceException
import app.homephotos.core.EditFailed
import app.homephotos.core.Edited
import app.homephotos.core.EditingFailed
import app.homephotos.core.Focus
import app.homephotos.core.Item
import app.homephotos.core.Journal
import app.homephotos.core.Leveled
import app.homephotos.core.Line
import app.homephotos.core.LocalFile
import app.homephotos.core.Patch
import app.homephotos.core.Portrait
import app.homephotos.core.Problem
import app.homephotos.core.Skin
import app.homephotos.core.Stamp
import app.homephotos.core.Step
import app.homephotos.core.Stopped
import app.homephotos.core.Studio
import app.homephotos.core.Tint
import app.homephotos.core.Tune
import app.homephotos.core.Style
import app.homephotos.core.autoTune
import app.homephotos.core.deep
import app.homephotos.core.focused
import app.homephotos.core.plain
import java.io.File
import java.io.IOException
import java.io.InputStream
import java.nio.ByteBuffer
import java.util.concurrent.atomic.AtomicInteger
import kotlin.math.hypot
import kotlin.math.roundToInt
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.Job
import kotlinx.coroutines.NonCancellable
import kotlinx.coroutines.delay
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.flow.combine
import kotlinx.coroutines.flow.conflate
import kotlinx.coroutines.flow.distinctUntilChanged
import kotlinx.coroutines.flow.drop
import kotlinx.coroutines.flow.first
import kotlinx.coroutines.flow.map
import kotlinx.coroutines.flow.update
import kotlinx.coroutines.launch
import kotlinx.coroutines.sync.Mutex
import kotlinx.coroutines.sync.withLock
import kotlinx.coroutines.withContext

/** [picture] is the changed photo, or all of it before cutting. [phase] is what is being done right now, null when nothing is. */
data class Retouched(/** As it was opened, and with what Studio painted on it. */ val first: Bitmap? = null, val photo: Bitmap? = null,
                     val picture: Bitmap? = null, /** The picture is of the whole photo, for the frame. */ val whole: Boolean = false, /** What is painted on the picture already. */ val inked: List<Line> = emptyList(), val looks: Map<Tint, Bitmap> = emptyMap(),
                     val mask: Bitmap? = null, val other: Bitmap? = null, val phase: Int? = null, val part: Float = 0f, /** The phase can be stopped. */ val stops: Boolean = false,
                     val saving: Boolean = false, val note: Int? = null, val trouble: Int? = null, val report: Report? = null,
                     /** From left to right, null until they are looked for. */ val faces: List<Portrait>? = null, /** The one that is being changed. */ val face: Int = 0, val searching: Boolean = false,
                     val heads: List<Bitmap> = emptyList(), /** How each style would look on it. */ val styles: Map<Style, Bitmap> = emptyMap(),
                     /** The phone kept the depth, so another place can be sharp. */ val deep: Boolean = false, val sharp: Sharp? = null, /** It could not be read. */ val blind: Boolean = false,
                     /** What was found when a stamp was looked for, until it is erased. */ val stamp: Stamp? = null, /** Dates on the photo that the device could use. */ val days: List<Day> = emptyList())

/** The picture before the phone blurred it, how far things in it are and on which depth the phone [focused]. */
class Sharp(val plain: Bitmap, val depth: Depth, val focused: Int)

/** How saving more photos at once goes: [done] of [all], those that needed no change and those that failed. */
data class Report(val done: Int, val all: Int, val same: Int = 0, val failed: Int = 0, val over: Boolean = false)

private class Halted : Exception()

/**
 * Changes one photo, or the look of more [items] at once, and saves the results as new ones; the originals are never touched. Everything is
 * counted in the phone, only what needs to understand or paint a photo is done by Studio. It lives as long as its page.
 */
class PhotoWork(private val home: Home, private val scope: CoroutineScope, val items: List<Item>, private val trouble: (DeviceException) -> StudioTrouble, private val say: (Int) -> Unit,
                /** Look for a stamp at once and erase it. */ stamp: Boolean = false) {
    private val _shown = MutableStateFlow(items[0])
    /** The one that is on the screen. */
    val shown = _shown.asStateFlow()
    val item get() = _shown.value
    val many get() = items.size > 1
    private val _state = MutableStateFlow(Retouched())
    val state = _state.asStateFlow()
    private val _edit = MutableStateFlow(Retouch())
    val edit = _edit.asStateFlow()
    val framing = MutableStateFlow(false)
    /** The mask is being corrected, so it has to be seen. */
    val masking = MutableStateFlow(false)
    private val _lines = MutableStateFlow(emptyList<Line>())
    /** What is to be erased. */
    val lines = _lines.asStateFlow()
    /** What is in the last saved copy. */
    private var saved = Retouch()
    /** A copy would look the same. For more photos that is known only when each of them is looked at, if it is set by the photo. */
    fun same(e: Retouch) = e.same && !(many && e.auto != null)
    val changed get() = _lines.value.isNotEmpty() || _edit.value.let { it.copy(auto = null) != saved && !same(it) }

    @Volatile private var closed = false
    @Volatile private var halted = false
    private var drawing: Job? = null
    private var working: Job? = null
    @Volatile private var job: String? = null         // the mark of the open photo in Studio
    private var layers: Pair<List<Any?>, Backdrop>? = null
    private var corrected: Pair<Pair<Bitmap, List<Line>>, Bitmap>? = null
    /** The foreground found for each set of patches, so that taking one back is quick. */
    private val masks = mutableMapOf<List<Int>, Bitmap>()
    /** Its own place: the work before this one may be still cleaning up. */
    private val patches = File(home.context.cacheDir, "patches/${turns.getAndIncrement() % 3}")
    /** The patch that covers a stamp. */
    private var stamped: Int? = null

    val ratio get() = _state.value.photo?.let { it.width.toFloat() / it.height } ?: item.ratio

    init {
        open()
        if (stamp) scope.launch { if (state.first { it.photo != null || it.trouble != null }.photo != null && !closed) findStamp(erase = true) }
    }

    /** Shows another one of the photos; the look and the sliders stay. */
    fun show(other: Item) {
        if (other.id == item.id || _state.value.phase != null) return
        _shown.value = other
        _state.update { Retouched(report = it.report) }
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
                _state.update { it.copy(trouble = if (e is EditFailed) R.string.retouch_edited else R.string.retouch_no_photo) }
                return@launch
            }
            launch { look() }
            launch {
                _edit.map { it.focus }.distinctUntilChanged().drop(1).conflate().collect {
                    relay(faces = false)
                    // a face may have become sharp enough to be found
                    if (_edit.value.beauty.isEmpty()) _state.update { it.copy(faces = null, face = 0, heads = emptyList(), styles = emptyMap()) }
                }
            }
            combine(_edit, framing, masking, _state) { e, whole, red, s -> Wanted(e, whole, red, s.photo, s.mask, s.other) }.distinctUntilChanged().conflate().collect { now ->
                val whole = now.whole
                val photo = now.photo ?: return@collect      // another one is being opened
                val picture = withContext(Dispatchers.Default) { draw(now, photo) }
                _state.update { it.copy(picture = picture, whole = whole, inked = now.edit.paint) }
            }
        }
    }

    private suspend fun preview(of: Item): Bitmap {
        val link = home.link.value
        if (of.local == null && withContext(Dispatchers.IO) { (link ?: throw IOException("No device")).turner.turned(of.id) } == null) throw EditFailed(Problem.EDITED_ELSEWHERE)
        return picture(home.context, link?.device, of, SHOWN, SHOWN).fit(SHOWN)
    }

    private suspend fun load() {
        val photo = preview(item)
        base(photo, photo)
        _edit.update { e -> if (e.auto == null) e else e.follow(photo) }
    }

    // ---- what is sharp ----
    /** What the phone kept in the file, and by how many degrees the device turned the photo since. */
    private var deep: Pair<Deep, Int>? = null
    private var sharpening = false

    /** Whether it is a portrait that can be focused again. Without an answer the editor just does not offer it. */
    private suspend fun look() {
        if (many) return
        repeat(3) { n ->
            try {
                deep = ask {
                    item.local?.let { l -> l.file.deep()?.let { it to 0 } } ?: if (item.local != null) null
                    else home.link.value?.let { l -> l.motions.deep(item.id)?.let { d -> l.turner.turned(item.id)?.let { d to it } } }
                }
                return _state.update { it.copy(deep = deep != null) }
            } catch (e: IOException) {
                home.journal.add("Focus, looking for the depth: ${Journal.brief(e)}")
                delay(2000L * (n + 1))
            }
        }
    }

    /** Reads the picture without blur, which is needed only when somebody wants to focus again. */
    fun sharpen() {
        val (found, turn) = deep ?: return
        val first = _state.value.first ?: return
        if (sharpening || _state.value.sharp != null) return
        sharpening = true
        _state.update { it.copy(blind = false) }
        scope.launch {
            try {
                val sharp = ask {
                    val bytes = item.local?.file?.plain(found) ?: (home.link.value ?: throw IOException("No device")).motions.plain(item.id, found) { closed }
                    val b = decode(ImageDecoder.createSource(ByteBuffer.wrap(bytes)), SHOWN.toLong() * SHOWN).fit(SHOWN)
                    val plain = if (turn == 0) b else Bitmap.createBitmap(b, 0, 0, b.width, b.height, Matrix().apply { postRotate(turn.toFloat()) }, true)
                    val depth = found.depth.turned(turn)
                    Sharp(plain, depth, focused(plain.small(), first.small(), depth))
                }
                _state.update { it.copy(sharp = sharp) }
            } catch (e: IOException) {
                home.journal.add("Focus, reading the picture: ${Journal.brief(e)}")
                _state.update { it.copy(blind = true) }
            } catch (_: Stopped) {
                // the page is gone
            } finally {
                sharpening = false
            }
        }
    }

    /** What Studio painted lies on the photo as it was focused then, so the focus has to wait until that is taken back. */
    fun focusable(e: Retouch = _edit.value, s: Retouched = _state.value) = s.sharp != null && s.phase == null && e.patches.isEmpty()

    private fun focus(what: (Sharp, Focus?) -> Focus?) {
        val sharp = _state.value.sharp ?: return
        if (!focusable()) return
        val before = _edit.value.focus
        _edit.update { it.copy(focus = what(sharp, it.focus)) }
        if (_edit.value.focus != before) leave()        // Studio has the photo focused another way
    }

    /** Makes the place sharp, given by shares of the photo. */
    fun focus(x: Float, y: Float) = focus { s, f -> Focus(s.depth.at(x, y), f?.blur?.takeIf { it > 0 } ?: Focus.BLUR, x, y) }
    fun around(blur: Int) = focus { s, f -> (f ?: Focus(s.focused, blur)).copy(blur = blur) }
    fun unfocus() = focus { _, _ -> null }

    private var focused: Triple<Sharp, Focus, Bitmap>? = null

    /** The photo that everything else is done with. */
    private suspend fun under(first: Bitmap): Bitmap {
        val f = _edit.value.focus ?: return first
        val sharp = _state.value.sharp ?: return first
        focused?.takeIf { it.first === sharp && it.second == f }?.let { return it.third }
        return withContext(Dispatchers.Default) { sharp.plain.copy(Bitmap.Config.ARGB_8888, true).also { refocus(it, sharp.depth, f) { closed } } }.also { focused = Triple(sharp, f, it) }
    }

    private suspend fun base(first: Bitmap, photo: Bitmap) {
        val small = photo.fit(LOOK)
        val looks = withContext(Dispatchers.Default) {
            Tint.entries.associateWith { render(small, 0, Retouch(Tune(it)), Leveled(small.width.toFloat() / small.height, 0f).whole, null, small.width, small.height) }
        }
        _state.update { it.copy(first = first, photo = photo, looks = looks) }
    }

    /** All that the picture is made of, so that it does not change under the hands. */
    private data class Wanted(val edit: Retouch, val whole: Boolean, val red: Boolean, val photo: Bitmap?, val mask: Bitmap?, val other: Bitmap?)

    private fun draw(now: Wanted, photo: Bitmap): Bitmap {
        val (e, whole, red) = now
        val ratio = photo.width.toFloat() / photo.height
        val frame = if (whole) Leveled(ratio, e.angle).whole else cut(e, ratio)
        val k = SHOWN / maxOf(frame.width, frame.height)
        val (w, h) = maxOf(1, (frame.width * k).roundToInt()) to maxOf(1, (frame.height * k).roundToInt())
        val mask = mask(e, now.mask)
        return render(dressed(photo, e.beauty), 0, e, frame, if (red) null else backdrop(e, photo, mask, now.other), w, h, open = whole, red = mask.takeIf { red })
    }

    private var skins: Pair<Bitmap, MutableMap<Portrait, Skin>>? = null
    private var dressed: Triple<Bitmap, List<Worn>, Bitmap>? = null

    /** The photo with its faces changed. */
    private fun dressed(photo: Bitmap, worn: List<Worn>): Bitmap {
        if (worn.all { it.look.plain }) return photo
        dressed?.takeIf { it.first === photo && it.second == worn }?.let { return it.third }
        val known = skins?.takeIf { it.first === photo }?.second ?: mutableMapOf<Portrait, Skin>().also { skins = photo to it }
        known.keys.retainAll(worn.map { it.face }.toSet())
        return photo.copy(Bitmap.Config.ARGB_8888, true).also { beautify(it, 0, worn, known); dressed = Triple(photo, worn, it) }
    }

    @Synchronized
    private fun mask(e: Retouch, found: Bitmap?): Bitmap? {
        if (found == null) return null
        corrected?.takeIf { it.first.first === found && it.first.second == e.strokes }?.let { return it.second }
        return correct(found, e.strokes).also { corrected = found to e.strokes to it }
    }

    private fun backdrop(e: Retouch, photo: Bitmap, mask: Bitmap?, other: Bitmap?): Backdrop? {
        if (mask == null || e.behind == Behind.NOTHING) return null
        val blur = e.blur.takeIf { e.behind == Behind.BLUR }
        val key = listOf(photo, mask, blur, other)
        layers?.takeIf { it.first == key }?.let { return it.second }
        return backdrop(photo, mask, blur, other, LAYERS).also { layers = key to it }
    }

    fun cut(e: Retouch = _edit.value, ratio: Float = this.ratio): Cut = e.cut ?: Leveled(ratio, e.angle).largest(e.shape.of(ratio) ?: ratio)

    // ---- what the user does ----
    fun tune(what: (Tune) -> Tune) = _edit.update { it.copy(tune = what(it.tune)) }

    /** Sets the sliders by the photo inside the frame; for the second time puts them back. */
    fun auto() {
        val photo = _state.value.photo ?: return
        val now = _edit.value
        _edit.value = if (now.auto != null) now.copy(tune = now.auto.before.copy(tint = now.tune.tint, strength = now.tune.strength, corners = now.tune.corners), auto = null)
        else now.suited(photo).let { base -> now.copy(tune = base, auto = Auto(now.tune, base)) }
        _state.update { it.copy(note = if (_edit.value.auto?.base?.copy(tint = Tint.NONE, corners = 0)?.plain == true) R.string.retouch_auto_nothing else null) }
    }

    private fun Retouch.suited(photo: Bitmap): Tune {
        val c = cut ?: (photo.width.toFloat() / photo.height).let { Leveled(it, angle).largest(shape.of(it) ?: it) }
        val k = 256 / maxOf(c.width, c.height)
        val b = render(photo, 0, copy(tune = Tune(), paint = emptyList()), c, null, maxOf(1, (c.width * k).roundToInt()), maxOf(1, (c.height * k).roundToInt()))
        return autoTune(IntArray(b.width * b.height).also { b.getPixels(it, 0, b.width, 0, 0, b.width, b.height) }, tune)
    }

    /** Suits another photo, with what the user has moved since on top. */
    private fun Retouch.follow(photo: Bitmap): Retouch {
        val old = auto?.base ?: return this
        val new = suited(photo)
        fun on(what: (Tune) -> Int) = (what(new) + what(tune) - what(old)).coerceIn(-100, 100)
        return copy(tune = tune.copy(light = on(Tune::light), contrast = on(Tune::contrast), highlights = on(Tune::highlights), shadows = on(Tune::shadows),
            warmth = on(Tune::warmth), saturation = on(Tune::saturation)), auto = auto.copy(base = new))
    }

    fun shape(s: Shape) = _edit.update { it.copy(shape = s, cut = if (s == Shape.FREE) it.cut else null) }
    fun level(angle: Float) = _edit.update { it.copy(angle = angle, cut = it.cut?.let { c -> Leveled(ratio, angle).keep(c) }) }
    fun move(x: Float, y: Float) = _edit.update { it.copy(cut = Leveled(ratio, it.angle).move(cut(it), x, y)) }
    fun pull(sx: Int, sy: Int, x: Float, y: Float) = _edit.update { it.copy(cut = Leveled(ratio, it.angle).pull(cut(it), sx, sy, x, y, it.shape.of(ratio))) }
    fun behind(b: Behind) = _edit.update { it.copy(behind = b) }
    fun blur(v: Int) = _edit.update { it.copy(blur = v) }
    fun color(c: Int) = _edit.update { it.copy(behind = Behind.COLOR, color = c) }
    fun tint(v: Int) = _edit.update { it.copy(tint = v) }

    /** A finished line: a painted one, a correction of the foreground, or what is to be erased. */
    fun paint(line: Line) = if (line.ink != null) _edit.update { it.copy(paint = it.paint + line) } else if (masking.value) _edit.update { it.copy(strokes = it.strokes + line) } else _lines.update { it + line }
    fun unpaint() = if (masking.value) _edit.update { it.copy(strokes = it.strokes.dropLast(1)) } else _lines.update { it.dropLast(1) }
    fun unink(all: Boolean) = _edit.update { it.copy(paint = if (all) emptyList() else it.paint.dropLast(1)) }
    fun clearLines() {
        _lines.value = emptyList()
    }

    fun startOver() {
        val s = _state.value
        if (_edit.value.focus != null) leave()
        _edit.value = Retouch()
        _lines.value = emptyList()
        masking.value = false
        if (s.photo !== s.first) scope.launch { relay() }
        _state.update { it.copy(mask = masks[emptyList()], note = null, trouble = null, stamp = null, days = emptyList()) }
    }

    // ---- faces ----
    /** Looks for faces; those that were changed already keep what they have, unless they are gone. */
    fun faces() {
        val photo = _state.value.photo ?: return
        if (_state.value.searching) return
        _state.update { it.copy(searching = true) }
        scope.launch {
            val found = withContext(Dispatchers.Default) { portraits(home.context, photo) { closed || _state.value.photo !== photo } }
            _state.update { it.copy(searching = false) }
            if (_state.value.photo !== photo || found == null) return@launch if (!closed) faces() else Unit      // it was changed in the meantime
            val before = _state.value.run { faces?.getOrNull(face) }
            fun Portrait.at(o: Portrait) = hypot(x - o.x, (y - o.y) / ratio) < .4f * o.size
            _edit.update { e -> e.copy(beauty = found.mapNotNull { f -> e.beauty.find { it.face.at(f) }?.copy(face = f) }) }
            val chosen = found.indexOfFirst { f -> before?.at(f) == true }.takeIf { it >= 0 } ?: found.indices.maxByOrNull { found[it].size } ?: 0
            val heads = withContext(Dispatchers.Default) { found.map { head(photo, it).first } }
            _state.update { it.copy(faces = found, face = chosen, heads = heads, styles = emptyMap()) }
            styles(photo)
        }
    }

    /** A small picture of the face alone, and the face in it. */
    private fun head(photo: Bitmap, f: Portrait): Pair<Bitmap, Portrait> {
        val side = minOf(1.35f * f.size * photo.width, photo.width.toFloat(), photo.height.toFloat())
        val left = (f.x * photo.width - side / 2).coerceIn(0f, photo.width - side)
        val top = (f.y * photo.height - side / 2).coerceIn(0f, photo.height - side)
        val n = side.roundToInt().coerceAtLeast(8)
        val cut = Bitmap.createBitmap(photo, left.toInt(), top.toInt(), minOf(n, photo.width - left.toInt()), minOf(n, photo.height - top.toInt()))
        val b = cut.fit(HEAD).let { if (it.isMutable && it !== photo) it else it.copy(Bitmap.Config.ARGB_8888, true) }
        return b to f.within(left.toInt() / photo.width.toFloat(), top.toInt() / photo.height.toFloat(), cut.width / photo.width.toFloat(), cut.height / photo.height.toFloat())
    }

    private suspend fun styles(photo: Bitmap) {
        val f = _state.value.run { faces?.getOrNull(face) } ?: return
        val made = withContext(Dispatchers.Default) {
            val (b, there) = head(photo, f)
            val known = mutableMapOf<Portrait, Skin>()
            Style.entries.associateWith { s -> b.copy(Bitmap.Config.ARGB_8888, true).also { beautify(it, 0, listOf(Worn(there, Beauty.of(s, 85))), known) } }
        }
        _state.update { if (it.photo === photo && it.faces?.getOrNull(it.face) === f) it.copy(styles = made) else it }
    }

    fun face(n: Int) {
        val s = _state.value
        if (n == s.face || s.faces?.getOrNull(n) == null) return
        _state.update { it.copy(face = n, styles = emptyMap()) }
        scope.launch { s.photo?.let { styles(it) } }
    }

    fun beauty(e: Retouch = _edit.value, s: Retouched = _state.value) = s.faces?.getOrNull(s.face)?.let { f -> e.beauty.find { it.face === f }?.look } ?: Beauty()

    fun beauty(what: (Beauty) -> Beauty) {
        val f = _state.value.run { faces?.getOrNull(face) } ?: return
        _edit.update { e -> e.copy(beauty = e.beauty.filter { it.face !== f } + listOf(Worn(f, what(beauty(e)))).filter { it.look.care.isNotEmpty() }) }
    }

    /** The other faces get the same, only without make-up: there may be children among them. */
    fun beautyForAll() {
        val s = _state.value
        val look = beauty()
        val bare = look.bare
        _edit.update { it.copy(beauty = s.faces.orEmpty().mapIndexed { n, f -> Worn(f, if (n == s.face) look else bare) }.filter { w -> w.look.care.isNotEmpty() }) }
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

    // ---- what Studio does ----
    private suspend fun <T> ask(what: () -> T): T = withContext(Dispatchers.IO) { what() }
    private val used get() = _edit.value.patches.map { it.id }

    /** One work at a time. What it has to say when it is done is a [note]. */
    private fun work(note: Int?, then: () -> Unit = {}, what: suspend (Studio) -> Unit) {
        val studio = home.studio.value ?: return
        if (working?.isActive == true || _state.value.phase != null) return
        halted = false
        _state.update { it.copy(phase = R.string.retouch_studio_load, part = 0f, stops = true, trouble = null, note = null) }
        working = scope.launch {
            var why: Int? = null
            var said: Int? = null
            try {
                try {
                    what(studio)
                } catch (e: EditingFailed) {
                    // Studio was restarted; without patches nothing is lost by opening the photo again
                    if (e.why != "gone" || used.isNotEmpty()) throw e
                    job = null
                    what(studio)
                }
                said = note
            } catch (_: Halted) {
                // by the user
            } catch (_: Stopped) {
                // by the user, while the photo was being sent
            } catch (e: EditingFailed) {
                home.journal.add("Editing: ${e.why}")
                why = e.text
            } catch (e: DeviceException) {
                why = trouble(e).text
            } catch (e: IOException) {
                home.journal.add("Editing: ${Journal.brief(e)}")
                why = R.string.editing_failed
            } catch (_: OutOfMemoryError) {
                home.journal.add("Editing: no memory")
                why = R.string.retouch_memory
            }
            _state.update { it.copy(phase = null, stops = false, trouble = why, note = said) }
            if (why == null && !halted && !closed) {
                working = null
                then()
            }
        }
    }

    /** The mark of the photo in Studio, where it gets opened first. */
    private suspend fun ready(studio: Studio): String {
        job?.let { return it }
        masks.keys.retainAll { it.isEmpty() }       // the marks of patches start anew, the foreground of the photo is still where it was
        val focus = _edit.value.focus
        if (focus != null) return send(studio, focus)
        val local = item.local
        if (local != null) _state.update { it.copy(phase = R.string.retouch_studio_send) }
        // the mark has to be known even when the page is left meanwhile, otherwise the photo would stay open in Studio
        return ask {
            val mark = if (local != null) studio.editSend(local.file, { halted || closed }) { p -> _state.update { it.copy(part = p) } }
            else studio.editOpen(item.id, home.pairing?.who?.serial.orEmpty())
            job = mark
            if (closed) leave()
            mark
        }.also { wait(studio, it, Step.OPEN, R.string.retouch_studio_load) }
    }

    /** Studio cannot focus by itself what it gets from the device, so it is sent the photo as it is now. */
    private suspend fun send(studio: Studio, focus: Focus): String {
        val dir = File(home.context.cacheDir, "focused")
        _state.update { it.copy(phase = R.string.retouch_load) }
        return try {
            ask {
                dir.deleteRecursively()
                dir.mkdirs()
                val (source, turn) = bring(item, dir)
                _state.update { it.copy(phase = R.string.retouch_draw) }
                val made = make(item, Retouch(focus = focus), null, null, source, turn, dir).first
                if (halted || closed) throw Halted()
                _state.update { it.copy(phase = R.string.retouch_studio_send) }
                val mark = studio.editSend(Made(made, made.mime), { halted || closed }) { p -> _state.update { it.copy(part = p) } }
                job = mark
                if (closed) leave()
                mark
            }.also { wait(studio, it, Step.OPEN, R.string.retouch_studio_load) }
        } finally {
            withContext(NonCancellable + Dispatchers.IO) { dir.deleteRecursively() }
        }
    }

    /** Waits until the [step] is done. */
    private suspend fun wait(studio: Studio, mark: String, step: Step, label: Int): Edited {
        var silent = 0
        while (true) {
            if (halted) throw Halted()
            val s = try {
                ask { studio.editState(mark, step) }.also { silent = 0 }
            } catch (e: DeviceException) {
                if (e.status != 0 || ++silent > 5) throw e      // a moment without the Wi-Fi is not the end of the work
                null
            }
            when (s?.phase) {
                "done" -> return s
                "stopped" -> throw Halted()
                null -> {}
                else -> _state.update { it.copy(phase = PHASES[s.phase] ?: label, part = s.part) }
            }
            delay(1000)
        }
    }

    private suspend fun <T> fetch(what: (File) -> Unit, read: (File) -> T): T = ask {
        val file = File.createTempFile("mask", ".png", home.context.cacheDir)
        try {
            what(file)
            read(file)
        } finally {
            file.delete()
        }
    }

    private suspend fun front(studio: Studio): Bitmap {
        val mark = ready(studio)
        val on = used
        ask { studio.editFront(mark, on) }
        wait(studio, mark, Step.FRONT, R.string.retouch_studio_find)
        return fetch({ studio.editMask(mark, it) }) { file ->
            val size = BitmapFactory.Options().apply { inJustDecodeBounds = true }
            BitmapFactory.decodeFile(file.path, size)
            var less = 1
            while (maxOf(size.outWidth, size.outHeight) / less > MASK) less *= 2
            BitmapFactory.decodeFile(file.path, BitmapFactory.Options().apply { inSampleSize = less }) ?: throw IOException("Not a mask")
        }.also { masks[on] = it }
    }

    fun find() = work(null) { studio ->
        val mask = front(studio)
        _state.update { it.copy(mask = mask) }
    }

    /** Has a patch painted and puts it on the photo in place of the last [instead] ones. */
    private fun patch(step: Step, label: Int, note: Int, instead: Int = 0, paint: List<Line> = emptyList(), start: (Studio, String, List<Int>) -> Unit) = work(note) { studio ->
        val mark = ready(studio)
        val kept = _edit.value.patches.dropLast(instead)
        val new = try {
            ask { start(studio, mark, kept.map { it.id }) }
            wait(studio, mark, step, label).patch?.copy(paint = paint) ?: throw IOException("No patch")
        } catch (e: DeviceException) {
            if (step != Step.PAINT) throw e
            throw if (e.status == 400) EditingFailed("old") else if (e is EditingFailed && e.why == "bare") EditingFailed("bare_paint") else e
        }
        _state.update { it.copy(phase = R.string.retouch_studio_fetch, part = 0f, stops = false) }
        ask {
            patches.mkdirs()
            studio.editPatch(mark, new.id, file(new))
        }
        if (step == Step.ERASE) {
            if (_state.value.stamp?.lines?.any { it in _lines.value } == true) stamped = new.id
            _lines.value = emptyList()
            _state.update { it.copy(stamp = null) }
        }
        val before = _state.value.mask
        _edit.update { it.copy(patches = kept + new) }
        relay()
        if (step == Step.PAINT && instead == 0) unink(all = true)
        if (before == null) return@work
        // only the colors have changed, so everything stays in its place
        if (step == Step.COLORS) masks[used] = before else refresh(studio)
    }

    private fun file(p: Patch) = patches.resolve("${p.id}.png")

    private val laying = Mutex()

    /** Focuses the photo and puts the patches on it again. */
    private suspend fun relay(faces: Boolean = true) {
        laying.withLock {
            val first = _state.value.first ?: return
            val photo = under(first)
            val on = _edit.value.patches
            base(first, if (on.isEmpty()) photo else ask { photo.copy(Bitmap.Config.ARGB_8888, true).also { lay(it, 0, on, ::read) } })
        }
        if (faces && _state.value.faces != null) faces()
    }

    private fun read(p: Patch, most: Long) = decode(ImageDecoder.createSource(file(p)), most)

    /** The mask belongs to the photo before the change, so without a new one there is none. */
    private suspend fun refresh(studio: Studio) {
        _state.update { it.copy(mask = null, stops = true) }
        val mask = masks[used] ?: front(studio)
        _state.update { it.copy(mask = mask) }
    }

    /** Covers the stamp of a phone or a camera with lines, so that it can be checked first. A date that the device lacks is not erased by itself. */
    fun findStamp(erase: Boolean = false) = work(null, { if (erase && _state.value.run { stamp?.lines?.isNotEmpty() == true && days.isEmpty() }) erase() }) { studio ->
        _state.update { it.copy(stamp = null) }
        val mark = ready(studio)
        val on = used
        ask { studio.editStamp(mark, on) }
        val found = wait(studio, mark, Step.STAMP, R.string.stamp_run).stamp ?: throw IOException("No answer")
        _lines.update { old -> old.filter { it !in found.lines } + found.lines }
        _state.update { it.copy(stamp = found, days = found.days) }
    }

    /** The date from the photo was used. */
    fun dated() = _state.update { it.copy(days = emptyList()) }

    /** What the user says about the stamp; Studio remembers it for the phone and for itself. */
    private suspend fun tell(erased: Boolean): Boolean {
        val studio = home.studio.value ?: return false
        return try {
            ask { studio.stampMark(item.id, erased, home.pairing?.who?.serial.orEmpty()) }
            true
        } catch (e: DeviceException) {
            home.journal.add("Stamps: ${Journal.brief(e)}")
            if (!erased) _state.update { it.copy(trouble = trouble(e).text) }
            false
        }
    }

    fun noStamp(then: () -> Unit) = scope.launch {
        if (tell(erased = false) && !closed) then()
    }

    fun erase() {
        val what = _lines.value
        if (what.isNotEmpty()) patch(Step.ERASE, R.string.eraser_run, R.string.eraser_done) { studio, mark, after -> studio.editErase(mark, what, after) }
    }

    fun words(text: String, keep: Boolean, qwen: Boolean) = patch(Step.WORDS, R.string.words_run, R.string.words_done) { studio, mark, after -> studio.editWords(mark, text, keep, after, qwen) }

    /** Another try replaces the colors of the one before. */
    fun colors() = patch(Step.COLORS, R.string.colors_run, R.string.colors_done, if (_edit.value.patches.lastOrNull()?.colors == true) 1 else 0) { studio, mark, after -> studio.editColors(mark, after) }

    /** The last thing was made of a painting and nothing has been painted since, so another try would replace it. */
    fun again(e: Retouch = _edit.value) = e.paint.isEmpty() && e.patches.lastOrNull()?.paint.orEmpty().isNotEmpty()

    /** Studio makes a real thing of what is painted. */
    fun real(text: String) {
        val again = again()
        val what = _edit.value.run { if (again) patches.last().paint else paint }
        if (what.any { !it.ink.isNullOrEmpty() }) patch(Step.PAINT, R.string.real_run, R.string.real_done, if (again) 1 else 0, what) { studio, mark, after -> studio.editPaint(mark, what, text, after) }
    }

    /** Takes back the last thing that Studio painted. A painting it was made of comes back, so that it can be corrected. */
    fun unpatch() {
        if (_state.value.phase != null || _edit.value.patches.isEmpty()) return
        val had = _state.value.mask != null
        _edit.update { it.copy(patches = it.patches.dropLast(1), paint = it.patches.last().paint + it.paint) }
        val known = masks[used]
        _state.update { it.copy(mask = known, note = null, trouble = null) }
        if (had && known == null) work(null) { studio ->
            relay()
            refresh(studio)
        } else scope.launch { relay() }
    }

    fun stop() {
        halted = true
        val mark = job ?: return
        tell { it.editStop(mark) }
    }

    private fun tell(what: (Studio) -> Unit) {
        val studio = home.studio.value ?: return
        scope.launch(Dispatchers.IO) {
            try {
                what(studio)
            } catch (_: DeviceException) {
                // it was over already, or the computer is off
            }
        }
    }

    private fun leave() {
        val mark = job ?: return
        job = null
        tell { it.editClose(mark) }
    }

    /** The page is gone. A copy that is just being saved gets saved. */
    fun close() {
        closed = true
        drawing?.cancel()
        working?.cancel()
        leave()
        if (!_state.value.saving) scope.launch(Dispatchers.IO) { patches.deleteRecursively() }
    }

    // ---- saving ----
    /** Saves a new photo, [toDevice] or among the photos of this phone. */
    fun save(toDevice: Boolean, then: () -> Unit = {}) {
        val e = _edit.value
        val s = _state.value
        if (s.phase != null || same(e) || _lines.value.isNotEmpty()) return
        if (many) return saveAll(e, toDevice)
        _state.update { it.copy(phase = R.string.retouch_load, part = 0f, saving = true, trouble = null, note = null) }
        scope.launch {
            val (note, why) = put(item, e, mask(e, s.mask), s.other, toDevice)
            if (note != null) saved = e.copy(auto = null)
            // only a copy that is on the device counts, the original may go to the trash after it
            if (note != null && toDevice && item.local == null && e.patches.any { it.id == stamped }) tell(erased = true)
            _state.update { it.copy(phase = null, saving = false, note = note, trouble = why) }
            if (closed) {
                (note ?: why)?.let(say)
                withContext(Dispatchers.IO) { patches.deleteRecursively() }
            }
            else if (note != null) then()
            if (note != null && toDevice) withContext(Dispatchers.IO) { home.refresh() }
        }
    }

    /** One after another, with a rest in between. Ends after three failures in a row. */
    private fun saveAll(e: Retouch, toDevice: Boolean) {
        halted = false
        _state.update { it.copy(phase = R.string.retouch_load, part = 0f, saving = true, stops = true, trouble = null, note = null, report = Report(0, items.size)) }
        scope.launch {
            var r = Report(0, items.size)
            var row = 0
            var why: Int? = null
            for ((n, one) in items.withIndex()) {
                if (halted || row >= 3) break
                if (n > 0) delay(1000)
                _state.update { it.copy(phase = R.string.retouch_load, part = n / items.size.toFloat(), report = r) }
                val own = try {
                    if (e.auto == null) e else preview(one).let { p -> withContext(Dispatchers.Default) { e.follow(p) } }
                } catch (x: IOException) {
                    home.journal.add("Retouch: ${Journal.brief(x)}")
                    null
                }
                if (own != null && own.same) {
                    r = r.copy(same = r.same + 1)
                    row = 0
                    continue
                }
                val (note, bad) = if (own == null) null to R.string.retouch_no_photo else put(one, own, null, null, toDevice)
                if (note != null) row = 0 else row++
                r = if (note != null) r.copy(done = r.done + 1) else r.copy(failed = r.failed + 1)
                bad?.let { why = it }
                if (bad == R.string.retouch_busy) break
            }
            if (r.done + r.same == items.size) saved = e.copy(auto = null)
            _state.update { it.copy(phase = null, saving = false, stops = false, trouble = why, report = r.copy(over = true)) }
            if (closed) say(if (r.failed == 0 && r.done + r.same == items.size) R.string.retouch_all_saved else R.string.retouch_not_all)
            if (r.done > 0 && toDevice) withContext(Dispatchers.IO) { home.refresh() }
        }
    }

    /** Makes and saves one photo. Returns what to say, either about the success or about the failure. */
    private suspend fun put(one: Item, e: Retouch, mask: Bitmap?, other: Bitmap?, toDevice: Boolean): Pair<Int?, Int?> {
        val link = home.link.value
        if (link == null && one.local == null) return null to R.string.retouch_failed
        val dir = File(home.context.cacheDir, "retouch")
        fun phase(what: Int) = _state.update { it.copy(phase = what) }
        return try {
            withContext(Dispatchers.IO) {
                dir.deleteRecursively()
                dir.mkdirs()
                val (source, turn) = bring(one, dir)
                phase(R.string.retouch_draw)
                val (made, smaller) = make(one, e, mask, other, source, turn, dir)
                phase(R.string.retouch_send)
                val spot = if (one.local == null) link!!.library.spot(one.id) else null
                if (e.behind != Behind.CUT) dress(made, source, one.shot, spot)
                if (toDevice) {
                    home.put(Made(made, made.mime), one.shot?.let { Dates.fromWall(it) } ?: 0) ?: return@withContext null to R.string.retouch_busy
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
    }

    /** The original in a file, and by how many degrees it is to be turned. */
    private fun bring(one: Item, dir: File): Pair<File, Int> {
        val source = dir.resolve("original")
        return source to (one.local?.let { l -> l.file.open().use { from -> source.outputStream().use { from.copyTo(it) } }; 0 }
            ?: (home.link.value ?: throw IOException("No device")).turner.original(one.id, source) { false })
    }

    private val File.mime get() = if (extension == "png") "image/png" else "image/jpeg"

    /** Makes the file, and says whether it had to be smaller than the original because of the memory. */
    private fun make(one: Item, e: Retouch, mask: Bitmap?, other: Bitmap?, source: File, turn: Int, dir: File): Pair<File, Boolean> {
        val memory = ActivityManager.MemoryInfo().also { home.context.getSystemService(ActivityManager::class.java).getMemoryInfo(it) }
        // the photo and the result or a patch, with something left for the rest
        val most = ((memory.availMem - memory.threshold) / 12).coerceIn(LEAST, MOST)
        var full = 0L
        val photo = if (e.focus == null) decode(ImageDecoder.createSource(source), most) { full = it } else {
            val file = Made(source, "image/jpeg")
            val deep = file.deep() ?: throw IOException("The original has no depth")
            // besides the picture there are 10 bytes for each of its points while it is being blurred
            val heap = Runtime.getRuntime().run { maxMemory() - totalMemory() + freeMemory() } / 14
            decode(ImageDecoder.createSource(ByteBuffer.wrap(file.plain(deep))), minOf(most, maxOf(heap, LEAST))) { full = it }.also { refocus(it, deep.depth, e.focus) }
        }
        val smaller = photo.width.toLong() * photo.height < full * .98
        if (e.patches.isNotEmpty()) lay(photo, turn, e.patches, ::read)
        val side = turn % 180 != 0
        val width = if (side) photo.height else photo.width
        val height = if (side) photo.width else photo.height
        val long = maxOf(width, height)
        val back = if (e.behind == Behind.NOTHING || mask == null) null else {
            val k = minOf(1f, SAVED_LAYERS / long.toFloat())
            val upright = Leveled(width.toFloat() / height, 0f)
            val small = render(photo, turn, Retouch(), upright.whole, null, maxOf(1, (width * k).roundToInt()), maxOf(1, (height * k).roundToInt()))
            backdrop(small, mask, e.blur.takeIf { e.behind == Behind.BLUR }, other, SAVED_LAYERS)
        }
        beautify(photo, turn, e.beauty)
        val frame = e.cut ?: (width.toFloat() / height).let { Leveled(it, e.angle).largest(e.shape.of(it) ?: it) }
        val out = render(photo, turn, e, frame, back, maxOf(1, (frame.width * long).roundToInt()), maxOf(1, (frame.height * long).roundToInt()))
        val png = e.behind == Behind.CUT
        val name = one.name.substringAfterLast('/').substringAfterLast('\\').substringBeforeLast('.').replace(Regex("_(upraveno|edited)$"), "").ifBlank { "${one.id}" }
        val file = dir.resolve(name + "_" + home.context.getString(R.string.retouch_file) + if (png) ".png" else ".jpg")
        file.outputStream().use { if (!out.compress(if (png) Bitmap.CompressFormat.PNG else Bitmap.CompressFormat.JPEG, 94, it)) throw IOException("Not saved") }
        return file to smaller
    }

    private companion object {
        const val SHOWN = 1400
        const val LOOK = 160
        const val HEAD = 220
        const val LAYERS = 600
        const val SAVED_LAYERS = 1000
        const val MASK = 2048
        const val OTHER = 8_000_000L
        const val LEAST = 2_000_000L
        const val MOST = 60_000_000L
        val turns = AtomicInteger()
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
val Retouch.same get() = paint.none { !it.ink.isNullOrEmpty() } && beauty.all { it.look.plain } && focus == null && tune.plain && angle == 0f && cut == null && behind == Behind.NOTHING && patches.isEmpty() && (shape == Shape.FREE || shape == Shape.ORIGINAL)

private fun Bitmap.fit(size: Int): Bitmap {
    val k = size / maxOf(width, height).toFloat()
    val b = if (config == Bitmap.Config.ARGB_8888) this else copy(Bitmap.Config.ARGB_8888, false)
    return if (k >= 1) b else Bitmap.createScaledBitmap(b, maxOf(1, (width * k).roundToInt()), maxOf(1, (height * k).roundToInt()), true)
}

private val EditingFailed.text get() = when (why) {
    "no_ai" -> R.string.repair_no_ai
    "format" -> R.string.retouch_studio_format
    "large" -> R.string.editing_large
    "gone" -> R.string.editing_gone
    "old" -> R.string.editing_old
    "busy" -> R.string.editing_busy
    "much" -> R.string.editing_much
    "naked" -> R.string.editing_naked
    "child" -> R.string.editing_child
    "bare" -> R.string.editing_bare
    "bare_paint" -> R.string.real_bare
    "describe" -> R.string.real_describe
    "memory" -> R.string.repair_memory
    "download" -> R.string.editing_download
    else -> R.string.editing_failed
}
