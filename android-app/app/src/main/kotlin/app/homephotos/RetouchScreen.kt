package app.homephotos

import android.graphics.Bitmap
import androidx.activity.compose.BackHandler
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.PickVisualMediaRequest
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.foundation.Canvas
import androidx.compose.foundation.Image
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.gestures.awaitEachGesture
import androidx.compose.foundation.gestures.awaitFirstDown
import androidx.compose.foundation.gestures.calculateCentroid
import androidx.compose.foundation.gestures.calculatePan
import androidx.compose.foundation.gestures.calculateZoom
import androidx.compose.foundation.gestures.detectDragGestures
import androidx.compose.foundation.gestures.detectTapGestures
import androidx.compose.foundation.horizontalScroll
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.RowScope
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.imePadding
import androidx.compose.foundation.layout.navigationBarsPadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.lazy.LazyRow
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.selection.selectable
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.Button
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.FilterChip
import androidx.compose.material3.FilterChipDefaults
import androidx.compose.material3.LinearProgressIndicator
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.PrimaryScrollableTabRow
import androidx.compose.material3.Slider
import androidx.compose.material3.Tab
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableFloatStateOf
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.produceState
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberUpdatedState
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.draw.clipToBounds
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.geometry.Rect
import androidx.compose.ui.geometry.Size
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.CompositingStrategy
import androidx.compose.ui.graphics.FilterQuality
import androidx.compose.ui.graphics.Path
import androidx.compose.ui.graphics.StrokeCap
import androidx.compose.ui.graphics.StrokeJoin
import androidx.compose.ui.graphics.asImageBitmap
import androidx.compose.ui.graphics.drawscope.DrawScope
import androidx.compose.ui.graphics.drawscope.Stroke
import androidx.compose.ui.graphics.drawscope.clipRect
import androidx.compose.ui.graphics.graphicsLayer
import androidx.compose.ui.graphics.toArgb
import androidx.compose.ui.input.pointer.PointerInputScope
import androidx.compose.ui.input.pointer.pointerInput
import androidx.compose.ui.input.pointer.positionChange
import androidx.compose.ui.input.pointer.positionChanged
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.platform.LocalSoftwareKeyboardController
import androidx.compose.ui.res.pluralStringResource
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.unit.IntOffset
import androidx.compose.ui.unit.IntSize
import androidx.compose.ui.unit.dp
import androidx.core.graphics.toColorInt
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import app.homephotos.core.Beauty
import app.homephotos.core.Behind
import app.homephotos.core.Care
import app.homephotos.core.Cut
import app.homephotos.core.DeviceException
import app.homephotos.core.Focus
import app.homephotos.core.Item
import app.homephotos.core.Leveled
import app.homephotos.core.Line
import app.homephotos.core.Lipstick
import app.homephotos.core.Style
import app.homephotos.core.Tint
import app.homephotos.core.Tune
import kotlin.math.abs
import kotlin.math.hypot
import kotlin.math.roundToInt
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext

private enum class Part(val title: Int) { LOOK(R.string.retouch_look), FACE(R.string.portrait), FOCUS(R.string.focus), TUNE(R.string.retouch_tune), CUT(R.string.retouch_cut), BACK(R.string.retouch_back), PAINT(R.string.paint), ERASE(R.string.eraser), WORDS(R.string.words), COLORS(R.string.colors) }

/** Prepared words: a button, what it writes and whether the foreground stays. */
private val IDEAS = listOf(Triple(R.string.idea_winter, R.string.idea_winter_text, true), Triple(R.string.idea_autumn, R.string.idea_autumn_text, true), Triple(R.string.idea_night, R.string.idea_night_text, true),
    Triple(R.string.idea_watercolor, R.string.idea_watercolor_text, false), Triple(R.string.idea_comic, R.string.idea_comic_text, false), Triple(R.string.idea_oil, R.string.idea_oil_text, false))
private const val LONGEST = 400

private val Tint.title get() = when (this) {
    Tint.NONE -> R.string.tint_none
    Tint.VIVID -> R.string.tint_vivid
    Tint.FILM -> R.string.tint_film
    Tint.WARM -> R.string.tint_warm
    Tint.COOL -> R.string.tint_cool
    Tint.FADED -> R.string.tint_faded
    Tint.SEPIA -> R.string.tint_sepia
    Tint.GRAY -> R.string.tint_gray
    Tint.DRAMA -> R.string.tint_drama
}

private val Style.title get() = when (this) {
    Style.NONE -> R.string.style_none
    Style.NATURAL -> R.string.style_natural
    Style.FRESH -> R.string.style_fresh
    Style.SOFT -> R.string.style_soft
    Style.DAY -> R.string.style_day
    Style.EVENING -> R.string.style_evening
}

private val Care.title get() = when (this) {
    Care.SMOOTH -> R.string.care_smooth
    Care.SPOTS -> R.string.care_spots
    Care.SHINE -> R.string.care_shine
    Care.UNDER -> R.string.care_under
    Care.EYES -> R.string.care_eyes
    Care.TEETH -> R.string.care_teeth
    Care.GLOW -> R.string.care_glow
    Care.LIPS -> R.string.care_lips
    Care.CHEEKS -> R.string.care_cheeks
    Care.LIDS -> R.string.care_lids
}

private val Lipstick.title get() = when (this) {
    Lipstick.NUDE -> R.string.lips_nude
    Lipstick.ROSE -> R.string.lips_rose
    Lipstick.CORAL -> R.string.lips_coral
    Lipstick.RED -> R.string.lips_red
    Lipstick.BERRY -> R.string.lips_berry
}

private val INKS = listOf("#ffffff" to R.string.ink_white, "#111111" to R.string.ink_black, "#8a8d95" to R.string.ink_gray, "#e53935" to R.string.ink_red, "#fb8c00" to R.string.ink_orange,
    "#fdd835" to R.string.ink_yellow, "#43a047" to R.string.ink_green, "#1e88e5" to R.string.ink_blue, "#8e24aa" to R.string.ink_purple, "#f48fb1" to R.string.ink_pink, "#6d4c41" to R.string.ink_brown,
    "#e0ac84" to R.string.ink_skin)
private const val THING = 200

private val COLORS = listOf(Color.White, Color(0xFFE9E4DA), Color(0xFFBFC5CE), Color.Black, Color(0xFF26364D), Color(0xFF7FA8D1), Color(0xFF6F9A7B), Color(0xFFE8C46A), Color(0xFFD98C7A), Color(0xFFB48EAD))

