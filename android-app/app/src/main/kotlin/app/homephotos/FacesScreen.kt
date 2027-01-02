package app.homephotos

import androidx.activity.compose.BackHandler
import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.combinedClickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.BoxWithConstraints
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.aspectRatio
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.imePadding
import androidx.compose.foundation.layout.navigationBarsPadding
import androidx.compose.foundation.layout.offset
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.wrapContentSize
import androidx.compose.foundation.lazy.grid.GridCells
import androidx.compose.foundation.lazy.grid.GridItemSpan
import androidx.compose.foundation.lazy.grid.LazyVerticalGrid
import androidx.compose.foundation.lazy.grid.items
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.AssistChip
import androidx.compose.material3.Button
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.FilterChip
import androidx.compose.material3.Icon
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.ModalBottomSheet
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.material3.rememberModalBottomSheetState
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.key
import androidx.compose.runtime.mutableFloatStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.produceState
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.draw.clipToBounds
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.res.pluralStringResource
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.selected
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.unit.Dp
import androidx.compose.ui.unit.dp
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import app.homephotos.core.Face
import app.homephotos.core.FaceWork
import app.homephotos.core.Loose
import app.homephotos.core.Person
import app.homephotos.core.Shelf
import coil3.compose.AsyncImage
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext

/** Faces the device only guesses, to be confirmed or refused. */
@Composable
fun FacesScreen(model: Model, page: Page.Faces) = Column(Modifier.fillMaxSize()) {
    val found by read(model, page) { it.catalog.guesses(page.person) }
    val away by model.naming.away.collectAsStateWithLifecycle()
    val faces = found?.filter { it.id !in away.faces }
    var picked by rememberSaveable { mutableStateOf(emptyList<Long>()) }
    val shown = faces.orEmpty().map { it.id }.filter { it in picked }
    fun answer(yes: Boolean) {
        if (yes) model.naming.give(page.name, shown) { reviewFaces(page.person, shown, emptyList()); R.string.who_saved }
        else model.change { reviewFaces(page.person, emptyList(), shown) }
        picked = emptyList()
    }
    Header(stringResource(R.string.faces_title, page.name), model::back) { Everything(faces.orEmpty().map { it.id }, picked) { picked = it } }
    SyncStrip(model)
    if (faces?.isEmpty() == true) return@Column Empty(stringResource(R.string.no_faces))
    FaceGrid(model, stringResource(R.string.faces_text, page.name), faces.orEmpty(), { it.id in picked }, Modifier.weight(1f), page.person, page.name) { picked = if (it.id in picked) picked - it.id else picked + it.id }
    LookAll(model, faces.orEmpty().filter { it.id in shown }, page.person, page.name)
    if (shown.isNotEmpty()) Row(Modifier.padding(16.dp, 8.dp).navigationBarsPadding(), Arrangement.spacedBy(8.dp)) {
        OutlinedButton({ answer(false) }, Modifier.weight(1f)) { Text(stringResource(R.string.faces_no)) }
        Button({ answer(true) }, Modifier.weight(1f)) { Text(stringResource(R.string.faces_yes)) }
    }
}

@Composable
internal fun Everything(all: List<Long>, picked: List<Long>, onPick: (List<Long>) -> Unit) {
    val on = all.isNotEmpty() && picked.containsAll(all)
    if (all.size > 1) TextButton({ onPick(if (on) emptyList() else all) }) { Text(stringResource(if (on) R.string.select_none else R.string.select_all)) }
}

