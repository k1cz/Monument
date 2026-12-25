package app.homephotos

import androidx.compose.foundation.clickable
import androidx.compose.foundation.horizontalScroll
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.text.KeyboardActions
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.material3.Checkbox
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.DatePickerDialog
import androidx.compose.material3.DateRangePicker
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.FilterChip
import androidx.compose.material3.Icon
import androidx.compose.material3.ListItem
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.ModalBottomSheet
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Switch
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.material3.TextField
import androidx.compose.material3.TextFieldDefaults
import androidx.compose.material3.rememberDateRangePickerState
import androidx.compose.material3.rememberModalBottomSheetState
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.focus.FocusRequester
import androidx.compose.ui.focus.focusRequester
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.platform.LocalFocusManager
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.res.pluralStringResource
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.text.input.ImeAction
import androidx.compose.ui.unit.dp
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import app.homephotos.core.Filter
import app.homephotos.core.Option
import app.homephotos.core.Options
import app.homephotos.core.Place
import app.homephotos.core.Shelf
import app.homephotos.core.Trait
import java.time.LocalDate
import java.time.format.DateTimeFormatter
import java.time.format.FormatStyle
import kotlinx.coroutines.delay

private enum class Kind(val title: Int) {
    PEOPLE(R.string.tab_people), PERIOD(R.string.period), PLACE(R.string.place), THINGS(R.string.things), CAMERA(R.string.camera), OTHER(R.string.other_filters)
}

fun Place.shown() = listOf(town, country).filter { it.isNotEmpty() }.joinToString()

@Composable
fun SearchScreen(model: Model) {
    val filter by model.filter.collectAsStateWithLifecycle()
    val found by read(model, filter) { it.library.find(filter) }
    var open by remember { mutableStateOf<Kind?>(null) }
    val studio by model.home.studio.collectAsStateWithLifecycle()
    val answer by model.asking.state.collectAsStateWithLifecycle()
    LaunchedEffect(filter.text, studio) { model.asking.about(filter.text) }
    var wanted by rememberSaveable(filter.text) { mutableStateOf<Source?>(null) }
    val asked = answer.takeIf { studio != null && it.words == filter.text }
    // words the catalog does not know are most likely a description
    val source = wanted ?: Source.entries.takeIf { found?.items?.isEmpty() == true }?.find { asked?.of(it).orEmpty().isNotEmpty() } ?: Source.PHONE
    val shelf = if (source == Source.PHONE || asked == null) Shelf.Matching(filter)
        else Shelf.Picked(asked.of(source).orEmpty(), filter.copy(text = ""), asked.years, ranked = source == Source.LOOK)
    val shown by read(model, shelf, found) { if (shelf is Shelf.Picked) it.library.items(shelf).size else found?.items?.size }
    PhotosScreen(model, shelf, stringResource(R.string.search), model::back, R.string.nothing_found, above = {
        Words(filter.text) { model.filter.value = model.filter.value.copy(text = it) }
        Row(Modifier.horizontalScroll(rememberScrollState()).padding(horizontal = 12.dp), Arrangement.spacedBy(8.dp)) {
            Kind.entries.forEach { k ->
                val chosen = chosen(k, filter, found?.options)
                FilterChip(chosen != null, { open = k }, { Text(chosen ?: stringResource(k.title), maxLines = 1) })
            }
        }
        if (asked != null) Sources(model, asked, source) { wanted = it }
        Row(Modifier.padding(start = 16.dp, end = 4.dp), verticalAlignment = Alignment.CenterVertically) {
            val n = shown ?: 0
            Text(pluralStringResource(R.plurals.items, n, n), Modifier.weight(1f).padding(vertical = 14.dp), MaterialTheme.colorScheme.onSurfaceVariant,
                style = MaterialTheme.typography.bodySmall)
            if (!filter.empty) TextButton({ model.filter.value = Filter() }) { Text(stringResource(R.string.clear)) }
        }
    }) { if (shelf is Shelf.Matching) Action(R.drawable.ic_map, R.string.show_on_map) { model.pages += Page.Map(filter) } }
    open?.let { k -> found?.let { Choice(k, filter, it.options, { f -> model.filter.value = f }) { open = null } } }
}

