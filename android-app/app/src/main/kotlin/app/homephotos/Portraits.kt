package app.homephotos

import android.content.Context
import android.graphics.Bitmap
import android.graphics.BlendMode
import android.graphics.Canvas
import android.graphics.Color
import android.graphics.Matrix
import android.graphics.Paint
import android.graphics.Path
import app.homephotos.core.Beauty
import app.homephotos.core.Finder
import app.homephotos.core.Mesh
import app.homephotos.core.Pixels
import app.homephotos.core.Portrait
import app.homephotos.core.Region
import app.homephotos.core.Skin
import app.homephotos.core.Small
import app.homephotos.core.wide
import kotlin.math.atan2
import kotlin.math.ceil
import kotlin.math.floor
import kotlin.math.hypot
import kotlin.math.max
import kotlin.math.min
import kotlin.math.pow
import kotlin.math.sqrt

/** A face and what is done with it. */
data class Worn(val face: Portrait, val look: Beauty)

private var finder: Finder? = null

/** The faces in the photo. The networks are in the app, nothing is downloaded or sent. */
fun portraits(context: Context, photo: Bitmap, stop: () -> Boolean): List<Portrait>? = synchronized(Worn::class) {
    val f = finder ?: Finder(context.assets.open("faces/face_detector.tflite").use { it.readBytes() }, context.assets.open("faces/face_landmarks_detector.tflite").use { it.readBytes() }).also { finder = it }
    f.find(Small(IntArray(photo.width * photo.height).also { photo.getPixels(it, 0, photo.width, 0, 0, photo.width, photo.height) }, photo.width, photo.height), stop)
}

private class Whole(val b: Bitmap) : Pixels {
    override val width = b.width
    override val height = b.height
    override fun read(to: IntArray, x: Int, y: Int, width: Int, height: Int) = b.getPixels(to, 0, width, x, y, width, height)
    override fun write(from: IntArray, x: Int, y: Int, width: Int, height: Int) = b.setPixels(from, 0, width, x, y, width, height)
}

/** Changes the faces right in the [photo], which is to be turned by [turn] degrees. What was worked out for a face can stay in [known] for the same photo. */
fun beautify(photo: Bitmap, turn: Int, worn: List<Worn>, known: MutableMap<Portrait, Skin> = mutableMapOf()) {
    val on = worn.filter { !it.look.plain }
    if (on.isEmpty()) return
    val whole = Whole(photo)
    val most = min(MOST, sqrt(ROOM / on.size).toInt())
    // all before the first change, because faces may lie over each other
    val skins = on.map { w -> known.getOrPut(w.face) { skin(whole, turn, w.face, most) } }
    skins.zip(on) { s, w -> s.wear(whole, w.look) }
}

private const val MOST = 768
private const val ROOM = 2_000_000f

private fun skin(photo: Pixels, turn: Int, face: Portrait, most: Int): Skin {
    // from shares of the turned photo to points of the one that is stored
    val to = Matrix().apply {
        postTranslate(-.5f, -.5f)
        postRotate(-turn.toFloat())
        postTranslate(.5f, .5f)
        postScale(photo.width.toFloat(), photo.height.toFloat())
    }
    val v = face.mesh.v.copyOf().also(to::mapPoints)
    val fw = wide { v[2 * it] to v[2 * it + 1] }
    val pad = .22f * fw
    val xs = v.filterIndexed { i, _ -> i % 2 == 0 }
    val ys = v.filterIndexed { i, _ -> i % 2 == 1 }
    val x = floor(xs.min() - pad).toInt().coerceIn(0, photo.width - 8)
    val y = floor(ys.min() - pad).toInt().coerceIn(0, photo.height - 8)
    val r = Region(x, y, min(photo.width, max(x + 8, ceil(xs.max() + pad).toInt())) - x, min(photo.height, max(y + 8, ceil(ys.max() + pad).toInt())) - y, fw)
    val (w, h) = r.small(most)
    val side = turn % 180 != 0
    val into = Matrix().apply { postTranslate(-w / 2f, -h / 2f); postRotate(turn.toFloat()); if (side) postTranslate(h / 2f, w / 2f) else postTranslate(w / 2f, h / 2f) }
    val back = Matrix().also(into::invert)
    // the shapes are drawn upright, some of them know what is up
    val points = FloatArray(v.size) { if (it % 2 == 0) (v[it] - x) * w / r.width else (v[it] - y) * h / r.height }.also(into::mapPoints)
    return Skin.of(photo, r, face, masks(Mesh(points), fw * w / r.width, w, h, back), w, h)
}

