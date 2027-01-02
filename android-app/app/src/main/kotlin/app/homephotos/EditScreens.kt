package app.homephotos

import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.Button
import androidx.compose.material3.DatePicker
import androidx.compose.material3.DatePickerDialog
import androidx.compose.material3.DropdownMenu
import androidx.compose.material3.DropdownMenuItem
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.Icon
import androidx.compose.material3.ListItem
import androidx.compose.material3.ListItemDefaults
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.ModalBottomSheet
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.material3.TimePicker
import androidx.compose.material3.rememberDatePickerState
import androidx.compose.material3.rememberModalBottomSheetState
import androidx.compose.material3.rememberTimePickerState
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.res.pluralStringResource
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.unit.dp
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import app.homephotos.core.Collage
import app.homephotos.core.Dates
import app.homephotos.core.FilmSource
import app.homephotos.core.Item
import app.homephotos.core.Person
import app.homephotos.core.Shelf
import java.time.LocalDate
import java.time.LocalDateTime
import java.time.ZoneOffset
import java.time.format.DateTimeFormatter
import java.time.format.FormatStyle

/** What can be made of the photos in the phone itself. */
@Composable
private fun Makings(model: Model, items: List<Item>, done: () -> Unit) {
    if (items.any { it.video }) return
    if (items.size in 2..Collage.MOST) DropdownMenuItem({ Text(stringResource(R.string.collage_make)) }, { model.pages += Page.Making(items); done() })
    if (items.size in 2..MOST_FRAMES) DropdownMenuItem({ Text(stringResource(R.string.gif_make)) }, { model.pages += Page.Moving(items); done() })
    if (items.size > 1) DropdownMenuItem({ Text(stringResource(R.string.retouch_look_make)) }, { model.retouch(*items.toTypedArray()); done() })
}

/** The menu for photos of the phone when there is no device. */
@Composable
fun MakeOf(model: Model, items: List<Item>, done: () -> Unit) {
    var open by remember { mutableStateOf(false) }
    items.singleOrNull()?.takeIf { !it.video }?.let { Action(R.drawable.ic_tune, R.string.retouch) { model.retouch(it); done() } }
    if (items.size > 1 && items.none { it.video }) Box {
        Action(R.drawable.ic_more, R.string.more) { open = true }
        DropdownMenu(open, { open = false }) { Makings(model, items) { open = false; done() } }
    }
}

