package app.homephotos.core

import kotlin.test.AfterTest
import kotlin.test.Test
import kotlin.test.assertEquals
import kotlin.test.assertFailsWith
import kotlin.test.assertFalse
import kotlin.test.assertTrue

class FreeingTest {
    private val fake = FakeDevice()
    private var clock = 1_800_000_000L
    private val device = Device.plain(fake.port, Credentials("127.0.0.1", 0, "1", "secret", "s"), now = { clock * 1000 })
    private val db = JdbcDb()
    private val catalog = Catalog(db, "1")
    private val backup = Backup(db, catalog, device, Uploader(device) {}, now = { clock }, pause = {})
    /** The device knows these videos by their name and size only. */
    private val byName = Backup(db, catalog, device, Uploader(device, whole = 999) {}, { Carrier { f, _, _, stop, sent -> Uploader(device, 10_000_000, 999) {}.upload(f, f.modified, stop, sent) } }, { clock }, {})
    private val freeing = Freeing(db, catalog, backup, device, Uploader(device) {}) { clock }

    @AfterTest
    fun close() = fake.close()

    private fun photo(n: Int, name: String = "IMG_$n.jpg", taken: Long = 1_700_000_000) = MemoryFile("k$n", name, bytes(n, 500), takenAt = taken)
    private fun video(n: Int, size: Int = 3500) = MemoryFile("v$n", "VID_$n.mp4", bytes(n, size), "video/mp4")
    private fun prove(vararg files: LocalFile) = buildMap { freeing.prove(files.toList(), { false }) { l, p -> put(l.file.name, p) } }

    private fun backUp(vararg files: LocalFile, with: Backup = backup) {
        with.run(files.toList())
        clock += 700
        with.run(files.toList())
        assertEquals(files.size, with.counts()[State.SAFE])
    }

    private fun dayLater() {
        freeing.remember()
        clock += 86_400 + 60
    }

    private fun id(name: String) = catalog.items(Shelf.Library).single { it.name == name }.id

    @Test
    fun `offers only old files that are on the device`() {
        val old = photo(1)
        val new = photo(2, taken = 1_750_000_000)
        val trashed = photo(3)
        backUp(old, new, trashed)
        Actions(device, catalog).trash(listOf(id(trashed.name)))
        assertEquals(listOf(old), freeing.offer(listOf(old, new, trashed, photo(4)), 1_720_000_000).map { it.file })
    }

    @Test
    fun `what came less than a day ago is not proved`() {
        val p = photo(1)
        backUp(p)
        assertEquals(mapOf(p.name to Proof.FRESH), prove(p))
        assertFalse(freeing.ready)
        dayLater()
        assertTrue(freeing.ready)
        assertEquals(mapOf(p.name to Proof.HERE), prove(p))
        val q = photo(2)
        backUp(p, q)
        assertEquals(mapOf(p.name to Proof.HERE, q.name to Proof.FRESH), prove(p, q))
    }

    @Test
    fun `content is compared, not what is remembered`() {
        val files = List(6) { photo(it) }
        backUp(*files.toTypedArray())
        dayLater()
        files[1].bytes = bytes(99, 500)                             // changed in the phone behind the back of the system
        files[2].edited = true
        Actions(device, catalog).trash(listOf(id(files[3].name)))
        fake.set("gone" to listOf(id(files[4].name)))               // listed, but the device does not have it any more
        assertEquals(listOf(Proof.HERE, Proof.ABSENT, Proof.UNREADABLE, Proof.ABSENT, Proof.SILENT, Proof.HERE), prove(*files.toTypedArray()).values.toList())
    }

    @Test
    fun `video known by its name is compared at more places`() {
        val v = video(1, 3_000_000)
        backUp(v, with = byName)
        dayLater()
        assertEquals(mapOf(v.name to Proof.HERE), prove(v))
        val other = MemoryFile(v.key, v.name, v.bytes.copyOf().also { it[1_500_000]++ }, "video/mp4")
        assertEquals(mapOf(v.name to Proof.DIFFERENT), prove(other))
    }

