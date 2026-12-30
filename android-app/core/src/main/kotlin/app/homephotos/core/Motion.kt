package app.homephotos.core

import java.io.ByteArrayOutputStream
import java.io.File
import java.io.IOException
import java.io.OutputStream
import java.nio.ByteBuffer
import java.nio.ByteOrder

/** Where in the file of a motion photo its short video lies. */
data class Clip(val at: Long, val size: Long)

internal const val LIST_ROOM = 65_536          // the list of Samsung is always at the very end
internal const val HEAD_ROOM = 131_072         // the description follows EXIF, which has at most 64 kB
private const val WHOLE_VIDEO = 0x0a30
private const val SHORTEST = 1024        // a shorter record is not a video, only a pointer to it
private const val XMP = "http://ns.adobe.com/xap/1.0/"

internal fun ByteArray.word(at: Int) = String(this, at, 4, Charsets.ISO_8859_1)
internal fun ByteArray.little(at: Int) = ByteBuffer.wrap(this).order(ByteOrder.LITTLE_ENDIAN).getInt(at).toLong() and 0xFFFFFFFF
private fun ByteArray.big(at: Int) = ByteBuffer.wrap(this).getInt(at).toLong() and 0xFFFFFFFF

/**
 * Finds the video in a photo of [size] bytes, null when there is none. Mostly one look at the end of the file is enough. The same rules as in
 * Monument Studio (motion.py): the list that Samsung puts at the end of JPEG and HEIC, then the description by Google and the box in HEIC.
 */
fun findClip(size: Long, read: (Long, Int) -> ByteArray): Clip? {
    if (size < 64) return null
    val first = maxOf(0, size - LIST_ROOM)
    val tail = read(first, (size - first).toInt())
    fun video(c: Clip) = c.takeIf { it.at >= 0 && it.size > 12 && it.at + it.size <= size && read(it.at, 12).run { this.size == 12 && word(4) == "ftyp" } }
    val records = records(first, tail, WHOLE_VIDEO)?.mapNotNull { (_, place) ->
        val (at, long) = place
        val head = if (at >= first) tail.copyOfRange((at - first).toInt(), (at - first).toInt() + 8) else read(at, 8)
        val skip = if (head.size == 8) 8 + head.little(4) else long      // before the data there is the kind and the name of the record
        if (skip < long) Clip(at + skip, long - skip) else null
    }
    for (c in records.orEmpty()) {
        if (c.size >= SHORTEST) video(c)?.let { return it }
        else if (c.size == 12L && c.at >= first) {
            val at = (c.at - first).toInt()
            if (tail.word(at) == "mpv2") video(Clip(tail.big(at + 4), tail.big(at + 8)))?.let { return it }
        }
    }
    // an ordinary JPEG ends with its mark, and then there is no need to read its beginning
    val end = tail.indexOfLast { it != 0.toByte() }
    if (records == null && end > 0 && tail[end - 1] == 0xff.toByte() && tail[end] == 0xd9.toByte()) return null
    val head = read(0, 12)
    return when {
        head[0] == 0xff.toByte() && head[1] == 0xd8.toByte() -> described(size, read(0, minOf(size, HEAD_ROOM.toLong()).toInt()))
        head.word(4) == "ftyp" -> boxed(size, read)
        else -> null
    }?.let(::video)
}

/** Records of these [kinds] in the list of Samsung, with their kind; null when the file has no such list. The [tail] begins at [first]. */
internal fun records(first: Long, tail: ByteArray, vararg kinds: Int): List<Pair<Int, Clip>>? {
    if (tail.size < 20 || tail.word(tail.size - 4) != "SEFT") return null
    val length = tail.little(tail.size - 8)
    if (length < 12 || length > tail.size - 8) return null
    val top = tail.size - 8 - length.toInt()
    if (tail.word(top) != "SEFH") return null
    val count = tail.little(top + 8)
    if (12 + 12 * count > length) return null
    return (0 until count.toInt()).mapNotNull { n ->
        val row = top + 12 + 12 * n
        val back = tail.little(row + 4)
        val long = tail.little(row + 8)
        val kind = (tail.little(row) ushr 16).toInt()
        if (kind !in kinds || back > first + top || long > back || long < 8) null else kind to Clip(first + top - back, long)
    }
}

