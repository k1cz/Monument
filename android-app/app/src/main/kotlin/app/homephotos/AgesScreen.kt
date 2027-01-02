package app.homephotos

import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.aspectRatio
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.imePadding
import androidx.compose.foundation.layout.navigationBarsPadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.LazyRow
import androidx.compose.foundation.lazy.grid.GridCells
import androidx.compose.foundation.lazy.grid.GridItemSpan
import androidx.compose.foundation.lazy.grid.LazyVerticalGrid
import androidx.compose.foundation.lazy.grid.items
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.AssistChip
import androidx.compose.material3.Button
import androidx.compose.material3.DatePicker
import androidx.compose.material3.DatePickerDialog
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.FilterChip
import androidx.compose.material3.Icon
import androidx.compose.material3.LinearProgressIndicator
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.ModalBottomSheet
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.SelectableDates
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.material3.rememberDatePickerState
import androidx.compose.material3.rememberModalBottomSheetState
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.compositionLocalOf
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.res.pluralStringResource
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.unit.dp
import androidx.lifecycle.Lifecycle
import androidx.lifecycle.compose.LocalLifecycleOwner
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import androidx.lifecycle.repeatOnLifecycle
import app.homephotos.core.Age
import app.homephotos.core.AgesFailed
import app.homephotos.core.Crop
import app.homephotos.core.DeviceException
import app.homephotos.core.Face
import app.homephotos.core.FaceCheck
import app.homephotos.core.Merged
import app.homephotos.core.Shelf
import app.homephotos.core.Studio
import app.homephotos.core.Suspect
import java.time.LocalDate
import java.time.format.DateTimeFormatter
import java.time.format.FormatStyle
import kotlin.math.roundToInt
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.Job
import kotlinx.coroutines.delay
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.flow.update
import kotlinx.coroutines.launch
import kotlinx.coroutines.sync.Mutex
import kotlinx.coroutines.sync.withLock
import kotlinx.coroutines.withContext

/**
 * Whether faces belong to their people. Studio judges them and moves them on the device, because one request is not always enough there. A moved face
 * can't be brought back, so every move waits here for a moment, and until then it can be taken back with nothing sent.
 */
class Belonging(private val home: Home, private val scope: CoroutineScope, private val trouble: (DeviceException) -> StudioTrouble, private val say: (Int) -> Unit, private val changed: suspend () -> Unit) {
    /** The faces of [person] go [to] somebody, or to nobody: whole [faces], or only those in [photos]. [keys] are not shown meanwhile. */
    class Move(val person: Long, val name: String, val to: Long?, val toName: String?, val faces: List<Long>, val face: Long?, val photos: List<Long>, val count: Int, val keys: Set<String>)

    data class State(val check: FaceCheck? = null, val person: Long = 0, val merged: List<Merged>? = null, /** Is not shown, before Studio says the same. */ val gone: Set<String> = emptySet(),
                     /** Said to be right, can be taken back. */ val right: Suspect? = null, val moving: Boolean = false, val trouble: Int? = null, /** A move went well at least once. */ val proved: Boolean = false)
    private val _state = MutableStateFlow(State(proved = home.movedFace))
    val state = _state.asStateFlow()
    private val _last = MutableStateFlow<Move?>(null)
    /** What can still be taken back. */
    val last = _last.asStateFlow()
    var patience = 8_000L
    private var wait: Job? = null
    private val turn = Mutex()

    private fun serial() = home.pairing?.who?.serial.orEmpty()
    private fun why(e: DeviceException) = when {
        e is AgesFailed -> when (e.why) { "old" -> R.string.shrink_old; "down" -> R.string.approve_down; "empty" -> R.string.film_catalog; else -> R.string.moved_refused }
        e.status == 400 -> R.string.moved_gone
        else -> trouble(e).text
    }

    private suspend fun <T> ask(what: (Studio) -> T): T? {
        val studio = home.studio.value ?: return null
        return try {
            withContext(Dispatchers.IO) { what(studio) }
        } catch (e: DeviceException) {
            _state.update { it.copy(trouble = why(e)) }
            null
        }
    }

