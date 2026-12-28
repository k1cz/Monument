package app.homephotos

import android.os.Build
import android.os.Environment
import android.os.StatFs
import android.text.format.Formatter
import androidx.annotation.RequiresApi
import androidx.compose.foundation.background
import androidx.compose.foundation.combinedClickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.aspectRatio
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.navigationBarsPadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.lazy.grid.GridCells
import androidx.compose.foundation.lazy.grid.LazyVerticalGrid
import androidx.compose.foundation.lazy.grid.itemsIndexed
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.Button
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.FilterChip
import androidx.compose.material3.Icon
import androidx.compose.material3.LinearProgressIndicator
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateMapOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.res.pluralStringResource
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.selected
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.unit.dp
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import app.homephotos.core.DeviceException
import app.homephotos.core.Leaving
import app.homephotos.core.Local
import app.homephotos.core.LocalFile
import app.homephotos.core.Mark
import app.homephotos.core.Proof
import app.homephotos.core.Shelf
import app.homephotos.core.State
import app.homephotos.core.Stopped
import app.homephotos.core.isVideo
import app.homephotos.core.item
import java.time.ZonedDateTime
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.Job
import kotlinx.coroutines.isActive
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext

/** Freeing room in the phone: what is selected, and what the comparison with the device said. It goes on while another page is open. */
class Room(private val home: Home, private val scope: CoroutineScope, private val say: (Int) -> Unit) {
    class Proved(val proof: Proof, val id: Long, val last: Boolean, val at: Long)

    enum class Show { ALL, VIDEOS, PHOTOS, SMALLER, FULL }

    var months by mutableStateOf(3)
    var show by mutableStateOf(Show.ALL)
    /** Studio did not answer, so videos replaced by a smaller version there may be missing from the offer. */
    var deaf by mutableStateOf(false)
        private set
    var picked by mutableStateOf(emptySet<String>())
    /** By address, size and time of change of the file. */
    val proofs = mutableStateMapOf<String, Proved>()
    /** How many of how many are compared. */
    var progress by mutableStateOf<Pair<Int, Int>?>(null)
        private set
    /** Files that passed the last look, for which the system is to be asked. */
    var leaving by mutableStateOf<List<String>?>(null)
    var trashed by mutableStateOf(emptyList<String>())
    private var job: Job? = null

    fun stop() = job?.cancel()

    /** Asks Studio which videos of the phone it has replaced by a smaller version. */
    fun learn(link: Link) {
        val new = link.freeing.learn(home.phone.files())
        deaf = new == null
        if (new == true) home.changed()
    }

    fun compare(files: List<LocalFile>) = work {
        progress = 0 to files.size
        home.alone { link ->
            var n = 0
            link.freeing.prove(files, { !isActive || home.isLeaving }) { l, proof ->
                proofs[l.file.mark] = Proved(proof, l.id, l.last, System.currentTimeMillis())
                if (proof != Proof.HERE) picked -= l.file.key
                progress = ++n to files.size
            }
            home.journal.add("Free up space: compared $n files, ${files.count { proofs[it.mark]?.proof == Proof.HERE }} can go")
        } ?: say(R.string.room_busy)
    }

    /** After the user has confirmed them. An old comparison is not believed. */
    fun lastLook(files: List<LocalFile>) = work {
        val limit = System.currentTimeMillis() - VALID
        val proved = files.mapNotNull { f -> proofs[f.mark]?.takeIf { it.proof == Proof.HERE && it.at > limit }?.let { Leaving(f, it.id, it.last) } }
        val still = home.alone { it.freeing.still(proved) } ?: return@work say(R.string.room_busy)
        if (still.size == files.size) leaving = still.map { it.key }
        else {
            val keep = still.mapTo(HashSet()) { it.key }
            files.filter { it.key !in keep }.forEach { proofs.remove(it.mark) }
            say(R.string.room_late)
        }
    }

