package app.homephotos.core

import java.io.Closeable
import java.io.File
import java.time.LocalDate
import kotlin.test.AfterTest
import kotlin.test.Test
import kotlin.test.assertContentEquals
import kotlin.test.assertEquals
import kotlin.test.assertFailsWith
import kotlin.test.assertFalse
import kotlin.test.assertTrue
import kotlinx.serialization.json.JsonArray
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive

private class FakeStudio : Closeable {
    private val process = ProcessBuilder("python3", javaClass.getResource("/fake_studio.py")!!.path, System.getProperty("repo"))
        .redirectError(ProcessBuilder.Redirect.INHERIT).start()
    private val output = process.inputStream.bufferedReader()
    val port = output.readLine().toInt()

    fun call(line: String): String {
        process.outputStream.apply { write("$line\n".toByteArray()); flush() }
        return output.readLine()
    }

    fun invitation(): Pair<Computer, String> {
        val o = parse(call("code").substringAfter(':')) as JsonObject
        return Computer((o["hosts"] as JsonArray).map { (it as JsonPrimitive).content }, port, o.text("key")!!) to o.text("code")!!
    }

    override fun close() = process.destroy()
}

class StudioTest {
    private val fake = FakeStudio()
    @AfterTest fun close() = fake.close()

    private fun join(serial: String = "serial") = fake.invitation().let { (c, code) -> Studio.join(c, code, "Můj telefon", serial) }

    @Test
    fun `phone pairs with the code and gets the numbers of photos`() {
        val (computer, code) = fake.invitation()
        assertEquals("127.0.0.2", computer.hosts[0])
        val p = Studio.join(computer, code, "Můj telefon", "serial")
        assertEquals("127.0.0.1", p.computer.hosts[0])      // the address that answered comes first from now on
        assertEquals("""["M\u016fj telefon"]""", fake.call("names"))
        assertFalse(p.key in "$p")
        fake.call("""{"text": [5, 3], "said": [7], "look": [[9, 5.0], [2, 3.0], [4, 1.0]]}""")
        val studio = Studio(p)
        assertTrue(studio.describes("serial"))
        assertEquals(Heard(listOf(5, 3), listOf(7), setOf(2021)), studio.find("účet 2021"))
        assertEquals(listOf(9L, 2L), studio.look("pes na pláži", "cs"))
        assertEquals("""[["pes na pl\u00e1\u017ei", "cs"]]""", fake.call("asked"))
        // the code works once
        assertEquals(403, assertFailsWith<DeviceException> { Studio.join(computer, code, "x", "serial") }.status)
    }

    @Test
    fun `refusals and silence are told apart`() {
        val p = join()
        fake.call("""{"describe": false}""")
        assertFalse(Studio(p).describes("serial"))
        assertEquals(503, assertFailsWith<DeviceException> { Studio(p).look("pes", "cs") }.status)
        fake.call("drop")
        assertEquals(401, assertFailsWith<DeviceException> { Studio(p).find("pes") }.status)
        fake.call("off")
        assertEquals(0, assertFailsWith<DeviceException> { Studio(p).find("pes") }.status)
    }

    @Test
    fun `another computer never gets the code or the key`() {
        val p = join()
        val (computer, code) = fake.invitation()
        val wrong = "0".repeat(64)
        assertEquals(0, assertFailsWith<DeviceException> { Studio.join(computer.copy(fingerprint = wrong), code, "x", "serial") }.status)
        assertEquals(0, assertFailsWith<DeviceException> { Studio(p.copy(computer = p.computer.copy(fingerprint = wrong))).find("x") }.status)
        Studio.join(computer, code, "x", "serial")          // so the code is still unused
    }

    @Test
    fun `studio of another device is refused`() {
        assertFailsWith<OtherLibrary> { join("other") }
        val studio = Studio(join())
        fake.call("""{"device": "S9"}""")
        assertFailsWith<OtherLibrary> { studio.describes("serial") }
        assertTrue(studio.describes(""))
    }

    @Test
    fun `names and photos of trips are the same on both sides`() {
        val studio = Studio(join())
        val choices = TripChoices(JdbcDb()) { 5000 }
        fun share() = choices.merge(studio.trips(choices.all(), "serial")!!)
        val rovinj = TripChoice(null, "Rovinj", listOf(1, 2, 3), 1000)
        val photo = TripChoice(2, null, listOf(2), 1000)
        fake.call("""{"trips": [{"name": "Rovinj", "ids": [1, 2, 3], "at": 1000}, {"photo": 2, "ids": [2], "at": 1000}]}""")
        assertTrue(share())
        assertEquals(setOf(rovinj, photo), choices.all().toSet())
        assertFalse(share())

        // renamed in the phone, and then in Studio
        choices.merge(listOf(TripChoice(null, "Moře 🌊", listOf(1, 2, 3, 4), 2000)))
        assertFalse(share())
        assertTrue("Mo\\u0159e" in fake.call("trips") && "Rovinj" !in fake.call("trips"))
        fake.call("""{"trips": [{"name": "", "ids": [1, 2, 3, 4], "at": 3000}]}""")
        assertTrue(share())
        assertEquals(listOf(photo, TripChoice(null, "", listOf(1, 2, 3, 4), 3000)), choices.all())
        assertTrue("\"photo\": 2" in fake.call("trips"))
    }

