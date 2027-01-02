package app.homephotos

import android.text.format.DateFormat
import android.text.format.Formatter
import androidx.activity.compose.BackHandler
import androidx.compose.animation.core.Animatable
import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.gestures.awaitEachGesture
import androidx.compose.foundation.gestures.awaitFirstDown
import androidx.compose.foundation.gestures.calculateCentroid
import androidx.compose.foundation.gestures.calculateZoom
import androidx.compose.foundation.gestures.detectDragGesturesAfterLongPress
import androidx.compose.foundation.gestures.detectVerticalDragGestures
import androidx.compose.foundation.gestures.scrollBy
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.BoxWithConstraints
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.aspectRatio
import androidx.compose.foundation.layout.fillMaxHeight
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.offset
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.LazyListState
import androidx.compose.foundation.lazy.grid.items
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.lazy.rememberLazyListState
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.DropdownMenu
import androidx.compose.material3.DropdownMenuItem
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.Icon
import androidx.compose.material3.ListItem
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.ModalBottomSheet
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.material3.pulltorefresh.PullToRefreshBox
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.derivedStateOf
import androidx.compose.runtime.getValue
import androidx.compose.runtime.key
import androidx.compose.runtime.mutableFloatStateOf
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.rememberUpdatedState
import androidx.compose.runtime.setValue
import androidx.compose.runtime.withFrameNanos
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.draw.clipToBounds
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.TransformOrigin
import androidx.compose.ui.graphics.graphicsLayer
import androidx.compose.ui.input.pointer.PointerEventPass
import androidx.compose.ui.input.pointer.changedToUp
import androidx.compose.ui.input.pointer.pointerInput
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.platform.LocalConfiguration
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.platform.LocalDensity
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.res.pluralStringResource
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.heading
import androidx.compose.ui.semantics.onLongClick
import androidx.compose.ui.semantics.selected
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.IntOffset
import androidx.compose.ui.unit.dp
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import app.homephotos.core.Device
import app.homephotos.core.Item
import app.homephotos.core.Local
import app.homephotos.core.Mark
import app.homephotos.core.Shelf
import app.homephotos.core.State
import app.homephotos.core.together
import coil3.compose.AsyncImage
import coil3.request.CachePolicy
import coil3.request.ImageRequest
import java.time.LocalDate
import java.time.format.DateTimeFormatter
import java.util.Locale
import kotlin.math.roundToInt
import kotlin.math.sqrt
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.delay
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext

@Composable
fun locale(): Locale = LocalConfiguration.current.locales[0]

/** The picture for the whole screen. Those of the phone do not need any [device]. The thumbnail stands in for it until it comes. */
fun preview(context: coil3.PlatformContext, device: Device?, item: Item) =
    item.local?.let { l ->
        ImageRequest.Builder(context).data(l.file.key).memoryCacheKey("${l.file.key}.${item.version}").placeholderMemoryCacheKey(l.small(item)).build()
    } ?: ImageRequest.Builder(context).data(device?.preview(item.id, false)?.toString()).memoryCacheKey("fs${item.id}.${item.version}")
        .diskCacheKey("fs${item.id}.${item.version}").placeholderMemoryCacheKey("tn${item.id}.${item.version}").build()

private fun Local.small(item: Item) = "small ${file.key}.${item.version}"

fun thumbnail(context: coil3.PlatformContext, device: Device?, item: Item) =
    item.local?.let { ImageRequest.Builder(context).data(PhoneThumb(it.file.key)).memoryCacheKey(it.small(item)).build() }
        ?: thumbnail(context, device, item.id, item.version)

fun thumbnail(context: coil3.PlatformContext, device: Device?, id: Long, version: Long) =
    // The version is only in the cache key: the device gets nothing it does not know.
    ImageRequest.Builder(context).data(device?.thumbnail(id)?.toString()).memoryCacheKey("tn$id.$version").diskCacheKey("tn$id.$version").build()

