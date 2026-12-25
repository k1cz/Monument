package app.homephotos

import androidx.compose.foundation.background
import androidx.compose.foundation.combinedClickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.BoxWithConstraints
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.aspectRatio
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.navigationBarsPadding
import androidx.compose.foundation.layout.offset
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.wrapContentSize
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.lazy.grid.GridCells
import androidx.compose.foundation.lazy.grid.GridItemSpan
import androidx.compose.foundation.lazy.grid.LazyVerticalGrid
import androidx.compose.foundation.lazy.grid.items
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.Button
import androidx.compose.material3.Icon
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableFloatStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.produceState
import androidx.compose.runtime.remember
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.res.pluralStringResource
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.selected
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.unit.Dp
import androidx.compose.ui.unit.dp
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import app.homephotos.core.Face
import app.homephotos.core.Shelf
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext

/** Faces the device only guesses, to be confirmed or refused. */
@Composable
fun FacesScreen(model: Model, page: Page.Faces) = Column(Modifier.fillMaxSize()) {
    val faces by read(model, page) { it.catalog.guesses(page.person) }
    var picked by rememberSaveable { mutableStateOf(emptyList<Long>()) }
    val shown = faces.orEmpty().map { it.id }.filter { it in picked }
    fun answer(yes: Boolean) {
        model.change { reviewFaces(page.person, if (yes) shown else emptyList(), if (yes) emptyList() else shown) }
        picked = emptyList()
    }
    Header(stringResource(R.string.faces_title, page.name), model::back)
    SyncStrip(model)
    if (faces?.isEmpty() == true) return@Column Empty(stringResource(R.string.no_faces))
    LazyVerticalGrid(GridCells.Adaptive(104.dp), Modifier.weight(1f), contentPadding = PaddingValues(12.dp), horizontalArrangement = Arrangement.spacedBy(8.dp),
        verticalArrangement = Arrangement.spacedBy(8.dp)) {
        item(span = { GridItemSpan(maxLineSpan) }) {
            Text(stringResource(R.string.faces_text, page.name), color = MaterialTheme.colorScheme.onSurfaceVariant, style = MaterialTheme.typography.bodySmall)
        }
        items(faces.orEmpty(), key = { it.id }) { f -> FaceTile(model, f, f.id in picked) { picked = if (f.id in picked) picked - f.id else picked + f.id } }
    }
    if (shown.isNotEmpty()) Row(Modifier.padding(16.dp, 8.dp).navigationBarsPadding(), Arrangement.spacedBy(8.dp)) {
        OutlinedButton({ answer(false) }, Modifier.weight(1f)) { Text(stringResource(R.string.faces_no)) }
        Button({ answer(true) }, Modifier.weight(1f)) { Text(stringResource(R.string.faces_yes)) }
    }
}

@Composable
private fun FaceTile(model: Model, face: Face, on: Boolean, onFlip: () -> Unit) {
    val context = LocalContext.current
    val device = model.home.link.collectAsStateWithLifecycle().value?.device ?: return
    val name = pluralStringResource(R.plurals.items, face.count, face.count)
    BoxWithConstraints(Modifier.fillMaxWidth().aspectRatio(1f).clip(RoundedCornerShape(12.dp)).background(MaterialTheme.colorScheme.surfaceContainerHigh)
        .combinedClickable(onLongClick = { model.pages += Page.Viewer(listOf(face.sample), 0, Shelf.Library) }, onClick = onFlip).semantics { contentDescription = name; selected = on }) {
        val photo = face.sample
        var ratio by remember(photo.id, photo.version) { mutableFloatStateOf(photo.ratio) }     // the catalog may be wrong, the picture is not
        // In an edited photo the face may have moved. Until its place is known, or when it cannot be, the whole photo is shown.
        val box by produceState(face.box.takeIf { !face.edited && it.width > 0 && it.height > 0 }, face.id, photo.version) {
            if (face.edited) value = withContext(Dispatchers.IO) { model.home.link.value?.faces?.of(photo.id) }?.faces?.find { it.face == face.id }?.box
        }
        val side = box?.let { (1.5f * maxOf(it.width, it.height / ratio)).coerceIn(0.08f, 1f) } ?: maxOf(1f, 1 / ratio)
        val width = maxWidth / side
        val height = width / ratio
        // A square around the face with some space, but not reaching out of the photo.
        fun shift(size: Dp, middle: Float) = (size * middle - maxWidth / 2).let { if (size > maxWidth) it.coerceIn(0.dp, size - maxWidth) else (size - maxWidth) / 2 }
        val x = shift(width, box?.run { x + this.width / 2 } ?: .5f)
        val y = shift(height, box?.run { y + this.height / 2 } ?: .5f)
        // The thumbnail is 400 pixels wide, a small face in it would be a few squares.
        val request = remember(photo.id, photo.version, device, side > 0.3f) {
            if (side > 0.3f || photo.video) thumbnail(context, device, photo.id, photo.version) else preview(context, device, photo)
        }
        // The picture is larger than the tile. Without wrapContentSize it would be put in the middle of it instead of where it belongs.
        Picture(request, null, Modifier.wrapContentSize(Alignment.TopStart, unbounded = true).offset(-x, -y).size(width, height), ContentScale.FillBounds) { w, h ->
            if (w > 0 && h > 0) ratio = w.toFloat() / h
        }
        Text("${face.count}", Modifier.align(Alignment.BottomEnd).padding(4.dp).background(Color(0xAA000000), RoundedCornerShape(4.dp)).padding(4.dp, 1.dp), Color.White,
            style = MaterialTheme.typography.labelSmall)
        if (on) Box(Modifier.fillMaxSize().background(MaterialTheme.colorScheme.primary.copy(alpha = .3f)))
        if (on) Icon(painterResource(R.drawable.ic_check), null, Modifier.padding(6.dp).size(24.dp).background(MaterialTheme.colorScheme.primary, CircleShape).padding(3.dp),
            MaterialTheme.colorScheme.onPrimary)
    }
}