    private fun work(what: CoroutineScope.() -> Unit) {
        if (job?.isActive == true) return
        job = scope.launch(Dispatchers.IO) {
            try {
                what()
            } catch (_: Stopped) {
                // what was compared so far stays
            } catch (e: DeviceException) {
                home.journal.add("Free up space: ended, " + if (e.status > 0) "HTTP ${e.status}" else "no answer")
                say(R.string.room_broke)
            } finally {
                progress = null
            }
        }
    }

    companion object {
        const val VALID = 30 * 60_000L
        /** Each file takes a few seconds, and more would not fit in one request to the system. */
        const val MOST = 200
    }
}

private val LocalFile.mark get() = "$key $size $modified"

/**
 * Photos and videos that the device has had for some time, to be deleted from the phone. The way there has four steps: the user selects them,
 * the app compares their content with the device, the user confirms, and the system asks once more and keeps them in its trash.
 */
@Composable
fun FreeingScreen(model: Model) = Column {
    val r = model.room
    val context = LocalContext.current
    LaunchedEffect(Unit) { model.home.phone.changes.collect { model.home.changed() } }
    val link by model.home.link.collectAsStateWithLifecycle()
    LaunchedEffect(link) { link?.let { withContext(Dispatchers.IO) { r.learn(it) } } }
    val access = model.home.phone.access()
    val offered by read(model, r.months) { link ->
        val before = ZonedDateTime.now().minusMonths(r.months.toLong()).toEpochSecond()
        (link.freeing.offer(model.home.phone.files(), before).sortedByDescending { it.file.size }) to link.freeing.ready
    }
    val shown = offered?.first.orEmpty().filter {
        when (r.show) {
            Room.Show.ALL -> true
            Room.Show.VIDEOS -> it.file.isVideo
            Room.Show.PHOTOS -> !it.file.isVideo
            Room.Show.SMALLER -> it.last
            Room.Show.FULL -> it.file.isVideo && !it.last
        }
    }
    val picked = shown.filter { it.file.key in r.picked }.map { it.file }     // what a filter hides is never deleted
    fun size(bytes: Long) = Formatter.formatShortFileSize(context, bytes)

    Header(stringResource(R.string.room), model::back) {
        if (picked.isNotEmpty()) Action(R.drawable.ic_close, R.string.cancel) { r.picked = emptySet() }
        val some = shown.filter { !it.last || r.show == Room.Show.SMALLER }.take(Room.MOST)      // elsewhere the last copies in full quality are chosen one by one
        if (some.any { it.file.key !in r.picked }) TextButton({ r.picked += some.mapTo(HashSet()) { it.file.key } }) { Text(stringResource(R.string.room_all, some.size)) }
    }
    @Composable
    fun Note(text: String, color: Color = MaterialTheme.colorScheme.onSurfaceVariant) =
        Text(text, Modifier.padding(12.dp, 0.dp, 12.dp, 6.dp), color, style = MaterialTheme.typography.bodySmall)
    if (access !in listOf(Access.ALL, Access.ONLY_SELECTED)) return@Column Empty(stringResource(R.string.trouble_access))
    if (Build.VERSION.SDK_INT < 30) return@Column Empty(stringResource(R.string.clutter_old_android))
    FlowRow(Modifier.padding(horizontal = 12.dp), Arrangement.spacedBy(8.dp)) {
        listOf(1, 3, 6, 12).forEach { n -> FilterChip(r.months == n, { r.months = n }, { Text(pluralStringResource(R.plurals.room_older, n, n)) }) }
    }
    FlowRow(Modifier.padding(horizontal = 12.dp), Arrangement.spacedBy(8.dp)) {
        listOf(Room.Show.ALL to R.string.filter_all, Room.Show.VIDEOS to R.string.trait_video, Room.Show.PHOTOS to R.string.trait_photo,
            Room.Show.SMALLER to R.string.room_smaller, Room.Show.FULL to R.string.room_full).forEach { (on, name) ->
            FilterChip(r.show == on, { r.show = on }, { Text(stringResource(name)) })
        }
    }
    Note(stringResource(R.string.room_free, size(remember(offered) { StatFs(Environment.getDataDirectory().path).availableBytes })))
    if (offered?.second == false) Note(stringResource(R.string.room_first_day), MaterialTheme.colorScheme.primary)
    else Note(stringResource(R.string.room_text))
    if (shown.any { it.last }) Note(stringResource(R.string.room_last_text))
    if (r.deaf && r.show != Room.Show.PHOTOS) Note(stringResource(R.string.room_deaf), MaterialTheme.colorScheme.error)
    val said = shown.mapNotNull { r.proofs[it.file.mark]?.proof }.groupingBy { it }.eachCount()
    said.forEach { (proof, n) -> proof.text?.let { Note(pluralStringResource(it, n, n), MaterialTheme.colorScheme.error) } }

    if (offered == null) return@Column Box(Modifier.fillMaxSize(), Alignment.Center) { CircularProgressIndicator() }
    if (shown.isEmpty()) Box(Modifier.weight(1f)) { Empty(stringResource(if (r.show == Room.Show.SMALLER) R.string.room_no_smaller else R.string.room_none)) }
    else LazyVerticalGrid(GridCells.Adaptive(120.dp), Modifier.weight(1f).fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(2.dp), verticalArrangement = Arrangement.spacedBy(2.dp)) {
        itemsIndexed(shown, key = { _, l -> l.file.key }) { n, l ->
            Tile(l.file, size(l.file.size), if (l.last) size(l.size) else null, r.proofs[l.file.mark]?.proof, l.file.key in r.picked, {
                r.picked = if (l.file.key in r.picked) r.picked - l.file.key else r.picked + l.file.key
            }) { model.pages += Page.Viewer(shown.map { Local(it.file, State.SAFE).item() }, n, Shelf.Library) }
        }
    }
    Leave(model, picked, shown.filter { it.last }.mapTo(HashSet()) { it.file.key }, offered?.second == true, ::size)
}

