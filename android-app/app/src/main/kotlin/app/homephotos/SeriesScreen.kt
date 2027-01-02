package app.homephotos

import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.aspectRatio
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.navigationBarsPadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.LazyRow
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.Button
import androidx.compose.material3.FilterChip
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
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.res.pluralStringResource
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.unit.dp
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import app.homephotos.core.DeviceException
import app.homephotos.core.Item
import app.homephotos.core.Period
import app.homephotos.core.Series
import app.homephotos.core.SeriesFailed
import app.homephotos.core.SeriesGuess
import app.homephotos.core.SeriesPlan
import app.homephotos.core.Shelf
import java.time.LocalDateTime
import java.time.ZoneOffset
import java.time.format.DateTimeFormatter
import java.time.format.FormatStyle
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.Job
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.flow.update
import kotlinx.coroutines.launch
import kotlinx.coroutines.sync.Mutex
import kotlinx.coroutines.sync.withLock
import kotlinx.coroutines.withContext

/** Photos without a right date that belong together. Studio finds them and says when they could be from, the user decides. */
class Dating(private val home: Home, private val scope: CoroutineScope, private val trouble: (DeviceException) -> StudioTrouble, private val changed: suspend () -> Unit) {
    /** [kept] can be offered again; of [all] dates [written] are on the device already. */
    data class State(val series: List<Series>? = null, val guesses: Map<Long, SeriesGuess> = emptyMap(), val looking: Long? = null, val written: Int? = null, val all: Int = 0, val left: Int = 0,
                     val finished: Long? = null, val kept: Series? = null, val trouble: Int? = null)
    private val _state = MutableStateFlow(State())
    val state = _state.asStateFlow()
    private val turn = Mutex()
    private var look: Job? = null

    private fun serial() = home.pairing?.who?.serial.orEmpty()

    private fun why(e: DeviceException) = if (e is SeriesFailed) when (e.why) {
        "old" -> R.string.shrink_old
        "empty" -> R.string.film_catalog
        "down" -> R.string.approve_down
        "changed" -> R.string.approve_changed
        else -> R.string.series_refused
    } else trouble(e).text

    private fun run(what: suspend (studio: app.homephotos.core.Studio) -> Unit) = scope.launch {
        val studio = home.studio.value ?: return@launch
        try {
            turn.withLock { withContext(Dispatchers.IO) { what(studio) } }
        } catch (e: DeviceException) {
            _state.update { it.copy(looking = null, written = null, trouble = why(e)) }
        }
    }

    fun load() {
        if (_state.value.written != null) return
        _state.update { it.copy(trouble = null, finished = null, left = 0) }
        run { studio ->
            val found = studio.series(serial())
            _state.update { it.copy(series = found) }
        }
    }

    fun guess(key: Long) {
        if (key in _state.value.guesses || _state.value.looking == key) return
        look?.cancel()
        _state.update { it.copy(looking = key, trouble = null) }
        look = run { studio ->
            val g = studio.seriesGuess(key, serial())
            _state.update { it.copy(guesses = it.guesses + (key to g), looking = it.looking.takeIf { k -> k != key }) }
        }
    }

    fun write(of: Series, dates: Map<Long, Long>) {
        if (_state.value.written != null) return
        _state.update { it.copy(written = 0, all = dates.size, left = 0, trouble = null, finished = null) }
        scope.launch {
            run { studio ->
                // in parts, so that the progress is seen and the device rests
                dates.entries.chunked(PART).forEach { part ->
                    val left = studio.seriesSet(part.associate { it.key to it.value }, serial())
                    _state.update { it.copy(written = (it.written ?: 0) + part.size, left = it.left + left) }
                }
                _state.update { it.copy(written = null, finished = of.key, guesses = emptyMap(), series = it.series?.filter { s -> s.key != of.key }) }
            }.join()
            changed()
        }
    }

