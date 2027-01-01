package app.homephotos.core

import java.util.concurrent.CancellationException
import java.net.InetAddress
import java.net.ServerSocket
import kotlin.concurrent.thread
import kotlin.test.AfterTest
import kotlin.test.Test
import kotlin.test.assertEquals
import kotlin.test.assertFailsWith
import kotlin.test.assertNotNull
import kotlin.test.assertSame
import kotlin.test.assertTrue

class BackupTest {
    private val fake = FakeDevice()
    private var clock = 1_800_000_000L
    private val device = Device.plain(fake.port, Credentials("127.0.0.1", 0, "1", "secret", "s"), now = { clock * 1000 })
    private val db = JdbcDb()
    private val catalog = Catalog(db, "1")
    private val pauses = mutableListOf<Long>()
    private val uploader = Uploader(device, part = 1000, whole = 4000, pause = { pauses += it })
    private val backup = Backup(db, catalog, device, uploader, now = { clock }, pause = { pauses += it })

    @AfterTest
    fun close() = fake.close()

    private fun photo(n: Int, name: String = "IMG_$n.jpg", size: Int = 500) = MemoryFile("k$n", name, bytes(n, size))
    private fun video(n: Int, name: String = "VID_$n.mp4", size: Int = 3500) = MemoryFile("k$n", name, bytes(n, size), "video/mp4")

    /** Videos are confirmed by a later run, once the device had time to convert them. */
    private fun runTwice(files: List<LocalFile>, backup: Backup = this.backup) {
        backup.run(files)
        clock += 700
        assertEquals(End.FINISHED, backup.run(files))
    }

    /** The device knows such a video by its name and size only, like those from the official app and from its network drive. */
    private val byName = Backup(db, catalog, device, uploader, { Carrier { f, _, _, stop, sent -> Uploader(device, 1000, 999) {}.upload(f, f.modified, stop, sent) } }, { clock }, {})

    private fun state(f: LocalFile) = State.entries.single { s -> backup.rows(s).any { it.key == f.key } }
    private fun only() = catalog.items(Shelf.Library).single()

    @Test
    fun `progress tells waiting for the device from work in the phone`() {
        val seen = mutableListOf<Progress>()
        val (f, other) = listOf(photo(1, size = 20_000_000), photo(2))
        Backup(db, catalog, device, Uploader(device) { pauses += it }, now = { clock }, pause = { pauses += it }).run(listOf(f)) { seen += it }
        assertEquals(listOf(null, 0L), seen.take(2).map { p -> p.waits?.let { p.sent } })       // read first, then waiting for the connection
        val sending = seen.drop(2).filter { it.file != null }
        assertTrue(sending.size > 1 && sending.dropLast(1).all { it.waits == null })
        assertTrue(sending.last().run { sent == f.size && waits != null })                       // all of it is out, the answer is not here
        // a large file is followed by a longer pause, however fast it went
        pauses.clear()
        val big = photo(3, size = 24_000_000)
        Backup(db, catalog, device, Uploader(device) { pauses += it }, now = { clock }, pause = {}).run(listOf(big, other))
        assertTrue(pauses.single() in 6000L..10_000L)
    }

    @Test
    fun `sends photos and videos once and byte for byte`() {
        val files = listOf(photo(1), photo(2, size = 4500), video(3))
        assertEquals(End.FINISHED, backup.run(files))
        assertEquals(mapOf(State.SAFE to 2, State.WAITING to 1), backup.counts())
        clock += 700
        backup.run(files)
        assertEquals(mapOf(State.SAFE to 3), backup.counts())
        val sent = fake.uploads
        for (item in catalog.items(Shelf.Library)) {
            assertEquals(files.single { it.name == item.name }.bytes.hex(), fake.call("file", item.id).content)
            assertNotNull(item.shot, "${item.name} has a date")
        }
        backup.run(files)
        assertEquals(sent, fake.uploads)
    }

