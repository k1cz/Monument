package app.homephotos

import android.graphics.Bitmap
import android.graphics.BitmapFactory
import androidx.compose.foundation.Canvas
import androidx.compose.foundation.background
import androidx.compose.foundation.gestures.Orientation
import androidx.compose.foundation.gestures.detectTapGestures
import androidx.compose.foundation.gestures.detectTransformGestures
import androidx.compose.foundation.gestures.draggable
import androidx.compose.foundation.gestures.rememberDraggableState
import androidx.compose.foundation.horizontalScroll
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxHeight
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.navigationBarsPadding
import androidx.compose.foundation.layout.offset
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.selection.toggleable
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.Button
import androidx.compose.material3.FilterChip
import androidx.compose.material3.LinearProgressIndicator
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.Slider
import androidx.compose.material3.Switch
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.DisposableEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableFloatStateOf
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clipToBounds
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.geometry.Size
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.FilterQuality
import androidx.compose.ui.graphics.asImageBitmap
import androidx.compose.ui.graphics.drawscope.clipRect
import androidx.compose.ui.input.pointer.pointerInput
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.layout.onSizeChanged
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.unit.IntOffset
import androidx.compose.ui.unit.IntSize
import androidx.compose.ui.unit.dp
import androidx.core.graphics.scale
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import app.homephotos.core.DeviceException
import app.homephotos.core.Item
import app.homephotos.core.Journal
import app.homephotos.core.RepairFailed
import app.homephotos.core.RepairOffer
import app.homephotos.core.Studio
import java.io.File
import java.io.IOException
import java.util.Locale
import kotlin.math.abs
import kotlin.math.roundToInt
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.Job
import kotlinx.coroutines.delay
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.flow.update
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext

/** Both pictures cover the same area. [little] says that hardly anything changed when the whole photo is looked at. */
class Compared(val before: Bitmap, val after: Bitmap) {
    val little = run {
        fun small(b: Bitmap): IntArray {
            val s = b.scale(SIDE, SIDE)
            return IntArray(SIDE * SIDE).also { s.getPixels(it, 0, SIDE, 0, 0, SIDE, SIDE) }
        }
        val a = small(before)
        val b = small(after)
        a.indices.sumOf { abs((a[it] shr 8 and 0xFF) - (b[it] shr 8 and 0xFF)) } < 3 * a.size
    }

    private companion object {
        const val SIDE = 200
    }
}

private const val LONGEST = 3000        // two such pictures still fit in the memory of a phone

/** As large as it can be compared with another one. */
fun large(file: File): Bitmap {
    val size = BitmapFactory.Options().apply { inJustDecodeBounds = true }
    BitmapFactory.decodeFile(file.path, size)
    var less = 1
    while (maxOf(size.outWidth, size.outHeight) / less > LONGEST) less *= 2
    return BitmapFactory.decodeFile(file.path, BitmapFactory.Options().apply { inSampleSize = less }) ?: throw IOException("Not a picture")
}

/** [phase] is what is being done right now, null when nothing is. */
data class Repaired(val offer: RepairOffer? = null, val phase: Int? = null, val part: Float = 0f, val result: Compared? = null,
                    val note: Int? = null, val trouble: Int? = null)

/** Has one photo at a time restored by Studio. The phone only shows the result, and Studio also saves the copy. */
class Repair(private val home: Home, private val scope: CoroutineScope, private val trouble: (DeviceException) -> StudioTrouble) {
    private val _state = MutableStateFlow(Repaired())
    val state = _state.asStateFlow()
    private var work: Job? = null
    private var job: String? = null         // the mark of the last work in Studio
    private var running = false

    private fun serial() = home.pairing?.who?.serial.orEmpty()

    private fun run(silent: Int? = null, what: suspend (Studio) -> Unit) {
        if (work?.isActive == true) return
        val studio = home.studio.value ?: return
        work = scope.launch {
            _state.update { it.copy(trouble = null, note = null) }
            try {
                what(studio)
            } catch (e: RepairFailed) {
                home.journal.add("Repair: ${e.why}")
                _state.update { it.copy(trouble = e.text) }
            } catch (e: DeviceException) {
                val why = trouble(e)
                _state.update { it.copy(trouble = silent?.takeIf { why == StudioTrouble.SILENT } ?: why.text) }
            } catch (e: IOException) {
                home.journal.add("Repair: ${Journal.brief(e)}")
                _state.update { it.copy(trouble = R.string.repair_failed) }
            }
            running = false
            _state.update { it.copy(phase = null) }
        }
    }