    /** Runs while the check is on the screen; asks again only while Studio is still at it. */
    suspend fun watch(start: Boolean = false) {
        _state.update { it.copy(trouble = null) }
        var first = start
        while (true) {
            val begin = first
            val now = ask { it.suspects(begin, serial()) } ?: return
            first = false
            _state.update { it.copy(check = now) }
            if (!now.busy) return
            delay(2000)
        }
    }

    suspend fun load(person: Long) {
        _state.update { if (it.person == person) it.copy(trouble = null) else it.copy(person = person, merged = null, trouble = null) }
        val all = ask { it.merged(person, serial()) } ?: return
        _state.update { if (it.person == person) it.copy(merged = all) else it }
    }

    suspend fun photos(person: Long, face: Long): List<Merged>? {
        _state.update { it.copy(trouble = null) }
        return ask { it.mergedPhotos(person, face, serial()) }
    }

    /** The name is right, or ([on] is false) it may be offered again. */
    fun right(s: Suspect, on: Boolean = true) {
        _state.update { if (on) it.copy(gone = it.gone + s.key, right = s, trouble = null) else it.copy(gone = it.gone - s.key, right = null, trouble = null) }
        scope.launch {
            if (ask { it.rightFace(s.person, s.photos, on, serial()) } == null) _state.update { if (on) it.copy(gone = it.gone - s.key, right = null) else it.copy(gone = it.gone + s.key, right = s) }
            else if (!on) ask { it.suspects(false, serial()) }?.let { now -> _state.update { it.copy(check = now) } }
        }
    }

    fun move(m: Move) {
        now()
        _state.update { it.copy(gone = it.gone + m.keys, right = null, trouble = null) }
        _last.value = m
        wait = scope.launch { delay(patience); send(m) }
    }

    /** Waits no more, e.g. when the app leaves the screen. */
    fun now() = _last.value?.let(::send)

    fun undo() {
        val m = _last.value ?: return
        if (!_last.compareAndSet(m, null)) return
        wait?.cancel()
        _state.update { it.copy(gone = it.gone - m.keys) }
    }

    private fun send(m: Move) {
        if (!_last.compareAndSet(m, null)) return
        scope.launch {
            turn.withLock {
                _state.update { it.copy(moving = true) }
                val done = ask { studio ->
                    val parts = listOfNotNull(m.faces.takeIf { it.isNotEmpty() }?.let { studio.moveFaces(m.person, m.to, it, serial()) },
                        m.photos.takeIf { it.isNotEmpty() }?.let { studio.movePhotos(m.person, m.to, m.face, it, serial()) })
                    parts.sumOf { it.marked } to parts.any { it.late }
                }
                if (done != null && !done.second) {
                    home.movedFace = true
                    _state.update { it.copy(proved = true) }
                }
                if (done != null) say(if (done.second) R.string.moved_late else if (done.first > 0) R.string.moved_marked else if (m.to != null) R.string.moved_to else R.string.moved_away)
                changed()
                // what Studio says now; the trouble of the move stays to be read
                if (_state.value.check != null) ask { it.suspects(false, serial()) }?.let { now -> _state.update { it.copy(check = now) } }
                val shown = _state.value.person
                if (_state.value.merged != null) ask { it.merged(shown, serial()) }?.let { all -> _state.update { if (it.person == shown) it.copy(merged = all) else it } }
                _state.update { it.copy(moving = false, gone = it.gone - m.keys) }
            }
        }
    }
}

/** When the person on the screen was born, to show the age next to dates. */
val LocalBorn = compositionLocalOf<LocalDate?> { null }

@Composable
fun Age.text(): String = when {
    unborn -> stringResource(R.string.age_unborn)
    years == 0 && months == 0 -> if (days == 0) stringResource(R.string.age_birth) else pluralStringResource(R.plurals.age_days, days, days)
    years == 0 -> pluralStringResource(R.plurals.age_months, months, months)
    years == 1 && months > 0 -> stringResource(R.string.age_and, pluralStringResource(R.plurals.age_years, 1, 1), pluralStringResource(R.plurals.age_months, months, months))
    else -> pluralStringResource(R.plurals.age_years, years, years)
}

