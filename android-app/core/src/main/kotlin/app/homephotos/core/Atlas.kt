package app.homephotos.core

import kotlin.math.PI
import kotlin.math.abs
import kotlin.math.atan
import kotlin.math.floor
import kotlin.math.hypot
import kotlin.math.ln
import kotlin.math.log2
import kotlin.math.pow
import kotlin.math.sinh
import kotlin.math.tan

/** Where a photo was taken. */
data class Spot(val lat: Double, val lon: Double)

data class Area(val south: Double, val west: Double, val north: Double, val east: Double) {
    operator fun contains(s: Spot) = s.lat in south..north && s.lon in west..east
}

/** The map in pixels; [unit] is the number of pixels in a point of a normal screen. */
data class Window(val width: Double, val height: Double, val unit: Double)

/** The middle of the map in the Mercator projection, with the whole world between 0 and 1, and how close it is. */
data class Sight(val x: Double, val y: Double, val zoom: Double) {
    /** Pixels from one edge of the world to the other. */
    fun size(w: Window) = 256 * w.unit * 2.0.pow(zoom)

    /** Moves the map by pixels. */
    fun moved(w: Window, dx: Double, dy: Double) = size(w).let { limited(x - dx / it, y - dy / it, zoom) }

    /** What is under the given pixel stays there. */
    fun closer(w: Window, by: Double, px: Double = w.width / 2, py: Double = w.height / 2): Sight {
        val s = size(w)
        val dx = px - w.width / 2
        val dy = py - w.height / 2
        val at = zoom + by.coerceIn(MIN - zoom, MAX - zoom)
        val new = 256 * w.unit * 2.0.pow(at)
        return limited(x + dx / s - dx / new, y + dy / s - dy / new, at)
    }

    fun area(w: Window): Area {
        val s = size(w)
        return Area(latitude(y + w.height / 2 / s), longitude(x - w.width / 2 / s), latitude(y - w.height / 2 / s), longitude(x + w.width / 2 / s))
    }

    /** Part of the way to another one, for a smooth passage. */
    fun towards(to: Sight, part: Double) = Sight(x + (to.x - x) * part, y + (to.y - y) * part, zoom + (to.zoom - zoom) * part)

    companion object {
        const val MIN = 1.0
        const val MAX = 18.0
        val HOME = Sight(across(15.5), down(49.8), 6.0)

        private fun limited(x: Double, y: Double, zoom: Double) = Sight(x.coerceIn(0.0, 1.0), y.coerceIn(0.0, 1.0), zoom.coerceIn(MIN, MAX))

        fun of(spot: Spot, zoom: Double) = Sight(across(spot.lon), down(spot.lat), zoom)

        /** Shows all the [points]; [trim] is the part of them on each side that may stay out of the picture. */
        fun fit(points: List<Point>, w: Window, trim: Double = 0.0): Sight {
            if (points.isEmpty()) return HOME
            val xs = DoubleArray(points.size) { points[it].x }.apply { sort() }
            val ys = DoubleArray(points.size) { points[it].y }.apply { sort() }
            val skip = floor(points.size * trim).toInt()
            val last = points.size - 1 - skip
            val edge = 140 * w.unit
            val space = minOf((w.width - edge).coerceAtLeast(w.unit) / maxOf(xs[last] - xs[skip], 1e-9),
                (w.height - edge).coerceAtLeast(w.unit) / maxOf(ys[last] - ys[skip], 1e-9))
            return limited((xs[skip] + xs[last]) / 2, (ys[skip] + ys[last]) / 2, log2(space / 256 / w.unit).coerceIn(1.5, 16.0))
        }
    }
}

private const val EDGE = 85.0
private fun across(lon: Double) = lon / 360 + .5
private fun down(lat: Double) = .5 - ln(tan(PI / 4 + lat.coerceIn(-EDGE, EDGE) * PI / 360)) / (2 * PI)
private fun longitude(x: Double) = (x - .5) * 360
private fun latitude(y: Double) = Math.toDegrees(atan(sinh(PI * (1 - 2 * y))))

/** A photo on the map. */
class Point(val item: Item, val spot: Spot, val place: Place?) {
    val x = across(spot.lon)
    val y = down(spot.lat)
}

/** Photos too close to each other to be shown one by one. The first of them, which is the newest, is on the top. */
class Pile(val points: List<Point>, val x: Double, val y: Double) {
    val cover get() = points[0].item
    /** Where most of them were taken. */
    val place = points.mapNotNull { it.place }.filter { it.town.isNotEmpty() }.groupingBy { it }.eachCount().maxByOrNull { it.value }?.key
    val area get() = Area(points.minOf { it.spot.lat } - TINY, points.minOf { it.spot.lon } - TINY,
        points.maxOf { it.spot.lat } + TINY, points.maxOf { it.spot.lon } + TINY)

    /** Null when coming closer would not take the photos apart any more. */
    fun apart(now: Sight, w: Window): Sight? {
        val wide = maxOf(points.maxOf { it.x } - points.minOf { it.x }, points.maxOf { it.y } - points.minOf { it.y })
        if (now.zoom >= Sight.MAX - .5 || wide * 256 * 2.0.pow(Sight.MAX) < CELL) return null
        return Sight.fit(points, w).let { it.copy(zoom = maxOf(it.zoom, now.zoom + 1).coerceAtMost(Sight.MAX)) }
    }