// ---- where in a face things are, by the numbers of its points ----
private val OVAL = intArrayOf(10, 338, 297, 332, 284, 251, 389, 356, 454, 323, 361, 288, 397, 365, 379, 378, 400, 377, 152, 148, 176, 149, 150, 136, 172, 58, 132, 93, 234, 127, 162, 21, 54, 103, 67, 109)
private val LIPS = intArrayOf(61, 146, 91, 181, 84, 17, 314, 405, 321, 375, 291, 409, 270, 269, 267, 0, 37, 39, 40, 185)
private val MOUTH = intArrayOf(78, 95, 88, 178, 87, 14, 317, 402, 318, 324, 308, 415, 310, 311, 312, 13, 82, 81, 80, 191)
private val EYES = listOf(intArrayOf(33, 7, 163, 144, 145, 153, 154, 155, 133, 173, 157, 158, 159, 160, 161, 246), intArrayOf(263, 249, 390, 373, 374, 380, 381, 382, 362, 398, 384, 385, 386, 387, 388, 466))
private val BROWS = listOf(intArrayOf(70, 63, 105, 66, 107, 55, 65, 52, 53, 46), intArrayOf(300, 293, 334, 296, 336, 285, 295, 282, 283, 276))
private val UNDER = listOf(intArrayOf(25, 110, 24, 23, 22, 26, 112, 243, 244, 233, 232, 231, 230, 229, 228, 31), intArrayOf(255, 339, 254, 253, 252, 256, 341, 463, 464, 453, 452, 451, 450, 449, 448, 261))
/** The upper lid from its outer corner. */
private val LIDS = listOf(intArrayOf(33, 246, 161, 160, 159, 158, 157, 173, 133), intArrayOf(263, 466, 388, 387, 386, 385, 384, 398, 362))
private val CREASES = listOf(intArrayOf(226, 247, 30, 29, 27, 28, 56, 190, 243), intArrayOf(446, 467, 260, 259, 257, 258, 286, 414, 463))
private val ARCHES = listOf(intArrayOf(226, 225, 224, 223, 222, 221, 221, 189, 243), intArrayOf(446, 445, 444, 443, 442, 441, 441, 413, 463))
private val IRISES = listOf(intArrayOf(468, 469, 470, 471, 472), intArrayOf(473, 474, 475, 476, 477))
private val CHEEKS = listOf(50 to 205, 280 to 425)
private val SIDES = listOf(234, 454)

private class P(val x: Float, val y: Float) {
    fun to(o: P, k: Float) = P(x + (o.x - x) * k, y + (o.y - y) * k)
    fun far(o: P) = hypot(x - o.x, y - o.y)
}

/**
 * Four pictures [w] x [h] with a mask in each color. The first has the lips, the inside of the mouth and the open eyes; then the skin, the
 * places under the eyes and above them; then the cheeks and the whole face; the last one the irises and the line of the lashes.
 */
