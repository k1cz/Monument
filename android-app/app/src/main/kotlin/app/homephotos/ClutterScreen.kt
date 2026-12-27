package app.homephotos

import android.app.Activity
import android.graphics.Bitmap
import android.os.Build
import android.provider.MediaStore
import android.text.format.Formatter
import android.util.Size
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.IntentSenderRequest
import androidx.activity.result.contract.ActivityResultContracts
import androidx.annotation.RequiresApi
import androidx.compose.foundation.background
import androidx.compose.foundation.combinedClickable
import androidx.compose.foundation.horizontalScroll
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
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
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.Button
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
import androidx.compose.runtime.produceState
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.res.pluralStringResource
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.selected
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.unit.dp
import androidx.core.net.toUri
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import app.homephotos.core.DRAWN
import app.homephotos.core.Local
import app.homephotos.core.LocalFile
import app.homephotos.core.Shelf
import app.homephotos.core.State
import app.homephotos.core.item
import app.homephotos.core.sameColors
import java.io.IOException
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.isActive
import kotlinx.coroutines.withContext

/** A picture in the phone. [shot] says whether it carries settings of a camera, null when this Android does not tell. */
class PhoneImage(val file: LocalFile, val folder: String, val shot: Boolean?) {
    /** All folders of WhatsApp are one place. */
    val group = if ("whatsapp" in folder.lowercase()) WHATSAPP else folder.trimEnd('/').substringAfterLast('/').ifEmpty { "/" }

    companion object {
        const val WHATSAPP = "WhatsApp"
    }
}

/** What the user has chosen on the page. It stays while a picture is looked at in full. */
class Clutter {
    /** Null is everything but the camera. */
    var group by mutableStateOf<String?>(null)
    var drawn by mutableStateOf(false)
    var noCamera by mutableStateOf(false)
    var noPeople by mutableStateOf(false)
    var onlyHere by mutableStateOf(false)
    var picked by mutableStateOf(emptySet<String>())
    /** Those put in the phone's trash last, to be taken back. */
    var trashed by mutableStateOf(emptyList<String>())
    /** How much of each picture has the same colors, by address and time of change. */
    val colors = mutableStateMapOf<String, Float>()
}

private val PhoneImage.mark get() = "${file.key} ${file.modified}"

/** More at once would not fit in a request to the system. */
private const val MOST = 500

/**
 * Pictures that came to the phone by themselves, from messages or as screenshots, to be looked through and thrown away. Nothing is selected
 * in advance. The app cannot delete anything by itself: the system asks the user and keeps the files in its trash for 30 days.
 */
