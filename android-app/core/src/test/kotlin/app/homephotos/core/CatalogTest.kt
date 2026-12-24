package app.homephotos.core

import java.time.ZoneId
import kotlin.test.AfterTest
import kotlin.test.Test
import kotlin.test.assertEquals
import kotlin.test.assertFailsWith
import kotlin.test.assertNull
import kotlin.test.assertTrue

class CatalogTest {
    private val fake = FakeDevice()
    private var clock = 0L
    private val device = Device.plain(fake.port, Credentials("127.0.0.1", 0, "1", "secret", "s"), now = { clock })
    private val catalog = Catalog(JdbcDb(), "1")
    private val actions = Actions(device, catalog)

    @AfterTest
    fun close() = fake.close()

    private fun ids(shelf: Shelf = Shelf.Library) = catalog.items(shelf).map { it.id }

    @Test
    fun `timeline goes from the newest and reads dates from names`() {
        fake.call("photo", 1, "2020-05-01 10:00:00")
        fake.call("photo", 2, "2024-05-01 10:00:00")
        fake.call("photo", 3, kw = mapOf("filename" to "IMG_20220304_050607.jpg"))
        fake.call("photo", 4)
        catalog.sync(device)
        assertEquals(listOf(2L, 3L, 1L, 4L), ids())
        assertNull(catalog.items(Shelf.Library).last().shot)
        assertTrue(catalog.complete)
    }

    @Test
    fun `long log is read in pages and an interrupted download goes on`() {
        repeat(2500) { fake.call("photo", it + 1, "2020-05-01 10:00:00") }
        var pages = 0
        assertFailsWith<IllegalStateException> { catalog.sync(device) { _, _ -> if (++pages == 3) error("app killed") } }
        val had = ids().size
        assertTrue(had in 1000..2499 && !catalog.complete)
        val seen = mutableListOf<Long>()
        catalog.sync(device) { at, _ -> seen += at }
        assertTrue(seen.first() >= had)
        assertEquals(2500, ids().size)
    }

    @Test
    fun `albums favorites and trash`() {
        (1..4).forEach { fake.call("photo", it, "2020-05-0$it 10:00:00") }
        catalog.sync(device)
        actions.createAlbum("Hory", listOf(1, 2))
        val album = catalog.albums().single()
        assertEquals("Hory" to 2L, album.name to album.count)
        actions.addToAlbum(album.id, listOf(3))
        actions.removeFromAlbum(album.id, listOf(1))
        assertEquals(listOf(3L, 2L), ids(Shelf.InAlbum(album.id)))
        actions.renameAlbum(album.id, "Beskydy")
        actions.favorite(listOf(2, 4), true)
        assertEquals(listOf(4L, 2L), ids(Shelf.Favorites))
        actions.trash(listOf(3))
        assertEquals(listOf(2L), ids(Shelf.InAlbum(album.id)))
        assertEquals(listOf(3L), ids(Shelf.Trash))
        actions.recover(listOf(3))
        assertEquals(4, ids().size)
        assertEquals(listOf("Beskydy"), catalog.details(2)!!.albums)
        actions.deleteAlbum(album.id)
        assertEquals(emptyList(), catalog.albums())
        assertEquals(4, ids().size)
    }

    @Test
    fun `people are the confirmed faces with a name`() {
        (1..3).forEach { fake.call("photo", it, "2020-05-0$it 10:00:00") }
        fake.call("person", 50, "Alena")
        fake.call("person", 51)
        fake.call("face", 900, listOf(1, 2), 50, 1)
        fake.call("face", 901, listOf(3), 50, 0)
        fake.call("face", 902, listOf(3), 51, 0)
        catalog.sync(device)
        assertEquals(listOf(Person(50, "Alena", 2, guessed = 1)), catalog.people())
        assertEquals(listOf(2L, 1L), ids(Shelf.OfPerson(50)))
        assertEquals(listOf("Alena"), catalog.details(1)!!.people)
    }

    @Test
    fun `short outage is survived without hurrying the device`() {
        fake.set("fail_next" to 1)
        assertFailsWith<DeviceException> { catalog.sync(device) }
        assertFailsWith<DeviceResting> { catalog.sync(device) }
        clock += 5000
        assertTrue(catalog.sync(device))
    }

    @Test
    fun `dates in names`() {
        val utc = ZoneId.of("UTC")
        assertEquals(1635092902, Dates.fromName("20211024_162822.jpg", utc))
        assertEquals(1609459200, Dates.fromName("IMG-20210101-WA0001.jpg", utc))
        assertEquals(1700000000, Dates.fromName("1700000000123.jpg", utc))
        assertNull(Dates.fromName("20211345.jpg", utc))
        assertNull(Dates.fromName("DSC_0001.jpg", utc))
        val prague = ZoneId.of("Europe/Prague")
        assertEquals(1_700_000_000, Dates.fromWall(Dates.toWall(1_700_000_000, prague), prague))
    }
}
