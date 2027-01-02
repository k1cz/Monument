package app.homephotos

import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.Button
import androidx.compose.material3.LinearProgressIndicator
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.State
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.produceState
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.res.pluralStringResource
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import app.homephotos.core.Actions
import app.homephotos.core.DeviceException
import app.homephotos.core.Face
import app.homephotos.core.Guess
import app.homephotos.core.Journal
import java.time.LocalDate
import java.time.LocalDateTime
import java.time.ZoneOffset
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
 * Names given to faces. The device can't take a name back at once, so each one waits here for a moment, and until then it can be taken back with nothing
 * sent. [send] makes the change and says how it went.
 */
class Naming(private val scope: CoroutineScope, private val send: suspend (Actions.() -> Int) -> Unit, private val open: (Page) -> Unit) {
    /** [back] is where to go when it is taken back. */
    class Named(val name: String, val faces: Set<Long>, val group: Long?, val back: Page?, val what: Actions.() -> Int)

    /** What is not to be offered now, because it has just got a name. */
    data class Away(val faces: Set<Long> = emptySet(), val groups: Set<Long> = emptySet())

    private val _last = MutableStateFlow<Named?>(null)
    /** What can still be taken back. */
    val last = _last.asStateFlow()
    private val _away = MutableStateFlow(Away())
    val away = _away.asStateFlow()
    /** How long a name can be taken back. */
    var patience = 10_000L
    private var wait: Job? = null
    private val turn = Mutex()      // two names at once could make one person twice

    fun give(name: String, faces: Collection<Long>, group: Long? = null, back: Page? = null, what: Actions.() -> Int) {
        now()
        val n = Named(name, faces.toSet(), group, back, what)
        _away.update { Away(it.faces + n.faces, it.groups + setOfNotNull(group)) }
        _last.value = n
        wait = scope.launch(Dispatchers.IO) {
            delay(patience)
            save(n)
        }
    }

    /** Waits no more, e.g. when the app leaves the screen. */
    fun now() = _last.value?.let(::save)

    private fun save(n: Named) {
        if (!_last.compareAndSet(n, null)) return
        scope.launch(Dispatchers.IO) {
            turn.withLock { send(n.what) }
            done(n)
        }
    }

    fun undo() {
        val n = _last.value ?: return
        if (!_last.compareAndSet(n, null)) return
        wait?.cancel()
        done(n)
        n.back?.let(open)
    }

    private fun done(n: Named) = _away.update { Away(it.faces - n.faces, it.groups - setOfNotNull(n.group)) }
}

/** The last name that was given, for as long as it can be taken back. */
@Composable
fun NamedBar(model: Model, modifier: Modifier = Modifier) {
    val last by model.naming.last.collectAsStateWithLifecycle()
    val n = last ?: return
    WaitingBar(n, pluralStringResource(R.plurals.named, n.faces.size, n.faces.size, n.name), model.naming.patience, model.naming::undo, modifier)
}

/** What is about to be sent, and how long it can still be taken back. */
@Composable
internal fun WaitingBar(what: Any, text: String, patience: Long, onUndo: () -> Unit, modifier: Modifier = Modifier) {
    Surface(modifier.padding(12.dp).fillMaxWidth(), MaterialTheme.shapes.medium, MaterialTheme.colorScheme.inverseSurface, shadowElevation = 6.dp) {
        Column {
            Row(Modifier.padding(16.dp, 4.dp, 4.dp, 4.dp), Arrangement.spacedBy(8.dp), Alignment.CenterVertically) {
                Text(text, Modifier.weight(1f), style = MaterialTheme.typography.bodyMedium)
                TextButton(onUndo) { Text(stringResource(R.string.named_undo), color = MaterialTheme.colorScheme.inversePrimary) }
            }
            Left(what, patience)
        }
    }
}

@Composable
private fun Left(n: Any, patience: Long) {
    var left by remember(n) { mutableIntStateOf(20) }
    LaunchedEffect(n) {
        while (left > 0) {
            delay(patience / 20)
            left--
        }
    }
    LinearProgressIndicator({ left / 20f }, Modifier.fillMaxWidth(), color = MaterialTheme.colorScheme.inversePrimary)
}

