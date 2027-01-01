package app.homephotos

import android.Manifest
import android.content.Context
import android.content.Intent
import android.net.Uri
import android.os.Build
import android.os.PowerManager
import android.provider.Settings
import android.text.format.DateUtils
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts.RequestMultiplePermissions
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ColumnScope
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.selection.selectable
import androidx.compose.foundation.selection.selectableGroup
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.Button
import androidx.compose.material3.Card
import androidx.compose.material3.CardDefaults
import androidx.compose.material3.Checkbox
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.Icon
import androidx.compose.material3.LinearProgressIndicator
import androidx.compose.material3.ListItem
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.ModalBottomSheet
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.RadioButton
import androidx.compose.material3.Switch
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.res.pluralStringResource
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.lifecycle.compose.LifecycleResumeEffect
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import app.homephotos.core.BackupRow
import app.homephotos.core.Shelf
import app.homephotos.core.State
import app.homephotos.core.Why

private val PERMISSIONS = buildList {
    if (Build.VERSION.SDK_INT >= 33) {
        add(Manifest.permission.READ_MEDIA_IMAGES)
        add(Manifest.permission.READ_MEDIA_VIDEO)
        add(Manifest.permission.POST_NOTIFICATIONS)
    } else add(Manifest.permission.READ_EXTERNAL_STORAGE)
    if (Build.VERSION.SDK_INT >= 34) add(Manifest.permission.READ_MEDIA_VISUAL_USER_SELECTED)
    add(Manifest.permission.ACCESS_MEDIA_LOCATION)
}.toTypedArray()

@Composable
fun BackupScreen(model: Model) = Column {
    val home = model.home
    val context = LocalContext.current
    var resumed by remember { mutableIntStateOf(0) }
    LifecycleResumeEffect(Unit) { resumed++; onPauseOrDispose { } }     // the user may come back from the system settings
    val changes by home.changes.collectAsStateWithLifecycle()
    val decided = remember(changes) { home.decided }
    val access = remember(resumed) { home.phone.access() }
    val status by home.backup.collectAsStateWithLifecycle()
    val counts by read(model) { it.backup.counts() }
    var listed by remember { mutableStateOf<State?>(null) }

    val update by model.updating.state.collectAsStateWithLifecycle()
    val studio by home.studio.collectAsStateWithLifecycle()
    LaunchedEffect(Unit) { model.updating.look() }

    Header(stringResource(R.string.tab_backup))
    LazyColumn(contentPadding = PaddingValues(12.dp, 4.dp, 12.dp, 16.dp), verticalArrangement = Arrangement.spacedBy(10.dp)) {
        update?.let { item { UpdateBlock(model, it) } }
        if (access == Access.NONE || access == Access.NO_LOCATION) {
            item { AccessBlock(model) { resumed++ } }
            return@LazyColumn
        }
        if (access == Access.ONLY_SELECTED) item {
            Block(R.string.partial_title) {
                Text(stringResource(R.string.partial_text))
                OutlinedButton({ context.startActivity(appSettings(context)) }) { Text(stringResource(R.string.open_settings)) }
            }
        }
        if (!decided) item { FirstRun(model, counts, status) } else item { Overview(model, counts, status) { listed = it } }
        item { Settings(model, resumed) }
        item { Links(model) }
        item { Connection(model) }
        if (studio != null && update == null) item { VersionBlock(model) }
    }
    listed?.let { s -> Files(model, s) { listed = null } }
}

/** Asks for the photos in the phone. */
@Composable
fun AccessBlock(model: Model, onAnswer: () -> Unit = {}) = Block(R.string.access_title) {
    val context = LocalContext.current
    val alone = model.home.link.collectAsStateWithLifecycle().value == null
    val ask = rememberLauncherForActivityResult(RequestMultiplePermissions()) { model.home.changed(); onAnswer() }
    Text(stringResource(if (alone) R.string.access_alone else R.string.access_text))
    Button({ ask.launch(PERMISSIONS) }) { Text(stringResource(R.string.access_allow)) }
    TextButton({ context.startActivity(appSettings(context)) }) { Text(stringResource(R.string.open_settings)) }
}