    @Test
    fun `original is downloaded in parts with pauses`() {
        val v = video(1)
        backup.run(listOf(v))
        val out = java.io.ByteArrayOutputStream()
        val pauses = mutableListOf<Long>()
        device.download(only().id, out, part = 1000, pause = { pauses += it })
        assertEquals(v.bytes.hex(), out.toByteArray().hex())
        assertEquals(3, pauses.size)
    }

    @Test
    fun `date is the same whichever way the file was sent`() {
        backup.run(listOf(photo(1), photo(2, size = 4500)))
        assertEquals(1, catalog.items(Shelf.Library).map { it.shot }.distinct().size)
    }

    @Test
    fun `does not send what the official app sent before`() {
        val p = photo(1)
        val v = video(2)
        val renamed = MemoryFile("k9", "holiday.mp4", bytes(5, 3500), "video/mp4")
        backup.run(listOf(p, v, MemoryFile("old", "VID_5.mp4", renamed.bytes, "video/mp4")))
        val sent = fake.uploads
        // a new phone: nothing remembered, photo renamed, one video renamed
        val db2 = JdbcDb()
        val fresh = Backup(db2, Catalog(db2, "1"), device, uploader, pause = {})
        fresh.run(listOf(MemoryFile("a", "other.jpg", p.bytes), v, renamed))
        assertEquals(mapOf(State.SAFE to 3), fresh.counts())
        assertEquals(sent, fake.uploads)
    }

    @Test
    fun `different video of the same size and another name is sent`() {
        backup.run(listOf(video(1)))
        backup.run(listOf(video(1), video(2)))
        assertEquals(2, catalog.items(Shelf.Library).size)
    }

    @Test
    fun `accepted is not safe until the device lists it`() {
        fake.set("hold" to true)
        val p = photo(1)
        backup.run(listOf(p))
        assertEquals(State.WAITING, state(p))
        backup.run(listOf(p))
        assertEquals(1, fake.uploads)
        assertEquals(listOf(State.WAITING), backup.notThere(listOf(p), read = false).map { it.state })
        fake.call("release")
        catalog.sync(device)
        assertEquals(emptyList(), backup.notThere(listOf(p), read = false))     // it is among the photos of the device by now
        backup.run(listOf(p))
        assertEquals(State.SAFE, state(p))
    }

    @Test
    fun `sends again what the device threw away and gives up loudly`() {
        fake.set("hold" to true)
        val p = photo(1)
        backup.run(listOf(p))
        repeat(2) {
            fake.call("release", true)
            clock += 700
            backup.run(listOf(p))
            assertEquals(State.WAITING, state(p))
        }
        assertEquals(3, fake.uploads)
        fake.call("release", true)
        clock += 700
        backup.run(listOf(p))
        assertEquals(State.FAILED, state(p))
        assertEquals(Why.THROWN_AWAY, backup.rows(State.FAILED).single().why)
        fake.set("hold" to false)
        backup.sendAgain(listOf(p.key))
        backup.run(listOf(p))
        assertEquals(State.SAFE, state(p))
    }

    @Test
    fun `videos go in one piece and are believed only after a while`() {
        val backup = Backup(db, catalog, device, Uploader(device, part = 1000, whole = 5000, pause = {}), now = { clock }, pause = {})
        fake.set("drops_parts" to true)
        val v = video(1)
        val seen = mutableListOf<Long>()
        backup.run(listOf(v)) { seen += it.sent }
        assertEquals(1, fake.uploads)
        assertTrue(v.size in seen)
        assertEquals(v.bytes.hex(), fake.call("file", only().id).content)
        assertEquals(State.WAITING, state(v))       // listed already
        clock += 700
        backup.run(listOf(v))
        assertEquals(State.SAFE, state(v))
        assertEquals(1, fake.uploads)
        // the same video under another name is not sent again
        val copy = MemoryFile("copy", "other.mp4", v.bytes, "video/mp4")
        backup.run(listOf(v, copy))
        assertEquals(State.SAFE, state(copy))
        assertEquals(1, fake.uploads)
        // lost later: the phone does not go on saying that it is there
        fake.call("add", "Content", listOf(mapOf("id" to only().id)), 20)
        catalog.sync(device)
        assertEquals(Mark(State.MISSING, true), backup.lookUp(v, read = true))
    }