/** A picture from the device. One that failed is asked for again later: the device may just be resting. */
@Composable
fun Picture(request: ImageRequest, name: String?, modifier: Modifier, scale: ContentScale, cached: ImageRequest? = null,
            onReady: (width: Int, height: Int) -> Unit = { _, _ -> }) {
    // A tile that only flies by while scrolling is shown from the phone or not at all, the device is not bothered by it.
    var stayed by remember(request) { mutableStateOf(cached == null) }
    var ready by remember(request) { mutableStateOf(false) }
    var failed by remember(request) { mutableStateOf(false) }
    var attempt by remember(request) { mutableIntStateOf(0) }
    LaunchedEffect(request) {
        if (!stayed) {
            delay(150)
            stayed = !ready
        }
    }
    // Only a request that failed is repeated. One that waits for its turn must not lose it.
    LaunchedEffect(request, failed) {
        if (!failed) return@LaunchedEffect
        delay(minOf(6_000L shl attempt, 60_000L))
        failed = false
        attempt++
    }
    key(stayed && !ready || cached == null, attempt) {
        AsyncImage(if (stayed || cached == null) request else cached, name, modifier, contentScale = scale, onSuccess = {
            ready = true
            it.result.image.run { onReady(width, height) }
        },
            onError = { failed = stayed || cached == null })
    }
}

/** Rows made for one list, layout and width; replaced as a whole. */
private class Arranged(val items: List<Item>, val view: View, val width: Float, val rows: List<Row>)

@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun PhotosScreen(model: Model, shelf: Shelf, title: String, onBack: (() -> Unit)? = null, empty: Int = R.string.empty, /** Only this one of the phone, without a device. */ folder: String? = null,
                 above: (@Composable () -> Unit)? = null, actions: @Composable () -> Unit = {}) {
    val here by model.onlyHere.items.collectAsStateWithLifecycle()
    val more = if (shelf == Shelf.Library) here else emptyList()
    val link by model.home.link.collectAsStateWithLifecycle()
    val there by read(model, shelf, more) { together(it.library.items(shelf), more) }
    val own by phone(model, link == null, folder) { if (link != null) null else if (folder == null) here else model.onlyHere.of(folder) }
    val items = if (link == null) own else there
    var picked by remember { mutableStateOf(emptySet<Long>()) }
    val sync by model.home.sync.collectAsStateWithLifecycle()
    val state = rememberLazyListState()
    var arranged by remember { mutableStateOf<Arranged?>(null) }
    val month = DateTimeFormatter.ofPattern("LLLL yyyy", locale())
    val place by remember(month) {
        derivedStateOf {
            arranged?.takeIf { state.firstVisibleItemIndex > 0 && it.view.look != Look.YEARS }
                ?.rows?.getOrNull(state.firstVisibleItemIndex)?.day?.let { LocalDate.ofEpochDay(it).format(month) }
        }
    }
    BackHandler(picked.isNotEmpty()) { picked = emptySet() }
    // other photos start from the top
    val showing = remember { arrayOf(shelf) }
    LaunchedEffect(shelf) {
        if (showing[0] != shelf) state.scrollToItem(0)
        showing[0] = shelf
    }

    Column {
        if (picked.isEmpty()) Header(if (shelf == Shelf.Library) place ?: title else title, onBack) {
            actions()
            if (shelf == Shelf.Library && link != null) Action(R.drawable.ic_search, R.string.search) { model.pages += Page.Search }
            if (shelf == Shelf.Trash && !items.isNullOrEmpty()) {
                var empty by remember { mutableStateOf<List<Long>?>(null) }
                TextButton({ empty = items!!.map { it.id } }) { Text(stringResource(R.string.gone_all)) }
                empty?.let { ids -> GoneDialog(model, ids, { empty = null }) { empty = null } }
            }
            LookMenu(model, shelf)
            FilmAction(model, shelf, title, items.orEmpty())
            if (shelf is Shelf.InAlbum) AlbumMenu(model, shelf.id, title)
            if (shelf is Shelf.OfPerson) PersonMenu(model, shelf.id, title)
            if (shelf is Shelf.OfTrip) TripMenu(model, shelf.id, title)
        } else Header(pluralStringResource(R.plurals.selected, picked.size, picked.size), { picked = emptySet() }, R.drawable.ic_close) {
            Selection(model, shelf, items.orEmpty().filter { it.id in picked }) { picked = emptySet() }
        }
        if (picked.isEmpty()) above?.invoke()
        SyncStrip(model)
        PullToRefreshBox(sync.running && items != null, { model.refresh() }, Modifier.weight(1f)) {
            val list = items ?: return@PullToRefreshBox
            if (list.isEmpty()) return@PullToRefreshBox Empty(stringResource(if (link == null) R.string.empty_phone else if (shelf == Shelf.Library) R.string.empty_library else empty))
            Timeline(model, list, shelf.dated, state, arranged, { arranged = it }, picked, { picked = it }) { index ->
                model.pages += Page.Viewer(list, index, shelf)
            }
        }
    }
}