/** The first page without a device: all photos of the phone. */
@Composable
fun GalleryScreen(model: Model) {
    val changes by model.home.changes.collectAsStateWithLifecycle()
    var resumed by remember { mutableIntStateOf(0) }
    LifecycleResumeEffect(Unit) { resumed++; model.home.changed(); onPauseOrDispose { } }
    val access = remember(changes, resumed) { model.home.phone.access() }
    if (access == Access.ALL || access == Access.ONLY_SELECTED) return PhotosScreen(model, Shelf.Library, stringResource(R.string.tab_photos))
    Column {
        Header(stringResource(R.string.app_name))
        Column(Modifier.verticalScroll(rememberScrollState()).padding(12.dp, 4.dp), Arrangement.spacedBy(10.dp)) {
            AccessBlock(model)
            DeviceBlock(model)
        }
    }
}

@Composable
private fun DeviceBlock(model: Model) = Block(R.string.device_title) {
    Text(stringResource(R.string.device_text))
    OutlinedButton({ model.pages += Page.Pairing }) { Text(stringResource(R.string.device_connect)) }
}

/** What there is besides the photos when the app has no device. */
@Composable
fun MoreScreen(model: Model) = Column {
    val update by model.updating.state.collectAsStateWithLifecycle()
    val studio by model.home.studio.collectAsStateWithLifecycle()
    LaunchedEffect(Unit) { model.updating.look() }
    Header(stringResource(R.string.tab_more))
    Column(Modifier.verticalScroll(rememberScrollState()).padding(12.dp, 4.dp, 12.dp, 16.dp), Arrangement.spacedBy(10.dp)) {
        update?.let { UpdateBlock(model, it) }
        Links(model, alone = true)
        DeviceBlock(model)
        if (studio != null && update == null) VersionBlock(model)
    }
}

@Composable
fun Block(title: Int, content: @Composable ColumnScope.() -> Unit) =
    Card(Modifier.fillMaxWidth(), RoundedCornerShape(20.dp), colors = CardDefaults.cardColors(MaterialTheme.colorScheme.surfaceContainer)) {
        Column(Modifier.padding(16.dp), Arrangement.spacedBy(10.dp)) {
            Text(stringResource(title), style = MaterialTheme.typography.titleMedium, fontWeight = FontWeight.SemiBold)
            content()
        }
    }

private fun appSettings(context: Context) =
    Intent(Settings.ACTION_APPLICATION_DETAILS_SETTINGS, Uri.fromParts("package", context.packageName, null))

/** Nothing is sent before the user has seen how much is missing and chosen. */
@Composable
private fun FirstRun(model: Model, counts: Map<State, Int>?, status: BackupStatus) = Block(R.string.first_title) {
    val missing = counts?.get(State.MISSING) ?: 0
    val safe = counts?.get(State.SAFE) ?: 0
    status.trouble?.let { Text(stringResource(it.text), color = MaterialTheme.colorScheme.error) }
    when {
        status.running -> {
            Text(stringResource(R.string.first_checking))
            LinearProgressIndicator(Modifier.fillMaxWidth())
        }
        status.checked == 0L -> {
            Text(stringResource(R.string.first_text))
            Button({ model.check() }) { Text(stringResource(R.string.first_check)) }
        }
        else -> {
            Text(stringResource(R.string.first_result, safe, missing))
            Text(stringResource(R.string.first_deleted_note), color = MaterialTheme.colorScheme.onSurfaceVariant, style = MaterialTheme.typography.bodySmall)
            Button({ model.startBackup(true) }) { Text(stringResource(R.string.first_all)) }
            if (missing > 0) OutlinedButton({ model.startBackup(false) }) { Text(stringResource(R.string.first_new_only)) }
            TextButton({ model.check() }) { Text(stringResource(R.string.first_check_again)) }
        }
    }
}