/** How old somebody was on that day. Null when one of the two is not known. */
@Composable
fun ageOn(born: LocalDate?, day: LocalDate?): String? = if (born == null || day == null) null else Age.of(born, day).text()

@Composable
fun born(model: Model): Map<Long, LocalDate> = read(model) { it.catalog.births.days() }.value.orEmpty()

/** Birthday of the person, and all their faces. */
@Composable
fun PersonAge(model: Model, id: Long, name: String) {
    val day = born(model)[id]
    var ask by remember { mutableStateOf(false) }
    AssistChip({ ask = true }, { Text(ageOn(day, LocalDate.now())?.let { stringResource(R.string.age_now, it) } ?: stringResource(R.string.born)) },
        leadingIcon = { Icon(painterResource(R.drawable.ic_clock), null, Modifier.size(18.dp)) })
    if (judges(model)) AssistChip({ model.pages += Page.Merged(id, name) }, { Text(stringResource(R.string.merged_faces)) }, leadingIcon = { Icon(painterResource(R.drawable.ic_people), null, Modifier.size(18.dp)) })
    if (ask) BornDialog(model, id, name, day) { ask = false }
}

/** Faces can be checked and moved only with Studio, and not from a phone that may only edit photos. */
@Composable
private fun judges(model: Model): Boolean {
    val studio by model.home.studio.collectAsStateWithLifecycle()
    val s by model.belonging.state.collectAsStateWithLifecycle()
    return studio != null && s.trouble != StudioTrouble.LIMITED.text
}

@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun BornDialog(model: Model, id: Long, name: String, day: LocalDate?, onDismiss: () -> Unit) {
    val today = remember { LocalDate.now() }
    val last = remember { object : SelectableDates {
        override fun isSelectableDate(utcTimeMillis: Long) = utcTimeMillis <= today.toEpochDay() * 86_400_000
        override fun isSelectableYear(year: Int) = year <= today.year
    } }
    val state = rememberDatePickerState(day?.let { it.toEpochDay() * 86_400_000 }, yearRange = 1850..today.year, selectableDates = last)
    fun save(d: LocalDate?) {
        model.bornOn(id, d)
        onDismiss()
    }
    DatePickerDialog(onDismiss, {
        TextButton({ state.selectedDateMillis?.let { save(LocalDate.ofEpochDay(Math.floorDiv(it, 86_400_000L))) } }, enabled = state.selectedDateMillis != null) { Text(stringResource(R.string.save)) }
    }, dismissButton = {
        if (day != null) TextButton({ save(null) }) { Text(stringResource(R.string.born_delete)) }
        TextButton(onDismiss) { Text(stringResource(R.string.cancel)) }
    }) {
        DatePicker(state, title = {
            Column(Modifier.padding(24.dp, 16.dp, 24.dp, 0.dp), Arrangement.spacedBy(4.dp)) {
                Text(stringResource(R.string.born_when, name), style = MaterialTheme.typography.titleMedium)
                Small(stringResource(R.string.born_text))
            }
        })
    }
}

/** The card among the others about faces. */
@Composable
fun SuspectsCard(model: Model) {
    if (judges(model)) WorkCard(R.drawable.ic_look, stringResource(R.string.suspects), stringResource(R.string.suspects_card)) { model.pages += Page.Suspects }
}

private enum class Order(val text: Int) { ODD(R.string.merged_odd), NEW(R.string.merged_new), OLD(R.string.merged_old), MANY(R.string.merged_many) }