/** By the description of Google at the beginning of a JPEG: the parts follow the picture one after another up to the end of the file. */
private fun described(size: Long, head: ByteArray): Clip? {
    val all = String(head, Charsets.ISO_8859_1)
    val at = all.indexOf(XMP)
    if (at < 4) return null
    val text = all.substring(at, minOf(all.length, at - 2 + (head[at - 2].toInt() and 255 shl 8) + (head[at - 1].toInt() and 255)))
    fun value(name: String, where: String) = Regex("""\b$name\s*(?:=\s*["']|>)\s*([^"'<]*)""").find(where)?.groupValues?.get(1)?.trim().orEmpty()
    fun number(name: String, where: String) = value(name, where).toLongOrNull()?.takeIf { it > 0 } ?: 0
    if (value("GCamera:MotionPhoto", text) == "1") {
        var left = 0L
        for (item in text.split(Regex("""<rdf:li\b""")).drop(1).asReversed()) {
            left += number("Item:Length", item) + number("Item:Padding", item)
            if (value("Item:Semantic", item) == "MotionPhoto") return Clip(size - left, number("Item:Length", item))
        }
    }
    val left = number("GCamera:MicroVideoOffset", text)     // the older way
    return if (value("GCamera:MicroVideo", text) == "1" && left > 0) Clip(size - left, left) else null
}

/** The content of the box "mpvd" in HEIC. */
private fun boxed(size: Long, read: (Long, Int) -> ByteArray): Clip? {
    var at = 0L
    repeat(16) {
        val head = if (at + 16 <= size) read(at, 16) else return null
        if (head.size < 16) return null
        var long = head.big(0)
        var skip = 8
        if (long == 1L) {
            long = ByteBuffer.wrap(head).getLong(8)
            skip = 16
        } else if (long == 0L) long = size - at
        if (head.word(4) == "mpvd" && long > skip) return Clip(at + skip, minOf(long, size - at) - skip)
        if (long < 8) return null
        at += long
    }
    return null
}

fun LocalFile.clip(): Clip? = findClip(size) { at, length -> open().use { it.skipFully(at); it.fill(length) } }

/**
 * Which photos on the device are motion photos. The device does not mark them, so a photo is checked when it is opened, by the end of its
 * original, and the answer is kept. The library is never searched from the phone, Studio on the computer can do that and tell.
 */
class Motions(private val device: Device, private val catalog: Catalog, private val db: Db) {
    private class Known(val video: Boolean, val size: Long, val name: String, val taken: Long, val sum: String, val camera: String, val moving: Boolean?)

    private fun row(id: Long) = db.query("SELECT c.type, c.filesize, c.filename, c.taken_at, COALESCE(c.checksum,''), COALESCE(k.display_name, k.model), m.moving " +
        "FROM c_content c LEFT JOIN c_camera k ON k.id=c.camera_id LEFT JOIN b_motion m ON m.id=c.id AND m.sum=COALESCE(c.checksum,'') WHERE c.id=?", id) {
        Known(it.long(0) == 2L, it.long(1) ?: 0, it.text(2).orEmpty(), it.long(3) ?: 0, it.text(4).orEmpty(), it.text(5).orEmpty(), it.long(6)?.let { m -> m == 1L })
    }.firstOrNull()

    private val Known.able get() = !video && size >= SMALLEST && name.substringAfterLast('.').lowercase() in KINDS && (taken <= 86_400 || taken >= SINCE) && PHONES.containsMatchIn(camera)