    @Test
    fun `what the device refuses in one piece goes in parts`() {
        val backup = Backup(db, catalog, device, Uploader(device, part = 1000, whole = 5000, pause = {}), now = { clock }, pause = {})
        fake.set("most" to 3000)
        val v = video(1)
        backup.run(listOf(v))
        clock += 700
        backup.run(listOf(v))
        assertEquals(State.SAFE, state(v))
        assertEquals(v.bytes.hex(), fake.call("file", only().id).content)
        val w = video(2)
        backup.run(listOf(v, w))
        clock += 700
        backup.run(listOf(v, w))
        assertEquals(State.SAFE, state(w))
        assertEquals(10, fake.uploads)      // refused once and then four parts, each of them
    }

    @Test
    fun `a large photo thrown away is not sent over and over`() {
        fake.set("drops_parts" to true)
        val v = photo(1, size = 4500)
        runTwice(listOf(v))
        assertEquals(State.FAILED, state(v))
        assertEquals(Why.THROWN_AWAY, backup.rows(State.FAILED).single().why)
        assertEquals(5, fake.uploads)
        clock += 10_000
        backup.run(listOf(v))
        assertEquals(5, fake.uploads)
        assertEquals(State.FAILED, state(v))
    }

    @Test
    fun `a file cut short or a stop on the way is no trouble of the device`() {
        val backup = Backup(db, catalog, device, Uploader(device, whole = 1_000_000, pause = {}), now = { clock }, pause = {})
        val short = object : LocalFile by video(1, size = 200_000) {
            var opened = 0
            override fun open() = bytes(1, if (opened++ == 0) 200_000 else 100_000).inputStream()
        }
        assertEquals(End.FINISHED, backup.run(listOf(short)))
        assertEquals(Why.CHANGED, backup.rows(State.FAILED).single().why)
        val v = video(2, size = 300_000)
        var going = false
        assertEquals(End.STOPPED, backup.run(listOf(v), stop = { going }) { if (it.sent > 0) going = true })
        assertEquals(State.MISSING, state(v))
        runTwice(listOf(v), backup)
        assertEquals(State.SAFE, state(v))
    }

    @Test
    fun `videos too large for the device go through Studio and wait for it`() {
        class Fake : Carrier {
            var word: String? = "off"
            val asked = mutableListOf<String>()
            override fun carry(f: LocalFile, sum: String, user: Long, stop: () -> Boolean, progress: (Long) -> Unit): Sent {
                asked += f.name
                word?.let { throw StudioTrouble(it) }
                assertEquals(100, user)
                assertEquals(f.sha1(), sum)
                progress(f.size)
                fake.call("photo", 70 + asked.size, "2024-01-01 10:00:00", kw = mapOf("filename" to f.name, "filesize" to f.size, "type" to 2, "checksum" to nameKey(f.name, f.size)))
                return Sent(70L + asked.size, true)
            }
        }
        var studio: Fake? = null
        val backup = Backup(db, catalog, device, uploader, { studio }, now = { clock }, pause = {})
        val files = listOf(video(1, size = 5000), video(2, size = 6000), photo(3))
        fun why() = backup.rows(State.MISSING).map { "${it.why} ${it.detail}" }.distinct()
        assertEquals(End.FINISHED, backup.run(files))
        assertEquals(1, fake.uploads)                // the photo did not wait for them
        assertEquals(mapOf(State.SAFE to 1, State.MISSING to 2), backup.counts())
        assertEquals(listOf("STUDIO none"), why())
        studio = Fake()
        backup.run(files)
        assertEquals(1, studio.asked.size)           // it is off, so nobody asks about the other one
        assertEquals(listOf("STUDIO off"), why())
        studio.word = "copy"
        backup.run(files)
        assertEquals(mapOf(State.SAFE to 1, State.FAILED to 2), backup.counts())
        assertEquals(3, studio.asked.size)
        studio.word = null
        clock += 1000
        backup.run(files)
        assertEquals(mapOf(State.SAFE to 1, State.WAITING to 2), backup.counts())
        assertEquals(5, studio.asked.size)
        assertEquals(1, fake.uploads)
    }

