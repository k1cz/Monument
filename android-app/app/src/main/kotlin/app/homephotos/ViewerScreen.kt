package app.homephotos

import android.content.ActivityNotFoundException
import android.content.Intent
import android.text.format.Formatter
import androidx.annotation.OptIn
import androidx.compose.animation.core.Animatable
import androidx.compose.foundation.background
import androidx.compose.foundation.gestures.awaitEachGesture
import androidx.compose.foundation.gestures.awaitFirstDown
import androidx.compose.foundation.gestures.calculateCentroid
import androidx.compose.foundation.gestures.calculatePan
import androidx.compose.foundation.gestures.calculateZoom
import androidx.compose.foundation.gestures.detectTapGestures
import androidx.compose.foundation.gestures.detectVerticalDragGestures
import androidx.compose.foundation.horizontalScroll
import androidx.compose.foundation.verticalScroll
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.navigationBarsPadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.statusBarsPadding
import androidx.compose.foundation.pager.HorizontalPager
import androidx.compose.foundation.pager.rememberPagerState
import androidx.compose.foundation.rememberScrollState
import androidx.compose.material3.AssistChip
import androidx.compose.material3.Button
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.ModalBottomSheet
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.DisposableEffect
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableFloatStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.graphicsLayer
import androidx.compose.ui.input.pointer.pointerInput
import androidx.compose.ui.input.pointer.positionChanged
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.unit.IntSize
import androidx.compose.ui.unit.dp
import androidx.compose.ui.viewinterop.AndroidView
import androidx.core.net.toUri
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import androidx.media3.common.MediaItem
import androidx.media3.common.util.UnstableApi
import androidx.media3.datasource.DataSource
import androidx.media3.datasource.okhttp.OkHttpDataSource
import androidx.media3.exoplayer.ExoPlayer
import androidx.media3.exoplayer.source.DefaultMediaSourceFactory
import androidx.media3.ui.PlayerView
import app.homephotos.core.Device
import app.homephotos.core.Item
import app.homephotos.core.Local
import app.homephotos.core.Mark
import app.homephotos.core.Marks
import app.homephotos.core.Shelf
import app.homephotos.core.Who
import java.text.NumberFormat
import java.time.LocalDateTime
import java.time.ZoneOffset
import java.time.format.DateTimeFormatter
import java.time.format.FormatStyle
import java.util.Locale
import kotlin.math.roundToInt
import kotlinx.coroutines.launch

@Composable
fun ViewerScreen(model: Model, page: Page.Viewer) {
    var items by remember { mutableStateOf(page.items) }
    val device = LocalContext.current.home.link.value?.device ?: return
    if (items.isEmpty()) return
    val pager = rememberPagerState(page.start) { items.size }
    var bars by remember { mutableStateOf(true) }
    /** Who is who is shown only when asked for, then in the next photos as well. */
    var who by remember { mutableStateOf(false) }
    var zoomed by remember { mutableStateOf(false) }
    val item = items[pager.currentPage.coerceAtMost(items.lastIndex)]
    fun gone() {
        items = items.filter { it.id != item.id }
        if (items.isEmpty()) model.back()
    }

    // The photo may have been turned or got another date.
    val now by read(model, item.id) { it.catalog.item(item.id) }
    LaunchedEffect(now) { now?.let { n -> items = items.map { if (it.id == n.id) n else it } } }
    val people by read(model, item.id) { l -> item.id.takeIf { l.faces.any(it) } }
    val marks by read(model, item.id, now?.version, who) { l -> if (who) l.faces.of(item.id)?.let { item.id to it } else null }
    var chosen by remember { mutableStateOf<Who?>(null) }
    val turning by model.editor.turning.collectAsStateWithLifecycle()

    LaunchedEffect(item.id) { model.viewed = item.id.takeIf { it != page.items[page.start].id } }
    // Pulling the photo down closes it.
    val scope = rememberCoroutineScope()
    val pulled = remember { Animatable(0f) }
    val pull = if (zoomed) Modifier else Modifier.pointerInput(Unit) {
        fun release() {
            if (pulled.value > 120.dp.toPx()) model.back() else scope.launch { pulled.animateTo(0f) }
        }
        detectVerticalDragGestures(onDragEnd = ::release, onDragCancel = ::release) { change, by ->
            change.consume()
            scope.launch { pulled.snapTo((pulled.value + by).coerceAtLeast(0f)) }
        }
    }

    Box(Modifier.fillMaxSize().background(Color.Black).then(pull)) {
        HorizontalPager(pager, Modifier.fillMaxSize().graphicsLayer {
            translationY = pulled.value
            val small = 1 - (pulled.value / size.height).coerceIn(0f, 0.4f)
            scaleX = small
            scaleY = small
        }, key = { items[it].id }, userScrollEnabled = !zoomed) { n ->
            val here = items[n]
            val faces = marks?.takeIf { who && bars && page.shelf != Shelf.Trash && it.first == here.id && here.id !in turning }?.second
            if (here.video) {
                if (n == pager.settledPage) Video(device, here) else Zoomable(device, here, thumbnailOnly = true, 0, null, {}, {}, {})
            } else Zoomable(device, here, thumbnailOnly = false,
                turning[here.id]?.takeIf { it.version == here.version }?.by ?: 0, faces, { chosen = it }, onTap = { bars = !bars }, onZoom = { if (n == pager.currentPage) zoomed = it })
        }
        val found = people == item.id && page.shelf != Shelf.Trash
        if (bars) Bars(model, page.shelf, item, who, marks?.takeIf { it.first == item.id }?.second, { chosen = it }, { who = !who }.takeIf { found }, ::gone) { items = items.map { if (it.id == item.id) it.copy(favorite = !it.favorite) else it } }
    }
    chosen?.let { FaceSheet(model, item, it) { chosen = null } }
}