@Composable
internal fun FaceGrid(model: Model, text: String, faces: List<Face>, on: (Face) -> Boolean, modifier: Modifier, person: Long? = null, name: String = "", above: @Composable () -> Unit = {}, onFlip: (Face) -> Unit) =
    LazyVerticalGrid(GridCells.Adaptive(104.dp), modifier, contentPadding = PaddingValues(12.dp), horizontalArrangement = Arrangement.spacedBy(8.dp),
        verticalArrangement = Arrangement.spacedBy(8.dp)) {
        item(span = { GridItemSpan(maxLineSpan) }) {
            Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
                above()
                Text(text, color = MaterialTheme.colorScheme.onSurfaceVariant, style = MaterialTheme.typography.bodySmall)
            }
        }
        // a child looks different every year, so those from one year are together
        val years = faces.groupBy { it.year }.toList().sortedByDescending { it.first ?: Int.MIN_VALUE }
        years.forEach { (year, some) ->
            item("year $year", { GridItemSpan(maxLineSpan) }) {
                Row(Modifier.fillMaxWidth().padding(top = 4.dp), verticalAlignment = Alignment.CenterVertically) {
                    Text(if (year == null) stringResource(R.string.year_none) else ago(year), Modifier.weight(1f), style = MaterialTheme.typography.titleSmall)
                    val whole = some.all(on)
                    if (years.size > 1 && some.size > 1) TextButton({ some.filter { on(it) == whole }.forEach(onFlip) }) { Text(stringResource(if (whole) R.string.select_none else R.string.select_all)) }
                }
            }
            items(some, key = { "${it.id} ${it.sample.id}" }) { f ->
                FaceTile(model, f, on(f), { model.pages += if (f.count > 1) Page.Look(listOf(f.id), person, name) else Page.Viewer(listOf(f.sample), 0, Shelf.Library) }) { onFlip(f) }
            }
        }
    }

/** A face can be in many photos, and the picture on its tile is only one of them. */
@Composable
internal fun LookAll(model: Model, faces: List<Face>, person: Long?, name: String) {
    val photos = faces.sumOf { it.count }
    if (photos > faces.size) OutlinedButton({ model.pages += Page.Look(faces.map { it.id }, person, name) }, Modifier.fillMaxWidth().padding(16.dp, 8.dp, 16.dp, 0.dp)) {
        Text(stringResource(R.string.look_all, photos))
    }
}

/** Every photo of the chosen faces, to leave out those where the device took somebody else for the same person. */
@Composable
fun LookScreen(model: Model, page: Page.Look) = Column(Modifier.fillMaxSize()) {
    val places by read(model) { it.catalog.places(page.faces) }
    var off by rememberSaveable { mutableStateOf(emptyList<String>()) }
    var naming by remember { mutableStateOf(false) }
    var left by rememberSaveable { mutableStateOf(emptyList<Long>()) }
    val key = { f: Face -> "${f.id} ${f.sample.id}" }
    val all = places.orEmpty()
    val yes = all.filter { key(it) !in off }
    fun give(name: String) {
        val faces = yes.map { it.id }.distinct()
        // a photo stays when another of the faces is right there
        val right = yes.map { it.sample.id }.toSet()
        model.give(faces, name, all.filter { it.id in faces && it.sample.id !in right }.map { it.sample.id }.distinct(), page)
        // nobody has the faces that were left out as a whole, and they would be offered again
        left = all.map { it.id }.distinct() - faces.toSet()
        if (left.isEmpty()) model.back()
    }
    Header(stringResource(R.string.look_title), model::back) {
        if (all.size > 1) TextButton({ off = if (off.isEmpty()) all.map(key) else emptyList() }) { Text(stringResource(if (off.isEmpty()) R.string.select_none else R.string.select_all)) }
    }
    SyncStrip(model)
    if (places?.isEmpty() == true) return@Column Empty(stringResource(R.string.loose_none))
    val hint by guess(model, page.faces)
    val odd = all.filter { (it.id to it.sample.id) in hint?.odd.orEmpty() && key(it) !in off }
    FaceGrid(model, stringResource(R.string.look_text), all, { key(it) !in off }, Modifier.weight(1f), above = {
        if (odd.isNotEmpty() && odd.size < yes.size) OddNote(odd.size, R.string.odd_out) { off = off + odd.map(key) }
    }) { f -> off = if (key(f) in off) off - key(f) else off + key(f) }
    Column(Modifier.padding(16.dp, 8.dp).navigationBarsPadding()) {
        Text(stringResource(R.string.look_count, yes.size, all.size), color = MaterialTheme.colorScheme.onSurfaceVariant, style = MaterialTheme.typography.bodySmall)
        if (page.person != null) Button({ give(page.name) }, Modifier.fillMaxWidth(), enabled = yes.isNotEmpty()) { Text(stringResource(R.string.who_yes, page.name)) }
        OutlinedButton({ naming = true }, Modifier.fillMaxWidth(), enabled = yes.isNotEmpty()) { Text(stringResource(if (page.person == null) R.string.say_name else R.string.who_other)) }
    }
    if (naming) {
        val faces = yes.map { it.id }.distinct()
        NameSheet(model, yes, yes.size, { naming = false }, { thrown -> model.hide(faces, true, thrown); model.back() }, all.count { it.id in faces } > yes.size, ::give)
    }
    if (left.isNotEmpty()) AlertDialog(model::back, title = { Text(pluralStringResource(R.plurals.left_title, left.size, left.size)) }, text = {
        Column(verticalArrangement = Arrangement.spacedBy(12.dp)) {
            Text(stringResource(R.string.aside_text))
            AsideButtons { thrown -> model.hide(left, true, thrown); model.back() }
        }
    }, confirmButton = { TextButton(model::back) { Text(stringResource(R.string.left_keep)) } })
}

