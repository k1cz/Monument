package app.homephotos.core

import java.io.ByteArrayOutputStream
import java.nio.ByteBuffer
import java.nio.ByteOrder
import kotlin.test.AfterTest
import kotlin.test.Test
import kotlin.test.assertContentEquals
import kotlin.test.assertEquals
import kotlin.test.assertFailsWith

private val PLAIN = byteArrayOf(-1, -40, -1, -37) + ByteArray(60) { 7 } + byteArrayOf(-1, -39)

private fun box(kind: String, body: ByteArray) = ByteBuffer.allocate(8).putInt(body.size + 8).put(kind.toByteArray()).array() + body
private fun numbers(vararg n: Int, order: ByteOrder = ByteOrder.LITTLE_ENDIAN) = ByteBuffer.allocate(4 * n.size).order(order).apply { n.forEach(::putInt) }.array()

private fun mp4(size: Int = 3000) = box("ftyp", "mp42isommp42".toByteArray()) + box("mdat", bytes(5, size))

/** The list Samsung puts at the end. */
private fun sef(vararg records: Triple<Int, String, ByteArray>): ByteArray {
    val blocks = records.map { (kind, name, data) -> numbers(kind shl 16, name.length) + name.toByteArray() + data }
    var back = blocks.sumOf { it.size }
    var list = "SEFH".toByteArray() + numbers(107, records.size)
    blocks.forEachIndexed { n, b -> list += numbers(records[n].first shl 16, back, b.size); back -= b.size }
    return blocks.fold(ByteArray(0)) { a, b -> a + b } + list + numbers(list.size) + "SEFT".toByteArray()
}

private val UTC = Triple(0x0a01, "Image_UTC_Data", "1754039250293".toByteArray())
private fun samsung(video: ByteArray) = PLAIN + sef(UTC, Triple(0x0a33, "MotionPhoto_AutoPlay", mp4(2000)), Triple(0x0a30, "MotionPhoto_Data", video))
private fun pointer(at: Int, size: Int) = Triple(0x0a30, "MotionPhoto_Data", "mpv2".toByteArray() + numbers(at, size, order = ByteOrder.BIG_ENDIAN))

private fun google(video: ByteArray, after: Int = 0, text: String? = null): ByteArray {
    val xmp = "http://ns.adobe.com/xap/1.0/\u0000" + (text ?: """<rdf:Description GCamera:MotionPhoto="1"><rdf:li><Container:Item Item:Semantic="Primary" Item:Padding="0"/></rdf:li>
        <rdf:li><Container:Item Item:Semantic="MotionPhoto" Item:Length="${video.size}"/></rdf:li><rdf:li><Container:Item Item:Semantic="X" Item:Length="$after"/></rdf:li>""")
    return PLAIN.copyOf(2) + byteArrayOf(-1, -31, (xmp.length + 2 shr 8).toByte(), (xmp.length + 2).toByte()) + xmp.toByteArray() + PLAIN.drop(2) + video + ByteArray(after) { 3 }
}

private fun heic(video: ByteArray, listed: Boolean): ByteArray {
    val front = box("ftyp", "heic0000mif1heic".toByteArray()) + box("mdat", bytes(1, 500)) + box("meta", ByteArray(80))
    return front + box("mpvd", video) + if (listed) box("sefd", sef(UTC, pointer(front.size + 8, video.size))) else ByteArray(0)
}

class MotionTest {
    private var reads = 0
    private fun find(raw: ByteArray) = findClip(raw.size.toLong()) { at, size -> reads++; raw.copyOfRange(at.toInt(), minOf(raw.size, at.toInt() + size)) }
        ?.let { raw.copyOfRange(it.at.toInt(), (it.at + it.size).toInt()) }

    @Test
    fun `video is found in every known kind of file`() {
        val v = mp4()
        for ((name, raw) in listOf("samsung" to samsung(v), "large" to samsung(mp4(100_000)), "heic" to heic(v, true), "heic without a list" to heic(v, false), "google" to google(v),
            "more after it" to google(v, 700), "older" to google(v, text = """<x GCamera:MicroVideo="1" GCamera:MicroVideoOffset="${v.size}">"""),
            "pointer" to PLAIN + v + sef(UTC, pointer(PLAIN.size, v.size)))) {
            assertContentEquals(if (name == "large") mp4(100_000) else v, find(raw), name)
        }
    }