@Composable
private fun LookMenu(model: Model, shelf: Shelf) {
    val dated = shelf.dated
    val link by model.home.link.collectAsStateWithLifecycle()
    val phone by model.onlyHere.shown.collectAsStateWithLifecycle()
    var open by remember { mutableStateOf(false) }
    val view by model.view.collectAsStateWithLifecycle()
    Box {
        Action(R.drawable.ic_look, R.string.look) { open = true }
        DropdownMenu(open, { open = false }) {
            Look.entries.filter { dated || it == Look.MONTHS || it == Look.MOSAIC }.forEach { look ->
                DropdownMenuItem({ Text(stringResource(look.title)) }, { model.setView(view.with(look)); open = false },
                    trailingIcon = { if (look == view.look) Icon(painterResource(R.drawable.ic_check), null, tint = MaterialTheme.colorScheme.primary) })
            }
            if (shelf == Shelf.Library && link != null) {
                HorizontalDivider()
                DropdownMenuItem({ Text(stringResource(R.string.show_phone)) }, { model.onlyHere.show(!phone); open = false },
                    trailingIcon = { if (phone) Icon(painterResource(R.drawable.ic_check), null, tint = MaterialTheme.colorScheme.primary) })
            }
            HorizontalDivider()
            Row(Modifier.fillMaxWidth(), Arrangement.SpaceEvenly) {
                Action(R.drawable.ic_remove, R.string.smaller, enabled = view.look != Look.YEARS) { model.setView(view.step(1, dated)) }
                Action(R.drawable.ic_add, R.string.larger, enabled = view.look == Look.YEARS || view.size > 0) { model.setView(view.step(-1)) }
            }
        }
    }
}

