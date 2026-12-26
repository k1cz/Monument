package app.homephotos.core

import java.util.stream.IntStream
import kotlin.math.cos
import kotlin.math.floor
import kotlin.math.ln
import kotlin.math.max
import kotlin.math.min
import kotlin.math.pow
import kotlin.math.roundToInt
import kotlin.math.sin
import kotlin.math.sqrt

/** What to put behind the people in a photo. [CUT] leaves nothing there. */
enum class Behind { NOTHING, BLUR, GRAY, COLOR, PHOTO, CUT }

/** A small picture as ARGB, row by row. */
class Small(val pixels: IntArray, val width: Int, val height: Int)

/**
 * The colors close to the edge of the foreground, separately of the foreground and of what is behind it, and the [wide] blur of the background.
 * They are made from points that surely belong to one of the two, otherwise there would be a halo around people. Transparent where nothing is known.
 */
class Layers(val foreground: Small, val background: Small, val wide: Small?)

private val LINEAR = FloatArray(256) { (it / 255f).pow(2.2f) }
private val STORED = ByteArray(4096) { ((it / 4095f).pow(1 / 2.2f) * 255).roundToInt().toByte() }
private fun stored(v: Float) = STORED[(min(1f, max(0f, v)) * 4095).toInt()].toInt() and 255

/** Red, green, blue and weight of every point, already multiplied by the weight. */
private class Plane(val v: FloatArray, val width: Int, val height: Int) {
    fun half(): Plane {
        val w = max(1, width / 2)
        val h = max(1, height / 2)
        val out = FloatArray(4 * w * h)
        for (y in 0 until h) for (x in 0 until w) for (c in 0..3) {
            var sum = 0f
            for (dy in 0..1) for (dx in 0..1) sum += v[4 * (min(height - 1, 2 * y + dy) * width + min(width - 1, 2 * x + dx)) + c]
            out[4 * (y * w + x) + c] = sum / 4
        }
        return Plane(out, w, h)
    }
}

private fun part(photo: Small, mask: IntArray, front: Boolean): Plane {
    val out = FloatArray(4 * photo.pixels.size)
    for (i in photo.pixels.indices) {
        val m = mask[i] / 255f
        val w = smooth(.55f, .98f, if (front) m else 1 - m)
        val p = photo.pixels[i]
        out[4 * i] = LINEAR[p shr 16 and 255] * w
        out[4 * i + 1] = LINEAR[p shr 8 and 255] * w
        out[4 * i + 2] = LINEAR[p and 255] * w
        out[4 * i + 3] = w
    }
    return Plane(out, photo.width, photo.height)
}

private const val SAMPLES = 96

/** Blur by a circle, as a lens does it. With [glow] lights weigh more, so that they turn into circles. */
private fun blur(from: Plane, radius: Float, glow: Float, enough: Float): Small {
    var source = from
    repeat(max(0, floor(ln(max(1f, radius / 5)) / ln(2f)).toInt())) { source = source.half() }
    val sx = source.width.toFloat() / from.width
    val sy = source.height.toFloat() / from.height
    val dx = FloatArray(SAMPLES) { radius * sqrt((it + .5f) / SAMPLES) * cos((it + .5f) * 2.39996323f) * sx }
    val dy = FloatArray(SAMPLES) { radius * sqrt((it + .5f) / SAMPLES) * sin((it + .5f) * 2.39996323f) * sy }
    val out = IntArray(from.width * from.height)
    val v = source.v
    IntStream.range(0, from.height).parallel().forEach { y ->
        for (x in 0 until from.width) {
            var r = 0f
            var g = 0f
            var b = 0f
            var a = 0f
            val cx = (x + .5f) * sx
            val cy = (y + .5f) * sy
            for (i in 0 until SAMPLES) {
                val px = min(source.width - 1, max(0, floor(cx + dx[i]).toInt()))
                val py = min(source.height - 1, max(0, floor(cy + dy[i]).toInt()))
                val at = 4 * (py * source.width + px)
                val w = v[at + 3]
                if (w <= 0f) continue
                val k = if (glow == 0f) 1f else 1 + glow * smooth(.55f, 1f, (.3f * v[at] + .59f * v[at + 1] + .11f * v[at + 2]) / w)
                r += k * v[at]; g += k * v[at + 1]; b += k * v[at + 2]; a += k * w
            }
            if (a > enough) out[y * from.width + x] = (0xff shl 24) or (stored(r / a) shl 16) or (stored(g / a) shl 8) or stored(b / a)
        }
    }
    return Small(out, from.width, from.height)
}

/** [mask] has 255 in the foreground, for the same points as [photo]. [blur] is from 1 to 100, null when only the edges are needed. */
fun layers(photo: Small, mask: IntArray, blur: Int?): Layers {
    val front = part(photo, mask, true)
    val back = part(photo, mask, false)
    val long = max(photo.width, photo.height)
    val near = max(1f, long * .012f)
    return Layers(blur(front, near, 0f, .16f), blur(back, near, 0f, .16f),
        blur?.let { blur(back, max(1f, long * (.003f + .037f * (it / 100f).pow(1.5f))), 3f, .0001f) })
}

/**
 * Puts [behind] behind the foreground. All arrays are for the same points of the result: the photo, its mask (0 to 255) and the layers.
 * On the edge, in hair for example, a point holds some of the old background as well, and that is taken away.
 */
fun compose(pixels: IntArray, mask: IntArray, behind: Behind, foreground: IntArray?, background: IntArray?, wide: IntArray?, color: Int = 0, count: Int = pixels.size) {
    if (behind == Behind.NOTHING) return
    for (i in 0 until count) {
        val p = pixels[i]
        val m = mask[i]
        if (behind == Behind.GRAY) {
            if (m == 255) continue
            val l = (.299f * (p shr 16 and 255) + .587f * (p shr 8 and 255) + .114f * (p and 255))
            fun one(shift: Int) = (l + ((p shr shift and 255) - l) * m / 255f).roundToInt() shl shift
            pixels[i] = (p and 0xff000000.toInt()) or one(16) or one(8) or one(0)
            continue
        }
        if (m >= 254) continue
        val a = m / 255f
        val f = foreground?.get(i) ?: 0
        val b = background?.get(i) ?: 0
        val clean = m > 1 && f ushr 24 > 127 && b ushr 24 > 127
        fun front(shift: Int): Float {
            val c = (p shr shift and 255).toFloat()
            if (!clean) return c
            val g = (f shr shift and 255).toFloat()
            return min(255f, max(0f, g + a * (c - a * g - (1 - a) * (b shr shift and 255))))
        }
        if (behind == Behind.CUT) {
            pixels[i] = (((p ushr 24) * a).roundToInt() shl 24) or (front(16).roundToInt() shl 16) or (front(8).roundToInt() shl 8) or front(0).roundToInt()
            continue
        }
        val back = (if (behind == Behind.COLOR) color else wide?.get(i) ?: 0).let { if (it ushr 24 == 0) p else it }
        fun one(shift: Int) = ((back shr shift and 255) * (1 - a) + front(shift) * a).roundToInt() shl shift
        pixels[i] = (p and 0xff000000.toInt()) or one(16) or one(8) or one(0)
    }
}