    @Test
    fun `people added to photos are the same on both sides`() {
        val studio = Studio(join())
        var clock = 5000L
        val marks = PersonMarks(JdbcDb()) { clock }
        fun share() = marks.merge(studio.marks(marks.all(), "serial")!!)
        marks.put(50, listOf(1, 2), true)
        assertFalse(share())
        fake.call("""{"marks": [[50, 1, 0, 6000], [51, 3, 1, 10]]}""")      // taken back on the computer, whose clock is ahead
        assertTrue(share())
        assertEquals(listOf(emptySet(), setOf(3L)), listOf(50L, 51L).map { marks.photos(it) - 2 })
        marks.put(50, listOf(1), true)
        assertFalse(share())
        assertEquals("[[51, 3, 1, 10], [50, 2, 1, 5000], [50, 1, 1, 6001]]", fake.call("marks"))
        assertFailsWith<OtherLibrary> { studio.marks(marks.all(), "other") }
        fake.call("""{"moving": [7, 12]}""")
        assertEquals(listOf(7L, 12L), studio.motion("serial"))
        fake.call("old")
        assertEquals(null, studio.marks(emptyList(), "serial"))
        assertEquals(null, studio.motion("serial"))
    }

    @Test
    fun `faces put aside are the same on both sides`() {
        val studio = Studio(join())
        val hidden = HiddenFaces(JdbcDb())
        fun share(meanwhile: () -> Unit = {}): Boolean {
            val told = hidden.unsent()
            val all = studio.hidden(told, "serial")!!
            meanwhile()
            return hidden.merge(told, all)
        }
        hidden.put(listOf(900, 901), true)
        assertFalse(share())
        assertEquals("[[900, 0], [901, 0]]", fake.call("hidden"))
        assertEquals(emptyList(), hidden.unsent())
        fake.call("""{"hidden": [[900, 0, 0], [902, 50, 1]]}""")       // offered again on the computer, and somebody was refused there
        assertTrue(share())
        assertFalse(share())
        hidden.put(listOf(901), false)
        share { hidden.put(listOf(903), true); hidden.put(listOf(901), true) }      // changed while the answer was on its way
        assertEquals("[[902, 50]]", fake.call("hidden"))
        assertEquals(listOf(901L to true, 903L to true), hidden.unsent())
        assertFalse(share())
        assertEquals("[[901, 0], [902, 50], [903, 0]]", fake.call("hidden"))
        assertFailsWith<OtherLibrary> { studio.hidden(emptyList(), "other") }
        fake.call("old")
        assertEquals(null, studio.hidden(emptyList(), "serial"))
    }