/** Studio sees somebody else in some of the photos. */
@Composable
private fun OddNote(count: Int, label: Int, onClick: () -> Unit) = Column(Modifier.fillMaxWidth().clip(RoundedCornerShape(16.dp)).background(MaterialTheme.colorScheme.surfaceContainer).padding(14.dp, 10.dp, 14.dp, 2.dp)) {
    Text(pluralStringResource(R.plurals.odd_text, count, count), style = MaterialTheme.typography.bodyMedium)
    TextButton(onClick) { Text(stringResource(label)) }
}

/** The two answers for faces that are to get no name. */
@Composable
private fun AsideButtons(modifier: Modifier = Modifier, onAside: (thrown: Boolean) -> Unit) = Row(modifier.fillMaxWidth(), Arrangement.spacedBy(8.dp)) {
    OutlinedButton({ onAside(false) }, Modifier.weight(1f)) { Text(stringResource(R.string.aside_unknown)) }
    OutlinedButton({ onAside(true) }, Modifier.weight(1f)) { Text(stringResource(R.string.aside_throw)) }
}

/** What can be done with faces, on top of the people so that it cannot be missed. */
@Composable
fun FaceWorkCards(model: Model, work: FaceWork) = Column(verticalArrangement = Arrangement.spacedBy(10.dp)) {
    val context = LocalContext.current
    val device = model.home.link.collectAsStateWithLifecycle().value?.device
    @Composable
    fun Card(icon: Int, title: Int, text: String, page: Page, below: @Composable () -> Unit = {}) = WorkCard(icon, stringResource(title), text, below) { model.pages += page }
    if (work.groups.isNotEmpty() || work.checks.isEmpty()) Card(R.drawable.ic_people, R.string.who_unknown,
        if (work.groups.isEmpty()) stringResource(R.string.groups_none) else pluralStringResource(R.plurals.groups_wait, work.groups.size, work.groups.size), Page.Groups) {
        if (device != null && work.groups.isNotEmpty()) Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
            repeat(FEW) { n ->
                val box = Modifier.weight(1f).aspectRatio(1f)
                work.groups.getOrNull(n)?.let { p ->
                    AsyncImage(remember(p, device) { face(context, device, p) }, null, box.clip(CircleShape).background(MaterialTheme.colorScheme.surfaceContainerHigh), contentScale = ContentScale.Crop)
                } ?: Box(box)
            }
        }
    }
    val guessed = work.checks.sumOf { it.guessed }
    if (guessed > 0) Card(R.drawable.ic_check, R.string.checks, pluralStringResource(R.plurals.checks_wait, guessed, guessed), Page.Checks)
    val free = work.loose.getValue(Loose.FREE)
    val refused = work.loose.getValue(Loose.REFUSED)
    if (work.loose.values.sum() > 0) Card(R.drawable.ic_add, R.string.loose, stringResource(R.string.loose_wait, free, refused), Page.Loose())
    SuspectsCard(model)
}

