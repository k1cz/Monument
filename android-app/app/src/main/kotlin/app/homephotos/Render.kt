package app.homephotos

import android.graphics.Bitmap
import android.graphics.BitmapShader
import android.graphics.Canvas
import android.graphics.ColorSpace
import android.graphics.ImageDecoder
import android.graphics.Matrix
import android.graphics.Paint
import android.graphics.Shader
import android.media.ExifInterface
import androidx.core.graphics.scale
import app.homephotos.core.Behind
import app.homephotos.core.Cut
import app.homephotos.core.Layers
import app.homephotos.core.Leveled
import app.homephotos.core.Small
import app.homephotos.core.Spot
import app.homephotos.core.Toner
import app.homephotos.core.Tune
import app.homephotos.core.compose
import app.homephotos.core.layers
import java.io.File
import java.io.IOException
import java.time.LocalDateTime
import java.time.ZoneOffset
import java.time.format.DateTimeFormatter
import java.util.stream.IntStream
import kotlin.math.abs
import kotlin.math.roundToInt
import kotlin.math.sqrt

/** All that is changed on a photo. Without [cut] it is the largest one that fits, [shape] is its width to height when it is to stay the same. */
data class Retouch(val tune: Tune = Tune(), val angle: Float = 0f, val shape: Shape = Shape.FREE, val cut: Cut? = null, val behind: Behind = Behind.NOTHING, val blur: Int = 45,
                   val color: Int = 0xffffffff.toInt(), /** The sliders before they were set by the photo. */ val before: Tune? = null)

enum class Shape(val ratio: Float?, val title: String?) {
    FREE(null, null), ORIGINAL(null, null), SQUARE(1f, "1:1"), WIDE(4f / 3, "4:3"), PHOTO(3f / 2, "3:2"), FILM(16f / 9, "16:9"), TALL(3f / 4, "3:4"), PORTRAIT(2f / 3, "2:3"), STORY(9f / 16, "9:16");

    fun of(photo: Float) = if (this == ORIGINAL) photo else ratio
}

/** The mask of the foreground and the blurred layers, all of the whole photo as the device shows it. */
class Backdrop(val mask: Bitmap, val front: Bitmap, val back: Bitmap, val wide: Bitmap?, val photo: Bitmap?)

private fun Small.bitmap() = Bitmap.createBitmap(pixels, width, height, Bitmap.Config.ARGB_8888)
private fun Bitmap.small() = Small(IntArray(width * height).also { getPixels(it, 0, width, 0, 0, width, height) }, width, height)

/** [size] is the longer side of the blurred layers. */
fun backdrop(photo: Bitmap, mask: Bitmap, blur: Int?, other: Bitmap?, size: Int): Backdrop {
    val k = minOf(1f, size / maxOf(photo.width, photo.height).toFloat())
    val w = maxOf(1, (photo.width * k).roundToInt())
    val h = maxOf(1, (photo.height * k).roundToInt())
    val m = mask.scale(w, h).small().pixels.also { for (i in it.indices) it[i] = it[i] and 255 }
    val l: Layers = layers(photo.scale(w, h).small(), m, blur)
    return Backdrop(mask, l.foreground.bitmap(), l.background.bitmap(), l.wide?.bitmap(), other)
}

private const val BAND = 128

/**
 * Draws the changed photo, [width] x [height] points of what is in the [frame]. The same way for the screen and for the file. [photo] has to be
 * turned by [turn] degrees first. With [open] the frame may reach out of the photo, where nothing is drawn then.
 */
fun render(photo: Bitmap, turn: Int, edit: Retouch, frame: Cut, back: Backdrop?, width: Int, height: Int, open: Boolean = false): Bitmap {
    val side = turn % 180 != 0
    val ratio = if (side) photo.height.toFloat() / photo.width else photo.width.toFloat() / photo.height
    val level = Leveled(ratio, edit.angle)
    fun place(b: Bitmap, turned: Int) = Matrix().apply {
        val lying = turned % 180 != 0
        postTranslate(-b.width / 2f, -b.height / 2f)
        postRotate(turned.toFloat())
        postScale(level.width / if (lying) b.height else b.width, level.height / if (lying) b.width else b.height)
        postRotate(edit.angle)
        postTranslate(-frame.x, -frame.y)
        postScale(width / frame.width, height / frame.height)
        postTranslate(width / 2f, height / 2f)
    }

    fun fill(b: Bitmap) = Matrix().apply {
        val k = maxOf(width / b.width.toFloat(), height / b.height.toFloat())
        postTranslate(-b.width / 2f, -b.height / 2f)
        postScale(k, k)
        postTranslate(width / 2f, height / 2f)
    }

    val behind = if (back == null || edit.behind == Behind.PHOTO && back.photo == null) Behind.NOTHING else edit.behind
    val toner = Toner(edit.tune, width, height)
    val out = Bitmap.createBitmap(width, height, Bitmap.Config.ARGB_8888)
    IntStream.range(0, (height + BAND - 1) / BAND).parallel().forEach { n ->
        val top = n * BAND
        val rows = minOf(BAND, height - top)
        val band = Bitmap.createBitmap(width, rows, Bitmap.Config.ARGB_8888)
        val canvas = Canvas(band)
        fun read(b: Bitmap, m: Matrix, solid: Boolean = true): IntArray {
            band.eraseColor(0)
            m.postTranslate(0f, -top.toFloat())
            // a shader repeats the last points, so that rounding leaves no gap at the edge
            if (solid) canvas.drawPaint(Paint(Paint.FILTER_BITMAP_FLAG).apply { shader = BitmapShader(b, Shader.TileMode.CLAMP, Shader.TileMode.CLAMP).apply { setLocalMatrix(m) } })
            else canvas.drawBitmap(b, m, Paint(Paint.FILTER_BITMAP_FLAG))
            return IntArray(width * rows).also { band.getPixels(it, 0, width, 0, 0, width, rows) }
        }
        val pixels = read(photo, place(photo, turn), solid = !open)
        if (behind != Behind.NOTHING && back != null) {
            val mask = read(back.mask, place(back.mask, 0)).also { for (i in it.indices) it[i] = it[i] and 255 }
            val edges = behind != Behind.GRAY
            compose(pixels, mask, behind, if (edges) read(back.front, place(back.front, 0)) else null, if (edges) read(back.back, place(back.back, 0)) else null,
                when (behind) {
                    Behind.BLUR -> back.wide?.let { read(it, place(it, 0)) }
                    Behind.PHOTO -> read(back.photo!!, fill(back.photo))
                    else -> null
                }, edit.color)
        }
        toner.rows(pixels, top, rows)
        out.setPixels(pixels, 0, width, 0, top, width, rows)
        band.recycle()
    }
    return out
}