    @Test
    fun `photo is changed by the computer and comes back in pieces`() {
        val studio = Studio(join())
        fun file(n: Int) = File.createTempFile("file", ".png").apply { writeBytes(byteArrayOf(0x89.toByte(), 'P'.code.toByte(), 'N'.code.toByte(), 'G'.code.toByte()) + ByteArray(n) { it.toByte() }) }
        val (mask, patch) = file(300) to file(500)
        fun why(what: () -> Unit) = assertFailsWith<EditingFailed> { what() }.why
        fun done(job: String, step: Step): Edited {
            repeat(200) {
                studio.editState(job, step).let { if (it.phase == "done") return it }
                Thread.sleep(10)
            }
            error("Not done")
        }
        fake.call("""{"mask": "$mask", "patch": "$patch", "at": [1, 2, 3, 4, 40, 30], "hold": true}""")
        val job = studio.editOpen(7, "serial")
        done(job, Step.OPEN)
        val line = Line(0.05f, listOf(0.25f to 0.5f, 0.75f to 0.5f))
        studio.editErase(job, listOf(line), emptyList())
        while (studio.editState(job, Step.ERASE).phase == "wait") Thread.sleep(10)
        assertEquals("run" to 0.4f, studio.editState(job, Step.ERASE).run { phase to part })
        assertEquals("busy", why { studio.editFront(job, emptyList()) })
        fake.call("""{"hold": false}""")
        assertEquals(Patch(1, 1, 2, 3, 4, 40, 30), done(job, Step.ERASE).patch)
        val got = File.createTempFile("got", ".png")
        studio.editPatch(job, 1, got)
        assertContentEquals(patch.readBytes(), got.readBytes())
        fake.call("""{"stamp": {"strokes": [{"r": 0.01, "p": [[0.1, 0.9], [0.3, 0.9]]}, {"r": 1}], "texts": ["Galaxy S20+"], "dates": [[1000000000, false]]}, "undated": [8]}""")
        studio.editStamp(job, listOf(1))
        val stamp = Stamp(listOf(Line(.01f, listOf(.1f to .9f, .3f to .9f))), listOf("Galaxy S20+"), null, emptyList())
        assertEquals(stamp, done(job, Step.STAMP).stamp)
        fake.call("""{"undated": [7]}""")
        studio.editStamp(job, emptyList())
        assertEquals(stamp.copy(days = listOf(Day(1_000_000_000, false))), done(job, Step.STAMP).stamp)
        assertEquals("empty", why { studio.stamps("serial") })
        fake.call("""{"stamps": [7, 8, 9]}""")
        studio.stampMark(7, true, "serial")
        studio.stampMark(8, false, "serial")
        assertEquals(Stamps(setOf(9), setOf(7), 4), studio.stamps("serial"))
        assertFailsWith<OtherLibrary> { studio.stamps("other") }
        studio.editWords(job, "zima ❄", true, listOf(1))
        assertEquals(2, done(job, Step.WORDS).patch!!.id)
        studio.editColors(job, listOf(1, 2))
        assertTrue(done(job, Step.COLORS).patch!!.colors)
        studio.editPaint(job, listOf(Line(.05f, listOf(.123456f to .5f), ink = "#e53935"), Line(.1f, listOf(.2f to .5f), ink = "")), "", listOf(1))
        assertEquals(4, done(job, Step.PAINT).patch!!.id)
        assertTrue(""""strokes": [{"r": 0.05, "p": [[0.1235, 0.5]], "c": "#e53935"}, {"r": 0.1, "p": [[0.2, 0.5]], "c": ""}], "text": """"" in fake.call("edits"), fake.call("edits"))
        studio.editFront(job, listOf(1))
        done(job, Step.FRONT)
        studio.editMask(job, got)
        assertContentEquals(mask.readBytes(), got.readBytes())
        assertTrue("""["erase", {"after": [], "id": 1, "strokes": [{"r": 0.05, "p": [[0.25, 0.5], [0.75, 0.5]]}]}]""" in fake.call("edits"))
        fake.call("""{"editing": "Tohle neudělám: svlečené nebo sexuální obrázky lidí tenhle nástroj nevytváří"}""")
        fake.call("""{"qwen": 11.4}""")
        assertEquals(11.4f, studio.qwen())
        studio.editWords(job, "x", false, emptyList(), qwen = true)
        assertEquals("naked", why { done(job, Step.WORDS) })
        studio.editClose(job)
        assertEquals("gone", why { studio.editState(job, Step.FRONT) })
        assertFailsWith<OtherLibrary> { studio.editOpen(8, "other") }

        // a photo that is only in the phone
        val bytes = ByteArray(5_000_000) { (it * 7 / 3).toByte() }
        val parts = mutableListOf<Float>()
        val sent = studio.editSend(MemoryFile("a", "a.jpg", bytes), { false }) { parts += it }
        done(sent, Step.OPEN)
        assertTrue(MemoryFile("a", "a.jpg", bytes).sha1() in fake.call("edits"))
        assertEquals(2, parts.size)
        assertEquals("format", why { studio.editSend(MemoryFile("a", "a.dng", bytes), { false }) {} })
        fake.call("""{"describe": false}""")
        assertEquals("no_ai", why { studio.editOpen(8, "serial") })
        fake.call("old")
        assertEquals("old", why { studio.editOpen(8, "serial") })
    }

    @Test
    fun `trips do not mix with those of another device and an older Studio is recognized`() {
        val studio = Studio(join())
        fake.call("""{"device": "S9"}""")
        assertFailsWith<OtherLibrary> { studio.trips(listOf(TripChoice(1, null, listOf(1), 1)), "serial") }
        assertEquals("[]", fake.call("trips"))
        fake.call("""{"device": "serial"}""")
        fake.call("old")
        assertEquals(null, studio.trips(emptyList(), "serial"))
    }

    @Test
    fun `a photo is restored and its copy saved`() {
        val studio = Studio(join())
        val dir = java.nio.file.Files.createTempDirectory("repair").toFile()
        val (before, after) = listOf("before", "after").map { n -> dir.resolve(n).apply { writeText("picture $n") } }
        fake.call("""{"pictures": ["$before", "$after"], "hold": true}""")
        assertEquals(RepairOffer(true, 1200, 900, listOf(1, 2, 4), 2, lighten = true), studio.repairOffer(5, "serial"))
        val job = studio.repairStart(5, "serial", sharp = false, scale = 2, revive = true)
        assertEquals("busy", assertFailsWith<RepairFailed> { studio.repairStart(6, "serial", false, 1, false) }.why)
        assertFailsWith<RepairFailed> { studio.repairPicture(job, true, dir.resolve("x")) }
        assertFalse(dir.resolve("x").exists())
        fun wait(phase: String): RepairState {
            repeat(200) { studio.repairState(job).let { if (it.phase == phase) return it }; Thread.sleep(20) }
            error("never $phase")
        }
        wait("run")
        fake.call("""{"hold": false}""")
        wait("done")
        studio.repairPicture(job, true, dir.resolve("x"))
        assertEquals("picture after", dir.resolve("x").readText())
        assertTrue(studio.repairSave(job, 70, "cs"))
        assertFalse(studio.repairSave(job, 70, "cs"))
        assertEquals("[70, 70]", fake.call("saved"))
        assertFailsWith<OtherLibrary> { studio.repairOffer(5, "other") }
        assertEquals("gone", assertFailsWith<RepairFailed> { studio.repairState("1") }.why)
        fake.call("""{"describe": false}""")
        assertFalse(studio.repairOffer(5, "serial").ready)
        fake.call("old")
        assertEquals("old", assertFailsWith<RepairFailed> { studio.repairOffer(5, "serial") }.why)
        dir.deleteRecursively()
    }