@Composable
fun RetouchScreen(model: Model, work: PhotoWork, walk: Walk? = null) = Column(Modifier.fillMaxSize().imePadding()) {
    val item by work.shown.collectAsStateWithLifecycle()
    val lines by work.lines.collectAsStateWithLifecycle()
    var brush by rememberSaveable { mutableIntStateOf(14) }
    var add by rememberSaveable { mutableStateOf<Boolean?>(null) }
    var ink by rememberSaveable { mutableStateOf("#e53935") }
    var rub by rememberSaveable { mutableStateOf(false) }
    val s by work.state.collectAsStateWithLifecycle()
    val edit by work.edit.collectAsStateWithLifecycle()
    var part by rememberSaveable { mutableStateOf(if (walk != null) Part.ERASE else Part.LOOK) }
    var ask by remember { mutableStateOf(false) }
    fun leave() {
        if (work.changed && !s.saving) ask = true else model.back()
    }
    BackHandler(onBack = ::leave)
    val masking = part == Part.BACK && add != null && s.mask != null
    LaunchedEffect(part, masking) { work.framing.value = part == Part.CUT; work.masking.value = masking }

    Header(if (work.many) pluralStringResource(R.plurals.retouch_many, work.items.size, work.items.size) else stringResource(R.string.retouch), ::leave) {
        TextButton(work::startOver, enabled = (edit != Retouch() || lines.isNotEmpty()) && s.phase == null) { Text(stringResource(R.string.retouch_reset)) }
    }
    Box(Modifier.fillMaxWidth().weight(1f).background(Color.Black), Alignment.Center) {
        val picture = s.picture
        when {
            picture != null -> Shown(work, picture, s, edit, part == Part.CUT, when {
                s.phase != null -> null
                part == Part.ERASE -> Brush(brush, RED)
                part == Part.PAINT -> if (rub) Brush(brush, Color(0x99FFFFFF), ink = "") else Brush(brush, Color(ink.toColorInt()), ink = ink)
                masking -> Brush(brush, if (add == true) GREEN else RED, add == true)
                else -> null
            }, if (part == Part.ERASE) lines else emptyList(), part == Part.FACE, part == Part.FOCUS && work.focusable(edit, s))
            s.trouble == null -> CircularProgressIndicator()
        }
        if (picture != null && (part == Part.LOOK || part == Part.TUNE)) {
            FilterChip(edit.auto != null, work::auto, { Text(stringResource(R.string.retouch_auto)) }, Modifier.align(Alignment.BottomEnd).padding(12.dp, 4.dp),
                colors = FilterChipDefaults.filterChipColors(containerColor = Color(0x99000000), labelColor = Color.White,
                    selectedContainerColor = MaterialTheme.colorScheme.primary, selectedLabelColor = MaterialTheme.colorScheme.onPrimary))
        }
    }
    s.phase?.let { phase ->
        Column(Modifier.padding(16.dp, 10.dp, 16.dp, 0.dp), Arrangement.spacedBy(6.dp)) {
            Text(stringResource(phase), style = MaterialTheme.typography.bodyMedium)
            Row(verticalAlignment = Alignment.CenterVertically) {
                if (s.part > 0 && s.part < 1) LinearProgressIndicator({ s.part }, Modifier.weight(1f)) else LinearProgressIndicator(Modifier.weight(1f))
                if (s.stops) TextButton(work::stop) { Text(stringResource(R.string.stop)) }
            }
        }
    }
    s.report?.let { r ->
        Text(listOfNotNull(stringResource(R.string.retouch_done, r.done, r.all), if (r.same > 0) stringResource(R.string.retouch_same, r.same) else null,
            if (r.failed > 0) stringResource(R.string.retouch_bad, r.failed) else null, if (r.over && r.done > 0) stringResource(R.string.retouch_originals) else null).joinToString(" "),
            Modifier.padding(16.dp, 10.dp, 16.dp, 0.dp), style = MaterialTheme.typography.bodyMedium)
    }
    (s.trouble ?: s.note)?.let {
        Text(stringResource(it), Modifier.padding(16.dp, 10.dp, 16.dp, 0.dp), if (s.trouble != null) MaterialTheme.colorScheme.error else MaterialTheme.colorScheme.primary,
            style = MaterialTheme.typography.bodyMedium)
    }
    if (s.photo == null) {
        if (s.trouble != null) OutlinedButton(work::open, Modifier.padding(16.dp).navigationBarsPadding()) { Text(stringResource(R.string.try_again)) }
        return@Column
    }
    if (work.many) Others(model, work, item, s.phase == null)
    val parts = if (work.many) listOf(Part.LOOK, Part.TUNE) else Part.entries.filter { it != Part.FOCUS || s.deep || part == it }
    PrimaryScrollableTabRow(parts.indexOf(part), edgePadding = 8.dp, minTabWidth = 72.dp) {
        parts.forEach { Tab(it == part, { part = it }, text = { Text(stringResource(it.title), maxLines = 1) }) }
    }
    // the same height for all parts, so that the photo does not jump
    Column(Modifier.height(196.dp).verticalScroll(rememberScrollState()).padding(vertical = 12.dp), Arrangement.spacedBy(8.dp)) {
        when (part) {
            Part.LOOK -> Looks(work, s, edit.tune)
            Part.FACE -> Faces(work, s, edit)
            Part.FOCUS -> Focusing(work, s, edit)
            Part.TUNE -> Tuning(work, edit.tune)
            Part.CUT -> Cutting(work, edit)
            Part.BACK -> if (connected(model)) Background(work, s, edit, brush, { brush = it }, add) { add = it }
            Part.PAINT -> Painting(model, work, s, edit, ink, { ink = it; rub = false }, rub, { rub = it }, brush) { brush = it }
            Part.ERASE -> if (connected(model)) Eraser(model, work, s, edit, lines.isNotEmpty(), brush) { brush = it }
            Part.WORDS -> if (connected(model)) Words(model, work, s, edit, lines.isEmpty())
            Part.COLORS -> if (connected(model)) Colors(work, s, edit, lines.isEmpty())
        }
    }
    if (walk != null) Column(Modifier.fillMaxWidth().navigationBarsPadding().padding(16.dp, 8.dp), Arrangement.spacedBy(4.dp)) {
        Text(stringResource(R.string.stamp_step, walk.at + 1, walk.photos.size), color = MaterialTheme.colorScheme.onSurfaceVariant, style = MaterialTheme.typography.bodySmall)
        Button({ work.save(toDevice = true) { model.next(walk) } }, Modifier.fillMaxWidth(), !work.same(edit) && s.phase == null && lines.isEmpty()) {
            Text(stringResource(if (walk.last) R.string.stamp_save else R.string.stamp_save_next))
        }
        Row(Modifier.fillMaxWidth(), Arrangement.SpaceBetween) {
            TextButton({ model.next(walk) }, enabled = !s.saving) { Text(stringResource(R.string.stamp_skip)) }
            TextButton({ work.noStamp { model.next(walk) } }, enabled = !s.saving) { Text(stringResource(R.string.stamp_no)) }
        }
    } else Row(Modifier.fillMaxWidth().navigationBarsPadding().padding(16.dp, 8.dp), Arrangement.spacedBy(8.dp)) {
        val ready = !work.same(edit) && s.phase == null && lines.isEmpty()
        val local = work.items.any { it.local != null } || edit.behind == Behind.CUT
        if (!local) Button({ work.save(toDevice = true) }, Modifier.weight(1f), ready) { Text(stringResource(R.string.retouch_to_device), maxLines = 1) }
        if (local) Button({ work.save(toDevice = false) }, Modifier.weight(1f), ready) { Text(stringResource(R.string.retouch_to_phone), maxLines = 1) }
        else OutlinedButton({ work.save(toDevice = false) }, Modifier.weight(1f), ready) { Text(stringResource(R.string.retouch_to_phone), maxLines = 1) }
    }
    if (ask) Ask(stringResource(R.string.retouch_leave), stringResource(R.string.retouch_leave_text), stringResource(R.string.retouch_leave_yes), { ask = false }) { model.back() }
}

