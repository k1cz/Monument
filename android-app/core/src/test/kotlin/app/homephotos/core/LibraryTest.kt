package app.homephotos.core

import java.io.File
import java.time.LocalDate
import java.util.Locale
import kotlin.test.AfterTest
import kotlin.test.Test
import kotlin.test.assertEquals
import kotlin.test.assertFalse
import kotlin.test.assertNull
import kotlin.test.assertTrue

class LibraryTest {
    private val fake = FakeDevice()
    private val device = Device.plain(fake.port, Credentials("127.0.0.1", 0, "1", "secret", "s"))
    private val db = JdbcDb()
    private val catalog = Catalog(db, "1")
    private var locale = Locale.forLanguageTag("cs-CZ")
    private val library = Library(catalog, db) { locale }

    @AfterTest
    fun close() = fake.close()

    private fun rows(table: String, vararg rows: Map<String, Any?>) = fake.call("add", table, rows.toList())
    private fun photo(id: Int, taken: String = "", vararg more: Pair<String, Any?>) = fake.call("photo", id, taken, kw = more.toMap())
    private fun ids(f: Filter) = library.find(f).items.map { it.id }.sorted()

    private fun fill() {
        rows("Translation", mapOf("id" to 1, "type" to 4, "record_id" to 1, "language" to "en", "string" to "Czechia"),
            mapOf("id" to 2, "type" to 4, "record_id" to 2, "language" to "en", "string" to "Croatia"),
            mapOf("id" to 3, "type" to 1, "record_id" to 1, "language" to "en", "string" to "Frýdek-Místek"),
            mapOf("id" to 4, "type" to 1, "record_id" to 2, "language" to "en", "string" to "Rovinj"))
        rows("Location", mapOf("id" to 1, "city_id" to 1, "country_id" to 1), mapOf("id" to 2, "city_id" to 2, "country_id" to 2, "name" to "Old Town"))
        rows("Camera", mapOf("id" to 1, "display_name" to "Pixel 8"), mapOf("id" to 2, "display_name" to "Canon EOS 80D"))
        rows("Tag", mapOf("id" to 1, "name" to "bike"), mapOf("id" to 2, "name" to "bicycle"), mapOf("id" to 3, "name" to "beach"))
        photo(1, "2020-05-01 10:00:00", "location_id" to 1, "geo_lat" to 49.68, "geo_lon" to 18.35, "camera_id" to 1)
        photo(2, "2021-07-10 10:00:00", "location_id" to 2, "geo_lat" to 45.081, "geo_lon" to 13.64, "camera_id" to 2, "aperture" to 2.8, "iso" to 100)
        photo(3, "2021-07-11 10:00:00", "geo_lat" to 45.083, "geo_lon" to 13.65, "type" to 2)      // no name, near photo 2
        photo(4, "2022-12-24 18:00:00", "filename" to "Vánoční stromeček.jpg")
        photo(5, "", "user_id" to 2)
        rows("TagContent", mapOf("id" to 1, "content_id" to 1, "tag_id" to 1), mapOf("id" to 2, "content_id" to 2, "tag_id" to 2), mapOf("id" to 3, "content_id" to 2, "tag_id" to 3))
        fake.call("person", 50, "Alena")
        fake.call("person", 51, "Bořek")
        fake.call("face", 900, listOf(1, 2), 50, 1)
        fake.call("face", 901, listOf(2, 4), 51, 1)
    }

    @Test
    fun `photos found by somebody else keep to the filters and to the order`() {
        fill()
        catalog.sync(device)
        fun ids(shelf: Shelf.Picked) = library.items(shelf).map { it.id }
        val found = listOf(4L, 999L, 1L, 3L, 2L)        // 999 is not in the library
        assertEquals(listOf(4L, 1L, 3L, 2L), ids(Shelf.Picked(found, Filter(), ranked = true)))
        assertEquals(listOf(4L, 3L, 2L, 1L), ids(Shelf.Picked(found, Filter())))
        assertEquals(listOf(3L, 2L), ids(Shelf.Picked(found, Filter(), setOf(2021), ranked = true)))
        assertEquals(listOf(1L, 2L), ids(Shelf.Picked(found, Filter(people = setOf(50)), ranked = true)))
        assertEquals(emptyList(), ids(Shelf.Picked(emptyList(), Filter())))
    }

    @Test
    fun `words are found anywhere without accents`() {
        fill()
        catalog.sync(device)
        assertEquals(listOf(1L), ids(Filter("frydek")))
        assertEquals(listOf(2L, 3L), ids(Filter("Chorvatsko")))
        assertEquals(listOf(2L), ids(Filter("rovinj canon")))
        assertEquals(listOf(2L, 3L), ids(Filter("rov cerven")))
        assertEquals(listOf(4L), ids(Filter("vanocni STROM")))
        assertEquals(listOf(2L, 4L), ids(Filter("bořek")))
        assertEquals(listOf(1L, 2L), ids(Filter("kolo")))
        assertEquals(listOf(4L), ids(Filter("24. 12. 2022")))
        assertEquals(listOf(2L, 3L), ids(Filter("7/2021")))
        assertEquals(listOf(2L), ids(Filter("2021-07-10")))
        assertEquals(emptyList(), ids(Filter("ovinj")))
        assertEquals(5, ids(Filter()).size)
    }