    fun keep(s: Series) = run { studio ->
        studio.seriesKeep(s.ids, true, serial())
        _state.update { it.copy(series = it.series.orEmpty().filter { o -> o.key != s.key }, kept = s, finished = s.key) }
    }

    fun offer(s: Series) = run { studio ->
        studio.seriesKeep(s.ids, false, serial())
        _state.update { it.copy(series = listOf(s) + it.series.orEmpty(), kept = null, finished = null) }
    }

    private companion object { const val PART = 20 }
}

@Composable
private fun Thumb(model: Model, item: Item, modifier: Modifier, onTap: () -> Unit) {
    val context = LocalContext.current
    val device = model.home.link.collectAsStateWithLifecycle().value?.device
    Picture(remember(item.id, item.version, device) { thumbnail(context, device, item) }, item.name, modifier.aspectRatio(1f).clip(RoundedCornerShape(8.dp))
        .background(MaterialTheme.colorScheme.surfaceContainerHigh).clickable(onClick = onTap), ContentScale.Crop)
}

@Composable
fun SeriesListScreen(model: Model) = Column(Modifier.fillMaxSize()) {
    val s by model.dating.state.collectAsStateWithLifecycle()
    LaunchedEffect(Unit) { model.dating.load() }
    Header(stringResource(R.string.series_undated), model::back)
    LazyColumn(Modifier.weight(1f), contentPadding = PaddingValues(12.dp), verticalArrangement = Arrangement.spacedBy(10.dp)) {
        item { Small(stringResource(R.string.series_text), Modifier.padding(4.dp, 0.dp)) }
        s.trouble?.let { item { Text(stringResource(it), Modifier.padding(4.dp, 0.dp), MaterialTheme.colorScheme.error) } }
        s.kept?.let { k ->
            item {
                Row(Modifier.fillMaxWidth().padding(4.dp, 0.dp), Arrangement.SpaceBetween, Alignment.CenterVertically) {
                    Small(stringResource(R.string.series_kept))
                    TextButton({ model.dating.offer(k) }) { Text(stringResource(R.string.named_undo)) }
                }
            }
        }
        if (s.series == null && s.trouble == null) item { LinearProgressIndicator(Modifier.fillMaxWidth()) }
        if (s.series?.isEmpty() == true) item { Text(stringResource(R.string.series_none), Modifier.padding(4.dp, 0.dp), style = MaterialTheme.typography.titleMedium) }
        items(s.series.orEmpty(), key = { it.key }) { one ->
            val photos by read(model, one.ids) { l -> one.ids.mapNotNull(l.catalog::item) }
            val open = { model.pages += Page.Dated(one) }
            Column(Modifier.fillMaxWidth().clip(RoundedCornerShape(16.dp)).background(MaterialTheme.colorScheme.surfaceContainer).clickable(onClick = open).padding(14.dp, 12.dp), Arrangement.spacedBy(8.dp)) {
                Text(pluralStringResource(R.plurals.items, one.count, one.count), style = MaterialTheme.typography.titleSmall)
                photos?.takeIf { it.isNotEmpty() }?.let { all ->
                    Small(all.first().name + " – " + all.last().name)
                    Row(horizontalArrangement = Arrangement.spacedBy(6.dp)) { all.spread(4).forEach { Thumb(model, it, Modifier.weight(1f), open) } }
                }
            }
        }
    }
}

/** A few of them from the first to the last. */
private fun <T> List<T>.spread(n: Int) = if (size <= n) this else List(n) { this[it * (size - 1) / (n - 1)] }