@Composable
private fun Overview(model: Model, counts: Map<State, Int>?, status: BackupStatus, onList: (State) -> Unit) = Card(
    Modifier.fillMaxWidth(), RoundedCornerShape(20.dp), CardDefaults.cardColors(MaterialTheme.colorScheme.surfaceContainer)) {
    Column(Modifier.padding(16.dp), Arrangement.spacedBy(10.dp)) {
        val progress = status.progress
        Safety(counts.orEmpty(), status)
        QueueNews(model, status)
        counts.orEmpty().filterKeys { it != State.SAFE }.toSortedMap().forEach { (state, n) ->
            Row(Modifier.fillMaxWidth().clip(RoundedCornerShape(8.dp)).clickable { onList(state) }.padding(vertical = 6.dp), Arrangement.spacedBy(4.dp), Alignment.CenterVertically) {
                Text(stringResource(state.title), Modifier.weight(1f), if (state == State.FAILED) MaterialTheme.colorScheme.error else MaterialTheme.colorScheme.onSurface)
                Text("%,d".format(locale(), n), color = MaterialTheme.colorScheme.onSurfaceVariant)
                Icon(painterResource(R.drawable.ic_next), null, Modifier.size(20.dp), MaterialTheme.colorScheme.onSurfaceVariant)
            }
        }
        if (status.running && !status.paused) {
            if (progress?.file != null) {
                Sending(progress)
                Overall(progress)
            } else {
                Text(stringResource(R.string.first_checking), style = MaterialTheme.typography.bodySmall)
                LinearProgressIndicator(Modifier.fillMaxWidth())
            }
        }
        val waiting = (counts?.get(State.MISSING) ?: 0) + (counts?.get(State.FAILED) ?: 0)
        FlowRow(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
            if (progress != null || waiting > 0) Button({ model.pages += Page.Uploads }) { Text(stringResource(R.string.show_uploads)) }
            QueueButtons(model, status, waiting)
        }
    }
}

/** How much of what should be on the device is there. Files that somebody deleted there on purpose do not count as missing. */
@Composable
private fun Safety(counts: Map<State, Int>, status: BackupStatus) = Row(Modifier.fillMaxWidth(), Arrangement.spacedBy(16.dp), Alignment.CenterVertically) {
    val safe = counts[State.SAFE] ?: 0
    val all = counts.filterKeys { it != State.TRASHED && it != State.REMOVED }.values.sum()
    val whole = all > 0 && safe == all
    Box(Modifier.size(76.dp), Alignment.Center) {
        CircularProgressIndicator({ if (all == 0) 0f else safe.toFloat() / all }, Modifier.fillMaxSize(), strokeWidth = 7.dp,
            trackColor = MaterialTheme.colorScheme.surfaceContainerHighest, gapSize = 0.dp)
        if (whole) Icon(painterResource(R.drawable.ic_check), null, Modifier.size(32.dp), MaterialTheme.colorScheme.primary)
        else if (all > 0) Text("${100L * safe / all} %", style = MaterialTheme.typography.titleMedium, fontWeight = FontWeight.SemiBold)
        else Icon(painterResource(R.drawable.ic_backup), null, Modifier.size(28.dp), MaterialTheme.colorScheme.onSurfaceVariant)
    }
    Column(Modifier.weight(1f), Arrangement.spacedBy(2.dp)) {
        Text(stringResource(if (whole) R.string.all_backed_up else R.string.state_title), style = MaterialTheme.typography.titleMedium, fontWeight = FontWeight.SemiBold)
        if (all > 0) Text(stringResource(R.string.safe_of, safe, all))
        if (status.checked > 0 && !status.running) Text(stringResource(R.string.last_check, DateUtils.getRelativeTimeSpanString(status.checked * 1000).toString()),
            color = MaterialTheme.colorScheme.onSurfaceVariant, style = MaterialTheme.typography.bodySmall)
    }
}

/** Pages that belong here, each with a word on what it is for. */
@Composable
private fun Links(model: Model, alone: Boolean = false) = Card(Modifier.fillMaxWidth(), RoundedCornerShape(20.dp), CardDefaults.cardColors(MaterialTheme.colorScheme.surfaceContainer)) {
    val studio by model.home.studio.collectAsStateWithLifecycle()
    @Composable
    fun Link(icon: Int, title: Int, text: Int, page: Page) = Row(Modifier.fillMaxWidth().clickable { model.pages += page }.padding(16.dp, 12.dp),
        Arrangement.spacedBy(16.dp), Alignment.CenterVertically) {
        Icon(painterResource(icon), null, Modifier.size(24.dp), MaterialTheme.colorScheme.primary)
        Column(Modifier.weight(1f)) {
            Text(stringResource(title))
            Text(stringResource(text), color = MaterialTheme.colorScheme.onSurfaceVariant, style = MaterialTheme.typography.bodySmall)
        }
        Icon(painterResource(R.drawable.ic_next), null, Modifier.size(20.dp), MaterialTheme.colorScheme.onSurfaceVariant)
    }
    if (!alone) Link(R.drawable.ic_phone, R.string.phone_folders, R.string.phone_folders_browse, Page.Folders)
    if (!alone) Link(R.drawable.ic_backup, R.string.phone_videos, R.string.phone_videos_short, Page.PhoneFolder(null))
    if (!alone) Link(R.drawable.ic_check, R.string.room, R.string.room_short, Page.Freeing)
    Link(R.drawable.ic_trash, R.string.clutter, R.string.clutter_short, Page.Clutter)
    if (studio == null) Link(R.drawable.ic_computer, R.string.studio_connect, if (alone) R.string.studio_short_alone else R.string.studio_short, Page.Computer)
    else Link(R.drawable.ic_computer, R.string.studio, R.string.studio_connected, Page.Computer)
    if (!alone) Link(R.drawable.ic_info, R.string.about_device, R.string.about_device_short, Page.AboutDevice)
    Link(R.drawable.ic_notes, R.string.notes, R.string.notes_short, Page.Notes)
}

