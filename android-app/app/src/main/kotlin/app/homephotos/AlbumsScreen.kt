package app.homephotos

import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.combinedClickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.RowScope
import androidx.compose.foundation.layout.aspectRatio
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.lazy.grid.GridCells
import androidx.compose.foundation.lazy.grid.GridItemSpan
import androidx.compose.foundation.lazy.grid.LazyVerticalGrid
import androidx.compose.foundation.lazy.grid.items
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.DropdownMenu
import androidx.compose.material3.DropdownMenuItem
import androidx.compose.material3.Icon
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Brush
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.Shape
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.res.pluralStringResource
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.semantics.heading
import androidx.compose.ui.semantics.selected
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import app.homephotos.core.Filter
import app.homephotos.core.Item
import app.homephotos.core.Shelf
import coil3.compose.AsyncImage
import java.time.LocalDate

@Composable
fun AlbumsScreen(model: Model) = Column {
    val albums by read(model) { it.catalog.albums() }
    val context = LocalContext.current
    Header(stringResource(R.string.tab_albums))
    SyncStrip(model)
    LazyVerticalGrid(GridCells.Adaptive(150.dp), contentPadding = PaddingValues(12.dp), horizontalArrangement = Arrangement.spacedBy(12.dp),
        verticalArrangement = Arrangement.spacedBy(16.dp)) {
        item(span = { GridItemSpan(maxLineSpan) }) { Shortcuts(model) }
        item(span = { GridItemSpan(maxLineSpan) }) {
            Text(stringResource(R.string.my_albums), Modifier.padding(4.dp, 4.dp, 0.dp, 0.dp).semantics { heading() }, fontWeight = FontWeight.SemiBold,
                style = MaterialTheme.typography.titleMedium)
        }
        items(albums.orEmpty(), key = { it.id }) { a ->
            Tile(a.name, a.count, RoundedCornerShape(16.dp), { model.pages += Page.Photos(Shelf.InAlbum(a.id), a.name) }) { l ->
                a.cover?.let { thumbnail(context, l.device, it, 0) }
            }
        }
        if (albums?.isEmpty() == true) item(span = { GridItemSpan(maxLineSpan) }) { Empty(stringResource(R.string.empty_albums)) }
    }
}

private class Covers(val memories: Item?, val trips: Item?, val favorites: Item?, val map: Item?)

/** Views of the library with a picture of what is in them, and below them the tools. */
@Composable
private fun Shortcuts(model: Model) {
    val covers by read(model) { l ->
        Covers(l.library.items(Shelf.Memories(LocalDate.now())).firstOrNull(), l.library.trips().firstOrNull()?.cover,
            l.catalog.items(Shelf.Favorites).firstOrNull(), l.library.points(Filter()).firstOrNull()?.item)
    }
    val studio by model.home.studio.collectAsStateWithLifecycle()
    Column(verticalArrangement = Arrangement.spacedBy(10.dp)) {
        Row(horizontalArrangement = Arrangement.spacedBy(10.dp)) {
            Cover(model, Page.Memories, R.string.memories, R.drawable.ic_memories, covers?.memories)
            Cover(model, Page.Trips, R.string.trips, R.drawable.ic_trips, covers?.trips)
        }
        Row(horizontalArrangement = Arrangement.spacedBy(10.dp)) {
            Cover(model, Page.Photos(Shelf.Favorites, stringResource(R.string.favorites)), R.string.favorites, R.drawable.ic_star, covers?.favorites)
            Cover(model, Page.Map(), R.string.map, R.drawable.ic_map, covers?.map)
        }
        Row(horizontalArrangement = Arrangement.spacedBy(10.dp)) {
            Tool(model, Page.Folders, R.string.phone_folders, R.drawable.ic_phone)
            if (studio != null) Tool(model, Page.Films, R.string.films, R.drawable.ic_film)
        }
        Row(horizontalArrangement = Arrangement.spacedBy(10.dp)) {
            Tool(model, Page.Cleaning, R.string.cleanup, R.drawable.ic_cleanup)
            Tool(model, Page.Photos(Shelf.Trash, stringResource(R.string.trash)), R.string.trash, R.drawable.ic_trash)
        }
        if (studio != null) Row(horizontalArrangement = Arrangement.spacedBy(10.dp)) {
            Tool(model, Page.Best, R.string.best, R.drawable.ic_star)
            Tool(model, Page.Approving, R.string.approve, R.drawable.ic_check)
        }
        if (studio != null) Row(horizontalArrangement = Arrangement.spacedBy(10.dp)) {
            Tool(model, Page.SeriesList, R.string.series_undated, R.drawable.ic_memories)
            Tool(model, Page.CopiesCheck, R.string.copies_check, R.drawable.ic_computer)
        }
        if (studio != null) ChoresCard(model)
        if (studio != null) ShrinkCard(model)
    }
}

