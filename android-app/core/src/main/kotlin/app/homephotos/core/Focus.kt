package app.homephotos.core

import java.util.stream.IntStream
import kotlin.math.PI
import kotlin.math.abs
import kotlin.math.ceil
import kotlin.math.cos
import kotlin.math.exp
import kotlin.math.floor
import kotlin.math.max
import kotlin.math.min
import kotlin.math.pow
import kotlin.math.roundToInt
import kotlin.math.sin
import kotlin.math.sqrt

/** How far things in a photo are: a byte for each point, a smaller number is nearer. */
class Depth(val width: Int, val height: Int, private val data: ByteArray) {
    operator fun get(x: Int, y: Int) = data[y * width + x].toInt() and 255
    val near = data.minOf { it.toInt() and 255 }
    val far = data.maxOf { it.toInt() and 255 }

    /** Turned clockwise by a multiple of 90 [degrees]. */
    fun turned(degrees: Int): Depth {
        val by = degrees.mod(360)
        if (by == 0) return this
        val (w, h) = if (by == 180) width to height else height to width
        return Depth(w, h, ByteArray(w * h) { i ->
            val x = i % w
            val y = i / w
            when (by) { 90 -> this[y, height - 1 - x]; 180 -> this[width - 1 - x, height - 1 - y]; else -> this[width - 1 - y, x] }.toByte()
        })
    }

    /** The depth of a place given by shares of the photo. The middle one from around it, so that a single point at an edge does not decide. */
    fun at(x: Float, y: Float): Int {
        val cx = (x * width).roundToInt().coerceIn(0, width - 1)
        val cy = (y * height).roundToInt().coerceIn(0, height - 1)
        val near = (max(0, cy - 4)..min(height - 1, cy + 4)).flatMap { b -> (max(0, cx - 4)..min(width - 1, cx + 4)).map { a -> this[a, b] } }.sorted()
        return near[near.size / 2]
    }
}

/** What a phone kept with a portrait: where in the file the picture before blurring is, and the [depth], both upright as the photo is held. */
class Deep(val plain: Clip, val depth: Depth)

private const val PICTURE = 0x0001
private const val MAP = 0x0ab1

/**
 * Finds the picture without blur and the depth in a portrait from a Samsung phone, the same way as Monument Studio (depth_photo.py). Null for
 * all other photos and also when anything does not fit: a wrongly laid map would blur things at random.
 */
fun findDeep(size: Long, read: (Long, Int) -> ByteArray): Deep? {
    if (size < 64) return null
    val first = max(0, size - LIST_ROOM)
    val list = records(first, read(first, (size - first).toInt()), PICTURE, MAP).orEmpty()
    if (list.none { it.first == MAP } || list.none { it.first == PICTURE }) return null
    fun head(at: Long, most: Long) = read(at, min(most, HEAD_ROOM.toLong()).toInt())
    var plain: Clip? = null
    var start = ByteArray(0)
    var map: Clip? = null
    for ((kind, c) in list) {
        val about = head(c.at, min(c.size, 64))
        val long = if (about.size > 8) about.little(4) else continue
        if (long > about.size - 8) continue
        val name = String(about, 8, long.toInt(), Charsets.ISO_8859_1)
        val inside = Clip(c.at + 8 + long, c.size - 8 - long)
        if (inside.size <= 0) continue
        if (kind == MAP) map = map ?: inside
        else if (plain == null && name != "DualShot_2") {       // that one is from the other lens
            start = head(inside.at, inside.size)
            if (start.size > 3 && start[0] == 0xff.toByte() && start[1] == 0xd8.toByte() && start[2] == 0xff.toByte()) plain = inside
        }
    }
    if (plain == null || map == null || map.size > MOST) return null
    val whole = head(0, size)
    val (w, h) = jpegSize(start) ?: return null
    val held = held(start) ?: return null
    if (jpegSize(whole) != w to h || held(whole) != held) return null
    val data = read(map.at, map.size.toInt())
    if (data.size.toLong() != map.size) return null
    val (a, b) = shape(data, w, h) ?: return null
    val depth = Depth(a, b, data)
    return if (depth.near == depth.far) null else Deep(plain, depth.turned(held))
}

