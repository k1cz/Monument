package app.homephotos

import android.graphics.BitmapFactory
import android.text.format.Formatter
import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.horizontalScroll
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.aspectRatio
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.navigationBarsPadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.Button
import androidx.compose.material3.DropdownMenu
import androidx.compose.material3.DropdownMenuItem
import androidx.compose.material3.FilterChip
import androidx.compose.material3.Icon
import androidx.compose.material3.LinearProgressIndicator
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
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
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.selected
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.unit.dp
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import app.homephotos.core.Cleanup
import app.homephotos.core.DeviceException
import app.homephotos.core.Item
import app.homephotos.core.Shelf
import app.homephotos.core.ShrinkPast
import app.homephotos.core.Suggestions
import coil3.SingletonImageLoader
import java.time.LocalDateTime
import java.time.ZoneOffset
import java.time.format.DateTimeFormatter
import java.time.format.FormatStyle
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.Job
import kotlinx.coroutines.cancelAndJoin
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.isActive
import kotlinx.coroutines.launch

/** Compares photos while the app runs. It gives way to a backup and stops when the device does not answer. */
class Comparing(private val home: Home, private val scope: CoroutineScope, private val say: (Int) -> Unit) {
    private val _state = MutableStateFlow<Editing?>(null)
    val state = _state.asStateFlow()
    private var job: Job? = null

    fun start(year: Int?) {
        val before = job
        job = scope.launch(Dispatchers.IO) {
            before?.cancelAndJoin()
            val link = home.link.value ?: return@launch
            val cache = SingletonImageLoader.get(home.context).diskCache
            try {
                link.device.wake()
                link.cleanup.compare(year, { id, version ->
                    cache?.openSnapshot("tn$id.$version")?.use { it.data.toFile().readBytes() }
                }, {
                    while (isActive && home.isBusy) Thread.sleep(2000)
                    !isActive
                }, { done, all ->
                    _state.value = Editing(done, all)
                    if (done > 0 && done % 200 == 0) home.changed()
                }, ::pixels)
            } catch (_: DeviceException) {
                say(R.string.compare_silent)
            } finally {
                _state.value = null
                home.changed()
            }
        }
    }

    fun pause() = job?.cancel()

    private fun pixels(jpeg: ByteArray): Cleanup.Pixels? {
        val b = BitmapFactory.decodeByteArray(jpeg, 0, jpeg.size) ?: return null
        return Cleanup.Pixels(IntArray(b.width * b.height).also { b.getPixels(it, 0, b.width, 0, 0, b.width, b.height) }, b.width, b.height).also { b.recycle() }
    }
}

private enum class Sort(val title: Int) {
    COPIES(R.string.clean_copies), SERIES(R.string.clean_series), BLURRY(R.string.clean_blurry), SHOTS(R.string.clean_shots), VIDEOS(R.string.clean_videos);

    val compares get() = this == COPIES || this == SERIES || this == BLURRY
}

private class Group(val items: List<Item>, val worse: Set<Long>, val same: Boolean)

private fun Suggestions.of(kind: Sort): List<Group> = when (kind) {
    Sort.COPIES -> copies.map { Group(it.items, it.extra, it.same) }
    Sort.SERIES -> series.map { Group(it.items, it.extra, false) }
    Sort.BLURRY -> listOf(Group(blurry, emptySet(), false))
    Sort.SHOTS -> listOf(Group(screenshots, emptySet(), false))
    Sort.VIDEOS -> listOf(Group(videos, emptySet(), false))
}.filter { it.items.isNotEmpty() }

private const val COLUMNS = 3

