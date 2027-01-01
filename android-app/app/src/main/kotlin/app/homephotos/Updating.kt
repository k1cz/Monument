package app.homephotos

import android.content.ActivityNotFoundException
import android.content.Intent
import android.text.format.DateUtils
import android.text.format.Formatter
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.material3.Button
import androidx.compose.material3.LinearProgressIndicator
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.Text
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalConfiguration
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.unit.dp
import androidx.core.content.FileProvider
import androidx.core.content.pm.PackageInfoCompat
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import app.homephotos.core.AppOffer
import app.homephotos.core.DeviceException
import app.homephotos.core.Journal
import app.homephotos.core.News
import app.homephotos.core.Stopped
import app.homephotos.core.news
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

    val mine = home.context.run { PackageInfoCompat.getLongVersionCode(packageManager.getPackageInfo(packageName, 0)) }

    /** When the computer was asked the last time. [silent] means that it did not answer then. */
    data class Asked(val at: Long = 0, val silent: Boolean = false, val asking: Boolean = false)
    private val _asked = MutableStateFlow(Asked())
    val asked = _asked.asStateFlow()

    /** Runs while the app is on the screen. A computer that does not answer is asked again soon, then less and less often. */
    suspend fun keep() {
        var silent = 0
        while (true) {
            look()
            silent = if (_asked.value.silent) silent + 1 else 0
            delay(if (silent == 0) 1_800_000 else minOf(60_000L * silent, 600_000))
        }
    }

    fun ask() = scope.launch { look() }

    suspend fun look() {
        val studio = home.studio.value
        if (_state.value?.part != null || _asked.value.asking) return
        val before = _asked.value
        _asked.value = before.copy(asking = true)
        var now = before
        val offer = try {
            val newest = if (studio == null) null else withContext(Dispatchers.IO) { studio.newestApp() }
            now = Asked(System.currentTimeMillis())
            newest?.takeIf { it.code > mine }
        } catch (e: DeviceException) {
            if (!before.silent) home.journal.add("Update: the computer was asked, " + if (e.status > 0) "HTTP ${e.status}" else Journal.brief(e.cause ?: e))
            now = Asked(System.currentTimeMillis(), silent = true)
            return
        } finally {
            _asked.value = now.copy(asking = false)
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

/** Which version runs and whether the computer has a newer one. */
@Composable
fun VersionBlock(model: Model) = Block(R.string.about_app) {
    val context = LocalContext.current
    val asked by model.updating.asked.collectAsStateWithLifecycle()
    Text(stringResource(R.string.version_runs, remember { context.packageManager.getPackageInfo(context.packageName, 0).versionName.orEmpty() }))
    val at = DateUtils.formatDateTime(context, asked.at, DateUtils.FORMAT_SHOW_TIME)
    Text(when {
        asked.asking || asked.at == 0L -> stringResource(R.string.version_asking)
        asked.silent -> stringResource(R.string.version_silent, at)
        else -> stringResource(R.string.version_newest, at)
    }, color = MaterialTheme.colorScheme.onSurfaceVariant, style = MaterialTheme.typography.bodySmall)
    OutlinedButton({ model.updating.ask() }, enabled = !asked.asking) { Text(stringResource(R.string.version_ask)) }
    val own = remember { news(context.assets.open("news.json").use { it.readBytes().decodeToString() }) }
    var open by remember { mutableStateOf(false) }
    TextButton({ open = !open }) { Text(stringResource(if (open) R.string.news_hide else R.string.news_show)) }
    if (open) Novelties(own)
}

/** What versions brought. With more of them each has its number above. */
@Composable
private fun Novelties(news: List<News>) {
    val czech = LocalConfiguration.current.locales[0].language == "cs"
    for (v in news) Column(verticalArrangement = Arrangement.spacedBy(4.dp)) {
        if (news.size > 1) Text(v.name, style = MaterialTheme.typography.titleSmall)
        for (t in if (czech) v.cs else v.en) Row {
            Text("•  ", style = MaterialTheme.typography.bodyMedium)
            Text(t, style = MaterialTheme.typography.bodyMedium)
        }
    }
}

@Composable
fun UpdateBlock(model: Model, u: Update) = Block(R.string.update_title) {
    val context = LocalContext.current
    Text(stringResource(R.string.update_text, u.offer.name, Formatter.formatShortFileSize(context, u.offer.size)))
    Novelties(u.offer.news.filter { it.code > model.updating.mine })
    u.trouble?.let { Text(stringResource(it), color = MaterialTheme.colorScheme.error) }
    val part = u.part
    if (part == null) Button({ model.updating.install { context.startActivity(it) } }) { Text(stringResource(R.string.update_install)) }
    else LinearProgressIndicator({ part }, Modifier.fillMaxWidth())
}
