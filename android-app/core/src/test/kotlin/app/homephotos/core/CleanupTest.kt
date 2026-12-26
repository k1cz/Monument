package app.homephotos.core

import kotlin.math.abs
import kotlin.math.sin
import kotlin.test.AfterTest
import kotlin.test.Test
import kotlin.test.assertEquals
import kotlin.test.assertFailsWith
import kotlin.test.assertTrue

class CleanupTest {
    private val fake = FakeDevice()
    private val device = Device.plain(fake.port, Credentials("127.0.0.1", 0, "1", "secret", "s"))
    private val db = JdbcDb()
    private val catalog = Catalog(db, "1")
    private val cleanup = Cleanup(device, catalog, db) {}
    private val asked = mutableListOf<Int>()

    @AfterTest
    fun close() = fake.close()

    /** Pictures by the number of the photo: a scene, how much it is moved and whether it is blurred. */
    private val scenes = mutableMapOf<Int, Triple<Int, Int, Boolean>>()

    private fun picture(scene: Int, moved: Int, blurred: Boolean, w: Int = 120, h: Int = 90) = Cleanup.Pixels(IntArray(w * h) { i ->
        val x = i % w + moved
        val y = i / w
        val smooth = 128 + 60 * sin(x / (9.0 + scene)) * sin(y / (7.0 + scene * 2) + scene)
        val v = (smooth + if (blurred) 0 else if ((x / 3 + y / 3) % 2 == 0) 25 else -25).toInt().coerceIn(0, 255)
        (0xff shl 24) or (v shl 16) or (v shl 8) or v
    }, w, h)

    private fun photo(id: Int, second: Int, scene: Int? = null, moved: Int = 0, blurred: Boolean = false, vararg more: Pair<String, Any?>) {
        scene?.let { scenes[id] = Triple(it, moved, blurred) }
        fake.call("photo", id, "2024-05-01 10:00:%02d".format(second), kw = mapOf("width" to 4000, "height" to 3000, "filesize" to 1000 + id, "checksum" to "c$id") + more)
    }

    private fun compare(year: Int? = null) = cleanup.compare(year, { _, _ -> null }, { false }, { _, _ -> }) { bytes ->
        val id = bytes.drop(2).toByteArray().decodeToString().substringBefore(' ').toInt()
        asked += id
        scenes[id]?.let { (scene, moved, blurred) -> picture(scene, moved, blurred) }
    }

    private fun List<Alike>.ids() = map { g -> g.items.map { it.id } }

    @Test
    fun `the measure tells copies, series and other photos apart`() {
        fun look(scene: Int, moved: Int, blurred: Boolean = false) = picture(scene, moved, blurred).let { Look.of(it.argb, it.width, it.height) }
        val a = look(1, 0)
        assertEquals(0, a.differs(look(1, 0), 16))
        assertTrue(a.differs(look(1, 1), 16) in 0..8)
        assertTrue(a.differs(look(6, 40), 16) > 26)
        assertTrue(a.sharp > 0.2 && look(1, 0, true).sharp < 0.2)
        assertTrue(abs(a.ratio - 4.0 / 3) < 1e-9)
    }

    @Test
    fun `photos of one moment are compared once and the best one is kept`() {
        fake.call("jpegs")
        photo(1, 0, 1, more = arrayOf("filesize" to 9000))
        photo(2, 2, 1, 1)
        photo(3, 4, 1, 0, more = arrayOf("width" to 1000, "height" to 750))       // a reduced copy
        photo(4, 40, 6)                                                         // nothing around it
        photo(5, 0, 1, more = arrayOf("user_id" to 2))                              // of another user
        photo(6, 5, 1, 0, true)
        catalog.sync(device)
        assertEquals(0 to 4, cleanup.suggestions(null).let { it.compared to it.comparable })
        compare()
        assertEquals(listOf(6, 3, 2, 1), asked)      // from the newest
        compare()
        assertEquals(4, asked.size)
        val s = cleanup.suggestions(2024)
        assertEquals(4 to 4, s.compared to s.comparable)
        val group = s.copies.single()
        assertEquals(1L, group.items[0].id)
        assertTrue(3L in group.extra && 1L !in group.extra)
        assertEquals(3L, group.items.last().id)
        assertEquals(listOf(6L), s.blurry.map { it.id })
        assertEquals(emptyList(), cleanup.suggestions(2023).copies)
        assertEquals(listOf(2024), cleanup.years())
        assertEquals(9000L, s.sizes[1])

        // what is in an album or a favorite is the one to keep
        Actions(device, catalog).createAlbum("A", listOf(3))
        cleanup.suggestions(null).copies.single().let { assertEquals(3L, it.items[0].id); assertEquals(setOf(1L, 2L, 6L), it.extra) }
    }

