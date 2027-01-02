package app.homephotos

import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.imePadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.widthIn
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.Icon
import androidx.compose.material3.ListItem
import androidx.compose.material3.ListItemDefaults
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.ModalBottomSheet
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Text
import androidx.compose.material3.rememberModalBottomSheetState
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.layout.Layout
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.res.pluralStringResource
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.Constraints
import androidx.compose.ui.unit.dp
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import app.homephotos.core.Face
import app.homephotos.core.Item
import app.homephotos.core.Marks
import app.homephotos.core.Person
import app.homephotos.core.Shelf
import app.homephotos.core.Who
import coil3.compose.AsyncImage
import kotlin.math.roundToInt

@Composable
fun Who.shown(): String = name?.let { if (sure) it else stringResource(R.string.who_guess, it) } ?: stringResource(R.string.who_unknown)

/** Frames around faces with the name under each. They stay on the faces when the photo is enlarged, the names keep their size. */
@Composable
fun Names(marks: Marks, age: @Composable (Who) -> String?, scale: () -> Float, shift: () -> Offset, onFace: (Who) -> Unit) {
    val shown = marks.faces.filter { it.box != null }
    Layout({
        shown.forEach { m ->
            val color = if (m.name != null && m.sure) MaterialTheme.colorScheme.primary else Color.White
            Box(Modifier.border(2.dp, color, RoundedCornerShape(8.dp)).clickable { onFace(m) })
            Text(listOfNotNull(m.shown(), age(m)).joinToString(", "), Modifier.background(Color(0xCC000000), RoundedCornerShape(6.dp)).clickable { onFace(m) }.padding(8.dp, 4.dp).widthIn(max = 200.dp),
                color, maxLines = 1, overflow = TextOverflow.Ellipsis, style = MaterialTheme.typography.labelMedium)
        }
    }, Modifier.fillMaxSize()) { parts, limits ->
        val w = limits.maxWidth.toFloat()
        val h = limits.maxHeight.toFloat()
        val wide = minOf(w, h * marks.ratio)
        val high = wide / marks.ratio
        val s = scale()
        val by = shift()
        fun x(part: Float) = w / 2 + (part - 0.5f) * wide * s + by.x
        fun y(part: Float) = h / 2 + (part - 0.5f) * high * s + by.y
        val placed = shown.mapIndexed { i, m ->
            val b = m.box!!
            val frame = parts[2 * i].measure(Constraints.fixed((b.width * wide * s).roundToInt().coerceAtLeast(1), (b.height * high * s).roundToInt().coerceAtLeast(1)))
            Triple(frame, parts[2 * i + 1].measure(Constraints()), b)
        }
        layout(limits.maxWidth, limits.maxHeight) {
            val taken = ArrayList<IntArray>()
            for ((frame, name, b) in placed) {
                val left = x(b.x).roundToInt()
                val top = y(b.y).roundToInt()
                frame.place(left, top)
                val nx = left + (frame.width - name.width) / 2
                var ny = top + frame.height + 4
                // names of people standing close to each other go under one another
                while (taken.any { nx < it[0] + it[2] && it[0] < nx + name.width && ny < it[1] + it[3] && it[1] < ny + name.height }) ny += name.height + 2
                taken += intArrayOf(nx, ny, name.width, name.height)
                name.place(nx, ny)
            }
        }
    }
}

/** What can be done with a face: confirm the name, take it away, or say who it is. */
@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun FaceSheet(model: Model, item: Item, mark: Who, onDismiss: () -> Unit) {
    var naming by remember { mutableStateOf(mark.name == null) }
    var remove by remember { mutableStateOf(false) }
    val name = mark.name.orEmpty()
    val person = mark.person
    val clear = ListItemDefaults.colors(containerColor = Color.Transparent)
    @Composable
    fun Row(icon: Int, text: String, onClick: () -> Unit) =
        ListItem({ Text(text) }, Modifier.clickable(onClick = onClick), leadingContent = { Icon(painterResource(icon), null) }, colors = clear)
    if (remove && person != null) return Ask(stringResource(R.string.who_not, name), stringResource(R.string.who_not_text), stringResource(R.string.remove), onDismiss) {
        model.change(R.string.who_removed) { removePerson(person, listOf(item.id)) }
    }
    ModalBottomSheet(onDismiss, sheetState = rememberModalBottomSheetState(skipPartiallyExpanded = true)) {
        Column(Modifier.padding(bottom = 24.dp).imePadding()) {
            Text(mark.shown(), Modifier.padding(24.dp, 0.dp, 24.dp, 8.dp), style = MaterialTheme.typography.titleMedium)
            if (mark.name != null && !mark.sure) Text(stringResource(R.string.who_guess_text, name), Modifier.padding(24.dp, 0.dp, 24.dp, 8.dp),
                MaterialTheme.colorScheme.onSurfaceVariant)
            if (mark.elsewhere > 0 && (naming || !mark.sure)) Text(pluralStringResource(R.plurals.who_elsewhere, mark.elsewhere, mark.elsewhere),
                Modifier.padding(24.dp, 0.dp, 24.dp, 8.dp), MaterialTheme.colorScheme.onSurfaceVariant, style = MaterialTheme.typography.bodySmall)
            val face = remember(mark, item) { Face(mark.face, item, mark.box ?: app.homephotos.core.Box(0f, 0f, 0f, 0f), mark.elsewhere + 1, false) }
            var chosen by remember { mutableStateOf<Pair<Long?, String>?>(null) }
            chosen?.let { (id, who) ->
                ConfirmName(model, listOf(face), face.count, id, who, { chosen = null }) {
                    onDismiss()
                    model.give(listOf(mark.face), who)
                }
            }
            if (naming) People(model, mark.person, faces = remember(face) { listOf(face) }) { id, who -> chosen = id to who } else if (person != null) {
                if (mark.sure) {
                    Row(R.drawable.ic_photos, stringResource(R.string.who_photos)) { onDismiss(); model.pages += Page.Photos(Shelf.OfPerson(person), name) }
                    Row(R.drawable.ic_remove, stringResource(R.string.who_not, name)) { remove = true }
                } else {
                    Row(R.drawable.ic_check, stringResource(R.string.who_yes, name)) {
                        onDismiss()
                        model.naming.give(name, listOf(mark.face)) { reviewFaces(person, listOf(mark.face), emptyList()); R.string.who_saved }
                    }
                    Row(R.drawable.ic_remove, stringResource(R.string.who_not, name)) {
                        onDismiss()
                        model.change(R.string.who_removed) { notPerson(person, mark.face, item.id) }
                    }
                }
                Row(R.drawable.ic_people, stringResource(R.string.who_other)) { naming = true }
            }
        }
    }
}