@Composable
internal fun WorkCard(icon: Int, title: String, text: String, below: @Composable () -> Unit = {}, onClick: () -> Unit) =
    Column(Modifier.fillMaxWidth().clip(RoundedCornerShape(16.dp)).background(MaterialTheme.colorScheme.surfaceContainer).clickable(onClick = onClick).padding(16.dp, 12.dp), Arrangement.spacedBy(10.dp)) {
        Row(horizontalArrangement = Arrangement.spacedBy(14.dp), verticalAlignment = Alignment.CenterVertically) {
            Icon(painterResource(icon), null, Modifier.size(24.dp), MaterialTheme.colorScheme.primary)
            Column(Modifier.weight(1f)) {
                Text(title, style = MaterialTheme.typography.titleSmall)
                Text(text, color = MaterialTheme.colorScheme.onSurfaceVariant, style = MaterialTheme.typography.bodySmall)
            }
            Icon(painterResource(R.drawable.ic_next), null, Modifier.size(20.dp), MaterialTheme.colorScheme.onSurfaceVariant)
        }
        below()
    }

private const val FEW = 5

/** What there is to do with the faces of one person, above their photos. */
@Composable
fun PersonWork(model: Model, id: Long) {
    val me by read(model, id) { l -> l.catalog.people().find { it.id == id } }
    val p = me ?: return
    FlowRow(Modifier.padding(horizontal = 16.dp), Arrangement.spacedBy(8.dp)) {
        if (p.guessed > 0) AssistChip({ model.pages += Page.Faces(id, p.name) }, { Text(stringResource(R.string.check_guesses, p.guessed)) },
            leadingIcon = { Icon(painterResource(R.drawable.ic_check), null, Modifier.size(18.dp)) })
        AssistChip({ model.pages += Page.Loose(id, p.name) }, { Text(stringResource(R.string.more_faces)) }, leadingIcon = { Icon(painterResource(R.drawable.ic_add), null, Modifier.size(18.dp)) })
        if (p.name.isNotEmpty()) PersonAge(model, id, p.name)
    }
    if (p.name.isNotEmpty()) PersonOffers(model, id, p.name)
}

@Composable
private fun PersonGrid(people: List<Person>, name: @Composable (Person) -> String, note: @Composable (Person) -> String?, above: @Composable () -> Unit, modifier: Modifier = Modifier,
                       picked: Collection<Long> = emptyList(), onHold: ((Person) -> Unit)? = null, onClick: (Person) -> Unit) {
    val context = LocalContext.current
    LazyVerticalGrid(GridCells.Adaptive(104.dp), modifier, contentPadding = PaddingValues(12.dp), horizontalArrangement = Arrangement.spacedBy(12.dp), verticalArrangement = Arrangement.spacedBy(16.dp)) {
        item(span = { GridItemSpan(maxLineSpan) }) { Column(verticalArrangement = Arrangement.spacedBy(8.dp)) { above() } }
        items(people, key = { it.id }) { p -> Tile(name(p), p.count, CircleShape, { onClick(p) }, p.version, note(p), p.id in picked, onHold?.let { { it(p) } }) { face(context, it.device, p) } }
    }
}

@Composable
private fun Note(text: Int) = Text(stringResource(text), color = MaterialTheme.colorScheme.onSurfaceVariant, style = MaterialTheme.typography.bodySmall)