private const val MOST = 16_000_000L

fun LocalFile.deep(): Deep? = findDeep(size) { at, length -> open().use { it.skipFully(at); it.fill(length) } }
fun LocalFile.plain(deep: Deep): ByteArray = open().use { it.skipFully(deep.plain.at); it.fill(deep.plain.size.toInt()) }

private fun ByteArray.two(at: Int) = (this[at].toInt() and 255 shl 8) + (this[at + 1].toInt() and 255)

/** Width and height as they lie in the file. */
private fun jpegSize(head: ByteArray): Pair<Int, Int>? {
    var at = 2
    while (at + 9 <= head.size && head[at] == 0xff.toByte()) {
        val kind = head[at + 1].toInt() and 255
        if (kind in 0xc0..0xcf && kind != 0xc4 && kind != 0xc8 && kind != 0xcc) return (head.two(at + 7) to head.two(at + 5)).takeIf { it.first > 0 && it.second > 0 }
        at += 2 + head.two(at + 2)
    }
    return null
}

/** By how many degrees clockwise a JPEG is to be turned; null when it is also a mirror image. */
private fun held(head: ByteArray): Int? {
    val at = String(head, Charsets.ISO_8859_1).indexOf("Exif\u0000\u0000") + 6
    if (at < 6 || at + 8 > head.size) return 0
    val little = head.word(at) == "II*\u0000"
    if (!little && head.word(at) != "MM\u0000*") return 0
    fun short(i: Int) = if (i + 2 > head.size || i < 0) 0 else if (little) (head[i].toInt() and 255) + (head[i + 1].toInt() and 255 shl 8) else head.two(i)
    val list = at + if (little) short(at + 4) + (short(at + 6) shl 16) else (short(at + 4) shl 16) + short(at + 6)
    for (n in 0 until short(list)) if (short(list + 2 + 12 * n) == 0x0112) return when (short(list + 10 + 12 * n)) {
        3 -> 180
        6 -> 90
        8 -> 270
        2, 4, 5, 7 -> null
        else -> 0
    }
    return 0
}

/** The size of the map is not in the file. Out of those that suit a photo [w] x [h] the right one is where the rows follow each other. */
private fun shape(d: ByteArray, w: Int, h: Int): Pair<Int, Int>? {
    var best: Triple<Long, Boolean, Int>? = null
    for (a in 16..8192) {
        if (d.size % a != 0 || d.size / a < 16) continue
        val ratio = a / (d.size / a).toDouble()
        for ((side, want) in listOf(false to w / h.toDouble(), true to h / w.toDouble())) if (abs(ratio / want - 1) < .02) {
            val step = max(1, (d.size - a) / 20_000) or 1
            var jump = 0L
            for (i in 0 until d.size - a step step) jump += abs((d[i].toInt() and 255) - (d[i + a].toInt() and 255))
            if (best == null || jump < best.first) best = Triple(jump, side, a)
        }
    }
    // a map that lies differently than the photo: nobody knows which way to turn it
    return best?.takeIf { !it.second }?.let { it.third to d.size / it.third }
}

/** What is sharp: a [depth] and, when it was chosen by a finger, the place in shares of the photo. With [blur] 0 everything is, 50 is about like the phone. */
data class Focus(val depth: Int, val blur: Int, val x: Float? = null, val y: Float? = null) {
    companion object {
        const val BLUR = 50
    }
}