@Composable
fun ClutterScreen(model: Model) = Column {
    val c = model.clutter
    val context = LocalContext.current
    val changes by model.home.changes.collectAsStateWithLifecycle()
    LaunchedEffect(Unit) { model.home.phone.changes.collect { model.home.changed() } }
    val alone = model.home.link.collectAsStateWithLifecycle().value == null
    val all by phone(model) { model.home.phone.images().sortedByDescending { it.file.takenAt ?: it.file.modified } }
    val images = all.orEmpty()
    val files = remember(all) { all?.map { it.file } }
    val compared = compared(model, files, changes)
    val people by produceState(emptySet<String>(), compared, c.noPeople) {
        val link = model.home.link.value
        if (c.noPeople && link != null) value = withContext(Dispatchers.IO) {
            val there = images.mapNotNull { i -> link.backup.there(i.file)?.let { i.file.key to it } }
            val known = link.catalog.withPeople(there.map { it.second })
            there.filter { it.second in known }.mapTo(HashSet()) { it.first }
        }
    }
    val source = images.filter { if (c.group == null) it.folder != Phone.CAMERA else it.group == c.group }
    LaunchedEffect(all, c.group, c.drawn) {
        if (c.drawn) withContext(Dispatchers.IO) {
            for (i in source) {
                if (!isActive) return@withContext
                if (i.mark !in c.colors) c.colors[i.mark] = try {
                    val small = context.contentResolver.loadThumbnail(i.file.key.toUri(), Size(96, 96), null).copy(Bitmap.Config.ARGB_8888, false)
                    sameColors(IntArray(small.width * small.height).also { small.getPixels(it, 0, small.width, 0, 0, small.width, small.height) })
                } catch (_: IOException) {
                    0f
                }
            }
        }
    }
    val shown = source.filter { i ->
        (!c.drawn || (c.colors[i.mark] ?: 0f) >= DRAWN) && (!c.noCamera || i.shot == false) && (alone || !c.noPeople || i.file.key !in people) &&
            (alone || !c.onlyHere || compared.of[i.file.key]?.state != State.SAFE)
    }
    val picked = shown.filter { it.file.key in c.picked }       // what a filter hides is never deleted

    Header(stringResource(R.string.clutter), model::back) {
        if (picked.isNotEmpty()) Action(R.drawable.ic_close, R.string.cancel) { c.picked = emptySet() }
        if (picked.size < shown.size) TextButton({ c.picked = shown.mapTo(HashSet()) { it.file.key } }) { Text(stringResource(R.string.clutter_all, shown.size)) }
    }
    if (model.home.phone.access() !in listOf(Access.ALL, Access.ONLY_SELECTED)) return@Column Empty(stringResource(R.string.trouble_access))
    @Composable
    fun Chips(what: @Composable () -> Unit) = Row(Modifier.horizontalScroll(rememberScrollState()).padding(horizontal = 12.dp), Arrangement.spacedBy(8.dp)) { what() }
    Chips {
        FilterChip(c.group == null, { c.group = null }, { Text(stringResource(R.string.clutter_everything)) })
        images.groupingBy { it.group }.eachCount().entries.sortedWith(compareBy({ it.key != PhoneImage.WHATSAPP }, { -it.value })).forEach { (name, n) ->
            FilterChip(c.group == name, { c.group = name }, { Text("$name  %,d".format(locale(), n)) })
        }
    }
    Chips {
        FilterChip(c.drawn, { c.drawn = !c.drawn }, { Text(stringResource(R.string.clutter_drawn)) })
        if (Build.VERSION.SDK_INT >= 30) FilterChip(c.noCamera, { c.noCamera = !c.noCamera }, { Text(stringResource(R.string.clutter_no_camera)) })
        if (!alone) FilterChip(c.noPeople, { c.noPeople = !c.noPeople }, { Text(stringResource(R.string.clutter_no_people)) })
        if (!alone) FilterChip(c.onlyHere, { c.onlyHere = !c.onlyHere }, { Text(stringResource(R.string.not_backed_up)) })
    }
    val checked = if (c.drawn) source.count { it.mark in c.colors } else source.size
    if (checked < source.size) LinearProgressIndicator({ checked.toFloat() / source.size }, Modifier.fillMaxWidth().padding(12.dp, 4.dp))
    else if (!compared.done) LinearProgressIndicator(Modifier.fillMaxWidth().padding(12.dp, 4.dp))
    @Composable
    fun Note(text: Int) = Text(stringResource(text), Modifier.padding(12.dp, 0.dp, 12.dp, 6.dp), MaterialTheme.colorScheme.onSurfaceVariant, style = MaterialTheme.typography.bodySmall)
    if (c.drawn) Note(R.string.clutter_drawn_text)
    if (c.noCamera) Note(R.string.clutter_no_camera_text)
    if (c.noPeople && !alone) Note(R.string.clutter_no_people_text)
    if (!c.drawn && !c.noCamera && !c.noPeople) Note(R.string.clutter_text)

    LazyVerticalGrid(GridCells.Adaptive(120.dp), Modifier.weight(1f).fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(2.dp), verticalArrangement = Arrangement.spacedBy(2.dp)) {
        itemsIndexed(shown, key = { _, i -> i.file.key }) { n, i ->
            Tile(i, compared, alone, i.file.key in c.picked, { c.picked = if (i.file.key in c.picked) c.picked - i.file.key else c.picked + i.file.key }) {
                model.pages += Page.Viewer(shown.map { Local(it.file, compared.of[it.file.key]?.state).item() }, n, Shelf.Library)
            }
        }
    }
    if (Build.VERSION.SDK_INT < 30) return@Column Note(R.string.clutter_old_android)
    Trash(model, picked, compared, alone)
}

@Composable
private fun Tile(i: PhoneImage, compared: OnDevice, alone: Boolean, on: Boolean, onFlip: () -> Unit, onOpen: () -> Unit) {
    val mark = compared.of[i.file.key]
    val label = stringResource(mark?.state?.title ?: R.string.state_unsure)
    Box(Modifier.aspectRatio(1f).background(MaterialTheme.colorScheme.surfaceContainerHigh)
        .combinedClickable(onLongClick = onOpen, onClick = onFlip).semantics { contentDescription = if (alone) i.file.name else "${i.file.name}, $label"; selected = on }) {
        PhonePicture(i.file.key, Modifier.fillMaxSize().padding(if (on) 12.dp else 0.dp))
        if (mark != null) Box(Modifier.align(Alignment.BottomEnd).padding(4.dp)) { Badge(mark) }
        if (on) Icon(painterResource(R.drawable.ic_check), null, Modifier.padding(4.dp).size(24.dp).background(MaterialTheme.colorScheme.primary, CircleShape).padding(3.dp),
            MaterialTheme.colorScheme.onPrimary)
    }
}