/** People about whom the device guesses. */
@Composable
fun ChecksScreen(model: Model) = Column(Modifier.fillMaxSize()) {
    val people by read(model) { it.catalog.checks() }
    Header(stringResource(R.string.checks), model::back)
    SyncStrip(model)
    if (people?.isEmpty() == true) return@Column Empty(stringResource(R.string.no_faces))
    PersonGrid(people.orEmpty(), { it.name }, { stringResource(R.string.to_check, it.guessed) }, { Note(R.string.checks_text) }) { model.pages += Page.Faces(it.id, it.name) }
}

/** Similar faces the device put together and nobody has named. More groups can be picked and put aside at once. */
@Composable
fun GroupsScreen(model: Model) = Column(Modifier.fillMaxSize()) {
    var aside by rememberSaveable { mutableStateOf(false) }
    val away by model.naming.away.collectAsStateWithLifecycle()
    val both by read(model) { l -> l.catalog.groups() to l.catalog.groups(unknown = true) }
    val (new, unknown) = both ?: (null to null)
    val shown = (if (aside) unknown else new)?.filter { it.id !in away.groups }
    var picking by rememberSaveable { mutableStateOf(false) }
    var picked by rememberSaveable { mutableStateOf(emptyList<Long>()) }
    /** The faces put aside last and the number of their groups, to take it back. */
    var last by remember { mutableStateOf<Pair<List<Long>, Int>?>(null) }
    val scope = rememberCoroutineScope()
    val catalog = model.home.link.collectAsStateWithLifecycle().value?.catalog
    val on = picked.intersect(shown.orEmpty().map { it.id }.toSet())
    fun stop() {
        picking = false
        picked = emptyList()
    }
    fun turn(tab: Boolean) {
        aside = tab
        stop()
    }
    fun move() {
        val (from, hide) = aside to !aside
        scope.launch {
            val faces = withContext(Dispatchers.IO) { on.flatMap { id -> catalog?.guesses(id, from).orEmpty().map { it.id } } }
            model.hide(faces, hide, quiet = hide)
            last = if (hide) faces to on.size else null
            stop()
        }
    }
    BackHandler(picking, ::stop)
    Header(stringResource(R.string.who_unknown), { if (picking) stop() else model.back() }) {
        if (!shown.isNullOrEmpty()) TextButton({
            if (!picking) picking = true else picked = if (on.size == shown.size) emptyList() else shown.map { it.id }
        }) { Text(stringResource(if (!picking) R.string.select else if (on.size == shown.size) R.string.select_none else R.string.select_all)) }
    }
    SyncStrip(model)
    PersonGrid(shown.orEmpty(), { stringResource(R.string.who_unknown) }, { null }, {
        if (aside || !unknown.isNullOrEmpty()) FlowRow(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
            FilterChip(!aside, { turn(false) }, { Text(stringResource(R.string.groups_new, new.orEmpty().size)) })
            FilterChip(aside, { turn(true) }, { Text(stringResource(R.string.groups_unknown, unknown.orEmpty().size)) })
        }
        Note(if (shown?.isEmpty() == true) R.string.groups_none else if (picking) R.string.groups_pick else if (aside) R.string.groups_unknown_text else R.string.groups_text)
    }, Modifier.weight(1f), on, { picking = true; picked = (picked + it.id).distinct() }) {
        if (picking) picked = if (it.id in picked) picked - it.id else picked + it.id else model.pages += Page.Group(it.id, aside)
    }
    val done = last
    Row(Modifier.fillMaxWidth().padding(16.dp, 0.dp).navigationBarsPadding(), Arrangement.spacedBy(8.dp), Alignment.CenterVertically) {
        if (picking) {
            OutlinedButton(::stop, Modifier.weight(1f).padding(vertical = 8.dp)) { Text(stringResource(R.string.cancel)) }
            Button(::move, Modifier.weight(1f).padding(vertical = 8.dp), enabled = on.isNotEmpty()) {
                Text(if (aside) stringResource(R.string.offer_again) else stringResource(R.string.groups_hide, on.size))
            }
        } else if (done != null) {
            Text(stringResource(R.string.groups_hid, done.second), Modifier.weight(1f))
            TextButton({ model.hide(done.first, false); last = null }) { Text(stringResource(R.string.named_undo)) }
        }
    }
}

