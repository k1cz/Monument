package app.homephotos

import androidx.activity.compose.BackHandler
import androidx.compose.foundation.ExperimentalFoundationApi
import androidx.compose.foundation.background
import androidx.compose.foundation.combinedClickable
import androidx.compose.foundation.gestures.detectVerticalDragGestures
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.BoxWithConstraints
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.aspectRatio
import androidx.compose.foundation.layout.fillMaxHeight
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.offset
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.grid.GridCells
import androidx.compose.foundation.lazy.grid.GridItemSpan
import androidx.compose.foundation.lazy.grid.LazyGridState
import androidx.compose.foundation.lazy.grid.LazyVerticalGrid
import androidx.compose.foundation.lazy.grid.items
import androidx.compose.foundation.lazy.grid.rememberLazyGridState
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.Icon
import androidx.compose.material3.ListItem
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.ModalBottomSheet
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.material3.pulltorefresh.PullToRefreshBox
import androidx.compose.runtime.Composable
import androidx.compose.runtime.derivedStateOf
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.input.pointer.pointerInput
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.platform.LocalConfiguration
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.platform.LocalDensity
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.res.pluralStringResource
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.selected
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import app.homephotos.core.Device
import app.homephotos.core.Item
import app.homephotos.core.Shelf
import coil3.compose.AsyncImage
import coil3.request.ImageRequest
import java.time.LocalDate
import java.time.format.DateTimeFormatter
import java.time.format.FormatStyle
import java.util.Locale
import kotlin.math.roundToInt
import kotlinx.coroutines.launch

/** The grid is one flat list of day titles and photos. */
private sealed interface Cell {
    data class Day(val epochDay: Long?) : Cell
    data class Photo(val item: Item, val index: Int) : Cell
}

private fun cells(items: List<Item>, days: Boolean): List<Cell> = buildList(items.size + items.size / 8) {
    var last: Long? = -1
    items.forEachIndexed { n, it ->
        val day = it.shot?.let { s -> Math.floorDiv(s, 86400L) }
        if (days && (day != last || n == 0)) add(Cell.Day(day))
        last = day
        add(Cell.Photo(it, n))
    }
}

@Composable
fun locale(): Locale = LocalConfiguration.current.locales[0]

fun thumbnail(context: coil3.PlatformContext, device: Device, id: Long, version: Long) =
    // The version is only in the cache key: the device gets nothing it does not know.
    ImageRequest.Builder(context).data(device.thumbnail(id).toString()).memoryCacheKey("tn$id.$version").diskCacheKey("tn$id.$version").build()

@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun PhotosScreen(model: Model, shelf: Shelf, title: String, onBack: (() -> Unit)? = null) {
    val items by read(model, shelf) { l -> l.catalog.items(shelf).let { it to cells(it, days = shelf != Shelf.Trash) } }
    var picked by remember { mutableStateOf(emptySet<Long>()) }
    val sync by model.home.sync.collectAsStateWithLifecycle()
    BackHandler(picked.isNotEmpty()) { picked = emptySet() }

    Column {
        if (picked.isEmpty()) Header(title, onBack) { if (shelf is Shelf.InAlbum) AlbumMenu(model, shelf.id, title) }
        else Header(pluralStringResource(R.plurals.selected, picked.size, picked.size), { picked = emptySet() }, R.drawable.ic_close) {
            Selection(model, shelf, items?.first.orEmpty().filter { it.id in picked }) { picked = emptySet() }
        }
        SyncStrip(model)
        PullToRefreshBox(sync.running && items != null, { model.refresh() }, Modifier.weight(1f)) {
            val (list, cells) = items ?: return@PullToRefreshBox
            if (list.isEmpty()) return@PullToRefreshBox Empty(stringResource(if (shelf == Shelf.Library) R.string.empty_library else R.string.empty))
            val state = rememberLazyGridState()
            Grid(model, cells, state, picked, onOpen = { cell ->
                if (picked.isEmpty()) model.pages += Page.Viewer(list, cell.index, shelf)
                else picked = if (cell.item.id in picked) picked - cell.item.id else picked + cell.item.id
            }, onPick = { picked = picked + it.item.id })
            if (cells.size > 200) FastScroll(state, cells, Modifier.align(Alignment.CenterEnd))
        }
    }
}