@kotlin.OptIn(ExperimentalMaterial3Api::class)
@Composable
private fun Bars(model: Model, shelf: Shelf, item: Item, who: Boolean, faces: Marks?, onFace: (Who) -> Unit, onWho: (() -> Unit)?, gone: () -> Unit,
                 starred: () -> Unit) = Column(Modifier.fillMaxSize()) {
    val context = LocalContext.current
    var albums by remember { mutableStateOf(false) }
    var ask by remember { mutableStateOf(false) }
    var info by remember { mutableStateOf(false) }
    Row(Modifier.fillMaxWidth().background(Color(0x99000000)).statusBarsPadding(), verticalAlignment = Alignment.CenterVertically) {
        Action(R.drawable.ic_back, R.string.back) { model.back() }
        Text(item.shot?.let { dateTime(it) } ?: stringResource(R.string.no_date), Modifier.weight(1f), Color.White)
        onWho?.let { Action(R.drawable.ic_people, if (who) R.string.who_hide else R.string.who, tint = if (who) MaterialTheme.colorScheme.primary else Color.Unspecified, onClick = it) }
        if (shelf != Shelf.Trash && item.local == null) MoreEdits(model, shelf, listOf(item)) {}
        Action(R.drawable.ic_info, R.string.details) { info = true }
    }
    Box(Modifier.weight(1f))
    // faces whose place in an edited photo is not known
    faces?.faces?.filter { it.box == null }?.takeIf { it.isNotEmpty() }?.let { list ->
        Row(Modifier.fillMaxWidth().background(Color(0x99000000)).horizontalScroll(rememberScrollState()).padding(12.dp, 4.dp), Arrangement.spacedBy(8.dp)) {
            list.forEach { m -> AssistChip({ onFace(m) }, { Text(m.shown()) }) }
        }
    }
    val local = item.local
    if (local != null) {
        OnlyInPhone(model, item, local)
        if (info) ModalBottomSheet({ info = false }) { LocalDetails(item, local) }
        return@Column
    }
    // A video has its controls at the bottom, so the buttons stay clear of them on an opaque strip.
    Row(Modifier.fillMaxWidth().background(if (item.video) Color.Black else Color(0x99000000)).navigationBarsPadding(), Arrangement.SpaceEvenly) {
        if (shelf == Shelf.Trash) {
            Action(R.drawable.ic_restore, R.string.recover) { model.change(R.string.recovered) { recover(listOf(item.id)) }; gone() }
        } else {
            Action(if (item.favorite) R.drawable.ic_star_full else R.drawable.ic_star, if (item.favorite) R.string.unfavorite else R.string.favorite,
                tint = if (item.favorite) MaterialTheme.colorScheme.primary else Color.Unspecified) {
                model.change { favorite(listOf(item.id), !item.favorite) }; starred()
            }
            Action(R.drawable.ic_add, R.string.add_to_album) { albums = true }
            if (item.mine && !item.video) Action(R.drawable.ic_turn, R.string.turn_right) { model.editor.turn(listOf(item), 90) }
            Action(R.drawable.ic_share, R.string.share) { model.share(item) { context.startActivity(it) } }
            Action(R.drawable.ic_trash, R.string.to_trash, enabled = item.mine) { ask = true }
        }
    }
    if (albums) AlbumPicker(model, listOf(item.id), { albums = false }, { albums = false })
    if (ask) TrashDialog(1, 0, { ask = false }) { ask = false; model.change(R.string.trashed) { trash(listOf(item.id)) }; gone() }
    if (info) ModalBottomSheet({ info = false }) { Details(model, item) }
}