/** Where a picture of this shape is on the screen. */
private fun fit(size: Size, ratio: Float, edge: Float = 0f): Rect {
    val room = Size(size.width - 2 * edge, size.height - 2 * edge)
    val w = minOf(room.width, room.height * ratio)
    return Rect(Offset((size.width - w) / 2, (size.height - w / ratio) / 2), Size(w, w / ratio))
}

private fun DrawScope.draw(b: Bitmap, at: Rect) = drawImage(b.asImageBitmap(), dstOffset = IntOffset(at.left.roundToInt(), at.top.roundToInt()),
    dstSize = IntSize(at.width.roundToInt(), at.height.roundToInt()), filterQuality = FilterQuality.Medium)

private val RED = Color(0xFFFF2B3A)
private val GREEN = Color(0xFF37D67A)

/** What a finger paints: [size] is in dp to each side. */
private data class Brush(val size: Int, val color: Color, val add: Boolean = false, val ink: String? = null)

/** The part of the photo inside of [c] is shown [at] this place of the screen. */
private class Spread(val at: Rect, val c: Cut, val level: Leveled) {
    fun place(p: Offset) = level.place(c.x + ((p.x - at.left) / at.width - .5f) * c.width, c.y + ((p.y - at.top) / at.height - .5f) * c.height)
    fun point(place: Pair<Float, Float>) = level.at(place).let { (x, y) -> Offset(at.left + ((x - c.x) / c.width + .5f) * at.width, at.top + ((y - c.y) / c.height + .5f) * at.height) }
    val scale = at.width / c.width
}

/**
 * The changed photo; holding a finger on it shows the original. While cutting, the frame can be moved and its corners pulled. With a [brush]
 * one finger paints, two always zoom and move.
 */
