package app.homephotos.core

import java.util.stream.IntStream
import kotlin.math.ceil
import kotlin.math.exp
import kotlin.math.max
import kotlin.math.min
import kotlin.math.pow
import kotlin.math.roundToInt

/** What can be done with a face. The last three are make-up. */
enum class Care { SMOOTH, SPOTS, SHINE, UNDER, EYES, TEETH, GLOW, LIPS, CHEEKS, LIDS; val makeup get() = this >= LIPS }

enum class Lipstick(val color: Int) { NUDE(0xb5655a), ROSE(0xc44a6a), CORAL(0xdc5a48), RED(0xb3152a), BERRY(0x7d1f3f) }

private fun set(vararg v: Int) = Care.entries.zip(v.toList()).toMap()

/** The same as in Studio's portrait.js. The first ones are without make-up. */
enum class Style(val set: Map<Care, Int>, val lipstick: Lipstick = Lipstick.ROSE) {
    NONE(emptyMap()),
    NATURAL(set(55, 80, 50, 50, 30, 45, 15)),
    FRESH(set(55, 85, 60, 75, 60, 70, 40)),
    SOFT(set(95, 95, 90, 70, 35, 50, 75)),
    DAY(set(65, 85, 65, 70, 45, 60, 25, 50, 50, 30)),
    EVENING(set(75, 90, 75, 75, 60, 65, 20, 85, 60, 80), Lipstick.RED)
}

/** How a face is to be changed: every [care] from 0 to 100, all of it at the [strength]. */
data class Beauty(val care: Map<Care, Int> = emptyMap(), val lipstick: Lipstick = Lipstick.ROSE, val strength: Int = START) {
    operator fun get(c: Care) = care[c] ?: 0
    fun with(c: Care, v: Int) = copy(care = if (v > 0) care + (c to v) else care - c)
    val plain get() = care.isEmpty() || strength == 0
    /** The one this is, null when something is set differently. */
    val style get() = Style.entries.find { it.set == care && (this[Care.LIPS] == 0 || it.lipstick == lipstick) }
    val bare get() = copy(care = care.filterKeys { !it.makeup })
    val makeup get() = care.keys.any { it.makeup }

    companion object {
        const val START = 70
        fun of(s: Style, strength: Int = START) = Beauty(s.set, s.lipstick, strength)
    }
}

/** A photo that is read and changed by parts. */
interface Pixels {
    val width: Int
    val height: Int
    fun read(to: IntArray, x: Int, y: Int, width: Int, height: Int)
    fun write(from: IntArray, x: Int, y: Int, width: Int, height: Int)
}

/** A part of the photo with a face, [face] is the width of the face in points of the photo. */
class Region(val x: Int, val y: Int, val width: Int, val height: Int, val face: Float) {
    /** The size of what is worked with, at most [most] points. */
    fun small(most: Int): Pair<Int, Int> {
        val k = min(1f, most / max(width, height).toFloat())
        return max(4, (width * k).roundToInt()) to max(4, (height * k).roundToInt())
    }
}

/** Numbers of a picture, [n] of them for each point. */
private class Field(val v: FloatArray, val width: Int, val height: Int, val n: Int) {
    constructor(width: Int, height: Int, n: Int) : this(FloatArray(width * height * n), width, height, n)

    fun scale(w: Int, h: Int): Field {
        if (w == width && h == height) return this
        val out = Field(w, h, n)
        lines(h) { y ->
            val (y0, y1, fy) = between(y, h, height)
            for (x in 0 until w) {
                val (x0, x1, fx) = between(x, w, width)
                for (c in 0 until n) {
                    val a = v[(y0 * width + x0) * n + c].let { it + (v[(y0 * width + x1) * n + c] - it) * fx }
                    val b = v[(y1 * width + x0) * n + c].let { it + (v[(y1 * width + x1) * n + c] - it) * fx }
                    out.v[(y * w + x) * n + c] = a + (b - a) * fy
                }
            }
        }
        return out
    }

