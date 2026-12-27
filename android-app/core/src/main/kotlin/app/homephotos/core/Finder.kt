package app.homephotos.core

import kotlin.math.abs
import kotlin.math.atan2
import kotlin.math.cos
import kotlin.math.exp
import kotlin.math.floor
import kotlin.math.hypot
import kotlin.math.max
import kotlin.math.min
import kotlin.math.roundToInt
import kotlin.math.sin

/** A color from 0 to 1. */
data class Rgb(val r: Float, val g: Float, val b: Float) {
    val light get() = .299f * r + .587f * g + .114f * b
}

/** Points of a face, x and y after each other, in shares of the photo. Which one is what is given by the model. */
class Mesh(val v: FloatArray) {
    fun x(n: Int) = v[2 * n]
    fun y(n: Int) = v[2 * n + 1]
}

/**
 * A face found in a photo: the [mesh], its middle and its [size], the longer side in shares of the photo's width. [skin] is its usual color and
 * [lips] how light the lips are. Without [eyes] these are covered, mostly by sunglasses. In a [gray] photo there are no colors to work with.
 */
class Portrait(val mesh: Mesh, val x: Float, val y: Float, val size: Float, val skin: Rgb, val lips: Float, val eyes: Boolean, val gray: Boolean) {
    /** The same face in a part of the photo, which is given in shares of the photo. */
    fun within(left: Float, top: Float, width: Float, height: Float) =
        Portrait(Mesh(FloatArray(mesh.v.size) { if (it % 2 == 0) (mesh.v[it] - left) / width else (mesh.v[it] - top) / height }), (x - left) / width, (y - top) / height, size / width, skin, lips, eyes, gray)
}

const val MESH = 478

/** The photo and its halves, so that even a small picture of it is made of all its points. */
private class Pyramid(photo: Small) {
    val width = photo.width
    val height = photo.height
    private val all = generateSequence(photo) { p -> if (min(p.width, p.height) < 64) null else half(p) }.toList()

    private fun half(p: Small): Small {
        val w = p.width / 2
        val h = p.height / 2
        return Small(IntArray(w * h) {
            val at = it / w * 2 * p.width + it % w * 2
            val (a, b, c, d) = p.pixels.let { v -> listOf(v[at], v[at + 1], v[at + p.width], v[at + p.width + 1]) }
            fun one(shift: Int) = ((a shr shift and 255) + (b shr shift and 255) + (c shr shift and 255) + (d shr shift and 255) + 2) / 4 shl shift
            (0xff shl 24) or one(16) or one(8) or one(0)
        }, w, h)
    }

    /**
     * A square [side] points wide, around [cx], [cy] and [size] points of the photo wide, turned by [angle]. Points outside of [only] (left, top,
     * right, bottom) are black. The colors are from [from] to 1.
     */
    fun square(cx: Float, cy: Float, size: Float, angle: Float, side: Int, from: Float, only: FloatArray? = null): FloatArray {
        val out = FloatArray(3 * side * side)
        var level = 0
        while (level < all.lastIndex && size / side / (1 shl level) > 1.5f) level++
        val p = all[level]
        val kx = p.width / width.toFloat()
        val ky = p.height / height.toFloat()
        val c = cos(angle) * size / side
        val s = sin(angle) * size / side
        val k = (1 - from) / 255
        for (j in 0 until side) for (i in 0 until side) {
            val u = i + .5f - side / 2f
            val v = j + .5f - side / 2f
            val x = cx + u * c - v * s
            val y = cy + u * s + v * c
            val at = 3 * (j * side + i)
            if (only != null && (x < only[0] || y < only[1] || x > only[2] || y > only[3])) {
                out.fill(from, at, at + 3)
                continue
            }
            val px = (x * kx - .5f).coerceIn(0f, p.width - 1f)
            val py = (y * ky - .5f).coerceIn(0f, p.height - 1f)
            val x0 = px.toInt()
            val y0 = py.toInt()
            val x1 = min(p.width - 1, x0 + 1)
            val y1 = min(p.height - 1, y0 + 1)
            val fx = px - x0
            val fy = py - y0
            val a = p.pixels[y0 * p.width + x0]
            val b = p.pixels[y0 * p.width + x1]
            val d = p.pixels[y1 * p.width + x0]
            val e = p.pixels[y1 * p.width + x1]
            for (n in 0..2) {
                val shift = 16 - 8 * n
                val up = (a shr shift and 255) * (1 - fx) + (b shr shift and 255) * fx
                val down = (d shr shift and 255) * (1 - fx) + (e shr shift and 255) * fx
                out[at + n] = from + (up + (down - up) * fy) * k
            }
        }
        return out
    }
}