    @Test
    fun `filters add up and options count what they would give`() {
        fill()
        catalog.sync(device)
        assertEquals(listOf(2L), ids(Filter(people = setOf(50, 51))))
        assertEquals(listOf(1L, 2L, 4L), ids(Filter(people = setOf(50, 51), together = false)))
        assertEquals(listOf(2L, 3L), ids(Filter(countries = setOf("Chorvatsko"))))
        assertEquals(listOf(1L, 2L), ids(Filter(things = setOf("kolo"))))
        assertEquals(listOf(3L), ids(Filter(traits = setOf(Trait.VIDEO))))
        assertEquals(listOf(4L, 5L), ids(Filter(traits = setOf(Trait.NO_PLACE))))
        assertEquals(listOf(5L), ids(Filter(traits = setOf(Trait.NO_DATE, Trait.OTHERS))))
        assertEquals(listOf(2L, 3L, 4L), ids(Filter(first = LocalDate.of(2021, 7, 10), last = LocalDate.of(2022, 12, 24))))
        assertEquals(listOf(2L), ids(Filter(last = LocalDate.of(2021, 7, 10), cameras = setOf(2))))

        val o = library.find(Filter(cameras = setOf(2))).options
        assertEquals(mapOf(1L to 1, 2L to 1), o.cameras.associate { it.value to it.count })        // both can still be chosen
        assertEquals(listOf("pláž", "kolo").sorted(), o.things.map { it.name }.sorted())
        assertEquals(listOf(2021 to 1), o.years.map { it.value to it.count })
        for (option in library.find(Filter()).options.places) assertEquals(option.count, ids(Filter(places = setOf(option.value))).size)
    }

    @Test
    fun `places are named in the language of the phone`() {
        fill()
        catalog.sync(device)
        assertEquals(Place("Chorvatsko", "Rovinj"), library.place(3))
        assertNull(library.place(4))
        assertEquals(listOf("kolo", "pláž"), library.things(2))
        locale = Locale.ENGLISH
        assertEquals(Place("Croatia", "Rovinj"), library.place(3))
        assertEquals(listOf("beach", "bicycle"), library.things(2))
        assertEquals(2.8 to 100L, catalog.details(2)!!.run { aperture!! to iso!! })
    }

    @Test
    fun `memories are the days around in earlier years`() {
        listOf("2020-12-24", "2021-12-23", "2022-12-25", "2022-12-26", "2023-12-24", "2020-06-24").forEachIndexed { i, d -> photo(i + 1, "$d 12:00:00") }
        catalog.sync(device)
        assertEquals(listOf(3L, 2L, 1L), library.memories(LocalDate.of(2023, 12, 24)).map { it.id })
        assertEquals(listOf(4L, 3L), library.items(Shelf.Memories(LocalDate.of(2024, 12, 26))).map { it.id }.take(2))
        assertEquals(0, library.memories(LocalDate.of(2023, 3, 1)).size)
    }

    @Test
    fun `a few memories are picked from as many years as possible`() {
        listOf("2020-12-24 10", "2020-12-24 11", "2020-12-24 12", "2021-12-24 10", "2022-12-24 10", "2022-12-24 11").forEachIndexed { i, d -> photo(i + 1, "$d:00:00") }
        photo(7, "2022-12-24 12:00:00", "type" to 2)
        photo(8, "2019-06-01 12:00:00")
        catalog.sync(device)
        Actions(device, catalog).favorite(listOf(1, 8), true)
        val day = LocalDate.of(2023, 12, 24)
        val picked = library.picks(day, 4).map { it.id }
        assertEquals(listOf(4L, 1L), picked.subList(1, 3))      // one from every year, the favorite first
        assertTrue(picked[0] in 5L..6L && picked[3] in 5L..6L && picked[0] != picked[3], "$picked")
        assertEquals(picked, library.picks(day, 4).map { it.id })
        assertTrue(library.picks(LocalDate.of(2023, 3, 1), 4).single().id in listOf(1L, 8L))      // a favorite when there is nothing to remember
        Actions(device, catalog).favorite(listOf(1, 8), false)
        assertEquals(0, library.picks(LocalDate.of(2023, 3, 1), 4).size)
    }