    private fun half(): Field {
        val out = Field((width + 1) / 2, (height + 1) / 2, n)
        lines(out.height) { y ->
            val y1 = min(height - 1, 2 * y + 1)
            for (x in 0 until out.width) {
                val x1 = min(width - 1, 2 * x + 1)
                for (c in 0 until n) out.v[(y * out.width + x) * n + c] = (v[(2 * y * width + 2 * x) * n + c] + v[(2 * y * width + x1) * n + c] + v[(y1 * width + 2 * x) * n + c] + v[(y1 * width + x1) * n + c]) / 4
            }
        }
        return out
    }

    /** Blurred by [sigma] points. A wide blur is done on a smaller picture, where it looks the same and takes a fraction of the time. */
    fun blur(sigma: Float): Field {
        if (sigma > 5 && min(width, height) > 16) return half().blur(sigma / 2).scale(width, height)
        val s = max(.5f, sigma)
        val r = ceil(2.6f * s).toInt()
        val k = FloatArray(2 * r + 1) { exp(-.5f * (it - r) * (it - r) / (s * s)) }
        val sum = k.sum()
        for (i in k.indices) k[i] /= sum
        return along(k, r, 1, width).along(k, r, width, height)
    }

    private fun along(k: FloatArray, r: Int, step: Int, count: Int): Field {
        val out = Field(width, height, n)
        lines(height) { y ->
            for (x in 0 until width) {
                val at = y * width + x
                val here = if (step == 1) x else y
                for (i in k.indices) {
                    val p = (at + ((here + i - r).coerceIn(0, count - 1) - here) * step) * n
                    val w = k[i]
                    for (c in 0 until n) out.v[at * n + c] += w * v[p + c]
                }
            }
        }
        return out
    }
}

private fun lines(count: Int, what: (Int) -> Unit) = IntStream.range(0, count).parallel().forEach(what)

private fun between(at: Int, of: Int, from: Int): Triple<Int, Int, Float> {
    val p = ((at + .5f) * from / of - .5f).coerceIn(0f, from - 1f)
    val a = p.toInt()
    return Triple(a, min(from - 1, a + 1), p - a)
}

private fun light(r: Float, g: Float, b: Float) = .299f * r + .587f * g + .114f * b
private fun step(a: Float, b: Float, v: Float) = ((v - a) / (b - a)).coerceIn(0f, 1f).let { it * it * (3 - 2 * it) }
private fun mix(a: Float, b: Float, k: Float) = a + (b - a) * k

/**
 * What is worked out once for a face: the photo without pores, the smoothed skin, its color around, and where the skin, eyes or lips are.
 * Numbers in units of the face's width and all formulas are those of Studio's portrait.js, so that a style looks the same in both.
 */