@Composable
private fun Settings(model: Model, resumed: Int) = Block(R.string.settings) {
    val home = model.home
    val context = LocalContext.current
    val changes by home.changes.collectAsStateWithLifecycle()
    var folders by remember { mutableStateOf(false) }
    val free = remember(resumed) { context.getSystemService(PowerManager::class.java).isIgnoringBatteryOptimizations(context.packageName) }
    Toggle(R.string.auto, remember(changes) { home.auto }, home.decided, model::setAuto)
    Toggle(R.string.mobile_data, remember(changes) { home.mobileData }, true, model::setMobileData)
    Route(model, remember(changes) { home.viaComputer })
    Row(Modifier.fillMaxWidth(), Arrangement.SpaceBetween, Alignment.CenterVertically) {
        Column(Modifier.weight(1f)) {
            Text(stringResource(R.string.folders))
            Text(remember(changes, folders) { home.folders.sorted().joinToString { it.trimEnd('/') } },
                color = MaterialTheme.colorScheme.onSurfaceVariant, style = MaterialTheme.typography.bodySmall)
        }
        TextButton({ folders = true }) { Text(stringResource(R.string.change)) }
    }
    if (!free) {
        Text(stringResource(R.string.battery_text), color = MaterialTheme.colorScheme.onSurfaceVariant, style = MaterialTheme.typography.bodySmall)
        OutlinedButton({ context.startActivity(Intent(Settings.ACTION_IGNORE_BATTERY_OPTIMIZATION_SETTINGS)) }) { Text(stringResource(R.string.battery_open)) }
    }
    if (folders) Folders(model) { folders = false }
}

/** How files get to the device. The computer can only be chosen once it is connected. */
@Composable
private fun Route(model: Model, computer: Boolean) = Column(Modifier.selectableGroup()) {
    val studio by model.home.studio.collectAsStateWithLifecycle()
    @Composable
    fun Way(title: Int, text: Int, on: Boolean, free: Boolean, pick: () -> Unit) =
        Row(Modifier.fillMaxWidth().selectable(on, enabled = free, role = Role.RadioButton, onClick = pick).padding(vertical = 6.dp), Arrangement.spacedBy(12.dp), Alignment.CenterVertically) {
            RadioButton(on, null, enabled = free)
            Column(Modifier.weight(1f)) {
                Text(stringResource(title))
                Text(stringResource(text), color = MaterialTheme.colorScheme.onSurfaceVariant, style = MaterialTheme.typography.bodySmall)
            }
        }
    Text(stringResource(R.string.route))
    Way(R.string.route_direct, R.string.route_direct_text, !computer, true) { model.setViaComputer(false) }
    Way(R.string.route_computer, if (studio == null) R.string.route_computer_first else R.string.route_computer_text, computer, computer || studio != null) { model.setViaComputer(true) }
}

@Composable
private fun Toggle(title: Int, on: Boolean, enabled: Boolean, set: (Boolean) -> Unit) =
    Row(Modifier.fillMaxWidth(), Arrangement.SpaceBetween, Alignment.CenterVertically) {
        Text(stringResource(title), Modifier.weight(1f))
        Switch(on, set, enabled = enabled)
    }

@OptIn(ExperimentalMaterial3Api::class)
@Composable
private fun Folders(model: Model, onDismiss: () -> Unit) {
    val all by read(model) { model.home.phone.folders() }
    var on by remember { mutableStateOf(model.home.folders) }
    ModalBottomSheet({ model.home.folders = on; model.home.changed(); onDismiss() }) {
        LazyColumn {
            items(all.orEmpty(), key = { it.path }) { f ->
                fun flip() { on = if (f.path in on) on - f.path else on + f.path }
                ListItem({ Text(f.path.trimEnd('/')) }, Modifier.clickable { flip() },
                    supportingContent = { Text(pluralStringResource(R.plurals.items, f.count, f.count)) },
                    trailingContent = { Checkbox(f.path in on, { flip() }) })
            }
        }
    }
}

