package app.homephotos.core

import kotlin.test.AfterTest
import kotlin.test.Test
import kotlin.test.assertEquals
import kotlin.test.assertNull
import kotlin.test.assertTrue

class FacesTest {
    private val fake = FakeDevice()
    private val device = Device.plain(fake.port, Credentials("127.0.0.1", 0, "1", "secret", "s"))
    private val catalog = Catalog(JdbcDb(), "1")
    private val faces = Faces(device, catalog)
    private val actions = Actions(device, catalog)

    @AfterTest
    fun close() = fake.close()

    private fun box(b: Box?) = b?.run { listOf(x, y, width, height).map { Math.round(it * 100) } }
    private fun Marks?.boxes() = this!!.faces.map { box(it.box) }

    private fun photo(id: Int, width: Int = 4000, height: Int = 3000) =
        fake.call("photo", id, "2020-05-01 10:00:00", kw = mapOf("width" to width, "height" to height))

    /** The device draws the turned picture and swaps the size; the boxes stay unless [follow]. */
    private fun turn(id: Int, degrees: Int, follow: Boolean = false) {
        fake.call("turned", id, degrees)
        if (degrees % 180 != 0) fake.call("add", "Content", listOf(mapOf("id" to id, "width" to 3000, "height" to 4000)))
        if (follow) fake.call("moved", id, degrees)
    }

    @Test
    fun `everybody in the photo is named, guessed or unknown`() {
        photo(1); photo(2); photo(3)
        fake.call("person", 50, "Alena")
        fake.call("person", 51, "")
        fake.call("face", 900, listOf(1), 50, 1)
        fake.call("face", 901, listOf(1, 2, 3), 50, 0)
        fake.call("face", 902, listOf(1), 51, 0)
        fake.call("face", 903, listOf(1), 0, 100)
        catalog.sync(device)
        val m = faces.of(1)!!
        assertEquals(listOf("Alena" to true, "Alena" to false, null to false, null to false), m.faces.map { it.name to it.sure })
        assertEquals(listOf(0, 2, 0, 0), m.faces.map { it.elsewhere })
        assertEquals(List(4) { listOf(30, 20, 25, 30) }, m.boxes())
        assertEquals(4f / 3, m.ratio)
        assertNull(faces.of(9))
        assertEquals(listOf(true, true, false), listOf(1L, 2L, 9L).map(faces::any))
    }

    @Test
    fun `frames sit on faces in turned photos`() {
        fake.call("jpegs")
        (1..6).forEach { photo(it) }
        fake.call("face", 900, (1..6).toList(), 0, 0)
        turn(1, 90)
        turn(2, 180)
        turn(3, 270)
        fake.call("crop", 5)
        fake.call("add", "Content", listOf(mapOf("id" to 5, "edited" to true)))
        catalog.sync(device)
        assertEquals(listOf(listOf(50, 30, 30, 25)), faces.of(1).boxes())
        assertEquals(listOf(listOf(45, 50, 25, 30)), faces.of(2).boxes())
        assertEquals(listOf(listOf(20, 45, 30, 25)), faces.of(3).boxes())
        assertEquals(listOf(null), faces.of(5).boxes())             // cropped, nobody knows where the face is now
        assertEquals(listOf(listOf(30, 20, 25, 30)), faces.of(6).boxes())
        // a device that does not answer: names without places
        fake.set("fail_next" to 2)
        assertEquals(listOf(null), faces.of(1).boxes())
    }

    @Test
    fun `frames the device moved itself are not moved again`() {
        (1..12).forEach { photo(it) }
        (1..12).forEach { fake.call("face", 900 + it, listOf(it), 0, 0) }
        (1..11).forEach { turn(it, 90, follow = true) }
        turn(12, 180, follow = true)
        catalog.sync(device)
        assertEquals(listOf(listOf(50, 30, 30, 25)), faces.of(1).boxes())
        assertEquals(listOf(listOf(45, 50, 25, 30)), faces.of(12).boxes())
    }

