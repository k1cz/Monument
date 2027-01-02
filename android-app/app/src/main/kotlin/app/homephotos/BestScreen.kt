package app.homephotos

import androidx.compose.foundation.background
import androidx.compose.foundation.combinedClickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.aspectRatio
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.navigationBarsPadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.lazy.grid.GridCells
import androidx.compose.foundation.lazy.grid.GridItemSpan
import androidx.compose.foundation.lazy.grid.LazyVerticalGrid
import androidx.compose.foundation.lazy.grid.items
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.Button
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
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.selected
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.unit.dp
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import app.homephotos.core.Best
import app.homephotos.core.BestFailed
import app.homephotos.core.Collage
import app.homephotos.core.DeviceException
import app.homephotos.core.FilmSource
import app.homephotos.core.Item
import app.homephotos.core.Shelf
import app.homephotos.core.Studio
import java.time.LocalDate
import java.time.LocalDateTime
import java.time.ZoneOffset
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.flow.update
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext

/** The best of a year. Studio chooses and remembers what the user has changed, so it is the same there. */
class Choosing(private val home: Home, private val scope: CoroutineScope, private val trouble: (DeviceException) -> StudioTrouble) {
    data class State(val best: Best? = null, val working: Boolean = false, val trouble: Int? = null)
    private val _state = MutableStateFlow(State())
    val state = _state.asStateFlow()

    fun load(year: Int) {
        if (_state.value.best?.year != year) _state.value = State()
        run { best(year, it) }
    }

    /** One change at a time: each answer is the whole list. */
    fun run(what: Studio.(serial: String) -> Best) {
        val studio = home.studio.value ?: return
        if (_state.value.working) return
        _state.update { it.copy(working = true, trouble = null) }
        scope.launch {
            try {
                val best = withContext(Dispatchers.IO) { studio.what(home.pairing?.who?.serial.orEmpty()) }
                _state.value = State(best)
            } catch (e: DeviceException) {
                _state.update { it.copy(working = false, trouble = if (e is BestFailed) (if (e.why == "old") R.string.shrink_old else R.string.film_catalog) else trouble(e).text) }
            }
        }
    }
}

private val COUNTS = listOf(20, 40, 60, 100, 200)

