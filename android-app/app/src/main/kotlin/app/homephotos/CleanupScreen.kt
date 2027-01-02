package app.homephotos

import android.graphics.BitmapFactory
import android.text.format.Formatter
import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.FlowRow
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
import androidx.compose.foundation.lazy.rememberLazyListState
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
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import app.homephotos.core.Cleanup
import app.homephotos.core.DeviceException
import app.homephotos.core.EditingFailed
import app.homephotos.core.Item
import app.homephotos.core.Kinds
import app.homephotos.core.KindsFailed
import app.homephotos.core.Shelf
import app.homephotos.core.ShrinkPast
import app.homephotos.core.Sign
import app.homephotos.core.Stamps
import app.homephotos.core.Suggestions
import coil3.SingletonImageLoader
import java.time.LocalDateTime
import java.time.Month
import java.time.ZoneOffset
import java.time.format.DateTimeFormatter
import java.time.format.FormatStyle
import java.time.format.TextStyle
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.Job
import kotlinx.coroutines.cancelAndJoin
import kotlinx.coroutines.delay
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.flow.update
import kotlinx.coroutines.isActive
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext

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
    COPIES(R.string.clean_copies), KINDS(R.string.clean_kinds), SERIES(R.string.clean_series), BLURRY(R.string.clean_blurry), SHOTS(R.string.clean_shots), VIDEOS(R.string.clean_videos), STAMPS(R.string.clean_stamps);

    val compares get() = this == COPIES || this == SERIES || this == BLURRY
    val groups get() = this == COPIES || this == SERIES
}

/** What Studio sees in photos; it is asked while the list is on the screen. */
class Sorting(private val home: Home, private val trouble: (DeviceException) -> StudioTrouble) {
    data class State(val kinds: Kinds? = null, val trouble: Int? = null)
    private val _state = MutableStateFlow(State())
    val state = _state.asStateFlow()

    /** Ends when Studio has sorted what it can. */
    suspend fun load() {
        var start = true
        while (true) {
            val studio = home.studio.value ?: return
            try {
                val kinds = withContext(Dispatchers.IO) { studio.kinds(start, home.pairing?.who?.serial.orEmpty()) }
                _state.value = State(kinds)
                if (!kinds.busy) return
            } catch (e: DeviceException) {
                _state.update { it.copy(trouble = if (e is KindsFailed) (if (e.why == "old") R.string.shrink_old else StudioTrouble.FAILED.text) else trouble(e).text) }
                return
            }
            start = false
            delay(1500)
        }
    }
}

/** Photos with a stamp of a phone; Studio is asked while the list is on the screen. */
class Stamping(private val home: Home, private val trouble: (DeviceException) -> StudioTrouble) {
    data class State(val stamps: Stamps? = null, val trouble: Int? = null)
    private val _state = MutableStateFlow(State())
    val state = _state.asStateFlow()

    suspend fun load() {
        val studio = home.studio.value ?: return
        try {
            _state.value = State(withContext(Dispatchers.IO) { studio.stamps(home.pairing?.who?.serial.orEmpty()) })
        } catch (e: DeviceException) {
            _state.update { it.copy(trouble = if (e is EditingFailed) (if (e.why == "old") R.string.shrink_old else StudioTrouble.FAILED.text) else trouble(e).text) }
        }
    }
}

/** What is in the photo: known to the phone by [sign], or to Studio by the name of the [kind]. */
private enum class What(val title: Int, val sign: Sign? = null, val kind: String? = null) {
    ANY(R.string.what_any), DRAWN(R.string.what_draw, kind = "draw"), GRAPHIC(R.string.what_graphic, kind = "graphic"), SCREEN(R.string.what_screen, kind = "screen"),
    PAPER(R.string.what_doc, kind = "doc"), BLANK(R.string.what_blank, kind = "blank"), WHATSAPP(R.string.what_whatsapp, Sign.WHATSAPP), PLAIN(R.string.what_plain, Sign.PLAIN)
}

private enum class Whom(val title: Int, vararg val signs: Sign) {
    ANYONE(R.string.whom_any), NOBODY(R.string.whom_nobody, Sign.NO_FACE, Sign.STRANGER), NO_FACE(R.string.whom_no_face, Sign.NO_FACE), STRANGER(R.string.whom_stranger, Sign.STRANGER)
}

