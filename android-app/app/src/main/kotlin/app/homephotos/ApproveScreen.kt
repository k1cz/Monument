package app.homephotos

import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.BoxWithConstraints
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.navigationBarsPadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.Button
import androidx.compose.material3.FilledTonalButton
import androidx.compose.material3.LinearProgressIndicator
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.key
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.rotate
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.Dp
import androidx.compose.ui.unit.dp
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import app.homephotos.core.ApproveFailed
import app.homephotos.core.DeviceException
import app.homephotos.core.Item
import app.homephotos.core.Proposal
import app.homephotos.core.Proposals
import java.time.LocalDateTime
import java.time.ZoneOffset
import java.time.format.DateTimeFormatter
import java.time.format.FormatStyle
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.flow.update
import kotlinx.coroutines.launch
import kotlinx.coroutines.sync.Mutex
import kotlinx.coroutines.sync.withLock
import kotlinx.coroutines.withContext

/** Dates and turns that only wait for a yes. The next one is shown at once, and the answers are sent one after another. */
class Approving(private val home: Home, private val scope: CoroutineScope, private val trouble: (DeviceException) -> StudioTrouble, private val changed: suspend () -> Unit) {
    class Answer(val about: Proposal, val yes: Boolean) {
        /** The device cannot make a date empty again. */
        val final get() = yes && about is Proposal.Redated && about.undated
    }
    /** [line] is what still waits for an answer, [total] how many there were; [last] can be taken back once it is [saved]. */
    data class State(val line: List<Proposal>? = null, val total: Int = 0, val datesLeft: Int = 0, val turnsLeft: Int = 0, val down: Boolean = false, val last: Answer? = null, val saved: Boolean = false,
                     val trouble: Int? = null)
    private val _state = MutableStateFlow(State())
    val state = _state.asStateFlow()
    private val turn = Mutex()

    private fun serial() = home.pairing?.who?.serial.orEmpty()

    private fun why(e: DeviceException, back: Boolean = false) = if (e is ApproveFailed) when (e.why) {
        "old" -> R.string.shrink_old
        "empty" -> R.string.film_catalog
        "down" -> R.string.approve_down
        "changed" -> R.string.approve_changed
        "begun" -> R.string.approve_begun
        else -> if (back) R.string.approve_not_back else R.string.approve_refused
    } else trouble(e).text

    fun load() = scope.launch {
        val studio = home.studio.value ?: return@launch
        _state.value = State()
        try {
            val p = turn.withLock { withContext(Dispatchers.IO) { studio.proposals(serial()) } }
            _state.value = State(p.all, p.all.size, p.datesLeft, p.turnsLeft, p.down)
        } catch (e: DeviceException) {
            _state.update { it.copy(trouble = why(e)) }
        }
    }

    /** To the end of the line. */
    fun skip(p: Proposal) = _state.update { s -> s.copy(line = s.line.orEmpty() - p + p) }

    fun answer(p: Proposal, yes: Boolean) {
        val a = Answer(p, yes)
        _state.update { it.copy(line = it.line.orEmpty().filter { o -> o.id != p.id || o::class != p::class }, last = a, saved = false, trouble = null) }
        send(a, { _state.update { s -> if (s.last === a) s.copy(saved = true) else s } }) {
            _state.update { s -> s.copy(line = s.line.orEmpty() + p, last = s.last.takeIf { it !== a }) }
        }
    }

    fun undo() {
        val a = _state.value.last ?: return
        _state.update { it.copy(last = null, trouble = null) }
        send(a, { _state.update { s -> s.copy(line = listOf(a.about) + s.line.orEmpty()) } }, back = true) { }
    }

    private fun send(a: Answer, done: () -> Unit, back: Boolean = false, failed: () -> Unit) = scope.launch {
        val studio = home.studio.value ?: return@launch failed()
        try {
            turn.withLock { withContext(Dispatchers.IO) { if (back) studio.approveBack(a.about, a.yes, serial()) else studio.approve(a.about, a.yes, serial()) } }
            done()
            if (a.about is Proposal.Redated && (a.yes || back)) changed()      // a turn only waits in Studio so far
        } catch (e: DeviceException) {
            _state.update { it.copy(trouble = why(e, back)) }
            failed()
        }
    }
}

