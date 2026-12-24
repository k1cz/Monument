package app.homephotos

import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.aspectRatio
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.lazy.grid.GridCells
import androidx.compose.foundation.lazy.grid.GridItemSpan
import androidx.compose.foundation.lazy.grid.LazyVerticalGrid
import androidx.compose.foundation.lazy.grid.items
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.DropdownMenu
import androidx.compose.material3.DropdownMenuItem
import androidx.compose.material3.FilledTonalButton
import androidx.compose.material3.Icon
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Shape
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.res.pluralStringResource
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import app.homephotos.core.Shelf
import coil3.compose.AsyncImage

@Composable
fun AlbumsScreen(model: Model) = Column {
    val albums by read(model) { it.catalog.albums() }
    val context = LocalContext.current
    Header(stringResource(R.string.tab_albums))
    SyncStrip(model)
    LazyVerticalGrid(GridCells.Adaptive(150.dp), contentPadding = PaddingValues(12.dp), horizontalArrangement = Arrangement.spacedBy(12.dp),
        verticalArrangement = Arrangement.spacedBy(16.dp)) {
        item(span = { GridItemSpan(maxLineSpan) }) {
            Column(verticalArrangement = Arrangement.spacedBy(4.dp)) {
                Row(horizontalArrangement = Arrangement.spacedBy(12.dp)) {
                    Shortcut(model, Page.Photos(Shelf.Favorites, stringResource(R.string.favorites)), R.string.favorites, R.drawable.ic_star, Modifier.weight(1f))
                    Shortcut(model, Page.Photos(Shelf.Trash, stringResource(R.string.trash)), R.string.trash, R.drawable.ic_trash, Modifier.weight(1f))
                }
                Row(horizontalArrangement = Arrangement.spacedBy(12.dp)) {
                    Shortcut(model, Page.Memories, R.string.memories, R.drawable.ic_memories, Modifier.weight(1f))
                    Shortcut(model, Page.Trips, R.string.trips, R.drawable.ic_trips, Modifier.weight(1f))
                }
                Row(horizontalArrangement = Arrangement.spacedBy(12.dp)) {
                    Shortcut(model, Page.Map(), R.string.map, R.drawable.ic_map, Modifier.weight(1f))
                    Shortcut(model, Page.Cleaning, R.string.cleanup, R.drawable.ic_cleanup, Modifier.weight(1f))
                }
                Row(horizontalArrangement = Arrangement.spacedBy(12.dp)) {
                    Shortcut(model, Page.Folders, R.string.phone_folders, R.drawable.ic_phone, Modifier.weight(1f))
                }
            }
        }
        items(albums.orEmpty(), key = { it.id }) { a ->
            Tile(a.name, a.count, RoundedCornerShape(12.dp), { model.pages += Page.Photos(Shelf.InAlbum(a.id), a.name) }) { l ->
                a.cover?.let { thumbnail(context, l.device, it, 0) }
            }
        }
        if (albums?.isEmpty() == true) item(span = { GridItemSpan(maxLineSpan) }) { Empty(stringResource(R.string.empty_albums)) }
    }
}

@Composable
private fun Shortcut(model: Model, page: Page, title: Int, icon: Int, modifier: Modifier) {
    FilledTonalButton({ model.pages += page }, modifier) {
        Icon(painterResource(icon), null, Modifier.padding(end = 8.dp))
        Text(stringResource(title))
    }
}

/** The device draws a new picture of a person under the same address, so the version keeps them apart. */
private fun face(context: coil3.PlatformContext, device: app.homephotos.core.Device, p: app.homephotos.core.Person) = "face${p.id}.${p.version}".let {
    coil3.request.ImageRequest.Builder(context).data(device.face(p.id).toString()).memoryCacheKey(it).diskCacheKey(it).build()
}

@Composable
fun PeopleScreen(model: Model) = Column {
    val context = LocalContext.current
    val people by read(model) { it.catalog.people() }
    Header(stringResource(R.string.tab_people))
    SyncStrip(model)
    if (people?.isEmpty() == true) return@Column Empty(stringResource(R.string.empty_people))
    LazyVerticalGrid(GridCells.Adaptive(104.dp), contentPadding = PaddingValues(12.dp), horizontalArrangement = Arrangement.spacedBy(12.dp),
        verticalArrangement = Arrangement.spacedBy(16.dp)) {
        items(people.orEmpty(), key = { it.id }) { p ->
            Tile(p.name, p.count, CircleShape, { model.pages += Page.Photos(Shelf.OfPerson(p.id), p.name) }, p.version) { face(context, it.device, p) }
        }
    }
}

@Composable
private fun Tile(name: String, count: Long, shape: Shape, onClick: () -> Unit, version: Long = 0, picture: (Link) -> Any?) = Column(Modifier.clickable(onClick = onClick)) {
    val link = LocalContext.current.home.link.value ?: return@Column
    Box(Modifier.fillMaxWidth().aspectRatio(1f).clip(shape).background(MaterialTheme.colorScheme.surfaceContainerHigh)) {
        AsyncImage(remember(link, name, count, version) { picture(link) }, null, Modifier.fillMaxSize(), contentScale = ContentScale.Crop)
    }
    Text(name, Modifier.padding(4.dp, 6.dp, 4.dp, 0.dp), maxLines = 1, overflow = TextOverflow.Ellipsis)
    Text(pluralStringResource(R.plurals.items, count.toInt(), count.toInt()), Modifier.padding(4.dp, 0.dp),
        MaterialTheme.colorScheme.onSurfaceVariant, style = MaterialTheme.typography.bodySmall)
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