private val Proof.text get() = when (this) {
    Proof.HERE -> null
    Proof.ABSENT -> R.plurals.room_absent
    Proof.DIFFERENT -> R.plurals.room_different
    Proof.FRESH -> R.plurals.room_fresh
    Proof.UNREADABLE -> R.plurals.room_unreadable
    Proof.SILENT -> R.plurals.room_silent
    Proof.UNCONFIRMED -> R.plurals.room_unconfirmed
    Proof.UNSURE -> R.plurals.room_unsure
}

/** [smaller]: the size of the version on the device, when it has only a smaller one. */
@Composable
private fun Tile(f: LocalFile, size: String, smaller: String?, proof: Proof?, on: Boolean, onFlip: () -> Unit, onOpen: () -> Unit) {
    val label = listOfNotNull(f.name, size, if (smaller != null) stringResource(R.string.room_last, smaller) else if (f.isVideo) stringResource(R.string.room_not_smaller) else null,
        proof?.let { stringResource(if (it == Proof.HERE) R.string.room_here else R.string.room_not) }).joinToString()
    Box(Modifier.aspectRatio(1f).background(MaterialTheme.colorScheme.surfaceContainerHigh)
        .combinedClickable(onLongClick = onOpen, onClick = onFlip).semantics { contentDescription = label; selected = on }) {
        PhonePicture(f.key, Modifier.fillMaxSize().padding(if (on) 12.dp else 0.dp))
        if (f.isVideo) Text(stringResource(if (smaller != null) R.string.room_smaller_one else R.string.room_not_smaller),
            Modifier.align(Alignment.TopEnd).padding(4.dp).background(if (smaller != null) MaterialTheme.colorScheme.primary else Color(0xCC0E0F13), RoundedCornerShape(6.dp)).padding(6.dp, 2.dp),
            if (smaller != null) MaterialTheme.colorScheme.onPrimary else Color.White, style = MaterialTheme.typography.labelSmall)
        Text(if (smaller != null) "$size → $smaller" else size, Modifier.align(Alignment.BottomStart).padding(4.dp).background(Color(0xCC0E0F13), RoundedCornerShape(6.dp)).padding(6.dp, 2.dp),
            Color.White, style = MaterialTheme.typography.labelSmall)
        if (proof != null) Box(Modifier.align(Alignment.BottomEnd).padding(4.dp)) { Badge(Mark(if (proof == Proof.HERE) State.SAFE else State.FAILED, true)) }
        if (on) Icon(painterResource(R.drawable.ic_check), null, Modifier.padding(4.dp).size(24.dp).background(MaterialTheme.colorScheme.primary, CircleShape).padding(3.dp),
            MaterialTheme.colorScheme.onPrimary)
    }
}