@Composable
private fun Shown(work: PhotoWork, picture: Bitmap, s: Retouched, edit: Retouch, cutting: Boolean, brush: Brush?, lines: List<Line>, faces: Boolean, aiming: Boolean) {
    var held by remember { mutableStateOf(false) }
    var zoom by remember(cutting, work.item.id) { mutableFloatStateOf(1f) }
    var shift by remember(cutting, work.item.id) { mutableStateOf(Offset.Zero) }
    var live by remember { mutableStateOf<Line?>(null) }
    val about = stringResource(when {
        cutting -> R.string.retouch_cut_text
        brush != null -> R.string.retouch_paint
        aiming -> R.string.focus_text
        else -> R.string.retouch_hold
    })
    val framed = cutting && s.whole
    val choosing by rememberUpdatedState(faces)
    val aims by rememberUpdatedState(aiming)
    val ratio by rememberUpdatedState(picture.width / picture.height.toFloat())
    fun place(size: Size, of: Float = ratio, z: Float = zoom, by: Offset = shift) = fit(size, of).let { r -> Rect(r.center + by - Offset(r.width, r.height) * (z / 2), r.size * z) }
    fun spread(size: Size) = work.edit.value.let { Spread(place(size), work.cut(it), Leveled(work.ratio, it.angle)) }
    fun move(size: Size, center: Offset, by: Float, pan: Offset) {
        val new = (zoom * by).coerceIn(1f, 8f)
        val middle = center - Offset(size.width / 2, size.height / 2)
        val to = (shift - middle) * (new / zoom) + middle + pan
        val r = fit(size, ratio)
        val x = ((r.width * new - size.width) / 2).coerceAtLeast(0f)
        val y = ((r.height * new - size.height) / 2).coerceAtLeast(0f)
        zoom = new
        shift = Offset(to.x.coerceIn(-x, x), to.y.coerceIn(-y, y))
    }
    Box(Modifier.fillMaxSize().clipToBounds()) {
        Canvas(Modifier.fillMaxSize().semantics { contentDescription = about }.then(if (cutting) Modifier.pointerInput(Unit) { frame(work) } else Modifier.pointerInput(brush == null, work.item.id) {
            if (brush == null) detectTapGestures(onTap = { tap ->
                if (choosing) spread(size.toSize()).place(tap).let { (x, y) ->
                    work.state.value.faces.orEmpty().withIndex().filter { (_, f) -> hypot(x - f.x, (y - f.y) / work.ratio) < .6f * f.size }.minByOrNull { (_, f) -> hypot(x - f.x, (y - f.y) / work.ratio) }?.let { work.face(it.index) }
                }
                if (aims) spread(size.toSize()).place(tap).let { (x, y) -> if (x in 0f..1f && y in 0f..1f) work.focus(x, y) }
            }, onDoubleTap = { move(size.toSize(), it, if (zoom > 1f) 0f else 3f, Offset.Zero) }, onLongPress = { held = true }, onPress = { tryAwaitRelease(); held = false })
        }.pointerInput(brush, work.item.id) {
            awaitEachGesture {
                val from = awaitFirstDown(requireUnconsumed = false).position
                val area = size.toSize()
                val points = mutableListOf(from)
                var two = false
                fun line(): Line? = brush?.let { b -> spread(area).let { on -> Line((b.size.dp.toPx() / on.scale).coerceIn(.001f, .9f), points.map(on::place), b.add, b.ink) } }
                live = line()
                do {
                    val e = awaitPointerEvent()
                    if (e.changes.count { it.pressed } > 1) {
                        two = true
                        live = null
                        val center = e.calculateCentroid(useCurrent = false)
                        if (center != Offset.Unspecified) move(area, center, e.calculateZoom(), e.calculatePan())
                        e.changes.forEach { if (it.positionChanged()) it.consume() }
                    } else if (!two) {
                        val now = e.changes[0]
                        if (brush != null) {
                            if ((now.position - points.last()).getDistance() > 3f) {
                                points += now.position
                                live = line()
                            }
                            now.consume()
                        } else if (zoom > 1f && now.positionChanged()) {
                            move(area, now.position, 1f, now.positionChange())
                            now.consume()
                        }
                    }
                } while (e.changes.any { it.pressed })
                val painted = live
                live = null
                // far outside of the photo there is nothing to paint
                painted?.copy(points = painted.points.filter { (x, y) -> x in -.5f..1.5f && y in -.5f..1.5f })?.takeIf { it.points.isNotEmpty() }?.let(work::paint)
            }
        })) {
            val before = held && !cutting
            val shown = if (before) s.first ?: picture else picture
            val at = if (framed) fit(size, ratio, EDGE.toPx()) else place(size, shown.width / shown.height.toFloat())
            if (edit.behind == Behind.CUT && !before) squares(at)
            draw(shown, at)
            if (framed) frame(work.cut(edit), at, Leveled(work.ratio, edit.angle).whole)
        }
        val chosen = s.faces?.takeIf { faces && !held && it.size > 1 }?.getOrNull(s.face)
        if (chosen != null) Canvas(Modifier.fillMaxSize()) {
            val on = spread(size)
            // the longer side of the photo is 1
            val r = .6f * chosen.size * minOf(1f, work.ratio) * on.scale
            drawCircle(Color(0x80000000), r, on.point(chosen.x to chosen.y), style = Stroke(4.dp.toPx()))
            drawCircle(Color.White, r, on.point(chosen.x to chosen.y), style = Stroke(2.dp.toPx()))
        }
        val sharp = edit.focus?.takeIf { aiming && !held && it.blur > 0 }
        if (sharp?.x != null && sharp.y != null) Canvas(Modifier.fillMaxSize()) {
            val at = spread(size).point(sharp.x!! to sharp.y!!)
            drawCircle(Color(0x80000000), 18.dp.toPx(), at, style = Stroke(4.dp.toPx()))
            drawCircle(Color.White, 18.dp.toPx(), at, style = Stroke(2.dp.toPx()))
        }
        // painted lines that the picture does not have yet
        val fresh = edit.paint.takeIf { it.size > s.inked.size && it.subList(0, s.inked.size) == s.inked }?.drop(s.inked.size).orEmpty() + listOfNotNull(live?.takeIf { it.ink != null })
        if (!held && !cutting && fresh.isNotEmpty()) Canvas(Modifier.fillMaxSize()) {
            val on = spread(size)
            clipRect(on.at.left, on.at.top, on.at.right, on.at.bottom) {
                fresh.forEach { l -> line(l, on, if (l.ink.isNullOrEmpty()) Color(0x99FFFFFF) else Color(l.ink!!.toColorInt())) }
            }
        } else if (!held && !cutting && (lines.isNotEmpty() || live != null)) Canvas(Modifier.fillMaxSize().graphicsLayer { alpha = .55f; compositingStrategy = CompositingStrategy.Offscreen }) {
            val on = spread(size)
            (lines + listOfNotNull(live)).forEach { l -> line(l, on, if (live != null && brush != null) brush.color else RED) }
        }
    }
}

private fun DrawScope.line(l: Line, on: Spread, color: Color) {
    val path = Path().apply { l.points.map(on::point).forEachIndexed { n, p -> if (n == 0) { moveTo(p.x, p.y); lineTo(p.x + .1f, p.y) } else lineTo(p.x, p.y) } }
    drawPath(path, color, style = Stroke(2 * l.r * on.scale, cap = StrokeCap.Round, join = StrokeJoin.Round))
}

/** Moving the frame and pulling its corners. */
private suspend fun PointerInputScope.frame(work: PhotoWork) {
    val edge = EDGE.toPx()
    fun scale() = Leveled(work.ratio, work.edit.value.angle).whole.let { fit(size.toSize(), it.width / it.height, edge).width / it.width }
    var corner: Pair<Int, Int>? = null
    detectDragGestures(onDragStart = { at ->
        val c = work.cut()
        val k = scale()
        val x = (at.x - size.width / 2f) / k - c.x
        val y = (at.y - size.height / 2f) / k - c.y
        val near = 32.dp.toPx() / k
        // of a small frame the middle stays free for moving
        val close = abs(abs(x) - c.width / 2) < minOf(near, c.width / 3) || abs(x) > c.width / 2 && abs(x) - c.width / 2 < near
        val level = abs(abs(y) - c.height / 2) < minOf(near, c.height / 3) || abs(y) > c.height / 2 && abs(y) - c.height / 2 < near
        corner = if (close && level) (if (x < 0) -1 else 1) to (if (y < 0) -1 else 1) else null
    }) { change, by ->
        change.consume()
        val k = scale()
        corner?.let { (sx, sy) -> work.pull(sx, sy, by.x / k, by.y / k) } ?: work.move(by.x / k, by.y / k)
    }
}

private val EDGE = 20.dp
private fun IntSize.toSize() = Size(width.toFloat(), height.toFloat())

/** What is under them is empty. */
private fun DrawScope.squares(at: Rect) {
    val side = 10.dp.toPx()
    drawRect(Color(0xFFC4C6CC), at.topLeft, at.size)
    for (y in 0..(at.height / side).toInt()) for (x in (y % 2)..(at.width / side).toInt() step 2) {
        val from = at.topLeft + Offset(x * side, y * side)
        drawRect(Color(0xFF8A8D95), from, Size(minOf(side, at.right - from.x).coerceAtLeast(0f), minOf(side, at.bottom - from.y).coerceAtLeast(0f)))
    }
}