/** Changes that are not needed that often: turning, the date, the cover of an album, a wrongly recognized person. */
@Composable
fun MoreEdits(model: Model, shelf: Shelf, items: List<Item>, done: () -> Unit) {
    val mine = items.filter { it.mine }
    val photos = mine.filter { !it.video }
    val still = items.none { it.video }
    val album by read(model, shelf) { l -> (shelf as? Shelf.InAlbum)?.let { s -> l.catalog.albums().find { it.id == s.id && it.mine } } }
    val person by read(model, shelf) { l -> (shelf as? Shelf.OfPerson)?.let { s -> l.catalog.people().find { it.id == s.id } } }
    val trip by read(model, shelf) { l -> (shelf as? Shelf.OfTrip)?.let { s -> l.library.trips().find { it.id == s.id } } }
    val studio by model.home.studio.collectAsStateWithLifecycle()
    val filmed = studio != null && items.size >= 2
    val dates = span(items)
    val old = items.singleOrNull()?.takeIf { still && studio != null }
    val videos = mine.filter { it.video && studio != null }
    var open by remember { mutableStateOf(false) }
    var shrink by remember { mutableStateOf(false) }
    var who by remember { mutableStateOf(false) }
    var by by remember { mutableStateOf<Int?>(null) }
    var date by remember { mutableStateOf(false) }
    var wrong by remember { mutableStateOf(false) }
    fun turn(degrees: Int) {
        open = false
        if (photos.size > 1) by = degrees else { model.editor.turn(photos, degrees); done() }
    }
    Box {
        Action(R.drawable.ic_more, R.string.more) { open = true }
        DropdownMenu(open, { open = false }) {
            Makings(model, items) { open = false; done() }
            if (filmed) DropdownMenuItem({ Text(stringResource(R.string.film_make)) }, { open = false; model.pages += Page.Filming(FilmSource(items.map { it.id }), dates, ""); done() })
            if (photos.isNotEmpty()) {
                DropdownMenuItem({ Text(stringResource(R.string.turn_left)) }, { turn(-90) })
                DropdownMenuItem({ Text(stringResource(R.string.turn_right)) }, { turn(90) })
            }
            old?.let { DropdownMenuItem({ Text(stringResource(R.string.repair_make)) }, { open = false; model.pages += Page.Repairing(it); done() }) }
            DropdownMenuItem({ Text(stringResource(R.string.mark_who)) }, { open = false; who = true })
            if (videos.isNotEmpty()) DropdownMenuItem({ Text(stringResource(R.string.shrink)) }, { open = false; shrink = true })
            if (mine.isNotEmpty()) DropdownMenuItem({ Text(stringResource(R.string.change_date)) }, { open = false; date = true })
            album?.takeIf { items.size == 1 }?.let { a ->
                DropdownMenuItem({ Text(stringResource(R.string.album_cover)) }, {
                    open = false
                    model.change(R.string.album_cover_done) { albumCover(a.id, items[0].id) }
                    done()
                })
            }
            trip?.takeIf { items.size == 1 }?.let { t ->
                DropdownMenuItem({ Text(stringResource(R.string.trip_photo)) }, {
                    open = false
                    model.arrange(R.string.trip_photo_done) { tripPhoto(t, items[0].id) }
                    done()
                })
            }
            person?.takeIf { photos.size == 1 && items.size == 1 }?.let { p ->
                DropdownMenuItem({ Text(stringResource(R.string.person_photo)) }, {
                    open = false
                    model.change(R.string.person_photo_done) { personPhoto(p.id, photos[0].id) }
                    done()
                })
            }
            person?.let { DropdownMenuItem({ Text(stringResource(R.string.not_person, it.name)) }, { open = false; wrong = true }) }
        }
    }
    by?.let { degrees ->
        Ask(pluralStringResource(R.plurals.turn_title, photos.size, photos.size), stringResource(R.string.turn_text),
            stringResource(if (degrees > 0) R.string.turn_right else R.string.turn_left), { by = null }) { model.editor.turn(photos, degrees); done() }
    }
    if (who) MarkSheet(model, items.map { it.id }, { who = false }, done)
    if (shrink) ShrinkDialog(model, videos, { shrink = false }, done)
    if (date) DateSheet(model, mine, { date = false }) { model.editor.redate(it); done() }
    if (wrong) person?.let { p ->
        Ask(stringResource(R.string.not_person, p.name), pluralStringResource(R.plurals.not_person_text, items.size, items.size, p.name),
            stringResource(R.string.remove), { wrong = false }) { model.change { removePerson(p.id, items.map { it.id }) }; done() }
    }
}

@Composable
fun Ask(title: String, text: String, yes: String, onDismiss: () -> Unit, onYes: () -> Unit) = AlertDialog(onDismiss,
    title = { Text(title) }, text = { Text(text) }, confirmButton = { TextButton({ onDismiss(); onYes() }) { Text(yes) } },
    dismissButton = { TextButton(onDismiss) { Text(stringResource(R.string.cancel)) } })

private fun time(wall: Long) = LocalDateTime.ofEpochSecond(wall, 0, ZoneOffset.UTC)

