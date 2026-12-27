package app.homephotos.core

import kotlin.math.abs
import kotlin.math.cos
import kotlin.math.ln
import kotlin.math.log2
import kotlin.math.max
import kotlin.math.min
import kotlin.math.pow
import kotlin.math.roundToInt
import kotlin.math.sin
import kotlin.math.sqrt

/**
 * Looks of a photo, the same as in Monument Studio (photo_edit.js): contrast, saturation, lifted black, warmth, the tint of dark ([low]) and
 * light ([high]) places, black and white, grain, dark corners.
 */
enum class Tint(internal val contrast: Float = 0f, internal val saturation: Float = 0f, internal val fade: Float = 0f, internal val warmth: Float = 0f,
                internal val low: Tones = Tones(), internal val high: Tones = Tones(), internal val gray: Boolean = false, internal val grain: Float = 0f, internal val corners: Float = 0f) {
    NONE,
    VIVID(contrast = .35f, saturation = .45f),
    FILM(contrast = .2f, saturation = -.12f, fade = .05f, low = Tones(-.012f, .008f, .03f), high = Tones(.035f, .012f, -.035f), grain = .035f),
    WARM(contrast = .1f, saturation = .1f, warmth = .55f, high = Tones(.02f, .005f, -.02f)),
    COOL(contrast = .12f, saturation = -.08f, warmth = -.5f, low = Tones(-.01f, 0f, .025f)),
    FADED(contrast = -.15f, saturation = -.35f, fade = .11f, low = Tones(.02f, 0f, .02f), high = Tones(.02f, .012f, -.02f)),
    SEPIA(gray = true, contrast = .05f, fade = .04f, low = Tones(.045f, .012f, -.03f), high = Tones(.045f, .012f, -.055f)),
    GRAY(gray = true, contrast = .15f),
    DRAMA(gray = true, contrast = .75f, grain = .05f, corners = .4f);

    internal class Tones(val r: Float = 0f, val g: Float = 0f, val b: Float = 0f)
}

/** All from -100 to 100, [corners] and [strength] of the look from 0. */
data class Tune(val tint: Tint = Tint.NONE, val strength: Int = 100, val light: Int = 0, val contrast: Int = 0, val highlights: Int = 0, val shadows: Int = 0, val warmth: Int = 0,
                val saturation: Int = 0, val corners: Int = 0) {
    val plain get() = (tint == Tint.NONE || strength == 0) && light == 0 && contrast == 0 && highlights == 0 && shadows == 0 && warmth == 0 && saturation == 0 && corners == 0
}

/**
 * Sliders that suit the photo, by the same rules as in Studio (autoTune in photo_edit.js). They are mild on purpose: an evening stays an
 * evening, a sunset or candles keep their color and skin does not count as a color cast. [pixels] are ARGB of the photo without any changes,
 * about 256 points on the longer side are enough. The look and the dark corners of [now] stay.
 */
fun autoTune(pixels: IntArray, now: Tune = Tune()): Tune {
    val counts = IntArray(256)
    var n = 0
    var seen = 0
    var colors = 0.0
    var plain = 0
    var cast = 0.0
    for (p in pixels) {
        if (p ushr 24 < 250) continue
        val r = p shr 16 and 255
        val g = p shr 8 and 255
        val b = p and 255
        val l = (.299 * r + .587 * g + .114 * b) / 255
        val top = max(r, max(g, b))
        val c = if (top > 0) (top - min(r, min(g, b))) / top.toDouble() else 0.0
        counts[min(255, (l * 255).roundToInt())]++
        n++
        if (l > .1) { seen++; colors += c }
        if (l > .2 && l < .95 && c < .22) { plain++; cast += ln(r.toDouble() / b) }        // points that are almost gray tell the cast
    }
    if (n == 0) return now.copy(light = 0, contrast = 0, highlights = 0, shadows = 0, warmth = 0, saturation = 0)
    fun at(part: Double): Double {
        var sum = 0
        for (i in 0..255) { sum += counts[i]; if (sum >= part * n) return max(i, 1) / 255.0 }
        return 1.0
    }
    val middle = at(.5).coerceIn(.02, .98)
    val bright = at(.9)
    val top = at(.98)
    // darkness with bright lights is an evening or a stage, a gray photo without bright places is underexposed
    val night = middle < .22 && bright < .55 && top > .6
    val light = if (middle > .45) ((.6 - middle) * .6).coerceIn(if (at(.7) > .95) .0 else -.12, .0)      // a white background must not turn gray
    else (.4 / .9 * log2(ln(middle) / ln(.45))).coerceIn(.0, if (night) .12 else if (top < .7) .45 else .32)
    val power = 2.0.pow(-.9 * light)
    val shadows = if (night) .0 else ((.16 - at(.2).pow(power)) * 2.2).coerceIn(.0, .35) * ((bright - .4) / .3).coerceIn(.0, 1.0)       // against the light
    val highlights = if (at(.75) > .95) .0 else -((at(.95).pow(power) - .88) * 2.5).coerceIn(.0, .25)
    val contrast = if (night) .0 else ((.8 - (top.pow(power) - at(.02).pow(power))) * .8).coerceIn(.0, .35)
    val color = if (seen > 0) colors / seen else .0
    val gray = color < .04
    val warmth = if (gray || night || plain < .12 * n) .0 else (-.5 * cast / plain / .34).coerceIn(-.1, .15)
    val saturation = if (gray || night) .0 else ((.3 - color) * .6).coerceIn(.0, .12)
    fun slider(v: Double) = (v * 100).roundToInt().let { if (abs(it) < 3) 0 else it }
    return now.copy(light = slider(light), contrast = slider(contrast), highlights = slider(highlights), shadows = slider(shadows), warmth = slider(warmth), saturation = slider(saturation))
}

