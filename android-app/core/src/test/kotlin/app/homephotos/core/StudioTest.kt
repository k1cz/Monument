package app.homephotos.core

import java.io.Closeable
import kotlin.test.AfterTest
import kotlin.test.Test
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
    fun `computer is found again by its key`() {
        val p = join()
        assertEquals(p.computer.fingerprint, identify("127.0.0.1", fake.port, path = Studio.HELLO).fingerprint)
        assertTrue("127.0.0.1" in search(listOf("127.0.0"), fake.port, p.computer.fingerprint, Studio.HELLO))
        assertTrue(search(listOf("127.0.0"), fake.port, "0".repeat(64), Studio.HELLO).isEmpty())
    }
}