/** The mean colors of a picture made as small as [w] x [h], three numbers of 0 to 255 for each point. */
private fun shrink(pixels: IntArray, width: Int, height: Int, w: Int, h: Int): FloatArray {
    val out = FloatArray(3 * w * h)
    IntStream.range(0, h).parallel().forEach { y ->
        val top = (y.toLong() * height / h).toInt()
        val rows = top until max(top + 1, ((y + 1L) * height / h).toInt())
        for (x in 0 until w) {
            val left = (x.toLong() * width / w).toInt()
            val right = max(left + 1, ((x + 1L) * width / w).toInt())
            var r = 0L; var g = 0L; var b = 0L
            for (v in rows) for (u in left until right) {
                val p = pixels[v * width + u]
                r += p shr 16 and 255; g += p shr 8 and 255; b += p and 255
            }
            val n = (rows.last - top + 1) * (right - left).toFloat()
            val i = 3 * (y * w + x)
            out[i] = r / n; out[i + 1] = g / n; out[i + 2] = b / n
        }
    }
    return out
}

/** The depth on which the phone focused. Where it did not blur, edges are as strong as in the [plain] picture, and most of those are on what was to be sharp. */
fun focused(plain: Small, photo: Small, depth: Depth): Int {
    val (w, h) = depth.width to depth.height
    fun light(s: Small) = shrink(s.pixels, s.width, s.height, w, h).let { c -> FloatArray(w * h) { .3f * c[3 * it] + .59f * c[3 * it + 1] + .11f * c[3 * it + 2] } }
    val a = light(plain)
    val b = light(photo)
    val all = DoubleArray(256)
    val kept = DoubleArray(256)
    for (y in 1 until h) for (x in 1 until w) {
        val i = y * w + x
        val e = abs(a[i] - a[i - 1]) + abs(a[i] - a[i - w])
        if (e < 12) continue
        all[depth[x, y]] += e.toDouble()
        kept[depth[x, y]] += min(e, abs(b[i] - b[i - 1]) + abs(b[i] - b[i - w])).toDouble()
    }
    var at = (depth.near + depth.far) / 2
    var most = 0.0
    for (v in depth.near..depth.far) {
        var n = 0.0
        var m = 0.0
        for (u in max(0, v - 4)..min(255, v + 4)) { n += all[u]; m += kept[u] }
        val q = if (n > 0) m * max(0.0, m / n - .5) else 0.0
        if (q > most) { most = q; at = v }
    }
    return at
}

private const val TILE = 32
private const val TURNS = 64
private const val SAMPLES = 256
private const val SMALLEST = .5642f                 // the radius of a circle as large as one point
private const val FULL = 8                          // up to this radius every point is taken
private const val FINE = 64f                        // parts of a point in which radii are kept
private val LINEAR = FloatArray(256) { (it / 255f).pow(2.2f) }
private val BACK = ByteArray(65_537) { (255 * (it / 65_536f).pow(1 / 2.2f)).roundToInt().toByte() }
/** How much a color that differs by so many squared parts counts. */
private val ALIKE = FloatArray(4096) { exp(-25f * it * 32 / 65_025f) }

/**
 * Blurs the [plain] picture again by its [depth]. The same way as Monument Studio does it on the graphics card (refocus.js), a change there has to
 * be made here too. Nothing is made up: sharp places are the points of the picture and the blur is worked out of its other points. The picture
 * is changed in place.
 */
fun refocus(plain: Small, depth: Depth, focus: Focus, stop: () -> Boolean = { false }) {
    if (focus.blur <= 0) return
    val (w, h) = plain.width to plain.height
    val long = max(w, h)
    val gain = long * .038f * (focus.blur / 50f).pow(1.5f) / 255
    val radii = radii(plain, depth, focus.depth, gain, min(long * .045f, Short.MAX_VALUE / FINE), stop)
    val once = IntArray(w * h)
    gather(plain.pixels, radii, once, w, h, 1f, SAMPLES, stop)
    gather(once, radii, plain.pixels, w, h, .14f, 48, stop)      // takes away the grain
}