    @Test
    fun `days far from home make a trip`() {
        fill()
        var id = 100
        for (d in 1..28) photo(id++, "2023-03-%02d 10:00:00".format(d), "geo_lat" to 49.68, "geo_lon" to 18.35)
        for (d in listOf(10, 11, 13)) repeat(4) { photo(id++, "2023-08-$d 1$it:00:00", "geo_lat" to 45.08, "geo_lon" to 13.64, "location_id" to 2) }
        photo(id++, "2023-08-11 09:00:00")     // no position, but from the same days
        for (d in 1..3) photo(id++, "2023-09-0$d 10:00:00", "geo_lat" to 45.08, "geo_lon" to 13.64)      // too few photos
        catalog.sync(device)
        val trip = library.trips().single()
        assertEquals(LocalDate.of(2023, 8, 10) to LocalDate.of(2023, 8, 13), trip.first to trip.last)
        assertEquals("Rovinj", trip.place!!.town)
        assertEquals(13, trip.items.size)
        assertEquals(trip.items, library.items(Shelf.OfTrip(trip.id)))

        // The user's own name and photo stay with the trip even when it starts earlier or the photo is gone.
        fun now() = library.trips().single()
        library.nameTrip(trip, " Dovolená  ")
        val chosen = trip.items.last { it.id != trip.cover.id }
        library.tripPhoto(trip, chosen.id)
        assertEquals("Dovolená" to chosen.id, now().name to now().cover.id)
        assertEquals("Dovolená", Library(catalog, db) { locale }.trips().single().name)     // after the app was closed
        photo(900, "2023-08-09 12:00:00", "geo_lat" to 45.08, "geo_lon" to 13.64)
        fake.call("write", "DELETE", "content", listOf(chosen.id))
        catalog.sync(device)
        assertEquals(LocalDate.of(2023, 8, 9), now().first)
        assertEquals("Dovolená", now().name)
        assertFalse(now().cover.id == chosen.id)
        library.nameTrip(now(), "Moře")
        assertEquals("Moře", now().name)
        library.nameTrip(now(), "")
        assertNull(now().name)
    }

    @Test
    fun `copy made by an older version gets what it lacks and nothing else changes`() {
        fill()
        repeat(2500) { photo(1000 + it, "2019-01-01 10:00:00", "iso" to it) }
        fake.call("photo", 6, "2020-01-01 10:00:00")
        fake.call("add", "Content", listOf(mapOf("id" to 6)), 20)
        catalog.sync(device)
        val whole = dump()
        // back to what version 0.4 had
        for (t in listOf("location", "translation", "tag", "tagcontent", "albumfolder", "albumfolderalbum")) db.exec("DROP TABLE c_$t")
        for (c in listOf("location_id", "geo_lat", "geo_lon", "aperture", "exposure_time", "focal_length", "iso", "status", "edited")) db.exec("ALTER TABLE c_content DROP COLUMN $c")
        for (c in listOf("person_id", "posx", "posy", "width", "height")) db.exec("ALTER TABLE c_facecontent DROP COLUMN $c")
        db.exec("DELETE FROM meta WHERE name IN ('layout', 'refill')")

        val old = Catalog(db, "1")
        assertTrue(old.complete && !old.detailed)
        assertEquals(2505, old.items(Shelf.Library).size)
        var pages = 0
        old.refill(device, stop = { pages++ == 1 })
        assertFalse(old.detailed)
        fake.call("photo", 7, "2024-01-01 10:00:00", kw = mapOf("iso" to 7))
        old.sync(device)            // the usual catching up goes on in between
        val seen = mutableListOf<Long>()
        Catalog(db, "1").refill(device, stop = { false }) { at, _ -> seen += at }
        assertTrue(seen.first() > 0)
        assertTrue(old.detailed)
        assertEquals(7, old.details(7)!!.iso)
        db.exec("DELETE FROM c_content WHERE id=7")
        assertEquals(whole, dump())
    }

    private fun dump() = db.query("SELECT name FROM sqlite_master WHERE type='table' AND name LIKE 'c\\_%' ESCAPE '\\' ORDER BY name") { it.text(0)!! }.associateWith { t ->
        val columns = db.query("SELECT name FROM pragma_table_info('$t') ORDER BY name") { it.text(0)!! }
        db.query("SELECT ${columns.joinToString()} FROM $t ORDER BY id") { r -> columns.indices.map(r::text) }
    }

    @Test
    fun `Czech names of things are those of Studio`() {
        val studio = Regex("""([^=;"\n]+)=([^;"\n]+)""").findAll(File(System.getProperty("repo"), "tag_names.py").readText().substringAfter("_TEXT = \"\"\"").substringBefore("\"\"\""))
            .associate { it.groupValues[1].trim() to it.groupValues[2].trim() }
        val app = javaClass.getResource("/tags_cs.txt")!!.readText().lines().filter { '=' in it }.associate { it.substringBefore('=') to it.substringAfter('=') }
        assertEquals(studio, app)
    }

    @Test
    fun `large library is searched quickly`() {
        val big = FakeDevice(20_000)
        big.use {
            val db = JdbcDb()
            val catalog = Catalog(db, "1")
            catalog.sync(Device.plain(big.port, Credentials("127.0.0.1", 0, "1", "secret", "s")))
            val library = Library(catalog, db) { locale }
            library.find(Filter())
            val began = System.nanoTime()
            repeat(5) { library.find(Filter("olomouc alena")) }
            assertTrue((System.nanoTime() - began) / 5_000_000 < 400)
            assertTrue(library.trips().isNotEmpty())
        }
    }
}