/** Says who else is in the photos, where the device did not find the face. */
@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun MarkSheet(model: Model, photos: List<Long>, onDismiss: () -> Unit, done: () -> Unit) =
    ModalBottomSheet(onDismiss, sheetState = rememberModalBottomSheetState(skipPartiallyExpanded = true)) {
        Column(Modifier.padding(bottom = 24.dp).imePadding()) {
            Text(stringResource(R.string.mark_who), Modifier.padding(24.dp, 0.dp, 24.dp, 8.dp), style = MaterialTheme.typography.titleMedium)
            Text(stringResource(R.string.mark_text), Modifier.padding(24.dp, 0.dp, 24.dp, 4.dp), MaterialTheme.colorScheme.onSurfaceVariant,
                style = MaterialTheme.typography.bodySmall)
            People(model, null, onlyKnown = true) { person, _ ->
                onDismiss()
                model.arrange(R.string.who_saved) { mark(person!!, photos, true) }
                done()
            }
        }
    }

/**
 * Known people to pick from, narrowed by what is typed. A name nobody has yet makes a new person. With the [faces] that are to get the name every person
 * is shown as they looked at about that time, and those whom Studio sees in them come first.
 */
@Composable
fun People(model: Model, except: Long?, onlyKnown: Boolean = false, faces: List<Face> = emptyList(), onPick: (Long?, String) -> Unit) {
    val people by read(model) { it.catalog.people() }
    val hint by guess(model, remember(faces) { faces.map { it.id }.distinct() })
    val around = remember(faces) { middle(faces) }
    var typed by remember { mutableStateOf("") }
    val text = typed.trim()
    OutlinedTextField(typed, { typed = it }, Modifier.fillMaxWidth().padding(24.dp, 4.dp), singleLine = true, label = { Text(stringResource(if (onlyKnown) R.string.find_in_list else R.string.who_find)) })
    val list = people.orEmpty().filter { it.id != except && it.name.contains(text, ignoreCase = true) }
    val first = if (text.isEmpty()) hint?.people.orEmpty().mapNotNull { (id, likely) -> list.find { it.id == id }?.let { it to likely } } else emptyList()
    LazyColumn {
        if (!onlyKnown && text.isNotEmpty() && people.orEmpty().none { it.name.equals(text, ignoreCase = true) }) item {
            ListItem({ Text(stringResource(R.string.who_new, text)) }, Modifier.clickable { onPick(null, text) },
                leadingContent = { Icon(painterResource(R.drawable.ic_add), null) }, colors = ListItemDefaults.colors(containerColor = Color.Transparent))
        }
        if (first.isNotEmpty()) item { Small(stringResource(R.string.who_hint), Modifier.padding(24.dp, 8.dp, 24.dp, 2.dp)) }
        items(first, key = { "hint ${it.first.id}" }) { (p, likely) -> PersonRow(model, p, faces.isNotEmpty(), around, stringResource(if (likely) R.string.who_likely else R.string.who_maybe)) { onPick(p.id, p.name) } }
        if (first.isNotEmpty()) item { HorizontalDivider(Modifier.padding(24.dp, 6.dp)) }
        items(list, key = { it.id }) { p -> PersonRow(model, p, faces.isNotEmpty(), around) { onPick(p.id, p.name) } }
    }
}

@Composable
private fun PersonRow(model: Model, p: Person, compare: Boolean, around: Long?, note: String? = null, onClick: () -> Unit) =
    Row(Modifier.fillMaxWidth().clickable(onClick = onClick).padding(24.dp, 5.dp), Arrangement.spacedBy(14.dp), Alignment.CenterVertically) {
        val context = LocalContext.current
        val device = model.home.link.collectAsStateWithLifecycle().value?.device
        val near by read(model, p.id, compare, around) { l -> if (compare) l.catalog.near(p.id, around) else null }
        val face = near
        val round = Modifier.size(46.dp).clip(CircleShape)
        if (face != null) FacePicture(model, face, round)
        else if (device != null) AsyncImage(remember(p, device) { face(context, device, p) }, null, round.background(MaterialTheme.colorScheme.surfaceContainerHigh), contentScale = ContentScale.Crop)
        Column(Modifier.weight(1f)) {
            Text(p.name, maxLines = 1, overflow = TextOverflow.Ellipsis)
            listOfNotNull(note, face?.year?.toString()).takeIf { it.isNotEmpty() }?.let { Small(it.joinToString(" · ")) }
        }
        Small("%,d".format(locale(), p.count))
    }
