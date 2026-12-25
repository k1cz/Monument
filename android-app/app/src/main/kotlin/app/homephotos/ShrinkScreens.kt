package app.homephotos

import android.net.Uri
import android.text.format.Formatter
import androidx.annotation.OptIn
import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.horizontalScroll
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.navigationBarsPadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.LazyListScope
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.Button
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.FilterChip
import androidx.compose.material3.LinearProgressIndicator
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.lifecycle.Lifecycle
import androidx.lifecycle.compose.LocalLifecycleOwner
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import androidx.lifecycle.repeatOnLifecycle
import androidx.media3.common.C
import androidx.media3.common.PlaybackException
import androidx.media3.common.util.UnstableApi
import androidx.media3.datasource.BaseDataSource
import androidx.media3.datasource.DataSourceException
import androidx.media3.datasource.DataSpec
import app.homephotos.core.DeviceException
import app.homephotos.core.Item
import app.homephotos.core.Journal
import app.homephotos.core.ShrinkFailed
import app.homephotos.core.ShrinkPast
import app.homephotos.core.ShrinkState
import app.homephotos.core.ShrinkStep
import app.homephotos.core.ShrinkTry
import app.homephotos.core.Shrinks
import app.homephotos.core.Shrunk
import app.homephotos.core.Studio
import java.io.IOException
import kotlin.math.roundToInt
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.delay
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.flow.update
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext

/** [all] is null until Studio answers, [working] while it is being told something. */
data class Shrinkage(val all: Shrinks? = null, val trouble: Int? = null, val working: Boolean = false)

/** Studio makes videos smaller. An original is replaced only after the user confirms it for that one video. */
class Shrinking(private val home: Home, private val scope: CoroutineScope, private val trouble: (DeviceException) -> StudioTrouble) {
    private val _state = MutableStateFlow(Shrinkage())
    val state = _state.asStateFlow()

    private fun serial() = home.pairing?.who?.serial.orEmpty()

    private suspend fun <T> ask(what: (Studio) -> T): T? = home.studio.value?.let { withContext(Dispatchers.IO) { what(it) } }

    private fun why(e: DeviceException) = if (e is ShrinkFailed) {
        home.journal.add("Smaller video: ${e.why}")
        shrinkTrouble(e.why)
    } else trouble(e).text

    /** Runs while the videos are on the screen. */
    suspend fun watch() {
        while (true) {
            look()
            delay(if (_state.value.all?.videos.orEmpty().any { it.state == ShrinkState.QUEUED || it.state == ShrinkState.SEND }) 2000 else 15_000)
        }
    }

    /** What was done before, for the labels of videos. Not a word when the computer does not answer. */
    suspend fun remember() {
        try {
            val all = ask { it.shrinks(serial()) } ?: return
            _state.update { it.copy(all = all) }
        } catch (_: DeviceException) {
        }
    }

    private suspend fun look() {
        try {
            val all = ask { it.shrinks(serial()) } ?: return
            _state.update { it.copy(all = all, trouble = null) }
        } catch (e: DeviceException) {
            // a computer that is off is written down once
            _state.update { it.copy(trouble = it.trouble ?: why(e)) }
        }
    }

    fun add(videos: List<Long>, quality: String) = tell { it.shrinkAdd(videos, quality, serial()) }
    fun replace(video: Long) = tell { it.shrinkReplace(video, serial()) }
    fun accept(video: Long) = tell { it.shrinkAccept(video, serial()) }
    fun undo(video: Long) = tell { it.shrinkUndo(video, serial()) }
    fun retry(video: Long) = tell { it.shrinkRetry(video, serial()) }
    fun discard(video: Long) = tell { it.shrinkDiscard(video, serial()) }

    private fun tell(what: (Studio) -> Unit) {
        if (_state.value.working) return
        _state.update { it.copy(working = true, trouble = null) }
        scope.launch {
            try {
                ask(what)
                look()
            } catch (e: DeviceException) {
                val text = why(e)
                look()
                _state.update { it.copy(trouble = text) }
            } finally {
                _state.update { it.copy(working = false) }
            }
        }
    }

    /** The same moment of both versions, or null when it cannot be shown. */
    suspend fun compared(video: Long, n: Int): Compared? = try {
        ask { studio ->
            val (before, after) = listOf(false, true).map { new ->
                val file = home.context.cacheDir.resolve("shrink.jpg")
                try {
                    studio.shrinkPicture(video, n, new, serial(), file)
                    large(file)
                } finally {
                    file.delete()
                }
            }
            Compared(before, after)
        }
    } catch (e: IOException) {
        home.journal.add("Smaller video, pictures: ${Journal.brief(e)}")
        null
    }