    @Test
    fun `video stored in a smaller version is backed up and leaves only when Studio confirms it`() {
        val little = byteArrayOf(0, 0, 0, 20) + "ftyp".toByteArray() + bytes(8, 900)
        val name = "VID_1_komprese.mp4"
        val v = video(1, 60_000)
        var told: Map<String, Pair<Smaller, String>>? = null
        val studio = Carrier { f, _, _, stop, sent ->
            val s = Uploader(device) {}.upload(MemoryFile("s", name, little, "video/mp4"), f.modified, stop, sent)
            Sent(s.id, s.fresh, Smaller(s.id!!, little.size.toLong(), little.hex()))
        }
        fun phone(db: Db, catalog: Catalog) = Backup(db, catalog, device, Uploader(device, whole = 50_000) {}, { studio }, { clock }, {})
        val backup = phone(db, catalog)
        val freeing = Freeing(db, catalog, backup, device, Uploader(device) {}, { _, _ -> told }) { clock }
        backUp(v, with = backup)
        repeat(2) { backup.run(listOf(v)) }
        assertEquals(1, fake.uploads)
        assertEquals(State.SAFE, backup.lookUp(v, read = true).state)
        assertEquals(emptyList(), backup.notThere(listOf(v), read = true))
        dayLater()
        assertEquals(listOf(Leaving(v, id(name), last = true, size = little.size.toLong())), freeing.offer(listOf(v), 1_720_000_000))
        fun prove() = buildList { freeing.prove(listOf(v), { false }) { l, p -> add(l.last to p) } }.single()
        assertEquals(true to Proof.UNCONFIRMED, prove())        // Studio is silent
        told = emptyMap()
        assertEquals(true to Proof.UNCONFIRMED, prove())
        val sum = catalog.byId(id(name))!!.checksum
        val small = Smaller(id(name), little.size.toLong(), "")
        for (wrong in listOf(small.copy(id = 5) to sum, small.copy(size = 5) to sum, small to "x")) {
            told = mapOf(v.sha1() to wrong)
            assertEquals(Proof.UNCONFIRMED, prove().second)
        }
        told = mapOf(v.sha1() to (small to sum))
        assertEquals(true to Proof.HERE, prove())
        fake.set("gone" to listOf(small.id))
        assertEquals(Proof.SILENT, prove().second)
        fake.set("gone" to emptyList<Int>())
        Actions(device, catalog).trash(listOf(small.id))
        assertEquals(Proof.ABSENT, prove().second)
        assertEquals(emptyList(), freeing.offer(listOf(v), 1_720_000_000))
        backup.run(listOf(v))
        assertEquals(mapOf(State.TRASHED to 1), backup.counts())
    }

    @Test
    fun `video replaced by Studio is offered and leaves only when it is surely the one`() {
        val little = byteArrayOf(0, 0, 0, 20) + "ftyp".toByteArray() + bytes(8, 900)
        val (v, w) = listOf(video(1, 60_000), video(2, 61_000))
        val told = HashMap<String, Pair<Smaller, String>>()
        var answers = false
        val asked = mutableListOf<String>()
        val freeing = Freeing(db, catalog, backup, device, Uploader(device) {}, { files, _ ->
            asked += files.map { it.first }
            if (answers) told.filterKeys { k -> files.any { it.first == k } } else null
        }) { clock }
        backUp(v, w, with = byName)
        assertEquals(false, freeing.learn(listOf(v, w)))                // both are there in full
        assertEquals(emptyList(), asked)
        val original = id(v.name)
        val s = Uploader(device) {}.upload(MemoryFile("s", "VID_1_komprese.mp4", little, "video/mp4"), 1_700_000_000, { false }) {}
        Actions(device, catalog).trash(listOf(original))
        catalog.sync(device)
        dayLater()
        fun offer() = freeing.offer(listOf(v, w), 1_720_000_000).associate { it.file.name to it.last }
        fun prove(f: LocalFile = v) = buildList { freeing.prove(listOf(f), { false }) { l, p -> add(l.last to p) } }.single()
        assertEquals(mapOf(w.name to false), offer())
        assertEquals(null, freeing.learn(listOf(v, w)))                 // Studio is off
        answers = true
        assertEquals(false, freeing.learn(listOf(v, w)))                // an older one does not know
        assertEquals(mapOf(w.name to false), offer())
        val pair = Smaller(s.id!!, little.size.toLong(), "") to catalog.byId(s.id!!)!!.checksum
        told[nameKey(v.name, v.size)] = pair
        assertEquals(true, freeing.learn(listOf(v, w)))
        assertEquals(mapOf(v.name to true, w.name to false), offer())
        // compared with the original in the trash
        assertEquals(true to Proof.HERE, prove())
        val other = MemoryFile(v.key, v.name, v.bytes.copyOf().also { it[30_000]++ }, "video/mp4")
        assertEquals(true to Proof.DIFFERENT, prove(other))
        // the trash was emptied: the content has to be known to Studio
        fake.set("gone" to listOf(original))
        assertEquals(true to Proof.UNSURE, prove())
        told[v.sha1()] = pair
        assertEquals(true to Proof.HERE, prove())
        assertEquals(true to Proof.UNSURE, prove(other))
        answers = false
        assertEquals(true to Proof.UNCONFIRMED, prove())
    }

    @Test
    fun `a device in trouble ends it and what was proved stays`() {
        val files = List(3) { photo(it) }
        backUp(*files.toTypedArray())
        dayLater()
        val seen = mutableListOf<Proof>()
        assertFailsWith<DeviceException> {
            freeing.prove(files, { false }) { _, p ->
                seen += p
                fake.set("fail_next" to 99)
            }
        }
        assertEquals(listOf(Proof.HERE), seen)
    }

    @Test
    fun `the last look finds what has changed since`() {
        val files = List(3) { photo(it) }
        backUp(*files.toTypedArray())
        dayLater()
        val proved = mutableListOf<Leaving>()
        freeing.prove(files, { false }) { l, _ -> proved += l }
        assertEquals<List<LocalFile>>(files, freeing.still(proved))
        fake.call("write", "DELETE", "content", listOf(id(files[0].name)))      // from another phone
        files[1].edited = true
        assertEquals<List<LocalFile>>(listOf(files[2]), freeing.still(proved))
    }

    @Test
    fun `a mark from the future is not believed`() {
        val p = photo(1)
        backUp(p)
        dayLater()
        assertTrue(freeing.ready)
        clock -= 3 * 86_400       // the clock of the phone was wrong
        freeing.remember()
        assertFalse(freeing.ready)
    }
}
