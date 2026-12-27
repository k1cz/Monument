package app.homephotos

import android.os.Build
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.Button
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.unit.dp
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import app.homephotos.core.Computer
import app.homephotos.core.DeviceException
import app.homephotos.core.Journal
import app.homephotos.core.OtherLibrary
import app.homephotos.core.Studio
import app.homephotos.core.StudioPairing
import app.homephotos.core.search
import com.journeyapps.barcodescanner.ScanContract
import com.journeyapps.barcodescanner.ScanOptions
import java.net.SocketException
import java.net.SocketTimeoutException
import java.util.Locale
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.channels.Channel
import kotlinx.coroutines.delay
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import kotlinx.coroutines.withTimeoutOrNull

/** Where found photos come from: the catalog in the phone, or Studio by what is written, said or seen in them. */
enum class Source(val title: Int) {
    PHONE(R.string.source_phone), TEXT(R.string.source_text), SAID(R.string.source_said), LOOK(R.string.source_look)
}

/** Answers of Studio to [words]; it sends numbers of photos, the pictures come from the device as always. */
data class Asked(val words: String = "", val text: List<Long> = emptyList(), val said: List<Long> = emptyList(), val look: List<Long> = emptyList(),
                 val years: Set<Int> = emptySet(), val waiting: Boolean = false, val trouble: StudioTrouble? = null) {
    fun of(source: Source): List<Long>? = when (source) {
        Source.PHONE -> null
        Source.TEXT -> text
        Source.SAID -> said
        Source.LOOK -> look
    }
}

enum class StudioTrouble(val text: Int) {
    SILENT(R.string.studio_silent), DROPPED(R.string.studio_dropped), OTHER(R.string.studio_other), FAILED(R.string.studio_failed), LIMITED(R.string.studio_limited), BAD_CODE(R.string.studio_bad_code)
}

/** Everything the app wants from Studio. */
class Asking(private val home: Home, private val scope: CoroutineScope) {
    private val _state = MutableStateFlow(Asked())
    val state = _state.asStateFlow()

    /** Null until Studio says how it is. */
    data class Health(val working: Boolean = false, val trouble: StudioTrouble? = null, val describes: Boolean? = null, /** Studio shares all that it could. */ val shares: Boolean = true,
                      val lost: Lost? = null)
    private val _health = MutableStateFlow(Health())
    val health = _health.asStateFlow()

    /** Belongs to the search field: a new word cancels the question about the one before. */
    suspend fun about(words: String) {
        val studio = home.studio.value ?: return
        if (words.isEmpty() || _state.value.run { this.words == words && !waiting && trouble == null }) return
        delay(500)      // the computer is not asked about half-written words
        _state.value = Asked(words, waiting = true)
        try {
            // texts are here at once, comparing with a description takes longer
            val heard = withContext(Dispatchers.IO) { studio.find(words) }
            _state.value = Asked(words, heard.text, heard.said, years = heard.years, waiting = true)
            val look = withContext(Dispatchers.IO) { studio.look(words, Locale.getDefault().language) }
            _state.value = _state.value.copy(look = look, waiting = false)
        } catch (e: DeviceException) {
            _state.value = _state.value.copy(waiting = false, trouble = trouble(e))
        }
    }

    fun trouble(e: DeviceException) = when {
        e is OtherLibrary -> StudioTrouble.OTHER
        e.status == 0 -> StudioTrouble.SILENT
        e.status == 401 -> StudioTrouble.DROPPED
        e.status == 403 -> StudioTrouble.LIMITED
        else -> StudioTrouble.FAILED
    }.also { home.journal.add("Studio: $it, " + if (e.status > 0) "HTTP ${e.status}" else Journal.brief(e.cause ?: e)) }

    /** [tried] did not let the phone in. [near] says whether the phone is in the same network, null when it is in none. */
    class Lost(val tried: String, val near: Boolean?)

    /** Only when there was no connection at all; a wrong key or a broken answer is another matter. */
    private fun lost(e: DeviceException, to: Computer?): Lost? {
        if (to == null || e.status != 0 || e.cause !is SocketException && e.cause !is SocketTimeoutException) return null
        val here = home.networks()
        return Lost(to.hosts.joinToString { "$it:${to.port}" }, if (here.isEmpty()) null else to.hosts.any { it.substringBeforeLast('.') in here })
    }

    private fun work(to: () -> Computer? = { home.studio.value?.pairing?.computer }, what: () -> Health) = scope.launch(Dispatchers.IO) {
        _health.value = Health(working = true)
        _health.value = try {
            what()
        } catch (e: DeviceException) {
            Health(trouble = trouble(e), lost = lost(e, to()))
        }
    }

    private fun serial() = home.pairing?.who?.serial.orEmpty()

    private fun ask(studio: Studio) = Health(describes = studio.describes(serial()), shares = home.share(studio))

    fun check() = work { home.studio.value?.let(::ask) ?: Health() }