/** The photos themselves: scrolling, pinching to change their size, and dragging after a long press to select. */
@Composable
private fun Timeline(model: Model, items: List<Item>, dated: Boolean, state: LazyListState, arranged: Arranged?, onArranged: (Arranged) -> Unit,
                     picked: Set<Long>, onPick: (Set<Long>) -> Unit, onOpen: (Int) -> Unit) = BoxWithConstraints(Modifier.fillMaxSize().clipToBounds()) {
    val density = LocalDensity.current
    val width = maxWidth.value
    val view by model.view.collectAsStateWithLifecycle()
    val scope = rememberCoroutineScope()
    val zoom = remember { Animatable(1f) }
    var center by remember { mutableStateOf(Offset.Zero) }
    var held by remember { mutableStateOf(false) }      // two fingers are on the photos
    suspend fun settle() {
        zoom.animateTo(1f)
        center = Offset.Zero
    }
    val now by rememberUpdatedState(arranged)
    val selected by rememberUpdatedState(picked)

    /** Position in the list of the photo under a finger. */
    fun at(p: Offset): Int? {
        val info = state.layoutInfo.visibleItemsInfo.firstOrNull { p.y < it.offset + it.size } ?: return null
        return now?.rows?.getOrNull(info.index)?.indexAt(p.x / density.density, width)
    }

    LaunchedEffect(items, view, width, dated) {
        val old = arranged
        if (old != null && old.items === items && old.view == view && old.width == width) return@LaunchedEffect
        val rows = withContext(Dispatchers.Default) { arrange(items, view, width, dated) }
        val resized = old != null && old.items === items
        val pinched = center != Offset.Zero
        val back = model.viewed?.let { id -> items.indexOfFirst { it.id == id } }?.takeIf { it >= 0 && old == null }
        model.viewed = null
        val keep = if (resized) {
            // what is under the fingers, or else at the top, stays where it is
            val y = if (pinched) center.y else with(density) { 60.dp.toPx() }
            at(Offset(center.x, y))?.let { it to y }
        } else back?.let { it to state.layoutInfo.viewportSize.height / 2f }
        if (keep != null) {
            val row = rows.rowOf(keep.first)
            val half = (rows[row] as? Row.Photos)?.let { with(density) { it.height.dp.toPx() } / 2 } ?: 0f
            state.requestScrollToItem(row, (half - keep.second).roundToInt())
        }
        if (resized && pinched && view.look != Look.YEARS && old.view.look != Look.YEARS) {
            // the picture under the fingers does not jump: a smaller tile starts magnified and the other way round
            zoom.snapTo(zoom.value * columns(view.size, width) / columns(old.view.size, width))
        }
        onArranged(Arranged(items, view, width, rows))
        // The fingers may be gone by now, and the new magnification has stopped the way back to the normal size.
        if (!held) scope.launch { settle() }
    }

    val pinch = Modifier.pointerInput(width, dated) {
        awaitEachGesture {
            awaitFirstDown(requireUnconsumed = false, pass = PointerEventPass.Initial)
            var pinching = false
            var turned = false      // years and photos do not follow each other in one movement
            do {
                val e = awaitPointerEvent(PointerEventPass.Initial)
                if (e.changes.count { it.pressed } > 1) {
                    pinching = true
                    held = true
                    e.calculateCentroid(useCurrent = true).let { if (it != Offset.Unspecified) center = it }
                    val by = e.calculateZoom()
                    val shown = now?.view
                    val wanted = model.view.value
                    if (!turned && shown == wanted) {
                        val z = (zoom.value * by).coerceIn(0.5f, 2.2f)
                        scope.launch { zoom.snapTo(z) }
                        val c = columns(shown.size, width)
                        val next = when {
                            shown.look == Look.YEARS -> if (z > 1.25f) -1 else 0
                            z < 1 && shown.size == SIZES.lastIndex -> if (z < 0.75f && dated) 1 else 0
                            z < 1 && z < sqrt(c.toFloat() / columns(shown.size + 1, width)) -> 1
                            z > 1 && shown.size > 0 && z > sqrt(c.toFloat() / columns(shown.size - 1, width)) -> -1
                            else -> 0
                        }
                        if (next != 0) {
                            val new = shown.step(next, dated)
                            if (new.look == Look.YEARS || shown.look == Look.YEARS) {
                                turned = true
                                scope.launch { zoom.animateTo(1f) }
                            }
                            model.setView(new)
                        }
                    }
                }
                if (pinching) e.changes.forEach { it.consume() }
            } while (e.changes.any { it.pressed })
            held = false
            if (pinching) scope.launch { settle() }
        }
    }

    // Selecting by dragging: from the photo that was held to the one under the finger.
    var scrollBy by remember { mutableFloatStateOf(0f) }
    var finger by remember { mutableStateOf(Offset.Zero) }
    var start by remember { mutableStateOf<Int?>(null) }
    var base by remember { mutableStateOf(emptySet<Long>()) }
    fun extend() {
        val from = start ?: return
        val to = at(finger) ?: return
        onPick(base + (minOf(from, to)..maxOf(from, to)).map { items[it].id })
    }
    LaunchedEffect(scrollBy != 0f) {
        while (scrollBy != 0f) {
            withFrameNanos { }
            state.scrollBy(scrollBy)
            extend()
        }
    }
    val hold = if (arranged?.view?.look == Look.YEARS) Modifier else Modifier.pointerInput(Unit) {
        // Letting go after a long press is not a tap on the photo.
        awaitPointerEventScope {
            while (true) awaitPointerEvent(PointerEventPass.Initial).changes.forEach { if (start != null && it.changedToUp()) it.consume() }
        }
    }.pointerInput(items, width) {
        val edge = 72.dp.toPx()
        fun end() {
            start = null
            scrollBy = 0f
        }
        detectDragGesturesAfterLongPress({ p ->
            finger = p
            base = selected
            start = at(p)
            extend()
        }, ::end, ::end) { change, _ ->
            finger = change.position
            scrollBy = when {
                finger.y < edge -> (finger.y - edge) / 4
                finger.y > size.height - edge -> (finger.y - size.height + edge) / 4
                else -> 0f
            }
            extend()
        }
    }

    val shown = arranged ?: return@BoxWithConstraints
    Box(pinch.then(hold)) {
        LazyColumn(Modifier.fillMaxSize().graphicsLayer {
            scaleX = zoom.value
            scaleY = zoom.value
            transformOrigin = TransformOrigin(center.x / size.width, center.y / size.height)
        }, state) {
            items(shown.rows, key = { it.key }, contentType = { it::class }) { row ->
                when (row) {
                    is Row.Title -> TitleRow(row, first = row === shown.rows[0])
                    is Row.Photos -> PhotoRow(model, row, shown.view.size, picked, onPick, onOpen)
                    is Row.Months -> MonthRow(model, row) { m ->
                        scope.launch {
                            center = Offset.Zero
                            val new = View(view.before, view.size, view.before)
                            val rows = withContext(Dispatchers.Default) { arrange(items, new, width, dated) }
                            // the title of the month goes right above its first photo
                            state.requestScrollToItem((rows.rowOf(m.index) - 1).coerceAtLeast(0))
                            onArranged(Arranged(items, new, width, rows))
                            model.setView(new)
                        }
                    }
                }
            }
        }
    }
    if (shown.rows.size > 40) FastScroll(state, shown.rows, Modifier.align(Alignment.CenterEnd))
}

