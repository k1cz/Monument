package app.homephotos

import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.navigationBarsPadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.LinearProgressIndicator
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.res.pluralStringResource
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.unit.dp
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import app.homephotos.core.About
import app.homephotos.core.DeviceException
import app.homephotos.core.about
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext

/** What the device says about itself, its storage and users. It is asked only when this page is opened. */
@Composable
fun DeviceScreen(model: Model) = Column {
    val link by model.home.link.collectAsStateWithLifecycle()
    val backup by model.home.backup.collectAsStateWithLifecycle()
    val users by read(model) { it.catalog.users() }
    val context = LocalContext.current
    var about by remember { mutableStateOf<About?>(null) }
    var trouble by remember { mutableStateOf<Trouble?>(null) }
    var attempt by rememberSaveable { mutableIntStateOf(0) }
    var ask by remember { mutableStateOf(false) }
    LaunchedEffect(link, attempt) {
        val device = link?.device ?: return@LaunchedEffect
        trouble = null
        try {
            about = withContext(Dispatchers.IO) {
                device.wake()
                device.about()
            }
        } catch (e: DeviceException) {
            trouble = model.home.trouble(e)
        }
    }

    Header(stringResource(R.string.about_device), model::back)
    Column(Modifier.verticalScroll(rememberScrollState()).padding(16.dp).navigationBarsPadding(), Arrangement.spacedBy(12.dp)) {
        val a = about
        when {
            trouble != null -> Block(R.string.about_device) {
                Text(stringResource(trouble!!.text), color = MaterialTheme.colorScheme.error)
                OutlinedButton({ attempt++ }) { Text(stringResource(R.string.try_again)) }
            }
            a == null -> Block(R.string.about_device) {
                Text(stringResource(R.string.asking_device))
                LinearProgressIndicator(Modifier.fillMaxWidth())
            }
            else -> {
                Block(R.string.about_device) {
                    a.version?.let { v -> Fact(stringResource(R.string.firmware), a.build?.let { stringResource(R.string.firmware_build, v, it) } ?: v) }
                    Fact(stringResource(R.string.cable), a.cable ?: stringResource(R.string.not_connected))
                    Fact(stringResource(R.string.wifi), a.wifi?.let { listOfNotNull(it, a.network).joinToString(" · ") } ?: stringResource(R.string.not_connected))
                    OutlinedButton({ ask = true }, enabled = !backup.running) { Text(stringResource(R.string.restart)) }
                    if (backup.running) Text(stringResource(R.string.restart_busy), color = MaterialTheme.colorScheme.onSurfaceVariant,
                        style = MaterialTheme.typography.bodySmall)
                }
                if (a.disks.isNotEmpty()) Block(R.string.storage) {
                    a.disks.forEach { d -> Fact(d.name.ifEmpty { d.kind }, listOf(d.size, d.where, d.kind, d.state).filter { it.isNotEmpty() }.joinToString(" · ")) }
                }
            }
        }
        if (!users.isNullOrEmpty()) Block(R.string.users) {
            users!!.forEach { u ->
                val n = u.count.toInt()
                Fact(if (u.mine) "${u.name} (${stringResource(R.string.you)})" else u.name, pluralStringResource(R.plurals.items, n, n))
            }
        }
        Block(R.string.about_app) {
            Fact(stringResource(R.string.version), remember { context.packageManager.getPackageInfo(context.packageName, 0).versionName.orEmpty() })
        }
    }
    if (ask) AlertDialog({ ask = false }, title = { Text(stringResource(R.string.restart_title)) }, text = { Text(stringResource(R.string.restart_text)) },
        confirmButton = { TextButton({ ask = false; model.restart() }) { Text(stringResource(R.string.restart)) } },
        dismissButton = { TextButton({ ask = false }) { Text(stringResource(R.string.cancel)) } })
}

@Composable
private fun Fact(name: String, value: String) = Row(Modifier.fillMaxWidth(), Arrangement.spacedBy(16.dp)) {
    Text(name, Modifier.weight(1f), MaterialTheme.colorScheme.onSurfaceVariant)
    Text(value, Modifier.weight(1.6f))
}
