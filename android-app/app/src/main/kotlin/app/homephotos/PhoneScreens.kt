package app.homephotos

import android.content.Context
import android.graphics.Bitmap
import android.net.Uri
import android.text.format.DateUtils
import android.text.format.Formatter
import android.util.Size
import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.BoxWithConstraints
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.aspectRatio
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.navigationBarsPadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.LazyListScope
import androidx.compose.foundation.lazy.grid.GridCells
import androidx.compose.foundation.lazy.grid.LazyVerticalGrid
import androidx.compose.foundation.lazy.grid.items
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.Button
import androidx.compose.material3.Checkbox
import androidx.compose.material3.FilterChip
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.LinearProgressIndicator
import androidx.compose.material3.ListItem
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.produceState
import androidx.compose.runtime.remember
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.res.pluralStringResource
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.selected
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.Dp
import androidx.compose.ui.unit.dp
import androidx.core.net.toUri
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import app.homephotos.core.BackupRow
import app.homephotos.core.LocalFile
import app.homephotos.core.Mark
import app.homephotos.core.Progress
import app.homephotos.core.State
import app.homephotos.core.Uploader
import app.homephotos.core.Why
import app.homephotos.core.isVideo
import coil3.ImageLoader
import coil3.asImage
import coil3.compose.AsyncImage
import coil3.decode.DataSource
import coil3.fetch.FetchResult
import coil3.fetch.Fetcher
import coil3.fetch.ImageFetchResult
import coil3.request.Options
import java.io.IOException
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.delay
import kotlinx.coroutines.isActive
import kotlinx.coroutines.withContext

/** A photo or video in the phone, by its address. The system keeps small pictures of them, also of videos. */
data class PhoneThumb(val key: String)

class PhoneThumbs(private val uri: Uri, private val context: Context) : Fetcher {
    override suspend fun fetch(): FetchResult {
        val bitmap: Bitmap = withContext(Dispatchers.IO) { context.contentResolver.loadThumbnail(uri, Size(320, 320), null) }
        return ImageFetchResult(bitmap.asImage(), isSampled = true, DataSource.DISK)
    }

    class Factory : Fetcher.Factory<PhoneThumb> {
        override fun create(data: PhoneThumb, options: Options, imageLoader: ImageLoader) = PhoneThumbs(data.key.toUri(), options.context)
    }
}

@Composable
fun PhonePicture(key: String, modifier: Modifier) = AsyncImage(remember(key) { PhoneThumb(key) }, null,
    modifier.clip(RoundedCornerShape(8.dp)).background(MaterialTheme.colorScheme.surfaceContainerHighest), contentScale = ContentScale.Crop)

@Composable
private fun size(bytes: Long): String = Formatter.formatShortFileSize(LocalContext.current, bytes)

// ---- uploads ----

/** The file that is on its way. */
@Composable
fun Sending(p: Progress) {
    val f = p.file ?: return
    Row(Modifier.fillMaxWidth(), Arrangement.spacedBy(12.dp), Alignment.CenterVertically) {
        PhonePicture(f.key, Modifier.size(64.dp))
        Column(Modifier.weight(1f), Arrangement.spacedBy(6.dp)) {
            Text(f.name, maxLines = 1, overflow = TextOverflow.MiddleEllipsis)
            val since = p.waits
            if (since != null) {
                val waited by produceState(0L, since) {
                    while (true) {
                        value = (System.currentTimeMillis() - since) / 1000
                        delay(1000)
                    }
                }
                LinearProgressIndicator(Modifier.fillMaxWidth())
                Text(stringResource(R.string.awaiting) + if (waited < 10) "" else " " + DateUtils.formatElapsedTime(waited), color = MaterialTheme.colorScheme.onSurfaceVariant,
                    style = MaterialTheme.typography.bodySmall)
            } else if (p.sent > 0) {
                LinearProgressIndicator({ p.sent.toFloat() / f.size }, Modifier.fillMaxWidth())
                Text(stringResource(R.string.of_bytes, size(p.sent), size(f.size)), color = MaterialTheme.colorScheme.onSurfaceVariant,
                    style = MaterialTheme.typography.bodySmall)
            } else {
                LinearProgressIndicator(Modifier.fillMaxWidth())
                Text(stringResource(R.string.preparing), color = MaterialTheme.colorScheme.onSurfaceVariant, style = MaterialTheme.typography.bodySmall)
            }
        }
    }
}