    private suspend fun <T> ask(what: () -> T): T = withContext(Dispatchers.IO) { what() }

    fun open(photo: Item) = run { studio ->
        val offer = ask { studio.repairOffer(photo.id, serial()) }
        _state.update { it.copy(offer = offer, trouble = if (!offer.ready) R.string.repair_no_ai else if (offer.scales.isEmpty()) R.string.repair_large else null) }
    }

    fun start(photo: Item, sharp: Boolean, scale: Int, revive: Boolean, lighten: Boolean) = run { studio ->
        _state.update { it.copy(phase = R.string.repair_load, part = 0f) }
        val mark = ask { studio.repairStart(photo.id, serial(), sharp, scale, revive, lighten) }
        job = mark
        running = true
        var silent = 0
        while (true) {
            val s = try {
                ask { studio.repairState(mark) }.also { silent = 0 }
            } catch (e: DeviceException) {
                if (e.status != 0 || ++silent > 5) throw e      // a moment without the Wi-Fi is not the end of the work
                null
            }
            if (s?.phase == "error") throw RepairFailed(s.error ?: "failed")
            if (s?.phase == "cancelled") return@run
            if (s?.phase == "done") {
                running = false
                _state.update { it.copy(phase = R.string.repair_fetch, part = 0f) }
                val result = ask { Compared(picture(studio, mark, false), picture(studio, mark, true)) }
                _state.update { it.copy(result = result, note = if (s.edited) R.string.repair_edited else if (s.plain) R.string.repair_plain else null) }
                return@run
            }
            if (s != null) _state.update { it.copy(phase = PHASES[s.phase] ?: R.string.repair_load, part = s.part) }
            delay(1500)
        }
    }

    private fun picture(studio: Studio, mark: String, after: Boolean): Bitmap {
        val file = File(home.context.cacheDir, "repair.jpg")
        try {
            studio.repairPicture(mark, after, file)
            return large(file)
        } finally {
            file.delete()
        }
    }

    /** The work ends as cancelled, which [start] finds out by itself. */
    fun stop() {
        val mark = job?.takeIf { running } ?: return
        val studio = home.studio.value ?: return
        scope.launch(Dispatchers.IO) {
            try {
                studio.repairStop(mark)
            } catch (_: DeviceException) {
                // it was over already, or the computer is off
            }
        }
    }

    fun save(strength: Int) = run(silent = R.string.repair_unsure) { studio ->
        val mark = job ?: return@run
        _state.update { it.copy(phase = R.string.repair_saving, part = 0f) }
        val new = ask { studio.repairSave(mark, strength, Locale.getDefault().language) }
        _state.update { it.copy(note = if (new) R.string.repair_saved else R.string.repair_same) }
    }

    /** The user left the photo. A copy that is just being saved gets saved. */
    fun leave() {
        stop()
        work?.cancel()
        work = null
        job = null
        running = false
        _state.value = Repaired()
    }

    private companion object {
        val PHASES = mapOf("load" to R.string.repair_load, "download" to R.string.repair_download, "wait" to R.string.repair_wait,
            "run" to R.string.repair_run, "finish" to R.string.repair_finish)
    }
}

private val RepairFailed.text get() = when (why) {
    "no_ai" -> R.string.repair_no_ai
    "busy", "saving" -> R.string.repair_busy
    "gone" -> R.string.repair_gone
    "large" -> R.string.repair_large
    "format" -> R.string.repair_format
    "memory" -> R.string.repair_memory
    "refused" -> R.string.repair_refused
    "old" -> R.string.repair_old
    else -> R.string.repair_failed
}