    @Test
    fun `highlights are made and downloaded, also after a break`() {
        val studio = Studio(join())
        val dir = java.nio.file.Files.createTempDirectory("film").toFile()
        val source = dir.resolve("a.mp4").apply { writeBytes(ByteArray(300_000) { (it * 7 / 5).toByte() }) }
        fake.call("""{"film": "$source", "hold": true}""")
        assertEquals(Films(true, "Piseň.mp3", null, emptyList()), studio.films("serial"))
        val plan = studio.filmPlan(FilmSource(listOf(3, 4, 5, 6, 7, 8, 9)), 30, clips = true, without = setOf(4), "cs", "serial")
        assertEquals(FilmPlan(listOf(3L, 5, 6, 7, 8, 9).mapIndexed { n, i -> Shot(i, false, if (n == 0) "Rovinj" else "") }, 6, 30), plan)
        studio.filmPlan(FilmSource(List(50_000) { 10_000_000L + it }), 30, true, emptySet(), "cs", "serial")
        studio.filmPlan(FilmSource(year = 2023), 60, true, emptySet(), "cs", "serial")
        assertTrue(""""year": 2023""" in fake.call("films"))

        fun start() = studio.filmStart(listOf(3, 5, 6), "Moře", "2023", texts = true, music = false, "cs", "serial")
        fun wait(what: (FilmWork) -> Boolean): Films {
            repeat(200) { studio.films("serial").let { if (what(it.work!!)) return it }; Thread.sleep(20) }
            error("never")
        }
        start()
        assertEquals("busy", assertFailsWith<FilmFailed> { start() }.why)
        studio.filmStop(wait { it.phase == "render" }.work!!.job)
        assertEquals(emptyList(), wait { it.finished && it.cancelled }.films)
        fake.call("""{"trouble": "Zařízení přestalo odpovídat, zkus to později"}""")
        start()
        fake.call("""{"hold": false}""")
        assertEquals("silent", wait { it.finished }.work!!.error)
        fake.call("""{"trouble": ""}""")
        start()
        val done = wait { it.finished }
        val film = done.films.single()
        assertEquals("Moře 2023" to 3L, film.name to film.cover)
        assertEquals(film.key, done.work!!.film)

        val to = dir.resolve("b.mp4")
        var asked = 0
        assertFailsWith<Stopped> { studio.film(film, to, { ++asked > 2 }) {} }
        assertTrue(to.length() in 1..299_999)
        val parts = mutableListOf<Float>()
        val had = to.length()
        studio.film(film, to, { false }) { parts += it }
        assertTrue(source.readBytes().contentEquals(to.readBytes()))
        assertTrue(parts.first() > had / 300_000f && parts.last() == 1f)
        assertEquals("gone", assertFailsWith<FilmFailed> { studio.film(film.copy(key = "x"), dir.resolve("c.mp4"), { false }) {} }.why)
        assertFailsWith<OtherLibrary> { studio.films("other") }
        fake.call("old")
        assertEquals("old", assertFailsWith<FilmFailed> { studio.films("serial") }.why)
        dir.deleteRecursively()
    }

    @Test
    fun `Studio sorts photos by content only when it is told to`() {
        val studio = Studio(join())
        fake.call("""{"kinds": {"draw": [1]}, "later": {"draw": [1, 2], "doc": [3], "other": [4]}}""")
        assertEquals(setOf(1L), studio.kinds(false, "serial").run { assertTrue(ready && !busy && !failed); assertEquals(3, unread); of["draw"] })
        assertTrue(studio.kinds(true, "serial").busy)
        assertEquals(Guess(false, false, emptyList(), emptySet()), studio.who(listOf(5), "serial"))
        fake.call("""{"who": [{"ready": true, "busy": true, "people": []}, {"ready": true, "busy": false, "people": [{"person": 12, "level": "likely"}, {"person": 7, "level": "maybe"}, {"x": 1}], "odd": [[5, 31, 0], [6]]}]}""")
        assertTrue(studio.who((1L..500L).toList(), "serial")!!.busy)
        assertEquals(Guess(true, false, listOf(12L to true, 7L to false), setOf(5L to 31L)), studio.who(listOf(5), "serial"))
        assertEquals(mapOf("draw" to setOf(1L, 2L), "graphic" to emptySet(), "screen" to emptySet(), "doc" to setOf(3L), "blank" to emptySet()), studio.kinds(false, "serial").of)
        assertFailsWith<OtherLibrary> { studio.kinds(true, "other") }
        fake.call("old")
        assertEquals("old", assertFailsWith<KindsFailed> { studio.kinds(true, "serial") }.why)
        assertEquals(null, studio.who(listOf(5), "serial"))
    }