@OptIn(ExperimentalFoundationApi::class)
@Composable
private fun Grid(model: Model, cells: List<Cell>, state: LazyGridState, picked: Set<Long>, onOpen: (Cell.Photo) -> Unit, onPick: (Cell.Photo) -> Unit) {
    val link by model.home.link.collectAsStateWithLifecycle()
    val device = link?.device ?: return
    val context = LocalContext.current
    val day = DateTimeFormatter.ofLocalizedDate(FormatStyle.FULL).withLocale(locale())
    LazyVerticalGrid(GridCells.Adaptive(88.dp), Modifier.fillMaxSize(), state, horizontalArrangement = Arrangement.spacedBy(2.dp),
        verticalArrangement = Arrangement.spacedBy(2.dp)) {
        items(cells, key = { if (it is Cell.Photo) it.item.id else "d${(it as Cell.Day).epochDay}" },
            span = { GridItemSpan(if (it is Cell.Day) maxLineSpan else 1) }, contentType = { it is Cell.Day }) { cell ->
            when (cell) {
                is Cell.Day -> Text(cell.epochDay?.let { LocalDate.ofEpochDay(it).format(day) } ?: stringResource(R.string.no_date),
                    Modifier.padding(12.dp, 18.dp, 12.dp, 8.dp), fontWeight = FontWeight.SemiBold)
                is Cell.Photo -> {
                    val on = cell.item.id in picked
                    Box(Modifier.aspectRatio(1f).background(MaterialTheme.colorScheme.surfaceContainerHigh)
                        .semantics { contentDescription = cell.item.name; selected = on }
                        .combinedClickable(onLongClick = { onPick(cell) }) { onOpen(cell) }) {
                        AsyncImage(remember(cell.item.id, cell.item.version, device) { thumbnail(context, device, cell.item.id, cell.item.version) },
                            null, Modifier.fillMaxSize().padding(if (on) 10.dp else 0.dp), contentScale = ContentScale.Crop)
                        if (cell.item.video) Text(duration(cell.item.seconds), Modifier.align(Alignment.BottomEnd).padding(4.dp)
                            .background(Color(0xAA000000), RoundedCornerShape(4.dp)).padding(4.dp, 1.dp),
                            Color.White, style = MaterialTheme.typography.labelSmall)
                        if (cell.item.favorite) Icon(painterResource(R.drawable.ic_star_full), null,
                            Modifier.align(Alignment.BottomStart).padding(4.dp).size(16.dp), MaterialTheme.colorScheme.primary)
                        if (on) Icon(painterResource(R.drawable.ic_check), null, Modifier.padding(4.dp).size(22.dp)
                            .background(MaterialTheme.colorScheme.primary, CircleShape).padding(3.dp), MaterialTheme.colorScheme.onPrimary)
                    }
                }
            }
        }
    }
}

fun duration(seconds: Long) = if (seconds >= 3600) "%d:%02d:%02d".format(seconds / 3600, seconds / 60 % 60, seconds % 60)
    else "%d:%02d".format(seconds / 60, seconds % 60)

/** A handle on the right edge; while it is dragged it shows the month it would stop at. */
@Composable
private fun FastScroll(state: LazyGridState, cells: List<Cell>, modifier: Modifier) = BoxWithConstraints(modifier.fillMaxHeight()) {
    val scope = rememberCoroutineScope()
    val density = LocalDensity.current
    val height = with(density) { (maxHeight - 56.dp).toPx() }
    var dragged by remember { mutableStateOf<Float?>(null) }
    val at by remember(cells) { derivedStateOf { dragged ?: (state.firstVisibleItemIndex.toFloat() / cells.size).coerceIn(0f, 1f) } }
    val month = DateTimeFormatter.ofPattern("LLLL yyyy", locale())
    val label = stringResource(R.string.fast_scroll)
    if (dragged != null) {
        val cell = cells[(at * (cells.size - 1)).roundToInt()]
        val epoch = if (cell is Cell.Day) cell.epochDay else (cell as Cell.Photo).item.shot?.let { Math.floorDiv(it, 86400L) }
        Text(epoch?.let { LocalDate.ofEpochDay(it).format(month) } ?: stringResource(R.string.no_date),
            Modifier.align(Alignment.TopEnd).offset { androidx.compose.ui.unit.IntOffset(-with(density) { 48.dp.roundToPx() }, (at * height).roundToInt()) }
                .background(MaterialTheme.colorScheme.primary, RoundedCornerShape(20.dp)).padding(16.dp, 8.dp),
            MaterialTheme.colorScheme.onPrimary)
    }
    Box(Modifier.align(Alignment.TopEnd).offset { androidx.compose.ui.unit.IntOffset(0, (at * height).roundToInt()) }.size(32.dp, 56.dp)
        .semantics { contentDescription = label }
        .pointerInput(cells, height) {
            detectVerticalDragGestures({ dragged = at }, { dragged = null }, { dragged = null }) { change, by ->
                change.consume()
                val to = ((dragged ?: at) + by / height).coerceIn(0f, 1f)
                dragged = to
                scope.launch { state.scrollToItem((to * (cells.size - 1)).roundToInt()) }
            }
        }, Alignment.Center) {
        Box(Modifier.width(5.dp).fillMaxHeight(0.8f).clip(CircleShape).background(MaterialTheme.colorScheme.outline))
    }
}