@Composable
fun Overall(p: Progress) {
    val total = remember(p.queue) { p.queue.sumOf { it.size } }
    val before = remember(p.queue, p.done) { p.queue.take(p.done).sumOf { it.size } }
    Text(stringResource(R.string.overall, p.done, p.total, size(before + p.sent), size(total)), color = MaterialTheme.colorScheme.onSurfaceVariant,
        style = MaterialTheme.typography.bodySmall)
    LinearProgressIndicator({ if (total == 0L) 0f else (before + p.sent).toFloat() / total }, Modifier.fillMaxWidth())
}

/** Why nothing is being sent, if so. */
@Composable
fun QueueNews(model: Model, status: BackupStatus) {
    val watched by model.home.watched.collectAsStateWithLifecycle()
    (watched ?: status.trouble)?.let {
        Text(stringResource(it.text), color = MaterialTheme.colorScheme.error)
        if (watched != null || it == Trouble.UNREACHABLE) CheckNow(model)
    }
    if (status.paused) Text(stringResource(R.string.paused_text), color = MaterialTheme.colorScheme.primary)
    if (model.home.viaComputer) {
        val stuck by read(model, status.running) { l -> l.backup.rows(State.MISSING).firstOrNull { it.why == Why.STUDIO } }
        if (!status.running) stuck?.let { Text(stringResource(R.string.route_waits, reason(it)), color = MaterialTheme.colorScheme.error) }
    }
}

/** What can be done with the queue, also while the device is silent. [waiting] is how many files would be dropped. */
@Composable
fun QueueButtons(model: Model, status: BackupStatus, waiting: Int) {
    val context = LocalContext.current
    var ask by remember { mutableStateOf(false) }
    val still = status.paused || status.trouble == Trouble.HALTED || status.trouble == Trouble.NO_STORAGE
    if (still && !(status.running && !status.paused)) OutlinedButton({ BackupWorker.now(context) }) { Text(stringResource(R.string.queue_resume)) }
    else {
        if (!status.running) OutlinedButton({ BackupWorker.now(context) }) { Text(stringResource(R.string.back_up_now)) }
        OutlinedButton({ model.pause() }) { Text(stringResource(R.string.queue_pause)) }
    }
    if (waiting > 0) TextButton({ ask = true }) { Text(stringResource(R.string.queue_cancel), color = MaterialTheme.colorScheme.error) }
    if (ask) AlertDialog({ ask = false }, title = { Text(stringResource(R.string.queue_cancel_title)) },
        text = { Text(pluralStringResource(R.plurals.queue_cancel_text, waiting, waiting)) },
        confirmButton = { TextButton({ ask = false; model.cancelQueue() }) { Text(stringResource(R.string.queue_cancel), color = MaterialTheme.colorScheme.error) } },
        dismissButton = { TextButton({ ask = false }) { Text(stringResource(R.string.queue_keep)) } })
}