@Composable
private fun TitleRow(row: Row.Title, first: Boolean) {
    val locale = locale()
    val name = remember(row, locale) { row.day?.let { LocalDate.ofEpochDay(it).format(DateTimeFormatter.ofPattern(if (row.year) "yyyy" else "LLLL yyyy", locale)) } }
    Row(Modifier.fillMaxWidth().padding(12.dp, if (first) 4.dp else 20.dp, 40.dp, 8.dp), Arrangement.spacedBy(8.dp)) {
        Text(name?.replaceFirstChar { it.titlecase(locale) } ?: stringResource(R.string.no_date), Modifier.alignByBaseline().semantics { heading() },
            style = MaterialTheme.typography.titleMedium, fontWeight = FontWeight.SemiBold)
        Text(pluralStringResource(R.plurals.items, row.count, row.count), Modifier.alignByBaseline(), MaterialTheme.colorScheme.onSurfaceVariant,
            style = MaterialTheme.typography.labelMedium)
        // on the page of a person how old they were then
        if (!row.year) ageOn(LocalBorn.current, row.day?.let(LocalDate::ofEpochDay))?.let { Text(it, Modifier.alignByBaseline(), MaterialTheme.colorScheme.primary, style = MaterialTheme.typography.labelMedium) }
    }
}

@Composable
private fun PhotoRow(model: Model, row: Row.Photos, size: Int, picked: Set<Long>, onPick: (Set<Long>) -> Unit, onOpen: (Int) -> Unit) = Column {
    val locale = locale()
    if (row.labels.isNotEmpty()) Box(Modifier.fillMaxWidth().padding(top = 8.dp, bottom = 5.dp)) {
        row.labels.forEach { l ->
            // d. M. fits above a single photo, wider days get the whole name
            val pattern = remember(locale, l.width > 180) { DateFormat.getBestDateTimePattern(locale, if (l.width > 180) "EEEEdMMMM" else "EEEdM") }
            Text(l.day?.let { LocalDate.ofEpochDay(it).format(DateTimeFormatter.ofPattern(pattern, locale)) }.orEmpty(),
                Modifier.offset(l.x.dp).width(l.width.dp).padding(start = if (l.x == 0f && l.width > 180) 12.dp else 4.dp),
                color = MaterialTheme.colorScheme.onSurfaceVariant, style = MaterialTheme.typography.labelMedium, maxLines = 1, softWrap = false,
                overflow = TextOverflow.Ellipsis)
        }
    }
    Box(Modifier.fillMaxWidth().height((row.height + GAP).dp)) {
        row.tiles.forEach { t -> key(t.item.id) { PhotoTile(model, t, row.height, size, t.item.id in picked, picked.isNotEmpty(), { onOpen(t.index) }) {
            onPick(if (t.item.id in picked) picked - t.item.id else picked + t.item.id)
        } } }
    }
}

private val LARGE_TILE = RoundedCornerShape(4.dp)
private val SMALL_TILE = RoundedCornerShape(2.dp)