@Composable
fun SeriesScreen(model: Model, one: Series) {
    val s by model.dating.state.collectAsStateWithLifecycle()
    val photos by read(model, one.ids) { l -> one.ids.mapNotNull(l.catalog::item).filter { it.mine } }
    val guess = s.guesses[one.key]
    LaunchedEffect(one.key) { model.dating.guess(one.key) }
    LaunchedEffect(s.finished) { if (s.finished == one.key && s.left == 0 && (model.pages.lastOrNull() as? Page.Dated)?.one == one) model.back() }
    val all = photos.orEmpty()
    val plan = remember(all, guess) { SeriesPlan.of(one, all, guess) }
    /** What the user has set instead of the suggestion. */
    var own by remember(one.key) { mutableStateOf<LocalDateTime?>(null) }
    val at = own ?: plan.start?.let(::wall)
    var day by remember { mutableStateOf(false) }
    var clock by remember { mutableStateOf(false) }
    var ask by remember { mutableStateOf(false) }
    val date = DateTimeFormatter.ofLocalizedDateTime(FormatStyle.MEDIUM, FormatStyle.SHORT).withLocale(locale())
    val dates = if (at == null) emptyMap() else plan.dates(at.toEpochSecond(ZoneOffset.UTC))
    val last = dates.values.maxOrNull()
    Column(Modifier.fillMaxSize()) {
        Header(pluralStringResource(R.plurals.items, one.count, one.count), model::back)
        Column(Modifier.weight(1f).verticalScroll(rememberScrollState()).padding(vertical = 8.dp), Arrangement.spacedBy(12.dp)) {
            LazyRow(contentPadding = PaddingValues(horizontal = 16.dp), horizontalArrangement = Arrangement.spacedBy(6.dp)) {
                items(all, key = { it.id }) { i -> Thumb(model, i, Modifier.width(150.dp)) { model.pages += Page.Viewer(all, all.indexOf(i), Shelf.Library) } }
            }
            Column(Modifier.padding(horizontal = 16.dp), Arrangement.spacedBy(10.dp)) {
                when {
                    s.looking == one.key -> {
                        Small(stringResource(R.string.series_looking))
                        LinearProgressIndicator(Modifier.fillMaxWidth())
                    }
                    guess != null -> Estimate(model, guess)
                }
                s.trouble?.let { Text(stringResource(it), color = MaterialTheme.colorScheme.error) }
                if (s.left > 0) Text(stringResource(R.string.series_left, s.left), color = MaterialTheme.colorScheme.error)
                guess?.period?.days?.takeIf { it.size > 1 && guess.pins.isEmpty() }?.let { days ->
                    Text(stringResource(R.string.series_year), style = MaterialTheme.typography.bodyMedium)
                    FlowRow(horizontalArrangement = Arrangement.spacedBy(8.dp)) { days.forEach { d -> FilterChip(own?.toLocalDate() == wall(d).toLocalDate(), { own = wall(d) }, { Text("${wall(d).year}") }) } }
                }
                if (s.looking != one.key) {
                    Text(stringResource(R.string.series_first), style = MaterialTheme.typography.titleSmall)
                    FlowRow(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                        OutlinedButton({ day = true }) { Text(at?.format(DateTimeFormatter.ofLocalizedDate(FormatStyle.LONG).withLocale(locale())) ?: stringResource(R.string.series_choose)) }
                        if (at != null) OutlinedButton({ clock = true }) { Text(at.format(DateTimeFormatter.ofLocalizedTime(FormatStyle.SHORT).withLocale(locale()))) }
                    }
                    if (at != null && last != null) Small(stringResource(if (one.clock) R.string.series_shift else if (guess?.pins.isNullOrEmpty()) R.string.series_steps else R.string.series_between, date.format(wall(last))))
                }
            }
        }
        s.written?.let { n ->
            Column(Modifier.padding(16.dp, 4.dp), Arrangement.spacedBy(4.dp)) {
                Small(stringResource(R.string.series_writing, n, s.all))
                LinearProgressIndicator({ if (s.all > 0) n.toFloat() / s.all else 0f }, Modifier.fillMaxWidth())
            }
        }
        Row(Modifier.fillMaxWidth().padding(16.dp, 4.dp, 16.dp, 12.dp).navigationBarsPadding(), Arrangement.spacedBy(8.dp)) {
            OutlinedButton({ model.dating.keep(one) }, Modifier.weight(1f), enabled = s.written == null && s.looking != one.key) { Text(stringResource(R.string.approve_no)) }
            Button({ ask = true }, Modifier.weight(1f), enabled = at != null && dates.isNotEmpty() && s.written == null && s.looking != one.key) { Text(stringResource(R.string.approve_date)) }
        }
    }
    if (day) DayPicker(at ?: guess?.period?.near?.let(::wall) ?: LocalDateTime.now().withHour(12).withMinute(0).withSecond(0).withNano(0), { day = false }) { own = it }
    if (clock && at != null) ClockPicker(at, { clock = false }) { own = it }
    if (ask && last != null) Ask(stringResource(R.string.change_date), pluralStringResource(R.plurals.series_ask, dates.size, dates.size, date.format(wall(dates.values.min())), date.format(wall(last))) +
        if (one.clock) "" else "\n\n" + stringResource(R.string.series_final), stringResource(R.string.approve_date), { ask = false }) { model.dating.write(one, dates) }
}

