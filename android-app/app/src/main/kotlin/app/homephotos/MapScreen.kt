package app.homephotos

import androidx.compose.animation.core.animate
import androidx.compose.foundation.Canvas
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.gestures.detectTapGestures
import androidx.compose.foundation.gestures.detectTransformGestures
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.BoxWithConstraints
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.navigationBarsPadding
import androidx.compose.foundation.layout.offset
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.wrapContentWidth
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.FilledTonalButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.key
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.saveable.listSaver
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.runtime.snapshotFlow
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.draw.clipToBounds
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.Path
import androidx.compose.ui.graphics.PathFillType
import androidx.compose.ui.graphics.drawscope.Stroke
import androidx.compose.ui.input.pointer.pointerInput
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.layout.layout
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.platform.LocalDensity
import androidx.compose.ui.res.pluralStringResource
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.Constraints
import androidx.compose.ui.unit.IntOffset
import androidx.compose.ui.unit.dp
import app.homephotos.core.Area
import app.homephotos.core.Filter
import app.homephotos.core.Pile
import app.homephotos.core.Point
import app.homephotos.core.Shelf
import app.homephotos.core.Sight
import app.homephotos.core.Window
import app.homephotos.core.World
import kotlin.math.log2
import kotlin.math.roundToInt
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.Job
import kotlinx.coroutines.delay
import kotlinx.coroutines.flow.collectLatest
import kotlinx.coroutines.flow.filterNotNull
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext

private val SightSaver = listSaver<Sight?, Double>({ s -> s?.let { listOf(it.x, it.y, it.zoom) }.orEmpty() },
    { if (it.isEmpty()) null else Sight(it[0], it[1], it[2]) })

private class Shown(val piles: List<Pile>, val count: Int)

/** Photos on outlines of countries that are part of the app, nothing is asked on the internet. */
@Composable
fun MapScreen(model: Model, page: Page.Map) = Column(Modifier.fillMaxSize()) {
    val points by read(model, page.filter) { it.library.points(page.filter) }
    var sight by rememberSaveable(stateSaver = SightSaver) { mutableStateOf(null) }
    var shown by remember { mutableStateOf<Shown?>(null) }
    var window by remember { mutableStateOf<Window?>(null) }
    val scope = rememberCoroutineScope()
    var passage by remember { mutableStateOf<Job?>(null) }
    fun go(to: Sight) {
        val from = sight ?: return
        passage?.cancel()
        passage = scope.launch { animate(0f, 1f) { part, _ -> sight = from.towards(to, part.toDouble()) } }
    }
    fun open(area: Area, title: String) {
        model.pages += Page.Photos(Shelf.Matching(page.filter.copy(area = area)), title)
    }
    val areaName = stringResource(R.string.map_area)

    Header(stringResource(if (page.filter == Filter()) R.string.map else R.string.map_found), model::back) {
        Action(R.drawable.ic_fit, R.string.map_all) { window?.let { w -> points?.let { go(Sight.fit(it, w)) } } }
    }
    SyncStrip(model)
    BoxWithConstraints(Modifier.weight(1f).clipToBounds()) {
        val w = Window(constraints.maxWidth.toDouble(), constraints.maxHeight.toDouble(), LocalDensity.current.density.toDouble())
        LaunchedEffect(w, points) {
            window = w
            val all = points ?: return@LaunchedEffect
            if (sight == null) sight = page.focus?.let { Sight.of(it, 15.0) } ?: first(all, w)
            snapshotFlow { sight }.filterNotNull().collectLatest { s ->
                if (shown != null) delay(150)      // thumbnails are asked for only where the map stops
                shown = withContext(Dispatchers.Default) { Shown(Pile.of(all, s, w), Pile.count(all, s, w)) }
            }
        }
        Box(Modifier.fillMaxSize()
            .pointerInput(w) {
                detectTransformGestures { center, pan, zoom, _ ->
                    passage?.cancel()
                    sight = sight?.moved(w, pan.x.toDouble(), pan.y.toDouble())?.closer(w, log2(zoom.toDouble()), center.x.toDouble(), center.y.toDouble())
                }
            }
            .pointerInput(w) {
                detectTapGestures(onDoubleTap = { at -> sight?.let { go(it.closer(w, 1.0, at.x.toDouble(), at.y.toDouble())) } })
            }) {
            Outlines(page, w) { sight }
            shown?.piles?.asReversed()?.forEach { p ->        // the biggest ones on the top
                key(p.cover.id) {
                    fun across() = sight?.let { (p.x - it.x) * it.size(w) + w.width / 2 } ?: 0.0
                    Pin(model, p, w.width, ::across, Modifier.offset {
                        val s = sight ?: return@offset IntOffset.Zero
                        val half = PIN.toPx() / 2
                        IntOffset((across() - half).roundToInt(), ((p.y - s.y) * s.size(w) + w.height / 2 - half).roundToInt())
                    }) {
                        val s = sight ?: return@Pin
                        if (p.points.size == 1) model.pages += Page.Viewer(listOf(p.cover), 0, Shelf.Library)
                        else p.apart(s, w)?.let(::go) ?: open(p.area, p.place?.shown() ?: areaName)
                    }
                }
            }
        }
        if (points?.isEmpty() == true) Text(stringResource(R.string.map_empty), Modifier.align(Alignment.Center).padding(32.dp))
        Column(Modifier.align(Alignment.BottomCenter).navigationBarsPadding().padding(8.dp), Arrangement.spacedBy(6.dp), Alignment.CenterHorizontally) {
            val n = shown?.count ?: 0
            if (n > 0) FilledTonalButton({ sight?.let { open(it.area(w), areaName) } }) { Text(pluralStringResource(R.plurals.show_items, n, n)) }
            Text(stringResource(R.string.map_credit), color = MaterialTheme.colorScheme.onSurfaceVariant, style = MaterialTheme.typography.labelSmall)
        }
    }
}