    @Test
    fun `a face gets a new or a known name and loses a wrong one`() {
        photo(1); photo(2)
        fake.call("person", 50, "Alena")
        fake.call("face", 900, listOf(1, 2), 50, 1)
        fake.call("face", 901, listOf(1), 0, 0)
        fake.call("face", 902, listOf(1), 0, 100)
        catalog.sync(device)
        actions.nameFace(901, "alena")
        actions.nameFace(902, "Bořek")
        fun names(photo: Long) = faces.of(photo)!!.faces.map { it.name to it.sure }
        assertEquals(listOf("Alena" to true, "Alena" to true, "Bořek" to true), names(1))
        actions.removePerson(50, listOf(1))
        assertEquals(listOf<Pair<String?, Boolean>>("Bořek" to true), names(1))
        assertEquals(listOf<Pair<String?, Boolean>>("Alena" to true), names(2))
    }

    @Test
    fun `groups without a name are named, joined to somebody or put aside`() {
        (1..9).forEach { photo(it) }
        fake.call("person", 50, "Alena")
        fake.call("face", 900, listOf(1), 50, 1)
        fake.call("face", 901, listOf(2), 50, 0)
        fake.call("person", 60, "")
        fake.call("face", 910, listOf(3, 4), 60, 0)
        fake.call("face", 911, listOf(4, 5), 60, 0)
        fake.call("face", 912, listOf(9), 60, 0)
        fake.call("person", 61, "")
        fake.call("face", 920, listOf(6), 61, 0)
        fake.call("face", 921, listOf(7), 61, 0)
        fake.call("person", 62, "Cyril")            // nobody is sure about any of his photos
        fake.call("face", 930, listOf(8), 62, 0)
        catalog.sync(device)
        fun groups(unknown: Boolean = false) = catalog.groups(unknown).map { it.id to it.count }
        assertEquals(listOf(60L to 4L, 61L to 2L), groups())
        assertEquals(listOf(50L to 1, 62L to 1), catalog.checks().map { it.id to it.guessed })
        assertEquals(listOf(910L to 2, 911L to 2, 912L to 1), catalog.guesses(60).map { it.id to it.count })

        catalog.hidden.put(listOf(920), true)       // half of the group is enough
        assertEquals(listOf(60L) to listOf(61L), groups().map { it.first } to groups(true).map { it.first })
        catalog.hidden.put(listOf(920), false)
        assertEquals(2, groups().size)

        actions.nameGroup(60, "Bořek", listOf(910, 911), listOf(912))
        assertEquals("Bořek" to 3L, catalog.people().single { it.id == 60L }.run { name to count })
        assertEquals(listOf(912L), catalog.loose(Loose.REFUSED).map { it.id })
        actions.nameGroup(61, "ALENA", listOf(920), listOf(921))
        assertEquals("Alena" to 2L, catalog.people().single { it.name == "Alena" }.run { name to count })
        assertEquals(emptyList(), groups())
        assertEquals(setOf(912L, 921L), catalog.loose(Loose.REFUSED).map { it.id }.toSet())
    }

    @Test
    fun `a name is saved even when the device takes no refused faces`() {
        (1..3).forEach { photo(it) }
        fake.call("person", 50, "Alena")
        fake.call("face", 900, listOf(1), 50, 1)
        fake.call("person", 60, "")
        fake.call("face", 910, listOf(2), 60, 0)
        fake.call("face", 911, listOf(3), 60, 0)
        catalog.sync(device)
        fake.set("fail_reject" to true)
        actions.nameGroup(60, "Alena", listOf(910), listOf(911))
        assertEquals(listOf("Alena" to 2L), catalog.people().map { it.name to it.count })
    }