/** What can be done with the selected photos. Photos of the other user can only be viewed and put in albums. */
@Composable
private fun Selection(model: Model, shelf: Shelf, items: List<Item>, done: () -> Unit) {
    val ids = items.map { it.id }
    val mine = items.filter { it.mine }.map { it.id }
    var albums by remember { mutableStateOf(false) }
    var ask by remember { mutableStateOf(false) }
    if (shelf == Shelf.Trash) {
        Action(R.drawable.ic_restore, R.string.recover) { model.change(R.string.recovered) { recover(mine) }; done() }
        return
    }
    val star = items.any { !it.favorite }
    Action(if (star) R.drawable.ic_star else R.drawable.ic_star_full, if (star) R.string.favorite else R.string.unfavorite) {
        model.change { favorite(items.filter { it.favorite != star }.map { it.id }, star) }; done()
    }
    Action(R.drawable.ic_add, R.string.add_to_album) { albums = true }
    if (shelf is Shelf.InAlbum) Action(R.drawable.ic_close, R.string.remove_from_album) { model.change { removeFromAlbum(shelf.id, ids) }; done() }
    Action(R.drawable.ic_trash, R.string.to_trash, enabled = mine.isNotEmpty()) { ask = true }
    if (albums) AlbumPicker(model, ids, { albums = false }, { albums = false; done() })
    if (ask) TrashDialog(mine.size, ids.size - mine.size, { ask = false }) { model.change(R.string.trashed) { trash(mine) }; ask = false; done() }
}

@Composable
fun TrashDialog(count: Int, foreign: Int, onDismiss: () -> Unit, onTrash: () -> Unit) = AlertDialog(onDismiss,
    title = { Text(pluralStringResource(R.plurals.trash_title, count, count)) },
    text = { Text(stringResource(R.string.trash_text) + if (foreign > 0) "\n\n" + stringResource(R.string.trash_foreign) else "") },
    confirmButton = { TextButton(onTrash) { Text(stringResource(R.string.to_trash)) } },
    dismissButton = { TextButton(onDismiss) { Text(stringResource(R.string.cancel)) } })

@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun AlbumPicker(model: Model, ids: List<Long>, onDismiss: () -> Unit, onDone: () -> Unit) {
    val albums by read(model) { it.catalog.albums().filter { a -> a.mine } }
    var naming by remember { mutableStateOf(false) }
    ModalBottomSheet(onDismiss) {
        LazyColumn {
            item {
                ListItem({ Text(stringResource(R.string.new_album)) }, Modifier.combinedClickable { naming = true },
                    leadingContent = { Icon(painterResource(R.drawable.ic_add), null) })
            }
            items(albums.orEmpty()) { a ->
                ListItem({ Text(a.name) }, Modifier.combinedClickable { model.change(R.string.added) { addToAlbum(a.id, ids) }; onDone() },
                    leadingContent = { Icon(painterResource(R.drawable.ic_albums), null) }, trailingContent = { Text("${a.count}") })
            }
        }
    }
    if (naming) NameDialog(R.string.new_album, "", { naming = false }) { model.change(R.string.added) { createAlbum(it, ids) }; onDone() }
}

@Composable
fun NameDialog(title: Int, old: String, onDismiss: () -> Unit, onDone: (String) -> Unit) {
    var name by remember { mutableStateOf(old) }
    val ok = name.isNotBlank() && name.trim() != old
    AlertDialog(onDismiss, title = { Text(stringResource(title)) },
        text = { OutlinedTextField(name, { name = it }, Modifier.fillMaxWidth(), label = { Text(stringResource(R.string.album_name)) }, singleLine = true) },
        confirmButton = { TextButton({ onDone(name.trim()) }, enabled = ok) { Text(stringResource(R.string.save)) } },
        dismissButton = { TextButton(onDismiss) { Text(stringResource(R.string.cancel)) } })
}