@Composable
private fun PhotoTile(model: Model, tile: Tile, height: Float, size: Int, on: Boolean, picking: Boolean, onOpen: () -> Unit, onFlip: () -> Unit) {
    val device = model.home.link.collectAsStateWithLifecycle().value?.device
    val context = LocalContext.current
    val item = tile.item
    val local = item.local.takeIf { device != null }     // without a device there is no backup to tell about
    val large = tile.width >= 56
    val state = local?.let { stringResource(it.title) } ?: if (item.moving) stringResource(R.string.motion) else null
    Box(Modifier.offset(tile.x.dp).size(tile.width.dp, height.dp).clip(if (large) LARGE_TILE else SMALL_TILE).background(MaterialTheme.colorScheme.surfaceContainerHigh)
        .semantics {
            contentDescription = if (state != null) "${item.name}, $state" else item.name
            selected = on
            onLongClick { onFlip(); true }
        }.clickable { if (picking) onFlip() else onOpen() }) {
        val small = remember(item.id, item.version, device) { thumbnail(context, device, item) }
        val cached = remember(small) { small.newBuilder().networkCachePolicy(CachePolicy.DISABLED).build() }
        // Only a photo over the whole screen is worth the larger picture.
        val whole = remember(small, size) { if (size == 0 && !item.video) preview(context, device, item) else null }
        val inside = Modifier.fillMaxSize().padding(if (on) minOf(10f, height / 8).dp else 0.dp)
        Picture(small, null, inside, ContentScale.Crop, cached)
        if (whole != null) Picture(whole, null, inside, ContentScale.Crop, remember(whole) { whole.newBuilder().networkCachePolicy(CachePolicy.DISABLED).build() })
        if (item.video) {
            if (large) Text(duration(item.seconds), Modifier.align(Alignment.BottomEnd).padding(4.dp)
                .background(Color(0xAA000000), CircleShape).padding(6.dp, 1.dp), Color.White, style = MaterialTheme.typography.labelSmall)
            else Icon(painterResource(R.drawable.ic_play), null, Modifier.align(Alignment.BottomEnd).padding(2.dp).size(13.dp)
                .background(Color(0x99000000), CircleShape).padding(2.dp), Color.White)
        }
        local?.let { Box(Modifier.align(Alignment.TopEnd).padding(if (large) 4.dp else 2.dp)) { Badge(Mark(it.state, it.state != null), if (large) 22.dp else 15.dp) } }
        if (item.moving) MotionMark(Modifier.align(Alignment.TopEnd).padding(if (large) 5.dp else 2.dp).size(if (large) 17.dp else 12.dp))
        if (item.favorite && large) Icon(painterResource(R.drawable.ic_star_full), null,
            Modifier.align(Alignment.BottomStart).padding(4.dp).size(16.dp), MaterialTheme.colorScheme.primary)
        if (on) Icon(painterResource(R.drawable.ic_check), null, Modifier.padding(3.dp).size(minOf(22f, tile.width / 2).dp)
            .background(MaterialTheme.colorScheme.primary, CircleShape).padding(3.dp), MaterialTheme.colorScheme.onPrimary)
    }
}

@Composable
private fun MonthRow(model: Model, row: Row.Months, onOpen: (Month) -> Unit) = BoxWithConstraints {
    val device = model.home.link.collectAsStateWithLifecycle().value?.device
    val context = LocalContext.current
    val name = DateTimeFormatter.ofPattern("LLLL", locale())
    val columns = maxOf(3, (maxWidth.value / 136).roundToInt())
    val cell = (maxWidth - 16.dp) / columns
    Row(Modifier.padding(horizontal = 8.dp)) {
        row.months.forEach { m ->
            Column(Modifier.width(cell).clip(RoundedCornerShape(14.dp)).clickable { onOpen(m) }.padding(4.dp)) {
                val request = remember(m.cover.id, m.cover.version, device) { thumbnail(context, device, m.cover) }
                Picture(request, null, Modifier.fillMaxWidth().aspectRatio(1f).clip(RoundedCornerShape(12.dp)).background(MaterialTheme.colorScheme.surfaceContainerHigh),
                    ContentScale.Crop, remember(request) { request.newBuilder().networkCachePolicy(CachePolicy.DISABLED).build() })
                Text(m.day?.let { LocalDate.ofEpochDay(it).format(name) } ?: stringResource(R.string.no_date), Modifier.padding(4.dp, 4.dp, 4.dp, 0.dp),
                    style = MaterialTheme.typography.labelLarge, maxLines = 1, overflow = TextOverflow.Ellipsis)
                Text(pluralStringResource(R.plurals.items, m.count, m.count), Modifier.padding(4.dp, 0.dp, 4.dp, 6.dp),
                    MaterialTheme.colorScheme.onSurfaceVariant, style = MaterialTheme.typography.labelSmall)
            }
        }
    }
}

