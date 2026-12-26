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
import androidx.compose.foundation.gestures.detectDragGestures
import androidx.compose.foundation.gestures.detectTapGestures
import androidx.compose.foundation.horizontalScroll
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.navigationBarsPadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.selection.selectable
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.Button
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.FilterChip
import androidx.compose.material3.FilterChipDefaults
import androidx.compose.material3.LinearProgressIndicator
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.PrimaryTabRow
import androidx.compose.material3.Slider
import androidx.compose.material3.Tab
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.geometry.Rect
import androidx.compose.ui.geometry.Size
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.FilterQuality
import androidx.compose.ui.graphics.asImageBitmap
import androidx.compose.ui.graphics.drawscope.DrawScope
import androidx.compose.ui.graphics.drawscope.Stroke
import androidx.compose.ui.graphics.toArgb
import androidx.compose.ui.input.pointer.pointerInput
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.layout.onSizeChanged
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.unit.IntOffset
import androidx.compose.ui.unit.IntSize
import androidx.compose.ui.unit.dp
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import app.homephotos.core.Behind
import app.homephotos.core.Cut
import app.homephotos.core.Leveled
import app.homephotos.core.Tint
import app.homephotos.core.Tune
import kotlin.math.abs
import kotlin.math.roundToInt

private enum class Part(val title: Int) { LOOK(R.string.retouch_look), TUNE(R.string.retouch_tune), CUT(R.string.retouch_cut), BACK(R.string.retouch_back) }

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

private val COLORS = listOf(Color.White, Color(0xFFE9E4DA), Color(0xFFBFC5CE), Color.Black, Color(0xFF26364D), Color(0xFF7FA8D1), Color(0xFF6F9A7B), Color(0xFFE8C46A), Color(0xFFD98C7A), Color(0xFFB48EAD))