    @Test
    fun `videos are made smaller and replaced one by one`() {
        val studio = Studio(join())
        val dir = java.nio.file.Files.createTempDirectory("shrink").toFile()
        val (before, after, film) = listOf("before", "after", "film").map { n -> dir.resolve(n).apply { writeBytes(n.toByteArray() + ByteArray(5_000_000)) } }
        fake.call("""{"pictures": ["$before", "$after"], "film": "$film"}""")
        assertEquals(Shrinks(true, true, emptyList(), emptyList(), false), studio.shrinks("serial"))
        fake.call("""{"log": [130, 9], "unknown": 1}""")
        assertEquals(LogVideos(setOf(9, 130), 2), studio.shrinkLogs((1L..150).toList(), "serial"))      // a hundred at a time
        studio.shrinkAdd(listOf(5, 6, 7), "normal", "serial")
        assertEquals(listOf(ShrinkStep(5, "encode", 0.4f)), studio.shrinks("serial").now)
        fake.call("""{"becomes": "ready"}""")
        val five = studio.shrinks("serial").videos.first()
        assertEquals(Shrunk(5, "VID_5.mp4", ShrinkState.READY, 9_000_000, 3_000_000, 95.4f, listOf("telemetry"), emptyList(), 1, null), five)
        studio.shrinkPicture(5, 0, true, "serial", dir.resolve("x"))
        assertTrue(after.readBytes().contentEquals(dir.resolve("x").readBytes()))
        assertEquals("gone", assertFailsWith<ShrinkFailed> { studio.shrinkPicture(5, 1, true, "serial", dir.resolve("y")) }.why)
        // the player asks for one piece after another
        val first = studio.shrinkPiece(5, 0, "serial")
        assertTrue(first.size in 1 until film.length())
        assertTrue(film.readBytes().contentEquals(first + studio.shrinkPiece(5, first.size.toLong(), "serial")))

        studio.shrinkReplace(5, "serial")
        assertEquals("state", assertFailsWith<ShrinkFailed> { studio.shrinkReplace(5, "serial") }.why)
        fake.call("""{"lose": true}""")
        studio.shrinkReplace(6, "serial")
        assertEquals(listOf("place"), studio.shrinks("serial").videos[1].run { check(state == ShrinkState.REVIEW); lost })
        studio.shrinkUndo(6, "serial")
        studio.shrinkDiscard(7, "serial")
        val done = five.copy(state = ShrinkState.DONE)
        assertEquals(listOf(listOf(5L), listOf(5L), listOf(9L, 5L)), listOf(done, five.copy(newId = 9), done.copy(newId = 9)).map { it.shown })
        assertEquals(listOf(5L to ShrinkState.DONE), studio.shrinks("serial").videos.map { it.id to it.state })
        assertEquals("""[["add", 5, "normal"], ["add", 6, "normal"], ["add", 7, "normal"], ["replace", 5], ["replace", 5], ["replace", 6], ["undo", 6], ["discard", 7]]""",
            fake.call("shrunk"))
        assertEquals(emptyMap(), studio.shrinks("serial").past)     // Studio that does not remember
        fake.call("""{"past": {"5": {"tried": {"small": [9000, 3030, 95.4], "high": [9000, 8000, null]}}, "8": {"tried": {}, "replaced": "small"}, "x": 1}}""")
        val past = studio.shrinks("serial").past
        assertEquals(mapOf(5L to ShrinkPast(listOf(ShrinkTry("small", 9000, 3030, 95.4f), ShrinkTry("high", 9000, 8000, null)), null), 8L to ShrinkPast(emptyList(), "small")), past)
        assertEquals(listOf(false, true, true, false), listOf(ShrinkPast.done("a.mp4", past[5]), ShrinkPast.done("a.mp4", past[8]),
            ShrinkPast.done("A_komprese.MOV", null), ShrinkPast.done("komprese.mp4", null)))
        assertFailsWith<OtherLibrary> { studio.shrinkReplace(5, "other") }
        fake.call("old")
        assertEquals("old", assertFailsWith<ShrinkFailed> { studio.shrinks("serial") }.why)
        dir.deleteRecursively()
    }

    @Test
    fun `a newer app is downloaded and checked`() {
        val studio = Studio(join())
        assertEquals(null, studio.newestApp())
        val dir = java.nio.file.Files.createTempDirectory("app").toFile()
        val source = dir.resolve("a.apk").apply { writeBytes(ByteArray(300_000) { (it / 3).toByte() }) }
        fake.call("""{"app": "$source", "code": 99, "news": [{"code": 99, "name": "9.9", "cs": ["Nové"], "en": ["New"]}, 5, {"name": "x"}]}""")
        val offer = studio.newestApp()!!
        assertEquals(listOf(News(99, "9.9", listOf("Nové"), listOf("New"))), offer.news)
        assertEquals(Triple(99L, "9.9", 300_000L), Triple(offer.code, offer.name, offer.size))
        val to = dir.resolve("b.apk")
        var asked = 0
        assertFailsWith<Stopped> { studio.app(offer, to, { ++asked > 2 }) {} }
        assertTrue(to.length() in 1..299_999)
        repeat(2) {      // the second time there is nothing to download
            studio.app(offer, to, { false }) {}
            assertTrue(source.readBytes().contentEquals(to.readBytes()))
        }
        // replaced on the computer in the meantime
        assertEquals(409, assertFailsWith<DeviceException> { studio.app(offer.copy(sha256 = "0"), dir.resolve("c"), { false }) {} }.status)
        fake.call("""{"sha256": "00"}""")
        assertFailsWith<DeviceException> { studio.app(studio.newestApp()!!, to, { false }) {} }
        assertFalse(to.exists())
        fake.call("old")
        assertEquals(null, studio.newestApp())
        dir.deleteRecursively()
    }