private fun DrawScope.frame(c: Cut, at: Rect, whole: Cut) {
    val k = at.width / whole.width
    val r = Rect(at.center + Offset((c.x - c.width / 2) * k, (c.y - c.height / 2) * k), Size(c.width * k, c.height * k))
    val dark = Color(0x99000000)
    drawRect(dark, Offset.Zero, Size(size.width, r.top))
    drawRect(dark, Offset(0f, r.bottom), Size(size.width, size.height - r.bottom))
    drawRect(dark, Offset(0f, r.top), Size(r.left, r.height))
    drawRect(dark, Offset(r.right, r.top), Size(size.width - r.right, r.height))
    val thin = 1.dp.toPx()
    for (n in 1..2) {
        val x = r.left + r.width * n / 3
        val y = r.top + r.height * n / 3
        drawLine(Color(0x66FFFFFF), Offset(x, r.top), Offset(x, r.bottom), thin)
        drawLine(Color(0x66FFFFFF), Offset(r.left, y), Offset(r.right, y), thin)
    }
    drawRect(Color.White, r.topLeft, r.size, style = Stroke(1.5.dp.toPx()))
    val wide = 4.dp.toPx()
    val arm = minOf(20.dp.toPx(), r.width / 3, r.height / 3)
    for ((x, sx) in listOf(r.left to 1, r.right to -1)) for ((y, sy) in listOf(r.top to 1, r.bottom to -1)) {
        drawLine(Color.White, Offset(x - sx * wide / 2, y), Offset(x + sx * arm, y), wide)
        drawLine(Color.White, Offset(x, y - sy * wide / 2), Offset(x, y + sy * arm), wide)
    }
}

@Composable
private fun Hint(text: Int) = Text(stringResource(text), Modifier.padding(horizontal = 16.dp), MaterialTheme.colorScheme.onSurfaceVariant, style = MaterialTheme.typography.bodySmall)

@Composable
private fun Looks(work: PhotoWork, s: Retouched, tune: Tune) {
    Row(Modifier.horizontalScroll(rememberScrollState()).padding(horizontal = 16.dp), Arrangement.spacedBy(10.dp)) {
        s.looks.forEach { (tint, picture) ->
            val on = tint == tune.tint
            Column(Modifier.width(76.dp).selectable(on, role = Role.RadioButton) { work.tune { it.copy(tint = tint, strength = 100) } }, Arrangement.spacedBy(4.dp), Alignment.CenterHorizontally) {
                Image(remember(picture) { picture.asImageBitmap() }, null, Modifier.size(76.dp).clip(RoundedCornerShape(10.dp))
                    .then(if (on) Modifier.border(3.dp, MaterialTheme.colorScheme.primary, RoundedCornerShape(10.dp)) else Modifier), contentScale = ContentScale.Crop)
                Text(stringResource(tint.title), color = if (on) MaterialTheme.colorScheme.primary else Color.Unspecified, maxLines = 1, style = MaterialTheme.typography.labelMedium)
            }
        }
    }
    if (tune.tint != Tint.NONE) Slide(R.string.retouch_strength, tune.strength, 0, 100, 100) { v -> work.tune { it.copy(strength = v) } }
    else Hint(R.string.retouch_hold)
}

/** Done by the phone alone. Nothing is put on by itself, because the app does not know who is a child. */
@Composable
private fun Faces(work: PhotoWork, s: Retouched, edit: Retouch) {
    LaunchedEffect(s.photo) { if (s.faces == null) work.faces() }
    val faces = s.faces
    if (faces == null) {
        Hint(R.string.portrait_search)
        LinearProgressIndicator(Modifier.fillMaxWidth().padding(16.dp))
        return
    }
    if (faces.isEmpty()) return Hint(R.string.portrait_nobody)
    val look = work.beauty(edit, s)
    if (faces.size > 1) {
        FlowRow(Modifier.padding(horizontal = 16.dp), Arrangement.spacedBy(8.dp), Arrangement.spacedBy(8.dp)) {
            s.heads.forEachIndexed { n, head ->
                val on = n == s.face
                val name = stringResource(R.string.portrait_face, n + 1)
                Image(remember(head) { head.asImageBitmap() }, name, Modifier.size(44.dp).clip(CircleShape).border(if (on) 3.dp else 1.dp, if (on) MaterialTheme.colorScheme.primary else MaterialTheme.colorScheme.outline, CircleShape)
                    .selectable(on, role = Role.RadioButton) { work.face(n) }, contentScale = ContentScale.Crop)
            }
        }
    }
    Row(Modifier.horizontalScroll(rememberScrollState()).padding(horizontal = 16.dp), Arrangement.spacedBy(10.dp)) {
        Style.entries.forEach { style ->
            val on = style == look.style
            Column(Modifier.width(76.dp).selectable(on, role = Role.RadioButton) { work.beauty { Beauty.of(style, it.strength.takeIf { v -> v > 0 } ?: Beauty.START) } }, Arrangement.spacedBy(4.dp), Alignment.CenterHorizontally) {
                val frame = Modifier.size(76.dp).clip(RoundedCornerShape(10.dp)).background(MaterialTheme.colorScheme.surfaceVariant)
                    .then(if (on) Modifier.border(3.dp, MaterialTheme.colorScheme.primary, RoundedCornerShape(10.dp)) else Modifier)
                s.styles[style]?.let { b -> Image(remember(b) { b.asImageBitmap() }, null, frame, contentScale = ContentScale.Crop) } ?: Box(frame)
                Text(stringResource(style.title), color = if (on) MaterialTheme.colorScheme.primary else Color.Unspecified, maxLines = 2, textAlign = TextAlign.Center, style = MaterialTheme.typography.labelMedium)
            }
        }
    }
    if (look.care.isNotEmpty()) {
        Slide(R.string.portrait_strength, look.strength, 0, 100, Beauty.START) { v -> work.beauty { it.copy(strength = v) } }
        if (faces.size > 1) {
            OutlinedButton(work::beautyForAll, Modifier.padding(horizontal = 16.dp)) { Text(stringResource(R.string.portrait_all)) }
            if (look.makeup) Hint(R.string.portrait_all_text)
        }
    }
    if (faces.size > 1) Hint(R.string.portrait_choose)
    if (!faces[s.face].eyes) Hint(R.string.portrait_eyes)
    var fine by rememberSaveable { mutableStateOf(false) }
    FilterChip(fine, { fine = !fine }, { Text(stringResource(R.string.portrait_fine)) }, Modifier.padding(horizontal = 16.dp))
    if (fine) Care.entries.forEach { c ->
        if (c == Care.LIPS) Text(stringResource(R.string.portrait_makeup), Modifier.padding(horizontal = 16.dp), style = MaterialTheme.typography.titleSmall)
        Slide(c.title, look[c], 0, 100, 0) { v -> work.beauty { it.with(c, v) } }
        if (c == Care.LIPS) FlowRow(Modifier.padding(horizontal = 16.dp), Arrangement.spacedBy(10.dp)) {
            Lipstick.entries.forEach { stick ->
                val on = look[Care.LIPS] > 0 && look.lipstick == stick
                val name = stringResource(stick.title)
                Box(Modifier.size(40.dp).clip(CircleShape).background(Color(0xff000000 or stick.color.toLong())).border(if (on) 3.dp else 1.dp, if (on) MaterialTheme.colorScheme.primary else MaterialTheme.colorScheme.outline, CircleShape)
                    .selectable(on, role = Role.RadioButton) { work.beauty { (if (it[Care.LIPS] == 0) it.with(Care.LIPS, 60) else it).copy(lipstick = stick) } }.semantics { contentDescription = name })
            }
        }
    }
    Hint(R.string.portrait_text)
}