    @OptIn(UnstableApi::class)
    fun source(video: Shrunk) = Pieces(video.newSize) { from ->
        (home.studio.value ?: throw IOException("No Studio")).shrinkPiece(video.id, from, serial())
    }
}

/** Reads a file of a known [size] for the player piece by piece, so that no connection stays open while the video plays. */
@OptIn(UnstableApi::class)
class Pieces(private val size: Long, private val piece: (Long) -> ByteArray) : BaseDataSource(true) {
    private var uri: Uri? = null
    private var held = ByteArray(0)
    private var start = 0L      // where [held] begins in the file
    private var at = 0L
    private var end = 0L

    override fun open(spec: DataSpec): Long {
        transferInitializing(spec)
        if (spec.position !in 0..size) throw DataSourceException(PlaybackException.ERROR_CODE_IO_READ_POSITION_OUT_OF_RANGE)
        uri = spec.uri
        at = spec.position
        end = if (spec.length == C.LENGTH_UNSET.toLong()) size else minOf(size, at + spec.length)
        transferStarted(spec)
        return end - at
    }

    override fun read(buffer: ByteArray, offset: Int, length: Int): Int {
        if (length == 0) return 0
        if (at >= end) return C.RESULT_END_OF_INPUT
        if (at !in start until start + held.size) {
            held = piece(at)
            start = at
            if (held.isEmpty()) throw IOException("Nothing came")
        }
        val from = (at - start).toInt()
        val n = minOf(length.toLong(), end - at, (held.size - from).toLong()).toInt()
        held.copyInto(buffer, offset, from, from + n)
        at += n
        bytesTransferred(n)
        return n
    }

    override fun getUri() = uri

    override fun close() {
        if (uri == null) return
        uri = null
        transferEnded()
    }
}

private fun shrinkTrouble(why: String?) = when (why) {
    "library", "own" -> R.string.shrink_own
    "edited" -> R.string.shrink_edited
    "state" -> R.string.shrink_state
    "gone" -> R.string.shrink_gone
    "no_ffmpeg" -> R.string.shrink_no_ffmpeg
    "no_gpu" -> R.string.shrink_no_gpu
    "space" -> R.string.film_space
    "interlaced" -> R.string.shrink_interlaced
    "changed" -> R.string.shrink_changed
    "trash" -> R.string.shrink_trash
    "refused" -> R.string.shrink_refused
    "differs" -> R.string.shrink_differs
    "silent" -> R.string.film_silent
    "old" -> R.string.shrink_old
    else -> R.string.shrink_failed
}

private val PHASES = mapOf("download" to R.string.shrink_download, "encode" to R.string.shrink_encode, "check" to R.string.shrink_check,
    "compare" to R.string.shrink_compare, "upload" to R.string.shrink_upload, "wait" to R.string.shrink_wait, "verify" to R.string.shrink_verify,
    "transfer" to R.string.shrink_transfer)
private val LOSSES = mapOf("hdr10" to R.string.shrink_hdr10, "dolby" to R.string.shrink_dolby, "telemetry" to R.string.shrink_telemetry)
private val LOST = mapOf("date" to R.string.lost_date, "place" to R.string.lost_place, "albums" to R.string.lost_albums, "cover" to R.string.lost_cover,
    "fav" to R.string.lost_favorite, "people" to R.string.lost_people)
private val QUALITIES = listOf("high" to R.string.shrink_high, "normal" to R.string.shrink_normal, "small" to R.string.shrink_small)
private const val ALIKE = 90        // below this the difference may be seen

private fun percent(size: Long, newSize: Long) = if (size > 0) (100 - 100.0 * newSize / size).roundToInt().coerceAtLeast(0) else 0

@Composable
private fun name(quality: String) = QUALITIES.find { it.first == quality }?.let { stringResource(it.second) } ?: quality

