package app.homephotos

import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.Icon
import androidx.compose.material3.LinearProgressIndicator
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.unit.dp
import androidx.lifecycle.Lifecycle
import androidx.lifecycle.compose.LocalLifecycleOwner
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import androidx.lifecycle.repeatOnLifecycle
import app.homephotos.core.Chore
import app.homephotos.core.Chores
import app.homephotos.core.DeviceException
import kotlin.math.roundToInt
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.delay
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.flow.update
import kotlinx.coroutines.withContext

/** What Studio works on. It says so from its memory, neither its disk nor the device is bothered by the question. */
class Watching(private val home: Home, private val trouble: (DeviceException) -> StudioTrouble) {
    /** With [old] Studio does not know how to tell. */
    data class State(val now: Chores? = null, val trouble: StudioTrouble? = null, val old: Boolean = false)
    private val _state = MutableStateFlow(State())
    val state = _state.asStateFlow()

    /** Runs while it is on the screen. */
    suspend fun watch() {
        while (true) {
            val studio = home.studio.value ?: return
            try {
                val now = withContext(Dispatchers.IO) { studio.chores(home.pairing?.who?.serial.orEmpty()) }
                _state.value = State(now)
                delay(if (now.all.any { it.running }) 3000 else 8000)
            } catch (e: DeviceException) {
                if (e.status == 404) {
                    _state.value = State(old = true)
                    return
                }
                // a computer that is off is written down once
                _state.update { State(trouble = it.trouble ?: trouble(e)) }
                delay(15_000)
            }
        }
    }
}

private fun title(kind: String) = when (kind) {
    "compress" -> R.string.chore_compress
    "replace" -> R.string.chore_replace
    "turn" -> R.string.chore_turn
    "fix" -> R.string.chore_fix
    "copy" -> R.string.chore_copy
    "backup" -> R.string.chore_backup
    "phone" -> R.string.chore_phone
    "index" -> R.string.chore_index
    "scan" -> R.string.chore_scan
    "motion" -> R.string.chore_motion
    "check" -> R.string.chore_check
    "export" -> R.string.chore_export
    "film" -> R.string.chore_film
    "repair" -> R.string.chore_repair
    "edit" -> R.string.chore_edit
    "kinds" -> R.string.chore_kinds
    "people" -> R.string.chore_people
    "install" -> R.string.chore_install
    else -> R.string.chore_other
}

/** Why it does not go on, if it does not. */
@Composable
private fun why(c: Chore): String? {
    val minutes = c.until?.toFloatOrNull()?.let { maxOf(1, (it / 60).roundToInt()) }
    return when {
        c.stuck || c.why == "down" -> stringResource(R.string.chore_down)
        c.running -> null
        c.why == "restart" -> stringResource(R.string.chore_restart)
        c.why == "rest" -> stringResource(R.string.chore_rest, minutes ?: 1)
        c.why == "halted" -> stringResource(R.string.chore_halted)
        c.why == "night" -> c.until?.let { stringResource(R.string.chore_night, it) } ?: stringResource(R.string.chore_night_any)
        c.why == "phone" -> stringResource(R.string.chore_after_phone)
        c.why == "settle" -> stringResource(R.string.chore_settle, minutes ?: 1)
        c.why == "offline" -> stringResource(R.string.chore_offline)
        c.why == "next" -> stringResource(R.string.chore_next)
        else -> null
    }
}

@Composable
private fun words(c: Chore) = listOfNotNull(
    c.total?.takeIf { it > 0 }?.let { stringResource(R.string.chore_of, c.done ?: 0, it) },
    c.part?.takeIf { c.running }?.let { "${(100 * it).toInt()} %" },
    c.left?.let { stringResource(R.string.chore_left, it) },
    c.waiting.takeIf { it > 0 }?.let { stringResource(R.string.in_queue, it) },
    why(c)).joinToString(" · ")

/** One line about Studio with a way to the rest. Nothing when Studio is older than this. */
@Composable
fun ChoresCard(model: Model) {
    val s by model.watching.state.collectAsStateWithLifecycle()
    Watch(model)
    val now = s.now
    if (s.old || s.trouble == StudioTrouble.LIMITED || now == null && s.trouble == null) return
    val main = now?.all?.run { firstOrNull { it.running && !it.stuck } ?: firstOrNull() }
    Row(Modifier.fillMaxWidth().clip(RoundedCornerShape(16.dp)).background(MaterialTheme.colorScheme.surfaceContainer).clickable { model.pages += Page.Chores }.padding(16.dp, 12.dp),
        Arrangement.spacedBy(14.dp), Alignment.CenterVertically) {
        Icon(painterResource(R.drawable.ic_computer), null, Modifier.size(22.dp), MaterialTheme.colorScheme.primary)
        Column(Modifier.weight(1f), Arrangement.spacedBy(4.dp)) {
            Text(stringResource(R.string.chores), style = MaterialTheme.typography.titleSmall)
            Small(when {
                now == null -> stringResource(s.trouble!!.text)
                main == null -> stringResource(R.string.chores_none)
                else -> listOf(stringResource(title(main.kind)), words(main)).filter { it.isNotEmpty() }.joinToString(": ")
            })
            if (main?.running == true) main.part?.let { part -> LinearProgressIndicator({ part }, Modifier.fillMaxWidth()) }
            if (now != null && now.waiting > 0) Small(stringResource(R.string.chores_waiting, now.waiting))
        }
        Icon(painterResource(R.drawable.ic_next), null, Modifier.size(20.dp), MaterialTheme.colorScheme.onSurfaceVariant)
    }
}

@Composable
private fun Watch(model: Model) {
    val owner = LocalLifecycleOwner.current
    LaunchedEffect(Unit) { owner.repeatOnLifecycle(Lifecycle.State.STARTED) { model.watching.watch() } }
}

@Composable
fun ChoresScreen(model: Model) = Column {
    val s by model.watching.state.collectAsStateWithLifecycle()
    Watch(model)
    Header(stringResource(R.string.chores), model::back)
    val now = s.now ?: return@Column Empty(stringResource(if (s.old) R.string.shrink_old else s.trouble?.text ?: R.string.chores_asking))
    LazyColumn(contentPadding = PaddingValues(12.dp), verticalArrangement = Arrangement.spacedBy(10.dp)) {
        item { Text(stringResource(if (now.waiting > 0) R.string.chores_waiting else R.string.chores_nothing_waits, now.waiting), Modifier.padding(4.dp), style = MaterialTheme.typography.titleMedium) }
        if (now.down) item { Text(stringResource(R.string.chores_down), Modifier.padding(4.dp, 0.dp), MaterialTheme.colorScheme.error) }
        if (now.all.isEmpty()) item { Small(stringResource(R.string.chores_none), Modifier.padding(4.dp, 0.dp)) }
        items(now.all) { c ->
            Column(Modifier.fillMaxWidth().clip(RoundedCornerShape(16.dp)).background(MaterialTheme.colorScheme.surfaceContainer).padding(16.dp, 12.dp), Arrangement.spacedBy(6.dp)) {
                Text(stringResource(title(c.kind)), style = MaterialTheme.typography.titleSmall)
                words(c).takeIf { it.isNotEmpty() }?.let { Small(it) }
                if (c.running) c.part?.let { part -> LinearProgressIndicator({ part }, Modifier.fillMaxWidth()) } ?: LinearProgressIndicator(Modifier.fillMaxWidth())
            }
        }
        item { Small(stringResource(R.string.chores_text), Modifier.padding(4.dp)) }
    }
}