@Composable
fun RepairScreen(model: Model, item: Item) = Column(Modifier.fillMaxSize()) {
    val context = LocalContext.current
    val device = model.home.link.collectAsStateWithLifecycle().value?.device ?: return@Column
    val s by model.repair.state.collectAsStateWithLifecycle()
    var sharp by rememberSaveable { mutableStateOf(false) }
    var revive by rememberSaveable { mutableStateOf(false) }
    var lighten by rememberSaveable { mutableStateOf(false) }
    var chosen by rememberSaveable { mutableStateOf<Int?>(null) }
    var strength by rememberSaveable { mutableIntStateOf(80) }
    DisposableEffect(item.id) {
        model.repair.open(item)
        onDispose { model.repair.leave() }
    }
    val offer = s.offer
    val scale = chosen ?: offer?.run { scale.takeIf { it in scales } ?: scales.firstOrNull() } ?: 1
    val idle = s.phase == null

    Header(stringResource(R.string.repair), model::back)
    Box(Modifier.fillMaxWidth().weight(1f).background(Color.Black), Alignment.Center) {
        val result = s.result
        if (result == null) Picture(remember(item.id, item.version, device) { preview(context, device, item) }, item.name, Modifier.fillMaxSize(), ContentScale.Fit)
        else Comparison(result, strength / 100f, R.string.repair_after)
    }
    Column(Modifier.heightIn(max = 380.dp).verticalScroll(rememberScrollState()).padding(16.dp, 12.dp).navigationBarsPadding(), Arrangement.spacedBy(8.dp)) {
        s.trouble?.let { Text(stringResource(it), color = MaterialTheme.colorScheme.error) }
        s.note?.let { Text(stringResource(it), color = MaterialTheme.colorScheme.primary) }
        s.phase?.let { phase ->
            Text(stringResource(phase))
            if (s.part > 0 && s.part < 1) LinearProgressIndicator({ s.part }, Modifier.fillMaxWidth()) else LinearProgressIndicator(Modifier.fillMaxWidth())
            if (phase != R.string.repair_saving && phase != R.string.repair_fetch) TextButton(model.repair::stop) { Text(stringResource(R.string.stop)) }
        }
        if (offer == null) {
            if (s.trouble != null) OutlinedButton({ model.repair.open(item) }) { Text(stringResource(R.string.try_again)) }
            return@Column
        }
        if (!idle || !offer.ready || offer.scales.isEmpty()) return@Column
        s.result?.let { result ->
            Text(stringResource(if (result.little) R.string.repair_little else R.string.repair_look), color = MaterialTheme.colorScheme.onSurfaceVariant,
                style = MaterialTheme.typography.bodySmall)
            Text(stringResource(R.string.repair_strength, strength), style = MaterialTheme.typography.bodyMedium)
            Slider(strength.toFloat(), { strength = it.roundToInt() }, valueRange = 0f..100f)
            Button({ model.repair.save(strength) }, Modifier.fillMaxWidth()) { Text(stringResource(R.string.repair_save)) }
            Text(stringResource(R.string.repair_original), color = MaterialTheme.colorScheme.onSurfaceVariant, style = MaterialTheme.typography.bodySmall)
        }
        Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
            FilterChip(!sharp, { sharp = false }, { Text(stringResource(R.string.repair_faithful)) })
            FilterChip(sharp, { sharp = true }, { Text(stringResource(R.string.repair_sharp)) })
        }
        Text(stringResource(if (sharp) R.string.repair_sharp_text else R.string.repair_faithful_text), color = MaterialTheme.colorScheme.onSurfaceVariant,
            style = MaterialTheme.typography.bodySmall)
        Row(Modifier.horizontalScroll(rememberScrollState()), Arrangement.spacedBy(8.dp)) {
            offer.scales.forEach { n ->
                FilterChip(n == scale, { chosen = n }, { Text(if (n == 1) stringResource(R.string.repair_size) else stringResource(R.string.repair_larger, n)) })
            }
        }
        if (offer.lighten) Choice(R.string.repair_lighten, lighten) { lighten = it }
        Choice(R.string.repair_revive, revive) { revive = it }
        val go = { model.repair.start(item, sharp, scale, revive, lighten && offer.lighten) }
        if (s.result == null) Button(go, Modifier.fillMaxWidth()) { Text(stringResource(R.string.repair_start)) }
        else OutlinedButton(go, Modifier.fillMaxWidth()) { Text(stringResource(R.string.repair_again)) }
    }
}