    @Test
    fun `computer is found again by its key`() {
        val p = join()
        assertEquals(p.computer.fingerprint, identify("127.0.0.1", fake.port, path = Studio.HELLO).fingerprint)
        assertTrue("127.0.0.1" in search(listOf("127.0.0"), fake.port, p.computer.fingerprint, Studio.HELLO))
        assertTrue(search(listOf("127.0.0"), fake.port, "0".repeat(64), Studio.HELLO).isEmpty())
    }

    @Test
    fun `a video too large for the device goes through the computer`() {
        val studio = Studio(join())
        val v = MemoryFile("k", "VID 1.mp4", bytes(1, 9_000_000), "video/mp4")
        val sent = mutableListOf<Long>()
        fun carry(user: Long = 100, stop: () -> Boolean = { false }) = studio.carry(v, v.sha1(), user, "serial", stop, { sent += it }) { Thread.sleep(20) }
        fun trouble(what: () -> Unit) = assertFailsWith<StudioTrouble> { what() }.word
        assertEquals("catalog", trouble { carry() })
        fake.call("""{"share": true}""")
        assertEquals("user", trouble { carry(user = 200) })
        fake.call("""{"share": false}""")
        assertEquals("share", trouble { carry() })
        fake.call("""{"share": true}""")
        // stopped on the way, then it goes on where it was
        assertFailsWith<Stopped> { carry { sent.size == 2 } }
        assertEquals(listOf(0L, 4L shl 20), sent)
        sent.clear()
        assertEquals("refused", trouble { carry() })
        assertEquals(8L shl 20, sent.first())
        fake.call("""{"filed": 77}""")
        sent.clear()
        assertEquals(Sent(77, true), carry())
        assertEquals(0L, sent.first())
        assertEquals(v.size, sent.last())
        assertEquals("""[["VID 1.mp4", "${v.sha1()}"]]""", fake.call("taken"))
        // stored in a smaller version, which takes longer than the app would wait for a copy that does not move
        val other = MemoryFile("m", "VID 2.mp4", bytes(2, 5_000_000), "video/mp4")
        fake.call("""{"smaller": "small one", "making": 60}""")
        val small = Smaller(77, 9, sha1("small one"))
        assertEquals(Sent(77, true, small), studio.carry(other, other.sha1(), 100, "serial", { false }, {}) { Thread.sleep(2) })
        assertEquals(mapOf(other.sha1() to (small to "sum")), studio.smaller(listOf(v.sha1() to v.size, other.sha1() to other.size), 100, "serial"))
        assertEquals(emptyMap(), studio.smaller(listOf(other.sha1() to 5L), 100, "serial"))
        // a photo is never stored smaller
        val photo = MemoryFile("p", "IMG 1.heic", bytes(3, 5000), "image/heic")
        assertEquals(Sent(77, true), studio.carry(photo, photo.sha1(), 100, "serial", { false }, {}) { Thread.sleep(2) })
        assertEquals("name", trouble { MemoryFile("x", "IMG.exe", bytes(3, 50)).let { studio.carry(it, it.sha1(), 100, "serial", { false }, {}) } })
        fake.call("""{"device": "S9"}""")
        assertEquals("library", trouble { carry() })
        fake.call("""{"device": "serial"}""")
        fake.call("old")
        assertEquals("old", trouble { carry() })
        assertEquals(emptyMap(), studio.smaller(listOf(other.sha1() to other.size), 100, "serial"))
        fake.call("drop")
        assertEquals("refused_key", trouble { carry() })
        fake.call("off")
        assertEquals("off", trouble { carry() })
    }

