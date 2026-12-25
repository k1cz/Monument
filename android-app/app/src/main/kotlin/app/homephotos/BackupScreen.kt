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
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ColumnScope
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.Button
import androidx.compose.material3.Card
import androidx.compose.material3.CardDefaults
import androidx.compose.material3.Checkbox
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.Icon
import androidx.compose.material3.LinearProgressIndicator
import androidx.compose.material3.ListItem
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.ModalBottomSheet
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.Switch
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.res.pluralStringResource
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.unit.dp
import androidx.lifecycle.compose.LifecycleResumeEffect
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import app.homephotos.core.BackupRow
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
    val ask = rememberLauncherForActivityResult(RequestMultiplePermissions()) { resumed++ }
    var listed by remember { mutableStateOf<State?>(null) }

    Header(stringResource(R.string.tab_backup))
    LazyColumn(contentPadding = PaddingValues(16.dp), verticalArrangement = Arrangement.spacedBy(12.dp)) {
        if (access == Access.NONE || access == Access.NO_LOCATION) {
            item {
                Block(R.string.access_title) {
                    Text(stringResource(R.string.access_text))
                    Button({ ask.launch(PERMISSIONS) }) { Text(stringResource(R.string.access_allow)) }
                    TextButton({ context.startActivity(appSettings(context)) }) { Text(stringResource(R.string.open_settings)) }
                }
            }
            return@LazyColumn
        }
        if (access == Access.ONLY_SELECTED) item {
            Block(R.string.partial_title) {
                Text(stringResource(R.string.partial_text))
                OutlinedButton({ context.startActivity(appSettings(context)) }) { Text(stringResource(R.string.open_settings)) }
            }
        }
        if (!decided) item { FirstRun(model, counts, status) } else item { Overview(model, counts, status) { listed = it } }
        item {
            OutlinedButton({ model.pages += Page.Folders }, Modifier.fillMaxWidth()) {
                Icon(painterResource(R.drawable.ic_phone), null, Modifier.padding(end = 8.dp))
                Text(stringResource(R.string.phone_folders_browse))
            }
        }
        item { Settings(model, resumed) }
        item { Connection(model) }
        item { StudioCard(model) }
        item { NotesButton(model) }
    }
    listed?.let { s -> Files(model, s) { listed = null } }
}

@Composable
fun Block(title: Int, content: @Composable ColumnScope.() -> Unit) =
    Card(Modifier.fillMaxWidth(), colors = CardDefaults.cardColors(MaterialTheme.colorScheme.surfaceContainer)) {
        Column(Modifier.padding(16.dp), Arrangement.spacedBy(10.dp)) {
            Text(stringResource(title), style = MaterialTheme.typography.titleMedium)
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
private fun Overview(model: Model, counts: Map<State, Int>?, status: BackupStatus, onList: (State) -> Unit) = Block(R.string.state_title) {
    val context = LocalContext.current
    val progress = status.progress
    status.trouble?.let { Text(stringResource(it.text), color = MaterialTheme.colorScheme.error) }
    counts.orEmpty().toSortedMap().forEach { (state, n) ->
        Row(Modifier.fillMaxWidth().let { if (state == State.SAFE) it else it.clickable { onList(state) } }.padding(vertical = 4.dp), Arrangement.SpaceBetween) {
            Text(stringResource(state.title), color = if (state == State.FAILED) MaterialTheme.colorScheme.error else MaterialTheme.colorScheme.onSurface)
            Text("$n")
        }
    }
    if (status.running) {
        if (progress?.file != null) {
            Sending(progress)
            Overall(progress)
        } else {
            Text(stringResource(R.string.first_checking), style = MaterialTheme.typography.bodySmall)
            LinearProgressIndicator(Modifier.fillMaxWidth())
        }
        Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
            if (progress != null) Button({ model.pages += Page.Uploads }) { Text(stringResource(R.string.show_uploads)) }
            OutlinedButton({ BackupWorker.stop(context) }) { Text(stringResource(R.string.stop)) }
        }
    } else {
        if (status.checked > 0) Text(stringResource(R.string.last_check, DateUtils.getRelativeTimeSpanString(status.checked * 1000).toString()),
            color = MaterialTheme.colorScheme.onSurfaceVariant, style = MaterialTheme.typography.bodySmall)
        Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
            Button({ BackupWorker.now(context) }) { Text(stringResource(R.string.back_up_now)) }
            if (progress != null) OutlinedButton({ model.pages += Page.Uploads }) { Text(stringResource(R.string.show_uploads)) }
        }
    }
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
    OutlinedButton({ model.pages += Page.AboutDevice }) { Text(stringResource(R.string.about_device)) }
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