/** How far each point spreads, behind the sharp plane with plus and before it with minus. The map is coarser than the photo, so its edges are drawn to those in the picture. */
private fun radii(photo: Small, depth: Depth, at: Int, gain: Float, top: Float, stop: () -> Boolean): ShortArray {
    val (w, h) = photo.width to photo.height
    val (a, b) = depth.width to depth.height
    val colors = shrink(photo.pixels, w, h, a, b)
    val out = ShortArray(w * h)
    IntStream.range(0, h).parallel().forEach { y ->
        if (stop()) return@forEach
        val v = (y + .5f) * b / h - .5f
        val cy = floor(v + .5f).toInt()
        val ys = IntArray(5) { (cy + it - 2).coerceIn(0, b - 1) }
        val fy = FloatArray(5) { exp(-.3f * (ys[it] - v) * (ys[it] - v)) }
        val fx = FloatArray(5)
        val xs = IntArray(5)
        var before = -1
        var low = 0
        var high = 0
        for (x in 0 until w) {
            val u = (x + .5f) * a / w - .5f
            val cx = floor(u + .5f).toInt()
            if (cx != before) {
                before = cx
                low = 255
                high = 0
                for (i in 0..4) xs[i] = (cx + i - 2).coerceIn(0, a - 1)
                for (j in ys) for (i in xs) { val d = depth[i, j]; if (d < low) low = d; if (d > high) high = d }
            }
            var mean = low.toFloat()
            if (low != high) {
                val p = photo.pixels[y * w + x]
                val r = (p shr 16 and 255).toFloat()
                val g = (p shr 8 and 255).toFloat()
                val l = (p and 255).toFloat()
                for (i in 0..4) fx[i] = exp(-.3f * (xs[i] - u) * (xs[i] - u))
                var s = 0f
                var n = 0f
                for (j in 0..4) for (i in 0..4) {
                    val c = 3 * (ys[j] * a + xs[i])
                    val dr = colors[c] - r
                    val dg = colors[c + 1] - g
                    val dl = colors[c + 2] - l
                    val k = fx[i] * fy[j] * ALIKE[min(4095, ((dr * dr + dg * dg + dl * dl) / 32).toInt())] + 1e-6f
                    s += k * depth[xs[i], ys[j]]
                    n += k
                }
                mean = s / n
            }
            val d = mean - at
            val r = min(top, gain * max(0f, abs(d) - 7)) * FINE
            out[y * w + x] = (if (d < 0) -r else r).roundToInt().toShort()
        }
    }
    return out
}

/** Points around, near ones first: how far in each direction and, as a radius, how far away. */
private class Around(val dx: IntArray, val dy: IntArray, val far: FloatArray)

/**
 * Every point spreads to a circle by its depth. What is behind does not spread over what is in front of it, so there is no glow around people.
 * Where circles are small all points in them are taken, elsewhere [count] of them in a spiral.
 */