/** What was done with a video before: the quality and how much it saved, or null. [long] adds how close the picture is. */
@Composable
fun shrinkPast(name: String, past: ShrinkPast?, long: Boolean): String? {
    @Composable
    fun one(t: ShrinkTry) = stringResource(R.string.shrink_try, name(t.quality), percent(t.size, t.newSize)) +
        (t.score?.takeIf { long }?.let { " · " + stringResource(R.string.shrink_score, it.roundToInt()) }.orEmpty())
    if (ShrinkPast.done(name, past)) {
        val how = past?.tried?.find { it.quality == past.replaced }?.let { one(it) } ?: past?.replaced?.let { name(it) }
        return if (long) stringResource(R.string.shrink_done, how ?: stringResource(R.string.shrink_unknown)) else how ?: stringResource(R.string.shrink_was)
    }
    val tried = past?.tried?.takeIf { it.isNotEmpty() } ?: return null
    return stringResource(R.string.shrink_tried, tried.sortedBy { t -> QUALITIES.indexOfFirst { it.first == t.quality } }.map { one(it) }.joinToString("; "))
}

@Composable
fun ShrinkDialog(model: Model, picked: List<Item>, onDismiss: () -> Unit, done: () -> Unit) {
    val past = model.shrinking.state.collectAsStateWithLifecycle().value.all?.past.orEmpty()
    LaunchedEffect(Unit) { model.shrinking.remember() }
    val videos = picked.filterNot { ShrinkPast.done(it.name, past[it.id]) }.map { it.id }
    if (videos.isEmpty()) return AlertDialog(onDismiss, title = { Text(stringResource(R.string.shrink)) }, text = { Text(stringResource(R.string.shrink_all_done)) },
        confirmButton = { TextButton(onDismiss) { Text(stringResource(R.string.done)) } })
    val before = videos.singleOrNull()?.let { past[it] }?.tried.orEmpty()
    var quality by rememberSaveable { mutableStateOf("normal") }
    AlertDialog(onDismiss, title = { Text(stringResource(R.string.shrink_title, videos.size)) }, text = {
        Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
            Text(stringResource(R.string.shrink_text))
            if (videos.size < picked.size) Text(stringResource(R.string.shrink_skipped, picked.size - videos.size))
            Row(Modifier.horizontalScroll(rememberScrollState()), Arrangement.spacedBy(8.dp)) {
                QUALITIES.forEach { (key, name) -> FilterChip(key == quality, { quality = key }, { Text(stringResource(name)) }) }
            }
            before.find { it.quality == quality }?.let { Text(stringResource(R.string.shrink_again, percent(it.size, it.newSize)), color = MaterialTheme.colorScheme.primary) }
        }
    }, confirmButton = {
        TextButton({
            onDismiss()
            model.shrinking.add(videos, quality)
            model.pages += Page.Shrinking
            done()
        }) { Text(stringResource(R.string.shrink_go)) }
    }, dismissButton = { TextButton(onDismiss) { Text(stringResource(R.string.cancel)) } })
}