    @Test
    fun `work, the best of a year and proposals`() {
        val studio = Studio(join())
        assertEquals(Chores(false, emptyList()), studio.chores("serial"))
        fake.call("""{"work": {"down": true, "jobs": [{"k": "phone", "run": true, "wait": 2, "filing": 1, "part": 0.5, "done": 3, "total": 6, "stuck": true}, {"k": "turn", "run": false, "wait": 4, "why": "night", "until": "23:00"}, {"k": "copy", "wait": 1, "why": "rest", "until": 90.5}]}}""")
        val now = studio.chores("serial")
        assertEquals(listOf(Chore("phone", true, 3, .5f, 3, 6, null, null, null, true), Chore("turn", false, 4, null, null, null, null, "night", "23:00", false), Chore("copy", false, 1, null, null, null, null, "rest", "90.5", false)), now.all)
        assertEquals(true to 8, now.down to now.waiting)

        assertEquals("empty", assertFailsWith<BestFailed> { studio.best(2020, "serial") }.why)
        fake.call("""{"best": [1, 2, 3, 4, 5]}""")
        assertEquals(Best(2020, listOf(1, 2, 3), 3, true, false, 5), studio.best(2020, "serial"))
        assertEquals(listOf<Long>(1, 3, 4), studio.bestDrop(2020, listOf(2), true, listOf(1, 2, 3), "serial").ids)
        assertEquals(listOf<Long>(3, 4), studio.bestDrop(2020, listOf(1), false, listOf(1, 3, 4), "serial").ids)
        assertEquals(listOf<Long>(1, 2, 3), studio.bestReset(2020, "serial").ids)
        assertEquals(Best(2020, listOf(1, 2), 2, false, false, 5), studio.bestSet(2020, 2, false, "serial"))
        assertFailsWith<OtherLibrary> { studio.best(2020, "other") }

        fake.call("""{"approve": {"down": false, "dates": [{"id": 1, "old": 5, "s": 86400, "ref": 9, "rough": false, "timed": true}, {"id": 2, "old": null, "s": 7, "ref": null, "rough": true, "timed": false}], "turns": [{"id": 3, "deg": 90}], "other": {"dates": 4, "turns": 5}}, "refuse": [3]}""")
        val p = studio.proposals("serial")
        assertEquals(Proposals(false, listOf(Proposal.Redated(1, 5, 86400, 9, false, true), Proposal.Redated(2, null, 7, null, true, false), Proposal.Turned(3, 90)), 4, 5), p)
        studio.approve(p.all[0], true, "serial")
        studio.approve(p.all[1], false, "serial")
        assertEquals("refused", assertFailsWith<ApproveFailed> { studio.approve(p.all[2], true, "serial") }.why)
        studio.approve(p.all[2], true, "serial")
        studio.approveBack(p.all[1], false, "serial")
        studio.approveBack(p.all[2], true, "serial")
        assertEquals("""[["date", 1, 86400], ["date_ok", 2, 7], ["turn", 3, 90], ["date_back", 2, true], ["turn_back", 3, false]]""", fake.call("answers"))
        fake.call("old")
        assertEquals("old", assertFailsWith<BestFailed> { studio.best(2020, "serial") }.why)
        assertEquals("old", assertFailsWith<ApproveFailed> { studio.proposals("serial") }.why)
        assertEquals(404, assertFailsWith<DeviceException> { studio.chores("serial") }.status)
    }

    @Test
    fun `series without a date and other copies of the photos`() {
        val studio = Studio(join())
        assertEquals("empty", assertFailsWith<SeriesFailed> { studio.series("serial") }.why)
        fake.call("""{"series": [{"key": 1, "ids": [1, 2, 3], "count": 2, "clock": false, "why": "none"}], "stuck": [2],
            "guess": {"pins": [[1, 1000], [3, 1600]], "sure": true, "day": 900, "until": 2000, "shift": null, "period": {"start": 1, "end": 9, "sure": false, "guess": null, "near": 5, "days": [3, 4], "refs": [{"id": 7, "s": 2, "why": "look"}]}}}""".replace("\n", " "))
        val one = studio.series("serial").single()
        assertEquals(Series(1, listOf(1, 2, 3), 2, false, "none"), one)
        assertEquals(SeriesGuess(mapOf(1L to 1000L, 3L to 1600L), true, 900, 2000, null, Period(1, 9, false, null, 5, listOf(3, 4), listOf(7L to "look"))), studio.seriesGuess(1, "serial"))
        assertEquals(1, studio.seriesSet(mapOf(1L to 10L, 2L to 20L), "serial"))
        studio.seriesKeep(listOf(1, 2), true, "serial")
        studio.seriesKeep(listOf(1, 2), false, "serial")
        assertEquals("""[["set", [[1, 10], [2, 20]]], ["keep", [1, 2]], ["back", [1, 2]]]""", fake.call("answers"))

        assertEquals(Checks(true, 1234, emptyList()), studio.checks("serial"))
        fake.call("""{"copies": [{"id": 5, "path": "E:/Fotky", "want": true, "phase": "read", "waiting": null, "n": {"missing": 3, "same": 1200}, "scanned": 1700000000.5, "finished": 0, "error": null, "done": 2, "total": 9}], "copied": {"missing": {"2020-05": [1, 2], "none": [3]}}}""")
        assertEquals(Checked(5, "E:/Fotky", true, false, true, null, false, 2, 9, mapOf(Checked.State.MISSING to 3, Checked.State.SAME to 1200)), studio.checks("serial").copies.single())
        assertEquals(listOf("none" to 1, "2020-05" to 2), studio.checkMonths(5, Checked.State.MISSING, "serial"))
        assertEquals(listOf(1L, 2L), studio.checkPhotos(5, Checked.State.MISSING, "2020-05", "serial"))
        assertEquals("gone", assertFailsWith<CheckFailed> { studio.checkMonths(6, Checked.State.MISSING, "serial") }.why)
        fake.call("old")
        assertEquals("old", assertFailsWith<SeriesFailed> { studio.series("serial") }.why)
        assertEquals("old", assertFailsWith<CheckFailed> { studio.checks("serial") }.why)
    }

    @Test
    fun `birthdays are the same on both sides`() {
        val studio = Studio(join())
        var clock = 5000L
        val births = Births(JdbcDb()) { clock }
        fun share() = births.merge(studio.births(births.all(), "serial")!!)
        val day = LocalDate.of(2016, 2, 29)
        births.put(50, day)
        assertFalse(share())
        fake.call("""{"born": [[50, "2016-03-01", 4000], [51, "1950-01-02", 10]]}""")      // older than what the phone says
        assertTrue(share())
        assertEquals(mapOf(50L to day, 51L to LocalDate.of(1950, 1, 2)), births.days())
        fake.call("""{"born": [[50, null, 9000]]}""")
        assertTrue(share())
        births.put(50, day)
        assertEquals(9001, births.all().last().at)
        assertFalse(share())
        assertFailsWith<OtherLibrary> { studio.births(births.all(), "other") }
        fake.call("old")
        assertEquals(null, studio.births(births.all(), "serial"))
    }