    /** Could this be a motion photo, and nobody has checked it yet? */
    fun unknown(id: Long) = row(id)?.let { it.moving == null && it.able } == true

    /** Reads the end of the original unless the answer is known already. */
    fun check(id: Long): Boolean {
        val r = row(id) ?: return false
        return r.moving ?: (r.able && (findClip(r.size, reader(id, r.size)) != null).also { learn(id, r.sum, it) })
    }

    private fun learn(id: Long, sum: String, moving: Boolean) = db.exec("INSERT OR REPLACE INTO b_motion VALUES(?,?,?)", id, sum, if (moving) 1 else 0)

    /** Those found by Studio. True when some of them are new here. */
    fun add(ids: Collection<Long>): Boolean = db.tx {
        ids.count { id -> row(id)?.takeIf { it.moving != true }?.let { learn(id, it.sum, true) } != null } > 0
    }

    /** The video from the photo, null when there is none. */
    fun clip(id: Long): Clip? = row(id)?.let { r -> findClip(r.size, reader(id, r.size)).also { learn(id, r.sum, it != null) } }

    fun load(id: Long, clip: Clip, to: File, stop: () -> Boolean = { false }, pause: (Long) -> Unit = Thread::sleep) =
        to.outputStream().use { device.download(id, it, stop = stop, pause = pause, only = clip) }

    /** What a portrait from a Samsung phone has besides the picture. Other photos cost one look at the end of the file, or nothing. */
    fun deep(id: Long): Deep? = row(id)?.takeIf { !it.video && it.name.substringAfterLast('.').lowercase() in JPEGS && SAMSUNG.containsMatchIn(it.camera) }?.let { findDeep(it.size, reader(id, it.size)) }

    /** The picture before the phone blurred it. */
    fun plain(id: Long, deep: Deep, stop: () -> Boolean = { false }): ByteArray = ByteArrayOutputStream(deep.plain.size.toInt()).also { device.download(id, it, stop = stop, only = deep.plain) }.toByteArray()

    /** How many degrees clockwise the photo was turned on the device, where its video stays as it was; null when it was not edited. */
    fun turn(id: Long): Int? = if (db.long("SELECT 1 FROM c_content WHERE id=? AND COALESCE(edited,0)<>0", id) == null) null else device.rotation(id) ?: 0

    /** The beginning of the original with the settings of the camera. */
    fun head(id: Long): ByteArray = row(id)?.let { reader(id, it.size)(0, minOf(it.size, LIST_ROOM.toLong()).toInt()) } ?: ByteArray(0)

    private fun reader(id: Long, size: Long) = { from: Long, length: Int ->
        device.piece(id, from, length) { input, start, total ->
            if (start != from || total != size) throw DeviceException("The original is not the one from the catalog")
            input.fill(length)
        }
    }

    companion object {
        private const val SMALLEST = 500_000L       // a smaller file has no room for a video
        private const val SINCE = 1_420_070_400L    // 2015, older phones did not make them
        private val KINDS = setOf("jpg", "jpeg", "heic", "heif")
        private val JPEGS = setOf("jpg", "jpeg")
        private val SAMSUNG = Regex("samsung|galaxy|sm-", RegexOption.IGNORE_CASE)
        private val PHONES = Regex("samsung.*(galaxy|sm-)|google|pixel|xiaomi|redmi|poco|oneplus|oppo|realme|honor|huawei|vivo|motorola|moto|nothing", RegexOption.IGNORE_CASE)
    }
}

/** Copies the video out of a photo in the phone. */
fun LocalFile.copy(clip: Clip, to: OutputStream) = open().use { input ->
    input.skipFully(clip.at)
    val buffer = ByteArray(1 shl 16)
    var left = clip.size
    while (left > 0) {
        val n = input.read(buffer, 0, minOf(left, buffer.size.toLong()).toInt())
        if (n < 0) throw IOException("The file ended early")
        to.write(buffer, 0, n)
        left -= n
    }
}
