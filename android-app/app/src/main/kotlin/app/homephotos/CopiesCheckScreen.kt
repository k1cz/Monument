package app.homephotos

import android.text.format.DateUtils
import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.aspectRatio
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.grid.GridCells
import androidx.compose.foundation.lazy.grid.LazyVerticalGrid
import androidx.compose.foundation.lazy.grid.items
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.LinearProgressIndicator
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.unit.dp
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import app.homephotos.core.CheckFailed
import app.homephotos.core.Checked
import app.homephotos.core.Checks
import app.homephotos.core.DeviceException
import app.homephotos.core.Shelf
import app.homephotos.core.Studio
import java.text.NumberFormat
import java.time.YearMonth
import java.time.format.DateTimeFormatter
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext

private class Answer<T>(val value: T?, val trouble: Int? = null)

/** Something only to look at: asked when the page opens, and again after a failure by a button. */
@Composable
private fun <T> asked(model: Model, vararg keys: Any?, again: Int, what: Studio.(serial: String) -> T): Answer<T>? {
    var got by remember(*keys) { mutableStateOf<Answer<T>?>(null) }
    LaunchedEffect(*keys, again) {
        got = null
        val studio = model.home.studio.value ?: return@LaunchedEffect
        got = try {
            Answer(withContext(Dispatchers.IO) { studio.what(model.home.pairing?.who?.serial.orEmpty()) })
        } catch (e: DeviceException) {
            Answer(null, if (e is CheckFailed) (if (e.why == "old") R.string.shrink_old else R.string.copies_check_gone) else model.studioTrouble(e).text)
        }
    }
    return got
}

@Composable
private fun Asking(got: Answer<*>?, onAgain: () -> Unit) {
    if (got == null) LinearProgressIndicator(Modifier.fillMaxWidth().padding(16.dp))
    got?.trouble?.let {
        Column(Modifier.padding(16.dp), Arrangement.spacedBy(10.dp)) {
            Text(stringResource(it), color = MaterialTheme.colorScheme.error)
            OutlinedButton(onAgain) { Text(stringResource(R.string.try_again)) }
        }
    }
}

private val Checked.State.title get() = when (this) {
    Checked.State.DAMAGED -> R.string.check_damaged
    Checked.State.UNREAD -> R.string.check_unread
    Checked.State.MISSING -> R.string.check_missing
    Checked.State.VERSION -> R.string.check_version
    Checked.State.NAMED -> R.string.check_named
    Checked.State.PENDING -> R.string.check_pending
    Checked.State.SAME -> R.string.check_same
}

private val Checked.State.text get() = when (this) {
    Checked.State.DAMAGED -> R.string.check_damaged_text
    Checked.State.UNREAD -> R.string.check_unread_text
    Checked.State.MISSING -> R.string.check_missing_text
    Checked.State.VERSION -> R.string.check_version_text
    Checked.State.NAMED -> R.string.check_named_text
    Checked.State.PENDING -> R.string.check_pending_text
    Checked.State.SAME -> R.string.check_same_text
}

private val BAD = setOf(Checked.State.DAMAGED, Checked.State.UNREAD, Checked.State.MISSING)

@Composable
fun CopiesCheckScreen(model: Model) = Column(Modifier.fillMaxSize()) {
    var again by remember { mutableIntStateOf(0) }
    val got = asked<Checks>(model, Unit, again = again) { checks(it) }
    Header(stringResource(R.string.copies_check), model::back)
    Asking(got) { again++ }
    val checks = got?.value ?: return@Column
    LazyColumn(contentPadding = PaddingValues(12.dp), verticalArrangement = Arrangement.spacedBy(10.dp)) {
        item { Small(stringResource(if (!checks.ready) R.string.film_catalog else if (checks.copies.isEmpty()) R.string.copies_check_none else R.string.copies_check_text), Modifier.padding(4.dp, 0.dp)) }
        items(checks.copies, key = { it.id }) { c -> Copy(model, c, checks.mine) }
    }
}

