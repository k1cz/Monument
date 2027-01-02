package app.homephotos

import android.content.ActivityNotFoundException
import android.content.Intent
import android.media.ExifInterface
import android.text.format.Formatter
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.navigationBarsPadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.produceState
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.layout.Layout
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.Constraints
import androidx.compose.ui.unit.dp
import androidx.core.net.toUri
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import app.homephotos.core.Details
import app.homephotos.core.Item
import app.homephotos.core.LocalFile
import app.homephotos.core.Place
import app.homephotos.core.Spot
import app.homephotos.core.State
import java.io.IOException
import java.text.NumberFormat
import java.time.LocalDate
import java.time.LocalDateTime
import java.time.ZoneOffset
import java.time.format.DateTimeFormatter
import java.time.format.FormatStyle
import java.util.Locale
import kotlin.math.abs
import kotlin.math.roundToInt
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext

/** One thing known about a photo. Each has its own place in the panel, so that nothing jumps when another photo comes. */
data class Fact(val label: Int, val value: String?)

/** The photo that the others are compared with. */
data class Pinned(val id: Long, val name: String, val size: Long, val facts: List<Fact>)

/** What the phone's copy of the catalog says about one photo, read at once. */
private class Known(val item: Item, val details: Details?, val place: Place?, val spot: Spot?, val things: List<String>, val marked: List<Pair<Long, String>>, val born: Map<String, LocalDate> = emptyMap())

/** What a photo of the phone says about itself. */
private fun fromFile(item: Item, file: LocalFile): Known {
    val exif = if (item.video) null else try {
        file.open().use { ExifInterface(it) }
    } catch (_: IOException) {
        null        // not every kind of picture has it
    }
    fun long(tag: String) = exif?.getAttributeInt(tag, 0)?.toLong() ?: 0
    fun number(tag: String) = exif?.getAttributeDouble(tag, 0.0)?.takeIf { it > 0 }
    val place = FloatArray(2)
    val camera = listOfNotNull(exif?.getAttribute(ExifInterface.TAG_MAKE), exif?.getAttribute(ExifInterface.TAG_MODEL)).map { it.trim() }
        .let { if (it.size == 2 && it[1].startsWith(it[0], ignoreCase = true)) it.drop(1) else it }.joinToString(" ").ifEmpty { null }
    val details = Details(item.name, file.size, long(ExifInterface.TAG_IMAGE_WIDTH), long(ExifInterface.TAG_IMAGE_LENGTH), item.shot, null, null, camera, emptyList(), emptyList(),
        number(ExifInterface.TAG_F_NUMBER), number(ExifInterface.TAG_EXPOSURE_TIME), number(ExifInterface.TAG_FOCAL_LENGTH), long("ISOSpeedRatings").takeIf { it > 0 })
    return Known(item, details, null, if (exif?.getLatLong(place) == true) Spot(place[0].toDouble(), place[1].toDouble()) else null, emptyList(), emptyList())
}

/** The picture with the panel under it, or next to it when the phone lies on its side. Turning the phone does not start a video again. */
@Composable
fun WithPanel(open: Boolean, panel: @Composable () -> Unit, picture: @Composable () -> Unit) = Layout({ picture(); if (open) panel() }, Modifier.fillMaxSize()) { parts, space ->
    val width = space.maxWidth
    val height = space.maxHeight
    val beside = width > height
    val taken = if (parts.size < 2) 0 else if (beside) minOf(340.dp.roundToPx(), width / 2) else height * 2 / 5
    val first = parts[0].measure(if (beside) Constraints.fixed(width - taken, height) else Constraints.fixed(width, height - taken))
    val second = parts.getOrNull(1)?.measure(if (beside) Constraints.fixed(taken, height) else Constraints.fixed(width, taken))
    layout(width, height) {
        first.place(0, 0)
        second?.place(if (beside) width - taken else 0, if (beside) 0 else height - taken)
    }
}