    @Test
    fun `single faces are given to one person or put aside`() {
        (1..6).forEach { photo(it) }
        fake.call("person", 50, "Alena")
        fake.call("face", 900, listOf(1), 50, 1)
        (1..4).forEach { fake.call("face", 900 + it, listOf(it), 0, 0) }
        fake.call("face", 905, listOf(5, 6), 0, 100)
        fake.call("face", 906, listOf(6), 50, 0)
        catalog.sync(device)
        fun loose(kind: Loose) = catalog.loose(kind).map { it.id }
        fun counts() = catalog.faceWork().loose.values.toList()
        assertEquals(listOf(901L, 902L, 903L, 904L) to listOf(905L), loose(Loose.FREE) to loose(Loose.REFUSED))
        assertEquals(listOf(4, 1, 0, 0), counts())
        actions.nameFaces(listOf(901, 905), "alena")
        actions.nameFaces(listOf(902, 903), "Dana")
        assertEquals(listOf("Alena" to 3L, "Dana" to 2L), catalog.people().map { it.name to it.count })
        catalog.hidden.put(listOf(904), true)
        assertEquals(listOf(0, 0, 1, 0) to listOf(904L), counts() to loose(Loose.UNKNOWN))
        // Studio knows that this one is not Alena, though the device still offers it
        catalog.hidden.merge(catalog.hidden.unsent(), listOf(904L to 0L, 906L to 50L))
        assertEquals(emptyList<Long>() to listOf(906L), catalog.guesses(50).map { it.id } to loose(Loose.REFUSED))
        assertEquals(listOf(0, 0), listOf(catalog.people().first().guessed, catalog.checks().size))
    }

    @Test
    fun `faces are thrown away or unknown, and both can be taken back`() {
        (1..8).forEach { photo(it) }
        fake.call("person", 50, "Alena")
        fake.call("face", 900, listOf(1), 50, 1)
        fake.call("face", 901, listOf(2), 50, 0)
        fake.call("face", 902, listOf(3), 0, 100)
        fake.call("person", 60, "")
        (0..3).forEach { fake.call("face", 910 + it, listOf(4 + it), 60, 0) }
        catalog.sync(device)
        val hidden = catalog.hidden
        fun loose(kind: Loose) = catalog.loose(kind).map { it.id }.sorted()
        fun group(unknown: Boolean = false) = catalog.groups(unknown).map { it.count } to catalog.guesses(60, unknown).map { it.id }
        // a suggestion for somebody is not offered to them either
        hidden.put(listOf(901, 902), true, thrown = true)
        assertEquals(listOf(901L, 902L), loose(Loose.THROWN))
        assertEquals(listOf(0, 0, 0), listOf(catalog.people().single().guessed, catalog.checks().size, catalog.guesses(50).size))
        assertEquals(emptyList(), loose(Loose.REFUSED))
        // the rest of the group stays, however many of its faces were thrown away
        hidden.put(listOf(910, 911, 912), true, thrown = true)
        assertEquals(listOf(1L) to listOf(913L), group())
        assertEquals(listOf(901L, 902L, 910L, 911L, 912L), loose(Loose.THROWN))
        hidden.put(listOf(901, 910), true)              // unknown after all
        assertEquals(listOf(901L), loose(Loose.UNKNOWN))
        assertEquals(listOf(1L) to listOf(910L, 913L), group(true).let { listOf(1L) to it.second })
        hidden.put(listOf(902), false)
        assertEquals(listOf(902L) to listOf(911L, 912L), loose(Loose.REFUSED) to loose(Loose.THROWN))
        // Studio takes them all as unknown, and what is offered again there is not thrown away any more
        assertEquals(listOf(901L, 902L, 910L, 911L, 912L), hidden.unsent().map { it.first })
        hidden.merge(hidden.unsent(), listOf(901L to 0L, 911L to 0L))
        assertEquals(listOf(901L) to listOf(911L), loose(Loose.UNKNOWN) to loose(Loose.THROWN))
        hidden.put(listOf(912), true)
        assertEquals(listOf(911L), loose(Loose.THROWN))
        // a name is only for those that were shown
        actions.nameGroup(60, "Dana", listOf(910, 913), emptyList())
        assertEquals(2L, catalog.people().single { it.name == "Dana" }.count)
        assertEquals(listOf(901L, 912L) to listOf(911L), loose(Loose.UNKNOWN) to loose(Loose.THROWN))
    }

