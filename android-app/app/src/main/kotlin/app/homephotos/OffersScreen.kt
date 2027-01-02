package app.homephotos

import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.navigationBarsPadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.lazy.LazyRow
import androidx.compose.foundation.lazy.items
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
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.draw.rotate
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.unit.dp
import androidx.lifecycle.Lifecycle
import androidx.lifecycle.compose.LocalLifecycleOwner
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import androidx.lifecycle.repeatOnLifecycle
import app.homephotos.core.DeviceException
import app.homephotos.core.Face
import app.homephotos.core.Offers
import app.homephotos.core.OffersFailed
import app.homephotos.core.Shelf
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.delay
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.flow.update
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext

/** Faces that Studio thinks are the person on the screen. Nothing is given to anybody without the user. */
class Offering(private val home: Home, private val scope: CoroutineScope, private val trouble: (DeviceException) -> StudioTrouble) {
    /** [refused] are not offered even before Studio says so; [last] of them can be taken back. */
    data class State(val person: Long = 0, val now: Offers? = null, val refused: Set<Long> = emptySet(), val last: List<Long> = emptyList(), val trouble: Int? = null)
    private val _state = MutableStateFlow(State())
    val state = _state.asStateFlow()

    private fun serial() = home.pairing?.who?.serial.orEmpty()
    private fun why(e: DeviceException) = if (e is OffersFailed) (if (e.why == "old") R.string.shrink_old else R.string.offers_failed) else trouble(e).text
    private fun of(person: Long, change: (State) -> State) = _state.update { if (it.person == person) change(it) else it }

    /** Runs while the person is on the screen; asks again only when Studio is still at it. */
    suspend fun watch(person: Long, learn: Boolean = false) {
        val studio = home.studio.value ?: return
        if (_state.value.person != person) _state.value = State(person)
        of(person) { it.copy(trouble = null) }
        var start = learn
        try {
            while (true) {
                val now = withContext(Dispatchers.IO) { studio.offers(person, start, serial()) }
                start = false
                of(person) { it.copy(now = now) }
                if (!now.busy) return
                delay(2000)
            }
        } catch (e: DeviceException) {
            of(person) { it.copy(trouble = why(e)) }
        }
    }

    fun refuse(person: Long, faces: List<Long>, no: Boolean = true) {
        val before = _state.value
        of(person) { if (no) it.copy(refused = it.refused + faces, last = faces, trouble = null) else it.copy(refused = it.refused - faces.toSet(), last = emptyList(), trouble = null) }
        scope.launch {
            val studio = home.studio.value ?: return@launch
            try {
                withContext(Dispatchers.IO) { studio.refuse(person, faces, no, serial()) }
                withContext(Dispatchers.IO) {
                    home.link.value?.catalog?.hidden?.refused(faces, person, no)
                    home.changed()
                }
            } catch (e: DeviceException) {
                of(person) { it.copy(refused = if (no) it.refused - (faces.toSet() - before.refused) else it.refused + faces, last = if (no) emptyList() else faces, trouble = why(e)) }
            }
        }
    }
}

/** The free faces of the offer and which of them are sure. */
@Composable
private fun offered(model: Model, id: Long): Pair<List<Face>, Map<Long, app.homephotos.core.Offer>>? {
    val s by model.offering.state.collectAsStateWithLifecycle()
    val away by model.naming.away.collectAsStateWithLifecycle()
    val now = s.now?.takeIf { s.person == id } ?: return null
    val free by read(model, id, now.faces) { l -> l.catalog.offered(id, now.faces.map { it.face }) }
    return free.orEmpty().filter { it.id !in s.refused && it.id !in away.faces } to now.faces.associateBy { it.face }
}

@Composable
private fun Watch(model: Model, id: Long, again: Int) {
    val owner = LocalLifecycleOwner.current
    val studio by model.home.studio.collectAsStateWithLifecycle()
    LaunchedEffect(id, again, studio) { owner.repeatOnLifecycle(Lifecycle.State.STARTED) { model.offering.watch(id) } }
}