/** Only for portraits where the phone kept the depth and the picture without blur. Done by the phone alone. */
@Composable
private fun Focusing(work: PhotoWork, s: Retouched, edit: Retouch) {
    LaunchedEffect(s.deep) { work.sharpen() }
    if (s.sharp == null) {
        Hint(if (s.blind) R.string.focus_failed else R.string.focus_load)
        if (s.blind) OutlinedButton(work::sharpen, Modifier.padding(horizontal = 16.dp)) { Text(stringResource(R.string.try_again)) }
        else LinearProgressIndicator(Modifier.fillMaxWidth().padding(16.dp))
        return
    }
    if (edit.patches.isNotEmpty()) {
        Hint(R.string.focus_locked)
        return Buttons { Unpatch(work, s, edit) }
    }
    val f = edit.focus
    Hint(R.string.focus_text)
    Slide(R.string.focus_blur, f?.blur ?: Focus.BLUR, 0, 100, Focus.BLUR, work::around)
    Buttons {
        FilterChip(f?.blur == 0, { work.around(0) }, { Text(stringResource(R.string.focus_all)) }, enabled = s.phase == null)
        FilterChip(f == null, work::unfocus, { Text(stringResource(R.string.focus_phone)) }, enabled = s.phase == null)
    }
    Hint(R.string.focus_note)
}

/** Tapping the name puts it back. */
@Composable
private fun Slide(name: Int, value: Int, from: Int, to: Int, start: Int, set: (Int) -> Unit) = Column(Modifier.padding(horizontal = 16.dp)) {
    val title = stringResource(name)
    Row(Modifier.fillMaxWidth().clickable(enabled = value != start, onClickLabel = stringResource(R.string.retouch_reset)) { set(start) }) {
        Text(title, Modifier.weight(1f), style = MaterialTheme.typography.bodyMedium)
        Text("$value", color = if (value == start) MaterialTheme.colorScheme.onSurfaceVariant else MaterialTheme.colorScheme.primary, style = MaterialTheme.typography.bodyMedium)
    }
    Slider(value.toFloat(), { set(it.roundToInt()) }, Modifier.height(36.dp).semantics { contentDescription = title }, valueRange = from.toFloat()..to.toFloat())
}

@Composable
private fun Tuning(work: PhotoWork, t: Tune) {
    Hint(R.string.retouch_auto_text)
    Slide(R.string.tune_light, t.light, -100, 100, 0) { v -> work.tune { it.copy(light = v) } }
    Slide(R.string.tune_contrast, t.contrast, -100, 100, 0) { v -> work.tune { it.copy(contrast = v) } }
    Slide(R.string.tune_highlights, t.highlights, -100, 100, 0) { v -> work.tune { it.copy(highlights = v) } }
    Slide(R.string.tune_shadows, t.shadows, -100, 100, 0) { v -> work.tune { it.copy(shadows = v) } }
    Slide(R.string.tune_warmth, t.warmth, -100, 100, 0) { v -> work.tune { it.copy(warmth = v) } }
    Slide(R.string.tune_saturation, t.saturation, -100, 100, 0) { v -> work.tune { it.copy(saturation = v) } }
    Slide(R.string.tune_corners, t.corners, 0, 100, 0) { v -> work.tune { it.copy(corners = v) } }
}

@Composable
private fun Cutting(work: PhotoWork, edit: Retouch) {
    Hint(R.string.retouch_cut_text)
    Row(Modifier.horizontalScroll(rememberScrollState()).padding(horizontal = 16.dp), Arrangement.spacedBy(8.dp)) {
        Shape.entries.forEach { f ->
            FilterChip(f == edit.shape, { work.shape(f) }, { Text(f.title ?: stringResource(if (f == Shape.FREE) R.string.shape_free else R.string.shape_original)) })
        }
    }
    Column(Modifier.padding(horizontal = 16.dp)) {
        val title = stringResource(R.string.retouch_level)
        Row(Modifier.fillMaxWidth().clickable(enabled = edit.angle != 0f, onClickLabel = stringResource(R.string.retouch_reset)) { work.level(0f) }) {
            Text(title, Modifier.weight(1f), style = MaterialTheme.typography.bodyMedium)
            Text(String.format(locale(), "%.1f°", edit.angle), color = if (edit.angle == 0f) MaterialTheme.colorScheme.onSurfaceVariant else MaterialTheme.colorScheme.primary, style = MaterialTheme.typography.bodyMedium)
        }
        Slider(edit.angle, { work.level((it * 10).roundToInt() / 10f) }, Modifier.height(36.dp).semantics { contentDescription = title }, valueRange = -20f..20f)
    }
}

/** The other photos that get the same look; the one that is tapped is shown. */
@Composable
private fun Others(model: Model, work: PhotoWork, item: Item, free: Boolean) {
    val context = LocalContext.current
    val device = model.home.link.collectAsStateWithLifecycle().value?.device
    LazyRow(Modifier.fillMaxWidth().padding(vertical = 8.dp), contentPadding = PaddingValues(horizontal = 16.dp), horizontalArrangement = Arrangement.spacedBy(6.dp)) {
        items(work.items, { it.id }) { o ->
            val on = o.id == item.id
            Picture(remember(o.id, o.version, device) { thumbnail(context, device, o) }, o.name, Modifier.size(56.dp).clip(RoundedCornerShape(8.dp))
                .then(if (on) Modifier.border(3.dp, MaterialTheme.colorScheme.primary, RoundedCornerShape(8.dp)) else Modifier)
                .selectable(on, enabled = free, role = Role.RadioButton) { work.show(o) }, ContentScale.Crop)
        }
    }
}