/** Everything the current or the last run sends: what is on its way, waits, failed and is done. Without a run it is what waits for the next one. */
@Composable
fun UploadsScreen(model: Model) = Column {
    val status by model.home.backup.collectAsStateWithLifecycle()
    val p = status.progress
    val rows by read(model, p?.done, status.running) { it.backup.rows() }
    val idle by read(model, status.running) { l -> l.backup.rows(State.MISSING) }
    val counts by read(model, p?.done, status.running) { it.backup.counts() }
    Header(stringResource(R.string.uploads), model::back)
    var picked by rememberSaveable { mutableStateOf(emptyList<String>()) }
    val sending = status.running && !status.paused
    // A run that ended early leaves the rest waiting for the next one.
    val past = p?.queue.orEmpty().take((p?.done ?: 0) + if (sending) 0 else 1)
    val failed = if (p == null) rows.orEmpty().values.filter { it.state == State.FAILED }
        else past.mapNotNull { rows?.get(it.key) }.filter { it.state == State.FAILED || it.state == State.REFUSED }
    val sent = past.mapNotNull { rows?.get(it.key) }.filter { it.state == State.SAFE || it.state == State.WAITING }
    // what was read before the last file was done may still name it as waiting
    fun elsewhere(key: String) = failed.any { it.key == key } || sent.any { it.key == key } || rows?.get(key)?.state == State.SKIPPED
    val waiting = (if (p == null || !sending && p.done >= p.total) idle.orEmpty().map { Triple(it.key, it.name, it.size) }
        else p.queue.drop(p.done + if (sending) 1 else 0).map { Triple(it.key, it.name, it.size) }).filterNot { elsewhere(it.first) }
    val left = (counts?.get(State.MISSING) ?: 0) + (counts?.get(State.FAILED) ?: 0)
    if (!status.running && (p == null || p.total == 0) && left == 0) return@Column Column(Modifier.padding(16.dp)) {
        QueueNews(model, status)
        if (rows != null) Empty(stringResource(R.string.no_uploads))
    }
    LazyColumn(Modifier.fillMaxSize(), contentPadding = PaddingValues(bottom = 32.dp)) {
        item {
            Column(Modifier.padding(16.dp), Arrangement.spacedBy(10.dp)) {
                QueueNews(model, status)
                FlowRow(horizontalArrangement = Arrangement.spacedBy(8.dp)) { QueueButtons(model, status, left) }
                if (sending && p == null) {
                    Text(stringResource(R.string.first_checking))
                    LinearProgressIndicator(Modifier.fillMaxWidth())
                }
                if (p != null && p.total > 0) Overall(p)
                if (sending && p?.file != null) {
                    Text(stringResource(R.string.now_sending), Modifier.padding(top = 8.dp), style = MaterialTheme.typography.titleSmall)
                    Sending(p)
                }
            }
        }
        section(R.string.failed_list, failed.size)
        failedFiles(model, failed, picked) { picked = it }
        section(R.string.in_queue, waiting.size)
        items(waiting, key = { it.first }) { (key, name, size) ->
            FileRow(key, name, { Text(rows?.get(key)?.takeIf { it.why != null }?.let { reason(it) } ?: size(size)) }) { Drop(model, key, name) }
        }
        section(R.string.sent_files, sent.size)
        items(sent.asReversed(), key = { it.key }) { FileRow(it.key, it.name, { Text(stringResource(it.state.title)) }) { Badge(Mark(it.state, true)) } }
    }
}

/** One reason after another. What the device has thrown away on its own is not sent again from here. */
fun LazyListScope.failedFiles(model: Model, failed: List<BackupRow>, picked: List<String>, onPick: (List<String>) -> Unit) =
    failed.groupBy { Triple(it.state, it.why, it.detail) }.entries.sortedByDescending { it.value.size }.forEach { (kind, rows) ->
        val own = kind.first == State.FAILED
        failures("$kind", rows, { it.key }, picked, onPick, {
            Text(if (kind.second != null) reason(rows[0]) else stringResource(kind.first.title), color = MaterialTheme.colorScheme.error, style = MaterialTheme.typography.bodyMedium)
        }, true, if (own) { some -> model.sendAgain(some.map { it.key }) } else null, R.string.fail_skip, if (own) { some -> model.drop(some.map { it.key }) } else null, 16.dp) {
            LowRow(it.name, size(it.size), picture = { PhonePicture(it.key, Modifier.fillMaxSize()) })
        }
    }

@Composable
private fun Drop(model: Model, key: String, name: String) = IconButton({ model.drop(listOf(key)) }) {
    Icon(painterResource(R.drawable.ic_close), stringResource(R.string.queue_drop, name), Modifier.size(20.dp))
}