    /** The network drive: [sum] is what the device calls the file, nobody knows what that is for photos. */
    private inner class Drive(val sum: (LocalFile) -> String) : Carrier {
        val asked = mutableListOf<String>()
        var word: String? = null
        var damage = false
        override fun carry(f: LocalFile, sum: String, user: Long, stop: () -> Boolean, progress: (Long) -> Unit): Sent {
            asked += f.name
            word?.let { throw StudioTrouble(it) }
            val raw = (f as MemoryFile).bytes.copyOf().also { if (damage) it[3]++ }
            val id = 70L + asked.size
            fake.call("photo", id, "2024-01-01 10:00:00", kw = mapOf("filename" to f.name, "filesize" to f.size, "type" to if (f.isVideo) 2 else 1, "checksum" to sum(f), "raw_hex" to raw.hex()))
            return Sent(id, true)
        }
    }

    @Test
    fun `everything goes through the computer when the user wants it`() {
        for ((n, sum) in listOf<(LocalFile) -> String>({ nameKey(it.name, it.size) }, { it.sha1() }, { "f".repeat(40) }).withIndex()) {
            val drive = Drive(sum)
            var computer = false
            var on: Carrier? = null
            val backup = Backup(db, catalog, device, uploader, { on }, { clock }, {}, { computer })
            val before = fake.uploads
            val (direct, p, v) = listOf(photo(10 * n + 1), photo(10 * n + 2), video(10 * n + 3, size = 700))
            val files = listOf(direct, p, v)
            backup.run(listOf(direct))
            computer = true
            backup.run(files)                           // no computer: they wait, nothing goes the other way
            assertEquals(listOf("STUDIO none"), backup.rows(State.MISSING).map { "${it.why} ${it.detail}" }.distinct())
            on = drive
            backup.run(files)
            assertEquals(listOf(p.name, v.name).sorted(), drive.asked.sorted())     // what was sent directly is not sent again
            clock += 700
            backup.run(files)
            assertEquals(mapOf(State.SAFE to 3), backup.counts())
            assertEquals(before + 1, fake.uploads)
            // the comparison is remembered, the device is not asked for the content in every run
            pauses.clear()
            backup.run(files)
            assertEquals(mapOf(State.SAFE to 3), backup.counts())
            assertEquals(emptyList(), pauses)           // there is one before every look at the content
            assertEquals(2, drive.asked.size)
            // nothing in the phone relies on the name only
            assertEquals(setOf(State.SAFE), files.map { backup.lookUp(it, read = false).state }.toSet())
            assertTrue(files.all { backup.there(it) != null })
            backup.run(emptyList())
        }
    }

    @Test
    fun `files without a date inside get it from the phone`() {
        for ((n, there) in listOf(0L, clock + 7200).withIndex()) {       // the device has none, or the time it got the file
            var id = 0L
            val drive = Carrier { f, _, _, _, _ ->
                id = 80L + n
                fake.call("photo", id, kw = mapOf("filename" to f.name, "filesize" to f.size, "checksum" to f.sha1(), "taken_at" to there, "stored_at" to clock))
                Sent(id, true)
            }
            val backup = Backup(db, catalog, device, uploader, { drive }, { clock }, {}, { true })
            backup.run(listOf(photo(50 + n)))
            assertEquals(mapOf(State.SAFE to 1), backup.counts())
            assertEquals(Dates.toWall(1_700_000_000), db.long("SELECT taken_at FROM c_content WHERE id=?", id))
        }
        // one taken a while ago has the right date
        val stored = Catalog.Stored(1, false, true, "", false, false, 1, taken = clock - 3000, stored = clock)
        assertEquals(listOf(false, true), listOf(stored.misses(clock - 10_000), stored.misses(clock - 400_000)))
    }