private fun unit(v: Float) = if (v < 0f) 0f else if (v > 1f) 1f else v
private fun mix(a: Float, b: Float, k: Float) = a + (b - a) * k
internal fun smooth(from: Float, to: Float, v: Float) = unit((v - from) / (to - from)).let { it * it * (3 - 2 * it) }
private fun luma(r: Float, g: Float, b: Float) = .299f * r + .587f * g + .114f * b

/** Changes the colors of a picture of [width] x [height] points, any part of it at a time and from more threads at once. */
class Toner(private val tune: Tune, private val width: Int, private val height: Int, private val grain: Boolean = true) {
    private val bright = FloatArray(256) { (it / 255f).pow(2f.pow(-tune.light / 100f * .9f)) }
    private val grains = min(1f, 1800f / max(width, height))

    private class Color(var r: Float = 0f, var g: Float = 0f, var b: Float = 0f) {
        fun light() = luma(r, g, b)
        fun times(k: Float) { r *= k; g *= k; b *= k }
        fun clamp() { r = unit(r); g = unit(g); b = unit(b) }

        fun contrast(a: Float) {
            fun one(c: Float) = if (a > 0) mix(c, c * c * (3 - 2 * c), a) else mix(c, .5f + (c - .5f) * .35f, -a)
            r = one(r); g = one(g); b = one(b)
        }

        /** The light stays. */
        fun warm(a: Float) {
            val before = light()
            r *= 1 + .16f * a; g *= 1 + .02f * a; b *= 1 - .18f * a
            val after = light()
            if (after > .0001f) times(before / after)
        }

        fun saturate(a: Float) {
            val l = light()
            val k = 1 + if (a > 0) a * (1.2f - (max(r, max(g, b)) - min(r, min(g, b)))) else a
            r = mix(l, r, k); g = mix(l, g, k); b = mix(l, b, k)
        }
    }

    /** [pixels] are ARGB of whole rows from [top] on, their alpha stays. */
    fun rows(pixels: IntArray, top: Int, rows: Int) {
        if (tune.plain) return
        val c = Color()
        for (y in 0 until rows) {
            val down = (top + y + .5f) / height
            for (x in 0 until width) {
                val at = y * width + x
                val p = pixels[at]
                c.r = bright[p shr 16 and 255]; c.g = bright[p shr 8 and 255]; c.b = bright[p and 255]
                tone(c, (x + .5f) / width, down, x, top + y)
                pixels[at] = (p and 0xff000000.toInt()) or ((c.r * 255).roundToInt() shl 16) or ((c.g * 255).roundToInt() shl 8) or (c.b * 255).roundToInt()
            }
        }
    }

    private fun tone(c: Color, across: Float, down: Float, x: Int, y: Int) {
        if (tune.shadows != 0) {
            val l = c.light()
            val a = tune.shadows / 100f
            val dark = 1 - l
            if (l > .0001f) c.times(1 + (if (a > 0) 1.6f else .9f) * a * dark * dark * dark)
        }
        if (tune.highlights != 0) {
            val l = c.light()
            if (l > .0001f) c.times(1 + tune.highlights / 100f * .9f * l * l * (1 - l))
        }
        c.clamp()
        if (tune.warmth != 0) c.warm(tune.warmth / 100f)
        if (tune.contrast != 0) { c.clamp(); c.contrast(tune.contrast / 100f * .8f) }
        if (tune.saturation != 0) c.saturate(tune.saturation / 100f)
        c.clamp()
        val edge = sqrt((across - .5f) * (across - .5f) + (down - .5f) * (down - .5f)) * 1.41421f
        if (tune.tint != Tint.NONE) look(c, edge, x, y)
        if (tune.corners != 0) c.times(1 - tune.corners / 100f * .9f * smooth(.3f, 1.05f, edge))
        c.clamp()
    }