class Skin private constructor(val box: Region, private val face: Portrait, private val v: ShortArray, private val width: Int, private val height: Int) {
    companion object {
        // where in a point each value is
        private const val LOW = 0
        private const val EVEN = 3
        private const val AROUND = 6
        private const val KNOWN = 9
        private const val LIPS = 10
        private const val MOUTH = 11
        private const val EYE = 12
        private const val SKIN = 13
        private const val UNDER = 14
        private const val LID = 15
        private const val CHEEK = 16
        private const val WHOLE = 17
        private const val IRIS = 18
        private const val LINER = 19
        private const val ALL = 20
        private const val ONE = 32767f

        /** [masks] are four pictures [w] x [h] in size, see the app's Portraits.kt. */
        fun of(photo: Pixels, box: Region, face: Portrait, masks: List<IntArray>, w: Int, h: Int): Skin {
            val fw = box.face * w / box.width
            val v = ShortArray(w * h * ALL)
            fun keep(f: Field, from: Int, count: Int, at: Int) {
                for (i in 0 until w * h) for (c in 0 until count) v[i * ALL + at + c] = (f.v[i * f.n + from + c].coerceIn(0f, 1f) * ONE).toInt().toShort()
            }
            fun mask(n: Int, soft: Float, vararg at: Int) = Field(FloatArray(w * h * at.size) { i -> (masks[n][i / at.size] shr (16 - 8 * (i % at.size)) and 255) / 255f }, w, h, at.size)
                .blur(soft * fw).also { f -> at.forEachIndexed { c, to -> keep(f, c, 1, to) } }
            mask(0, .005f, LIPS, MOUTH, EYE)
            val skin = mask(1, .016f, SKIN, UNDER, LID)
            mask(2, .045f, CHEEK, WHOLE)
            mask(3, .0028f, IRIS, LINER)
            val low = shrink(photo, box, w, h).blur(.0045f * fw).also { keep(it, 0, 3, LOW) }
            // the skin only; the fourth number is how much of it there is, the fifth tells edges
            val part = Field(w, h, 5)
            for (i in 0 until w * h) {
                val m = skin.v[3 * i]
                val l = light(low.v[3 * i], low.v[3 * i + 1], low.v[3 * i + 2])
                for (c in 0..2) part.v[5 * i + c] = low.v[3 * i + c] * m
                part.v[5 * i + 3] = m
                part.v[5 * i + 4] = l * l * m
            }
            val mean = part.blur(.024f * fw)
            val even = Field(w, h, 3)
            lines(h) { y ->
                for (i in y * w until (y + 1) * w) {
                    val a = mean.v[5 * i + 3]
                    if (a < .02f) {
                        for (c in 0..2) even.v[3 * i + c] = low.v[3 * i + c]
                        continue
                    }
                    val l = light(mean.v[5 * i], mean.v[5 * i + 1], mean.v[5 * i + 2]) / a
                    val varies = max(0f, mean.v[5 * i + 4] / a - l * l)
                    val e = .06f * l + .006f
                    val k = varies / (varies + e * e)
                    for (c in 0..2) even.v[3 * i + c] = mix(mean.v[5 * i + c] / a, low.v[3 * i + c], k * k * (3 - 2 * k))
                }
            }
            keep(even, 0, 3, EVEN)
            mean.blur(.06f * fw).let { keep(it, 0, 3, AROUND); keep(it, 3, 1, KNOWN) }
            return Skin(box, face, v, w, h)
        }

        /** The part of the photo in a smaller size, every point is the mean of those it stands for. */
        private fun shrink(photo: Pixels, box: Region, w: Int, h: Int): Field {
            val out = Field(w, h, 3)
            val row = IntArray(box.width)
            for (y in 0 until h) {
                val top = (y.toLong() * box.height / h).toInt()
                val bottom = max(top + 1, ((y + 1L) * box.height / h).toInt())
                val count = IntArray(w)
                for (py in top until bottom) {
                    photo.read(row, box.x, box.y + py, box.width, 1)
                    for (px in row.indices) {
                        val x = (px.toLong() * w / box.width).toInt()
                        val at = 3 * (y * w + x)
                        val c = row[px]
                        out.v[at] += (c shr 16 and 255).toFloat(); out.v[at + 1] += (c shr 8 and 255).toFloat(); out.v[at + 2] += (c and 255).toFloat()
                        count[x]++
                    }
                }
                for (x in 0 until w) for (c in 0..2) out.v[3 * (y * w + x) + c] /= 255f * count[x]
            }
            return out
        }
    }

    /** Changes the face in the [photo]. */
    fun wear(photo: Pixels, look: Beauty) {
        if (look.plain) return
        val room = 64
        for (top in 0 until box.height step room) {
            val rows = min(room, box.height - top)
            val pixels = IntArray(box.width * rows)
            photo.read(pixels, box.x, box.y + top, box.width, rows)
            lines(rows) { row(pixels, it * box.width, top + it, look) }
            photo.write(pixels, box.x, box.y + top, box.width, rows)
        }
    }