/** Offers photos that could be thrown away. Nothing is chosen until the user says so, and everything goes to the trash only. */
@Composable
fun CleanupScreen(model: Model) = Column(Modifier.fillMaxSize()) {
    var kind by rememberSaveable { mutableStateOf(Sort.COPIES) }
    var year by rememberSaveable { mutableStateOf<Int?>(null) }
    var picked by rememberSaveable { mutableStateOf(emptyList<Long>()) }
    var ask by remember { mutableStateOf(false) }
    var shrink by remember { mutableStateOf(false) }
    val studio by model.home.studio.collectAsStateWithLifecycle()
    val found by read(model, year) { it.cleanup.suggestions(year) }
    val years by read(model) { it.cleanup.years() }
    val comparing by model.comparing.state.collectAsStateWithLifecycle()
    val context = LocalContext.current
    val past = model.shrinking.state.collectAsStateWithLifecycle().value.all?.past.orEmpty()
    var small by rememberSaveable { mutableStateOf(false) }
    fun done(i: Item) = ShrinkPast.done(i.name, past[i.id])
    if (kind == Sort.VIDEOS && studio != null) LaunchedEffect(studio) { model.shrinking.remember() }
    val smaller = remember(found, kind, past) { if (kind == Sort.VIDEOS) found?.videos.orEmpty().count(::done) else 0 }
    val groups = remember(found, kind, past, small) {
        val all = found?.of(kind).orEmpty()
        if (kind != Sort.VIDEOS || small) all else all.map { g -> Group(g.items.filterNot(::done), g.worse, g.same) }.filter { it.items.isNotEmpty() }
    }
    val shown = remember(groups, picked) { groups.flatMap { it.items }.map { it.id }.toSet().let { all -> picked.filter { it in all } }.toSet() }
    fun size(ids: Collection<Long>) = Formatter.formatShortFileSize(context, ids.sumOf { found?.sizes?.get(it) ?: 0 })

    Header(stringResource(R.string.cleanup), model::back) { Years(years.orEmpty(), year) { year = it; picked = emptyList() } }
    SyncStrip(model)
    Row(Modifier.horizontalScroll(rememberScrollState()).padding(horizontal = 12.dp), Arrangement.spacedBy(8.dp)) {
        Sort.entries.forEach { k -> FilterChip(k == kind, { kind = k; picked = emptyList() }, { Text(stringResource(k.title)) }) }
    }
    LazyColumn(Modifier.weight(1f)) {
        val f = found ?: return@LazyColumn
        if (kind.compares && (comparing != null || f.compared < f.comparable)) item { Progress(model, f, comparing, year) }
        if (kind == Sort.VIDEOS && studio != null) item {
            TextButton({ model.pages += Page.Shrinking }, Modifier.padding(horizontal = 4.dp)) { Text(stringResource(R.string.shrinking)) }
        }
        if (smaller > 0) item {
            TextButton({ small = !small }, Modifier.padding(horizontal = 4.dp)) { Text(stringResource(if (small) R.string.shrink_hide else R.string.shrink_show, smaller)) }
        }
        if (groups.isEmpty()) item {
            Text(stringResource(if (kind.compares && f.compared == 0 && f.comparable > 0) R.string.not_compared else R.string.nothing_to_clean),
                Modifier.padding(16.dp), MaterialTheme.colorScheme.onSurfaceVariant)
        }
        if (groups.any { it.worse.isNotEmpty() }) item {
            TextButton({ picked = groups.flatMap { it.worse }.distinct() }, Modifier.padding(horizontal = 4.dp)) { Text(stringResource(R.string.pick_worse_all)) }
        }
        groups.forEach { g ->
            val id = g.items[0].id
            if (kind == Sort.COPIES || kind == Sort.SERIES) item("t$id") {
                Row(Modifier.fillMaxWidth().padding(start = 16.dp, end = 4.dp, top = 8.dp), verticalAlignment = Alignment.CenterVertically) {
                    Text(listOfNotNull(g.items[0].shot?.let { day(it) }, stringResource(R.string.same_files).takeIf { g.same }).joinToString(" · "), Modifier.weight(1f),
                        style = MaterialTheme.typography.labelLarge)
                    if (g.worse.isNotEmpty()) TextButton({ picked = if (picked.containsAll(g.worse)) picked - g.worse else (picked + g.worse).distinct() }) {
                        Text(stringResource(R.string.pick_worse))
                    }
                }
            }
            items(g.items.chunked(COLUMNS), key = { "r${it[0].id}.$id" }) { row ->
                Row(Modifier.padding(horizontal = 1.dp)) {
                    row.forEach { i ->
                        Candidate(model, i, size(listOf(i.id)), keep = i.id == id && g.worse.isNotEmpty(), on = i.id in shown,
                            if (kind == Sort.VIDEOS) shrinkPast(i.name, past[i.id], false) else null, done(i), Modifier.weight(1f),
                            { model.pages += Page.Viewer(g.items, g.items.indexOf(i), Shelf.Library) }) {
                            picked = if (i.id in picked) picked - i.id else picked + i.id
                        }
                    }
                    repeat(COLUMNS - row.size) { Spacer(Modifier.weight(1f)) }
                }
            }
        }
    }
    if (shown.isNotEmpty()) Column(Modifier.padding(16.dp, 8.dp).navigationBarsPadding()) {
        if (kind == Sort.VIDEOS && studio != null) OutlinedButton({ shrink = true }, Modifier.fillMaxWidth()) { Text(stringResource(R.string.shrink)) }
        Button({ ask = true }, Modifier.fillMaxWidth()) {
            Icon(painterResource(R.drawable.ic_trash), null, Modifier.padding(end = 8.dp))
            Text("${shown.size} · " + stringResource(R.string.to_trash_size, size(shown)))
        }
    }
    if (shrink) ShrinkDialog(model, groups.flatMap { it.items }.filter { it.id in shown }, { shrink = false }) { picked = emptyList() }
    // Photos that would leave behind only others, which may not have the video of a motion photo.
    val leaving = if (kind != Sort.COPIES && kind != Sort.SERIES) emptyList() else groups.filter { !it.same }.flatMap { g ->
        val (away, stay) = g.items.partition { it.id in shown }
        if (stay.isEmpty() || stay.any { it.moving }) emptyList() else away
    }.distinctBy { it.id }
    if (ask) TrashDialog(shown.size, 0, { ask = false },
        stringResource(R.string.clean_all_gone).takeIf { kind == Sort.COPIES || kind == Sort.SERIES }?.takeIf { groups.any { g -> g.items.all { it.id in shown } } },
        { if (leaving.isNotEmpty()) MotionCheck(model, leaving) { lost -> picked = picked - lost; if (shown.all { it in lost }) ask = false } }) {
        ask = false
        model.change(R.string.trashed) { trash(shown) }
        picked = emptyList()
    }
}

