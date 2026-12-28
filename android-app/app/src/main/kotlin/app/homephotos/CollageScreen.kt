package app.homephotos

import android.app.Application
import android.content.ContentValues
import android.graphics.Bitmap
import android.graphics.Canvas
import android.graphics.Paint
import android.graphics.Rect
import android.graphics.RectF
import android.net.Uri
import android.provider.MediaStore
import android.provider.MediaStore.MediaColumns
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.horizontalScroll
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.BoxWithConstraints
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.navigationBarsPadding
import androidx.compose.foundation.layout.offset
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.wrapContentSize
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.Button
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.FilterChip
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.draw.clipToBounds
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.toArgb
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.unit.dp
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import app.homephotos.core.Collage
import app.homephotos.core.Device
import app.homephotos.core.Item
import coil3.SingletonImageLoader
import coil3.request.CachePolicy
import coil3.request.ErrorResult
import coil3.request.SuccessResult
import coil3.request.allowHardware
import coil3.size.Scale
import coil3.toBitmap
import java.io.IOException
import java.io.OutputStream
import java.time.LocalDateTime
import java.time.format.DateTimeFormatter
import kotlin.math.roundToInt

/** Width to height of the sheet. */
enum class Sheet(val title: Int, val ratio: Float) {
    SQUARE(R.string.sheet_square, 1f), PORTRAIT(R.string.sheet_portrait, 4f / 5), LANDSCAPE(R.string.sheet_landscape, 3f / 2), STORY(R.string.sheet_story, 9f / 16)
}

enum class Frame(val title: Int, val color: Color, val width: Float) {
    WHITE(R.string.frame_white, Color.White, 0.012f), BLACK(R.string.frame_black, Color.Black, 0.012f), NONE(R.string.frame_none, Color.Black, 0f)
}

/** Everything needed to draw a collage, the same way on the screen and into the file. [middles] say where in the photos the faces are. */
class CollagePlan(val photos: List<Item>, val places: List<app.homephotos.core.Box>, val sheet: Sheet, val frame: Frame, val middles: Map<Long, Pair<Float, Float>>) {
    /** Where the photo goes on a sheet of this size, with the frame around it. */
    fun place(i: Int, width: Float, height: Float): RectF {
        val gap = frame.width * minOf(width, height)
        val b = places[i]
        val left = gap + b.x * (width - gap)
        val top = gap + b.y * (height - gap)
        return RectF(left, top, left + b.width * (width - gap) - gap, top + b.height * (height - gap) - gap)
    }

    fun crop(i: Int, ratio: Float, place: RectF): app.homephotos.core.Box {
        val (x, y) = middles[photos[i].id] ?: MIDDLE
        return Collage.crop(ratio, place.width() / place.height(), x, y)
    }
}

/** What matters is more often above the middle of a photo than below it. */
val MIDDLE = 0.5f to 0.45f

private const val LONGER_SIDE = 2560

/** Draws the collage from the device's previews, one after another. Fails when any of them cannot be had. */
suspend fun draw(context: Application, device: Device?, plan: CollagePlan): Bitmap {
    val r = plan.sheet.ratio
    val width = if (r >= 1) LONGER_SIDE else (LONGER_SIDE * r).roundToInt()
    val height = if (r >= 1) (LONGER_SIDE / r).roundToInt() else LONGER_SIDE
    val out = Bitmap.createBitmap(width, height, Bitmap.Config.ARGB_8888)
    val canvas = Canvas(out).apply { drawColor(plan.frame.color.toArgb()) }
    val paint = Paint(Paint.FILTER_BITMAP_FLAG or Paint.ANTI_ALIAS_FLAG)
    plan.photos.forEachIndexed { i, photo ->
        val place = plan.place(i, width.toFloat(), height.toFloat())
        val picture = picture(context, device, photo, place.width().roundToInt(), place.height().roundToInt())
        canvas.drawBitmap(picture, picture.part(plan.crop(i, picture.width.toFloat() / picture.height, place)), place, paint)
    }
    return out
}

/** The device's preview large enough to fill a place of this size. */
suspend fun picture(context: Application, device: Device?, photo: Item, width: Int, height: Int): Bitmap {
    // the picture in the memory was made for the screen, this one may have to be larger and in a different kind of memory
    val request = preview(context, device, photo).newBuilder().memoryCachePolicy(CachePolicy.DISABLED).allowHardware(false)
        .size(width, height).scale(Scale.FILL).build()
    return when (val result = SingletonImageLoader.get(context).execute(request)) {
        is SuccessResult -> result.image.toBitmap()
        is ErrorResult -> throw IOException(result.throwable)
    }
}

fun Bitmap.part(b: app.homephotos.core.Box): Rect {
    fun at(part: Float, whole: Int) = (part * whole).roundToInt()
    return Rect(at(b.x, width), at(b.y, height), at(b.x + b.width, width), at(b.y + b.height, height))
}

/** Name of a file made here just now. */
fun madeName(what: String, type: String) = "${what}_${LocalDateTime.now().format(DateTimeFormatter.ofPattern("yyyyMMdd_HHmmss"))}.$type"