@Composable
fun Choice(text: Int, on: Boolean, set: (Boolean) -> Unit) =
    Row(Modifier.fillMaxWidth().toggleable(on, role = Role.Switch, onValueChange = set), verticalAlignment = Alignment.CenterVertically) {
        Text(stringResource(text), Modifier.weight(1f))
        Switch(on, null)
    }

/**
 * The original on the left of a line that can be moved, the [changed] one on the right. Two fingers or a double tap zoom both, holding a
 * finger on the photo shows the original everywhere.
 */
@Composable
fun Comparison(c: Compared, strength: Float, changed: Int) {
    val before = remember(c) { c.before.asImageBitmap() }
    val after = remember(c) { c.after.asImageBitmap() }
    var size by remember { mutableStateOf(IntSize.Zero) }
    var line by remember { mutableFloatStateOf(0.5f) }
    var zoom by remember(c) { mutableFloatStateOf(1f) }
    var shift by remember(c) { mutableStateOf(Offset.Zero) }
    var held by remember(c) { mutableStateOf(false) }
    fun picture(z: Float): Size {
        val fit = minOf(size.width / after.width.toFloat(), size.height / after.height.toFloat()) * z
        return Size(after.width * fit, after.height * fit)
    }
    fun move(center: Offset, pan: Offset, by: Float) {
        val new = (zoom * by).coerceIn(1f, 8f)
        val from = center - Offset(size.width / 2f, size.height / 2f)
        val moved = (shift - from) * (new / zoom) + from + pan
        val p = picture(new)
        val x = ((p.width - size.width) / 2).coerceAtLeast(0f)
        val y = ((p.height - size.height) / 2).coerceAtLeast(0f)
        shift = Offset(moved.x.coerceIn(-x, x), moved.y.coerceIn(-y, y))
        zoom = new
    }
    val about = stringResource(R.string.repair_look)
    Box(Modifier.fillMaxSize().clipToBounds().onSizeChanged { size = it }) {
        Canvas(Modifier.fillMaxSize().semantics { contentDescription = about }.pointerInput(c) {
            detectTransformGestures { center, pan, by, _ -> move(center, pan, by) }
        }.pointerInput(c) {
            detectTapGestures(onDoubleTap = { move(it, Offset.Zero, if (zoom > 1f) 0f else 3f) }, onLongPress = { held = true },
                onPress = { tryAwaitRelease(); held = false })
        }) {
            val p = picture(zoom)
            val at = IntOffset(((size.width - p.width) / 2 + shift.x).roundToInt(), ((size.height - p.height) / 2 + shift.y).roundToInt())
            val whole = IntSize(p.width.roundToInt(), p.height.roundToInt())
            drawImage(before, dstOffset = at, dstSize = whole, filterQuality = FilterQuality.Medium)
            if (!held) clipRect(left = line * size.width) { drawImage(after, dstOffset = at, dstSize = whole, alpha = strength, filterQuality = FilterQuality.Medium) }
        }
        Label(R.string.repair_before, Modifier.align(Alignment.TopStart))
        Label(if (held) R.string.repair_before else changed, Modifier.align(Alignment.TopEnd))
        val divider = stringResource(R.string.repair_divider)
        Box(Modifier.offset { IntOffset((line * size.width).roundToInt() - 24.dp.roundToPx(), 0) }.width(48.dp).fillMaxHeight()
            .draggable(rememberDraggableState { if (size.width > 0) line = (line + it / size.width).coerceIn(0f, 1f) }, Orientation.Horizontal)
            .semantics { contentDescription = divider }, Alignment.Center) {
            Box(Modifier.width(2.dp).fillMaxHeight().background(Color.White))
            Box(Modifier.size(28.dp).background(Color.White, CircleShape))
        }
    }
}

@Composable
private fun Label(text: Int, modifier: Modifier) = Text(stringResource(text), modifier.padding(10.dp).background(Color(0x99000000), CircleShape).padding(10.dp, 3.dp),
    Color.White, style = MaterialTheme.typography.labelMedium)