private fun LazyListScope.section(title: Int, count: Int) {
    if (count > 0) item(key = title) { Text(stringResource(title, count), Modifier.padding(16.dp, 16.dp, 16.dp, 4.dp), style = MaterialTheme.typography.titleSmall) }
}

@Composable
private fun FileRow(key: String, name: String, below: @Composable () -> Unit, end: (@Composable () -> Unit)? = null) =
    ListItem({ Text(name, maxLines = 1, overflow = TextOverflow.MiddleEllipsis) }, leadingContent = { PhonePicture(key, Modifier.size(48.dp)) },
        supportingContent = below, trailingContent = end)

// ---- folders of the phone ----

@Composable
fun FoldersScreen(model: Model) = Column {
    val alone = model.home.link.collectAsStateWithLifecycle().value == null
    val folders by phone(model) { model.home.phone.folders() }
    Header(stringResource(if (alone) R.string.tab_folders else R.string.phone_folders), if (alone) null else model::back)
    if (model.home.phone.access() !in listOf(Access.ALL, Access.ONLY_SELECTED)) return@Column if (alone) Column(Modifier.padding(12.dp)) { AccessBlock(model) } else Empty(stringResource(R.string.trouble_access))
    LazyColumn(Modifier.fillMaxSize()) {
        items(folders.orEmpty(), key = { it.path }) { f ->
            ListItem({ Text(folderName(f.path)) }, Modifier.clickable { model.pages += Page.PhoneFolder(f.path) },
                leadingContent = { PhonePicture(f.cover.toString(), Modifier.size(64.dp)) },
                supportingContent = { Text(f.path.trimEnd('/') + "\n" + pluralStringResource(R.plurals.items, f.count, f.count)) })
        }
    }
}

/** What is ticked is backed up. A tap on a folder shows all that is inside, so that it is clear what would be sent. */
@Composable
fun ChooseFoldersScreen(model: Model) = Column {
    val folders by phone(model) { model.home.phone.folders() }
    var on by remember { mutableStateOf(model.home.folders) }
    fun flip(path: String) {
        on = if (path in on) on - path else on + path
        model.home.folders = on
        model.home.changed()
    }
    Header(stringResource(R.string.choose_folders), model::back)
    LazyColumn(Modifier.fillMaxSize()) {
        item { Text(stringResource(R.string.choose_folders_text), Modifier.padding(16.dp, 0.dp, 16.dp, 8.dp), MaterialTheme.colorScheme.onSurfaceVariant, style = MaterialTheme.typography.bodySmall) }
        items(folders.orEmpty(), key = { it.path }) { f ->
            val name = folderName(f.path)
            Row(Modifier.fillMaxWidth().clickable { model.pages += Page.PhoneFolder(f.path) }.padding(16.dp, 10.dp, 4.dp, 10.dp), verticalAlignment = Alignment.CenterVertically) {
                Column(Modifier.weight(1f)) {
                    Text(name, maxLines = 1, overflow = TextOverflow.Ellipsis)
                    Text(pluralStringResource(R.plurals.items, f.count, f.count) + " · " + f.path.trimEnd('/'), color = MaterialTheme.colorScheme.onSurfaceVariant,
                        maxLines = 1, overflow = TextOverflow.MiddleEllipsis, style = MaterialTheme.typography.bodySmall)
                    Row(Modifier.padding(top = 8.dp), Arrangement.spacedBy(4.dp)) { f.newest.forEach { PhonePicture(it.toString(), Modifier.size(64.dp)) } }
                }
                Checkbox(f.path in on, { flip(f.path) }, Modifier.semantics { contentDescription = name })
            }
        }
    }
}

private enum class Filter { ALL, MISSING, UNSURE }

/** What is known about the files of a folder; [done] once the content of those that need it was read. */
class OnDevice(val of: Map<String, Mark> = emptyMap(), val done: Boolean = false)