private val SHADE = Brush.verticalGradient(0.35f to Color.Transparent, 1f to Color(0xD9000000))

@Composable
private fun RowScope.Cover(model: Model, page: Page, title: Int, icon: Int, item: Item?) {
    val context = LocalContext.current
    val device = model.home.link.collectAsStateWithLifecycle().value?.device
    Box(Modifier.weight(1f).height(96.dp).clip(RoundedCornerShape(16.dp))
        .background(Brush.linearGradient(listOf(MaterialTheme.colorScheme.surfaceContainerHighest, MaterialTheme.colorScheme.surfaceContainer)))
        .clickable { model.pages += page }) {
        if (item != null && device != null) {
            Picture(remember(item.id, item.version, device) { thumbnail(context, device, item.id, item.version) }, null, Modifier.fillMaxSize(), ContentScale.Crop)
            Box(Modifier.fillMaxSize().background(SHADE))
        }
        Row(Modifier.align(Alignment.BottomStart).padding(12.dp, 10.dp), Arrangement.spacedBy(8.dp), Alignment.CenterVertically) {
            Icon(painterResource(icon), null, Modifier.size(20.dp), MaterialTheme.colorScheme.primary)
            Text(stringResource(title), color = Color.White, style = MaterialTheme.typography.titleSmall, maxLines = 1, overflow = TextOverflow.Ellipsis)
        }
    }
}

@Composable
private fun RowScope.Tool(model: Model, page: Page, title: Int, icon: Int) =
    Column(Modifier.weight(1f).clip(RoundedCornerShape(16.dp)).background(MaterialTheme.colorScheme.surfaceContainer).clickable { model.pages += page }
        .padding(4.dp, 12.dp), Arrangement.spacedBy(6.dp), Alignment.CenterHorizontally) {
        Icon(painterResource(icon), null, Modifier.size(22.dp), MaterialTheme.colorScheme.primary)
        Text(stringResource(title), style = MaterialTheme.typography.labelMedium, maxLines = 1, overflow = TextOverflow.Ellipsis)
    }

/** The device draws a new picture of a person under the same address, so the version keeps them apart. */
fun face(context: coil3.PlatformContext, device: app.homephotos.core.Device, p: app.homephotos.core.Person) = "face${p.id}.${p.version}".let {
    coil3.request.ImageRequest.Builder(context).data(device.face(p.id).toString()).memoryCacheKey(it).diskCacheKey(it).build()
}

@Composable
fun PeopleScreen(model: Model) = Column {
    val context = LocalContext.current
    val people by read(model) { it.catalog.people() }
    val work by read(model) { it.catalog.faceWork() }
    Header(stringResource(R.string.tab_people))
    SyncStrip(model)
    LazyVerticalGrid(GridCells.Adaptive(104.dp), contentPadding = PaddingValues(12.dp), horizontalArrangement = Arrangement.spacedBy(12.dp),
        verticalArrangement = Arrangement.spacedBy(16.dp)) {
        work?.let { item(span = { GridItemSpan(maxLineSpan) }) { FaceWorkCards(model, it) } }
        if (people?.isEmpty() == true) item(span = { GridItemSpan(maxLineSpan) }) { Empty(stringResource(R.string.empty_people)) }
        else item(span = { GridItemSpan(maxLineSpan) }) {
            Text(stringResource(R.string.named_people), Modifier.padding(4.dp, 0.dp).semantics { heading() }, fontWeight = FontWeight.SemiBold, style = MaterialTheme.typography.titleMedium)
        }
        items(people.orEmpty(), key = { it.id }) { p ->
            Tile(p.name, p.count, CircleShape, { model.pages += Page.Photos(Shelf.OfPerson(p.id), p.name) }, p.version, stringResource(R.string.to_check, p.guessed).takeIf { p.guessed > 0 }) { face(context, it.device, p) }
        }
    }
}

