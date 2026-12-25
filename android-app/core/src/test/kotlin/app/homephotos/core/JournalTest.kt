package app.homephotos.core

import java.io.IOException
import java.nio.file.Files
import java.time.Instant
import kotlin.test.AfterTest
import kotlin.test.Test
import kotlin.test.assertEquals
import kotlin.test.assertFailsWith
import kotlin.test.assertFalse
import kotlin.test.assertTrue

class JournalTest {
    private val dir = Files.createTempDirectory("journal").toFile()
    private val journal = Journal(dir, 2000) { Instant.EPOCH }

    @AfterTest
    fun close() {
        dir.deleteRecursively()
    }

    @Test
    fun `repeated notes are counted and old ones make room`() {
        repeat(3) { journal.add("silence") }
        journal.add("talk")
        val lines = journal.text().lines()
        assertTrue(lines[0].endsWith("  silence"))
        assertEquals("    (the same again, 2×)", lines[1])
        assertTrue(lines[2].endsWith("  talk"))
        repeat(1000) { journal.add("note number $it") }
        assertTrue("note number 999" in journal.text() && "talk" !in journal.text())
        assertTrue(dir.listFiles()!!.sumOf { it.length() } < 4200)
        journal.clear()
        assertEquals("", journal.text())
    }

    @Test
    fun `names, addresses and keys stay out`() {
        assertEquals("Person names must be unique", Journal.plain("Person names must be unique"))
        assertEquals("cannot rename … to … because it is taken", Journal.plain("cannot rename Alena Nováková to babi, because it is taken.", """{"name":"babi"}"""))
        assertEquals("open failed: …".replace(":", ""), Journal.plain("open failed: /storage/emulated/0/DCIM/IMG_1.jpg"))
        assertEquals("… to connect to …", Journal.plain("Failed to connect to /10.0.0.5:8201 f0f0f0aa11"))
        val note = Journal.describe(IllegalStateException("bad Alena", IOException("secret-Key1")))
        assertFalse("Alena" in note || "Key1" in note)
        assertTrue("IllegalStateException: bad …" in note && "caused by IOException" in note && "JournalTest" in note)
    }

    @Test
    fun `failed requests are written down without what was sent`() = FakeDevice().use { fake ->
        val device = Device.plain(fake.port, Credentials("127.0.0.1", 0, "1", "very-secret-key", "serial-7"), log = journal::add)
        fake.call("photo", 1, "2020-05-01 10:00:00")
        device.get("events")
        assertEquals("", journal.text())
        fake.set("fail_next" to 1)
        assertFailsWith<DeviceException> { device.get("events") }
        assertTrue("GET events: HTTP 502, 0." in journal.text(), journal.text())
        fake.close()
        device.wake()
        assertFailsWith<DeviceException> { device.json("PUT", "content", parse("""{"name": "Alena"}""")) }
        val text = journal.text()
        assertTrue("PUT content: no answer, " in text, text)
        assertFalse(listOf("Alena", "very-secret-key", "serial-7", "127.0.0.1").any { it in text }, text)
    }
}