/** Yes and no for the chosen faces. The yes asks once more and can be taken back, like any other name. */
@Composable
private fun Answers(model: Model, id: Long, name: String, chosen: List<Face>, modifier: Modifier, onDone: () -> Unit) {
    var ask by remember { mutableStateOf(false) }
    if (chosen.isNotEmpty()) Row(modifier.fillMaxWidth(), Arrangement.spacedBy(8.dp)) {
        OutlinedButton({ model.offering.refuse(id, chosen.map { it.id }); onDone() }, Modifier.weight(1f)) { Text(stringResource(R.string.faces_no)) }
        Button({ ask = true }, Modifier.weight(1f)) { Text(stringResource(R.string.offers_yes, chosen.size)) }
    }
    if (ask) ConfirmName(model, chosen, chosen.sumOf { it.count }, id, name, { ask = false }) {
        ask = false
        model.give(chosen.map { it.id }, name)
        onDone()
    }
}

/** How far Studio is, or why there is nothing. */
@Composable
private fun How(model: Model, id: Long, none: Boolean, modifier: Modifier, onAgain: () -> Unit) {
    val s by model.offering.state.collectAsStateWithLifecycle()
    val now = s.now?.takeIf { s.person == id }
    var learn by remember { mutableStateOf(false) }
    LaunchedEffect(learn) { if (learn) { model.offering.watch(id, learn = true); learn = false } }
    Column(modifier, Arrangement.spacedBy(4.dp)) {
        when {
            s.trouble != null -> Row(verticalAlignment = Alignment.CenterVertically) {
                Small(stringResource(s.trouble!!), Modifier.weight(1f))
                TextButton(onAgain) { Text(stringResource(R.string.try_again)) }
            }
            now == null -> Small(stringResource(R.string.offers_asking))
            now.busy || learn -> {
                Small(if (now.of > 0) stringResource(R.string.offers_busy, now.seen, now.of) else stringResource(R.string.offers_asking))
                if (now.of > 0) LinearProgressIndicator({ (now.seen.toFloat() / now.of).coerceIn(0f, 1f) }, Modifier.fillMaxWidth()) else LinearProgressIndicator(Modifier.fillMaxWidth())
            }
            now.why == "learn" || now.why == "down" -> Row(verticalAlignment = Alignment.CenterVertically) {
                val down = now.why == "down"
                Small(stringResource(if (down) R.string.offers_down else R.string.offers_learn), Modifier.weight(1f))
                TextButton({ learn = true }) { Text(stringResource(if (down) R.string.try_again else R.string.offers_learn_start)) }
            }
            now.why != null -> Small(stringResource(when (now.why) {
                "install" -> R.string.offers_install
                "few" -> R.string.offers_few
                else -> R.string.offers_failed
            }))
            none -> Small(stringResource(R.string.offers_none))
        }
        if (now != null && now.missing > 0 && now.why == null) Small(stringResource(R.string.offers_missing, now.missing))
        if (s.person == id && s.last.isNotEmpty()) Row(verticalAlignment = Alignment.CenterVertically) {
            Small(stringResource(R.string.offers_refused, s.last.size), Modifier.weight(1f))
            TextButton({ model.offering.refuse(id, s.last, no = false) }) { Text(stringResource(R.string.named_undo)) }
        }
    }
}