/** Every face that is under the person, with a way to throw out the wrong ones. */
@Composable
fun MergedScreen(model: Model, page: Page.Merged) = Column(Modifier.fillMaxSize()) {
    val s by model.belonging.state.collectAsStateWithLifecycle()
    val day = born(model)[page.person]
    var order by rememberSaveable { mutableStateOf(Order.ODD) }
    var picked by rememberSaveable { mutableStateOf(emptyList<Long>()) }
    var again by remember { mutableStateOf(0) }
    val owner = LocalLifecycleOwner.current
    LaunchedEffect(page.person, again) { owner.repeatOnLifecycle(Lifecycle.State.STARTED) { model.belonging.load(page.person) } }
    val known = s.merged?.takeIf { s.person == page.person }
    val all = known.orEmpty().filter { "${page.person} ${it.key}" !in s.gone }
    val faces by read(model, known) { l -> l.catalog.crops(known.orEmpty().map { it.at }) }
    val shown = remember(all, order) {
        when (order) {
            Order.ODD -> all.sortedWith(compareBy({ !it.odd }, { -(it.gap ?: -9.0) }, { -(it.shot ?: 0) }))
            Order.NEW -> all.sortedByDescending { it.shot ?: Long.MIN_VALUE }
            Order.OLD -> all.sortedBy { it.shot ?: Long.MAX_VALUE }
            Order.MANY -> all.sortedByDescending { it.at.count }
        }
    }
    val chosen = shown.filter { it.key in picked }
    Header(stringResource(R.string.merged_of, page.name), model::back) { if (chosen.isNotEmpty()) TextButton({ picked = emptyList() }) { Text(stringResource(R.string.select_none)) } }
    SyncStrip(model)
    LazyVerticalGrid(GridCells.Adaptive(104.dp), Modifier.weight(1f), contentPadding = PaddingValues(12.dp), horizontalArrangement = Arrangement.spacedBy(8.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
        item(span = { GridItemSpan(maxLineSpan) }) {
            Column(verticalArrangement = Arrangement.spacedBy(4.dp)) {
                Small(stringResource(R.string.merged_text))
                FirstMove(model)
                Trouble(s) { again++ }
                if (known == null && s.trouble == null || s.moving) LinearProgressIndicator(Modifier.fillMaxWidth())
                if (known?.isEmpty() == true) Text(stringResource(R.string.no_faces))
                FlowRow(horizontalArrangement = Arrangement.spacedBy(8.dp)) { Order.entries.forEach { o -> FilterChip(order == o, { order = o }, { Text(stringResource(o.text)) }) } }
            }
        }
        items(shown, key = { it.key }) { m ->
            val face = faces?.get(m.at)
            if (face != null) MergedTile(model, m, face, m.key in picked, ageOn(day, face.sample.date), { look(model, page.person, page.name, m, face) }) { picked = if (m.key in picked) picked - m.key else picked + m.key }
            else Box(Modifier.aspectRatio(1f).clip(RoundedCornerShape(12.dp)).background(MaterialTheme.colorScheme.surfaceContainerHigh))
        }
    }
    val one = chosen.singleOrNull()
    val oneFace = one?.let { faces?.get(it.at) }
    if (one != null && oneFace != null) OutlinedButton({ look(model, page.person, page.name, one, oneFace) }, Modifier.fillMaxWidth().padding(16.dp, 8.dp, 16.dp, 0.dp)) {
        Text(pluralStringResource(R.plurals.merged_look, one.at.count, one.at.count))
    }
    Wrong(model, page.person, page.name, chosen.size, chosen.mapNotNull { faces?.get(it.at) }, null) { to, name ->
        val (whole, single) = chosen.partition { it.at.face != null }
        model.belonging.move(Belonging.Move(page.person, page.name, to, name, whole.mapNotNull { it.at.face }, null, single.map { it.at.photo }, chosen.size, chosen.map { "${page.person} ${it.key}" }.toSet()))
        picked = emptyList()
    }
}

private fun look(model: Model, person: Long, name: String, m: Merged, face: Face) {
    val number = m.at.face
    model.pages += if (number != null && m.at.count > 1) Page.MergedPhotos(person, name, number) else Page.Viewer(listOf(face.sample), 0, Shelf.Library)
}

@Composable
private fun MergedTile(model: Model, m: Merged, face: Face, on: Boolean, age: String?, onHold: () -> Unit, onFlip: () -> Unit) =
    Box(if (m.odd) Modifier.border(2.dp, MaterialTheme.colorScheme.error, RoundedCornerShape(12.dp)) else Modifier) { FaceTile(model, face, on, onHold, age ?: face.year?.toString(), onFlip) }

/** One face in all its photos. The suspicious ones are chosen already, nothing happens without the button. */
@Composable
fun MergedPhotosScreen(model: Model, page: Page.MergedPhotos) = Column(Modifier.fillMaxSize()) {
    val s by model.belonging.state.collectAsStateWithLifecycle()
    val day = born(model)[page.person]
    var photos by remember { mutableStateOf<List<Merged>?>(null) }
    var picked by rememberSaveable { mutableStateOf<List<Long>?>(null) }
    var again by remember { mutableStateOf(0) }
    LaunchedEffect(again) {
        photos = model.belonging.photos(page.person, page.face)?.sortedByDescending { it.odd }?.also { all -> if (picked == null) picked = all.filter { it.odd }.map { it.at.photo } }
    }
    val all = photos.orEmpty()
    val faces by read(model, photos) { l -> l.catalog.crops(all.map { it.at }) }
    val chosen = all.filter { it.at.photo in picked.orEmpty() }
    Header(stringResource(R.string.merged_of, page.name), model::back)
    SyncStrip(model)
    LazyVerticalGrid(GridCells.Adaptive(104.dp), Modifier.weight(1f), contentPadding = PaddingValues(12.dp), horizontalArrangement = Arrangement.spacedBy(8.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
        item(span = { GridItemSpan(maxLineSpan) }) {
            Column(verticalArrangement = Arrangement.spacedBy(4.dp)) {
                Small(stringResource(R.string.merged_photos_text, page.name))
                FirstMove(model)
                Trouble(s) { again++ }
                if (photos == null && s.trouble == null) LinearProgressIndicator(Modifier.fillMaxWidth())
            }
        }
        items(all, key = { it.at.photo }) { m ->
            val face = faces?.get(m.at) ?: return@items
            MergedTile(model, m, face, m in chosen, ageOn(day, face.sample.date), { model.pages += Page.Viewer(listOf(face.sample), 0, Shelf.Library) }) {
                picked = picked.orEmpty().let { if (m.at.photo in it) it - m.at.photo else it + m.at.photo }
            }
        }
    }
    Wrong(model, page.person, page.name, chosen.size, chosen.mapNotNull { faces?.get(it.at) }, page.other) { to, name ->
        val whole = chosen.size == all.size
        model.belonging.move(Belonging.Move(page.person, page.name, to, name, if (whole) listOf(page.face) else emptyList(), page.face, if (whole) emptyList() else chosen.map { it.at.photo }, chosen.size,
            if (whole) setOf("${page.person} ${page.face}") else emptySet()))
        model.back()
    }
}

/** The chosen ones are somebody else. */
@Composable
private fun Wrong(model: Model, person: Long, name: String, count: Int, faces: List<Face>, first: Long?, onMove: (Long?, String?) -> Unit) {
    var ask by remember { mutableStateOf(false) }
    if (count > 0) Button({ ask = true }, Modifier.fillMaxWidth().padding(16.dp, 8.dp).navigationBarsPadding()) { Text(stringResource(R.string.merged_wrong, count)) }
    if (ask) WhoseSheet(model, person, name, faces, first, { ask = false }) { to, toName -> ask = false; onMove(to, toName) }
}

/** Whose the faces are, or only that they are not the person. */
@OptIn(ExperimentalMaterial3Api::class)
@Composable
private fun WhoseSheet(model: Model, person: Long, name: String, faces: List<Face>, first: Long?, onDismiss: () -> Unit, onPick: (Long?, String?) -> Unit) =
    ModalBottomSheet(onDismiss, sheetState = rememberModalBottomSheetState(skipPartiallyExpanded = true)) {
        val likely by read(model, first) { l -> l.catalog.people().find { it.id == first } }
        Column(Modifier.padding(bottom = 24.dp).imePadding()) {
            Text(stringResource(R.string.whose), Modifier.padding(24.dp, 0.dp, 24.dp, 4.dp), style = MaterialTheme.typography.titleMedium)
            Small(stringResource(R.string.whose_text), Modifier.padding(24.dp, 0.dp, 24.dp, 8.dp))
            FirstMove(model, Modifier.padding(24.dp, 0.dp, 24.dp, 8.dp))
            likely?.let { p -> Button({ onPick(p.id, p.name) }, Modifier.fillMaxWidth().padding(24.dp, 0.dp)) { Text(stringResource(R.string.who_yes, p.name)) } }
            OutlinedButton({ onPick(null, null) }, Modifier.fillMaxWidth().padding(24.dp, 0.dp, 24.dp, 4.dp)) { Text(stringResource(R.string.whose_nobody, name)) }
            People(model, person, onlyKnown = true, faces = faces) { to, toName -> onPick(to, toName) }
        }
    }

/** Moving faces was tried only on a made-up device so far. It is said until the first one goes well. */
@Composable
private fun FirstMove(model: Model, modifier: Modifier = Modifier) {
    val s by model.belonging.state.collectAsStateWithLifecycle()
    if (!s.proved) Text(stringResource(R.string.moved_first), modifier.fillMaxWidth().clip(RoundedCornerShape(12.dp)).background(MaterialTheme.colorScheme.errorContainer).padding(12.dp, 8.dp),
        MaterialTheme.colorScheme.onErrorContainer, style = MaterialTheme.typography.bodySmall)
}

@Composable
private fun Trouble(s: Belonging.State, onAgain: () -> Unit) = s.trouble?.let {
    Row(Modifier.fillMaxWidth(), verticalAlignment = Alignment.CenterVertically) {
        Text(stringResource(it), Modifier.weight(1f), MaterialTheme.colorScheme.error, style = MaterialTheme.typography.bodyMedium)
        TextButton(onAgain) { Text(stringResource(R.string.try_again)) }
    }
}

private enum class Reason(val text: Int, val fits: (Suspect) -> Boolean) {
    BEFORE(R.string.reason_before, { it.before }), OTHER(R.string.reason_other, { it.other != null }), ODD(R.string.reason_odd, { it.odd }), AGE(R.string.reason_age, { it.looks != null && !it.before })
}

/** Faces that Studio thinks are under a wrong person. It only offers them, every one is decided by the user. */
@Composable
fun SuspectsScreen(model: Model) = Column(Modifier.fillMaxSize()) {
    val s by model.belonging.state.collectAsStateWithLifecycle()
    val born = born(model)
    val people by read(model) { l -> l.catalog.people().associate { it.id to it.name } }
    var person by rememberSaveable { mutableStateOf<Long?>(null) }
    var reason by rememberSaveable { mutableStateOf<Reason?>(null) }
    /** Grows with each new question, its sign says whether Studio should look again. */
    var run by remember { mutableStateOf(0 to false) }
    val owner = LocalLifecycleOwner.current
    LaunchedEffect(run) {
        if (run.second) model.belonging.watch(start = true)
        owner.repeatOnLifecycle(Lifecycle.State.STARTED) { model.belonging.watch() }
    }
    fun again(start: Boolean) { run = run.first + 1 to start }
    val check = s.check
    val names = people.orEmpty()
    val all = check?.items.orEmpty().filter { it.key !in s.gone && it.person in names }
    val mine = all.filter { person == null || it.person == person }
    val shown = mine.filter { reason?.fits?.invoke(it) != false }
    val faces by read(model, check) { l -> l.catalog.crops(check?.items.orEmpty().flatMap { listOfNotNull(it.at, it.own, it.ref) }) }
    Header(stringResource(R.string.suspects), model::back)
    SyncStrip(model)
    LazyColumn(Modifier.weight(1f), contentPadding = PaddingValues(12.dp), verticalArrangement = Arrangement.spacedBy(10.dp)) {
        item("how") {
            Column(Modifier.padding(4.dp, 0.dp), Arrangement.spacedBy(8.dp)) {
                Small(stringResource(R.string.suspects_text))
                FirstMove(model)
                Birthdays(model, names, born)
                Trouble(s) { again(false) }
                if (s.trouble == null || check != null) How(check, person, s.moving) { again(true) }
                s.right?.let { r ->
                    Row(verticalAlignment = Alignment.CenterVertically) {
                        Small(stringResource(R.string.suspects_right), Modifier.weight(1f))
                        TextButton({ model.belonging.right(r, on = false) }) { Text(stringResource(R.string.named_undo)) }
                    }
                }
            }
        }
        if (all.isNotEmpty()) item("filters") {
            Column {
                val count = all.groupingBy { it.person }.eachCount()
                if (count.size > 1 || person != null) LazyRow(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                    item { FilterChip(person == null, { person = null }, { Text(stringResource(R.string.suspects_all, all.size)) }) }
                    items(count.toList().sortedByDescending { it.second }, key = { it.first }) { (id, n) -> FilterChip(person == id, { person = if (person == id) null else id }, { Text("${names[id]} ($n)") }) }
                }
                LazyRow(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                    items(Reason.entries) { r ->
                        val n = mine.count(r.fits)
                        if (n > 0 || reason == r) FilterChip(reason == r, { reason = if (reason == r) null else r }, { Text("${stringResource(r.text)} ($n)") })
                    }
                }
            }
        }
        if (shown.isEmpty() && check?.at == true && !check.busy) item("none") { Text(stringResource(R.string.suspects_none), Modifier.padding(4.dp, 8.dp), style = MaterialTheme.typography.titleMedium) }
        items(shown, key = { it.key }) { x -> SuspectCard(model, x, names, born, faces.orEmpty()) }
    }
}

/** Who has no birthday yet; without them the age can't be watched. */
@Composable
private fun Birthdays(model: Model, names: Map<Long, String>, born: Map<Long, LocalDate>) {
    var ask by remember { mutableStateOf<Long?>(null) }
    val missing = names.filter { it.key !in born }.toList()
    if (missing.isEmpty()) return
    Small(stringResource(R.string.suspects_born))
    LazyRow(horizontalArrangement = Arrangement.spacedBy(8.dp)) { items(missing, key = { it.first }) { (id, name) -> AssistChip({ ask = id }, { Text(name) }) } }
    ask?.let { id -> BornDialog(model, id, names[id].orEmpty(), born[id]) { ask = null } }
}

@Composable
private fun How(check: FaceCheck?, person: Long?, moving: Boolean, onStart: () -> Unit) {
    if (check == null || moving) {
        if (moving) Small(stringResource(R.string.suspects_moving))
        return LinearProgressIndicator(Modifier.fillMaxWidth())
    }
    val of = check.people.filterKeys { person == null || it == person }.values
    val seen = of.sumOf { it.first }
    val all = of.sumOf { it.second }
    if (check.at) Small(stringResource(R.string.suspects_seen, seen, all) + if (seen < all) " " + stringResource(R.string.suspects_unseen) else "")
    when {
        check.busy -> {
            Small(if (check.of > 0) stringResource(R.string.offers_busy, check.done, check.of) else stringResource(R.string.suspects_busy))
            if (check.of > 0) LinearProgressIndicator({ (check.done.toFloat() / check.of).coerceIn(0f, 1f) }, Modifier.fillMaxWidth()) else LinearProgressIndicator(Modifier.fillMaxWidth())
        }
        !check.ready || check.why == "install" -> Small(stringResource(R.string.offers_install))
        check.why == "down" -> Start(R.string.offers_down, R.string.try_again, onStart)
        check.why == "learn" -> Start(R.string.offers_learn, R.string.offers_learn_start, onStart)
        else -> TextButton(onStart) { Text(stringResource(if (check.at) R.string.suspects_again else R.string.suspects_start)) }
    }
}

@Composable
private fun Start(text: Int, button: Int, onStart: () -> Unit) = Row(verticalAlignment = Alignment.CenterVertically) {
    Small(stringResource(text), Modifier.weight(1f))
    TextButton(onStart) { Text(stringResource(button)) }
}

@Composable
private fun SuspectCard(model: Model, x: Suspect, names: Map<Long, String>, born: Map<Long, LocalDate>, faces: Map<Crop, Face>) =
    Column(Modifier.fillMaxWidth().clip(RoundedCornerShape(16.dp)).background(MaterialTheme.colorScheme.surfaceContainer).padding(12.dp), Arrangement.spacedBy(8.dp)) {
        val name = names[x.person].orEmpty()
        val other = x.other?.let { id -> names[id]?.let { id to it } }
        var whose by remember { mutableStateOf(false) }
        var date by remember { mutableStateOf(false) }
        Row(horizontalArrangement = Arrangement.spacedBy(10.dp)) {
            @Composable
            fun Picture(crop: Crop?, title: String, person: Long, main: Boolean = false) {
                val face = faces[crop ?: return] ?: return
                Column(Modifier.weight(if (main) 1.3f else 1f, fill = false), Arrangement.spacedBy(2.dp), Alignment.CenterHorizontally) {
                    val edge = RoundedCornerShape(12.dp)
                    FacePicture(model, face, Modifier.fillMaxWidth().aspectRatio(1f).clip(edge).then(if (main) Modifier.border(2.dp, MaterialTheme.colorScheme.primary, edge) else Modifier)
                        .clickable { model.pages += Page.Viewer(listOf(face.sample), 0, Shelf.Library) })
                    Text(title, textAlign = TextAlign.Center, style = MaterialTheme.typography.bodySmall)
                    Text(listOfNotNull(face.sample.date?.let { shortDate(it) }, ageOn(born[person], face.sample.date)).joinToString("\n"), color = MaterialTheme.colorScheme.onSurfaceVariant,
                        textAlign = TextAlign.Center, style = MaterialTheme.typography.labelSmall)
                }
            }
            Picture(x.at, stringResource(R.string.suspect_marked, name), x.person, main = true)
            Picture(x.own, name, x.person)
            if (other != null) Picture(x.ref, other.second, other.first)
        }
        val say = listOfNotNull(
            if (x.before) stringResource(R.string.suspect_before) else null,
            other?.let { stringResource(R.string.suspect_other, it.second) },
            if (x.odd) stringResource(if (x.sure && !x.before) R.string.suspect_odd_sure else R.string.suspect_odd) else null,
            x.looks?.let { y -> stringResource(R.string.suspect_looks, (if (y < 2) Age(0, (y * 12).roundToInt().coerceAtLeast(1), 0) else Age(y.roundToInt(), 0, 0)).let { if (it.years == 0) pluralStringResource(R.plurals.age_months, it.months, it.months) else it.text() }) },
            if (!x.whole && x.count > x.photos.size) stringResource(R.string.suspect_part, x.photos.size, x.count) else if (x.count > 1) stringResource(R.string.suspect_count, x.count) else null)
        Text(say.joinToString(" "), style = MaterialTheme.typography.bodyMedium)
        fun move(to: Long?, toName: String?) {
            val whole = x.whole && x.face != null
            model.belonging.move(Belonging.Move(x.person, name, to, toName, if (whole) listOf(x.face!!) else emptyList(), x.face, if (whole) emptyList() else x.photos, if (whole) x.count else x.photos.size, setOf(x.key)))
        }
        val dated by read(model, x.photos) { l -> if (x.before || x.looks != null) x.photos.mapNotNull(l.catalog::item).filter { it.mine } else emptyList() }
        FlowRow(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
            if (other != null) Button({ move(other.first, other.second) }) { Text(stringResource(R.string.suspect_is, other.second)) }
            OutlinedButton({ model.belonging.right(x) }) { Text(stringResource(R.string.suspect_is, name)) }
            OutlinedButton({ whose = true }) { Text(stringResource(R.string.suspect_not, name)) }
            if (!dated.isNullOrEmpty()) OutlinedButton({ date = true }) { Text(stringResource(R.string.suspect_date)) }
            if (x.face != null && x.count > 1) TextButton({ model.pages += Page.MergedPhotos(x.person, name, x.face!!, x.other) }) { Text(stringResource(R.string.suspect_look)) }
        }
        if (whose) WhoseSheet(model, x.person, name, listOfNotNull(faces[x.at]), x.other, { whose = false }) { to, toName -> whose = false; move(to, toName) }
        if (date) DateSheet(model, dated.orEmpty(), { date = false }) { new -> date = false; model.editor.redate(new) }
    }

@Composable
private fun shortDate(day: LocalDate) = day.format(DateTimeFormatter.ofLocalizedDate(FormatStyle.MEDIUM).withLocale(locale()))

/** The last move, for as long as it can be taken back. */
@Composable
fun MovedBar(model: Model, modifier: Modifier = Modifier) {
    val last by model.belonging.last.collectAsStateWithLifecycle()
    val m = last ?: return
    WaitingBar(m, if (m.toName != null) stringResource(R.string.moving_to, m.toName, m.count) else stringResource(R.string.moving_away, m.name, m.count), model.belonging.patience, model.belonging::undo, modifier)
}