fun duration(seconds: Long) = if (seconds >= 3600) "%d:%02d:%02d".format(seconds / 3600, seconds / 60 % 60, seconds % 60)
    else "%d:%02d".format(seconds / 60, seconds % 60)

/** A handle on the right edge; while it is dragged it shows the month it would stop at. */
@Composable
private fun FastScroll(state: LazyListState, rows: List<Row>, modifier: Modifier) = BoxWithConstraints(modifier.fillMaxHeight()) {
    val scope = rememberCoroutineScope()
    val density = LocalDensity.current
    val height = with(density) { (maxHeight - 56.dp).toPx() }
    var dragged by remember { mutableStateOf<Float?>(null) }
    val at by remember(rows) {
        derivedStateOf { dragged ?: (state.firstVisibleItemIndex.toFloat() / maxOf(1, rows.size - state.layoutInfo.visibleItemsInfo.size)).coerceIn(0f, 1f) }
    }
    val month = DateTimeFormatter.ofPattern("LLLL yyyy", locale())
    val label = stringResource(R.string.fast_scroll)
    if (dragged != null) {
        Text(rows[(at * (rows.size - 1)).roundToInt()].day?.let { LocalDate.ofEpochDay(it).format(month) } ?: stringResource(R.string.no_date),
            Modifier.align(Alignment.TopEnd).offset { IntOffset(-with(density) { 48.dp.roundToPx() }, (at * height).roundToInt()) }
                .background(MaterialTheme.colorScheme.primary, RoundedCornerShape(20.dp)).padding(16.dp, 8.dp),
            MaterialTheme.colorScheme.onPrimary)
    }
    Box(Modifier.align(Alignment.TopEnd).offset { IntOffset(0, (at * height).roundToInt()) }.size(32.dp, 56.dp)
        .semantics { contentDescription = label }
        .pointerInput(rows, height) {
            detectVerticalDragGestures({ dragged = at }, { dragged = null }, { dragged = null }) { change, by ->
                change.consume()
                val to = ((dragged ?: at) + by / height).coerceIn(0f, 1f)
                dragged = to
                scope.launch { state.scrollToItem((to * (rows.size - 1)).roundToInt()) }
            }
        }, Alignment.Center) {
        Box(Modifier.width(if (dragged != null) 8.dp else 5.dp).fillMaxHeight(0.8f).clip(CircleShape)
            .background(if (dragged != null) MaterialTheme.colorScheme.primary else MaterialTheme.colorScheme.outline))
    }
}

/** Not on its way yet. */
val Local.free get() = state != State.WAITING && state != State.SAFE

val Local.title get() = when (state) {
    null -> R.string.state_unsure
    State.MISSING, State.SKIPPED -> R.string.not_backed_up
    else -> state!!.title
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
        Action(R.drawable.ic_trash, R.string.gone, enabled = mine.isNotEmpty()) { ask = true }
        if (ask) GoneDialog(model, mine, { ask = false }) { ask = false; done() }
        return
    }
    val local = items.mapNotNull { it.local }
    if (model.home.link.collectAsStateWithLifecycle().value == null) {
        val context = LocalContext.current
        Action(R.drawable.ic_share, R.string.share) { model.shareLocal(local) { context.startActivity(it) } }
        MakeOf(model, items, done)
        return
    }
    // What is only in the phone can be sent, everything else is work for the device.
    if (local.isNotEmpty()) {
        Action(R.drawable.ic_backup, R.string.back_up, enabled = local.any { it.free }) {
            model.send(local.filter { it.free }.map { it.file })
            model.say(R.string.added_to_backup)
            done()
        }
        return
    }
    val star = items.any { !it.favorite }
    Action(if (star) R.drawable.ic_star else R.drawable.ic_star_full, if (star) R.string.favorite else R.string.unfavorite) {
        model.change { favorite(items.filter { it.favorite != star }.map { it.id }, star) }; done()
    }
    Action(R.drawable.ic_add, R.string.add_to_album) { albums = true }
    if (shelf is Shelf.InAlbum) Action(R.drawable.ic_close, R.string.remove_from_album) { model.change { removeFromAlbum(shelf.id, ids) }; done() }
    Action(R.drawable.ic_trash, R.string.to_trash, enabled = mine.isNotEmpty()) { ask = true }
    MoreEdits(model, shelf, items, done)
    if (albums) AlbumPicker(model, ids, { albums = false }, { albums = false; done() })
    if (ask) TrashDialog(mine.size, ids.size - mine.size, { ask = false }) { model.change(R.string.trashed) { trash(mine) }; ask = false; done() }
}