/** Adds a new picture or video to the phone's gallery and tells where it is. This is the only thing the app ever writes there. */
fun saveToGallery(context: Application, name: String, type: String, write: (OutputStream) -> Unit): Uri {
    val video = type.startsWith("video/")
    val place = MediaStore.VOLUME_EXTERNAL_PRIMARY
    val collection = if (video) MediaStore.Video.Media.getContentUri(place) else MediaStore.Images.Media.getContentUri(place)
    val values = ContentValues().apply {
        put(MediaColumns.DISPLAY_NAME, name)
        put(MediaColumns.MIME_TYPE, type)
        put(MediaColumns.RELATIVE_PATH, (if (video) "Movies/" else "Pictures/") + context.getString(R.string.app_name))
        put(MediaColumns.IS_PENDING, 1)     // others do not see it until it is whole
    }
    val uri = context.contentResolver.insert(collection, values) ?: throw IOException("No gallery")
    try {
        (context.contentResolver.openOutputStream(uri) ?: throw IOException("No file")).use(write)
        context.contentResolver.update(uri, ContentValues().apply { put(MediaColumns.IS_PENDING, 0) }, null, null)
        return uri
    } catch (e: Exception) {
        context.contentResolver.delete(uri, null, null)     // the unfinished file made here a moment ago
        throw e
    }
}

@Composable
fun CollageScreen(model: Model, page: Page.Making) = Column(Modifier.fillMaxSize()) {
    val context = LocalContext.current
    val device = model.home.link.collectAsStateWithLifecycle().value?.device
    var order by rememberSaveable { mutableStateOf(page.items.indices.toList()) }
    var sheet by rememberSaveable { mutableStateOf(Sheet.SQUARE) }
    var frame by rememberSaveable { mutableStateOf(Frame.WHITE) }
    var layout by rememberSaveable { mutableIntStateOf(0) }
    var held by remember { mutableStateOf<Int?>(null) }
    val working by model.drawing.collectAsStateWithLifecycle()
    val middles by read(model, page) { l -> page.items.mapNotNull { i -> l.faces.middle(i.id)?.let { i.id to it } }.toMap() }
    val photos = order.map { page.items[it] }
    val layouts = remember(order, sheet) { Collage.layouts(photos.map { it.ratio }, sheet.ratio) }
    val plan = CollagePlan(photos, layouts[layout % layouts.size], sheet, frame, middles.orEmpty())

    Header(stringResource(R.string.collage), model::back)
    BoxWithConstraints(Modifier.fillMaxWidth().weight(1f).padding(16.dp), Alignment.Center) {
        val width = minOf(maxWidth, maxHeight * sheet.ratio)
        val height = width / sheet.ratio
        Box(Modifier.size(width, height).background(frame.color)) {
            photos.forEachIndexed { i, photo ->
                val place = plan.place(i, width.value, height.value)
                val part = plan.crop(i, photo.ratio, place)
                val w = place.width() / part.width
                val h = place.height() / part.height
                val name = stringResource(R.string.collage_photo, i + 1)
                Box(Modifier.offset(place.left.dp, place.top.dp).size(place.width().dp, place.height().dp).clipToBounds()
                    .clickable {
                        val first = held
                        held = if (first == null) i else null
                        if (first != null) order = order.toMutableList().also { it[first] = order[i]; it[i] = order[first] }
                    }.semantics { contentDescription = name }) {
                    Picture(remember(photo.id, photo.version, device) { preview(context, device, photo) }, null,
                        Modifier.wrapContentSize(Alignment.TopStart, unbounded = true).offset((-part.x * w).dp, (-part.y * h).dp).size(w.dp, h.dp), ContentScale.FillBounds)
                    if (held == i) Box(Modifier.fillMaxSize().border(4.dp, MaterialTheme.colorScheme.primary))
                }
            }
        }
    }
    Text(stringResource(if (held == null) R.string.collage_swap else R.string.collage_swap_with), Modifier.padding(16.dp, 0.dp),
        MaterialTheme.colorScheme.onSurfaceVariant, style = MaterialTheme.typography.bodySmall)
    Row(Modifier.horizontalScroll(rememberScrollState()).padding(16.dp, 8.dp), Arrangement.spacedBy(8.dp)) {
        layouts.forEachIndexed { n, places ->
            val on = n == layout % layouts.size
            val name = stringResource(R.string.collage_layout, n + 1)
            Box(Modifier.size(56.dp).clip(RoundedCornerShape(8.dp)).background(MaterialTheme.colorScheme.surfaceContainerHigh).clickable { layout = n; held = null }
                .semantics { contentDescription = name }, Alignment.Center) {
                val high = if (sheet.ratio > 1) 40 / sheet.ratio else 40f
                val wide = high * sheet.ratio
                Box(Modifier.size(wide.dp, high.dp)) {
                    places.forEach { b ->
                        Box(Modifier.offset((b.x * wide).dp, (b.y * high).dp).size((b.width * wide).dp, (b.height * high).dp).padding(1.dp)
                            .background(if (on) MaterialTheme.colorScheme.primary else MaterialTheme.colorScheme.outline))
                    }
                }
            }
        }
    }
    Row(Modifier.horizontalScroll(rememberScrollState()).padding(horizontal = 16.dp), Arrangement.spacedBy(8.dp)) {
        Sheet.entries.forEach { s -> FilterChip(s == sheet, { sheet = s; layout = 0; held = null }, { Text(stringResource(s.title)) }) }
    }
    Row(Modifier.horizontalScroll(rememberScrollState()).padding(horizontal = 16.dp), Arrangement.spacedBy(8.dp)) {
        Frame.entries.forEach { f -> FilterChip(f == frame, { frame = f }, { Text(stringResource(f.title)) }) }
    }
    Row(Modifier.fillMaxWidth().padding(16.dp, 8.dp).navigationBarsPadding(), Arrangement.spacedBy(8.dp), Alignment.CenterVertically) {
        OutlinedButton({ model.shareCollage(plan) { context.startActivity(it) } }, Modifier.weight(1f), enabled = !working) { Text(stringResource(R.string.share)) }
        Button({ model.saveCollage(plan) }, Modifier.weight(1f), enabled = !working) { Text(stringResource(R.string.collage_save)) }
        if (working) CircularProgressIndicator(Modifier.size(28.dp))
    }
}