private fun wall(s: Long) = LocalDateTime.ofEpochSecond(s, 0, ZoneOffset.UTC)

/** What Studio has found out, and how much it can be trusted. */
@Composable
private fun Estimate(model: Model, g: SeriesGuess) {
    val day = DateTimeFormatter.ofLocalizedDate(FormatStyle.LONG).withLocale(locale())
    val p = g.period
    val title = MaterialTheme.typography.titleMedium
    when {
        g.pins.isNotEmpty() -> {
            Text(stringResource(R.string.series_pins, g.pins.size), style = title)
            if (!g.sure) Small(stringResource(R.string.series_unsure))
        }
        g.day != null -> {
            Text(stringResource(R.string.series_event, wall(g.day!!).format(day)), style = title)
            Small(stringResource(if (g.sure) R.string.series_event_text else R.string.series_unsure))
        }
        p != null -> {
            Text(stringResource(if (p.sure) R.string.series_period else R.string.series_period_rough, span(p)), style = title)
            Small(stringResource(if (p.sure) R.string.series_nine else R.string.series_eight))
            if (p.refs.isNotEmpty()) {
                Small(stringResource(R.string.series_refs))
                val refs by read(model, p.refs) { l -> p.refs.mapNotNull { (id, _) -> l.catalog.item(id) } }
                LazyRow(horizontalArrangement = Arrangement.spacedBy(6.dp)) {
                    items(refs.orEmpty(), key = { it.id }) { i ->
                        Column(Modifier.width(96.dp)) {
                            Thumb(model, i, Modifier.fillMaxWidth()) { model.pages += Page.Viewer(refs.orEmpty(), refs.orEmpty().indexOf(i), Shelf.Library) }
                            i.shot?.let { Text(wall(it).format(DateTimeFormatter.ofLocalizedDate(FormatStyle.SHORT).withLocale(locale())), style = MaterialTheme.typography.labelSmall) }
                            p.refs.firstOrNull { it.first == i.id }?.let { r ->
                                Text(stringResource(when (r.second) { "person" -> R.string.series_by_person; "look" -> R.string.series_by_look; else -> R.string.series_by_upload }), color = MaterialTheme.colorScheme.onSurfaceVariant,
                                    style = MaterialTheme.typography.labelSmall)
                            }
                        }
                    }
                }
            }
        }
        else -> Text(stringResource(R.string.series_unknown), style = title)
    }
}

@Composable
private fun span(p: Period): String {
    val f = DateTimeFormatter.ofPattern(if (p.end - p.start < 730 * 86_400L) "LLLL yyyy" else "yyyy", locale())
    val (a, b) = f.format(wall(p.start)) to f.format(wall(p.end))
    return if (a == b) a else "$a – $b"
}