/** Without Studio it says what it is for and how to connect it. */
@Composable
private fun connected(model: Model): Boolean {
    val studio by model.home.studio.collectAsStateWithLifecycle()
    if (studio != null) return true
    Hint(R.string.retouch_back_studio)
    OutlinedButton({ model.pages += Page.Computer }, Modifier.padding(horizontal = 16.dp)) { Text(stringResource(R.string.studio_connect)) }
    return false
}

@Composable
private fun Buttons(content: @Composable RowScope.() -> Unit) = FlowRow(Modifier.padding(horizontal = 16.dp), Arrangement.spacedBy(8.dp)) { content() }

@Composable
private fun Unpatch(work: PhotoWork, s: Retouched, edit: Retouch) {
    if (edit.patches.isNotEmpty()) OutlinedButton(work::unpatch, enabled = s.phase == null) { Text(stringResource(R.string.editing_back)) }
}

/** Painting is done by the phone alone, only a real thing is made of it by Studio. */
@Composable
private fun Painting(model: Model, work: PhotoWork, s: Retouched, edit: Retouch, ink: String, onInk: (String) -> Unit, rub: Boolean, onRub: (Boolean) -> Unit, brush: Int, onBrush: (Int) -> Unit) {
    var mix by remember { mutableStateOf(false) }
    val painted = edit.paint.isNotEmpty() && s.phase == null
    FlowRow(Modifier.padding(horizontal = 16.dp), Arrangement.spacedBy(10.dp), Arrangement.spacedBy(6.dp)) {
        val own = INKS.none { it.first == ink }
        (if (own) listOf(ink to R.string.ink_other) else emptyList()).plus(INKS).forEach { (c, title) ->
            val on = !rub && c == ink
            val name = stringResource(title)
            Box(Modifier.size(40.dp).clip(CircleShape).background(Color(c.toColorInt())).border(if (on) 3.dp else 1.dp, if (on) MaterialTheme.colorScheme.primary else MaterialTheme.colorScheme.outline, CircleShape)
                .selectable(on, role = Role.RadioButton) { onInk(c) }.semantics { contentDescription = name })
        }
        TextButton({ mix = true }) { Text(stringResource(R.string.ink_other)) }
    }
    Buttons {
        FilterChip(rub, { onRub(!rub) }, { Text(stringResource(R.string.paint_rub)) })
        OutlinedButton({ work.unink(all = false) }, enabled = painted) { Text(stringResource(R.string.line_back)) }
        OutlinedButton({ work.unink(all = true) }, enabled = painted) { Text(stringResource(R.string.paint_clear)) }
    }
    Slide(R.string.brush_size, brush, 3, 48, 14, onBrush)
    Hint(R.string.paint_text)
    Text(stringResource(R.string.real), Modifier.padding(horizontal = 16.dp), style = MaterialTheme.typography.titleSmall)
    if (connected(model)) {
        var thing by rememberSaveable { mutableStateOf("") }
        val keys = LocalSoftwareKeyboardController.current
        val again = work.again(edit)
        OutlinedTextField(thing, { thing = it.take(THING) }, Modifier.fillMaxWidth().padding(horizontal = 16.dp), label = { Text(stringResource(R.string.real_what)) }, placeholder = { Text(stringResource(R.string.real_hint)) }, singleLine = true)
        Buttons {
            Button({ keys?.hide(); work.real(thing.trim()) }, enabled = s.phase == null && (again || edit.paint.any { !it.ink.isNullOrEmpty() })) { Text(stringResource(if (again) R.string.real_again else R.string.real_go)) }
            Unpatch(work, s, edit)
        }
        Hint(R.string.real_text)
        Hint(R.string.real_note)
    }
    if (mix) Mixing(ink, { mix = false }, onInk)
}

@Composable
private fun Mixing(ink: String, onDismiss: () -> Unit, onInk: (String) -> Unit) {
    val start = remember { FloatArray(3).also { android.graphics.Color.colorToHSV(ink.toColorInt(), it) } }
    var hue by remember { mutableIntStateOf(start[0].roundToInt()) }
    var full by remember { mutableIntStateOf((start[1] * 100).roundToInt()) }
    var light by remember { mutableIntStateOf((start[2] * 100).roundToInt()) }
    val color = Color.hsv(hue.toFloat().coerceIn(0f, 360f), full / 100f, light / 100f)
    AlertDialog(onDismiss, title = { Text(stringResource(R.string.ink_other)) }, text = {
        Column {
            Box(Modifier.fillMaxWidth().height(48.dp).clip(RoundedCornerShape(12.dp)).background(color))
            Slide(R.string.ink_hue, hue, 0, 360, start[0].roundToInt()) { hue = it }
            Slide(R.string.tune_saturation, full, 0, 100, (start[1] * 100).roundToInt()) { full = it }
            Slide(R.string.tune_light, light, 0, 100, (start[2] * 100).roundToInt()) { light = it }
        }
    }, confirmButton = { TextButton({ onDismiss(); onInk("#%06x".format(color.toArgb() and 0xffffff)) }) { Text(stringResource(R.string.done)) } },
        dismissButton = { TextButton(onDismiss) { Text(stringResource(R.string.cancel)) } })
}

@Composable
private fun Eraser(model: Model, work: PhotoWork, s: Retouched, edit: Retouch, painted: Boolean, brush: Int, onBrush: (Int) -> Unit) {
    val found = s.stamp
    if (found == null) Hint(R.string.eraser_text)
    else Text(if (found.lines.isNotEmpty()) stringResource(R.string.stamp_found, found.texts.joinToString(", "))
        else stringResource(when (found.skip) { "foreign" -> R.string.stamp_foreign; "ai" -> R.string.stamp_ai; else -> R.string.stamp_none }),
        Modifier.padding(horizontal = 16.dp), MaterialTheme.colorScheme.primary, style = MaterialTheme.typography.bodyMedium)
    if (s.days.isNotEmpty() && work.item.local == null) {
        Hint(R.string.stamp_date)
        Buttons {
            s.days.forEach { d -> OutlinedButton({ model.editor.redate(mapOf(work.item.id to d.at)); work.dated() }, enabled = s.phase == null) { Text(stringResource(R.string.stamp_use, day(d.at, d.timed))) } }
        }
    }
    Buttons {
        Button(work::erase, enabled = painted && s.phase == null) { Text(stringResource(R.string.eraser_go)) }
        OutlinedButton({ work.findStamp() }, enabled = s.phase == null) { Text(stringResource(R.string.stamp_find)) }
        OutlinedButton(work::unpaint, enabled = painted && s.phase == null) { Text(stringResource(R.string.line_back)) }
        Unpatch(work, s, edit)
    }
    Slide(R.string.brush_size, brush, 3, 48, 14, onBrush)
    Hint(R.string.eraser_note)
}