    private fun row(pixels: IntArray, start: Int, line: Int, look: Beauty) {
        fun much(c: Care) = if (!face.eyes && (c == Care.UNDER || c == Care.EYES || c == Care.LIDS)) 0f else look[c] * look.strength / 1e4f
        val smooth = much(Care.SMOOTH)
        val spots = much(Care.SPOTS)
        val shine = much(Care.SHINE)
        val under = much(Care.UNDER)
        val eyes = much(Care.EYES)
        val teeth = much(Care.TEETH)
        val glow = much(Care.GLOW)
        val lips = much(Care.LIPS)
        val cheeks = much(Care.CHEEKS)
        val lids = much(Care.LIDS)
        val stick = look.lipstick.color
        val lipR = (stick shr 16 and 255) / 255f
        val lipG = (stick shr 8 and 255) / 255f
        val lipB = (stick and 255) / 255f
        val skin = face.skin
        val yS = skin.light

        val (y0, y1, fy) = between(line, box.height, height)
        val m = FloatArray(ALL)
        for (px in 0 until box.width) {
            val at = ((px + .5f) * width / box.width - .5f).coerceIn(0f, width - 1f)
            val x0 = at.toInt()
            val x1 = min(width - 1, x0 + 1)
            val fx = at - x0
            val a = (y0 * width + x0) * ALL
            val b = (y0 * width + x1) * ALL
            val c = (y1 * width + x0) * ALL
            val d = (y1 * width + x1) * ALL
            val wa = (1 - fx) * (1 - fy) / ONE
            val wb = fx * (1 - fy) / ONE
            val wc = (1 - fx) * fy / ONE
            val wd = fx * fy / ONE
            var any = 0f
            for (i in LIPS until ALL) { m[i] = v[a + i] * wa + v[b + i] * wb + v[c + i] * wc + v[d + i] * wd; any += m[i] }
            if (any < .002f) continue
            for (i in 0 until LIPS) m[i] = v[a + i] * wa + v[b + i] * wb + v[c + i] * wc + v[d + i] * wd

            val p = pixels[start + px]
            val cr = (p shr 16 and 255) / 255f
            val cg = (p shr 8 and 255) / 255f
            val cb = (p and 255) / 255f
            val lr = m[LOW]
            val lg = m[LOW + 1]
            val lb = m[LOW + 2]
            val known = m[KNOWN]
            val br = if (known > .02f) m[AROUND] / known else lr
            val bg = if (known > .02f) m[AROUND + 1] / known else lg
            val bb = if (known > .02f) m[AROUND + 2] / known else lb
            val yL = light(lr, lg, lb)
            val yB = light(br, bg, bb)
            val hair = step(.45f, .75f, yL / max(yB, .02f))
            val k = m[SKIN] * hair
            val even = yL / max(yB, .004f)          // the color around, as light as this place
            var r = cr
            var g = cg
            var bl = cb
            // skin: the larger bumps go, pores (what is not in the low picture) nearly stay
            val s1 = k * smooth
            val s2 = s1 * .3f * step(0f, .5f, known)
            r += s1 * (m[EVEN] - lr - .22f * (cr - lr)) + s2 * (br * even - lr)
            g += s1 * (m[EVEN + 1] - lg - .22f * (cg - lg)) + s2 * (bg * even - lg)
            bl += s1 * (m[EVEN + 2] - lb - .22f * (cb - lb)) + s2 * (bb * even - lb)
            // spots: more red than what is around
            val red = (lr - .5f * (lg + lb)) / max(yL, .04f)
            val w = k * spots * step(.05f, .2f, red - (br - .5f * (bg + bb)) / max(yB, .04f)) * step(.55f, .72f, yL / max(yB, .02f)) * .9f
            r += w * (mix(br * even, br, .6f) - lr)
            g += w * (mix(bg * even, bg, .6f) - lg)
            bl += w * (mix(bb * even, bb, .6f) - lb)
            // shine: light places that have lost the color of skin
            val s = k * shine * step(0f, .3f, yL / max(yB, .02f) - 1.08f)
            if (s > 0) {
                val to = max(light(r, g, bl) - .62f * (yL - 1.08f * yB), 0f)
                val tr = mix(r, br, .55f)
                val tg = mix(g, bg, .55f)
                val tb = mix(bl, bb, .55f)
                val f = to / max(light(tr, tg, tb), .004f)
                r = mix(r, tr * f, s)
                g = mix(g, tg * f, s)
                bl = mix(bl, tb * f, s)
            }
            // under the eyes: towards the cheek, without dark frames of glasses
            val z = m[UNDER] * under * step(.42f, .62f, yL / max(yS, .004f))
            if (z > 0) {
                val up = .75f * (yS * .97f - (yL + light(m[EVEN], m[EVEN + 1], m[EVEN + 2])) / 2).coerceIn(0f, .14f) / max(yS, .05f)
                val f = yL / max(yS, .004f)
                r += z * (up * skin.r + .35f * (skin.r * f - lr))
                g += z * (up * skin.g + .35f * (skin.g * f - lg))
                bl += z * (up * skin.b + .35f * (skin.b * f - lb))
            }
            // light on the face
            val y = light(r, g, bl)
            val gl = m[WHOLE] * glow * .8f * (1 - step(.72f, .98f, y) * .8f)
            if (gl > 0) {
                val to = 1 - (1 - min(y, 1f)).pow(1.34f)
                val f = to / max(y, .004f)
                r = mix(r, mix(r * f, r + to - y, .35f), gl)
                g = mix(g, mix(g * f, g + to - y, .35f), gl)
                bl = mix(bl, mix(bl * f, bl + to - y, .35f), gl)
            }
            // eyes: the white less yellow and lighter, the iris lighter and with more contrast
            if (m[EYE] + m[IRIS] > 0 && eyes > 0) {
                val yr = light(r, g, bl)
                val white = m[EYE] * (1 - m[IRIS]) * step(.3f, .62f, yr / max(yS, .2f)) * eyes
                r = mix(r, mix(r, yr, .5f) * 1.16f, white)
                g = mix(g, mix(g, yr, .5f) * 1.16f, white)
                bl = mix(bl, mix(bl, yr, .5f) * 1.16f, white)
                val more = .12f + .55f * yr * (1 - yr) * step(.08f, .3f, yr)
                val e = m[IRIS] * eyes * .65f
                r = mix(r, ((mix(yr, r, 1.2f) - .12f) * 1.12f + more).coerceIn(0f, 1f), e)
                g = mix(g, ((mix(yr, g, 1.2f) - .12f) * 1.12f + more).coerceIn(0f, 1f), e)
                bl = mix(bl, ((mix(yr, bl, 1.2f) - .12f) * 1.12f + more).coerceIn(0f, 1f), e)
            }
            // teeth: only light places inside the mouth that are not red
            val tooth = m[MOUTH] * teeth * step(.42f, .68f, yL / max(yS, .25f)) * (1 - step(.3f, .62f, red))
            if (tooth > 0) {
                val yr = light(r, g, bl)
                r = mix(r, mix(r, yr, .62f) * 1.1f, tooth)
                g = mix(g, mix(g, yr, .62f) * 1.1f, tooth)
                bl = mix(bl, mix(bl, yr, .62f) * 1.1f + .008f, tooth)
            }
            // make-up gives color, the shades and the texture of the skin below stay
            val lip = m[LIPS] * lips * .8f
            if (lip > 0) {
                val rel = light(r, g, bl) / max(face.lips, .05f)
                val f = (yS / .68f).coerceIn(.45f, 1.1f) * max(rel, 0f).pow(.9f)
                val gloss = .3f * step(1.25f, 1.9f, rel)
                r = mix(r, (lipR * f + gloss).coerceIn(0f, 1f), lip)
                g = mix(g, (lipG * f + gloss).coerceIn(0f, 1f), lip)
                bl = mix(bl, (lipB * f + gloss).coerceIn(0f, 1f), lip)
            }
            val blush = m[CHEEK] * cheeks * .42f * hair
            if (blush > 0) {
                val f = light(r, g, bl) / light(.86f, .36f, .38f)
                r = mix(r, mix(.86f * f, r, .35f), blush)
                g = mix(g, mix(.36f * f, g * (.36f / .86f), .35f), blush)
                bl = mix(bl, mix(.38f * f, bl * (.38f / .86f), .35f), blush)
            }
            val shadow = m[LID] * (1 - m[EYE]) * lids * .62f
            if (shadow > 0) {
                val f = light(r, g, bl) * .72f / light(.55f, .36f, .34f)
                r = mix(r, mix(r * .6f, .55f * f, .4f), shadow)
                g = mix(g, mix(g * .47f, .36f * f, .4f), shadow)
                bl = mix(bl, mix(bl * .47f, .34f * f, .4f), shadow)
            }
            val liner = m[LINER] * min(1f, lids * 1.15f)
            r *= mix(1f, .16f, liner)
            g *= mix(1f, .13f, liner)
            bl *= mix(1f, .13f, liner)
            if (face.gray) light(r, g, bl).let { r = it; g = it; bl = it }
            fun one(v: Float) = (v.coerceIn(0f, 1f) * 255).roundToInt()
            pixels[start + px] = (p and 0xff000000.toInt()) or (one(r) shl 16) or (one(g) shl 8) or one(bl)
        }
    }
}