    private fun look(c: Color, edge: Float, x: Int, y: Int) {
        val t = tune.tint
        val r = c.r
        val g = c.g
        val b = c.b
        if (t.gray) c.light().let { c.r = it; c.g = it; c.b = it }
        if (t.warmth != 0f) c.warm(t.warmth)
        c.clamp()
        c.contrast(t.contrast)
        c.saturate(t.saturation)
        val l = c.light()
        c.r += t.low.r * (1 - l) + t.high.r * l
        c.g += t.low.g * (1 - l) + t.high.g * l
        c.b += t.low.b * (1 - l) + t.high.b * l
        c.r = t.fade + c.r * (1 - t.fade); c.g = t.fade + c.g * (1 - t.fade); c.b = t.fade + c.b * (1 - t.fade)
        if (grain && t.grain > 0) {
            val gx = x * grains
            val gy = y * grains
            val n = (noise(gx.toInt(), gy.toInt()) + noise((gx * .5f + 7).toInt(), (gy * .5f + 7).toInt()) - 1) * t.grain * (1 - abs(2 * l - 1) * .6f)
            c.r += n; c.g += n; c.b += n
        }
        if (t.corners > 0) c.times(1 - t.corners * smooth(.35f, 1f, edge))
        val k = tune.strength / 100f
        c.r = mix(r, c.r, k); c.g = mix(g, c.g, k); c.b = mix(b, c.b, k)
    }

    private fun noise(x: Int, y: Int): Float {
        var h = x * 374761393 + y * 668265263
        h = (h xor (h ushr 13)) * 1274126177
        return ((h xor (h ushr 16)) and 0xffff) / 65535f
    }
}

/**
 * What was painted with a finger: a line [r] thick to each side, in parts of the longer side of the photo, through points in parts of its width and height.
 * [ink] is the color of a line that stays on the photo, as "#rrggbb"; an empty one takes away what was painted before it.
 */
data class Line(val r: Float, val points: List<Pair<Float, Float>>, val add: Boolean = true, val ink: String? = null)

/** What stays of a photo: a frame around [x], [y] from its middle, after the photo was turned by [angle] degrees. The longer side of the photo is 1. */
data class Cut(val x: Float, val y: Float, val width: Float, val height: Float)

/** The photo a [Cut] is made of. */
class Leveled(photo: Float, val angle: Float) {
    val width = if (photo >= 1) 1f else photo
    val height = if (photo >= 1) 1 / photo else 1f
    private val s = sin(Math.toRadians(angle.toDouble())).toFloat()
    private val c = cos(Math.toRadians(angle.toDouble())).toFloat()

    fun holds(r: Cut): Boolean {
        for (a in SIDES) for (b in SIDES) {
            val px = r.x + a * r.width / 2
            val py = r.y + b * r.height / 2
            if (abs(px * c + py * s) > width / 2 + LITTLE || abs(py * c - px * s) > height / 2 + LITTLE) return false
        }
        return true
    }

    /** Which place of the photo, in parts of its width and height, is at [x], [y] from the middle after turning. */
    fun place(x: Float, y: Float) = (x * c + y * s) / width + .5f to (y * c - x * s) / height + .5f

    /** The opposite of [place]. */
    fun at(place: Pair<Float, Float>): Pair<Float, Float> {
        val x = (place.first - .5f) * width
        val y = (place.second - .5f) * height
        return x * c - y * s to x * s + y * c
    }

    /** The largest one in the middle with this shape. */
    fun largest(ratio: Float = width / height): Cut {
        val h = min(width / (ratio * c + abs(s)), height / (ratio * abs(s) + c))
        return Cut(0f, 0f, ratio * h, h)
    }

    /** All of the turned photo, with empty corners. */
    val whole get() = Cut(0f, 0f, width * c + height * abs(s), width * abs(s) + height * c)

    /** As close to [to] as it gets without leaving the photo, on the way from [from] that is inside. */
    fun toward(from: Cut, to: Cut): Cut {
        if (holds(to)) return to
        fun at(k: Float) = Cut(mix(from.x, to.x, k), mix(from.y, to.y, k), mix(from.width, to.width, k), mix(from.height, to.height, k))
        var inside = 0f
        var outside = 1f
        repeat(18) { ((inside + outside) / 2).let { if (holds(at(it))) inside = it else outside = it } }
        return at(inside)
    }

    fun move(r: Cut, x: Float, y: Float) = toward(r, r.copy(x = r.x + x)).let { toward(it, it.copy(y = it.y + y)) }

    /** Pulls the corner on the side [sx], [sy] (1 or -1) by so much; the opposite one stays. */
    fun pull(r: Cut, sx: Int, sy: Int, x: Float, y: Float, ratio: Float?): Cut {
        val fixedX = r.x - sx * r.width / 2
        val fixedY = r.y - sy * r.height / 2
        var w = max(LEAST, r.width + sx * x)
        var h = max(LEAST, r.height + sy * y)
        if (ratio != null) {
            w = max(w, h * ratio)
            h = w / ratio
        }
        return toward(r, Cut(fixedX + sx * w / 2, fixedY + sy * h / 2, w, h))
    }

    /** The cut after the angle has changed to this one. */
    fun keep(r: Cut): Cut {
        if (holds(r)) return r
        var small = largest(r.width / r.height)
        if (small.width > r.width) small = small.copy(width = r.width, height = r.height)
        return toward(small, r)
    }

    private companion object {
        const val LITTLE = 1e-4f
        const val LEAST = .04f
        val SIDES = intArrayOf(-1, 1)
    }
}