    @Test
    fun `a damaged copy from the computer is not a backup and files that are not filed stop the queue`() {
        val drive = Drive { nameKey(it.name, it.size) }
        val backup = Backup(db, catalog, device, uploader, { drive }, { clock }, {}, { true })
        drive.damage = true
        val p = photo(1)
        backup.run(listOf(p))
        assertEquals(State.WAITING, state(p))
        clock += 700
        backup.run(listOf(p))
        assertEquals(State.FAILED, state(p))
        assertEquals(Why.DIFFERENT_THERE, backup.rows(State.FAILED).single().why)
        drive.damage = false
        drive.word = "refused"
        drive.asked.clear()
        backup.run(List(5) { photo(20 + it) })
        assertEquals(2, drive.asked.size)
        assertEquals(mapOf(State.FAILED to 2, State.MISSING to 3), backup.counts())
        assertEquals(0, fake.uploads)
    }

    @Test
    fun `failed file is tried again later`() {
        fake.set("chunk_fail" to 1)
        val v = photo(1, size = 4500)
        backup.run(listOf(v))
        assertEquals(State.FAILED, state(v))
        clock += 1000
        runTwice(listOf(v))
        assertEquals(State.SAFE, state(v))
        assertEquals(v.bytes.hex(), fake.call("file", only().id).content)
    }

    @Test
    fun `stops bothering a device that does not answer`() {
        fake.set("chunk_fail" to 100)
        val files = (1..10).map { photo(it, size = 4500) }
        assertEquals(End.BROKE, backup.run(files))
        assertEquals(1, fake.uploads)
        // the next run comes too early and sends nothing at all
        assertEquals(End.UNREACHABLE, backup.run(files))
        assertTrue(backup.error is DeviceResting)
        assertEquals(1, fake.uploads)
    }

    @Test
    fun `a device without storage stops the whole queue and no file is blamed`() {
        fake.set("no_volume" to true)
        val files = List(3) { photo(it) }
        assertEquals(End.BROKE, backup.run(files))
        assertTrue(backup.error is NoStorage)
        assertEquals(mapOf(State.MISSING to 3), backup.counts())
        fake.set("no_volume" to false)
        backup.run(files)
        assertEquals(mapOf(State.SAFE to 3), backup.counts())
    }

    @Test
    fun `files taken out of the queue are not sent until asked for`() {
        val (a, b, c) = List(3) { photo(it) }
        // one while the queue runs, when its turn has not come yet
        backup.run(listOf(a, b, c)) { p -> if (p.done == 0) backup.drop((p.queue.drop(1) - c).map { it.key } - a.key) }
        assertEquals(mapOf(State.SAFE to 2, State.SKIPPED to 1), backup.counts())
        backup.run(listOf(a, b, c))
        assertEquals(State.SKIPPED, state(b))
        val new = photo(7)
        fake.set("no_volume" to true)
        backup.run(listOf(a, b, c, new))
        fake.set("no_volume" to false)
        backup.drop()
        backup.run(listOf(a, b, c, new, photo(8)))
        assertEquals(mapOf(State.SAFE to 3, State.SKIPPED to 2), backup.counts())       // what comes later is sent
        backup.sendAgain(listOf(b.key))
        backup.run(listOf(a, b, c, new, photo(8)))
        assertEquals(State.SAFE, state(b))
    }

    @Test
    fun `a backup is cut short while the device is silent`() {
        ServerSocket(0, 5, InetAddress.getByName("127.0.0.1")).use { silent ->
            val device = Device.plain(silent.localPort, Credentials("127.0.0.1", 0, "1", "secret", "s"))
            val own = Backup(db, catalog, device)
            val began = System.nanoTime()
            val cutter = thread {
                silent.accept()
                Thread.sleep(300)
                device.cut()
            }
            assertEquals(End.STOPPED, own.run(listOf(photo(1))))
            cutter.join()
            assertTrue(System.nanoTime() - began < 20_000_000_000)
            device.cut()        // nothing runs, so the next one is not touched
            assertEquals(5L, device.long { device.doze(1); 5L })
        }
    }

    @Test
    fun `device gets time to breathe between parts and files`() {
        backup.run(listOf(photo(1), photo(2, size = 4500)))
        // some of the five parts have a successor of their own, then come the next file and the wait for the list
        assertTrue(pauses.count { it >= 1000 } >= 5, "$pauses")
        assertTrue(pauses.all { it >= 1000 }, "$pauses")
    }