    @Test
    fun `an age is in full months and years`() {
        fun age(born: String, on: String) = Age.of(LocalDate.parse(born), LocalDate.parse(on))
        assertEquals(Age(0, 0, 0), age("2016-05-31", "2016-05-31"))
        assertEquals(Age(0, 0, 29), age("2016-05-31", "2016-06-29"))
        assertEquals(Age(0, 1, 0), age("2016-05-31", "2016-06-30"))
        assertEquals(Age(0, 11, 0), age("2016-05-31", "2017-05-30"))
        assertEquals(Age(5, 0, 0), age("2016-02-29", "2021-02-28"))
        assertTrue(age("2016-05-31", "2016-05-30").unborn)
    }

    @Test
    fun `suspicious faces are checked and moved`() {
        val studio = Studio(join())
        assertEquals("install", studio.suspects(false, "serial").why)
        val box = """"box": [1000, 2000, 300, 400], "s": 86400"""
        fake.call("""{"check": [{"ready": true, "busy": false, "why": null, "done": 9, "of": 9, "at": 1.5, "people": {"5": [9, 12]}, "items": [{"person": 5, "face": 70, "ids": [1, 2], "n": 2, "whole": true, "before": false, "other": 6,
            "sure": true, "odd": false, "looks": 3.5, "at": {"cid": 1, $box}, "own": {"cid": 3, $box}, "ref": 0}]}],
            "merged": {"5": [{"f": 70, "n": 2, "cid": 1, $box, "y": [1970], "gap": 0.1, "odd": true}, {"f": null, "n": 1, "cid": 4, "box": [1, 2, 3, 4], "s": null, "y": null, "gap": null, "odd": false}]},
            "places": {"70": [{"cid": 1, $box, "odd": true}]}, "moved": {"marked": 2}}""".replace("\n", " "))
        fun crop(face: Long?, photo: Long, count: Int = 1) = Crop(face, photo, 1000.0, 2000.0, 300.0, 400.0, count)
        val check = studio.suspects(true, "serial")
        assertEquals(listOf(Suspect(5, 70, listOf(1, 2), 2, whole = true, before = false, other = 6, sure = true, odd = false, looks = 3.5, at = crop(70, 1), own = crop(null, 3), ref = null)), check.items)
        assertEquals(mapOf(5L to (9 to 12)) to true, check.people to check.at)
        assertEquals(listOf(Merged(crop(70, 1, 2), 86400, 0.1, true), Merged(Crop(null, 4, 1.0, 2.0, 3.0, 4.0), null, null, false)), studio.merged(5, "serial"))
        assertEquals(listOf(Merged(crop(70, 1), 86400, null, true)), studio.mergedPhotos(5, 70, "serial"))
        studio.rightFace(5, listOf(1, 2), true, "serial")
        assertEquals(emptyList(), studio.suspects(false, "serial").items)
        studio.rightFace(5, listOf(1, 2), false, "serial")
        assertEquals(1, studio.suspects(false, "serial").items.size)
        fake.call("""{"stays": "refused"}""")
        assertEquals("refused", assertFailsWith<AgesFailed> { studio.moveFaces(5, 6, listOf(70), "serial") }.why)
        assertEquals(Moved(2, false), studio.moveFaces(5, 6, listOf(70), "serial"))
        studio.movePhotos(5, null, null, listOf(4), "serial")
        assertEquals("""[["start"], ["fine", 5, [1, 2]], ["back", 5, [1, 2]], ["change", 5, 6, [70]], ["change", 5, null, null, [4]]]""", fake.call("answers"))
    }

    @Test
    fun `faces are offered for one person`() {
        val studio = Studio(join())
        assertEquals(Offers(false, false, "install", 0, 0, emptyList()), studio.offers(5, false, "serial"))
        fake.call("""{"offers": [{"ready": true, "busy": true, "seen": 1, "of": 9, "faces": []}, {"ready": true, "busy": false, "why": null, "seen": 9, "of": 9, "faces": [{"id": 1, "sure": true, "odd": [7]}, {"id": 2, "sure": false}]}]}""")
        assertEquals(Offers(true, true, null, 1, 9, emptyList()), studio.offers(5, true, "serial"))
        assertEquals(listOf(Offer(1, true, listOf(7)), Offer(2, false, emptyList())), studio.offers(5, false, "serial").faces)
        studio.refuse(5, listOf(1, 2), true, "serial")
        assertEquals(setOf(1L to 5L, 2L to 5L), studio.hidden(emptyList(), "serial")!!.toSet())
        studio.refuse(5, listOf(2), false, "serial")
        assertEquals("""[["learn", 5], ["no", 5, [1, 2]], ["back", 5, [2]]]""", fake.call("answers"))
        fake.call("old")
        assertEquals("old", assertFailsWith<OffersFailed> { studio.offers(5, false, "serial") }.why)
    }
}