/** Compares the files with the copy of the catalog: what is certain comes at once, the content of the rest has to be read first. */
@Composable
fun compared(model: Model, files: List<LocalFile>?, changes: Int): OnDevice {
    val found by produceState(OnDevice(), files, changes) {
        val list = files ?: return@produceState
        val backup = model.home.link.value?.backup ?: return@produceState run { value = OnDevice(done = true) }
        withContext(Dispatchers.IO) {
            val of = HashMap<String, Mark>()
            for (f in list) of[f.key] = backup.lookUp(f, read = false)
            value = OnDevice(HashMap(of))
            for ((n, f) in list.filter { !of.getValue(it.key).certain }.withIndex()) {
                if (!isActive) return@withContext
                try {
                    of[f.key] = backup.lookUp(f, read = true, stop = { !isActive })
                } catch (_: IOException) {
                    // cannot be read right now, it stays unsure
                }
                if (n % 20 == 19) value = OnDevice(HashMap(of))
            }
            value = OnDevice(of, done = true)
        }
    }
    return found
}

private val Mark?.missing get() = this?.state in listOf(State.MISSING, State.SKIPPED, State.FAILED)

/** One folder of the phone with a mark on every photo. Everything is decided in the phone, the device is not asked. */
@Composable
fun FolderScreen(model: Model, path: String?) = Column {
    val changes by model.home.changes.collectAsStateWithLifecycle()
    val files by read(model, path) { (if (path == null) model.home.phone.videos() else model.home.phone.files(setOf(path))).sortedByDescending { it.takenAt ?: it.modified } }
    val complete by read(model) { it.catalog.complete }
    val marks = compared(model, files, changes)
    var filter by remember { mutableStateOf(Filter.ALL) }
    var picked by remember { mutableStateOf(emptySet<String>()) }
    val list = files.orEmpty()
    val missing = list.filter { marks.of[it.key].missing }
    val unsure = list.filter { marks.of[it.key]?.certain == false }

    Header(path?.trimEnd('/')?.substringAfterLast('/')?.ifEmpty { "/" } ?: stringResource(R.string.phone_videos), model::back) {
        if (picked.isNotEmpty()) Action(R.drawable.ic_close, R.string.cancel) { picked = emptySet() }
        else if (missing.isNotEmpty()) TextButton({ picked = missing.mapTo(HashSet()) { it.key } }) { Text(stringResource(R.string.pick_missing)) }
    }
    if (complete == false) return@Column Empty(stringResource(R.string.no_catalog))
    Row(Modifier.padding(horizontal = 12.dp), Arrangement.spacedBy(8.dp)) {
        FilterChip(filter == Filter.ALL, { filter = Filter.ALL }, { Text(stringResource(R.string.filter_all)) })
        FilterChip(filter == Filter.MISSING, { filter = Filter.MISSING }, { Text(stringResource(R.string.filter_missing, missing.size)) })
        if (marks.done && unsure.isNotEmpty())
            FilterChip(filter == Filter.UNSURE, { filter = Filter.UNSURE }, { Text(stringResource(R.string.filter_unsure, unsure.size)) })
    }
    if (!marks.done) {
        LinearProgressIndicator(Modifier.fillMaxWidth().padding(12.dp, 4.dp))
        Text(stringResource(R.string.checking_files), Modifier.padding(12.dp, 0.dp, 12.dp, 6.dp), MaterialTheme.colorScheme.onSurfaceVariant,
            style = MaterialTheme.typography.bodySmall)
    }
    if (path == null && marks.done) {
        val there = list.count { marks.of[it.key]?.state == State.SAFE }
        Text(stringResource(R.string.phone_videos_found, there, list.size), Modifier.padding(12.dp, 4.dp), style = MaterialTheme.typography.titleSmall)
        val large = missing.count { it.isVideo && it.size > Uploader.WHOLE }
        if (large > 0) Text(stringResource(R.string.phone_videos_large, large), Modifier.padding(12.dp, 0.dp, 12.dp, 4.dp), style = MaterialTheme.typography.bodySmall)
    }
    if (path == null) Text(stringResource(R.string.phone_videos_text), Modifier.padding(12.dp, 0.dp, 12.dp, 8.dp),
        MaterialTheme.colorScheme.onSurfaceVariant, style = MaterialTheme.typography.bodySmall)
    if (filter == Filter.UNSURE) Text(stringResource(R.string.unsure_text), Modifier.padding(12.dp, 0.dp, 12.dp, 8.dp),
        MaterialTheme.colorScheme.onSurfaceVariant, style = MaterialTheme.typography.bodySmall)
    val shown = when (filter) {
        Filter.ALL -> list
        Filter.MISSING -> missing
        Filter.UNSURE -> unsure
    }
    LazyVerticalGrid(GridCells.Adaptive(96.dp), Modifier.weight(1f).fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(2.dp),
        verticalArrangement = Arrangement.spacedBy(2.dp)) {
        items(shown, key = { it.key }) { f ->
            val mark = marks.of[f.key]
            // what is there or on its way has nothing to be sent
            val free = mark != null && mark.state != State.SAFE && mark.state != State.WAITING && (mark.certain || marks.done)
            PhoneTile(f, mark.takeIf { it?.certain == true || marks.done }, f.key in picked, free) {
                picked = if (f.key in picked) picked - f.key else picked + f.key
            }
        }
    }
    if (picked.isNotEmpty()) Button({
        model.send(list.filter { it.key in picked })
        picked = emptySet()
        model.pages += Page.Uploads
    }, Modifier.fillMaxWidth().navigationBarsPadding().padding(16.dp, 8.dp)) {
        Text(pluralStringResource(R.plurals.upload_these, picked.size, picked.size))
    }
}