    @Test
    fun `interrupted upload goes on where it stopped`() {
        val v = photo(1, size = 4500)
        var asked = 0
        assertEquals(End.STOPPED, backup.run(listOf(v), stop = { ++asked > 6 }))
        val before = fake.uploads
        assertTrue(before in 1..3, "$before parts")
        runTwice(listOf(v))
        assertEquals(State.SAFE, state(v))
        assertEquals(5, fake.uploads)
        assertEquals(v.bytes.hex(), fake.call("file", only().id).content)
    }

    @Test
    fun `video stored wrongly is not reported as safe`() {
        fake.set("hold" to true)
        val v = video(1, size = 4500)
        byName.run(listOf(v))
        fake.call("release")
        catalog.sync(device)
        fake.call("damage", only().id)
        clock += 700
        byName.run(listOf(v))
        assertEquals(State.FAILED, state(v))
    }

    @Test
    fun `photo deleted on the device does not come back by itself`() {
        val p = photo(1)
        backup.run(listOf(p))
        val actions = Actions(device, catalog)
        actions.trash(listOf(only().id))
        backup.run(listOf(p))
        assertEquals(State.TRASHED, state(p))
        assertEquals(1, fake.uploads)
        backup.sendAgain(listOf(p.key))
        backup.run(listOf(p))
        assertEquals(State.SAFE, state(p))
        assertEquals(1, catalog.items(Shelf.Library).size)
    }

    @Test
    fun `photo removed for good stays removed until asked for`() {
        val p = photo(1)
        backup.run(listOf(p))
        fake.call("add", "Content", listOf(mapOf("id" to only().id)), 20)
        backup.run(listOf(p))
        assertEquals(State.REMOVED, state(p))
        assertEquals(1, fake.uploads)
    }

    @Test
    fun `everything is sent again after a factory reset`() {
        val files = listOf(photo(1), photo(2), photo(3))
        backup.run(files)
        fake.call("reset")
        backup.run(files)
        assertEquals(mapOf(State.SAFE to 3), backup.counts())
        assertEquals(6, fake.uploads)
    }

    @Test
    fun `a copy at the other user is not a backup`() {
        val p = photo(1)
        fake.call("photo", 7, "2024-01-01 10:00:00", kw = mapOf("user_id" to 200, "filesize" to p.size, "checksum" to p.sha1()))
        backup.run(listOf(p))
        assertEquals(1, fake.uploads)
        assertEquals(State.SAFE, state(p))
    }

    @Test
    fun `same photo in two folders is sent once`() {
        val a = photo(1)
        val b = MemoryFile("copy", "copy.jpg", a.bytes)
        backup.run(listOf(a, b))
        assertEquals(1, fake.uploads)
        assertEquals(mapOf(State.SAFE to 2), backup.counts())
    }

    @Test
    fun `file changed during the upload is not trusted`() {
        val p = photo(1).apply { edited = true }
        backup.run(listOf(p))
        assertEquals(Why.CHANGED, backup.rows(State.FAILED).single().why)
    }

    @Test
    fun `refused type is told apart`() {
        fake.set("unsupported" to listOf("avif"))
        val p = photo(1, "a.avif")
        backup.run(listOf(p))
        backup.run(listOf(p))
        assertEquals(State.REFUSED, state(p))
        assertEquals(1, fake.uploads)
    }

    @Test
    fun `old photos can be left out`() {
        val old = photo(1)
        backup.run(listOf(old), send = false)
        assertEquals(mapOf(State.MISSING to 1), backup.counts())
        backup.skipMissing()
        backup.run(listOf(old, photo(2)))
        assertEquals(State.SKIPPED, state(old))
        assertEquals("IMG_2.jpg", only().name)
        backup.sendAgain(listOf(old.key))
        backup.run(listOf(old, photo(2)))
        assertEquals(mapOf(State.SAFE to 2), backup.counts())
    }

    @Test
    fun `unknown credentials send nothing`() {
        val stranger = Catalog(JdbcDb(), "99")
        assertFailsWith<DeviceException> { Backup(JdbcDb(), stranger, device, pause = {}).run(listOf(photo(1))) }
        assertEquals(0, fake.uploads)
    }