    @Test
    fun `other files have none`() {
        val v = mp4()
        reads = 0
        assertEquals(null, find(PLAIN + ByteArray(3)))
        assertEquals(1, reads)      // the end is enough
        for ((name, raw) in listOf("list only" to PLAIN + sef(UTC), "not a video" to PLAIN + sef(Triple(0x0a30, "MotionPhoto_Data", bytes(2, 5000))), "clip only" to PLAIN + sef(Triple(0x0a33, "MotionPhoto_AutoPlay", v)),
            "cut" to samsung(v).dropLast(2000).toByteArray(), "description only" to google(v).dropLast(v.size).toByteArray(), "bad pointer" to PLAIN + sef(pointer(-5, 1 shl 30)),
            "damaged list" to PLAIN + "SEFH".toByteArray() + ByteArray(40) { -1 } + numbers(44) + "SEFT".toByteArray(), "end only" to ByteArray(80) + "SEFT".toByteArray(),
            "cut heic" to heic(v, false).copyOf(300), "empty" to ByteArray(0))) assertEquals(null, find(raw), name)
    }

    private val fake = FakeDevice()
    private val device = Device.plain(fake.port, Credentials("127.0.0.1", 0, "1", "secret", "s"))
    private val db = JdbcDb()
    private val catalog = Catalog(db, "1")
    private val motions = Motions(device, catalog, db)

    @AfterTest
    fun close() = fake.close()

    private fun photo(id: Int, raw: ByteArray, vararg more: Pair<String, Any?>) {
        fake.call("hold_file", id, raw.toHexString())
        fake.call("photo", id, "2024-05-01 10:00:0$id", kw = mapOf("camera_id" to 1, "filesize" to raw.size, "checksum" to "c$id") + more)
    }
    private val reading get() = fake.call("reads").content.toInt()

    @Test
    fun `photo on the device is checked once and its video is read`() {
        val video = mp4(600_000)
        fake.call("add", "Camera", listOf(mapOf("id" to 1, "display_name" to "Samsung Galaxy S25 Ultra"), mapOf("id" to 2, "display_name" to "Canon EOS 80D")))
        photo(1, samsung(video))
        photo(2, ByteArray(600_000) + byteArrayOf(-1, -39))
        photo(3, samsung(video), "camera_id" to 2)
        photo(4, samsung(video), "filesize" to 700_000)      // not the file the catalog speaks about
        photo(5, samsung(video), "taken_at" to 1_335_866_400)
        catalog.sync(device)
        assertEquals(listOf(true, true, false, true, false), (1L..5).map(motions::unknown))
        assertEquals(0, reading)
        assertEquals(listOf(true, false, false), (1L..3).map(motions::check))
        val asked = reading
        assertEquals(listOf(true, false), (1L..2).map(motions::check))
        assertEquals(asked, reading)
        assertFailsWith<DeviceException> { motions.check(4) }
        assertEquals(true, motions.unknown(4))
        assertEquals(listOf(1L), catalog.items(Shelf.Library).filter { it.moving }.map { it.id })
        val to = java.io.File.createTempFile("clip", null)
        motions.load(1, motions.clip(1)!!, to) {}
        assertContentEquals(video, to.readBytes())

        // what Studio has found is taken over, and another file under the same number is a new question
        assertEquals(true, motions.add(listOf(1, 3, 99)))
        assertEquals(false, motions.add(listOf(1, 3)))
        assertEquals(true, catalog.item(3)!!.moving)
        photo(1, samsung(video), "checksum" to "other")
        catalog.sync(device)
        assertEquals(true, motions.unknown(1))
        assertEquals(false, catalog.item(1)!!.moving)
    }

    @Test
    fun `portrait on the device gives its depth and the picture without blur`() {
        fake.call("add", "Camera", listOf(mapOf("id" to 1, "display_name" to "Samsung Galaxy S25 Ultra"), mapOf("id" to 2, "display_name" to "Canon EOS 80D")))
        val p = portrait(held = 6)
        photo(1, p.raw)
        photo(2, p.raw, "camera_id" to 2)
        photo(3, samsung(mp4()))
        photo(4, p.raw, "filesize" to 700_000)
        catalog.sync(device)
        val deep = motions.deep(1)!!
        assertEquals(36 to 64, deep.depth.width to deep.depth.height)
        assertContentEquals(p.plain, motions.plain(1, deep))
        val asked = reading
        assertEquals(null, motions.deep(2))
        assertEquals(asked, reading)
        assertEquals(null, motions.deep(3))
        assertEquals(asked + 1, reading)        // an ordinary photo costs one look
        assertFailsWith<DeviceException> { motions.deep(4) }
    }

    @Test
    fun `video follows a photo turned on the device`() {
        photo(1, PLAIN)
        photo(2, PLAIN)
        fake.call("turned", 2, 90)
        catalog.sync(device)
        assertEquals(listOf(null, 90), (1L..2).map(motions::turn))
    }

    @Test
    fun `video in a photo of the phone is copied out`() {
        val file = MemoryFile("a", "a.jpg", samsung(mp4(90_000)))
        val out = ByteArrayOutputStream()
        file.copy(file.clip()!!, out)
        assertContentEquals(mp4(90_000), out.toByteArray())
        assertEquals(null, MemoryFile("b", "b.jpg", PLAIN).clip())
    }
}