@Composable
private fun Connection(model: Model) = Block(R.string.connection) {
    val link by model.home.link.collectAsStateWithLifecycle()
    val who = remember(link) { model.home.pairing?.who } ?: return@Block
    var leave by remember { mutableStateOf(false) }
    Text("${who.host}:${who.port}", color = MaterialTheme.colorScheme.onSurfaceVariant)
    Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
        OutlinedButton({ model.pages += Page.Pairing }) { Text(stringResource(R.string.change)) }
        TextButton({ leave = true }) { Text(stringResource(R.string.disconnect)) }
    }
    if (leave) AlertDialog({ leave = false }, title = { Text(stringResource(R.string.disconnect)) },
        text = { Text(stringResource(R.string.disconnect_text)) },
        confirmButton = { TextButton({ leave = false; model.forget() }) { Text(stringResource(R.string.disconnect)) } },
        dismissButton = { TextButton({ leave = false }) { Text(stringResource(R.string.cancel)) } })
}

@OptIn(ExperimentalMaterial3Api::class)
@Composable
private fun Files(model: Model, state: State, onDismiss: () -> Unit) = ModalBottomSheet(onDismiss) {
    val rows by read(model, state) { it.backup.rows(state) }
    val again = state in listOf(State.FAILED, State.SKIPPED, State.TRASHED, State.REMOVED)
    Column(Modifier.padding(horizontal = 16.dp), Arrangement.spacedBy(8.dp)) {
        Text(stringResource(state.title), style = MaterialTheme.typography.titleMedium)
        state.explanation?.let { Text(stringResource(it), color = MaterialTheme.colorScheme.onSurfaceVariant) }
        if (again && !rows.isNullOrEmpty()) Button({ model.sendAgain(rows!!.map { it.key }); onDismiss() }) {
            Text(pluralStringResource(R.plurals.send_these, rows!!.size, rows!!.size))
        }
    }
    LazyColumn {
        items(rows.orEmpty(), key = { it.key }) { r ->
            ListItem({ Text(r.name) }, leadingContent = { PhonePicture(r.key, Modifier.size(48.dp)) }, supportingContent = r.why?.let { { Text(reason(r)) } },
                trailingContent = if (again) { { TextButton({ model.sendAgain(listOf(r.key)) }) { Text(stringResource(R.string.send)) } } } else null)
        }
    }
}

@Composable
fun reason(r: BackupRow): String = when (r.why!!) {
    Why.UNREADABLE -> stringResource(R.string.why_unreadable)
    Why.CHANGED -> stringResource(R.string.why_changed)
    Why.NO_ANSWER -> stringResource(R.string.trouble_unreachable)
    Why.REJECTED -> stringResource(R.string.why_rejected, r.detail.orEmpty())
    Why.DIFFERENT_THERE -> stringResource(R.string.why_different)
    Why.NOT_LISTED -> stringResource(R.string.why_not_listed)
    Why.THROWN_AWAY -> stringResource(R.string.why_thrown)
    Why.STUDIO -> stringResource(when (r.detail) {
        "none" -> R.string.studio_none
        "off" -> R.string.studio_off
        "old" -> R.string.studio_old
        "refused_key" -> R.string.studio_key
        "share" -> R.string.studio_share
        "space" -> R.string.studio_space
        "user" -> R.string.studio_user
        "library" -> R.string.studio_library
        "catalog" -> R.string.studio_catalog
        "slow" -> R.string.studio_slow
        "name" -> R.string.studio_name
        "refused" -> R.string.studio_unfiled
        else -> R.string.studio_failed
    })
}

val State.title get() = when (this) {
    State.SAFE -> R.string.state_safe
    State.MISSING -> R.string.state_missing
    State.WAITING -> R.string.state_waiting
    State.TRASHED -> R.string.state_trashed
    State.REMOVED -> R.string.state_removed
    State.REFUSED -> R.string.state_refused
    State.SKIPPED -> R.string.state_skipped
    State.FAILED -> R.string.state_failed
}

private val State.explanation get() = when (this) {
    State.WAITING -> R.string.explain_waiting
    State.TRASHED, State.REMOVED -> R.string.explain_deleted
    State.REFUSED -> R.string.explain_refused
    State.FAILED -> R.string.explain_failed
    else -> null
}