    @Test
    fun `progress follows the bytes that went out`() {
        val files = listOf(video(1, size = 200_000), photo(2, size = 150_000))
        val large = Uploader(device, part = 100_000, pause = {})
        val seen = mutableListOf<Progress>()
        Backup(db, catalog, device, large, now = { clock }, pause = {}).run(files) { seen += it }
        for ((n, f) in seen.last().queue.withIndex()) {
            val sent = seen.filter { it.done == n }.map { it.sent }
            assertEquals(sent.sorted(), sent)
            assertEquals(f.size, sent.last())
            assertTrue(sent.size > 3, "$sent")
        }
        assertEquals(2, seen.last().done)
        val stored = catalog.items(Shelf.Library).associate { it.name to fake.call("file", it.id).content }
        assertEquals(files.associate { it.name to it.bytes.hex() }, stored)
    }

    @Test
    fun `only the files picked by hand are sent`() {
        val files = listOf(photo(1), photo(2), photo(3))
        backup.choose(files.take(1))
        assertEquals(setOf("k1"), backup.chosen())
        backup.run(files, only = backup.chosen())
        assertEquals(State.SAFE, state(files[0]))
        assertEquals(State.MISSING, state(files[1]))
        assertEquals(1, fake.uploads)
    }

    @Test
    fun `phone tells what is on the device without asking it`() {
        val p = photo(1)
        val v = video(2, size = 4500)
        assertEquals(Mark(null, false), backup.lookUp(p, read = true))      // nothing is known before the first download
        fake.call("photo", 7, "2024-01-01 10:00:00", kw = mapOf("filename" to "edited.jpg", "filesize" to 77))
        byName.run(listOf(p, v, photo(9, size = 640)))
        val db2 = JdbcDb()
        val other = Catalog(db2, "1").also { it.sync(device) }
        val fresh = Backup(db2, other, device, uploader, pause = {})
        fake.close()        // from now on the device cannot answer
        fun mark(f: LocalFile, read: Boolean = true) = fresh.lookUp(f, read)
        assertEquals(Mark(State.SAFE, true), mark(v, read = false))
        assertEquals(Mark(null, false), mark(MemoryFile("a", "renamed.jpg", p.bytes), read = false))
        assertEquals(Mark(State.SAFE, true), mark(MemoryFile("a", "renamed.jpg", p.bytes)))
        assertEquals(Mark(State.MISSING, true), mark(photo(5)))
        assertEquals(Mark(State.MISSING, true), mark(photo(6, size = 999), read = false))
        assertEquals(Mark(null, false), mark(video(8, size = 4500)))                     // same size as another video, content unknown
        assertEquals(Mark(null, false), mark(photo(4, "edited.jpg", size = 99)))
    }

    @Test
    fun `files that are only in the phone take their place among the others`() {
        val sent = photo(1)
        val new = photo(2, size = 900)
        backup.run(listOf(sent))
        val left = backup.notThere(listOf(sent, new), read = true)
        assertEquals(listOf(new.key to State.MISSING), left.map { it.file.key to it.state })
        backup.run(listOf(sent, new), send = false)
        backup.skipMissing()       // left out of the backup is still not on the device
        assertEquals(listOf(State.MISSING), backup.notThere(listOf(sent, new), read = false).map { it.state })
        assertFailsWith<CancellationException> { backup.notThere(listOf(new), read = false) { true } }

        fun item(id: Long, shot: Long?) = Item(id, shot, false, 0, "$id", 0, favorite = false, mine = true)
        val there = listOf(item(1, 50), item(2, 30), item(3, null))
        assertEquals(listOf(-1L, 1L, -2L, 2L, -3L, 3L), together(there, listOf(item(-1, 60), item(-2, 40), item(-3, 10))).map { it.id })
        assertEquals(listOf(-1L), together(emptyList(), listOf(item(-1, 60))).map { it.id })
        assertSame(there, together(there, emptyList()))
        assertTrue(left[0].item().id < 0)
    }
}