@Composable
fun BestScreen(model: Model) = Column(Modifier.fillMaxSize()) {
    val years by read(model) { l -> l.library.items(Shelf.Library).filter { it.mine && it.shot != null }.groupingBy { LocalDateTime.ofEpochSecond(it.shot!!, 0, ZoneOffset.UTC).year }.eachCount().toSortedMap(reverseOrder()) }
    var year by rememberSaveable { mutableIntStateOf(0) }
    var picked by rememberSaveable { mutableStateOf(emptyList<Long>()) }
    var naming by remember { mutableStateOf(false) }
    var again by remember { mutableStateOf(false) }
    val s by model.choosing.state.collectAsStateWithLifecycle()
    val all = years
    LaunchedEffect(all) {
        // in January the last year is the one to look back at
        if (year == 0 && !all.isNullOrEmpty()) year = all.keys.firstOrNull { it < LocalDate.now().year || LocalDate.now().monthValue > 6 } ?: all.keys.first()
    }
    LaunchedEffect(year) { if (year != 0) model.choosing.load(year) }
    val best = s.best?.takeIf { it.year == year }
    val items by read(model, best?.ids) { l -> best?.ids?.mapNotNull(l.catalog::item) }
    val shown = items.orEmpty()
    val on = shown.filter { it.id in picked }
    fun drop(swap: Boolean) {
        val ids = on.map { it.id }
        picked = emptyList()
        model.choosing.run { bestDrop(year, ids, swap, best?.ids.orEmpty(), it) }
    }
    Header(stringResource(R.string.best), model::back) { if (on.isNotEmpty()) TextButton({ picked = emptyList() }) { Text(stringResource(R.string.select_none)) } }
    if (all?.isEmpty() == true) return@Column Empty(stringResource(R.string.best_none))
    LazyVerticalGrid(GridCells.Adaptive(104.dp), Modifier.weight(1f), contentPadding = PaddingValues(12.dp), horizontalArrangement = Arrangement.spacedBy(6.dp), verticalArrangement = Arrangement.spacedBy(6.dp)) {
        item(span = { GridItemSpan(maxLineSpan) }) {
            Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
                FlowRow(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                    Choice(R.string.best_year, "$year", true, { all.orEmpty().map { (y, n) -> Option(y, "$y", "$n") } }) { year = it; picked = emptyList() }
                    if (best != null) Choice(R.string.best_count, stringResource(R.string.best_most, best.count), true, { COUNTS.map { Option(it, "$it") } }) { n -> model.choosing.run { bestSet(year, n, best.videos, it) } }
                    if (best != null) FilterChip(best.videos, { model.choosing.run { bestSet(year, best.count, !best.videos, it) } }, { Text(stringResource(R.string.best_videos)) })
                }
                Small(stringResource(R.string.best_text))
                if (s.working) LinearProgressIndicator(Modifier.fillMaxWidth())
                s.trouble?.let {
                    Text(stringResource(it), color = MaterialTheme.colorScheme.error, style = MaterialTheme.typography.bodyMedium)
                    OutlinedButton({ model.choosing.load(year) }) { Text(stringResource(R.string.try_again)) }
                }
                if (best != null) Small(pluralStringResource(R.plurals.best_of, shown.size, shown.size, best.of))
                if (best?.edited == true) TextButton({ again = true }, enabled = !s.working) { Text(stringResource(R.string.best_reset)) }
            }
        }
        items(shown, key = { it.id }) { i ->
            BestTile(model, i, i.id in picked, { model.pages += Page.Viewer(shown, shown.indexOf(i), Shelf.Library) }) { picked = if (i.id in picked) picked - i.id else picked + i.id }
        }
    }
    if (shown.isNotEmpty()) FlowRow(Modifier.fillMaxWidth().padding(12.dp, 6.dp).navigationBarsPadding(), Arrangement.spacedBy(8.dp)) {
        if (on.isNotEmpty()) {
            Button({ drop(true) }, enabled = !s.working) { Text(stringResource(R.string.best_swap, on.size)) }
            OutlinedButton({ drop(false) }, enabled = !s.working) { Text(stringResource(R.string.best_drop, on.size)) }
        }
        val use = on.ifEmpty { shown }
        val title = stringResource(R.string.best_title, year)
        if (on.isEmpty()) Button({ naming = true }) { Text(stringResource(R.string.best_album)) }
        if (on.isEmpty()) OutlinedButton({ model.pages += Page.Filming(FilmSource(use.map { it.id }), title, "") }) { Text(stringResource(R.string.film_make)) }
        val still = use.filter { !it.video }
        if (still.size in 2..Collage.MOST) OutlinedButton({ model.pages += Page.Making(still) }) { Text(stringResource(R.string.collage_make)) }
    }
    if (naming) NameDialog(R.string.new_album, "", { naming = false }, stringResource(R.string.best_title, year)) { name ->
        naming = false
        val ids = shown.map { it.id }
        model.change(R.string.added) { createAlbum(name, ids) }
    }
    if (again) Ask(stringResource(R.string.best_reset), stringResource(R.string.best_reset_text), stringResource(R.string.best_reset), { again = false }) { model.choosing.run { bestReset(year, it) } }
}

/** A tap selects, holding opens it. */
@Composable
private fun BestTile(model: Model, item: Item, on: Boolean, onOpen: () -> Unit, onFlip: () -> Unit) {
    val context = LocalContext.current
    val device = model.home.link.collectAsStateWithLifecycle().value?.device ?: return
    Box(Modifier.aspectRatio(1f).clip(RoundedCornerShape(10.dp)).background(MaterialTheme.colorScheme.surfaceContainerHigh).combinedClickable(onLongClick = onOpen, onClick = onFlip)
        .semantics { contentDescription = item.name; selected = on }) {
        Picture(remember(item.id, item.version, device) { thumbnail(context, device, item) }, null, Modifier.fillMaxSize().padding(if (on) 10.dp else 0.dp), ContentScale.Crop)
        if (item.video) Text(duration(item.seconds), Modifier.align(Alignment.BottomEnd).padding(4.dp).background(Color(0xAA000000), RoundedCornerShape(4.dp)).padding(4.dp, 1.dp), Color.White,
            style = MaterialTheme.typography.labelSmall)
        if (on) Icon(painterResource(R.drawable.ic_check), null, Modifier.padding(4.dp).size(24.dp).background(MaterialTheme.colorScheme.primary, CircleShape).padding(3.dp), MaterialTheme.colorScheme.onPrimary)
    }
}