@Composable
private fun Words(model: Model, work: PhotoWork, s: Retouched, edit: Retouch, free: Boolean) {
    var words by rememberSaveable { mutableStateOf("") }
    var keep by rememberSaveable { mutableStateOf(true) }
    val keys = LocalSoftwareKeyboardController.current
    val studio by model.home.studio.collectAsStateWithLifecycle()
    var qwen by remember { mutableStateOf(model.home.qwen) }
    // What Studio says about its second model: how many GB are missing, or nothing when it does not have the choice. Null until it answers.
    val told by produceState<Pair<Boolean, Float?>?>(null, studio) {
        value = withContext(Dispatchers.IO) { try { studio?.let { true to it.qwen() } } catch (_: DeviceException) { null } }
    }
    val rest = told?.second
    OutlinedTextField(words, { words = it.take(LONGEST) }, Modifier.fillMaxWidth().padding(horizontal = 16.dp), label = { Text(stringResource(R.string.words_what)) }, placeholder = { Text(stringResource(R.string.words_hint)) }, maxLines = 3)
    Buttons {
        IDEAS.forEach { (name, text, stays) ->
            val full = stringResource(text)
            FilterChip(words == full, { words = full; keep = stays }, { Text(stringResource(name)) })
        }
    }
    Buttons {
        Button({ keys?.hide(); work.words(words.trim(), keep, qwen && rest != null) }, enabled = free && s.phase == null && words.isNotBlank()) { Text(stringResource(R.string.words_go)) }
        Unpatch(work, s, edit)
    }
    Box(Modifier.padding(horizontal = 16.dp)) { Choice(R.string.words_keep, keep) { keep = it } }
    Hint(if (keep) R.string.words_keep_text else R.string.words_all_text)
    Text(stringResource(R.string.model), Modifier.padding(horizontal = 16.dp), style = MaterialTheme.typography.titleSmall)
    Buttons {
        FilterChip(!qwen || rest == null, { qwen = false; model.home.qwen = false }, { Text("FLUX.2 klein") }, enabled = s.phase == null)
        FilterChip(qwen && rest != null, { qwen = true; model.home.qwen = true }, { Text("Qwen-Image 2.1") }, enabled = rest != null && s.phase == null)
    }
    if (told != null && rest == null) Hint(R.string.model_old)
    if (qwen && rest != null) {
        Hint(R.string.qwen_text)
        if (rest > 0) Text(stringResource(R.string.qwen_rest, rest), Modifier.padding(horizontal = 16.dp), MaterialTheme.colorScheme.onSurfaceVariant, style = MaterialTheme.typography.bodySmall)
    }
    if (!free) Hint(R.string.lines_open)
}

@Composable
private fun Colors(work: PhotoWork, s: Retouched, edit: Retouch, free: Boolean) {
    val on = edit.patches.any { it.colors }
    Hint(R.string.colors_text)
    Buttons {
        Button(work::colors, enabled = free && s.phase == null) { Text(stringResource(if (on) R.string.colors_again else R.string.colors_go)) }
        Unpatch(work, s, edit)
    }
    if (on) Slide(R.string.colors_strength, edit.tint, 0, 100, 80, work::tint)
    Hint(if (free) R.string.colors_note else R.string.lines_open)
}

@Composable
private fun Background(work: PhotoWork, s: Retouched, edit: Retouch, brush: Int, onBrush: (Int) -> Unit, add: Boolean?, onAdd: (Boolean?) -> Unit) {
    if (s.mask == null) {
        Hint(R.string.retouch_back_text)
        Button(work::find, Modifier.padding(horizontal = 16.dp), enabled = s.phase == null) { Text(stringResource(R.string.retouch_find)) }
        return
    }
    val pick = rememberLauncherForActivityResult(ActivityResultContracts.PickVisualMedia()) { it?.let(work::other) }
    fun choose() = pick.launch(PickVisualMediaRequest(ActivityResultContracts.PickVisualMedia.ImageOnly))
    Row(Modifier.horizontalScroll(rememberScrollState()).padding(horizontal = 16.dp), Arrangement.spacedBy(8.dp)) {
        listOf(Behind.NOTHING to R.string.behind_nothing, Behind.BLUR to R.string.behind_blur, Behind.GRAY to R.string.behind_gray, Behind.COLOR to R.string.behind_color,
            Behind.PHOTO to R.string.behind_photo, Behind.CUT to R.string.behind_cut).forEach { (b, name) ->
            FilterChip(b == edit.behind, { if (b == Behind.PHOTO && s.other == null) choose() else { work.behind(b); onAdd(null) } }, { Text(stringResource(name)) })
        }
    }
    if (add == null) when (edit.behind) {
        Behind.BLUR -> Slide(R.string.retouch_blur, edit.blur, 1, 100, 45, work::blur)
        Behind.COLOR -> Row(Modifier.horizontalScroll(rememberScrollState()).padding(16.dp, 4.dp), Arrangement.spacedBy(10.dp)) {
            COLORS.forEachIndexed { n, c ->
                val on = c.toArgb() == edit.color
                val name = stringResource(R.string.retouch_color, n + 1)
                Box(Modifier.size(44.dp).clip(CircleShape).background(c).border(if (on) 3.dp else 1.dp, if (on) MaterialTheme.colorScheme.primary else MaterialTheme.colorScheme.outline, CircleShape)
                    .selectable(on, role = Role.RadioButton) { work.color(c.toArgb()) }.semantics { contentDescription = name })
            }
        }
        Behind.PHOTO -> OutlinedButton(::choose, Modifier.padding(horizontal = 16.dp)) { Text(stringResource(R.string.retouch_other)) }
        Behind.CUT -> Hint(R.string.retouch_cut_out)
        else -> Hint(R.string.retouch_back_same)
    }
    Text(stringResource(R.string.mask_correct), Modifier.padding(horizontal = 16.dp), style = MaterialTheme.typography.titleSmall)
    Buttons {
        listOf(true to R.string.mask_add, false to R.string.mask_take).forEach { (way, name) -> FilterChip(add == way, { onAdd(if (add == way) null else way) }, { Text(stringResource(name)) }) }
        if (add != null) TextButton(work::unpaint, enabled = edit.strokes.isNotEmpty()) { Text(stringResource(R.string.line_back)) }
    }
    if (add != null) {
        Slide(R.string.brush_size, brush, 3, 48, 14, onBrush)
        Hint(R.string.mask_text)
    }
}
