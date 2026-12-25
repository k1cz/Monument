package app.homephotos

import android.content.ActivityNotFoundException
import android.content.Intent
import android.text.format.Formatter
import androidx.compose.material3.Button
import androidx.compose.material3.LinearProgressIndicator
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.res.stringResource
import androidx.core.content.FileProvider
import androidx.core.content.pm.PackageInfoCompat
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import app.homephotos.core.AppOffer
import app.homephotos.core.DeviceException
import app.homephotos.core.Journal
import app.homephotos.core.Stopped
import java.io.IOException
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.delay
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.isActive
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext

/** A newer version of the app on the computer. [part] is how much of it is downloaded, null when nothing is going on. */
data class Update(val offer: AppOffer, val part: Float? = null, val trouble: Int? = null)

/** Offers a newer version of the app that Studio has. Android checks that it is signed with the same key and asks before it installs it. */
class Updating(private val home: Home, private val scope: CoroutineScope, private val trouble: (DeviceException) -> StudioTrouble) {
    private val _state = MutableStateFlow<Update?>(null)
    val state = _state.asStateFlow()
    private val dir = home.context.cacheDir.resolve("update")

    private val mine = home.context.run { PackageInfoCompat.getLongVersionCode(packageManager.getPackageInfo(packageName, 0)) }

    /** Runs while the app is on the screen. A computer that does not answer is no trouble here, it is asked again later. */
    suspend fun keep() {
        while (true) {
            look()
            delay(1_800_000)
        }
    }

    suspend fun look() {
        val studio = home.studio.value
        if (_state.value?.part != null) return
        val offer = if (studio == null) null else try {
            withContext(Dispatchers.IO) { studio.newestApp() }?.takeIf { it.code > mine }
        } catch (_: DeviceException) {
            return
        }
        if (offer == null) withContext(Dispatchers.IO) { dir.deleteRecursively() }
        if (offer != _state.value?.offer) _state.value = offer?.let { Update(it) }
    }

    /** Downloads the version and hands it to Android. */
    fun install(open: (Intent) -> Unit) {
        val offer = _state.value?.takeIf { it.part == null }?.offer ?: return
        val studio = home.studio.value ?: return
        _state.value = Update(offer, 0f)
        scope.launch {
            _state.value = try {
                val file = withContext(Dispatchers.IO) {
                    val file = dir.resolve("${offer.sha256.take(16).filter { it.isLetterOrDigit() }}.apk")
                    dir.listFiles()?.forEach { if (it != file) it.delete() }
                    dir.mkdirs()
                    if (dir.usableSpace < 3 * offer.size) throw IOException("No room")
                    var shown = 0f
                    studio.app(offer, file, { !isActive }) {
                        if (it - shown > 0.005f) {
                            shown = it
                            _state.value = Update(offer, it)
                        }
                    }
                    file
                }
                val uri = FileProvider.getUriForFile(home.context, "${home.context.packageName}.share", file)
                open(Intent(Intent.ACTION_VIEW).setDataAndType(uri, "application/vnd.android.package-archive").addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION))
                Update(offer)
            } catch (e: DeviceException) {
                Update(offer, trouble = if (e.status == 409) R.string.update_changed else if (e.status == 0) trouble(e).text else {
                    home.journal.add("Update: HTTP ${e.status}, ${e.message}")
                    R.string.update_failed
                })
            } catch (e: IOException) {
                home.journal.add("Update: ${Journal.brief(e)}")
                Update(offer, trouble = if (e.message == "No room") R.string.film_full else R.string.update_failed)
            } catch (_: ActivityNotFoundException) {
                Update(offer, trouble = R.string.update_failed)
            } catch (_: Stopped) {
                Update(offer)
            }
            if (_state.value?.trouble == R.string.update_changed) look()
        }
    }
}

@Composable
fun UpdateBlock(model: Model, u: Update) = Block(R.string.update_title) {
    val context = LocalContext.current
    Text(stringResource(R.string.update_text, u.offer.name, Formatter.formatShortFileSize(context, u.offer.size)))
    u.trouble?.let { Text(stringResource(it), color = MaterialTheme.colorScheme.error) }
    val part = u.part
    if (part == null) Button({ model.updating.install { context.startActivity(it) } }) { Text(stringResource(R.string.update_install)) }
    else LinearProgressIndicator({ part }, Modifier.fillMaxWidth())
}