@Composable
fun ApproveScreen(model: Model) = Column(Modifier.fillMaxSize()) {
    val s by model.approving.state.collectAsStateWithLifecycle()
    LaunchedEffect(Unit) { model.approving.load() }
    Header(stringResource(R.string.approve), model::back)
    val line = s.line
    s.trouble?.let { Text(stringResource(it), Modifier.padding(16.dp, 4.dp), MaterialTheme.colorScheme.error, style = MaterialTheme.typography.bodyMedium) }
    if (line == null) {
        if (s.trouble == null) Small(stringResource(R.string.approve_looking), Modifier.padding(16.dp, 8.dp))
        if (s.trouble == null) LinearProgressIndicator(Modifier.fillMaxWidth().padding(16.dp, 8.dp))
        else OutlinedButton({ model.approving.load() }, Modifier.padding(16.dp, 4.dp)) { Text(stringResource(R.string.try_again)) }
        return@Column
    }
    val now = line.firstOrNull { !(s.down && it is Proposal.Redated) }
    if (now == null) Column(Modifier.weight(1f).padding(16.dp), Arrangement.spacedBy(10.dp)) {
        Text(stringResource(if (line.isNotEmpty()) R.string.approve_down else if (s.total > 0) R.string.approve_done else R.string.approve_none), style = MaterialTheme.typography.titleMedium)
        if (s.datesLeft + s.turnsLeft > 0) Small(stringResource(R.string.approve_other, s.datesLeft, s.turnsLeft))
    } else {
        Small(stringResource(R.string.approve_count, s.total - line.size + 1, s.total), Modifier.padding(16.dp, 0.dp))
        key(now) { Look(model, now, Modifier.weight(1f)) }
    }
    s.last?.let { a ->
        Row(Modifier.fillMaxWidth().padding(16.dp, 0.dp), Arrangement.SpaceBetween, Alignment.CenterVertically) {
            Small(stringResource(if (!a.yes) R.string.approve_kept else if (a.about is Proposal.Turned) R.string.approve_turning else R.string.approve_dated))
            if (!a.final) TextButton(model.approving::undo, enabled = s.saved) { Text(stringResource(R.string.named_undo)) }
        }
    }
    if (now != null) Row(Modifier.fillMaxWidth().padding(16.dp, 4.dp, 16.dp, 12.dp).navigationBarsPadding(), Arrangement.spacedBy(8.dp)) {
        // two quick taps must not decide about the next photo as well
        var ready by remember(now) { mutableStateOf(false) }
        LaunchedEffect(now) { kotlinx.coroutines.delay(400); ready = true }
        val turned = now is Proposal.Turned
        OutlinedButton({ model.approving.answer(now, false) }, Modifier.weight(1f), enabled = ready) { Text(stringResource(R.string.approve_no)) }
        FilledTonalButton({ model.approving.skip(now) }, enabled = ready && line.size > 1) { Text(stringResource(R.string.skip)) }
        Button({ model.approving.answer(now, true) }, Modifier.weight(1f), enabled = ready) { Text(stringResource(if (turned) R.string.approve_turn else R.string.approve_date)) }
    }
}

@Composable
private fun Look(model: Model, p: Proposal, modifier: Modifier) {
    val found by read(model, p.id) { l -> l.catalog.item(p.id) to (p as? Proposal.Redated)?.like?.let(l.catalog::item) }
    val (item, like) = found ?: (null to null)
    Column(modifier.fillMaxWidth().verticalScroll(rememberScrollState()).padding(16.dp, 8.dp), Arrangement.spacedBy(10.dp)) {
        when (p) {
            is Proposal.Redated -> {
                Text(stringResource(if (p.rough) R.string.approve_is_about else R.string.approve_is_from, whenIs(p.to, p.timed)), style = MaterialTheme.typography.titleMedium)
                Small(listOfNotNull(item?.name, if (p.undated) stringResource(R.string.approve_undated) else stringResource(R.string.approve_was, whenIs(p.from!!, true))).joinToString(" · "))
                Shown(model, item, 320.dp)
                Small(stringResource(if (p.like != null) R.string.approve_by_photo else R.string.approve_by_name))
                if (like != null) Shown(model, like, 220.dp)
            }
            is Proposal.Turned -> {
                Text(stringResource(R.string.approve_turned), style = MaterialTheme.typography.titleMedium)
                Shown(model, item, 340.dp, p.degrees)
                Text(stringResource(R.string.approve_now), fontWeight = FontWeight.SemiBold, style = MaterialTheme.typography.bodyMedium)
                Shown(model, item, 180.dp)
            }
        }
    }
}

/** The whole photo in a square, so that it fits also when it is turned. */
@Composable
private fun Shown(model: Model, item: Item?, most: Dp, degrees: Int = 0) = BoxWithConstraints(Modifier.fillMaxWidth(), Alignment.Center) {
    val context = LocalContext.current
    val device = model.home.link.collectAsStateWithLifecycle().value?.device
    val side = minOf(maxWidth, most)
    if (item != null && device != null) Picture(remember(item.id, item.version, device) { preview(context, device, item) }, item.name, Modifier.size(side).rotate(degrees.toFloat()), ContentScale.Fit)
    else androidx.compose.foundation.layout.Box(Modifier.size(side))
}

@Composable
private fun whenIs(wall: Long, timed: Boolean): String {
    val at = LocalDateTime.ofEpochSecond(wall, 0, ZoneOffset.UTC)
    return (if (timed) DateTimeFormatter.ofLocalizedDateTime(FormatStyle.LONG, FormatStyle.SHORT) else DateTimeFormatter.ofLocalizedDate(FormatStyle.LONG)).withLocale(locale()).format(at)
}