@Composable
fun Tile(name: String, count: Long, shape: Shape, onClick: () -> Unit, version: Long = 0, note: String? = null, on: Boolean = false, onHold: (() -> Unit)? = null,
         picture: (Link) -> Any?) = Column(Modifier.clip(RoundedCornerShape(16.dp)).combinedClickable(onLongClick = onHold, onClick = onClick).semantics { selected = on }.padding(bottom = 4.dp)) {
    val link = LocalContext.current.home.link.value ?: return@Column
    Box {
        Box(Modifier.fillMaxWidth().aspectRatio(1f).padding(if (on) 8.dp else 0.dp).clip(shape).background(MaterialTheme.colorScheme.surfaceContainerHigh)) {
            AsyncImage(remember(link, name, count, version) { picture(link) }, null, Modifier.fillMaxSize(), contentScale = ContentScale.Crop)
        }
        if (on) Icon(painterResource(R.drawable.ic_check), null, Modifier.padding(4.dp).size(28.dp).background(MaterialTheme.colorScheme.primary, CircleShape).padding(4.dp),
            MaterialTheme.colorScheme.onPrimary)
    }
    // names of people belong under the middle of a round picture
    val line = if (shape == CircleShape) Modifier.align(Alignment.CenterHorizontally) else Modifier
    Text(name, line.padding(4.dp, 6.dp, 4.dp, 0.dp), style = MaterialTheme.typography.titleSmall, maxLines = 1, overflow = TextOverflow.Ellipsis)
    Text(pluralStringResource(R.plurals.items, count.toInt(), count.toInt()), line.padding(4.dp, 0.dp),
        MaterialTheme.colorScheme.onSurfaceVariant, style = MaterialTheme.typography.bodySmall)
    if (note != null) Text(note, line.padding(4.dp, 0.dp), MaterialTheme.colorScheme.primary, style = MaterialTheme.typography.bodySmall)
}

@Composable
fun AlbumMenu(model: Model, id: Long, title: String) {
    val album by read(model, id) { it.catalog.albums().find { a -> a.id == id } }
    if (album?.mine != true) return
    var open by remember { mutableStateOf(false) }
    var rename by remember { mutableStateOf(false) }
    var delete by remember { mutableStateOf(false) }
    Box {
        Action(R.drawable.ic_more, R.string.more) { open = true }
        DropdownMenu(open, { open = false }) {
            DropdownMenuItem({ Text(stringResource(R.string.rename)) }, { open = false; rename = true })
            DropdownMenuItem({ Text(stringResource(R.string.delete_album)) }, { open = false; delete = true })
        }
    }
    if (rename) NameDialog(R.string.rename, album?.name ?: title, { rename = false }) { name ->
        rename = false
        model.change { renameAlbum(id, name) }
        model.pages[model.pages.lastIndex] = Page.Photos(Shelf.InAlbum(id), name)
    }
    if (delete) AlertDialog({ delete = false }, title = { Text(stringResource(R.string.delete_album)) },
        text = { Text(stringResource(R.string.delete_album_text)) },
        confirmButton = { TextButton({ delete = false; model.back(); model.change { deleteAlbum(id) } }) { Text(stringResource(R.string.delete_album)) } },
        dismissButton = { TextButton({ delete = false }) { Text(stringResource(R.string.cancel)) } })
}