@Composable
private fun PhoneTile(f: LocalFile, mark: Mark?, on: Boolean, enabled: Boolean, onClick: () -> Unit) {
    val label = mark?.let { stringResource(it.state?.title ?: R.string.state_unsure) }.orEmpty()
    Box(Modifier.aspectRatio(1f).background(MaterialTheme.colorScheme.surfaceContainerHigh)
        .semantics { contentDescription = "${f.name}, $label"; selected = on }.clickable(enabled, onClick = onClick)) {
        PhonePicture(f.key, Modifier.fillMaxSize().padding(if (on) 10.dp else 0.dp))
        if (mark != null) Box(Modifier.align(Alignment.BottomEnd).padding(4.dp)) { Badge(mark) }
        if (on) Icon(painterResource(R.drawable.ic_check), null, Modifier.padding(4.dp).size(22.dp)
            .background(MaterialTheme.colorScheme.primary, CircleShape).padding(3.dp), MaterialTheme.colorScheme.onPrimary)
    }
}

/** On the device: green. Missing: yellow arrow. On its way: clock. Failed: red. Unsure: a grey question mark. */
@Composable
fun Badge(mark: Mark, size: Dp = 22.dp) {
    val (icon, color) = when (mark.state) {
        State.SAFE -> R.drawable.ic_check to Color(0xFF4CC38A)
        State.MISSING, State.SKIPPED -> R.drawable.ic_backup to Color(0xFFF5B301)
        State.WAITING -> R.drawable.ic_clock to Color(0xFF7FB2FF)
        State.TRASHED, State.REMOVED -> R.drawable.ic_trash to Color(0xFFB8BECC)
        State.FAILED, State.REFUSED -> R.drawable.ic_close to Color(0xFFFF6B79)
        null -> null to Color(0xFFB8BECC)
    }
    Box(Modifier.size(size).background(Color(0xCC0E0F13), CircleShape), Alignment.Center) {
        if (icon != null) Icon(painterResource(icon), null, Modifier.size(size * 0.7f), color)
        else Text("?", color = color, style = if (size < 20.dp) MaterialTheme.typography.labelSmall else MaterialTheme.typography.labelMedium)
    }
}