/** Everything about the photo on the screen. It stays while the user goes from one to the next. */
@Composable
fun InfoPanel(model: Model, item: Item) = Surface(Modifier.fillMaxSize(), color = MaterialTheme.colorScheme.surfaceContainer) {
    val alone = model.home.link.collectAsStateWithLifecycle().value == null
    val own by produceState<Known?>(null, item) { value = item.local?.let { withContext(Dispatchers.IO) { fromFile(item, it.file) } } }
    val there by read(model, item) { l ->
        if (item.local != null) null
        else Known(item, l.catalog.details(item.id), l.library.place(item.id), l.library.spot(item.id), l.library.things(item.id), l.catalog.marked(item.id), l.catalog.born(item.id))
    }
    var shown by remember { mutableStateOf<Known?>(null) }
    val read = if (item.local != null) own else there
    LaunchedEffect(read) { read?.let { shown = it } }       // the previous one stays until the next one is read
    val known = shown ?: return@Surface
    val facts = facts(model, known)
    val size = known.item.local?.file?.size ?: known.details?.size ?: 0
    val other = model.pinned?.takeIf { it.id != known.item.id }
    // the place where the user has scrolled to stays as well
    Column(Modifier.verticalScroll(rememberScrollState()).navigationBarsPadding().padding(16.dp, 12.dp), Arrangement.spacedBy(8.dp)) {
        for (row in facts.indices.chunked(2)) Row(Modifier.fillMaxWidth(), Arrangement.spacedBy(16.dp)) {
            for (n in row) Cell(facts[n], other?.facts?.getOrNull(n)?.takeIf { it.label == facts[n].label },
                if (n == SIZE && other != null) difference(size, other.size) else null, Modifier.weight(1f))
        }
        Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(8.dp)) {
            if (model.pinned == null) TextButton({ model.pinned = Pinned(known.item.id, known.item.name, size, facts) }) { Text(stringResource(R.string.info_compare)) }
            else {
                TextButton({ model.pinned = null }) { Text(stringResource(R.string.info_compare_stop)) }
                Text(other?.let { stringResource(R.string.info_second_line, it.name) } ?: stringResource(R.string.info_go_on), Modifier.weight(1f),
                    MaterialTheme.colorScheme.onSurfaceVariant, style = MaterialTheme.typography.bodySmall, maxLines = 2, overflow = TextOverflow.Ellipsis)
            }
        }
        known.item.local?.takeIf { !alone && it.state != State.SAFE }?.let { Text(stringResource(if (it.state == null) R.string.unsure_text else R.string.only_here_text), color = MaterialTheme.colorScheme.onSurfaceVariant) }
        Rest(model, known)
    }
}

private const val SIZE = 1

@Composable
private fun Cell(fact: Fact, other: Fact?, difference: String?, modifier: Modifier) = Column(modifier) {
    Text(stringResource(fact.label), color = MaterialTheme.colorScheme.onSurfaceVariant, style = MaterialTheme.typography.labelMedium, maxLines = 1, overflow = TextOverflow.Ellipsis)
    Text(listOfNotNull(fact.value ?: "–", difference).joinToString("  "), style = MaterialTheme.typography.bodyMedium, maxLines = 1,
        overflow = if (fact.label == R.string.info_file) TextOverflow.MiddleEllipsis else TextOverflow.Ellipsis)
    if (other != null) Text(other.value ?: "–", maxLines = 1, overflow = if (fact.label == R.string.info_file) TextOverflow.MiddleEllipsis else TextOverflow.Ellipsis,
        color = if (other.value == fact.value) MaterialTheme.colorScheme.onSurfaceVariant else MaterialTheme.colorScheme.primary,
        fontWeight = if (other.value == fact.value) null else FontWeight.Medium, style = MaterialTheme.typography.bodySmall)
}

/** How much larger or smaller than the pinned one. */
private fun difference(size: Long, other: Long): String? {
    if (size <= 0 || other <= 0) return null
    val percent = (100.0 * (size - other) / other).roundToInt()
    return if (percent == 0) null else "(${if (percent > 0) "+" else "−"}${abs(percent)} %)"
}

