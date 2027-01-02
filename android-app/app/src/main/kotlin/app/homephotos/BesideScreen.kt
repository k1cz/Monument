package app.homephotos

import androidx.activity.compose.BackHandler
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.gestures.detectTapGestures
import androidx.compose.foundation.gestures.detectTransformGestures
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.navigationBarsPadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.lazy.LazyRow
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.FilterChip
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableFloatStateOf
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.draw.clipToBounds
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.graphicsLayer
import androidx.compose.ui.input.pointer.pointerInput
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.layout.onSizeChanged
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.unit.IntSize
import androidx.compose.ui.unit.dp
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import app.homephotos.core.Item

/** Zoom of two pictures at once. The shift is a part of the pane, so the same place is seen in both. */
private class Together {
    var zoom by mutableFloatStateOf(1f)
    var shift by mutableStateOf(Offset.Zero)

    fun move(size: IntSize, center: Offset, pan: Offset, by: Float) {
        if (size.width == 0 || size.height == 0) return
        fun part(o: Offset) = Offset(o.x / size.width, o.y / size.height)
        val new = (zoom * by).coerceIn(1f, 8f)
        val from = part(center) - Offset(.5f, .5f)
        val moved = (shift - from) * (new / zoom) + from + part(pan)
        val most = (new - 1) / 2
        shift = Offset(moved.x.coerceIn(-most, most), moved.y.coerceIn(-most, most))
        zoom = new
    }
}

/** Two photos of a group side by side, both zoomed at once. What is ticked here is ticked in the list of the clean-up too. */
@Composable
fun Beside(model: Model, groups: List<List<Item>>, start: Int, picked: Collection<Long>, size: @Composable (Item) -> String, onFlip: (Long) -> Unit, onClose: () -> Unit) = Column(Modifier.fillMaxSize()) {
    BackHandler(onBack = onClose)
    var at by remember { mutableIntStateOf(start) }
    val items = groups[at.coerceIn(groups.indices)]
    var first by remember(items[0].id) { mutableStateOf(items[0].id) }
    var second by remember(items[0].id) { mutableStateOf(items[1].id) }
    val together = remember(items[0].id) { Together() }
    var wide by remember(items[0].id) { mutableStateOf<Boolean?>(null) }
    val context = LocalContext.current
    val device = model.home.link.collectAsStateWithLifecycle().value?.device
    Header(stringResource(R.string.beside), onClose)
    Small(stringResource(R.string.approve_count, at + 1, groups.size) + " · " + stringResource(R.string.beside_text), Modifier.padding(16.dp, 0.dp))
    @Composable
    fun Pane(id: Long, modifier: Modifier) {
        val item = items.firstOrNull { it.id == id } ?: return
        var area by remember { mutableStateOf(IntSize.Zero) }
        Column(modifier) {
            Box(Modifier.weight(1f).fillMaxWidth().clipToBounds().background(Color.Black).onSizeChanged { area = it }
                .pointerInput(together) { detectTransformGestures { center, pan, by, _ -> together.move(area, center, pan, by) } }
                .pointerInput(together) { detectTapGestures(onDoubleTap = { together.move(area, it, Offset.Zero, if (together.zoom > 1f) 0f else 3f) }) }) {
                Picture(remember(item.id, item.version, device) { preview(context, device, item) }, item.name, Modifier.fillMaxSize().graphicsLayer {
                    scaleX = together.zoom
                    scaleY = together.zoom
                    translationX = together.shift.x * area.width
                    translationY = together.shift.y * area.height
                }, ContentScale.Fit) { w, h -> if (id == first && wide == null) wide = w > h }
            }
            Row(Modifier.fillMaxWidth().padding(horizontal = 8.dp), Arrangement.SpaceBetween, Alignment.CenterVertically) {
                Small(size(item), Modifier.weight(1f))
                FilterChip(id in picked, { onFlip(id) }, { Text(stringResource(R.string.beside_trash)) })
            }
        }
    }
    val panes = Modifier.weight(1f).padding(8.dp, 4.dp)
    if (wide != false) Column(panes, Arrangement.spacedBy(4.dp)) { Pane(first, Modifier.weight(1f)); Pane(second, Modifier.weight(1f)) }
    else Row(panes, Arrangement.spacedBy(4.dp)) { Pane(first, Modifier.weight(1f)); Pane(second, Modifier.weight(1f)) }
    if (items.size > 2) LazyRow(contentPadding = PaddingValues(12.dp, 4.dp), horizontalArrangement = Arrangement.spacedBy(6.dp)) {
        items(items, key = { it.id }) { i ->
            val on = i.id == first || i.id == second
            Picture(remember(i.id, i.version, device) { thumbnail(context, device, i) }, i.name, Modifier.size(56.dp).clip(RoundedCornerShape(8.dp))
                .border(if (on) 2.dp else 0.dp, if (on) MaterialTheme.colorScheme.primary else Color.Transparent, RoundedCornerShape(8.dp))
                .clickable(enabled = !on) { first = second; second = i.id }, ContentScale.Crop)
        }
    }
    if (groups.size > 1) Row(Modifier.fillMaxWidth().padding(16.dp, 4.dp, 16.dp, 12.dp).navigationBarsPadding(), Arrangement.spacedBy(8.dp)) {
        OutlinedButton({ at-- }, Modifier.weight(1f), enabled = at > 0) { Text(stringResource(R.string.beside_before)) }
        OutlinedButton({ at++ }, Modifier.weight(1f), enabled = at < groups.lastIndex) { Text(stringResource(R.string.beside_next)) }
    }
}