/** What Studio has made smaller, what it is doing and what waits for the user. */
@Composable
fun ShrinkingScreen(model: Model) = Column(Modifier.fillMaxSize()) {
    val s by model.shrinking.state.collectAsStateWithLifecycle()
    val owner = LocalLifecycleOwner.current
    LaunchedEffect(Unit) { owner.repeatOnLifecycle(Lifecycle.State.STARTED) { model.shrinking.watch() } }
    var losing by remember { mutableStateOf<Shrunk?>(null) }
    val shrinking = model.shrinking
    val idle = !s.working

    Header(stringResource(R.string.shrinking), model::back)
    LazyColumn(contentPadding = PaddingValues(16.dp, 8.dp, 16.dp, 24.dp), verticalArrangement = Arrangement.spacedBy(10.dp)) {
        val all = s.all
        s.trouble?.let { item("trouble") { Text(stringResource(it), color = MaterialTheme.colorScheme.error) } }
        if (all == null) {
            if (s.trouble == null) item("asking") { LinearProgressIndicator(Modifier.fillMaxWidth()) }
            return@LazyColumn
        }
        if (!all.ready || !all.able) item("cannot") {
            Text(stringResource(if (all.ready) R.string.shrink_no_gpu else R.string.shrink_no_ffmpeg), color = MaterialTheme.colorScheme.error)
        }
        if (all.waits) item("waits") { Text(stringResource(R.string.shrink_rest), color = MaterialTheme.colorScheme.onSurfaceVariant) }
        val busy = all.now.associateBy { it.id }
        val left = all.videos.filter { it.id !in busy }.groupBy { it.state }
        section(R.string.shrink_ready, left[ShrinkState.READY]) { v ->
            VideoRow(model, v, Modifier.clickable { model.pages += Page.Shrunk(v.id) }) {
                Gain(v)
                Losses(v)
                Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                    TextButton({ model.pages += Page.Shrunk(v.id) }) { Text(stringResource(R.string.shrink_look)) }
                    TextButton({ shrinking.discard(v.id) }, enabled = idle) { Text(stringResource(R.string.shrink_discard)) }
                }
            }
        }
        section(R.string.shrink_review, left[ShrinkState.REVIEW]) { v ->
            VideoRow(model, v) {
                Small(stringResource(R.string.shrink_both, v.lost.mapNotNull { LOST[it] }.map { stringResource(it) }.joinToString()))
                TextButton({ shrinking.undo(v.id) }, enabled = idle) { Text(stringResource(R.string.shrink_undo)) }
                TextButton({ losing = v }, enabled = idle) { Text(stringResource(R.string.shrink_accept)) }
            }
        }
        section(R.string.shrink_now, all.videos.filter { it.id in busy }) { v ->
            val step = busy.getValue(v.id)
            VideoRow(model, v) {
                Step(step)
                TextButton({ shrinking.discard(v.id) }, enabled = idle) { Text(stringResource(R.string.stop)) }
            }
        }
        section(R.string.shrink_error, left[ShrinkState.ERROR]) { v ->
            VideoRow(model, v) {
                Text(stringResource(shrinkTrouble(v.error)), color = MaterialTheme.colorScheme.error, style = MaterialTheme.typography.bodySmall)
                Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                    TextButton({ shrinking.retry(v.id) }, enabled = idle) { Text(stringResource(R.string.try_again)) }
                    Remove(idle) { shrinking.discard(v.id) }
                }
            }
        }
        section(R.string.shrink_send, left[ShrinkState.SEND]) { v ->
            VideoRow(model, v) {
                Gain(v)
                TextButton({ shrinking.discard(v.id) }, enabled = idle) { Text(stringResource(R.string.stop)) }
            }
        }
        section(R.string.shrink_queue, left[ShrinkState.QUEUED]) { v -> VideoRow(model, v) { Small(size(v.size)); Remove(idle) { shrinking.discard(v.id) } } }
        section(R.string.shrink_nogain, left[ShrinkState.NOGAIN]) { v ->
            VideoRow(model, v) { Small(stringResource(R.string.shrink_nogain_text)); Remove(idle) { shrinking.discard(v.id) } }
        }
        section(R.string.done, left[ShrinkState.DONE]) { v -> VideoRow(model, v) { Gain(v); Remove(idle) { shrinking.discard(v.id) } } }
        if (ShrinkState.DONE in left) item("saved") { Small(stringResource(R.string.shrink_saved, size(left.getValue(ShrinkState.DONE).sumOf { it.size - it.newSize }))) }
        if (all.videos.isEmpty()) item("none") { Text(stringResource(R.string.shrink_none), color = MaterialTheme.colorScheme.onSurfaceVariant) }
    }
    losing?.let { v ->
        Ask(stringResource(R.string.shrink_accept_title, v.name), stringResource(R.string.shrink_accept_text), stringResource(R.string.shrink_accept), { losing = null }) {
            shrinking.accept(v.id)
        }
    }
}

private fun LazyListScope.section(title: Int, videos: List<Shrunk>?, row: @Composable (Shrunk) -> Unit) {
    if (videos.isNullOrEmpty()) return
    item("t$title") { Text(stringResource(title), Modifier.padding(top = 8.dp), fontWeight = FontWeight.SemiBold, style = MaterialTheme.typography.titleMedium) }
    items(videos, key = { it.id }) { row(it) }
}

@Composable
private fun size(bytes: Long) = Formatter.formatShortFileSize(LocalContext.current, bytes)

@Composable
private fun Small(text: String) = Text(text, color = MaterialTheme.colorScheme.onSurfaceVariant, style = MaterialTheme.typography.bodySmall)

@Composable
private fun Remove(enabled: Boolean, onClick: () -> Unit) = TextButton(onClick, enabled = enabled) { Text(stringResource(R.string.shrink_remove)) }

/** How much smaller the video is and how close to the original. */
@Composable
private fun Gain(v: Shrunk) {
    Small(stringResource(R.string.shrink_gain, size(v.size), size(v.newSize), percent(v.size, v.newSize)))
    val score = v.score ?: return
    Small(stringResource(R.string.shrink_score, score.roundToInt()) + if (score < ALIKE) " " + stringResource(R.string.shrink_differs_maybe) else "")
}