/** One such group: who it is, without the faces that do not belong there. After the answer comes the next one. */
@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun GroupScreen(model: Model, page: Page.Group) = key(page.id) {
    Column(Modifier.fillMaxSize()) {
        val faces by read(model) { it.catalog.guesses(page.id, page.unknown) }
        val groups by read(model) { it.catalog.groups(page.unknown) }
        var off by rememberSaveable { mutableStateOf(emptyList<Long>()) }
        var naming by remember { mutableStateOf(false) }
        // the order is remembered, because the answered group leaves the list
        val order = remember(groups == null) { groups?.map { it.id } }
        val next = order?.let { all -> all.drop(all.indexOf(page.id) + 1).firstOrNull { id -> groups.orEmpty().any { it.id == id } } }
        fun go() {
            if (next == null) model.back() else model.pages[model.pages.lastIndex] = Page.Group(next, page.unknown)
        }
        val all = faces.orEmpty().map { it.id }
        val yes = all - off.toSet()
        Header(stringResource(R.string.who_unknown), model::back) { if (next != null) TextButton(::go) { Text(stringResource(R.string.skip)) } }
        SyncStrip(model)
        if (faces?.isEmpty() == true) return@Column Empty(stringResource(R.string.no_faces))
        val hint by guess(model, all)
        FaceGrid(model, stringResource(if (all.size > 1) R.string.group_text else R.string.group_text_one), faces.orEmpty(), { it.id !in off }, Modifier.weight(1f), above = {
            hint?.odd?.size?.takeIf { it > 0 }?.let { n -> OddNote(n, R.string.odd_look) { model.pages += Page.Look(all, null, "") } }
        }) {
            if (all.size > 1) off = if (it.id in off) off - it.id else off + it.id
        }
        Row(Modifier.padding(16.dp, 8.dp).navigationBarsPadding(), Arrangement.spacedBy(8.dp)) {
            OutlinedButton({ model.hide(all, !page.unknown); go() }, Modifier.weight(1f), enabled = all.isNotEmpty()) {
                Text(stringResource(if (page.unknown) R.string.offer_again else R.string.dont_know))
            }
            Button({ naming = true }, Modifier.weight(1f), enabled = yes.isNotEmpty()) { Text(stringResource(R.string.say_name)) }
        }
        val given = faces.orEmpty().filter { it.id in yes }
        if (naming) NameSheet(model, given, given.sumOf { it.count }, { naming = false }, { thrown -> model.hide(yes, true, thrown); go() }) { name ->
            val no = off.filter { it in all }
            model.naming.give(name, yes, page.id, page) { nameGroup(page.id, name, yes, no); R.string.who_saved }
            go()
        }
    }
}