private fun gather(from: IntArray, radii: ShortArray, to: IntArray, w: Int, h: Int, scale: Float, count: Int, stop: () -> Boolean) {
    val across = (w + TILE - 1) / TILE
    val down = (h + TILE - 1) / TILE
    val largest = FloatArray(across * down)
    IntStream.range(0, down).parallel().forEach { ty ->
        for (y in ty * TILE until min(h, (ty + 1) * TILE)) for (x in 0 until w) {
            val r = abs(radii[y * w + x].toInt()) / FINE * scale
            val t = ty * across + x / TILE
            if (r > largest[t]) largest[t] = r
        }
    }
    val whole = (0..FULL).map { r ->
        val l = (-r - 1..r + 1).flatMap { y -> (-r - 1..r + 1).map { x -> x to y } }.filter { (x, y) -> (x != 0 || y != 0) && x * x + y * y <= (r + .5f) * (r + .5f) }.sortedBy { (x, y) -> x * x + y * y }
        Around(IntArray(l.size) { l[it].first }, IntArray(l.size) { l[it].second }, FloatArray(l.size) { l[it].let { (x, y) -> sqrt((x * x + y * y).toFloat()) } })
    }
    val spiral = Array(TURNS) { t -> FloatArray(2 * count) { i ->
        val n = i / 2 + .5f
        val angle = n * 2.39996323 + 2 * PI * t / TURNS
        (sqrt(n / count) * if (i % 2 == 0) cos(angle) else sin(angle)).toFloat()
    } }
    val light = scale == 1f
    val reach = ceil((largest.max() + 1) / TILE).toInt() + 1
    IntStream.range(0, across * down).parallel().forEach { tile ->
        if (stop()) return@forEach
        val tx = tile % across
        val ty = tile / across
        // the largest circle that can get here
        var most = 0f
        for (j in max(0, ty - reach)..min(down - 1, ty + reach)) for (i in max(0, tx - reach)..min(across - 1, tx + reach)) {
            val r = largest[j * across + i]
            val x = max(0, abs(i - tx) - 1) * TILE
            val y = max(0, abs(j - ty) - 1) * TILE
            if (r > most && x * x + y * y <= (r + 1) * (r + 1)) most = r
        }
        val rows = ty * TILE until min(h, (ty + 1) * TILE)
        val columns = tx * TILE until min(w, (tx + 1) * TILE)
        if (most <= .5f) {
            for (y in rows) System.arraycopy(from, y * w + columns.first, to, y * w + columns.first, columns.last - columns.first + 1)
            return@forEach
        }
        val all = most <= FULL
        val near = whole[if (all) ceil(most).toInt() else 0]
        val n = if (all) near.far.size else count
        val part = if (all) 1 / PI.toFloat() else most * most / count
        val ready = if (all) null else Array(TURNS) { t -> val s = spiral[t]; IntArray(2 * n) { (s[it] * most).roundToInt() } }
        for (y in rows) for (x in columns) {
            val here = y * w + x
            val p = from[here]
            val mine = radii[here].toInt()
            val rp = abs(mine) / FINE * scale
            var s = 1 / (PI.toFloat() * max(rp, SMALLEST) * max(rp, SMALLEST))
            var r = LINEAR[p shr 16 and 255] * s
            var g = LINEAR[p shr 8 and 255] * s
            var b = LINEAR[p and 255] * s
            // every point turns the spiral differently, so that no pattern shows
            val turn = if (all) null else ready!![(TURNS * fract(52.9829189f * fract(x * .06711056f + y * .00583715f))).toInt().coerceIn(0, TURNS - 1)]
            for (i in 0 until n) {
                val dx: Int
                val dy: Int
                val far: Float
                if (turn == null) { dx = near.dx[i]; dy = near.dy[i]; far = near.far[i] }
                else { dx = turn[2 * i]; dy = turn[2 * i + 1]; far = sqrt((dx * dx + dy * dy).toFloat()) }
                val q = min(h - 1, max(0, y + dy)) * w + min(w - 1, max(0, x + dx))
                val its = radii[q].toInt()
                var c = abs(its) / FINE * scale
                if (its > mine && c > rp) c = rp
                val on = c - far + .5f
                if (on <= 0) continue
                val v = from[q]
                val vr = LINEAR[v shr 16 and 255]
                val vg = LINEAR[v shr 8 and 255]
                val vb = LINEAR[v and 255]
                var k = min(1f, on) * part / max(c * c, .3183f)
                if (light) {
                    val e = ((.3f * vr + .59f * vg + .11f * vb - .6f) / .4f).coerceIn(0f, 1f)
                    k *= 1 + .4f * e * e * (3 - 2 * e)
                }
                s += k
                r += k * vr
                g += k * vg
                b += k * vb
            }
            fun one(l: Float) = BACK[(l / s * 65_536 + .5f).toInt().coerceIn(0, 65_536)].toInt() and 255
            to[here] = (p and 0xff000000.toInt()) or (one(r) shl 16) or (one(g) shl 8) or one(b)
        }
    }
}

private fun fract(v: Float) = v - floor(v)