/** The last question before items in the trash of the device are deleted for good. */
@Composable
fun GoneDialog(model: Model, ids: List<Long>, onDismiss: () -> Unit, onDone: () -> Unit) {
    val look by read(model, ids) { it.catalog.lastLook(ids) }
    val what = look ?: return
    if (what.ids.isEmpty()) return LaunchedEffect(Unit) { onDismiss() }
    AlertDialog(onDismiss, title = { Text(pluralStringResource(R.plurals.gone_title, what.ids.size, what.ids.size)) }, text = {
        Column(Modifier.verticalScroll(rememberScrollState()), Arrangement.spacedBy(10.dp)) {
            Text(stringResource(R.string.gone_text, Formatter.formatShortFileSize(LocalContext.current, what.size)))
            @Composable
            fun names(all: List<String>) = all.take(5).joinToString() + if (all.size > 5) "…" else ""
            if (what.replaced.isNotEmpty()) Text(stringResource(R.string.gone_replaced, names(what.replaced)))
            if (what.last.isNotEmpty()) Text(stringResource(R.string.gone_last, names(what.last)), color = MaterialTheme.colorScheme.error)
        }
    }, confirmButton = { TextButton({ model.deleteForGood(what.ids); onDone() }) { Text(stringResource(R.string.gone), color = MaterialTheme.colorScheme.error) } },
        dismissButton = { TextButton(onDismiss) { Text(stringResource(R.string.cancel)) } })
}

@Composable
fun TrashDialog(count: Int, foreign: Int, onDismiss: () -> Unit, warning: String? = null, more: @Composable () -> Unit = {}, onTrash: () -> Unit) = AlertDialog(onDismiss,
    title = { Text(pluralStringResource(R.plurals.trash_title, count, count)) },
    text = {
        Column(verticalArrangement = Arrangement.spacedBy(10.dp)) {
            Text(stringResource(R.string.trash_text) + (if (foreign > 0) "\n\n" + stringResource(R.string.trash_foreign) else "") + warning?.let { "\n\n" + it }.orEmpty())
            more()
        }
    },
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
                ListItem({ Text(stringResource(R.string.new_album)) }, Modifier.clickable { naming = true },
                    leadingContent = { Icon(painterResource(R.drawable.ic_add), null) })
            }
            items(albums.orEmpty()) { a ->
                ListItem({ Text(a.name) }, Modifier.clickable { model.change(R.string.added) { addToAlbum(a.id, ids) }; onDone() },
                    leadingContent = { Icon(painterResource(R.drawable.ic_albums), null) }, trailingContent = { Text("${a.count}") })
            }
        }
    }
    if (naming) NameDialog(R.string.new_album, "", { naming = false }) { model.change(R.string.added) { createAlbum(it, ids) }; onDone() }
}

@Composable
fun NameDialog(title: Int, old: String, onDismiss: () -> Unit, suggested: String = old, label: Int = R.string.album_name, onDone: (String) -> Unit) {
    var name by remember { mutableStateOf(suggested) }
    val ok = name.isNotBlank() && name.trim() != old
    AlertDialog(onDismiss, title = { Text(stringResource(title)) },
        text = { OutlinedTextField(name, { name = it }, Modifier.fillMaxWidth(), label = { Text(stringResource(label)) }, singleLine = true) },
        confirmButton = { TextButton({ onDone(name.trim()) }, enabled = ok) { Text(stringResource(R.string.save)) } },
        dismissButton = { TextButton(onDismiss) { Text(stringResource(R.string.cancel)) } })
}
