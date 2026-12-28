package app.homephotos.core

import kotlin.math.abs
import kotlin.math.ln

/**
 * A face in a photo. [name] is null when nobody knows who it is, [sure] is false while the device only guesses.
 * [elsewhere] is the number of other photos in which the device sees the same face: a new name changes them all.
 * [box] is in parts of the width and height of the photo as it is shown; null when its place is not known.
 */
class Who(val face: Long, val person: Long?, val name: String?, val sure: Boolean, val elsewhere: Int, val box: Box?)

class Box(val x: Float, val y: Float, val width: Float, val height: Float) {
    /** Where the box is after the photo was turned clockwise. */
    fun turned(degrees: Int): Box = when (Math.floorMod(degrees, 360)) {
        90 -> Box(1 - y - height, x, height, width)
        180 -> Box(1 - x - width, 1 - y - height, width, height)
        270 -> Box(y, 1 - x - width, height, width)
        else -> this
    }
}

/** Faces of one photo and its true width to height. */
class Marks(val faces: List<Who>, val ratio: Float)

/**
 * Who is who in a photo. The device keeps the places of faces from the time it looked for them. Whether it moves them when a photo is
 * turned later is not known for certain, so it is judged from the shape: a face is taller than wide.
 */
class Faces(private val device: Device, private val catalog: Catalog) {
    private class Shape(val width: Long, val height: Long, val edited: Boolean)

    /** Has the device found any faces there? Only looks into the catalog. */
    fun any(photo: Long) = catalog.marks(photo).isNotEmpty()

    /** The middle of all faces, from the catalog only. Null when there is none, or when the photo was edited and they may be elsewhere. */
    fun middle(photo: Long): Pair<Float, Float>? {
        if (catalog.db.query("SELECT edited FROM c_content WHERE id=?", photo) { it.long(0) ?: 0 }.firstOrNull() != 0L) return null
        val boxes = catalog.marks(photo).mapNotNull { it.box }.ifEmpty { return null }
        return (boxes.minOf { it.x } + boxes.maxOf { it.x + it.width }) / 2 to (boxes.minOf { it.y } + boxes.maxOf { it.y + it.height }) / 2
    }

    /** Asks the device only when the photo was edited, and then just for the description of the change. */
    fun of(photo: Long): Marks? {
        val shape = catalog.db.query("SELECT width, height, edited FROM c_content WHERE id=?", photo) {
            Shape(it.long(0) ?: 0, it.long(1) ?: 0, (it.long(2) ?: 0) != 0L)
        }.firstOrNull() ?: return null
        val raw = catalog.marks(photo)
        val ratio = if (shape.width > 0 && shape.height > 0) shape.width.toFloat() / shape.height else return Marks(raw.map { it.at(null) }, 1f)
        if (!shape.edited || raw.none { it.box != null }) return Marks(raw, ratio)
        val turned = try {
            device.rotation(photo)
        } catch (_: DeviceException) {
            null
        }
        return Marks(raw.map { m -> m.at(if (turned == null) null else if (turned == 0 || moved(raw, ratio, turned)) m.box else m.box?.turned(turned)) }, ratio)
    }

    private fun Who.at(box: Box?) = Who(face, person, name, sure, elsewhere, box)

    /** Has the device moved the boxes along with the turned photo? */
    private fun moved(faces: List<Who>, ratio: Float, turned: Int): Boolean {
        val all = catalog.editedShapes()
        val share = all.count { (r, w, h) -> upright(r, w, h) }.toFloat() / maxOf(1, all.size)
        if (all.size >= ENOUGH && share > 0.8f) return true
        if (all.size >= ENOUGH && share < 0.2f) return false
        // Upside down the shape says nothing. The boxes stay where they were unless other photos show the opposite.
        return turned % 180 != 0 && faces.mapNotNull { it.box }.let { l -> 2 * l.count { upright(ratio, it.width, it.height) } > l.size }
    }

    /**
     * An upright face is about 0.8 as wide as tall, one lying on its side the other way round. Is the box closer to an upright face in the
     * photo as it is now, or to a lying one in the photo before a quarter turn?
     */
    private fun upright(ratio: Float, width: Float, height: Float) = abs(ln(width * ratio / height / SHAPE)) < abs(ln(width / ratio / height * SHAPE))

    companion object {
        private const val SHAPE = 0.8f
        private const val ENOUGH = 10
    }
}

/** Faces as the catalog has them, from the left. */
private fun Catalog.marks(photo: Long): List<Who> = db.query(
    "SELECT f.id, p.id, p.name, f.status, fc.posx, fc.posy, fc.width, fc.height, (SELECT COUNT(DISTINCT o.content_id) FROM c_facecontent o " +
        "JOIN c_content c ON c.id=o.content_id AND c.type>0 AND c.deleted_at IS NULL WHERE o.face_id=+f.id AND o.content_id<>fc.content_id) " +
        "FROM c_facecontent fc JOIN c_face f ON f.id=fc.face_id LEFT JOIN c_person p ON p.id=f.person_id AND p.name<>'' AND f.status IN (0,1) " +
        "WHERE fc.content_id=? ORDER BY fc.posx, f.id", photo) {
    fun part(i: Int) = ((it.double(i) ?: 0.0) / 10_000).toFloat()
    val box = Box(part(4), part(5), part(6), part(7)).takeIf { b -> b.width > 0 && b.height > 0 }
    Who(it.long(0)!!, it.long(1), it.text(2), it.long(3) == 1L, (it.long(8) ?: 0).toInt(), box)
}.distinctBy { it.face }

/** Faces in edited photos: width to height of the photo, then width and height of the box. */
private fun Catalog.editedShapes(): List<Triple<Float, Float, Float>> = db.query(
    "SELECT c.width, c.height, fc.width, fc.height FROM c_content c JOIN c_facecontent fc ON fc.content_id=c.id " +
        "WHERE c.edited<>0 AND c.type=1 AND c.width>0 AND c.height>0 AND fc.width>0 AND fc.height>0") {
    Triple(it.long(0)!!.toFloat() / it.long(1)!!, it.double(2)!!.toFloat(), it.double(3)!!.toFloat())
}

private const val EDITS = "X-Monument-Edits"

/** How the device has turned the photo. Null when it was not edited, or was changed in another way too: cropping moves faces as well. */
internal fun Device.rotation(photo: Long): Int? {
    val path = "content/$photo?size=orig"
    // An answer with a part of the file may come without the description, then the whole one is begun and left.
    val header = header(path, EDITS, "bytes=0-0") ?: header(path, EDITS, null)
    return header?.let(Turner::rotation)
}