/** The same things in the same order as in Studio. */
@Composable
private fun facts(model: Model, known: Known): List<Fact> {
    val alone = model.home.link.collectAsStateWithLifecycle().value == null
    val item = known.item
    val d = known.details
    val size = item.local?.file?.size ?: d?.size ?: 0
    val studio by model.home.studio.collectAsStateWithLifecycle()
    val shrinking by model.shrinking.state.collectAsStateWithLifecycle()
    if (item.video && item.local == null && studio != null) LaunchedEffect(Unit) { if (shrinking.all == null) model.shrinking.remember() }
    val format = NumberFormat.getInstance(locale()).apply { maximumFractionDigits = 1 }
    fun number(v: Double) = format.format(v)
    val pixels = d?.takeIf { it.width > 0 }?.let { "${it.width} × ${it.height}" + if (item.video) "" else " · ${number(it.width * it.height / 1e6)} Mpx" }
    val exposure = d?.let {
        listOfNotNull(d.aperture?.takeIf { it > 0 }?.let { "f/" + number(it) },
            d.exposure?.takeIf { it > 0 }?.let { if (it < 1) "1/${(1 / it).roundToInt()} s" else number(it) + " s" },
            d.focal?.takeIf { it > 0 }?.let { number(it) + " mm" }, d.iso?.takeIf { it > 0 }?.let { "ISO $it" }).joinToString(" · ")
    }
    val length = item.seconds.takeIf { it > 0 }?.let { duration(it) + if (size > 0) " · ${number(size * 8 / 1e6 / it)} Mb/s" else "" }
    fun fact(label: Int, value: String?) = Fact(label, value?.ifEmpty { null })
    return listOfNotNull(
        fact(R.string.info_file, item.name),
        fact(R.string.size, size.takeIf { it > 0 }?.let { Formatter.formatShortFileSize(LocalContext.current, it) }),
        fact(R.string.info_pixels, pixels),
        if (item.video) fact(R.string.info_length, length) else fact(R.string.info_exposure, exposure),
        fact(R.string.taken, item.shot?.let { shortTime(it) }),
        fact(R.string.place, known.place?.shown()),
        fact(R.string.camera, d?.camera),
        if (item.video) fact(R.string.info_shrunk, if (item.local == null) shrinkPast(item.name, shrinking.all?.past?.get(item.id), false) else null) else fact(R.string.owner, d?.owner).takeIf { !alone },
    )
}

@Composable
private fun Rest(model: Model, known: Known) {
    val alone = model.home.link.collectAsStateWithLifecycle().value == null
    known.spot?.let { s ->
        val context = LocalContext.current
        Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
            if (!alone) OutlinedButton({ model.pages += Page.Map(focus = s) }) { Text(stringResource(R.string.show_on_map)) }
            // the only way a position can leave the app
            TextButton({
                val at = "%.6f,%.6f".format(Locale.ROOT, s.lat, s.lon)
                try {
                    context.startActivity(Intent(Intent.ACTION_VIEW, "geo:$at?q=$at".toUri()))
                } catch (_: ActivityNotFoundException) {
                    model.say(R.string.no_map_app)
                }
            }) { Text(stringResource(if (alone) R.string.show_on_map else R.string.other_map)) }
        }
    }
    val d = known.details ?: return
    if (d.people.isNotEmpty()) Line(R.string.tab_people, d.people.map { n -> ageOn(known.born[n], known.item.date)?.let { "$n ($it)" } ?: n }.joinToString())
    known.marked.forEach { (id, name) ->
        Row(verticalAlignment = Alignment.CenterVertically) {
            Text(stringResource(R.string.mark_yours, name), Modifier.weight(1f), style = MaterialTheme.typography.bodySmall)
            TextButton({ model.arrange(R.string.who_removed) { mark(id, listOf(known.item.id), false) } }) { Text(stringResource(R.string.remove)) }
        }
    }
    if (known.things.isNotEmpty()) Line(R.string.things, known.things.joinToString())
    if (d.albums.isNotEmpty()) Line(R.string.tab_albums, d.albums.joinToString())
    if (known.item.video) d.owner?.let { Line(R.string.owner, it) }
}

@Composable
private fun Line(label: Int, value: String) = Column {
    Text(stringResource(label), color = MaterialTheme.colorScheme.onSurfaceVariant, style = MaterialTheme.typography.labelMedium)
    Text(value, style = MaterialTheme.typography.bodyMedium)
}

@Composable
private fun shortTime(shot: Long): String = LocalDateTime.ofEpochSecond(shot, 0, ZoneOffset.UTC)
    .format(DateTimeFormatter.ofLocalizedDateTime(FormatStyle.MEDIUM, FormatStyle.MEDIUM).withLocale(locale()))
