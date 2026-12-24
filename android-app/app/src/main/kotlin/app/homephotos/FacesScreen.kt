package app.homephotos

import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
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
import androidx.compose.foundation.layout.requiredSize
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
import androidx.compose.runtime.mutableStateOf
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
import androidx.compose.ui.unit.dp
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import app.homephotos.core.Face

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
        .clickable(onClick = onFlip).semantics { contentDescription = name; selected = on }) {
        val photo = face.sample
        // A square around the face, measured in widths of the photo, with some space around it.
        val side = (1.5f * maxOf(face.width, face.height / photo.ratio)).coerceIn(0.08f, 1f)
        val width = maxWidth / side
        val height = width / photo.ratio
        val x = (width * (face.x + face.width / 2) - maxWidth / 2).coerceIn(0.dp, maxOf(0.dp, width - maxWidth))
        val y = (height * (face.y + face.height / 2) - maxWidth / 2).coerceIn(0.dp, maxOf(0.dp, height - maxWidth))
        // The thumbnail is 400 pixels wide, a small face in it would be a few squares.
        val request = remember(photo.id, photo.version, device) {
            if (side > 0.3f || photo.video) thumbnail(context, device, photo.id, photo.version) else preview(context, device, photo)
        }
        Box(Modifier.align(Alignment.TopStart).offset(-x, -y)) {
            Picture(request, null, Modifier.requiredSize(width, height).align(Alignment.TopStart), ContentScale.FillBounds)
        }
        Text("${face.count}", Modifier.align(Alignment.BottomEnd).padding(4.dp).background(Color(0xAA000000), RoundedCornerShape(4.dp)).padding(4.dp, 1.dp), Color.White,
            style = MaterialTheme.typography.labelSmall)
        if (on) Box(Modifier.fillMaxSize().background(MaterialTheme.colorScheme.primary.copy(alpha = .3f)))
        if (on) Icon(painterResource(R.drawable.ic_check), null, Modifier.padding(6.dp).size(24.dp).background(MaterialTheme.colorScheme.primary, CircleShape).padding(3.dp),
            MaterialTheme.colorScheme.onPrimary)
    }
}