/** Single faces nobody has. With a person on the page they are offered to them first. */
@Composable
fun LooseScreen(model: Model, page: Page.Loose) = Column(Modifier.fillMaxSize()) {
    var kind by rememberSaveable { mutableStateOf(Loose.FREE) }
    var picked by rememberSaveable { mutableStateOf(emptyList<Long>()) }
    var naming by remember { mutableStateOf(false) }
    val found by read(model, kind) { kind to it.catalog.loose(kind) }
    val counts by read(model) { it.catalog.looseCounts() }
    val away by model.naming.away.collectAsStateWithLifecycle()
    val faces = found?.takeIf { it.first == kind }?.second?.filter { it.id !in away.faces }
    val shown = faces.orEmpty().map { it.id }.filter { it in picked }
    val aside = kind == Loose.UNKNOWN || kind == Loose.THROWN
    fun give(name: String) {
        model.give(shown, name)
        picked = emptyList()
    }
    Header(if (page.person == null) stringResource(R.string.loose) else stringResource(R.string.more_faces_of, page.name), model::back)
    SyncStrip(model)
    val text = when {
        faces?.isEmpty() == true -> R.string.loose_none
        kind == Loose.FREE -> R.string.loose_text
        kind == Loose.REFUSED -> R.string.refused_text
        kind == Loose.UNKNOWN -> R.string.unknown_text
        else -> R.string.thrown_text
    }
    FaceGrid(model, stringResource(text), faces.orEmpty(), { it.id in picked }, Modifier.weight(1f), page.person, page.name, {
        FlowRow(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
            Loose.entries.forEach { k ->
                val n = faces?.size?.takeIf { k == kind } ?: counts?.get(k)
                val name = stringResource(when (k) { Loose.FREE -> R.string.loose_free; Loose.REFUSED -> R.string.loose_refused; Loose.UNKNOWN -> R.string.loose_unknown; Loose.THROWN -> R.string.loose_thrown })
                // until it is counted there is no number, rather than a wrong one
                if (n != 0 || k == kind || k == Loose.FREE) FilterChip(k == kind, { kind = k; picked = emptyList() }, { Text(if (n == null) name else "$name ($n)") })
            }
        }
    }) { picked = if (it.id in picked) picked - it.id else picked + it.id }
    LookAll(model, faces.orEmpty().filter { it.id in shown }, page.person, page.name)
    if (shown.isNotEmpty()) Column(Modifier.padding(16.dp, 8.dp).navigationBarsPadding()) {
        if (page.person != null) Button({ give(page.name) }, Modifier.fillMaxWidth()) { Text(stringResource(R.string.who_yes, page.name)) }
        Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
            OutlinedButton({ model.hide(shown, !aside); picked = emptyList() }, Modifier.weight(1f)) {
                Text(stringResource(if (aside) R.string.offer_again else R.string.dont_know))
            }
            if (page.person == null) Button({ naming = true }, Modifier.weight(1f)) { Text(stringResource(R.string.say_name)) }
            else OutlinedButton({ naming = true }, Modifier.weight(1f)) { Text(stringResource(R.string.who_other)) }
        }
    }
    val given = faces.orEmpty().filter { it.id in shown }
    if (naming) NameSheet(model, given, given.sumOf { it.count }, { naming = false }, { thrown -> model.hide(shown, true, thrown); picked = emptyList() }, onName = ::give)
}

@OptIn(ExperimentalMaterial3Api::class)
@Composable
private fun NameSheet(model: Model, faces: List<Face>, photos: Int, onDismiss: () -> Unit, onAside: (thrown: Boolean) -> Unit, whole: Boolean = false, onName: (String) -> Unit) =
    ModalBottomSheet(onDismiss, sheetState = rememberModalBottomSheetState(skipPartiallyExpanded = true)) {
        Column(Modifier.padding(bottom = 24.dp).imePadding()) {
            Text(stringResource(R.string.who_unknown), Modifier.padding(24.dp, 0.dp, 24.dp, 8.dp), style = MaterialTheme.typography.titleMedium)
            AsideButtons(Modifier.padding(horizontal = 24.dp)) { thrown ->
                onDismiss()
                onAside(thrown)
            }
            Text(stringResource(R.string.aside_text) + if (whole) " " + stringResource(R.string.aside_whole) else "", Modifier.padding(24.dp, 4.dp, 24.dp, 16.dp),
                MaterialTheme.colorScheme.onSurfaceVariant, style = MaterialTheme.typography.bodySmall)
            Text(pluralStringResource(R.plurals.name_text, faces.size, faces.size), Modifier.padding(24.dp, 0.dp, 24.dp, 4.dp), MaterialTheme.colorScheme.onSurfaceVariant, style = MaterialTheme.typography.bodySmall)
            var chosen by remember { mutableStateOf<Pair<Long?, String>?>(null) }
            People(model, null, faces = faces) { person, name -> chosen = person to name }
            chosen?.let { (person, name) ->
                ConfirmName(model, faces, photos, person, name, { chosen = null }) {
                    onDismiss()
                    onName(name)
                }
            }
        }
    }