@Composable
private fun day(shot: Long) = LocalDateTime.ofEpochSecond(shot, 0, ZoneOffset.UTC)
    .format(DateTimeFormatter.ofLocalizedDateTime(FormatStyle.MEDIUM, FormatStyle.SHORT).withLocale(locale()))

@Composable
private fun Years(years: List<Int>, year: Int?, onPick: (Int?) -> Unit) = Box {
    var open by remember { mutableStateOf(false) }
    TextButton({ open = true }) { Text(year?.toString() ?: stringResource(R.string.all_years)) }
    DropdownMenu(open, { open = false }) {
        (listOf(null) + years).forEach { y ->
            DropdownMenuItem({ Text(y?.toString() ?: stringResource(R.string.all_years)) }, { open = false; onPick(y) })
        }
    }
}

@Composable
private fun Progress(model: Model, f: Suggestions, now: Editing?, year: Int?) = Column(Modifier.padding(16.dp, 8.dp), Arrangement.spacedBy(8.dp)) {
    if (now == null) Text(stringResource(R.string.compare_text), color = MaterialTheme.colorScheme.onSurfaceVariant, style = MaterialTheme.typography.bodySmall)
    val done = now?.done ?: f.compared
    val all = now?.total ?: f.comparable
    if (done > 0 || now != null) {
        Text(stringResource(R.string.compared, done, all), style = MaterialTheme.typography.bodySmall)
        LinearProgressIndicator({ done.toFloat() / maxOf(1, all) }, Modifier.fillMaxWidth())
    }
    if (now == null) Button({ model.comparing.start(year) }) { Text(stringResource(if (f.compared > 0) R.string.compare_on else R.string.compare)) }
    else OutlinedButton({ model.comparing.pause() }) { Text(stringResource(R.string.pause)) }
}

/** A tap shows the photo large, the circle in the corner selects it. */
@Composable
private fun Candidate(model: Model, item: Item, size: String, keep: Boolean, on: Boolean, past: String?, small: Boolean, modifier: Modifier, onOpen: () -> Unit, onFlip: () -> Unit) {
    val context = LocalContext.current
    val device = model.home.link.collectAsStateWithLifecycle().value?.device ?: return
    val select = stringResource(R.string.select) + " " + item.name
    Box(modifier.aspectRatio(1f).padding(1.dp).background(MaterialTheme.colorScheme.surfaceContainerHigh).clickable(onClick = onOpen)
        .semantics { contentDescription = item.name }) {
        Picture(remember(item.id, item.version, device) { thumbnail(context, device, item.id, item.version) }, null,
            Modifier.fillMaxSize().padding(if (on) 8.dp else 0.dp), ContentScale.Fit)
        if (item.moving) MotionMark(Modifier.align(Alignment.TopEnd).padding(5.dp).size(17.dp))
        val label = Modifier.padding(4.dp).background(Color(0xAA000000), RoundedCornerShape(4.dp)).padding(4.dp, 1.dp)
        Text(if (item.video) duration(item.seconds) + " · " + size else size, Modifier.align(Alignment.BottomEnd).then(label), Color.White, style = MaterialTheme.typography.labelSmall)
        if (keep) Text(stringResource(R.string.keep), Modifier.align(Alignment.BottomStart).padding(4.dp)
            .background(MaterialTheme.colorScheme.primary, RoundedCornerShape(4.dp)).padding(4.dp, 1.dp), MaterialTheme.colorScheme.onPrimary, style = MaterialTheme.typography.labelSmall)
        // the circle for selecting is in the other corner
        past?.let {
            val colors = MaterialTheme.colorScheme
            Text(it, Modifier.align(Alignment.TopEnd).padding(start = 40.dp, top = 4.dp, end = 4.dp)
                .background(if (small) colors.primary else Color(0xAA000000), RoundedCornerShape(4.dp)).padding(4.dp, 1.dp),
                if (small) colors.onPrimary else Color.White, style = MaterialTheme.typography.labelSmall)
        }
        Box(Modifier.size(44.dp).clickable(onClick = onFlip).semantics { contentDescription = select; selected = on }.padding(8.dp)) {
            if (on) Icon(painterResource(R.drawable.ic_check), null, Modifier.size(24.dp).background(MaterialTheme.colorScheme.primary, CircleShape).padding(3.dp), MaterialTheme.colorScheme.onPrimary)
            else Box(Modifier.size(24.dp).background(Color(0x66000000), CircleShape).padding(2.dp)) { Box(Modifier.fillMaxSize().background(Color(0x66FFFFFF), CircleShape)) }
        }
    }
}