/** The bottom of the screen for a photo that is not on the device: what is known about it, and sending it there. */
@Composable
private fun OnlyInPhone(model: Model, item: Item, local: Local) =
    Row(Modifier.fillMaxWidth().background(if (item.video) Color.Black else Color(0x99000000)).navigationBarsPadding().padding(16.dp, 6.dp, 4.dp, 6.dp),
        Arrangement.spacedBy(10.dp), Alignment.CenterVertically) {
        val context = LocalContext.current
        var sent by remember(item.id) { mutableStateOf(false) }
        Badge(Mark(local.state, local.state != null))
        Text(stringResource(if (sent) R.string.added_to_backup else local.title), Modifier.weight(1f), Color.White)
        if (local.free && !sent) Button({ sent = true; model.send(listOf(local.file)) }) { Text(stringResource(R.string.back_up)) }
        Action(R.drawable.ic_share, R.string.share) { model.shareLocal(local) { context.startActivity(it) } }
    }

@Composable
private fun LocalDetails(item: Item, local: Local) = Column(Modifier.padding(24.dp, 0.dp, 24.dp, 32.dp), Arrangement.spacedBy(10.dp)) {
    Text(item.name, style = MaterialTheme.typography.titleMedium)
    item.shot?.let { Line(R.string.taken, dateTime(it)) }
    Line(R.string.size, Formatter.formatShortFileSize(LocalContext.current, local.file.size))
    Text(stringResource(if (local.state == null) R.string.unsure_text else R.string.only_here_text), color = MaterialTheme.colorScheme.onSurfaceVariant)
}

@Composable
private fun dateTime(shot: Long): String = LocalDateTime.ofEpochSecond(shot, 0, ZoneOffset.UTC)
    .format(DateTimeFormatter.ofLocalizedDateTime(FormatStyle.LONG, FormatStyle.SHORT).withLocale(locale()))

@Composable
private fun Details(model: Model, item: Item) {
    val d = read(model, item.id) { it.catalog.details(item.id) }.value ?: return
    val place by read(model, item.id) { it.library.place(item.id) }
    val spot by read(model, item.id) { it.library.spot(item.id) }
    val things = read(model, item.id) { it.library.things(item.id) }.value.orEmpty()
    val marked = read(model, item.id) { it.catalog.marked(item.id) }.value.orEmpty()
    val studio by model.home.studio.collectAsStateWithLifecycle()
    val shrinking by model.shrinking.state.collectAsStateWithLifecycle()
    val locale = locale()
    fun number(v: Double) = NumberFormat.getInstance(locale).apply { maximumFractionDigits = 1 }.format(v)
    Column(Modifier.verticalScroll(rememberScrollState()).padding(24.dp, 0.dp, 24.dp, 32.dp), Arrangement.spacedBy(10.dp)) {
        Text(d.name, style = MaterialTheme.typography.titleMedium)
        d.shot?.let { Line(R.string.taken, dateTime(it)) }
        if (d.width > 0) Line(R.string.size, "${d.width} × ${d.height}, ${Formatter.formatShortFileSize(LocalContext.current, d.size)}")
        if (item.video && studio != null) {
            LaunchedEffect(Unit) { if (shrinking.all == null) model.shrinking.remember() }
            shrinkPast(item.name, shrinking.all?.past?.get(item.id), true)?.let { Line(R.string.shrinking, it) }
        }
        place?.let { Line(R.string.place, it.shown()) }
        spot?.let { s ->
            val context = LocalContext.current
            Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                OutlinedButton({ model.pages += Page.Map(focus = s) }) { Text(stringResource(R.string.show_on_map)) }
                // the only way a position can leave the app
                TextButton({
                    val at = "%.6f,%.6f".format(Locale.ROOT, s.lat, s.lon)
                    try {
                        context.startActivity(Intent(Intent.ACTION_VIEW, "geo:$at?q=$at".toUri()))
                    } catch (_: ActivityNotFoundException) {
                        model.say(R.string.no_map_app)
                    }
                }) { Text(stringResource(R.string.other_map)) }
            }
        }
        val exposure = listOfNotNull(d.camera, d.aperture?.takeIf { it > 0 }?.let { "f/" + number(it) },
            d.exposure?.takeIf { it > 0 }?.let { if (it < 1) "1/${(1 / it).roundToInt()} s" else number(it) + " s" },
            d.focal?.takeIf { it > 0 }?.let { number(it) + " mm" }, d.iso?.takeIf { it > 0 }?.let { "ISO $it" })
        if (exposure.isNotEmpty()) Line(R.string.camera, exposure.joinToString(" · "))
        d.owner?.let { Line(R.string.owner, it) }
        if (things.isNotEmpty()) Line(R.string.things, things.joinToString())
        if (d.people.isNotEmpty()) Line(R.string.tab_people, d.people.joinToString())
        marked.forEach { (id, name) ->
            Row(verticalAlignment = Alignment.CenterVertically) {
                Text(stringResource(R.string.mark_yours, name), Modifier.weight(1f), style = MaterialTheme.typography.bodySmall)
                TextButton({ model.arrange(R.string.who_removed) { mark(id, listOf(item.id), false) } }) { Text(stringResource(R.string.remove)) }
            }
        }
        if (d.albums.isNotEmpty()) Line(R.string.tab_albums, d.albums.joinToString())
    }
}