    companion object {
        private const val TINY = 1e-6
        private const val CELL = 84
        private const val NEAR = 76

        /** Piles in the window and a little around it. [points] go from the newest. */
        fun of(points: List<Point>, sight: Sight, w: Window): List<Pile> {
            val size = sight.size(w)
            val cell = CELL * w.unit / size
            val cells = LinkedHashMap<Long, ArrayList<Point>>()
            for (p in points) {
                if (!seen(p, sight, w, size, 60 * w.unit)) continue
                cells.getOrPut(floor(p.x / cell).toLong() shl 32 or floor(p.y / cell).toLong()) { ArrayList() } += p
            }
            class Heap(val x: Double, val y: Double, val points: ArrayList<Point>)
            val out = ArrayList<Heap>()
            for (h in cells.values.map { all -> Heap(all.sumOf { it.x } / all.size, all.sumOf { it.y } / all.size, all) }.sortedByDescending { it.points.size }) {
                // neighbors that would overlap are put together
                val near = out.find { hypot(it.x - h.x, it.y - h.y) * size < NEAR * w.unit }
                if (near != null) near.points += h.points else out += h
            }
            return out.map { h -> Pile(h.points.sortedByDescending { it.item.shot ?: Long.MIN_VALUE }, h.x, h.y) }
        }

        fun count(points: List<Point>, sight: Sight, w: Window) = sight.size(w).let { size -> points.count { seen(it, sight, w, size, 0.0) } }

        private fun seen(p: Point, sight: Sight, w: Window, size: Double, around: Double) =
            abs(p.x - sight.x) * size <= w.width / 2 + around && abs(p.y - sight.y) * size <= w.height / 2 + around
    }
}

/**
 * Outlines of countries, so that the map asks nobody on the internet. Natural Earth, public domain; made from world_map.py of Monument Studio.
 * For each ring the file has the number of points and then the points, each as a difference from the one before in hundredths of a degree.
 */
object World {
    private class Ring(val points: DoubleArray, val left: Double, val top: Double, val right: Double, val bottom: Double)

    private val rings: List<Ring> by lazy {
        val b = World::class.java.getResourceAsStream("/world.bin")!!.use { it.readBytes() }
        var at = 0
        fun next(): Int {
            var n = 0
            var shift = 0
            do {
                val c = b[at++].toInt()
                n = n or (c and 127 shl shift)
                shift += 7
            } while (c and 128 != 0)
            return n ushr 1 xor -(n and 1)
        }
        buildList {
            while (at < b.size) {
                var lon = 0
                var lat = 0
                val p = DoubleArray(2 * next())
                for (i in p.indices step 2) {
                    lon += next()
                    lat += next()
                    p[i] = across(lon / 100.0)
                    p[i + 1] = down(lat / 100.0)
                }
                val xs = p.indices.step(2).map { p[it] }
                val ys = p.indices.step(2).map { p[it + 1] }
                add(Ring(p, xs.min(), ys.min(), xs.max(), ys.max()))
            }
        }
    }

    /**
     * Calls [ring] with pixels (x, y, x, y…) and their count for every ring that reaches into the window. The rings are cut a little
     * outside of it, because a graphics chip cannot count with a country thousands of screens wide. Fill them all at once with the even-odd rule.
     */
    fun draw(sight: Sight, w: Window, ring: (FloatArray, Int) -> Unit) {
        val size = sight.size(w)
        val edge = 20 * w.unit
        val left = sight.x - (w.width / 2 + edge) / size
        val right = sight.x + (w.width / 2 + edge) / size
        val top = sight.y - (w.height / 2 + edge) / size
        val bottom = sight.y + (w.height / 2 + edge) / size
        val apart = 1 / size       // points closer than a pixel are not worth drawing
        var from = DoubleArray(0)
        var to = DoubleArray(0)
        for (r in rings) {
            if (r.right < left || r.left > right || r.bottom < top || r.top > bottom) continue
            if (r.right - r.left < apart && r.bottom - r.top < apart) continue
            // each of the four cuts can add at most a half of the points
            if (from.size < 6 * r.points.size) {
                from = DoubleArray(6 * r.points.size)
                to = DoubleArray(from.size)
            }
            var n = 0
            for (i in r.points.indices step 2) {
                val x = r.points[i]
                val y = r.points[i + 1]
                if (n > 0 && abs(x - from[n - 2]) < apart && abs(y - from[n - 1]) < apart) continue
                from[n++] = x
                from[n++] = y
            }
            if (r.left < left || r.right > right || r.top < top || r.bottom > bottom) {
                for (side in 0..3) {
                    n = cut(from, n, to, side and 1, if (side == 0) left else if (side == 1) top else if (side == 2) right else bottom, side < 2)
                    val t = from
                    from = to
                    to = t
                }
            }
            if (n < 6) continue
            ring(FloatArray(n) { i -> (if (i and 1 == 0) (from[i] - sight.x) * size + w.width / 2 else (from[i] - sight.y) * size + w.height / 2).toFloat() }, n)
        }
    }

    /** Keeps the part of a ring on one side of a line (Sutherland and Hodgman). [axis] 0 is x, 1 is y. */
    private fun cut(from: DoubleArray, n: Int, to: DoubleArray, axis: Int, line: Double, above: Boolean): Int {
        var out = 0
        if (n == 0) return 0
        var before = n - 2
        for (i in 0 until n step 2) {
            val a = from[before + axis]
            val b = from[i + axis]
            val inA = if (above) a >= line else a <= line
            val inB = if (above) b >= line else b <= line
            if (inA != inB) {
                val part = (line - a) / (b - a)
                to[out + axis] = line
                to[out + 1 - axis] = from[before + 1 - axis] + (from[i + 1 - axis] - from[before + 1 - axis]) * part
                out += 2
            }
            if (inB) {
                to[out] = from[i]
                to[out + 1] = from[i + 1]
                out += 2
            }
            before = i
        }
        return out
    }
}