/** Asks the system to put files in its trash, or to take them back, which it does after the user agrees. [done] is told only then. */
@RequiresApi(30)
@Composable
fun phoneTrash(done: (List<String>, Boolean) -> Unit): (List<String>, Boolean) -> Unit {
    val context = LocalContext.current
    var asked by remember { mutableStateOf<Pair<List<String>, Boolean>?>(null) }
    val system = rememberLauncherForActivityResult(ActivityResultContracts.StartIntentSenderForResult()) { r ->
        val (keys, away) = asked ?: return@rememberLauncherForActivityResult
        asked = null
        if (r.resultCode == Activity.RESULT_OK) done(keys, away)
    }
    return { keys, away ->
        asked = keys to away
        system.launch(IntentSenderRequest.Builder(MediaStore.createTrashRequest(context.contentResolver, keys.map { it.toUri() }, away).intentSender).build())
    }
}

/** Says how many were put in the phone's trash last and offers them back. */
@Composable
fun InTrash(count: Int, text: Int, onUndo: () -> Unit) = Row(Modifier.fillMaxWidth().background(MaterialTheme.colorScheme.surfaceContainer).navigationBarsPadding().padding(16.dp, 6.dp),
    verticalAlignment = Alignment.CenterVertically) {
    Text(pluralStringResource(text, count, count), Modifier.weight(1f), style = MaterialTheme.typography.bodySmall)
    TextButton(onUndo) { Text(stringResource(R.string.clutter_undo)) }
}

/** Puts files in the phone's trash or takes them back, once the user has said yes to the app and to the system. */
@RequiresApi(30)
@Composable
private fun Trash(model: Model, picked: List<PhoneImage>, compared: OnDevice, single: Boolean) {
    val c = model.clutter
    val context = LocalContext.current
    var ask by remember { mutableStateOf(false) }
    val request = phoneTrash { keys, away ->
        model.home.journal.add("Phone clean-up: ${keys.size} files ${if (away) "put in the phone's trash" else "taken back"}")
        c.trashed = if (away) keys else emptyList()
        c.picked -= keys.toSet()
        model.home.changed()
    }
    if (picked.isEmpty() && c.trashed.isNotEmpty()) InTrash(c.trashed.size, R.plurals.clutter_done) { request(c.trashed, false) }
    if (picked.isEmpty()) return
    Button({ ask = true }, Modifier.fillMaxWidth().navigationBarsPadding().padding(16.dp, 8.dp)) {
        Text(pluralStringResource(R.plurals.clutter_delete, picked.size, picked.size, Formatter.formatShortFileSize(context, picked.sumOf { it.file.size })))
    }
    if (!ask) return
    val now = picked.take(MOST)
    val alone = now.filter { compared.of[it.file.key]?.state != State.SAFE }
    AlertDialog({ ask = false }, title = { Text(pluralStringResource(R.plurals.clutter_ask, now.size, now.size)) }, text = {
        Column(verticalArrangement = Arrangement.spacedBy(10.dp)) {
            if (single) Text(stringResource(R.string.clutter_no_backup), color = MaterialTheme.colorScheme.error)
            else if (alone.isNotEmpty()) Text(pluralStringResource(R.plurals.clutter_alone, alone.size, alone.size), color = MaterialTheme.colorScheme.error)
            else Text(stringResource(R.string.clutter_safe))
            Text(stringResource(if (single) R.string.clutter_ask_alone else R.string.clutter_ask_text))
            if (picked.size > MOST) Text(stringResource(R.string.clutter_most, MOST))
            if (alone.isNotEmpty() && !single) TextButton({
                ask = false
                model.send(alone.map { it.file })
                model.say(R.string.added_to_backup)
            }) { Text(stringResource(R.string.clutter_back_up_first)) }
        }
    }, confirmButton = { TextButton({ ask = false; request(now.map { it.file.key }, true) }) { Text(stringResource(R.string.to_trash), color = MaterialTheme.colorScheme.error) } },
        dismissButton = { TextButton({ ask = false }) { Text(stringResource(R.string.cancel)) } })
}