    @Test
    fun `photos where the device mixed somebody else in are left out`() {
        (1..6).forEach { photo(it) }
        fake.call("person", 50, "Danny")
        fake.call("face", 900, listOf(1, 2), 50, 1)
        fake.call("face", 901, listOf(2, 3, 4, 5), 0, 0)
        fake.call("face", 902, listOf(5, 6), 0, 0)
        catalog.sync(device)
        assertEquals(listOf(901L to 5L, 902L to 6L), catalog.places(listOf(901, 902)).filter { it.sample.id > 4 && !(it.id == 902L && it.sample.id == 5L) }.map { it.id to it.sample.id })
        assertEquals(6, catalog.places(listOf(901, 902)).size)
        fun danny() = catalog.items(Shelf.OfPerson(50)).map { it.id }.toSet()
        // he was in the second photo already, so he stays there
        assertEquals(0, actions.nameFaces(listOf(901), "Danny", listOf(2, 4)))
        assertEquals(setOf(1L, 2L, 3L, 5L), danny())
        // somebody new, and nothing is asked about what is not wrong
        assertEquals(0, actions.nameFaces(listOf(902), "Eva", listOf(6)))
        assertEquals(listOf(5L), catalog.items(Shelf.OfPerson(catalog.people().single { it.name == "Eva" }.id)).map { it.id })
    }

    @Test
    fun `questions about faces use indexes`() {
        val asked = ArrayList<Pair<String, Array<out Any?>>>()
        val real = JdbcDb()
        val db = object : Db by real {
            override fun <T> query(sql: String, vararg args: Any?, read: (Row) -> T): List<T> = real.query(sql, *args, read = read).also { asked += sql to args }
        }
        val catalog = Catalog(db, "1")
        (1..3).forEach { photo(it) }
        fake.call("person", 50, "Alena")
        fake.call("face", 900, listOf(1), 50, 1)
        fake.call("face", 901, listOf(2), 50, 0)
        catalog.sync(device)
        asked.clear()
        catalog.faceWork(); catalog.guesses(50); catalog.places(listOf(900)); Faces(device, catalog).of(1)
        assertTrue(asked.size > 6)
        // one pass through all faces is fine, but not one for each of them
        for ((sql, args) in asked) real.query("EXPLAIN QUERY PLAN $sql", *args) { it.text(3)!! }.let { plan ->
            assertTrue(plan.none { it.startsWith("SCAN h") || it.startsWith("SCAN o") }, "$sql\n$plan")
        }
    }

    @Test
    fun `people the device did not see are added by the user`() {
        photo(1); photo(2); photo(3)
        fake.call("person", 50, "Alena")
        fake.call("person", 51, "Bořek")
        fake.call("face", 900, listOf(1), 50, 1)
        fake.call("face", 901, listOf(2), 51, 1)
        catalog.sync(device)
        val library = Library(catalog, catalog.db)
        fun photos(person: Long) = catalog.items(Shelf.OfPerson(person)).map { it.id }.sorted()
        fun found(person: Long) = library.find(Filter(people = setOf(person))).items.map { it.id }.sorted()
        library.mark(50, listOf(1, 3), true)
        assertEquals(listOf(1L, 3L) to listOf(1L, 3L), photos(50) to found(50))
        assertEquals(listOf(3L), catalog.marks.all().map { it.photo })      // the device sees her in the first one itself
        assertEquals(2L, catalog.people().single { it.id == 50L }.count)
        assertEquals(listOf(50L to "Alena") to listOf("Alena"), catalog.marked(3) to catalog.details(3)!!.people)
        // the device is asked only about the photo where it sees the face
        val asked = fake.call("calls").content
        actions.removePerson(50, listOf(3))
        assertEquals(asked, fake.call("calls").content)
        assertEquals(listOf(1L) to listOf(1L), photos(50) to found(50))
        library.mark(50, listOf(3), true)
        val left = actions.mergePeople(51, 50)
        assertEquals(listOf(1L, 2L, 3L), photos(left))
    }
}