/** What Studio found next to the phone's own results. */
@Composable
private fun Sources(model: Model, asked: Asked, source: Source, onChoose: (Source) -> Unit) {
    val offered = Source.entries.filter { it == Source.PHONE || asked.of(it).orEmpty().isNotEmpty() }
    if (offered.size > 1) Row(Modifier.horizontalScroll(rememberScrollState()).padding(horizontal = 12.dp), Arrangement.spacedBy(8.dp)) {
        offered.forEach { s -> FilterChip(s == source, { onChoose(s) }, { Text(stringResource(s.title), maxLines = 1) }) }
    }
    val said = asked.trouble?.text ?: if (asked.waiting) R.string.studio_searching else return
    Row(Modifier.fillMaxWidth().then(if (asked.trouble != null) Modifier.clickable { model.pages += Page.Computer } else Modifier)
        .padding(16.dp, 8.dp), Arrangement.spacedBy(10.dp), Alignment.CenterVertically) {
        if (asked.trouble == null) CircularProgressIndicator(Modifier.size(16.dp), strokeWidth = 2.dp)
        Text(stringResource(said), color = MaterialTheme.colorScheme.onSurfaceVariant, style = MaterialTheme.typography.bodySmall)
    }
}

@Composable
private fun Words(text: String, onChange: (String) -> Unit) {
    var typed by rememberSaveable { mutableStateOf(text) }
    val focus = remember { FocusRequester() }
    val manager = LocalFocusManager.current
    LaunchedEffect(text) { if (text.isEmpty()) typed = "" }
    LaunchedEffect(typed) {
        delay(250)      // wait for the rest of the word
        onChange(typed.trim())
    }
    LaunchedEffect(Unit) { if (text.isEmpty()) focus.requestFocus() }
    TextField(typed, { typed = it }, Modifier.fillMaxWidth().padding(12.dp, 4.dp).focusRequester(focus), singleLine = true,
        placeholder = { Text(stringResource(R.string.search_hint)) }, leadingIcon = { Icon(painterResource(R.drawable.ic_search), null) },
        trailingIcon = { if (typed.isNotEmpty()) Action(R.drawable.ic_close, R.string.clear) { typed = "" } },
        shape = MaterialTheme.shapes.extraLarge, keyboardOptions = KeyboardOptions(imeAction = ImeAction.Search),
        keyboardActions = KeyboardActions { manager.clearFocus() },
        colors = TextFieldDefaults.colors(focusedIndicatorColor = Color.Transparent, unfocusedIndicatorColor = Color.Transparent))
}

/** What a chip says once something is chosen under it. */
@Composable
private fun chosen(kind: Kind, f: Filter, options: Options?): String? {
    fun short(names: List<String>) = if (names.isEmpty()) null else names.first() + if (names.size > 1) " +${names.size - 1}" else ""
    return when (kind) {
        Kind.PEOPLE -> short(f.people.map { id -> options?.people?.find { it.value == id }?.name.orEmpty() })
        Kind.PERIOD -> f.first?.let { a -> range(a, f.last ?: a) }
        Kind.PLACE -> short(f.places.map { it.town } + f.countries)
        Kind.THINGS -> short(f.things.toList())
        Kind.CAMERA -> short(f.cameras.map { id -> options?.cameras?.find { it.value == id }?.name.orEmpty() })
        Kind.OTHER -> short(f.traits.map { stringResource(it.title) })
    }
}

/** A whole year, one day, or from one to the other. */
@Composable
fun range(a: LocalDate, b: LocalDate): String {
    if (a.dayOfYear == 1 && b == a.plusYears(1).minusDays(1)) return "${a.year}"
    val full = DateTimeFormatter.ofLocalizedDate(FormatStyle.MEDIUM).withLocale(locale())
    if (a == b) return a.format(full)
    val from = if (a.year == b.year && locale().language == "cs") DateTimeFormatter.ofPattern("d. M.") else full
    return a.format(from) + " – " + b.format(full)
}