private fun masks(mesh: Mesh, fw: Float, w: Int, h: Int, turned: Matrix): List<IntArray> {
    val pictures = List(4) { Bitmap.createBitmap(w, h, Bitmap.Config.ARGB_8888).apply { eraseColor(Color.BLACK) } }
    val (lips, skin, cheeks, eyes) = pictures.map { Canvas(it).apply { concat(turned) } }
    fun q(n: Int) = P(mesh.x(n), mesh.y(n))
    fun IntArray.points() = map(::q)
    fun path(l: List<P>) = Path().apply { l.forEachIndexed { i, p -> if (i == 0) moveTo(p.x, p.y) else lineTo(p.x, p.y) }; close() }
    fun paint(c: Int) = Paint(Paint.ANTI_ALIAS_FLAG).apply { color = c; blendMode = if (Color.red(c) + Color.green(c) + Color.blue(c) > 255) BlendMode.MULTIPLY else BlendMode.PLUS }
    fun Canvas.fill(l: List<P>, c: Int, grow: Float = 0f) {
        val p = paint(c)
        drawPath(path(l), p)
        if (grow > 0) drawPath(path(l), p.apply { style = Paint.Style.STROKE; strokeJoin = Paint.Join.ROUND; strokeWidth = 2 * grow * fw })
    }
    lips.fill(LIPS.points(), Color.RED)
    lips.fill(MOUTH.points(), Color.CYAN)       // takes the red away
    lips.fill(MOUTH.points(), Color.GREEN)
    EYES.forEach { lips.fill(it.points(), Color.BLUE) }
    skin.fill(OVAL.points(), Color.RED)
    EYES.forEach { skin.fill(it.points(), Color.CYAN, .012f) }
    BROWS.forEach { skin.fill(it.points(), Color.CYAN, .006f) }
    skin.fill(LIPS.points(), Color.CYAN, .012f)
    cheeks.fill(OVAL.points(), Color.GREEN)
    val size = EYES.map { q(it[0]).far(q(it[8])) }
    for (s in 0..1) {
        if (size[s] < .5f * size[1 - s]) continue           // the far side of a face that looks aside lies on the nose
        skin.fill(UNDER[s].points(), Color.GREEN)
        val lid = LIDS[s].points()
        val top = CREASES[s].points().zip(ARCHES[s].points()) { a, b -> a.to(b, .45f) }
        skin.fill(lid + top.reversed(), Color.BLUE)
        // from the cheek up towards the temple
        val m = q(CHEEKS[s].first).to(q(CHEEKS[s].second), .25f)
        val t = q(SIDES[s])
        val far = m.far(t)
        cheeks.save()
        cheeks.translate(m.x, m.y)
        cheeks.rotate(Math.toDegrees(atan2(t.y - m.y, t.x - m.x).toDouble()).toFloat())
        val rx = min(.12f * fw, far * .62f)
        cheeks.drawOval(far * .12f - rx, -.062f * fw, far * .12f + rx, .062f * fw, paint(Color.RED))
        cheeks.restore()
        // the iris only where the eye is open
        val iris = IRISES[s].points()
        eyes.save()
        eyes.clipPath(path(EYES[s].points()))
        eyes.drawCircle(iris[0].x, iris[0].y, (iris[1].far(iris[3]) + iris[2].far(iris[4])) / 4, paint(Color.RED))
        eyes.restore()
        // the line gets thicker towards the outer corner and a bit behind it
        val mid = q(EYES[s][0]).to(q(EYES[s][8]), .5f)
        val out = lid.mapIndexed { n, p ->
            val l = p.far(mid).takeIf { it > 0 } ?: 1f
            val z = .013f * fw * (1 - n / 8f).pow(.6f)
            P(p.x + (p.x - mid.x) / l * z * .5f, p.y + (p.y - mid.y) / l * z)
        }
        val wing = P(lid[0].x + (lid[0].x - mid.x) * .16f + (out[2].x - lid[2].x), lid[0].y + (lid[0].y - mid.y) * .16f + (out[2].y - lid[2].y) * 1.6f)
        eyes.fill(lid + out.drop(1).reversed() + wing, Color.GREEN)
    }
    return pictures.map { b -> IntArray(w * h).also { b.getPixels(it, 0, w, 0, 0, w, h); b.recycle() } }
}
