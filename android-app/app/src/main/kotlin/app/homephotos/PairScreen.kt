package app.homephotos

import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.imePadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.safeDrawingPadding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.AssistChip
import androidx.compose.material3.Button
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.text.input.PasswordVisualTransformation
import androidx.compose.ui.unit.dp
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import app.homephotos.core.Credentials
import com.journeyapps.barcodescanner.ScanContract
import com.journeyapps.barcodescanner.ScanOptions

@Composable
fun PairScreen(model: Model) {
    val old = remember { model.home.pairing?.who }
    var host by remember { mutableStateOf(old?.host.orEmpty()) }
    var port by remember { mutableStateOf("${old?.port ?: 8201}") }
    var clid by remember { mutableStateOf(old?.clid.orEmpty()) }
    // Plain remember on purpose: the key must not get into the saved state of the screen. The stored one is never shown.
    var auth by remember { mutableStateOf("") }
    var serial by remember { mutableStateOf(old?.serial.orEmpty()) }
    val state by model.pairState.collectAsStateWithLifecycle()
    val found by model.found.collectAsStateWithLifecycle()
    val working = state == PairState.Working
    val prompt = stringResource(R.string.pair_scan_prompt)
    // The scanned text goes straight to pairing and is kept nowhere.
    val scan = rememberLauncherForActivityResult(ScanContract()) { r -> r.contents?.let(model::pairFromCode) }

    Column(Modifier.fillMaxSize().safeDrawingPadding().imePadding().verticalScroll(rememberScrollState()).padding(24.dp),
        Arrangement.spacedBy(14.dp)) {
        Text(stringResource(R.string.pair_title), style = MaterialTheme.typography.headlineSmall)
        Text(stringResource(R.string.pair_intro), color = MaterialTheme.colorScheme.onSurfaceVariant)
        Button({
            model.pairState.value = PairState.Idle
            scan.launch(ScanOptions().setDesiredBarcodeFormats(ScanOptions.QR_CODE).setPrompt(prompt).setBeepEnabled(false)
                .setOrientationLocked(false))
        }, enabled = !working) { Text(stringResource(R.string.pair_scan)) }
        Text(stringResource(R.string.pair_by_hand), color = MaterialTheme.colorScheme.onSurfaceVariant)
        OutlinedTextField(host, { host = it.trim() }, Modifier.fillMaxWidth(), label = { Text(stringResource(R.string.pair_host)) },
            singleLine = true, keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Uri))
        OutlinedButton({ model.find(port.toIntOrNull() ?: 8201) }, enabled = !working) { Text(stringResource(R.string.pair_find)) }
        found?.let { list ->
            if (list.isEmpty()) Text(stringResource(R.string.pair_none), style = MaterialTheme.typography.bodySmall)
            Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) { list.forEach { AssistChip({ host = it }, { Text(it) }) } }
        }
        OutlinedTextField(clid, { clid = it.trim() }, Modifier.fillMaxWidth(), label = { Text("clid") }, singleLine = true,
            keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Number))
        OutlinedTextField(auth, { auth = it.trim() }, Modifier.fillMaxWidth(), label = { Text("Authorization") }, singleLine = true,
            placeholder = { if (old != null) Text(stringResource(R.string.pair_keep)) },
            visualTransformation = PasswordVisualTransformation(),
            keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Password, autoCorrectEnabled = false))
        OutlinedTextField(serial, { serial = it.trim() }, Modifier.fillMaxWidth(), label = { Text(stringResource(R.string.pair_serial)) },
            singleLine = true)
        OutlinedTextField(port, { port = it.filter(Char::isDigit) }, Modifier.fillMaxWidth(), label = { Text(stringResource(R.string.pair_port)) },
            singleLine = true, keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Number))
        (state as? PairState.Failed)?.let { Text(stringResource(it.message), color = MaterialTheme.colorScheme.error) }
        Row(horizontalArrangement = Arrangement.spacedBy(12.dp)) {
            Button({ model.pair(Credentials(host, port.toIntOrNull() ?: 8201, clid, auth.ifEmpty { old?.auth.orEmpty() }, serial)) },
                enabled = !working && host.isNotEmpty() && clid.isNotEmpty() && (auth.isNotEmpty() || old != null)) {
                Text(stringResource(R.string.pair_connect))
            }
            if (old != null) TextButton(model::back) { Text(stringResource(R.string.cancel)) }
            if (working) CircularProgressIndicator(Modifier.size(28.dp))
        }
        NotesButton(model)
        Text(stringResource(R.string.pair_note), style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
    }
}