/** Asks once more before the faces get the name: who it is, from when the photos are, and what can't be taken back later. */
@Composable
fun ConfirmName(model: Model, faces: List<Face>, photos: Int, person: Long?, name: String, onDismiss: () -> Unit, onYes: () -> Unit) {
    val known by read(model, person) { l -> person?.let { l.catalog.near(it, middle(faces)) } }
    AlertDialog(onDismiss, title = { Text(stringResource(if (person == null) R.string.name_ask_new else R.string.name_ask, name)) }, text = {
        Column(verticalArrangement = Arrangement.spacedBy(12.dp)) {
            // what gets the name, next to the person who is known already
            Row(horizontalArrangement = Arrangement.spacedBy(8.dp), verticalAlignment = Alignment.CenterVertically) {
                few(faces).forEach { f -> Dated(model, f) }
            }
            known?.let { f ->
                Text(stringResource(R.string.name_known, name), style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
                Dated(model, f)
            }
            val years = faces.mapNotNull { it.year }
            Text(pluralStringResource(R.plurals.name_photos, photos, photos) +
                if (years.isEmpty()) "" else ", " + if (years.min() == years.max()) "${years.min()}" else stringResource(R.string.name_years, years.min(), years.max()))
            Text(stringResource(if (person == null) R.string.name_after_new else R.string.name_after), color = MaterialTheme.colorScheme.onSurfaceVariant, style = MaterialTheme.typography.bodySmall)
        }
    }, confirmButton = { Button(onYes) { Text(stringResource(R.string.name_save)) } }, dismissButton = { TextButton(onDismiss) { Text(stringResource(R.string.back)) } })
}

@Composable
private fun Dated(model: Model, face: Face) = Column(horizontalAlignment = Alignment.CenterHorizontally, verticalArrangement = Arrangement.spacedBy(2.dp)) {
    FacePicture(model, face, Modifier.size(56.dp).clip(CircleShape))
    Text(face.year?.toString() ?: "", style = MaterialTheme.typography.labelSmall, maxLines = 1, overflow = TextOverflow.Clip)
}

/** The first and the last one in time and two in between. */
private fun few(faces: List<Face>): List<Face> = faces.sortedBy { it.sample.shot ?: Long.MAX_VALUE }.let { all -> if (all.size <= 4) all else List(4) { all[it * (all.size - 1) / 3] } }

/** The time in the middle, to compare the faces with others from about then. */
fun middle(faces: List<Face>): Long? = faces.mapNotNull { it.sample.shot }.sorted().let { it.getOrNull(it.size / 2) }

val Face.year: Int? get() = sample.shot?.let { LocalDateTime.ofEpochSecond(it, 0, ZoneOffset.UTC).year }

/** "2019, 7 years ago" */
@Composable
fun ago(year: Int): String {
    val years = LocalDate.now().year - year
    return if (years < 1) "$year" else "$year, " + pluralStringResource(R.plurals.years_ago, years, years).replaceFirstChar(Char::lowercase)
}

/** Who the faces could be by Studio; null for as long as nothing is known, also when the computer is off or can't tell. */
@Composable
fun guess(model: Model, faces: List<Long>): State<Guess?> {
    val studio by model.home.studio.collectAsStateWithLifecycle()
    return produceState<Guess?>(null, studio, faces) {
        value = null
        val with = studio ?: return@produceState
        if (faces.isEmpty()) return@produceState
        try {
            repeat(120) {
                val g = withContext(Dispatchers.IO) { with.who(faces, model.home.pairing?.who?.serial.orEmpty()) } ?: return@produceState
                if (g.ready) value = g
                if (!g.ready || !g.busy) return@produceState
                delay(1000)
            }
        } catch (e: DeviceException) {
            model.home.journal.add("Who it could be: ${Journal.brief(e)}")
        }
    }
}