@OptIn(ExperimentalMaterial3Api::class)
@Composable
private fun Choice(kind: Kind, f: Filter, o: Options, onChange: (Filter) -> Unit, onClose: () -> Unit) {
    var days by remember { mutableStateOf(false) }
    var part by remember { mutableStateOf("") }
    ModalBottomSheet(onClose, sheetState = rememberModalBottomSheetState(skipPartiallyExpanded = true)) {
        Row(Modifier.padding(start = 24.dp, end = 12.dp), verticalAlignment = Alignment.CenterVertically) {
            Text(stringResource(kind.title), Modifier.weight(1f), style = MaterialTheme.typography.titleMedium)
            TextButton(onClose) { Text(stringResource(R.string.done)) }
        }
        val long = kind == Kind.PLACE && o.places.size > 12 || kind == Kind.THINGS && o.things.size > 12 || kind == Kind.PEOPLE && o.people.size > 12
        if (long) OutlinedTextField(part, { part = it }, Modifier.fillMaxWidth().padding(24.dp, 4.dp), singleLine = true,
            placeholder = { Text(stringResource(R.string.find_in_list)) })
        fun <T> List<Option<T>>.named() = if (part.isBlank()) this else filter { part.trim().lowercase() in it.name.lowercase() }
        LazyColumn(Modifier.padding(bottom = 16.dp)) {
            when (kind) {
                Kind.PEOPLE -> {
                    if (f.people.size > 1) item {
                        ListItem({ Text(stringResource(R.string.together)) }, trailingContent = { Switch(f.together, { onChange(f.copy(together = it)) }) })
                    }
                    items(o.people.named()) { p -> Line(p.name, p.count, p.value in f.people) { onChange(f.copy(people = f.people.flip(p.value))) } }
                }
                Kind.PERIOD -> {
                    item { ListItem({ Text(stringResource(R.string.own_period)) }, Modifier.clickable { days = true }, leadingContent = { Icon(painterResource(R.drawable.ic_clock), null) }) }
                    items(o.years) { y ->
                        val first = LocalDate.of(y.value, 1, 1)
                        val on = f.first == first && f.last == first.plusYears(1).minusDays(1)
                        Line(y.name, y.count, on) { onChange(if (on) f.copy(first = null, last = null) else f.copy(first = first, last = first.plusYears(1).minusDays(1))) }
                    }
                }
                Kind.PLACE -> {
                    items(o.countries.named()) { c ->
                        Line(c.name, c.count, c.value in f.countries, stringResource(R.string.whole_country)) { onChange(f.copy(countries = f.countries.flip(c.value))) }
                    }
                    items(o.places.named().filter { it.name.isNotEmpty() }) { p ->
                        Line(p.name, p.count, p.value in f.places, p.value.country) { onChange(f.copy(places = f.places.flip(p.value))) }
                    }
                }
                Kind.THINGS -> items(o.things.named()) { t -> Line(t.name, t.count, t.value in f.things) { onChange(f.copy(things = f.things.flip(t.value))) } }
                Kind.CAMERA -> items(o.cameras) { c -> Line(c.name, c.count, c.value in f.cameras) { onChange(f.copy(cameras = f.cameras.flip(c.value))) } }
                Kind.OTHER -> items(o.traits) { t -> Line(stringResource(t.value.title), t.count, t.value in f.traits) { onChange(f.copy(traits = f.traits.flip(t.value))) } }
            }
        }
    }
    if (days) Days(f, { days = false }) { a, b ->
        days = false
        onChange(f.copy(first = a, last = b))
    }
}

private fun <T> Set<T>.flip(v: T) = if (v in this) this - v else this + v

@Composable
private fun Line(name: String, count: Int, on: Boolean, below: String? = null, onClick: () -> Unit) =
    ListItem({ Text(name) }, Modifier.clickable(onClick = onClick), supportingContent = below?.let { { Text(it) } },
        leadingContent = { Checkbox(on, null) }, trailingContent = { Text("$count") })

@OptIn(ExperimentalMaterial3Api::class)
@Composable
private fun Days(f: Filter, onDismiss: () -> Unit, onDone: (LocalDate, LocalDate) -> Unit) {
    fun millis(d: LocalDate?) = d?.let { it.toEpochDay() * 86_400_000 }
    fun day(ms: Long) = LocalDate.ofEpochDay(ms / 86_400_000)
    val state = rememberDateRangePickerState(millis(f.first), millis(f.last), yearRange = 1900..LocalDate.now().year)
    DatePickerDialog(onDismiss, confirmButton = {
        TextButton({ state.selectedStartDateMillis?.let { a -> onDone(day(a), day(state.selectedEndDateMillis ?: a)) } },
            enabled = state.selectedStartDateMillis != null) { Text(stringResource(R.string.done)) }
    }, dismissButton = { TextButton(onDismiss) { Text(stringResource(R.string.cancel)) } }) {
        DateRangePicker(state, Modifier.weight(1f), title = null, headline = {
            val a = state.selectedStartDateMillis?.let(::day)
            Text(if (a == null) stringResource(R.string.own_period) else range(a, state.selectedEndDateMillis?.let(::day) ?: a),
                Modifier.padding(24.dp, 16.dp), style = MaterialTheme.typography.titleLarge)
        }, showModeToggle = false)
    }
}

private val Trait.title get() = when (this) {
    Trait.VIDEO -> R.string.trait_video
    Trait.PHOTO -> R.string.trait_photo
    Trait.FAVORITE -> R.string.trait_favorite
    Trait.NO_ALBUM -> R.string.trait_no_album
    Trait.NO_PLACE -> R.string.trait_no_place
    Trait.NO_DATE -> R.string.trait_no_date
    Trait.MINE -> R.string.trait_mine
    Trait.OTHERS -> R.string.trait_others
}