/** On the page of a person, above the photos. */
@Composable
fun PersonOffers(model: Model, id: Long, name: String) {
    val studio by model.home.studio.collectAsStateWithLifecycle()
    val s by model.offering.state.collectAsStateWithLifecycle()
    if (studio == null || s.trouble == StudioTrouble.LIMITED.text) return
    var again by remember { mutableStateOf(0) }
    var open by rememberSaveable { mutableStateOf(true) }
    var picked by rememberSaveable(id) { mutableStateOf(emptyList<Long>()) }
    Watch(model, id, again)
    val (faces, about) = offered(model, id) ?: (emptyList<Face>() to emptyMap())
    Column(Modifier.fillMaxWidth().padding(12.dp, 6.dp).clip(RoundedCornerShape(16.dp)).background(MaterialTheme.colorScheme.surfaceContainer).padding(vertical = 8.dp), Arrangement.spacedBy(6.dp)) {
        if (faces.isNotEmpty()) Row(Modifier.fillMaxWidth().clickable { open = !open }.padding(horizontal = 14.dp), verticalAlignment = Alignment.CenterVertically) {
            Text(stringResource(R.string.offers, faces.size), Modifier.weight(1f), style = MaterialTheme.typography.titleSmall)
            if (open) TextButton({ model.pages += Page.Offers(id, name) }) { Text(stringResource(R.string.offers_all)) }
            Icon(painterResource(R.drawable.ic_next), stringResource(if (open) R.string.offers_close else R.string.offers_open), Modifier.size(20.dp).rotate(if (open) 270f else 90f), MaterialTheme.colorScheme.onSurfaceVariant)
        }
        if (open && faces.isNotEmpty()) LazyRow(contentPadding = PaddingValues(horizontal = 14.dp), horizontalArrangement = Arrangement.spacedBy(8.dp)) {
            // from the surest one; a long row would be endless, the rest is on its own page
            items(faces.sortedByDescending { about[it.id]?.sure == true }.take(30), key = { it.id }) { f ->
                Column(Modifier.size(84.dp, 104.dp), horizontalAlignment = Alignment.CenterHorizontally) {
                    OfferTile(model, f, about[f.id], f.id in picked, id, name) { picked = if (f.id in picked) picked - f.id else picked + f.id }
                    Small(stringResource(if (about[f.id]?.sure == true) R.string.offers_sure else R.string.offers_maybe))
                }
            }
        }
        val side = Modifier.padding(horizontal = 14.dp)
        if (open) Answers(model, id, name, faces.filter { it.id in picked }, side) { picked = emptyList() }
        How(model, id, faces.isEmpty(), side) { again++ }
    }
}

/** A face that has somebody else in some of its photos is not chosen by a tap, they have to be gone through first. */
@Composable
private fun OfferTile(model: Model, f: Face, about: app.homephotos.core.Offer?, on: Boolean, id: Long, name: String, onFlip: () -> Unit) {
    val look = { model.pages += if (f.count > 1) Page.Look(listOf(f.id), id, name) else Page.Viewer(listOf(f.sample), 0, Shelf.Library) }
    FaceTile(model, f, on, look, onFlip = if (about?.odd.isNullOrEmpty() || f.count < 2) onFlip else look)
}

/** All offers for the person, the sure ones apart from the others. */
@Composable
fun OffersScreen(model: Model, page: Page.Offers) = Column(Modifier.fillMaxSize()) {
    var again by remember { mutableStateOf(0) }
    var maybe by rememberSaveable { mutableStateOf(false) }
    var picked by rememberSaveable { mutableStateOf(emptyList<Long>()) }
    Watch(model, page.person, again)
    val (all, about) = offered(model, page.person) ?: (emptyList<Face>() to emptyMap())
    val (sure, others) = all.partition { about[it.id]?.sure == true }
    val shown = if (maybe || sure.isEmpty()) others else sure
    val chosen = shown.filter { it.id in picked }
    fun mixed(f: Face) = f.count > 1 && !about[f.id]?.odd.isNullOrEmpty()
    Header(stringResource(R.string.faces_title, page.name), model::back) { Everything(shown.filter { !mixed(it) }.map { it.id }, picked) { picked = it } }
    SyncStrip(model)
    if (sure.isNotEmpty() && others.isNotEmpty()) Row(Modifier.padding(12.dp, 0.dp), Arrangement.spacedBy(8.dp)) {
        FilterChip(!maybe, { maybe = false; picked = emptyList() }, { Text(stringResource(R.string.offers_sure_n, sure.size)) })
        FilterChip(maybe, { maybe = true; picked = emptyList() }, { Text(stringResource(R.string.offers_maybe_n, others.size)) })
    }
    How(model, page.person, all.isEmpty(), Modifier.padding(16.dp, 4.dp)) { again++ }
    FaceGrid(model, stringResource(R.string.offers_text, page.name), shown, { it.id in picked }, Modifier.weight(1f), page.person, page.name) { f ->
        if (mixed(f)) model.pages += Page.Look(listOf(f.id), page.person, page.name) else picked = if (f.id in picked) picked - f.id else picked + f.id
    }
    LookAll(model, chosen, page.person, page.name)
    Answers(model, page.person, page.name, chosen, Modifier.padding(16.dp, 8.dp).navigationBarsPadding()) { picked = emptyList() }
}