@Composable
internal fun FaceTile(model: Model, face: Face, on: Boolean, onHold: () -> Unit, label: String? = face.year?.toString(), onFlip: () -> Unit) {
    val name = pluralStringResource(R.plurals.items, face.count, face.count)
    Box(Modifier.fillMaxWidth().aspectRatio(1f).clip(RoundedCornerShape(12.dp)).background(MaterialTheme.colorScheme.surfaceContainerHigh)
        .combinedClickable(onLongClick = onHold, onClick = onFlip).semantics { contentDescription = name; selected = on }) {
        FacePicture(model, face, Modifier.fillMaxSize())
        @Composable
        fun Label(text: String, at: Alignment) = Text(text, Modifier.align(at).padding(4.dp).background(Color(0xAA000000), RoundedCornerShape(4.dp)).padding(4.dp, 1.dp), Color.White,
            style = MaterialTheme.typography.labelSmall)
        label?.let { Label(it, Alignment.BottomStart) }
        if (face.count > 1) Label("${face.count}×", Alignment.BottomEnd)
        if (on) Box(Modifier.fillMaxSize().background(MaterialTheme.colorScheme.primary.copy(alpha = .3f)))
        if (on) Icon(painterResource(R.drawable.ic_check), null, Modifier.padding(6.dp).size(24.dp).background(MaterialTheme.colorScheme.primary, CircleShape).padding(3.dp),
            MaterialTheme.colorScheme.onPrimary)
    }
}

/** A square around the face, cut from its photo. */
@Composable
fun FacePicture(model: Model, face: Face, modifier: Modifier = Modifier) {
    val context = LocalContext.current
    val device = model.home.link.collectAsStateWithLifecycle().value?.device ?: return
    BoxWithConstraints(modifier.background(MaterialTheme.colorScheme.surfaceContainerHigh).clipToBounds()) {
        val photo = face.sample
        var ratio by remember(photo.id, photo.version) { mutableFloatStateOf(photo.ratio) }     // the catalog may be wrong, the picture is not
        // In an edited photo the face may have moved. Until its place is known, or when it cannot be, the whole photo is shown.
        val box by produceState(face.box.takeIf { !face.edited && it.width > 0 && it.height > 0 }, face.id, photo.version) {
            if (face.edited) value = withContext(Dispatchers.IO) { model.home.link.value?.faces?.of(photo.id) }?.faces?.find { it.face == face.id }?.box
        }
        val side = box?.let { (1.5f * maxOf(it.width, it.height / ratio)).coerceIn(0.08f, 1f) } ?: maxOf(1f, 1 / ratio)
        val width = maxWidth / side
        val height = width / ratio
        // A square around the face with some space, but not reaching out of the photo.
        fun shift(size: Dp, middle: Float) = (size * middle - maxWidth / 2).let { if (size > maxWidth) it.coerceIn(0.dp, size - maxWidth) else (size - maxWidth) / 2 }
        val x = shift(width, box?.run { x + this.width / 2 } ?: .5f)
        val y = shift(height, box?.run { y + this.height / 2 } ?: .5f)
        // The thumbnail is 400 pixels wide, a small face in it would be a few squares.
        val request = remember(photo.id, photo.version, device, side > 0.3f) {
            if (side > 0.3f || photo.video) thumbnail(context, device, photo.id, photo.version) else preview(context, device, photo)
        }
        // The picture is larger than the tile. Without wrapContentSize it would be put in the middle of it instead of where it belongs.
        Picture(request, null, Modifier.wrapContentSize(Alignment.TopStart, unbounded = true).offset(-x, -y).size(width, height), ContentScale.FillBounds) { w, h ->
            if (w > 0 && h > 0) ratio = w.toFloat() / h
        }
    }
}