/** The map opens where most of the photos are: a few distant trips must not make it show mainly the ocean. */
private fun first(points: List<Point>, w: Window) = Sight.fit(points, w, if (points.size > 200) .1 else .0)

@Composable
private fun Outlines(page: Page.Map, w: Window, sight: () -> Sight?) {
    val land = MaterialTheme.colorScheme.surfaceContainerHighest
    val border = MaterialTheme.colorScheme.outline
    val mark = MaterialTheme.colorScheme.primary
    val path = remember { Path() }
    Canvas(Modifier.fillMaxSize()) {
        val s = sight() ?: return@Canvas
        path.rewind()
        path.fillType = PathFillType.EvenOdd
        World.draw(s, w) { p, n ->
            path.moveTo(p[0], p[1])
            for (i in 2 until n step 2) path.lineTo(p[i], p[i + 1])
            path.close()
        }
        drawRect(SEA)
        drawPath(path, land)
        drawPath(path, border, style = Stroke(1.dp.toPx()))
        page.focus?.let { Sight.of(it, 0.0) }?.let { f ->
            val size = s.size(w)
            drawCircle(mark, 44.dp.toPx(), Offset(((f.x - s.x) * size + w.width / 2).toFloat(), ((f.y - s.y) * size + w.height / 2).toFloat()), style = Stroke(3.dp.toPx()))
        }
    }
}

private val PIN = 56.dp
private val SEA = Color(0xFF0B1826)

@Composable
private fun Pin(model: Model, pile: Pile, width: Double, across: () -> Double, modifier: Modifier, onClick: () -> Unit) {
    val context = LocalContext.current
    val device = model.home.link.value?.device ?: return
    val n = pile.points.size
    val town = pile.place?.town
    val label = (town ?: stringResource(R.string.unnamed)) + ", " + pluralStringResource(R.plurals.items, n, n)
    val shape = RoundedCornerShape(12.dp)
    Box(modifier.size(PIN).semantics { contentDescription = label }) {
        Box(Modifier.fillMaxSize().clip(shape).background(MaterialTheme.colorScheme.surfaceContainerHighest).clickable(onClick = onClick)
            .border(2.dp, Color.White, shape)) {
            Picture(remember(pile.cover, device) { thumbnail(context, device, pile.cover.id, pile.cover.version) }, null, Modifier.fillMaxSize(), ContentScale.Crop)
        }
        if (n > 1) Text("%,d".format(locale(), n), Modifier.align(Alignment.TopEnd).wrapContentWidth(unbounded = true).offset(6.dp, (-6).dp)
            .background(MaterialTheme.colorScheme.primary, CircleShape).padding(6.dp, 1.dp), MaterialTheme.colorScheme.onPrimary,
            style = MaterialTheme.typography.labelSmall, maxLines = 1)
        if (town != null) Text(town, Modifier.align(Alignment.BottomCenter).offset(y = 17.dp).layout { text, _ ->
            val name = text.measure(Constraints(maxWidth = 120.dp.roundToPx()))
            layout(name.width, name.height) {
                // a long name near the edge of the screen moves inside, it would be cut off there
                val x = across()
                val room = width / 2 - name.width / 2.0 - 4.dp.toPx()
                val inside = x > 0 && x < width && room > 0
                name.place(if (inside) (x.coerceIn(width / 2 - room, width / 2 + room) - x).roundToInt() else 0, 0)
            }
        }.background(MaterialTheme.colorScheme.surface.copy(alpha = .85f), CircleShape).padding(6.dp, 0.dp),
            style = MaterialTheme.typography.labelSmall, maxLines = 1, overflow = TextOverflow.Ellipsis)
    }
}