@Composable
private fun Line(label: Int, value: String) = Column {
    Text(stringResource(label), color = MaterialTheme.colorScheme.onSurfaceVariant, style = MaterialTheme.typography.labelMedium)
    Text(value)
}

@Composable
private fun Zoomable(device: Device, item: Item, thumbnailOnly: Boolean, turned: Int, faces: Marks?, onFace: (Who) -> Unit, onTap: () -> Unit,
                     onZoom: (Boolean) -> Unit) = Box(Modifier.fillMaxSize()) {
    val context = LocalContext.current
    var scale by remember { mutableFloatStateOf(1f) }
    var shift by remember { mutableStateOf(Offset.Zero) }
    fun apply(size: IntSize, center: Offset, zoom: Float, pan: Offset) {
        val new = (scale * zoom).coerceIn(1f, 8f)
        val middle = Offset(size.width / 2f, size.height / 2f)
        val moved = (shift - (center - middle)) * (new / scale) + (center - middle) + pan
        val edge = Offset(size.width * (new - 1) / 2, size.height * (new - 1) / 2)
        shift = Offset(moved.x.coerceIn(-edge.x, edge.x), moved.y.coerceIn(-edge.y, edge.y))
        scale = new
        onZoom(new > 1f)
    }
    val request = remember(item.id, item.version, thumbnailOnly) {
        if (thumbnailOnly) thumbnail(context, device, item)
        else preview(context, device, item)
    }
    Picture(request, item.name, Modifier.fillMaxSize()
        .pointerInput(Unit) { detectTapGestures(onTap = { onTap() }, onDoubleTap = { apply(size, it, if (scale > 1f) 0.01f else 3f, Offset.Zero) }) }
        .pointerInput(Unit) {
            // One finger belongs to the pager until the picture is enlarged.
            awaitEachGesture {
                awaitFirstDown(requireUnconsumed = false)
                do {
                    val e = awaitPointerEvent()
                    if (e.changes.count { it.pressed } > 1 || scale > 1f) {
                        val center = e.calculateCentroid(useCurrent = false)
                        if (center != Offset.Unspecified) apply(size, center, e.calculateZoom(), e.calculatePan())
                        e.changes.forEach { if (it.positionChanged()) it.consume() }
                    }
                } while (e.changes.any { it.pressed })
            }
        }
        .graphicsLayer {
            // lying on its side it has to fit the screen again
            val wide = minOf(size.width, size.height * item.ratio)
            val fit = if (turned % 180 == 0) 1f else minOf(size.width / (wide / item.ratio), size.height / wide)
            scaleX = scale * fit
            scaleY = scale * fit
            rotationZ = turned.toFloat()
            translationX = shift.x
            translationY = shift.y
        },
        ContentScale.Fit)
    if (faces != null) Names(faces, { scale }, { shift }, onFace)
}

@OptIn(UnstableApi::class)
@Composable
private fun Video(device: Device, item: Item) = Player(item.local?.file?.key ?: device.preview(item.id, true).toString(), device.takeIf { item.local == null }?.let { OkHttpDataSource.Factory(it.pictures) },
    Modifier.fillMaxSize().navigationBarsPadding().padding(top = 56.dp, bottom = 48.dp))

/** Plays a file of the phone, or what [from] reads. */
@OptIn(UnstableApi::class)
@Composable
fun Player(address: String, from: DataSource.Factory?, modifier: Modifier) {
    val context = LocalContext.current
    val player = remember(address) {
        val source = if (from == null) DefaultMediaSourceFactory(context) else DefaultMediaSourceFactory(from)
        ExoPlayer.Builder(context).setMediaSourceFactory(source).build().apply {
            setMediaItem(MediaItem.fromUri(address))
            playWhenReady = true
            prepare()
        }
    }
    DisposableEffect(player) { onDispose { player.release() } }
    androidx.lifecycle.compose.LifecycleStartEffect(player) { onStopOrDispose { player.pause() } }
    AndroidView({ PlayerView(it).apply { setShowNextButton(false); setShowPreviousButton(false) } },
        modifier, update = { it.player = player })
}