/** Offers dates that are known already, so that nothing has to be typed when it is not necessary. */
@OptIn(ExperimentalMaterial3Api::class)
@Composable
internal fun DateSheet(model: Model, photos: List<Item>, onDismiss: () -> Unit, onDone: (Map<Long, Long>) -> Unit) {
    val first = remember { photos.mapNotNull { it.shot }.minOrNull() }
    val stored by read(model) { l -> photos.associate { it.id to l.catalog.taken(it.id) } }
    val original by read(model) { l -> photos.singleOrNull()?.let { l.redate.original(it.id) } }
    val held by read(model) { l -> photos.filter { l.catalog.dateHeld(it.id) }.map { it.id }.toSet() }
    val named = remember { photos.mapNotNull { p -> Dates.fromName(p.name)?.let { p.id to it } }.toMap() }
    var at by remember { mutableStateOf(first?.let(::time) ?: LocalDateTime.now().withSecond(0).withNano(0)) }
    var day by remember { mutableStateOf(false) }
    var clock by remember { mutableStateOf(false) }
    val long = DateTimeFormatter.ofLocalizedDateTime(FormatStyle.LONG, FormatStyle.SHORT).withLocale(locale())
    val clear = ListItemDefaults.colors(containerColor = Color.Transparent)
    ModalBottomSheet(onDismiss, sheetState = rememberModalBottomSheetState(skipPartiallyExpanded = true)) {
        Column(Modifier.padding(bottom = 24.dp)) {
            Text(stringResource(R.string.change_date), Modifier.padding(24.dp, 0.dp, 24.dp, 8.dp), style = MaterialTheme.typography.titleMedium)
            val still = held ?: return@Column
            if (still.isNotEmpty()) Text(pluralStringResource(R.plurals.date_held, still.size, still.size), Modifier.padding(24.dp, 0.dp, 24.dp, 12.dp))
            if (still.size == photos.size) {
                TextButton(onDismiss, Modifier.align(Alignment.End).padding(horizontal = 24.dp)) { Text(stringResource(R.string.done)) }
                return@Column
            }
            if (photos.size == 1) {
                val now = stored?.get(photos[0].id)
                named[photos[0].id]?.takeIf { stored != null && it != now }?.let { n ->
                    ListItem({ Text(time(n).format(long)) }, Modifier.clickable { at = time(n) }, supportingContent = { Text(stringResource(R.string.date_from_name)) },
                        leadingContent = { Icon(painterResource(R.drawable.ic_check), null) }, colors = clear)
                }
                original?.let { o ->
                    ListItem({ Text(time(o).format(long)) }, Modifier.clickable { at = time(o) }, supportingContent = { Text(stringResource(R.string.date_original)) },
                        leadingContent = { Icon(painterResource(R.drawable.ic_restore), null) }, colors = clear)
                }
            } else {
                if (named.isNotEmpty()) ListItem({ Text(stringResource(R.string.dates_from_names)) }, Modifier.clickable { onDismiss(); onDone(named - still) },
                    supportingContent = { Text(stringResource(R.string.dates_from_names_text, named.size, photos.size)) },
                    leadingContent = { Icon(painterResource(R.drawable.ic_check), null) }, colors = clear)
                Text(stringResource(R.string.dates_shift), Modifier.padding(24.dp, 8.dp), MaterialTheme.colorScheme.onSurfaceVariant, style = MaterialTheme.typography.bodySmall)
            }
            ListItem({ Text(at.format(DateTimeFormatter.ofLocalizedDate(FormatStyle.FULL).withLocale(locale()))) }, Modifier.clickable { day = true },
                supportingContent = { Text(stringResource(R.string.day)) }, leadingContent = { Icon(painterResource(R.drawable.ic_memories), null) }, colors = clear)
            ListItem({ Text(at.format(DateTimeFormatter.ofLocalizedTime(FormatStyle.SHORT).withLocale(locale()))) }, Modifier.clickable { clock = true },
                supportingContent = { Text(stringResource(R.string.time)) }, leadingContent = { Icon(painterResource(R.drawable.ic_clock), null) }, colors = clear)
            Text(stringResource(R.string.date_text), Modifier.padding(24.dp, 8.dp), MaterialTheme.colorScheme.onSurfaceVariant, style = MaterialTheme.typography.bodySmall)
            Row(Modifier.fillMaxWidth().padding(24.dp, 8.dp), Arrangement.spacedBy(8.dp, Alignment.End)) {
                TextButton(onDismiss) { Text(stringResource(R.string.cancel)) }
                Button({
                    val to = at.toEpochSecond(ZoneOffset.UTC)
                    onDismiss()
                    onDone(photos.filter { it.id !in still }.associate { it.id to to + ((it.shot ?: first ?: 0) - (first ?: 0)) })
                }) { Text(stringResource(R.string.save)) }
            }
        }
    }
    if (day) DayPicker(at, { day = false }) { at = it }
    if (clock) ClockPicker(at, { clock = false }) { at = it }
}

