package app.homephotos.core

import kotlin.math.abs
import kotlin.test.AfterTest
import kotlin.test.Test
import kotlin.test.assertEquals
import kotlin.test.assertFailsWith
import kotlin.test.assertNotNull
import kotlin.test.assertNull
import kotlin.test.assertTrue

class AtlasTest {
    private val fake = FakeDevice()
    private val device = Device.plain(fake.port, Credentials("127.0.0.1", 0, "1", "secret", "s"))
    private val catalog: Catalog
    private val library: Library
    private val w = Window(1080.0, 2000.0, 2.5)

    init {
        val db = JdbcDb()
        catalog = Catalog(db, "1")
        library = Library(catalog, db)
    }

    @AfterTest
    fun close() = fake.close()

    private fun point(id: Long, lat: Double, lon: Double, place: Place? = null) =
        Point(Item(id, id * 100, false, 0, "$id", 0, false, true, 1f), Spot(lat, lon), place)

    /** Whether a place is on land, by counting how many times a line from it crosses the borders. */
    private fun land(lat: Double, lon: Double, zoom: Double): Boolean {
        val x = w.width / 2
        val y = w.height / 2 + 0.3
        var inside = false
        World.draw(Sight.of(Spot(lat, lon), zoom), w) { p, n ->
            var a = n - 2
            for (b in 0 until n step 2) {
                if ((p[a + 1] > y) != (p[b + 1] > y) && x < p[a] + (y - p[a + 1]) / (p[b + 1] - p[a + 1]) * (p[b] - p[a])) inside = !inside
                a = b
            }
        }
        return inside
    }

    @Test
    fun `outlines are right from the whole world down to a street`() {
        for (zoom in listOf(1.5, 4.0, 7.5, 12.0, 18.0)) {
            assertTrue(land(49.8, 15.5, zoom), "Czechia $zoom")
            assertTrue(land(-25.0, 134.0, zoom), "Australia $zoom")
            assertTrue(!land(43.0, 15.0, zoom), "Adriatic $zoom")
            assertTrue(!land(30.0, -40.0, zoom), "Atlantic $zoom")
        }
    }

    @Test
    fun `outlines are cut around the window`() {
        for (zoom in listOf(1.0, 5.0, 11.0, 18.0)) World.draw(Sight.of(Spot(50.0, 14.0), zoom), w) { p, n ->
            assertEquals(p.size, n)
            for (i in 0 until n step 2) assertTrue(p[i] in -51f..1131f && p[i + 1] in -51f..2051f, "$zoom ${p[i]} ${p[i + 1]}")
        }
    }

    @Test
    fun `the place under the fingers stays there`() {
        val s = Sight.HOME.moved(w, 130.0, -80.0)
        val before = s.area(w)
        val after = s.closer(w, 2.0, 0.0, 0.0).area(w)
        assertTrue(abs(before.north - after.north) < 1e-9 && abs(before.west - after.west) < 1e-9)
        assertTrue(after.south > before.south && after.east < before.east)
        assertEquals(Sight.MAX, s.closer(w, 50.0).zoom)
        assertEquals(Sight.MIN, s.closer(w, -50.0).zoom)
    }

    @Test
    fun `near photos make a pile that comes apart`() {
        val prague = Place("Česko", "Praha")
        val all = listOf(point(9, 50.08, 14.42, prague), point(8, 50.09, 14.43, prague), point(7, 50.085, 14.41), point(1, 45.08, 13.64))
        val far = Sight.fit(all, w)
        assertEquals(4, Pile.count(all, far, w))
        val piles = Pile.of(all, far, w)
        assertEquals(listOf(3, 1), piles.map { it.points.size })
        assertEquals(9L, piles[0].cover.id)
        assertEquals(prague, piles[0].place)
        assertTrue(all.take(3).all { it.spot in piles[0].area } && all[3].spot !in piles[0].area)
        val near = assertNotNull(piles[0].apart(far, w))
        assertEquals(3, Pile.of(all, near, w).size)
        assertEquals(3, Pile.count(all, near, w))

        val same = listOf(point(1, 50.0, 14.0), point(2, 50.0, 14.0))
        assertNull(Pile.of(same, Sight.fit(same, w), w).single().apart(far, w))
        assertEquals(Sight.HOME, Sight.fit(emptyList(), w))
    }

    @Test
    fun `the map shows what a filter leaves and an area is a filter too`() {
        fake.call("photo", 1, "2020-05-01 10:00:00", kw = mapOf("geo_lat" to 49.68, "geo_lon" to 18.35))
        fake.call("photo", 2, "2021-05-01 10:00:00", kw = mapOf("geo_lat" to 45.08, "geo_lon" to 13.64, "type" to 2))
        fake.call("photo", 3, "2022-05-01 10:00:00")
        fake.call("photo", 4, "2022-05-01 10:00:00", kw = mapOf("geo_lat" to 0.0, "geo_lon" to 0.0))
        catalog.sync(device)
        assertEquals(listOf(2L, 1L), library.points(Filter()).map { it.item.id })
        assertEquals(listOf(2L), library.points(Filter(traits = setOf(Trait.VIDEO))).map { it.item.id })
        assertEquals(Spot(49.68, 18.35), library.spot(1))
        assertNull(library.spot(4))
        assertEquals(listOf(1L), library.items(Shelf.Matching(Filter(area = Area(49.0, 18.0, 50.0, 19.0)))).map { it.id })
        assertEquals(listOf(User("Alfa", 4, true), User("Beta", 0, false)), catalog.users())
    }

    @Test
    fun `the device describes itself and is left alone after a restart`() {
        val a = device.about()
        assertEquals("3.3.5" to "6154", a.version to a.build)
        assertEquals("127.0.0.1", a.cable)
        assertNull(a.wifi)
        assertEquals(listOf(Disk("Photos & videos", "Main", "1.2 TB of 2 TB", "M.2", "Healthy")), a.disks)
        assertEquals(emptyList(), disks(""))
        device.restart()
        assertTrue(assertFailsWith<DeviceResting> { device.get("events") }.left > 170_000)
    }
}