/**
 * Finds faces and their points with the two networks of MediaPipe Face Landmarker, [detector] and [points]. The first one sees only faces that
 * take about a tenth of the picture, so parts of the photo are searched as well, and every find has to come out the same from a second look.
 */
class Finder(detector: ByteArray, points: ByteArray) {
    private val detector = Net(detector)
    private val points = Net(points)

    /** Where a face might be, in points of the photo. */
    private class Hint(val x: Float, val y: Float, val w: Float, val h: Float, val eyes: FloatArray, val sure: Float) {
        fun over(o: Hint): Float {
            val a = min(x + w / 2, o.x + o.w / 2) - max(x - w / 2, o.x - o.w / 2)
            val b = min(y + h / 2, o.y + o.h / 2) - max(y - h / 2, o.y - o.h / 2)
            return if (a <= 0 || b <= 0) 0f else a * b / (w * h + o.w * o.h - a * b)
        }
    }

    /** The points of a face in points of the photo, their middle and longer side. */
    private class Found(val v: FloatArray) {
        val x: Float
        val y: Float
        val size: Float

        init {
            var left = Float.MAX_VALUE
            var right = -Float.MAX_VALUE
            var top = Float.MAX_VALUE
            var bottom = -Float.MAX_VALUE
            for (i in v.indices step 2) {
                left = min(left, v[i]); right = max(right, v[i])
                top = min(top, v[i + 1]); bottom = max(bottom, v[i + 1])
            }
            x = (left + right) / 2
            y = (top + bottom) / 2
            size = max(right - left, bottom - top)
        }

        fun far(o: Found) = hypot(x - o.x, y - o.y)
        fun same(o: Found) = far(o) < .45f * max(size, o.size)
        fun differs(o: Found): Float {
            var sum = 0f
            for (i in v.indices step 2) sum += hypot(v[i] - o.v[i], v[i + 1] - o.v[i + 1])
            return sum / (v.size / 2) / size
        }
    }

    private fun hints(p: Pyramid, x: Float, y: Float, w: Float, h: Float): List<Hint> {
        val size = max(w, h)
        val cx = x + w / 2
        val cy = y + h / 2
        val side = detector.side
        val (boxes, sure) = detector.run(p.square(cx, cy, size, 0f, side, -1f, floatArrayOf(max(0f, x), max(0f, y), min(p.width.toFloat(), x + w), min(p.height.toFloat(), y + h))))
        val all = mutableListOf<Hint>()
        fun px(v: Float) = cx + (v - .5f) * size
        fun py(v: Float) = cy + (v - .5f) * size
        var n = 0
        // two squares for each of 16 x 16 places, then six for each of 8 x 8
        for ((cells, each) in listOf(side / 8 to 2, side / 16 to 6)) for (row in 0 until cells) for (col in 0 until cells) repeat(each) {
            val k = 1 / (1 + exp(-sure[n].coerceIn(-100f, 100f)))
            if (k >= .5f) {
                val ax = (col + .5f) / cells
                val ay = (row + .5f) / cells
                val at = 16 * n
                fun one(i: Int, a: Float) = boxes[at + i] / side + a
                all += Hint(px(one(0, ax)), py(one(1, ay)), boxes[at + 2] / side * size, boxes[at + 3] / side * size,
                    floatArrayOf(px(one(4, ax)), py(one(5, ay)), px(one(6, ax)), py(one(7, ay))), k)
            }
            n++
        }
        // those that lie over each other are one face
        val out = mutableListOf<Hint>()
        val left = all.sortedByDescending { it.sure }.toMutableList()
        while (left.isNotEmpty() && out.size < 8) {
            val best = left[0]
            val (one, rest) = left.partition { it === best || it.over(best) > .3f }
            val sum = one.map { it.sure }.sum()
            fun mean(what: (Hint) -> Float) = one.sumOf { (what(it) * it.sure).toDouble() }.toFloat() / sum
            out += Hint(mean { it.x }, mean { it.y }, mean { it.w }, mean { it.h }, FloatArray(4) { i -> mean { it.eyes[i] } }, best.sure)
            left.clear()
            left += rest
        }
        return out
    }

    /** All faces in a part of the photo. */
    private fun look(p: Pyramid, x: Float, y: Float, w: Float, h: Float): List<Found> = hints(p, x, y, w, h).mapNotNull { t ->
        val angle = atan2(t.eyes[3] - t.eyes[1], t.eyes[2] - t.eyes[0])
        val size = 1.5f * max(t.w, t.h)
        val side = points.side
        val (v, sure) = points.run(p.square(t.x, t.y, size, angle, side, 0f))
        if (sure[0] < 0) return@mapNotNull null
        val c = cos(angle) * size
        val s = sin(angle) * size
        Found(FloatArray(2 * MESH) { i ->
            val a = v[i / 2 * 3] / side - .5f
            val b = v[i / 2 * 3 + 1] / side - .5f
            if (i % 2 == 0) t.x + a * c - b * s else t.y + a * s + b * c
        })
    }