@Composable
fun RetouchScreen(model: Model, work: PhotoWork) = Column(Modifier.fillMaxSize()) {
    val s by work.state.collectAsStateWithLifecycle()
    val edit by work.edit.collectAsStateWithLifecycle()
    var part by rememberSaveable { mutableStateOf(Part.LOOK) }
    var ask by remember { mutableStateOf(false) }
    fun leave() {
        if (work.changed && !s.saving) ask = true else model.back()
    }
    BackHandler(onBack = ::leave)
    LaunchedEffect(part) { work.framing.value = part == Part.CUT }

    Header(stringResource(R.string.retouch), ::leave) {
        TextButton(work::startOver, enabled = edit != Retouch() && !s.saving) { Text(stringResource(R.string.retouch_reset)) }
    }
    Box(Modifier.fillMaxWidth().weight(1f).background(Color.Black), Alignment.Center) {
        val picture = s.picture
        when {
            picture != null -> Shown(work, picture, s, edit, part == Part.CUT)
            s.trouble == null -> CircularProgressIndicator()
        }
        if (picture != null && (part == Part.LOOK || part == Part.TUNE)) {
            FilterChip(edit.before != null, work::auto, { Text(stringResource(R.string.retouch_auto)) }, Modifier.align(Alignment.BottomEnd).padding(12.dp, 4.dp),
                colors = FilterChipDefaults.filterChipColors(containerColor = Color(0x99000000), labelColor = Color.White,
                    selectedContainerColor = MaterialTheme.colorScheme.primary, selectedLabelColor = MaterialTheme.colorScheme.onPrimary))
        }
    }
    s.phase?.let { phase ->
        Column(Modifier.padding(16.dp, 10.dp, 16.dp, 0.dp), Arrangement.spacedBy(6.dp)) {
            Text(stringResource(phase), style = MaterialTheme.typography.bodyMedium)
            if (s.part > 0 && s.part < 1) LinearProgressIndicator({ s.part }, Modifier.fillMaxWidth()) else LinearProgressIndicator(Modifier.fillMaxWidth())
        }
    }
    (s.trouble ?: s.note)?.let {
        Text(stringResource(it), Modifier.padding(16.dp, 10.dp, 16.dp, 0.dp), if (s.trouble != null) MaterialTheme.colorScheme.error else MaterialTheme.colorScheme.primary,
            style = MaterialTheme.typography.bodyMedium)
    }
    if (s.photo == null) {
        if (s.trouble != null) OutlinedButton(work::open, Modifier.padding(16.dp).navigationBarsPadding()) { Text(stringResource(R.string.try_again)) }
        return@Column
    }
    PrimaryTabRow(part.ordinal) {
        Part.entries.forEach { Tab(it == part, { part = it }, text = { Text(stringResource(it.title), maxLines = 1) }) }
    }
    // the same height for all parts, so that the photo does not jump
    Column(Modifier.height(196.dp).verticalScroll(rememberScrollState()).padding(vertical = 12.dp), Arrangement.spacedBy(8.dp)) {
        when (part) {
            Part.LOOK -> Looks(work, s, edit.tune)
            Part.TUNE -> Tuning(work, edit.tune)
            Part.CUT -> Cutting(work, edit)
            Part.BACK -> Background(model, work, s, edit)
        }
    }
    Row(Modifier.fillMaxWidth().navigationBarsPadding().padding(16.dp, 8.dp), Arrangement.spacedBy(8.dp)) {
        val ready = !edit.same && s.phase == null
        val local = work.item.local != null || edit.behind == Behind.CUT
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

/** The changed photo; holding a finger on it shows the original. While cutting, the frame can be moved and its corners pulled. */
@Composable
private fun Shown(work: PhotoWork, picture: Bitmap, s: Retouched, edit: Retouch, cutting: Boolean) {
    var held by remember { mutableStateOf(false) }
    var size by remember { mutableStateOf(IntSize.Zero) }
    val about = stringResource(if (cutting) R.string.retouch_cut_text else R.string.retouch_hold)
    val framed = cutting && s.whole
    Canvas(Modifier.fillMaxSize().onSizeChanged { size = it }.semantics { contentDescription = about }.pointerInput(cutting) {
        if (!cutting) return@pointerInput detectTapGestures(onLongPress = { held = true }, onPress = { tryAwaitRelease(); held = false })
        val edge = EDGE.toPx()
        fun whole() = Leveled(work.ratio, work.edit.value.angle).whole
        fun scale() = whole().let { fit(size.toSize(), it.width / it.height, edge).width / it.width }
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
    }) {
        val shown = if (held && !cutting) s.photo ?: picture else picture
        val at = fit(this.size, shown.width / shown.height.toFloat(), if (framed) EDGE.toPx() else 0f)
        if (edit.behind == Behind.CUT && !held) squares(at)
        draw(shown, at)
        if (framed) frame(work.cut(edit), at, Leveled(work.ratio, edit.angle).whole)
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

@Composable
private fun Background(model: Model, work: PhotoWork, s: Retouched, edit: Retouch) {
    val studio by model.home.studio.collectAsStateWithLifecycle()
    if (work.item.local != null) return Hint(R.string.retouch_back_local)
    if (s.mask == null) {
        Hint(if (studio == null) R.string.retouch_back_studio else R.string.retouch_back_text)
        if (studio == null) OutlinedButton({ model.pages += Page.Computer }, Modifier.padding(horizontal = 16.dp)) { Text(stringResource(R.string.studio_connect)) }
        else Button(work::find, Modifier.padding(horizontal = 16.dp), enabled = s.phase == null) { Text(stringResource(R.string.retouch_find)) }
        return
    }
    val pick = rememberLauncherForActivityResult(ActivityResultContracts.PickVisualMedia()) { it?.let(work::other) }
    fun choose() = pick.launch(PickVisualMediaRequest(ActivityResultContracts.PickVisualMedia.ImageOnly))
    Row(Modifier.horizontalScroll(rememberScrollState()).padding(horizontal = 16.dp), Arrangement.spacedBy(8.dp)) {
        listOf(Behind.NOTHING to R.string.behind_nothing, Behind.BLUR to R.string.behind_blur, Behind.GRAY to R.string.behind_gray, Behind.COLOR to R.string.behind_color,
            Behind.PHOTO to R.string.behind_photo, Behind.CUT to R.string.behind_cut).forEach { (b, name) ->
            FilterChip(b == edit.behind, { if (b == Behind.PHOTO && s.other == null) choose() else work.behind(b) }, { Text(stringResource(name)) })
        }
    }
    when (edit.behind) {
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
}