private enum class Likeness(val title: Int) { ALL(R.string.groups_all), SAME(R.string.groups_same), ALIKE(R.string.groups_alike);

    fun has(same: Boolean) = this == ALL || same == (this == SAME)
}

private enum class Medium(val title: Int) {
    ANY(R.string.medium_any), PHOTOS(R.string.medium_photos), VIDEOS(R.string.medium_videos);

    fun has(item: Item) = this == ANY || item.video == (this == VIDEOS)
}

private class Group(val items: List<Item>, val worse: Set<Long>, val same: Boolean, val sure: Boolean = true)

private fun Suggestions.of(kind: Sort): List<Group> = when (kind) {
    Sort.COPIES -> copies.map { Group(it.items, it.extra, it.same, it.sure) }
    Sort.SERIES -> series.map { Group(it.items, it.extra, false) }
    Sort.BLURRY -> listOf(Group(blurry, emptySet(), false))
    Sort.SHOTS -> listOf(Group(screenshots, emptySet(), false))
    Sort.VIDEOS -> listOf(Group(videos, emptySet(), false))
    Sort.KINDS, Sort.STAMPS -> listOf(Group(all, emptySet(), false))
}

/** Leaves only items that [which] wants. A group stays whole and goes by the photo that is to be kept. */
private fun List<Group>.only(kind: Sort, which: (Item) -> Boolean) = if (kind.groups) filter { which(it.items[0]) }
    else map { g -> Group(g.items.filter(which), g.worse, g.same) }.filter { it.items.isNotEmpty() }

private const val COLUMNS = 3