    /** The faces of the [photo] from left to right, null when [stop] says so. */
    fun find(photo: Small, stop: () -> Boolean = { false }): List<Portrait>? {
        val p = Pyramid(photo)
        val w = photo.width.toFloat()
        val h = photo.height.toFloat()
        val found = mutableListOf<Found>()
        fun near(f: Found, k: Float) = (f.size * k).let { s -> look(p, f.x - s / 2, f.y - s / 2, s, s) }.filter { it.same(f) && it.size > .5f * f.size }.minByOrNull { it.far(f) }
        for ((n, share) in listOf(1 to 1f, 2 to .6f, 4 to .32f)) for (j in 0 until n) for (i in 0 until n) {
            if (stop()) return null
            val pw = w * share
            val ph = h * share
            for (f in look(p, if (n > 1) i * (w - pw) / (n - 1) else 0f, if (n > 1) j * (h - ph) / (n - 1) else 0f, pw, ph)) {
                if (f.size < LEAST || found.any { it.same(f) }) continue
                // of an ear or a pattern every look makes something else, of a face nearly the same
                val best = near(f, 1.9f) ?: continue
                val twin = near(best, 1.6f) ?: continue
                if (best.differs(twin) < .035f && found.none { it.same(best) }) found += best
            }
        }
        return found.sortedByDescending { it.size }.take(16).sortedBy { it.x }.map { face(photo, it) }
    }

    private fun face(photo: Small, f: Found): Portrait {
        val mesh = Mesh(FloatArray(f.v.size) { f.v[it] / if (it % 2 == 0) photo.width else photo.height })
        val wide = wide { n -> f.v[2 * n] to f.v[2 * n + 1] }
        /** The mean color around a point, [r] is in widths of the face. */
        fun at(x: Float, y: Float, r: Float): Rgb {
            val d = max(1f, r * wide)
            val sum = LongArray(4)
            for (py in max(0, (y - d).roundToInt())..min(photo.height - 1, floor(y + d).toInt())) for (px in max(0, (x - d).roundToInt())..min(photo.width - 1, floor(x + d).toInt())) {
                val c = photo.pixels[py * photo.width + px]
                sum[0] += (c shr 16 and 255).toLong(); sum[1] += (c shr 8 and 255).toLong(); sum[2] += (c and 255).toLong(); sum[3]++
            }
            val k = 1f / (255f * max(1L, sum[3]))
            return Rgb(sum[0] * k, sum[1] * k, sum[2] * k)
        }
        fun at(n: Int, r: Float) = at(f.v[2 * n], f.v[2 * n + 1], r)
        fun mean(all: List<Rgb>) = Rgb(all.map { it.r }.average().toFloat(), all.map { it.g }.average().toFloat(), all.map { it.b }.average().toFloat())
        val (light, dark) = listOf(at(50, .05f), at(280, .05f)).sortedByDescending { it.light }
        val skin = if (dark.light > .72f * light.light) mean(listOf(light, dark)) else light
        val lids = listOf(listOf(230, 27, 23), listOf(450, 257, 253)).map { side -> mean(side.map { at(it, .02f) }) }
        val shade = lids.map { it.light / max(.02f, skin.light) }.average()
        val tone = lids.map { (it.r / max(.01f, it.g) - 1) / max(.05f, skin.r / max(.01f, skin.g) - 1) }.average()
        val lips = listOf(17 to 14, 0 to 13, 84 to 87, 314 to 317).map { (a, b) -> at((f.v[2 * a] + f.v[2 * b]) / 2, (f.v[2 * a + 1] + f.v[2 * b + 1]) / 2, .012f).light }.average().toFloat()
        val spread = max(abs(skin.r - skin.g), max(abs(skin.g - skin.b), abs(skin.r - skin.b)))
        return Portrait(mesh, f.x / photo.width, f.y / photo.height, f.size / photo.width, skin, lips, eyes = shade >= .65 || tone >= .9, gray = spread < .02f)
    }

    private companion object {
        /** Points of the photo; in a smaller face there is nothing to work on. */
        const val LEAST = 48f
    }
}

/** How wide a face is. One that looks aside is narrow, so its height counts as well. */
fun wide(at: (Int) -> Pair<Float, Float>): Float {
    fun far(a: Int, b: Int) = at(a).let { (x, y) -> at(b).let { (u, v) -> hypot(x - u, y - v) } }
    return max(far(234, 454), .72f * far(10, 152))
}