@Composable
private fun Copy(model: Model, c: Checked, mine: Int) = Column(Modifier.fillMaxWidth().clip(RoundedCornerShape(16.dp)).background(MaterialTheme.colorScheme.surfaceContainer).padding(vertical = 12.dp)) {
    fun n(s: Checked.State) = c.counts[s] ?: 0
    val num = NumberFormat.getIntegerInstance(locale())
    val sum = Modifier.padding(16.dp, 2.dp)
    Text(c.path, sum, style = MaterialTheme.typography.titleSmall)
    Small(when {
        c.running -> stringResource(R.string.check_running)
        c.waiting -> stringResource(R.string.check_waiting)
        c.error -> stringResource(R.string.check_error)
        c.finished != null -> stringResource(R.string.check_finished, DateUtils.getRelativeTimeSpanString(c.finished!! * 1000, System.currentTimeMillis(), DateUtils.MINUTE_IN_MILLIS).toString())
        else -> stringResource(R.string.check_never)
    }, sum)
    if (c.running && c.total > 0) LinearProgressIndicator({ c.done.toFloat() / c.total }, Modifier.fillMaxWidth().padding(16.dp, 6.dp))
    if (!c.scanned) return@Column
    val bad = BAD.sumOf(::n)
    Text(if (bad == 0 && n(Checked.State.PENDING) == 0) stringResource(R.string.check_whole, num.format(mine)) else if (n(Checked.State.MISSING) > 0) stringResource(R.string.check_lacks, num.format(mine), num.format(n(Checked.State.MISSING)))
        else stringResource(R.string.check_look), sum, if (bad > 0) MaterialTheme.colorScheme.error else MaterialTheme.colorScheme.onSurface, style = MaterialTheme.typography.bodyMedium)
    Checked.State.entries.filter { n(it) > 0 }.forEach { s ->
        Row(Modifier.fillMaxWidth().clickable { model.pages += Page.Checked(c.id, s) }.padding(16.dp, 10.dp), Arrangement.SpaceBetween, Alignment.CenterVertically) {
            Text(stringResource(s.title), color = if (s in BAD) MaterialTheme.colorScheme.error else MaterialTheme.colorScheme.onSurface)
            Text(num.format(n(s)), color = MaterialTheme.colorScheme.onSurfaceVariant)
        }
    }
}

@Composable
fun CheckedScreen(model: Model, copy: Long, state: Checked.State) = Column(Modifier.fillMaxSize()) {
    var again by remember { mutableIntStateOf(0) }
    var chosen by rememberSaveable { mutableStateOf<String?>(null) }
    val context = LocalContext.current
    val device = model.home.link.collectAsStateWithLifecycle().value?.device
    val months = asked<List<Pair<String, Int>>>(model, copy, state, again = again) { checkMonths(copy, state, it) }
    val month = chosen ?: months?.value?.firstOrNull()?.first
    val ids = if (month == null) null else asked<List<Long>>(model, copy, state, month, again = again) { checkPhotos(copy, state, month, it) }
    val photos by read(model, ids?.value) { l -> ids?.value?.mapNotNull(l.catalog::item) }
    val undated = stringResource(R.string.no_date)
    val format = DateTimeFormatter.ofPattern("LLLL yyyy", locale())
    fun called(m: String) = if (m == "none") undated else YearMonth.parse(m).format(format)
    Header(stringResource(state.title), model::back)
    Small(stringResource(state.text), Modifier.padding(16.dp, 4.dp))
    if (month != null) Row(Modifier.padding(12.dp, 0.dp)) {
        Choice(R.string.month, called(month), true, { months?.value.orEmpty().map { (m, n) -> Option(m, called(m), "$n") } }) { chosen = it }
    }
    Asking(if (month == null) months else ids) { again++ }
    if (months?.value?.isEmpty() == true) Small(stringResource(R.string.check_empty), Modifier.padding(16.dp))
    val all = photos.orEmpty()
    LazyVerticalGrid(GridCells.Adaptive(104.dp), Modifier.weight(1f), contentPadding = PaddingValues(12.dp), horizontalArrangement = Arrangement.spacedBy(4.dp), verticalArrangement = Arrangement.spacedBy(4.dp)) {
        items(all, key = { it.id }) { i ->
            Picture(remember(i.id, i.version, device) { thumbnail(context, device, i) }, i.name, Modifier.aspectRatio(1f).clip(RoundedCornerShape(8.dp)).background(MaterialTheme.colorScheme.surfaceContainerHigh)
                .clickable { model.pages += Page.Viewer(all, all.indexOf(i), Shelf.Library) }, ContentScale.Crop)
        }
    }
}