/** What the new file lacks. */
@Composable
private fun Losses(v: Shrunk) = v.losses.mapNotNull { LOSSES[it] }.forEach {
    Text(stringResource(it), color = MaterialTheme.colorScheme.error, style = MaterialTheme.typography.bodySmall)
}

@Composable
private fun Step(s: ShrinkStep) {
    Small(stringResource(PHASES[s.phase] ?: R.string.preparing))
    if (s.part > 0 && s.part < 1) LinearProgressIndicator({ s.part }, Modifier.fillMaxWidth()) else LinearProgressIndicator(Modifier.fillMaxWidth())
}

@Composable
private fun VideoRow(model: Model, v: Shrunk, modifier: Modifier = Modifier, content: @Composable () -> Unit) = Row(Modifier.fillMaxWidth().clip(RoundedCornerShape(16.dp))
    .background(MaterialTheme.colorScheme.surfaceContainer).then(modifier).padding(10.dp), Arrangement.spacedBy(14.dp)) {
    val context = LocalContext.current
    val device = model.home.link.collectAsStateWithLifecycle().value?.device
    val found by read(model, v.id) { it.catalog.item(v.id) }
    Box(Modifier.size(72.dp).clip(RoundedCornerShape(10.dp)).background(MaterialTheme.colorScheme.surfaceContainerHigh)) {
        val item = found
        if (item != null && device != null) Picture(remember(item.id, item.version, device) { thumbnail(context, device, item) }, null, Modifier.fillMaxSize(), ContentScale.Crop)
    }
    Column(Modifier.weight(1f), Arrangement.spacedBy(2.dp)) {
        Text(v.name, style = MaterialTheme.typography.titleSmall, maxLines = 1, overflow = TextOverflow.MiddleEllipsis)
        content()
    }
}

/** Both versions of one video. Only from here the original can be replaced. */
@OptIn(UnstableApi::class)
@Composable
fun ShrunkScreen(model: Model, id: Long) = Column(Modifier.fillMaxSize()) {
    val s by model.shrinking.state.collectAsStateWithLifecycle()
    val v = remember(id) { s.all?.videos?.find { it.id == id && it.state == ShrinkState.READY } }
    if (v == null) {        // the app was closed meanwhile
        LaunchedEffect(Unit) { model.back() }
        return@Column
    }
    var n by rememberSaveable { mutableIntStateOf(0) }
    var plays by rememberSaveable { mutableStateOf(v.pictures == 0) }
    var ask by remember { mutableStateOf(false) }
    var pair by remember { mutableStateOf<Compared?>(null) }
    var failed by remember { mutableStateOf(false) }
    LaunchedEffect(n, plays) {
        if (plays) return@LaunchedEffect
        pair = null
        failed = false
        pair = model.shrinking.compared(id, n)
        failed = pair == null
    }
    Header(v.name, model::back)
    Box(Modifier.fillMaxWidth().weight(1f).background(Color.Black), Alignment.Center) {
        val shown = pair
        when {
            plays -> Player("studio://$id", remember { { model.shrinking.source(v) } }, Modifier.fillMaxSize())
            shown != null -> Comparison(shown, 1f, R.string.shrink_new)
            failed -> Text(stringResource(R.string.shrink_no_pictures), Modifier.padding(24.dp), Color.White)
            else -> CircularProgressIndicator()
        }
    }
    Column(Modifier.padding(16.dp, 10.dp).navigationBarsPadding(), Arrangement.spacedBy(8.dp)) {
        Row(Modifier.horizontalScroll(rememberScrollState()), Arrangement.spacedBy(8.dp)) {
            repeat(v.pictures) { i -> FilterChip(!plays && n == i, { n = i; plays = false }, { Text(stringResource(R.string.shrink_picture, i + 1)) }) }
            FilterChip(plays, { plays = true }, { Text(stringResource(R.string.shrink_play)) })
        }
        Gain(v)
        Losses(v)
        Button({ ask = true }, Modifier.fillMaxWidth(), enabled = !s.working) { Text(stringResource(R.string.shrink_replace)) }
        OutlinedButton({ model.shrinking.discard(id); model.back() }, Modifier.fillMaxWidth(), enabled = !s.working) { Text(stringResource(R.string.shrink_keep)) }
    }
    if (ask) Ask(stringResource(R.string.shrink_replace_title, v.name),
        (v.losses.mapNotNull { LOSSES[it] } + R.string.shrink_replace_text).map { stringResource(it) }.joinToString("\n\n"), stringResource(R.string.shrink_replace), { ask = false }) {
        model.shrinking.replace(id)
        model.back()
    }
}
