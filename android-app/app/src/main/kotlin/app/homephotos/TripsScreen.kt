package app.homephotos

import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.aspectRatio
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.lazy.grid.GridCells
import androidx.compose.foundation.lazy.grid.GridItemSpan
import androidx.compose.foundation.lazy.grid.LazyVerticalGrid
import androidx.compose.foundation.lazy.grid.items
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.DropdownMenu
import androidx.compose.material3.DropdownMenuItem
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import android.Manifest
import android.appwidget.AppWidgetManager
import android.content.ComponentName
import android.content.pm.PackageManager
import android.os.Build
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts.RequestPermission
import androidx.compose.material3.TextButton
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.res.pluralStringResource
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import app.homephotos.core.Shelf
import app.homephotos.core.Trip
import coil3.compose.AsyncImage
import java.time.LocalDate
import java.time.format.DateTimeFormatter

/** Photos from around this day in earlier years. */
@Composable
fun MemoriesScreen(model: Model) {
    var ago by rememberSaveable { mutableStateOf(0L) }
    val day = LocalDate.now().plusDays(ago)
    val name = day.format(DateTimeFormatter.ofPattern(if (locale().language == "cs") "d. MMMM" else "MMMM d", locale()))
    PhotosScreen(model, Shelf.Memories(day), name, model::back, R.string.no_memories, above = {
        Text(stringResource(R.string.memories_text), Modifier.padding(16.dp, 0.dp, 16.dp, 8.dp), MaterialTheme.colorScheme.onSurfaceVariant,
            style = MaterialTheme.typography.bodySmall)
        Column(Modifier.padding(16.dp, 0.dp, 16.dp, 8.dp)) { Reminders(model) }
    }) {
        if (ago != 0L) Action(R.drawable.ic_clock, R.string.today) { ago = 0 }
        Action(R.drawable.ic_previous, R.string.day_before) { ago-- }
        Action(R.drawable.ic_next, R.string.day_after) { ago++ }
    }
}

/** The morning notification and the widget. */
@Composable
private fun Reminders(model: Model) {
    val context = LocalContext.current
    val home = model.home
    var on by remember { mutableStateOf(home.morning) }
    fun set(yes: Boolean) {
        home.morning = yes
        on = yes
        MemoriesWorker.morning(context)
    }
    val ask = rememberLauncherForActivityResult(RequestPermission()) { if (it) set(true) else model.say(R.string.morning_denied) }
    Choice(R.string.morning, on) { yes ->
        if (yes && Build.VERSION.SDK_INT >= 33 && context.checkSelfPermission(Manifest.permission.POST_NOTIFICATIONS) != PackageManager.PERMISSION_GRANTED)
            ask.launch(Manifest.permission.POST_NOTIFICATIONS) else set(yes)
    }
    val widgets = remember { AppWidgetManager.getInstance(context) }
    if (widgets.isRequestPinAppWidgetSupported) TextButton({ widgets.requestPinAppWidget(ComponentName(context, MemoriesWidget::class.java), null, null) }) {
        Text(stringResource(R.string.widget_add))
    }
}

@Composable
private fun Trip.title(): String {
    name?.let { return it }
    val home = java.util.Locale.Builder().setRegion("CZ").build().getDisplayCountry(locale())
    val where = place?.let { if (it.country == home || it.town.isEmpty()) it.town.ifEmpty { it.country } else it.shown() }
    return where ?: stringResource(R.string.unknown_place)
}

@Composable
fun TripsScreen(model: Model) = Column {
    val trips by read(model) { it.library.trips() }
    val device = model.home.link.collectAsStateWithLifecycle().value?.device
    val context = LocalContext.current
    LaunchedEffect(Unit) { model.asking.shareNow() }
    Header(stringResource(R.string.trips), model::back)
    SyncStrip(model)
    if (trips?.isEmpty() == true) return@Column Empty(stringResource(R.string.no_trips))
    LazyVerticalGrid(GridCells.Adaptive(160.dp), contentPadding = PaddingValues(12.dp), horizontalArrangement = Arrangement.spacedBy(12.dp),
        verticalArrangement = Arrangement.spacedBy(16.dp)) {
        item(span = { GridItemSpan(maxLineSpan) }) {
            Text(stringResource(R.string.trips_text), color = MaterialTheme.colorScheme.onSurfaceVariant, style = MaterialTheme.typography.bodySmall)
        }
        trips.orEmpty().groupBy { it.first.year }.forEach { (year, list) ->
            item(key = "y$year", span = { GridItemSpan(maxLineSpan) }) { Text("$year", style = MaterialTheme.typography.titleMedium) }
            items(list, key = { it.id }) { t ->
                val name = t.title()
                val dates = range(t.first, t.last)
                Column(Modifier.clickable { model.pages += Page.Photos(Shelf.OfTrip(t.id), name) }) {
                    AsyncImage(remember(t.cover.id, device) { device?.let { thumbnail(context, it, t.cover.id, t.cover.version) } }, null,
                        Modifier.fillMaxWidth().aspectRatio(1.4f).clip(RoundedCornerShape(16.dp)).background(MaterialTheme.colorScheme.surfaceContainerHigh),
                        contentScale = ContentScale.Crop)
                    Text(name, Modifier.padding(4.dp, 6.dp, 4.dp, 0.dp), style = MaterialTheme.typography.titleSmall, maxLines = 1, overflow = TextOverflow.Ellipsis)
                    Text(dates, Modifier.padding(4.dp, 0.dp), MaterialTheme.colorScheme.onSurfaceVariant, style = MaterialTheme.typography.bodySmall)
                    Text(pluralStringResource(R.plurals.items, t.items.size, t.items.size), Modifier.padding(4.dp, 0.dp),
                        MaterialTheme.colorScheme.onSurfaceVariant, style = MaterialTheme.typography.bodySmall)
                }
            }
        }
    }
}

/** Offers to keep a trip as an album, and to call it differently. */
@Composable
fun TripMenu(model: Model, id: Long, title: String) {
    val trip by read(model, id) { l -> l.library.trips().find { it.id == id } }
    var open by remember { mutableStateOf(false) }
    var album by remember { mutableStateOf(false) }
    var rename by remember { mutableStateOf(false) }
    val t = trip ?: return
    val dates = range(t.first, t.last)
    val automatic = t.copy(name = null).title()
    fun call(name: String) {
        model.arrange { nameTrip(t, name) }
        model.pages[model.pages.lastIndex] = Page.Photos(Shelf.OfTrip(id), name.ifEmpty { automatic })
    }
    Box {
        Action(R.drawable.ic_more, R.string.more) { open = true }
        DropdownMenu(open, { open = false }) {
            DropdownMenuItem({ Text(stringResource(R.string.trip_rename)) }, { open = false; rename = true })
            if (t.name != null) DropdownMenuItem({ Text(stringResource(R.string.trip_automatic, automatic)) }, { open = false; call("") })
            DropdownMenuItem({ Text(stringResource(R.string.make_album)) }, { open = false; album = true })
        }
    }
    if (rename) NameDialog(R.string.trip_rename, title, { rename = false }, label = R.string.trip_name) { rename = false; call(it.take(100)) }
    if (album) NameDialog(R.string.make_album, "", { album = false }, t.name ?: "$title $dates") { name ->
        album = false
        model.change(R.string.added) { createAlbum(name, t.items.map { it.id }) }
    }
}