    /** Runs while the app is on the screen. What was chosen meanwhile, or while the computer was off, gets there the next time. */
    suspend fun keepSharing() {
        var silent = 0
        while (true) {
            val studio = home.studio.value
            if (studio != null) silent = withContext(Dispatchers.IO) {
                if (home.networks().isEmpty()) return@withContext silent
                try {
                    home.share(studio)
                    0
                } catch (e: DeviceException) {
                    if (silent == 0) trouble(e)     // written down once
                    silent + 1
                }
            }
            // a computer that is off is not asked every minute, but a change made here is tried at once
            withTimeoutOrNull(minOf(60_000L * (silent + 1), 600_000L)) { hurry.receive() }
        }
    }

    private val hurry = Channel<Unit>(Channel.CONFLATED)
    fun shareNow() {
        hurry.trySend(Unit)
    }

    fun join(text: String) {
        val (computer, code) = fromStudioCode(text) ?: run {
            home.journal.add("Studio: the scanned code is not from Studio")
            _health.value = Health(trouble = StudioTrouble.BAD_CODE)
            return
        }
        work({ computer }) {
            val p = try {
                Studio.join(computer, code, "${Build.MANUFACTURER} ${Build.MODEL}", serial())
            } catch (e: DeviceException) {
                if (e.status == 403) {
                    home.journal.add("Studio: the code was used already or is too old")
                    return@work Health(trouble = StudioTrouble.BAD_CODE)
                }
                throw e
            }
            home.setStudio(p)
            _state.value = Asked()
            ask(Studio(p))
        }
    }

    /** The router may have given the computer another address, it is recognized by its key. */
    fun findAgain() = work {
        val p = home.studio.value?.pairing ?: return@work Health()
        val hosts = search(home.networks(), p.computer.port, p.computer.fingerprint, Studio.HELLO).keys
        if (hosts.isEmpty()) {
            home.journal.add("Studio: not found in the network")
            return@work Health(trouble = StudioTrouble.SILENT)
        }
        home.setStudio(StudioPairing(p.computer.copy(hosts = (hosts + p.computer.hosts).distinct().take(4)), p.key))
        home.studio.value?.let(::ask) ?: Health()
    }

    fun leave() {
        home.setStudio(null)
        _state.value = Asked()
        _health.value = Health()
    }
}

@Composable
fun StudioScreen(model: Model) = Column {
    val studio by model.home.studio.collectAsStateWithLifecycle()
    val alone = model.home.link.collectAsStateWithLifecycle().value == null
    val health by model.asking.health.collectAsStateWithLifecycle()
    var leave by remember { mutableStateOf(false) }
    val prompt = stringResource(R.string.pair_scan_prompt)
    val scan = rememberLauncherForActivityResult(ScanContract()) { r -> r.contents?.let(model.asking::join) }
    LaunchedEffect(Unit) { if (studio != null) model.asking.check() }
    Header(stringResource(R.string.studio), model::back)
    Column(Modifier.fillMaxSize().verticalScroll(rememberScrollState()).padding(24.dp, 12.dp), Arrangement.spacedBy(14.dp)) {
        Text(stringResource(if (alone) R.string.studio_text_alone else R.string.studio_text))
        Text(stringResource(R.string.studio_how), color = MaterialTheme.colorScheme.onSurfaceVariant)
        if (studio == null) Button({
            scan.launch(ScanOptions().setDesiredBarcodeFormats(ScanOptions.QR_CODE).setPrompt(prompt).setBeepEnabled(false).setOrientationLocked(false))
        }, enabled = !health.working) { Text(stringResource(R.string.pair_scan)) }
        if (health.working) CircularProgressIndicator(Modifier.size(28.dp))
        health.trouble?.let { Text(stringResource(it.text), color = MaterialTheme.colorScheme.error) }
        health.lost?.let {
            Text(stringResource(R.string.studio_tried, it.tried))
            Text(stringResource(when (it.near) {
                null -> R.string.studio_no_wifi
                false -> R.string.studio_far
                true -> R.string.studio_blocked
            }), color = MaterialTheme.colorScheme.onSurfaceVariant)
        }
        health.describes?.let { Text(stringResource(if (it) R.string.studio_ready else if (alone) R.string.studio_no_ai else R.string.studio_no_look), color = MaterialTheme.colorScheme.primary) }
        if (health.describes != null && !health.shares) Text(stringResource(R.string.studio_old))
        if (studio != null) Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
            if (health.trouble == StudioTrouble.SILENT) OutlinedButton({ model.asking.findAgain() }, enabled = !health.working) { Text(stringResource(R.string.pair_find)) }
            else OutlinedButton({ model.asking.check() }, enabled = !health.working) { Text(stringResource(R.string.try_again)) }
            TextButton({ leave = true }) { Text(stringResource(R.string.disconnect)) }
        }
    }
    if (leave) AlertDialog({ leave = false }, title = { Text(stringResource(R.string.disconnect)) }, text = { Text(stringResource(R.string.studio_leave)) },
        confirmButton = { TextButton({ leave = false; model.asking.leave() }) { Text(stringResource(R.string.disconnect)) } },
        dismissButton = { TextButton({ leave = false }) { Text(stringResource(R.string.cancel)) } })
}
