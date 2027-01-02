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
import androidx.compose.foundation.layout.FlowRow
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
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.Button
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.FilterChip
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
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
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.res.pluralStringResource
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
import app.homephotos.core.LogVideos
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
import kotlinx.coroutines.flow.first
import kotlinx.coroutines.flow.update
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import kotlinx.coroutines.withTimeoutOrNull

/** [all] is null until Studio answers, [working] while it is being told something. [told] of [telling] confirmed videos Studio has taken so far. */
data class Shrinkage(val all: Shrinks? = null, val trouble: Int? = null, val working: Boolean = false, val told: Int = 0, val telling: Int = 0) {
    val busy get() = all?.videos.orEmpty().any { it.state == ShrinkState.QUEUED || it.state == ShrinkState.SEND }
}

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
            if (_state.value.busy) delay(2000) else withTimeoutOrNull(15_000) { _state.first { it.busy } }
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

    /** When it cannot be found out, nothing is said: Studio looks again before it starts and leaves such a video alone. */
    suspend fun logs(videos: List<Long>): LogVideos = try {
        ask { it.shrinkLogs(videos, serial()) }
    } catch (e: DeviceException) {
        home.journal.add("Smaller video, Log: ${Journal.brief(e)}")
        null
    } ?: LogVideos(unknown = videos.size)

    fun add(videos: List<Long>, quality: String) = tell { it.shrinkAdd(videos, quality, serial()) }

    /** Studio does them one after another and stops at the first that fails. A video it does not take does not hold up the others. */
    fun replace(videos: List<Long>) = tell(videos.size) { studio ->
        var refused: ShrinkFailed? = null
        for (video in videos) try {
            studio.shrinkReplace(video, serial())
            _state.update { it.copy(told = it.told + 1) }
        } catch (e: ShrinkFailed) {
            if (e.why !in PASSING) throw e
            refused = e
        }
        refused?.let { throw it }
    }
    fun accept(video: Long) = tell { it.shrinkAccept(video, serial()) }
    fun undo(video: Long) = tell { it.shrinkUndo(video, serial()) }
    fun retry(videos: List<Long>) = tell { it.shrinkRetry(videos, ShrinkState.ERROR, serial()) }
    fun discard(video: Long) = tell { it.shrinkDiscard(video, serial()) }
    fun discard(videos: List<Long>, state: ShrinkState) = tell { it.shrinkDiscard(videos, state, serial()) }

    private fun tell(telling: Int = 0, what: (Studio) -> Unit) {
        if (_state.value.working) return
        _state.update { it.copy(working = true, trouble = null, told = 0, telling = telling) }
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

    private companion object {
        /** Reasons that say something about one video only. */
        val PASSING = setOf("state", "gone")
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
    "log" -> R.string.shrink_log
    "interlaced" -> R.string.shrink_interlaced
    "changed" -> R.string.shrink_changed
    "trash" -> R.string.shrink_trash
    "refused" -> R.string.shrink_refused
    "folder" -> R.string.shrink_folder
    "unfiled" -> R.string.shrink_unfiled
    "cut" -> R.string.shrink_cut
    "broken" -> R.string.shrink_broken
    "ruin" -> R.string.shrink_ruin
    "frames" -> R.string.shrink_frames
    "unlike" -> R.string.shrink_unlike
    "differs" -> R.string.shrink_differs
    "silent" -> R.string.film_silent
    "old" -> R.string.shrink_old
    else -> R.string.shrink_failed
}

/** Studio would only refuse these again. */
private val HOPELESS = setOf("log", "cut", "interlaced")

/** What to expect from another try, where it is known. */
private fun shrinkAdvice(why: String?) = when (why) {
    "unfiled" -> R.string.shrink_unfiled_more
    "frames" -> R.string.shrink_frames_more
    else -> null
}

private val PHASES = mapOf("download" to R.string.shrink_download, "encode" to R.string.shrink_encode, "check" to R.string.shrink_check,
    "compare" to R.string.shrink_compare, "upload" to R.string.shrink_upload, "wait" to R.string.shrink_wait, "verify" to R.string.shrink_verify,
    "transfer" to R.string.shrink_transfer)
private val LOSSES = mapOf("hdr10" to R.string.shrink_hdr10, "dolby" to R.string.shrink_dolby, "telemetry" to R.string.shrink_telemetry)
private val LOST = mapOf("date" to R.string.lost_date, "place" to R.string.lost_place, "albums" to R.string.lost_albums, "cover" to R.string.lost_cover,
    "fav" to R.string.lost_favorite, "people" to R.string.lost_people)
private val QUALITIES = listOf("high" to R.string.shrink_high, "normal" to R.string.shrink_normal, "small" to R.string.shrink_small)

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

private const val NAMED = 3

@Composable
fun ShrinkDialog(model: Model, picked: List<Item>, onDismiss: () -> Unit, done: () -> Unit) {
    val past = model.shrinking.state.collectAsStateWithLifecycle().value.all?.past.orEmpty()
    LaunchedEffect(Unit) { model.shrinking.remember() }
    val videos = picked.filterNot { ShrinkPast.done(it.name, past[it.id]) }.map { it.id }
    if (videos.isEmpty()) return AlertDialog(onDismiss, title = { Text(stringResource(R.string.shrink)) }, text = { Text(stringResource(R.string.shrink_all_done)) },
        confirmButton = { TextButton(onDismiss) { Text(stringResource(R.string.done)) } })
    var logs by remember { mutableStateOf<LogVideos?>(null) }
    LaunchedEffect(Unit) { logs = model.shrinking.logs(videos) }
    var opening by remember { mutableStateOf<Item?>(null) }
    val found = logs?.found.orEmpty()
    val shot = picked.filter { it.id in found }
    val rest = videos.filter { it !in found }
    opening?.let { return LogDialog(model, it) { opening = null } }
    val warning = if (found.isEmpty()) null else {
        val names = shot.map { it.name.substringAfterLast('/') }
        stringResource(R.string.shrink_log_found, names.take(NAMED).joinToString() + if (names.size > NAMED) " " + stringResource(R.string.shrink_log_more, names.size - NAMED) else "") + "\n\n" + stringResource(R.string.shrink_log)
    }
    if (rest.isEmpty()) return AlertDialog(onDismiss, title = { Text(stringResource(R.string.shrink)) }, text = {
        Column(Modifier.verticalScroll(rememberScrollState())) {
            Text(warning.orEmpty())
            LogLinks(shot) { opening = it }
        }
    }, confirmButton = { TextButton(onDismiss) { Text(stringResource(R.string.done)) } })
    val before = rest.singleOrNull()?.let { past[it] }?.tried.orEmpty()
    var quality by rememberSaveable { mutableStateOf("normal") }
    AlertDialog(onDismiss, title = { Text(stringResource(R.string.shrink_title, rest.size)) }, text = {
        Column(Modifier.verticalScroll(rememberScrollState()), Arrangement.spacedBy(8.dp)) {
            Text(stringResource(R.string.shrink_text))
            warning?.let { Text(it, color = MaterialTheme.colorScheme.error) }
            LogLinks(shot) { opening = it }
            if (videos.size < picked.size) Text(stringResource(R.string.shrink_skipped, picked.size - videos.size))
            FlowRow(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                QUALITIES.forEach { (key, name) -> FilterChip(key == quality, { quality = key }, { Text(stringResource(name)) }) }
            }
            before.find { it.quality == quality }?.let { Text(stringResource(R.string.shrink_again, percent(it.size, it.newSize)), color = MaterialTheme.colorScheme.primary) }
            val asked = logs
            if (asked == null) {
                Text(stringResource(R.string.shrink_log_ask), style = MaterialTheme.typography.bodySmall)
                LinearProgressIndicator(Modifier.fillMaxWidth())
            } else if (asked.unknown > 0) Text(stringResource(R.string.shrink_log_unknown, asked.unknown), style = MaterialTheme.typography.bodySmall)
        }
    }, confirmButton = {
        TextButton({
            onDismiss()
            model.shrinking.add(rest, quality)
            model.pages += Page.Shrinking
            done()
        }, enabled = logs != null) { Text(stringResource(R.string.shrink_go)) }
    }, dismissButton = { TextButton(onDismiss) { Text(stringResource(R.string.cancel)) } })
}

@Composable
private fun LogLinks(videos: List<Item>, open: (Item) -> Unit) = videos.take(NAMED).forEach { v ->
    TextButton({ open(v) }) { Text(if (videos.size == 1) stringResource(R.string.log_open) else stringResource(R.string.log_open_one, v.name.substringAfterLast('/'))) }
}

/** What Studio has made smaller, what it is doing and what waits for the user. */
@Composable
fun ShrinkingScreen(model: Model) = Column(Modifier.fillMaxSize()) {
    val s by model.shrinking.state.collectAsStateWithLifecycle()
    val owner = LocalLifecycleOwner.current
    LaunchedEffect(Unit) { owner.repeatOnLifecycle(Lifecycle.State.STARTED) { model.shrinking.watch() } }
    var losing by remember { mutableStateOf<Shrunk?>(null) }
    var replacing by remember { mutableStateOf(emptyList<Shrunk>()) }
    var picked by rememberSaveable { mutableStateOf(emptyList<String>()) }
    var opening by remember { mutableStateOf<Item?>(null) }
    val shrinking = model.shrinking
    val idle = !s.working

    Header(stringResource(R.string.shrinking), model::back)
    ShrinkNews(s)
    LazyColumn(contentPadding = PaddingValues(16.dp, 8.dp, 16.dp, 24.dp), verticalArrangement = Arrangement.spacedBy(10.dp)) {
        val all = s.all
        if (all == null) {
            if (s.trouble == null) item("asking") { LinearProgressIndicator(Modifier.fillMaxWidth()) }
            return@LazyColumn
        }
        if (!all.ready || !all.able) item("cannot") {
            Text(stringResource(if (all.ready) R.string.shrink_no_gpu else R.string.shrink_no_ffmpeg), color = MaterialTheme.colorScheme.error)
        }
        val busy = all.now.associateBy { it.id }
        val left = all.videos.filter { it.id !in busy }.groupBy { it.state }
        val ready = left[ShrinkState.READY].orEmpty()
        if (ready.any { it.halted } && ShrinkState.ERROR in left) item("halted") { Text(stringResource(R.string.shrink_halted), color = MaterialTheme.colorScheme.error) }
        section(R.string.shrink_now, all.videos.filter { it.id in busy }) { v ->
            val step = busy.getValue(v.id)
            VideoRow(model, v) {
                Step(step)
                TextButton({ shrinking.discard(v.id) }, enabled = idle) { Text(stringResource(R.string.stop)) }
            }
        }
        section(R.string.shrink_ready, ready, {
            if (ready.size > 1) Column {
                val safe = ready.filter { it.safe }
                if (safe.isNotEmpty()) Button({ replacing = safe }, enabled = idle) {
                    Text(stringResource(if (safe.size < ready.size) R.string.shrink_replace_safe else R.string.shrink_replace_all, safe.size))
                }
                if (safe.size < ready.size) OutlinedButton({ replacing = ready }, enabled = idle) { Text(stringResource(R.string.shrink_replace_all, ready.size)) }
            }
        }) { v ->
            VideoRow(model, v, Modifier.clickable { model.pages += Page.Shrunk(v.id) }) {
                Gain(v)
                Losses(v)
                Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                    TextButton({ model.pages += Page.Shrunk(v.id) }) { Text(stringResource(R.string.shrink_look)) }
                    TextButton({ replacing = listOf(v) }, enabled = idle) { Text(stringResource(R.string.shrink_swap)) }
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
        val failed = left[ShrinkState.ERROR].orEmpty()
        if (failed.isNotEmpty()) item("failed") { Title(stringResource(R.string.shrink_error)) }
        failed.groupBy { it.why }.entries.sortedByDescending { it.value.size }.forEach { (why, videos) ->
            failures("$why", videos, { "${it.id}" }, picked, { picked = it }, {
                Text(stringResource(shrinkTrouble(why)), color = MaterialTheme.colorScheme.error, style = MaterialTheme.typography.bodyMedium)
                shrinkAdvice(why)?.let { Small(stringResource(it)) }
            }, idle, if (why in HOPELESS) null else { some -> shrinking.retry(some.map { it.id }) }, R.string.fail_remove, { some -> shrinking.discard(some.map { it.id }, ShrinkState.ERROR) }) { v ->
                VideoLine(model, v, size(v.size)) { item -> if (why == "log" && item != null) TextButton({ opening = item }) { Text(stringResource(R.string.fail_open)) } }
            }
        }
        val send = left[ShrinkState.SEND].orEmpty()
        section(R.string.shrink_send, send, {
            if (send.size > 1) OutlinedButton({ shrinking.discard(send.map { it.id }, ShrinkState.SEND) }, enabled = idle) { Text(stringResource(R.string.shrink_stop_all, send.size)) }
        }) { v ->
            VideoRow(model, v) {
                Gain(v)
                TextButton({ shrinking.discard(v.id) }, enabled = idle) { Text(stringResource(R.string.stop)) }
            }
        }
        fun plain(title: Int, state: ShrinkState, note: Int? = null, text: @Composable (Shrunk) -> String) {
            val videos = left[state] ?: return
            section(title, videos, {
                note?.let { Small(stringResource(it)) }
                if (videos.size > 1) OutlinedButton({ shrinking.discard(videos.map { it.id }, state) }, enabled = idle) { Text(stringResource(R.string.fail_remove_all, videos.size)) }
            }) { v ->
                VideoLine(model, v, text(v), Modifier.clip(RoundedCornerShape(16.dp)).background(MaterialTheme.colorScheme.surfaceContainer)) {
                    IconButton({ shrinking.discard(v.id) }, enabled = idle) { Icon(painterResource(R.drawable.ic_close), stringResource(R.string.fail_remove_one, v.name), Modifier.size(20.dp)) }
                }
            }
        }
        plain(R.string.shrink_queue, ShrinkState.QUEUED) { size(it.size) }
        plain(R.string.shrink_nogain, ShrinkState.NOGAIN, R.string.shrink_nogain_text) { size(it.size) }
        plain(R.string.done, ShrinkState.DONE) { stringResource(R.string.shrink_gain, size(it.size), size(it.newSize), percent(it.size, it.newSize)) }
        if (ShrinkState.DONE in left) item("saved") { Small(stringResource(R.string.shrink_saved, size(left.getValue(ShrinkState.DONE).sumOf { it.size - it.newSize }))) }
        if (all.videos.isEmpty()) item("none") { Text(stringResource(R.string.shrink_none), color = MaterialTheme.colorScheme.onSurfaceVariant) }
    }
    opening?.let { LogDialog(model, it) { opening = null } }
    losing?.let { v ->
        Ask(stringResource(R.string.shrink_accept_title, v.name), stringResource(R.string.shrink_accept_text), stringResource(R.string.shrink_accept), { losing = null }) {
            shrinking.accept(v.id)
        }
    }
    val chosen = replacing      // the question forgets them before it gives the answer
    if (chosen.isNotEmpty()) AskReplace(chosen, { replacing = emptyList() }) { shrinking.replace(chosen.map { it.id }) }
}

/** What has become of the last tap and what the computer is doing. It stays above the list, which can be long. */
@Composable
private fun ShrinkNews(s: Shrinkage) = Column(Modifier.fillMaxWidth().padding(horizontal = 16.dp), Arrangement.spacedBy(6.dp)) {
    s.trouble?.let { Text(stringResource(it), color = MaterialTheme.colorScheme.error) }
    val told = when {
        s.telling == 0 -> null
        s.working -> stringResource(R.string.shrink_telling, s.told, s.telling)
        s.told > 0 -> pluralStringResource(R.plurals.shrink_told, s.told, s.told)
        else -> null
    }
    told?.let { Text(it, color = MaterialTheme.colorScheme.primary) }
    if (s.working) LinearProgressIndicator(Modifier.fillMaxWidth())
    val step = s.all?.now?.firstOrNull()
    val waiting = s.all?.videos.orEmpty().count { it.state == ShrinkState.SEND && it.id != step?.id }
    val lines = listOfNotNull(step?.let { doing(it) }, waiting.takeIf { it > 0 }?.let { stringResource(R.string.shrink_waiting, it) })
    if (lines.isNotEmpty()) Text(lines.joinToString(" · "))
    if (s.all?.waits == true) Small(stringResource(R.string.shrink_rest))
}

/** The originals go to the trash only after this. Says of how many videos something is lost. */
@Composable
private fun AskReplace(videos: List<Shrunk>, onDismiss: () -> Unit, onYes: () -> Unit) {
    val one = videos.singleOrNull()
    @Composable
    fun of(note: Int, which: (Shrunk) -> Boolean): String? {
        val n = videos.count(which)
        return if (n == 0) null else if (one != null) stringResource(note) else stringResource(R.string.shrink_some, n, videos.size, stringResource(note))
    }
    val text = LOSSES.mapNotNull { (key, note) -> of(note) { key in it.losses } } +
        listOfNotNull(of(R.string.shrink_no_score) { it.score == null }, of(R.string.shrink_visible) { v -> v.score?.let { it < Shrunk.ALIKE } == true },
            stringResource(if (one != null) R.string.shrink_replace_text else R.string.shrink_replace_many))
    Ask(if (one != null) stringResource(R.string.shrink_replace_title, one.name) else stringResource(R.string.shrink_replace_count, videos.size),
        text.joinToString("\n\n"), stringResource(if (one != null) R.string.shrink_replace else R.string.shrink_swap), onDismiss, onYes)
}

/** Shows among the albums what Studio does with videos, wherever it was started, and what waits for the user. */
@Composable
fun ShrinkCard(model: Model) {
    val s by model.shrinking.state.collectAsStateWithLifecycle()
    val owner = LocalLifecycleOwner.current
    LaunchedEffect(Unit) { owner.repeatOnLifecycle(Lifecycle.State.STARTED) { model.shrinking.watch() } }
    if (s.trouble == StudioTrouble.LIMITED.text) return        // this phone may only edit photos
    val videos = s.all?.videos.orEmpty()
    val step = s.all?.now?.firstOrNull()
    fun count(vararg states: ShrinkState) = videos.count { it.state in states && it.id != step?.id }
    val lines = listOfNotNull(step?.let { doing(it) },
        count(ShrinkState.READY, ShrinkState.REVIEW).takeIf { it > 0 }?.let { stringResource(R.string.shrink_yours, it) },
        count(ShrinkState.QUEUED, ShrinkState.SEND).takeIf { it > 0 }?.let { stringResource(R.string.in_queue, it) },
        count(ShrinkState.ERROR).takeIf { it > 0 }?.let { stringResource(R.string.failed_list, it) })
    Row(Modifier.fillMaxWidth().clip(RoundedCornerShape(16.dp)).background(MaterialTheme.colorScheme.surfaceContainer).clickable { model.pages += Page.Shrinking }
        .padding(16.dp, 12.dp), Arrangement.spacedBy(14.dp), Alignment.CenterVertically) {
        Icon(painterResource(R.drawable.ic_computer), null, Modifier.size(22.dp), MaterialTheme.colorScheme.primary)
        Column(Modifier.weight(1f), Arrangement.spacedBy(4.dp)) {
            Text(stringResource(R.string.shrinking), style = MaterialTheme.typography.titleSmall)
            Small(s.trouble?.let { stringResource(it) } ?: lines.joinToString(" · ").ifEmpty { stringResource(R.string.shrink_idle) })
            if (step != null && s.trouble == null) Bar(step.part)
        }
    }
}

private fun LazyListScope.section(title: Int, videos: List<Shrunk>?, top: @Composable () -> Unit = {}, row: @Composable (Shrunk) -> Unit) {
    if (videos.isNullOrEmpty()) return
    item("t$title") {
        Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
            Title(stringResource(title))
            top()
        }
    }
    items(videos, key = { it.id }) { row(it) }
}

@Composable
private fun size(bytes: Long) = Formatter.formatShortFileSize(LocalContext.current, bytes)

@Composable
fun Small(text: String, modifier: Modifier = Modifier) = Text(text, modifier, color = MaterialTheme.colorScheme.onSurfaceVariant, style = MaterialTheme.typography.bodySmall)

@Composable
private fun Title(text: String) = Text(text, Modifier.padding(top = 8.dp), fontWeight = FontWeight.SemiBold, style = MaterialTheme.typography.titleMedium)

/** How much smaller the video is and how close to the original. */
@Composable
private fun Gain(v: Shrunk) {
    Small(stringResource(R.string.shrink_gain, size(v.size), size(v.newSize), percent(v.size, v.newSize)))
    val score = v.score ?: return if (v.state == ShrinkState.READY) Small(stringResource(R.string.shrink_no_score)) else Unit
    Small(stringResource(R.string.shrink_score, score.roundToInt()) + if (score < Shrunk.ALIKE) " " + stringResource(R.string.shrink_differs_maybe) else "")
}

/** What the new file lacks. */
@Composable
private fun Losses(v: Shrunk) = v.losses.mapNotNull { LOSSES[it] }.forEach {
    Text(stringResource(it), color = MaterialTheme.colorScheme.error, style = MaterialTheme.typography.bodySmall)
}

@Composable
private fun Step(s: ShrinkStep) {
    Small(doing(s))
    Bar(s.part)
}

@Composable
private fun doing(s: ShrinkStep) = stringResource(PHASES[s.phase] ?: R.string.preparing) + if (s.part > 0 && s.part < 1) " ${(s.part * 100).toInt()}\u00a0%" else ""

@Composable
private fun Bar(part: Float) = if (part > 0 && part < 1) LinearProgressIndicator({ part }, Modifier.fillMaxWidth()) else LinearProgressIndicator(Modifier.fillMaxWidth())

@Composable
private fun VideoRow(model: Model, v: Shrunk, modifier: Modifier = Modifier, content: @Composable () -> Unit) = Row(Modifier.fillMaxWidth().clip(RoundedCornerShape(16.dp))
    .background(MaterialTheme.colorScheme.surfaceContainer).then(modifier).padding(10.dp), Arrangement.spacedBy(14.dp)) {
    val context = LocalContext.current
    val device = model.home.link.collectAsStateWithLifecycle().value?.device
    val found by read(model, v.shown) { l -> v.shown.firstNotNullOfOrNull(l.catalog::item) }
    Box(Modifier.size(72.dp).clip(RoundedCornerShape(10.dp)).background(MaterialTheme.colorScheme.surfaceContainerHigh)) {
        val item = found
        if (item != null && device != null) Picture(remember(item.id, item.version, device) { thumbnail(context, device, item) }, null, Modifier.fillMaxSize(), ContentScale.Crop)
    }
    Column(Modifier.weight(1f), Arrangement.spacedBy(2.dp)) {
        Text(v.name, style = MaterialTheme.typography.titleSmall, maxLines = 1, overflow = TextOverflow.MiddleEllipsis)
        content()
    }
}

/** A video in one low row. */
@Composable
private fun VideoLine(model: Model, v: Shrunk, text: String, modifier: Modifier = Modifier, end: @Composable (Item?) -> Unit) {
    val context = LocalContext.current
    val device = model.home.link.collectAsStateWithLifecycle().value?.device
    val found by read(model, v.shown) { l -> v.shown.firstNotNullOfOrNull(l.catalog::item) }
    LowRow(v.name, text, modifier, {
        val item = found
        if (item != null && device != null) Picture(remember(item.id, item.version, device) { thumbnail(context, device, item) }, null, Modifier.fillMaxSize(), ContentScale.Crop)
    }) { end(found) }
}

/** Both versions of one video. */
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
    if (ask) AskReplace(listOf(v), { ask = false }) {
        model.shrinking.replace(listOf(id))
        model.back()
    }
}
