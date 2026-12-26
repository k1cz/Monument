package app.homephotos.core

import java.nio.file.Files
import kotlin.test.AfterTest
import kotlin.test.Test
import kotlin.test.assertContentEquals
import kotlin.test.assertEquals
import kotlin.test.assertFailsWith
import kotlin.test.assertNull
import kotlin.test.assertTrue

class EditsTest {
    private val fake = FakeDevice()
    private val device = Device.plain(fake.port, Credentials("127.0.0.1", 0, "1", "secret", "s"))
    private val db = JdbcDb()
    private val catalog = Catalog(db, "1")
    private val safe = Files.createTempDirectory("safe").toFile()
    private val drawn = mutableListOf<Int>()
    private val turner = Turner(device, catalog, safe, {}) { jpeg, by ->
        drawn += by
        Turned(jpeg + by.toByte(), 40, 30)
    }
    private val redate = Redate(device, catalog, db) {}

    @AfterTest
    fun close() {
        fake.close()
        safe.deleteRecursively()
    }

    private fun fill() {
        fake.call("jpegs")
        fake.call("photo", 1, "2020-05-01 10:00:00")
        fake.call("photo", 2, "2020-05-02 10:00:00", kw = mapOf("user_id" to 2))
        fake.call("photo", 3, "2020-05-03 10:00:00", kw = mapOf("type" to 2))
        fake.call("photo", 4, "", kw = mapOf("filename" to "IMG_20190704_120000.jpg"))
        catalog.sync(device)
    }

    private fun rotation(id: Int) = fake.call("rotation", id).content.toInt()
    private fun fails(id: Long) = assertFailsWith<EditFailed> { turner.turn(id, 90) }.problem

    @Test
    fun `turning goes on from how the photo is turned and back to the original`() {
        fill()
        val version = catalog.version(1)
        turner.turn(1, 90)
        assertEquals(90, rotation(1))
        assertTrue(catalog.version(1) > version)
        turner.turn(1, 90)
        assertEquals(180, rotation(1))
        turner.turn(1, -180)
        assertEquals(0, rotation(1))
        assertEquals(listOf(90, 180), drawn)      // the way back needs no new picture
        assertEquals(emptyList(), safe.list()!!.toList())
    }

    @Test
    fun `the original comes with how much it has to be turned`() {
        fill()
        val file = safe.resolve("original")
        assertEquals(0, turner.original(1, file) { false })
        val before = file.readBytes()
        turner.turn(1, 90)
        catalog.sync(device)
        assertEquals(90, turner.original(1, file) { false })
        assertContentEquals(before, file.readBytes())
    }

    @Test
    fun `photos that must not be turned stay as they are`() {
        fill()
        assertEquals(Problem.NOT_ALLOWED, fails(2))
        assertEquals(Problem.NOT_ALLOWED, fails(3))
        fake.call("crop", 1)
        assertEquals(Problem.EDITED_ELSEWHERE, fails(1))
        assertEquals(emptyList(), drawn)
    }

    @Test
    fun `a lost original is noticed and the copy stays in the phone`() {
        fill()
        fake.set("loses_original" to true)
        assertEquals(Problem.ORIGINAL_CHANGED, fails(1))
        assertEquals(0, rotation(1))
        assertEquals(listOf("1"), safe.list()!!.toList())
        assertEquals("1 orig", safe.resolve("1").readBytes().drop(2).toByteArray().decodeToString())
    }

    @Test
    fun `nothing is changed when the device does not answer`() {
        fill()
        fake.set("fail_next" to 1)
        assertEquals(Problem.SILENT, fails(1))
        assertEquals(0, rotation(1))
    }

    @Test
    fun `dates are written and can be taken back`() {
        fill()
        val day = 86_400L
        val first = catalog.taken(1)!!
        assertNull(catalog.taken(4))
        val name = catalog.item(4)!!.shot!!
        val steps = mutableListOf<Int>()
        assertEquals(1, redate.set(mapOf(1L to first + day, 2L to first, 4L to name), progress = { steps += it }).wrong)     // one is of another user
        assertEquals(listOf(1, 2), steps)
        assertEquals(first + day, catalog.taken(1))
        assertEquals(name, catalog.taken(4))
        assertEquals(first, redate.original(1))
        assertNull(redate.original(4))      // there was none
        assertEquals(Redated(0, false), redate.set(mapOf(1L to first + 2 * day)))
        assertEquals(first, redate.original(1))
        assertEquals(Redated(0, false), redate.set(mapOf(1L to first)))
        assertNull(redate.original(1))
    }

    @Test
    fun `turned and edited photos keep their date`() {
        fill()
        val first = catalog.taken(1)!!
        turner.turn(1, 90)
        fake.call("photo", 5, "2020-05-05 10:00:00")
        fake.call("turned", 5, 90)      // elsewhere, the phone does not know about it yet
        assertEquals(Redated(2, false, 2), redate.set(mapOf(1L to first + 60, 4L to first, 5L to first)))
        assertEquals(listOf(first, first), listOf(catalog.taken(1), catalog.taken(4)))
        assertEquals("0", fake.call("spoiled").content)
        assertTrue(catalog.dateHeld(1) && catalog.dateHeld(5) && !catalog.dateHeld(4))
        turner.turn(1, -90)
        assertEquals(Redated(0, false), redate.set(mapOf(1L to first + 60)))
        turner.turn(1, 90)      // the other way round the original is checked after the device has finished
        assertEquals(90, rotation(1))
    }

    @Test
    fun `a photo whose original the device no longer hands out is not turned twice`() {
        fake.call("jpegs")
        fake.call("photo", 1, "2020-05-01 10:00:00", kw = mapOf("checksum" to "a".repeat(40)))
        fake.call("turned", 1, 90)
        fake.call("spoil", 1)
        catalog.sync(device)
        assertEquals(Problem.NOT_ORIGINAL, fails(1))
        assertEquals(90, rotation(1))
        assertEquals(emptyList(), drawn)
        assertEquals(emptyList(), safe.list()!!.toList())
    }

    @Test
    fun `a silent device is not asked for the rest of the dates`() {
        fill()
        fake.set("fail_next" to 99)
        assertEquals(Redated(2, true), redate.set(mapOf(1L to 1_600_000_000, 4L to 1_600_000_100)))
        fake.set("fail_next" to 0)
        assertNull(redate.original(1))
    }

    @Test
    fun `people are renamed, put together and taken out of photos`() {
        (1..4).forEach { fake.call("photo", it, "2020-05-0$it 10:00:00") }
        fake.call("person", 50, "Alena")
        fake.call("person", 51, "Ala")
        fake.call("face", 900, listOf(1, 2), 50, 1)
        fake.call("face", 901, listOf(3, 4), 51, 1)
        catalog.sync(device)
        val actions = Actions(device, catalog)
        actions.renamePerson(51, "alena")
        assertEquals(listOf(51L), catalog.namesakes(50, "ALENA").map { it.id })
        val left = actions.mergePeople(51, 50)
        assertEquals(listOf(Person(left, "alena", 4)), catalog.people())
        actions.removePerson(left, listOf(4))
        assertEquals(listOf(3L, 2L, 1L), catalog.items(Shelf.OfPerson(left)).map { it.id })
        actions.createAlbum("A", listOf(1, 2, 3))
        val album = catalog.albums().single()
        assertEquals(3L, album.cover)
        actions.albumCover(album.id, 2)
        assertEquals(2L, catalog.albums().single().cover)
    }
}
