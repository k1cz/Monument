package app.homephotos.core

import java.io.InputStream
import kotlin.test.AfterTest
import kotlin.test.Test
import kotlin.test.assertEquals
import kotlin.test.assertFailsWith

class LogShotTest {
    private val fake = FakeDevice()
    private val device = Device.plain(fake.port, Credentials("127.0.0.1", 0, "1", "secret", "s"))
    private val db = JdbcDb()
    private val catalog = Catalog(db, "1")
    private val logs = LogShots(device, db)
    private val log = ByteArray(20_000) + "Log_Video_Version_Info".toByteArray() + ByteArray(300)
    private val reading get() = fake.call("reads").content.toInt()

    @AfterTest
    fun close() = fake.close()

    private fun video(id: Int, raw: ByteArray, vararg more: Pair<String, Any?>) {
        fake.call("hold_file", id, raw.toHexString())
        fake.call("photo", id, "2026-05-01 10:00:0$id", kw = mapOf("type" to 2, "filename" to "VID_$id.mp4", "filesize" to raw.size, "checksum" to "c$id") + more)
    }

    @Test
    fun `video on the device is asked about once, by one small read`() {
        video(1, log)
        video(2, ByteArray(20_000))
        video(3, log, "taken_at" to 1_600_000_000)
        video(4, log, "filename" to "VID.mov")
        video(5, log, "filesize" to 30_000)     // not the file the catalog speaks about
        catalog.sync(device)
        assertEquals(listOf(true, true, false, false, true), (1L..5).map(logs::unknown))
        assertEquals(0, reading)
        assertEquals(listOf(true, false, false, false), (1L..4).map(logs::check))
        assertEquals(2, reading)
        assertEquals(listOf(true, false), (1L..2).map(logs::check))
        assertEquals(2, reading)
        assertFailsWith<DeviceException> { logs.check(5) }
        assertEquals(true, logs.unknown(5))
        assertEquals(log.size.toLong(), logs.size(1))
    }

    @Test
    fun `video in the phone`() {
        fun file(raw: ByteArray, type: String = "video/mp4") = object : LocalFile {
            override val key = "1"
            override val name = "VID_1.mp4"
            override val size = raw.size.toLong()
            override val modified = 1L
            override val mime = type
            override val takenAt: Long? = null
            override val ratio = 1f
            override val seconds = 1L
            override fun open(): InputStream = raw.inputStream()
            override fun unchanged() = true
        }
        assertEquals(listOf(true, false, false, false), listOf(file(log), file(ByteArray(20_000)), file(ByteArray(10)), file(log, "image/jpeg")).map { it.isLog() })
    }
}