@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun DayPicker(at: LocalDateTime, onDismiss: () -> Unit, onDone: (LocalDateTime) -> Unit) {
    val state = rememberDatePickerState(at.toLocalDate().toEpochDay() * 86_400_000, yearRange = 1900..LocalDate.now().year)
    DatePickerDialog(onDismiss, {
        TextButton({
            state.selectedDateMillis?.let { onDone(LocalDate.ofEpochDay(Math.floorDiv(it, 86_400_000L)).atTime(at.toLocalTime())) }
            onDismiss()
        }) { Text(stringResource(R.string.done)) }
    }, dismissButton = { TextButton(onDismiss) { Text(stringResource(R.string.cancel)) } }) { DatePicker(state) }
}

@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun ClockPicker(at: LocalDateTime, onDismiss: () -> Unit, onDone: (LocalDateTime) -> Unit) {
    val state = rememberTimePickerState(at.hour, at.minute)
    AlertDialog(onDismiss, title = { Text(stringResource(R.string.time)) }, text = { TimePicker(state) },
        confirmButton = { TextButton({ onDone(at.withHour(state.hour).withMinute(state.minute).withSecond(0)); onDismiss() }) { Text(stringResource(R.string.done)) } },
        dismissButton = { TextButton(onDismiss) { Text(stringResource(R.string.cancel)) } })
}

@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun PersonMenu(model: Model, id: Long, title: String) {
    val people by read(model) { it.catalog.people() }
    var open by remember { mutableStateOf(false) }
    var rename by remember { mutableStateOf(false) }
    var pick by remember { mutableStateOf(false) }
    /** The first one keeps the name. */
    var merge by remember { mutableStateOf<Pair<Person, Person>?>(null) }
    val me = people?.find { it.id == id } ?: return
    Box {
        Action(R.drawable.ic_more, R.string.more) { open = true }
        DropdownMenu(open, { open = false }) {
            DropdownMenuItem({ Text(stringResource(R.string.rename)) }, { open = false; rename = true })
            if (me.guessed > 0) DropdownMenuItem({ Text(stringResource(R.string.guessed_faces, me.guessed)) }, { open = false; model.pages += Page.Faces(id, me.name) })
            if (people!!.size > 1) DropdownMenuItem({ Text(stringResource(R.string.merge_with)) }, { open = false; pick = true })
        }
    }
    if (rename) NameDialog(R.string.rename, me.name.ifEmpty { title }, { rename = false }, label = R.string.person_name) { name ->
        rename = false
        val same = people!!.find { it.id != id && it.name.equals(name, ignoreCase = true) }
        if (same != null) merge = same to me
        else if (name != me.name) {     // the device refuses the name it already has
            model.change { renamePerson(id, name) }
            model.pages[model.pages.lastIndex] = Page.Photos(Shelf.OfPerson(id), name)
        }
    }
    if (pick) ModalBottomSheet({ pick = false }) {
        Text(stringResource(R.string.merge_text, me.name), Modifier.padding(24.dp, 0.dp, 24.dp, 8.dp))
        LazyColumn {
            items(people!!.filter { it.id != id }, key = { it.id }) { p ->
                ListItem({ Text(p.name) }, Modifier.clickable { pick = false; merge = me to p }, trailingContent = { Text("${p.count}") })
            }
        }
    }
    merge?.let { (keep, other) ->
        Ask(stringResource(R.string.merge_title, other.name, keep.name), stringResource(R.string.merge_warning, keep.name), stringResource(R.string.merge), { merge = null }) {
            model.back()        // the device decides which of the two stays
            model.change(R.string.merged) { mergePeople(keep.id, other.id) }
        }
    }
}