/** Offers photos that could be thrown away. Nothing is chosen until the user says so, and everything goes to the trash only. */
@Composable
fun CleanupScreen(model: Model) = Column(Modifier.fillMaxSize()) {
    var kind by rememberSaveable { mutableStateOf(Sort.COPIES) }
    var year by rememberSaveable { mutableStateOf<Int?>(null) }
    var month by rememberSaveable { mutableStateOf<Int?>(null) }
    var maker by rememberSaveable { mutableStateOf<String?>(null) }
    var likeness by rememberSaveable { mutableStateOf(Likeness.ALL) }
    var medium by rememberSaveable { mutableStateOf(Medium.ANY) }
    var what by rememberSaveable { mutableStateOf<What?>(null) }
    var whom by rememberSaveable { mutableStateOf(Whom.ANYONE) }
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
    val seen by model.sorting.state.collectAsStateWithLifecycle()
    if (kind == Sort.KINDS && studio != null) LaunchedEffect(studio) { model.sorting.load() }
    val stamps by model.stamps.state.collectAsStateWithLifecycle()
    var finished by rememberSaveable { mutableStateOf(false) }
    if (kind == Sort.STAMPS && studio != null) LaunchedEffect(studio) { model.stamps.load() }
    val sought = what ?: if (studio != null) What.DRAWN else What.WHATSAPP
    /** Everything but the month. */
    val offered = remember(found, kind, past, small, sought, whom, seen, likeness, medium, stamps, finished) {
        val all = found?.of(kind).orEmpty()
        when (kind) {
            Sort.STAMPS -> stamps.stamps?.run { if (finished) done else waiting }.orEmpty().let { ids -> all.only(kind) { it.id in ids } }
            Sort.VIDEOS -> all.only(kind) { small || !done(it) }
            Sort.COPIES -> all.filter { likeness.has(it.same) && medium.has(it.items[0]) }
            Sort.KINDS -> if (sought == What.ANY && whom == Whom.ANYONE) emptyList() else all.only(kind) { found!!.shows(it, sought, seen.kinds) && found!!.shows(it, whom) }
            else -> all.only(kind) { true }
        }
    }
    val groups = remember(offered, month, maker) {
        offered.only(kind) { (month == null || it.month == month) && (kind != Sort.VIDEOS || maker == null || found?.makers?.get(it.id) == maker) }
    }
    val shown = remember(groups, picked) { groups.flatMap { it.items }.map { it.id }.toSet().let { all -> picked.filter { it in all } }.toSet() }
    fun size(ids: Collection<Long>) = Formatter.formatShortFileSize(context, ids.sumOf { found?.sizes?.get(it) ?: 0 })

    val list = rememberLazyListState()      // kept while two photos are compared
    var beside by rememberSaveable { mutableStateOf<Long?>(null) }
    val pairs = remember(groups) { if (kind == Sort.COPIES || kind == Sort.SERIES) groups.map { it.items }.filter { it.size > 1 } else emptyList() }
    val start = pairs.indexOfFirst { it[0].id == beside }
    if (start >= 0) {
        Beside(model, pairs, start, picked, { i -> listOfNotNull(i.shot?.let { day(it) }, size(listOf(i.id))).joinToString(" · ") }, { picked = if (it in picked) picked - it else picked + it }) { beside = null }
        return@Column
    }

    Header(stringResource(R.string.cleanup), model::back)
    SyncStrip(model)
    // everything is in sight: a row that scrolls to the side hides what does not fit
    FlowRow(Modifier.padding(horizontal = 12.dp), Arrangement.spacedBy(8.dp)) {
        fun count(items: List<Item>) = "${items.size} · ${size(items.map { it.id })}"
        Choice(R.string.clean_what, stringResource(kind.title), true, { Sort.entries.filter { it != Sort.STAMPS || studio != null }.map { Option(it, stringResource(it.title)) } }) { kind = it; picked = emptyList() }
        @Composable
        fun named(y: Int?) = if (y == null) stringResource(R.string.all_years) else if (y == Cleanup.UNDATED) stringResource(R.string.no_date) else "$y"
        Choice(R.string.year, named(year), year != null, { (listOf(null) + years.orEmpty()).map { Option(it, named(it)) } }) {
            year = it
            month = null
            picked = emptyList()
        }
        if (year != null && year != Cleanup.UNDATED) {
            val locale = locale()
            fun called(m: Int) = Month.of(m).getDisplayName(TextStyle.FULL_STANDALONE, locale).replaceFirstChar { it.titlecase(locale) }
            Choice(R.string.month, month?.let(::called) ?: stringResource(R.string.all_months), month != null, {
                val counts = (if (kind.groups) offered.map { it.items[0] } else offered.flatMap { it.items }).groupingBy { it.month }.eachCount()
                listOf(Option<Int?>(null, stringResource(R.string.all_months), "${counts.values.sum()}")) +
                    (1..12).filter { it in counts || it == month }.map { Option(it, called(it), "${counts[it] ?: 0}") }
            }) { month = it; picked = emptyList() }
        }
        if (kind == Sort.VIDEOS) {
            @Composable
            fun called(m: String?) = if (m == null) stringResource(R.string.all_makers) else m.ifEmpty { stringResource(R.string.maker_unknown) }
            Choice(R.string.maker, called(maker), maker != null, {
                val videos = offered.flatMap { it.items }.filter { month == null || it.month == month }
                val by = videos.groupBy { found?.makers?.get(it.id).orEmpty() }
                listOf(Option<String?>(null, called(null), count(videos))) + (by.keys + setOfNotNull(maker))
                    .sortedByDescending { m -> by[m].orEmpty().sumOf { found?.sizes?.get(it.id) ?: 0 } }.map { Option(it, called(it), count(by[it].orEmpty())) }
            }) { maker = it; picked = emptyList() }
        }
        if (kind == Sort.COPIES) {
            fun count(medium: Medium, likeness: Likeness) = "${found?.copies.orEmpty().count { medium.has(it.items[0]) && likeness.has(it.same) }}"
            Choice(R.string.medium, stringResource(medium.title), medium != Medium.ANY, {
                Medium.entries.map { Option(it, stringResource(it.title), count(it, likeness)) }
            }) { medium = it; picked = emptyList() }
            Choice(R.string.groups, stringResource(likeness.title), likeness != Likeness.ALL, {
                Likeness.entries.map { Option(it, stringResource(it.title), count(medium, it)) }
            }) { likeness = it; picked = emptyList() }
        }
        if (kind == Sort.KINDS) {
            fun count(what: What, whom: Whom) = "${found?.run { all.count { shows(it, what, seen.kinds) && shows(it, whom) } } ?: 0}"
            Choice(R.string.what, stringResource(sought.title), sought != What.ANY, {
                // what only Studio knows is not offered without it
                What.entries.filter { it.kind == null || studio != null }.map { w ->
                    Option(w, stringResource(w.title), if (w == What.ANY || w.kind != null && seen.kinds == null) null else count(w, whom))
                }
            }) { what = it; picked = emptyList() }
            Choice(R.string.whom, stringResource(whom.title), whom != Whom.ANYONE, {
                Whom.entries.map { w -> Option(w, stringResource(w.title), if (w == Whom.ANYONE) null else count(sought, w)) }
            }) { whom = it; picked = emptyList() }
        }
    }
    LazyColumn(Modifier.weight(1f), list) {
        val f = found ?: return@LazyColumn
        if (kind.compares && (comparing != null || f.compared < f.comparable)) item { Progress(model, f, comparing, year) }
        if (kind == Sort.VIDEOS && studio != null) item {
            TextButton({ model.pages += Page.Shrinking }, Modifier.padding(horizontal = 4.dp)) { Text(stringResource(R.string.shrinking)) }
        }
        if (smaller > 0) item {
            TextButton({ small = !small }, Modifier.padding(horizontal = 4.dp)) { Text(stringResource(if (small) R.string.shrink_hide else R.string.shrink_show, smaller)) }
        }
        if (kind == Sort.KINDS) item { KindNotes(sought, whom, seen) }
        if (kind == Sort.STAMPS) item {
            StampNotes(stamps, finished, { finished = !finished; picked = emptyList() }, groups.flatMap { it.items }.size) { model.walk(groups.flatMap { it.items }, 0) }
        }
        val filtered = month != null || kind == Sort.VIDEOS && maker != null || kind == Sort.COPIES && (likeness != Likeness.ALL || medium != Medium.ANY)
        if (groups.isEmpty() && (kind != Sort.STAMPS || stamps.stamps != null)) item {
            Text(stringResource(if (kind == Sort.STAMPS) (if (finished) R.string.stamps_none_done else R.string.stamps_none)
                else if (kind == Sort.KINDS && sought == What.ANY && whom == Whom.ANYONE) R.string.kinds_choose
                else if (kind == Sort.KINDS || filtered && f.of(kind).any { it.items.isNotEmpty() }) R.string.kinds_none
                else if (kind.compares && f.compared == 0 && f.comparable > 0) R.string.not_compared else R.string.nothing_to_clean),
                Modifier.padding(16.dp), MaterialTheme.colorScheme.onSurfaceVariant)
        }
        if (groups.any { it.sure && it.worse.isNotEmpty() }) item {
            TextButton({ picked = groups.filter { it.sure }.flatMap { it.worse }.distinct() }, Modifier.padding(horizontal = 4.dp)) { Text(stringResource(R.string.pick_worse_all)) }
        }
        groups.forEach { g ->
            val id = g.items[0].id
            if (kind == Sort.COPIES || kind == Sort.SERIES) item("t$id") {
                Row(Modifier.fillMaxWidth().padding(start = 16.dp, end = 4.dp, top = 8.dp), verticalAlignment = Alignment.CenterVertically) {
                    Text(listOfNotNull(g.items[0].shot?.let { day(it) }, stringResource(R.string.same_files).takeIf { g.same },
                        stringResource(R.string.other_time).takeIf { !g.sure }).joinToString(" · "), Modifier.weight(1f),
                        style = MaterialTheme.typography.labelLarge)
                    if (g.items.size > 1) TextButton({ beside = id }) { Text(stringResource(R.string.beside)) }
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
                            {
                                if (kind == Sort.STAMPS && !finished) model.walk(g.items, g.items.indexOf(i))
                                else model.pages += Page.Viewer(g.items, g.items.indexOf(i), Shelf.Library)
                            }) {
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
    val leaving = if (kind != Sort.COPIES && kind != Sort.SERIES) emptyList() else groups.filter { !it.same && !it.items[0].video }.flatMap { g ->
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
fun day(at: Long, timed: Boolean) = if (timed) day(at) else LocalDateTime.ofEpochSecond(at, 0, ZoneOffset.UTC)
    .format(DateTimeFormatter.ofLocalizedDate(FormatStyle.MEDIUM).withLocale(locale()))

@Composable
private fun day(shot: Long) = LocalDateTime.ofEpochSecond(shot, 0, ZoneOffset.UTC)
    .format(DateTimeFormatter.ofLocalizedDateTime(FormatStyle.MEDIUM, FormatStyle.SHORT).withLocale(locale()))

private val Item.month get() = shot?.let { LocalDateTime.ofEpochSecond(it, 0, ZoneOffset.UTC).monthValue }

private fun Suggestions.shows(item: Item, what: What, seen: Kinds?) = when {
    what.sign != null -> item.id in traits.getValue(what.sign)
    what.kind != null -> item.id in seen?.of?.get(what.kind).orEmpty()
    else -> true
}

private fun Suggestions.shows(item: Item, whom: Whom) = whom.signs.isEmpty() || whom.signs.any { item.id in traits.getValue(it) }

class Option<T>(val value: T, val name: String, val count: String? = null)

/** One filter: says what is [chosen] and opens the rest. [options] are counted only when they are to be seen. */
@Composable
fun <T> Choice(label: Int, chosen: String, on: Boolean, options: @Composable () -> List<Option<T>>, onPick: (T) -> Unit) = Box {
    var open by remember { mutableStateOf(false) }
    val name = stringResource(label)
    FilterChip(on, { open = true }, { Text(chosen, maxLines = 1, overflow = TextOverflow.Ellipsis) }, Modifier.semantics { contentDescription = name },
        trailingIcon = { Icon(painterResource(R.drawable.ic_open), null, Modifier.size(18.dp)) })
    DropdownMenu(open, { open = false }) {
        options().forEach { o ->
            DropdownMenuItem({ Text(o.name) }, { open = false; onPick(o.value) },
                trailingIcon = o.count?.let { { Text(it, color = MaterialTheme.colorScheme.onSurfaceVariant, style = MaterialTheme.typography.bodySmall) } })
        }
    }
}

/** How far the list can be trusted. */
@Composable
private fun KindNotes(what: What, whom: Whom, seen: Sorting.State) = Column(Modifier.padding(16.dp, 8.dp), Arrangement.spacedBy(6.dp)) {
    @Composable
    fun note(text: String, bad: Boolean = false) = Text(text, color = if (bad) MaterialTheme.colorScheme.error else MaterialTheme.colorScheme.onSurfaceVariant, style = MaterialTheme.typography.bodySmall)
    val kinds = seen.kinds
    if (what.kind != null) {
        seen.trouble?.let { note(stringResource(it), true) }
        when {
            kinds == null -> if (seen.trouble == null) LinearProgressIndicator(Modifier.fillMaxWidth())
            kinds.busy -> {
                note(stringResource(R.string.kinds_busy))
                LinearProgressIndicator(Modifier.fillMaxWidth())
            }
            !kinds.ready -> note(stringResource(R.string.kinds_no_ai), true)
            kinds.failed -> note(stringResource(R.string.studio_failed), true)
            kinds.unread > 0 -> note(stringResource(R.string.kinds_unread, kinds.unread))
        }
        note(stringResource(R.string.kinds_guess))
    } else if (what == What.WHATSAPP) note(stringResource(R.string.kinds_whatsapp))
    if (whom != Whom.ANYONE) note(stringResource(R.string.kinds_nobody))
}

@Composable
private fun StampNotes(state: Stamping.State, finished: Boolean, onFinished: () -> Unit, count: Int, onWalk: () -> Unit) = Column(Modifier.padding(16.dp, 8.dp), Arrangement.spacedBy(6.dp)) {
    @Composable
    fun note(text: String, bad: Boolean = false) = Text(text, color = if (bad) MaterialTheme.colorScheme.error else MaterialTheme.colorScheme.onSurfaceVariant, style = MaterialTheme.typography.bodySmall)
    note(stringResource(if (finished) R.string.stamps_done_text else R.string.stamps_text))
    state.trouble?.let { note(stringResource(it), true) }
    val all = state.stamps
    if (all == null) {
        if (state.trouble == null) LinearProgressIndicator(Modifier.fillMaxWidth())
        return@Column
    }
    if (all.unread > 0) note(stringResource(R.string.stamps_unread, all.unread))
    if (!finished && count > 0) Button(onWalk) { Text(stringResource(R.string.stamps_walk, count)) }
    if (finished || all.done.isNotEmpty()) TextButton(onFinished) { Text(stringResource(if (finished) R.string.stamps_back else R.string.stamps_finished)) }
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