/** Reads a picture the way it was held, in the usual colors and not larger than [most] points. How many it has by itself goes to [points]. */
fun decode(source: ImageDecoder.Source, most: Long, points: (Long) -> Unit = {}): Bitmap = ImageDecoder.decodeBitmap(source) { d, info, _ ->
    d.allocator = ImageDecoder.ALLOCATOR_SOFTWARE
    d.setTargetColorSpace(ColorSpace.get(ColorSpace.Named.SRGB))
    val all = info.size.width.toLong() * info.size.height
    points(all)
    val k = sqrt(most.toDouble() / all)
    if (k < 1) d.setTargetSize(maxOf(1, (info.size.width * k).toInt()), maxOf(1, (info.size.height * k).toInt()))
}

private val KEPT = listOf(ExifInterface.TAG_MAKE, ExifInterface.TAG_MODEL, ExifInterface.TAG_DATETIME, ExifInterface.TAG_DATETIME_ORIGINAL, ExifInterface.TAG_DATETIME_DIGITIZED,
    ExifInterface.TAG_SUBSEC_TIME, ExifInterface.TAG_SUBSEC_TIME_ORIGINAL, ExifInterface.TAG_SUBSEC_TIME_DIGITIZED, "OffsetTime", "OffsetTimeOriginal", "OffsetTimeDigitized",
    ExifInterface.TAG_EXPOSURE_TIME, ExifInterface.TAG_F_NUMBER, "ISOSpeedRatings", ExifInterface.TAG_FOCAL_LENGTH, ExifInterface.TAG_FOCAL_LENGTH_IN_35MM_FILM,
    ExifInterface.TAG_APERTURE_VALUE, ExifInterface.TAG_SHUTTER_SPEED_VALUE, ExifInterface.TAG_EXPOSURE_BIAS_VALUE, ExifInterface.TAG_FLASH, ExifInterface.TAG_WHITE_BALANCE)
private val PLACE = listOf(ExifInterface.TAG_GPS_LATITUDE, ExifInterface.TAG_GPS_LATITUDE_REF, ExifInterface.TAG_GPS_LONGITUDE, ExifInterface.TAG_GPS_LONGITUDE_REF,
    ExifInterface.TAG_GPS_ALTITUDE, ExifInterface.TAG_GPS_ALTITUDE_REF, ExifInterface.TAG_GPS_DATESTAMP, ExifInterface.TAG_GPS_TIMESTAMP)

/** Gives the new JPEG the camera, the date and the place of the [original]. What the device knows better, the wall time and the place, goes first. */
fun dress(jpeg: File, original: File, shot: Long?, spot: Spot?) {
    val from = try {
        ExifInterface(original.path)
    } catch (_: IOException) {
        null        // nothing to take over
    }
    val to = ExifInterface(jpeg.path)
    fun take(names: List<String>) = names.forEach { n -> from?.getAttribute(n)?.let { to.setAttribute(n, it) } }
    take(KEPT)
    val at = shot?.let { LocalDateTime.ofEpochSecond(it, 0, ZoneOffset.UTC).format(DateTimeFormatter.ofPattern("yyyy:MM:dd HH:mm:ss")) }
    if (at != null && at != from?.getAttribute(ExifInterface.TAG_DATETIME_ORIGINAL)) {
        listOf(ExifInterface.TAG_DATETIME, ExifInterface.TAG_DATETIME_ORIGINAL, ExifInterface.TAG_DATETIME_DIGITIZED).forEach { to.setAttribute(it, at) }
        KEPT.filter { it.startsWith("SubSec") || it.startsWith("Offset") }.forEach { to.setAttribute(it, null) }
    }
    if (spot == null) take(PLACE) else {
        fun degrees(v: Double) = abs(v).let { a -> val m = (a - a.toInt()) * 60; "${a.toInt()}/1,${m.toInt()}/1,${((m - m.toInt()) * 60_000).roundToInt()}/1000" }
        to.setAttribute(ExifInterface.TAG_GPS_LATITUDE, degrees(spot.lat))
        to.setAttribute(ExifInterface.TAG_GPS_LATITUDE_REF, if (spot.lat < 0) "S" else "N")
        to.setAttribute(ExifInterface.TAG_GPS_LONGITUDE, degrees(spot.lon))
        to.setAttribute(ExifInterface.TAG_GPS_LONGITUDE_REF, if (spot.lon < 0) "W" else "E")
    }
    to.setAttribute(ExifInterface.TAG_ORIENTATION, "${ExifInterface.ORIENTATION_NORMAL}")
    to.saveAttributes()
}