    @Test
    fun `same files, screenshots and videos are known without asking the device`() {
        photo(1, 0, more = arrayOf("checksum" to "same"))
        photo(2, 0, more = arrayOf("checksum" to "same"))
        photo(3, 0, more = arrayOf("filename" to "Screenshot_20240501.jpg"))
        photo(4, 0, more = arrayOf("filename" to "IMG_1.PNG", "width" to 1170, "height" to 2532))
        photo(5, 0, more = arrayOf("type" to 2, "filesize" to 70))
        photo(6, 0, more = arrayOf("type" to 2, "filesize" to 9_000_000))
        catalog.sync(device)
        val s = cleanup.suggestions(null)
        assertEquals(listOf(listOf(2L, 1L)), s.copies.ids())
        assertTrue(s.copies[0].same)
        assertEquals(setOf(3L, 4L), s.screenshots.map { it.id }.toSet())
        assertEquals(listOf(6L, 5L), s.videos.map { it.id })
        assertEquals(emptyList(), asked)
    }

    @Test
    fun `comparing ends with the first failure and goes on later`() {
        fake.call("jpegs")
        repeat(4) { photo(it + 1, it, 1) }
        catalog.sync(device)
        fake.set("fail_next" to 1)
        assertFailsWith<DeviceException> { compare() }
        assertEquals(0, cleanup.suggestions(null).compared)
        device.wake()
        var n = 0
        cleanup.compare(null, { _, _ -> null }, { n++ == 2 }, { _, _ -> }) { null }     // no thumbnail can be read, and it is stopped after two
        assertEquals(2, cleanup.suggestions(null).compared)
        assertEquals(emptyList(), cleanup.suggestions(null).copies)
    }

    @Test
    fun `guessed faces are confirmed or refused and the photo of a person changes`() {
        (1..5).forEach { fake.call("photo", it, "2020-05-0$it 10:00:00") }
        fake.call("person", 50, "Alena")
        fake.call("face", 900, listOf(1), 50, 1)
        fake.call("face", 901, listOf(2, 3), 50, 0)
        fake.call("face", 902, listOf(4), 50, 0)
        catalog.sync(device)
        assertEquals(2, catalog.people().single().guessed)
        val faces = catalog.guesses(50)
        assertEquals(listOf(901L to 2, 902L to 1), faces.map { it.id to it.count })
        assertEquals(listOf(.3f, .2f, .25f, .3f), faces[0].box.run { listOf(x, y, width, height) })
        val actions = Actions(device, catalog)
        actions.reviewFaces(50, emptyList(), listOf(902))
        assertEquals(1L to 1, catalog.people().single().let { it.count to it.guessed })     // nothing else has changed
        actions.reviewFaces(50, listOf(901), emptyList())
        assertEquals(emptyList(), catalog.guesses(50))
        assertEquals(3L to 0, catalog.people().single().let { it.count to it.guessed })
        val version = catalog.people().single().version
        actions.personPhoto(50, 3)
        assertTrue(catalog.people().single().version > version)

        // Somebody of whom the device has only a guess: there is no sure face to send along.
        fake.call("person", 51, "Bořek")
        fake.call("face", 903, listOf(5), 51, 0)
        catalog.sync(device)
        actions.notPerson(51, 903, 5)
        assertEquals(emptyList(), catalog.guesses(51))
    }

    @Test
    fun `drawings are told by their colors`() {
        val white = 0xFFFFFFFF.toInt()
        assertEquals(1f, sameColors(IntArray(100) { white }))
        assertEquals(0f, sameColors(IntArray(0)))
        assertTrue(sameColors(IntArray(1000) { if (it % 4 == 0) it * 7919 else white }) > DRAWN)
        assertTrue(sameColors(IntArray(1000) { it * 7919 * 31 }) < 0.1f)
    }

    @Test
    fun `motion photo is not thrown away in favor of a still`() {
        fake.call("jpegs")
        photo(1, 0, 1, more = arrayOf("filesize" to 9000, "width" to 4080))
        photo(2, 1, 1)
        photo(3, 2, 1, 0, more = arrayOf("width" to 1000, "height" to 750))      // a reduced copy, but with a video
        catalog.sync(device)
        compare()
        val motions = Motions(device, catalog, db)
        fun group() = cleanup.suggestions(null).copies.single().let { g -> g.items[0].id to g.extra }
        assertEquals(1L to setOf(2L, 3L), group())
        motions.add(listOf(3))
        assertEquals(1L to setOf(2L), group())
        motions.add(listOf(2))      // the kept one has a video too
        assertEquals(2L to setOf(1L, 3L), group())
    }
}