/** The bar at the bottom: comparing what is selected, and deleting it once all of it passed. */
@RequiresApi(30)
@Composable
private fun Leave(model: Model, picked: List<LocalFile>, last: Set<String>, ready: Boolean, size: (Long) -> String) {
    val r = model.room
    var ask by remember { mutableStateOf<List<LocalFile>?>(null) }
    val request = phoneTrash { keys, away ->
        model.home.journal.add("Free up space: ${keys.size} files ${if (away) "put in the phone's trash" else "taken back"}")
        r.trashed = if (away) keys else emptyList()
        r.picked -= keys.toSet()
        model.home.changed()
    }
    LaunchedEffect(r.leaving) {
        r.leaving?.let { request(it, true) }
        r.leaving = null
    }
    val now = r.progress
    if (now != null) return Column(Modifier.fillMaxWidth().background(MaterialTheme.colorScheme.surfaceContainer).navigationBarsPadding().padding(16.dp, 8.dp)) {
        Row(verticalAlignment = Alignment.CenterVertically) {
            Text(stringResource(R.string.room_checking, now.first, now.second), Modifier.weight(1f))
            TextButton({ r.stop() }) { Text(stringResource(R.string.stop)) }
        }
        LinearProgressIndicator({ now.first.toFloat() / now.second }, Modifier.fillMaxWidth())
        Text(stringResource(R.string.room_checking_text), Modifier.padding(top = 6.dp), MaterialTheme.colorScheme.onSurfaceVariant, style = MaterialTheme.typography.bodySmall)
    }
    if (picked.isEmpty()) {
        if (r.trashed.isNotEmpty()) InTrash(r.trashed.size, R.plurals.room_done) { request(r.trashed, false) }
        return
    }
    val open = picked.filter { r.proofs[it.mark]?.proof != Proof.HERE }.take(Room.MOST)
    val go = picked.take(Room.MOST)
    val wide = Modifier.fillMaxWidth().navigationBarsPadding().padding(16.dp, 8.dp)
    if (open.isNotEmpty()) Button({ r.compare(open) }, wide, enabled = ready) {
        Text(pluralStringResource(R.plurals.room_check, open.size, open.size, size(open.sumOf { it.size })))
    } else Button({ ask = go }, wide) { Text(pluralStringResource(R.plurals.room_delete, go.size, go.size, size(go.sumOf { it.size }))) }
    val these = ask ?: return
    val worse = these.count { it.key in last || r.proofs[it.mark]?.last == true }
    AlertDialog({ ask = null }, title = { Text(pluralStringResource(R.plurals.room_ask, these.size, these.size)) }, text = {
        Column(verticalArrangement = Arrangement.spacedBy(10.dp)) {
            if (worse > 0) Text(pluralStringResource(R.plurals.room_last_ask, worse, worse), color = MaterialTheme.colorScheme.error)
            Text(stringResource(R.string.room_ask_text))
            Text(stringResource(R.string.room_when))
        }
    }, confirmButton = { TextButton({ ask = null; r.lastLook(these) }) { Text(stringResource(R.string.to_trash), color = MaterialTheme.colorScheme.error) } },
        dismissButton = { TextButton({ ask = null }) { Text(stringResource(R.string.cancel)) } })
}
