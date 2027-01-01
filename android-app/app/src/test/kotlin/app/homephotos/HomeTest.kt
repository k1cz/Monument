package app.homephotos

import android.Manifest
import android.app.Application
import android.app.NotificationManager
import android.content.Context
import android.graphics.Bitmap
import android.graphics.Canvas
import android.graphics.Color
import android.graphics.Matrix
import android.graphics.Paint
import androidx.media3.datasource.DataSpec
import androidx.test.core.app.ApplicationProvider
import androidx.work.ListenableWorker
import androidx.work.WorkManager
import androidx.work.testing.TestListenableWorkerBuilder
import app.homephotos.core.Beauty
import app.homephotos.core.Cut
import app.homephotos.core.End
import app.homephotos.core.Leveled
import app.homephotos.core.Line
import app.homephotos.core.Patch
import app.homephotos.core.Shelf
import app.homephotos.core.State
import app.homephotos.core.Studio
import app.homephotos.core.Style
import app.homephotos.core.Tint
import app.homephotos.core.TripChoice
import app.homephotos.core.Tune
import java.io.ByteArrayOutputStream
import java.io.File
import kotlin.math.abs
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.asCoroutineDispatcher
import kotlinx.coroutines.cancel
import kotlinx.coroutines.delay
import kotlinx.coroutines.flow.first
import kotlinx.coroutines.runBlocking
import kotlinx.coroutines.withTimeout
import org.junit.After
import org.junit.Assert.assertArrayEquals
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNotEquals
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.Shadows.shadowOf

@RunWith(RobolectricTestRunner::class)
class HomeTest {
    private val server = FakeServer()
    private val home get() = app.home
    private fun bytes(n: Int, size: Int = 3000) = ByteArray(size).also { java.util.Random(n.toLong()).nextBytes(it) }
    private val counts get() = home.link.value!!.backup.counts()
    private val items get() = home.link.value!!.catalog.items(Shelf.Library)

    @After
    fun close() = server.close()

    private fun work() = runBlocking { TestListenableWorkerBuilder<BackupWorker>(app).build().doWork() }

    @Test
    fun `backs up originals with their place from the chosen folders`() {
        val photo = bytes(1)
        FakeMedia.install(FakeMedia.Entry(1, "a.jpg", photo), FakeMedia.Entry(2, "b.mp4", bytes(2), video = true),
            FakeMedia.Entry(3, "meme.jpg", bytes(3), folder = "Pictures/WhatsApp/"))
        allowPhotos()
        server.pair()
        assertEquals(End.FINISHED, home.backUp())
        assertEquals(mapOf(State.SAFE to 1, State.WAITING to 1), counts)    // videos are confirmed later
        assertEquals(setOf("a.jpg", "b.mp4"), items.map { it.name }.toSet())
        val stored = server.call("""["file", [${items.single { it.name == "a.jpg" }.id}], {}]""").trim('"')
        assertArrayEquals(photo, stored.chunked(2).map { it.toInt(16).toByte() }.toByteArray())
    }

    @Test
    fun `quick changes of dates on a slow device end with the last one`() {
        repeat(5) { server.call("""["photo", [${it + 1}, "2020-05-0${it + 1} 10:00:00"], {}]""") }
        server.pair()
        home.refresh()
        server.call("""["set", [], {"lag": 0.7}]""")
        val said = java.util.concurrent.CopyOnWriteArrayList<Int>()
        val one = java.util.concurrent.Executors.newSingleThreadExecutor()      // like the main thread
        val scope = CoroutineScope(one.asCoroutineDispatcher())
        val editor = Editor(home, scope) { said += it }
        val day = 86_400L
        val noon = 1_600_000_000L
        fun tap(what: () -> Unit) = one.submit(what).get()
        fun finished() = runBlocking { withTimeout(20_000) { while (said.isEmpty() || editor.state.value != null) delay(20) } }
        try {
            repeat(30) { n -> tap { editor.redate(mapOf(1L + n % 5 to noon + n * day)) } }
            finished()
            val catalog = home.link.value!!.catalog
            assertEquals((25L..29).map { noon + it * day }, (1L..5).map { catalog.taken(it) })
            assertEquals(listOf(R.string.date_saved), said)

            // silence ends it for all that wait, and the next change starts again
            said.clear()
            server.call("""["set", [], {"write_fails": true}]""")
            repeat(5) { n -> tap { editor.redate(mapOf(1L + n to noon)) } }
            finished()
            assertEquals(listOf(R.string.date_failed), said)
            assertTrue("PUT content: HTTP 502" in home.journal.text())
            said.clear()
            server.call("""["set", [], {"write_fails": false}]""")
            tap { editor.redate(mapOf(1L to noon)) }
            finished()
            assertEquals(noon, catalog.taken(1))
        } finally {
            one.shutdownNow()
        }
    }

    @Test
    fun `code shown by Studio is read by the phone's scanner`() {
        // Studio draws the code, the library that the scanner screen uses reads it
        val script = "import sys, monument_studio as s; s.CONFIG.update(host='10.0.0.5', port=8201, clid='12', auth='${"f0".repeat(40)}', serial='S-1');" +
            "print(chr(10).join(s.phone_code()))"
        val rows = ProcessBuilder("python3", "-c", script).directory(File(System.getProperty("repo")!!)).start().inputStream.bufferedReader().readLines()
        val text = read(rows)
        val who = fromCode(text)!!
        assertEquals(listOf("10.0.0.5", 8201, "12", "f0".repeat(40), "S-1"), listOf(who.host, who.port, who.clid, who.auth, who.serial))
        assertNull(fromCode("https://example.com"))
        assertNull(fromCode("homephotos:{}"))
    }

    private fun read(rows: List<String>): String {
        val n = (rows.size + 8) * 4
        val pixels = IntArray(n * n) { i ->
            if (rows.getOrNull(i / n / 4 - 4)?.getOrNull(i % n / 4 - 4) == '1') 0xFF000000.toInt() else -1
        }
        return com.google.zxing.qrcode.QRCodeReader().decode(com.google.zxing.BinaryBitmap(
            com.google.zxing.common.HybridBinarizer(com.google.zxing.RGBLuminanceSource(n, n, pixels)))).text
    }

    @Test
    fun `phone connects to Studio by its code and keeps the key encrypted`() = FakeStudio().use { studio ->
        server.pair()
        val scope = kotlinx.coroutines.CoroutineScope(kotlinx.coroutines.SupervisorJob())
        val asking = Asking(home, scope)
        fun result(what: () -> Unit): Asking.Health {
            what()
            return runBlocking { asking.health.first { !it.working && it != Asking.Health() } }
        }
        val code = studio.call("code")
        assertNull(fromCode(code))
        assertNull(fromStudioCode("homephotos:{}"))
        assertEquals(StudioTrouble.BAD_CODE, result { asking.join("https://example.com") }.trouble)
        asking.leave()
        assertEquals(true, runBlocking { asking.join(code); asking.health.first { it.describes != null || it.trouble != null } }.describes)
        val p = home.studio.value!!.pairing
        val stored = app.getSharedPreferences("vault", 0).getString("studio", null)!!
        assertFalse(p.key in stored || p.key in String(android.util.Base64.decode(stored, 0), Charsets.ISO_8859_1))
        assertEquals(p, Vault(app) { javax.crypto.spec.SecretKeySpec(ByteArray(32) { it.toByte() }, "AES") }.studio())
        // names of trips come over and go back
        val library = home.link.value!!.library
        studio.call("""{"trips": [{"name": "Rovinj", "ids": [1], "at": 10}]}""")
        assertTrue(home.share(home.studio.value!!))
        assertEquals("Rovinj", library.tripChoices().single().name)
        library.addTripChoices(listOf(TripChoice(null, "Moře", listOf(1), 20)))
        fun checked() = runBlocking { asking.check().join() }.let { asking.health.value }
        assertEquals(true to true, checked().run { describes to shares })
        assertTrue("20" in studio.call("trips") && "Rovinj" !in studio.call("trips"))
        studio.call("old")
        assertFalse(checked().shares)
        home.forget()
        assertNull(home.studio.value)
        assertFalse(app.getSharedPreferences("vault", 0).contains("studio"))
        scope.cancel()
    }

    @Test
    fun `scanner turns with the phone`() {
        val screen = android.content.ComponentName(app, com.journeyapps.barcodescanner.CaptureActivity::class.java)
        assertEquals(android.content.pm.ActivityInfo.SCREEN_ORIENTATION_FULL_USER, app.packageManager.getActivityInfo(screen, 0).screenOrientation)
    }

    @Test
    fun `numbers are bound as numbers`() {
        val db = AndroidDb(app)
        db.exec("CREATE TABLE t(untyped)")
        db.exec("INSERT INTO t VALUES(?)", 5L)
        assertEquals(listOf(5L), db.query("SELECT untyped FROM t WHERE untyped=?", 5L) { it.long(0) })
        assertEquals(0, db.query("SELECT untyped FROM t WHERE untyped=?", "5") { it.long(0) }.size)
    }

    @Test
    fun `sends nothing without access to the place`() {
        FakeMedia.install(FakeMedia.Entry(1, "a.jpg", bytes(1)))
        shadowOf(app as Application).grantPermissions(Manifest.permission.READ_MEDIA_IMAGES, Manifest.permission.READ_MEDIA_VIDEO)
        server.pair()
        home.backUp()
        assertEquals(Trouble.NO_ACCESS, home.backup.value.trouble)
        assertEquals("0", server.call("""["uploads", [], {}]"""))
    }

    @Test
    fun `worker waits for the first decision of the user`() {
        FakeMedia.install(FakeMedia.Entry(1, "a.jpg", bytes(1)))
        allowPhotos()
        server.pair()
        assertEquals(ListenableWorker.Result.success(), work())
        assertEquals("0", server.call("""["uploads", [], {}]"""))
        home.decided = true
        work()
        assertEquals(mapOf(State.SAFE to 1), counts)
    }

    @Test
    fun `worker reports files that failed and takes the report back`() {
        FakeMedia.install(FakeMedia.Entry(1, "a.mp4", bytes(1), video = true))
        allowPhotos()
        server.pair()
        home.decided = true
        val shown = shadowOf(app.getSystemService(NotificationManager::class.java))
        server.call("""["set", [], {"chunk_fail": 1}]""")
        work()
        assertEquals(mapOf(State.FAILED to 1), counts)
        assertTrue(shown.getNotification(2) != null)
        assertEquals(Trouble.HALTED, home.backup.value.trouble)
        work()      // the automatic run leaves the device alone until the user says so
        assertEquals("1", server.call("""["uploads", [], {}]"""))
        home.resume()
        home.link.value!!.backup.sendAgain(listOf("content://media/external/video/media/1"))
        work()
        assertEquals(mapOf(State.WAITING to 1), counts)
        assertNull(shown.getNotification(2))
    }

    @Test
    fun `a paused backup sends nothing by itself and a device without storage says so`() {
        FakeMedia.install(FakeMedia.Entry(1, "a.jpg", bytes(1)))
        allowPhotos()
        server.pair()
        home.decided = true
        home.pause()
        work()
        assertEquals("0", server.call("""["uploads", [], {}]"""))
        home.resume()
        server.call("""["set", [], {"no_volume": true}]""")
        work()
        assertEquals(Trouble.NO_STORAGE, home.backup.value.trouble)
        assertEquals(mapOf(State.MISSING to 1), counts)
        server.call("""["set", [], {"no_volume": false}]""")
        home.resume(stayPaused = true)
        assertNull(home.backup.value.trouble)
        work()
        assertEquals(mapOf(State.SAFE to 1), counts)
    }

    private fun join(studio: FakeStudio) {
        val (computer, code) = fromStudioCode(studio.call("code"))!!
        home.setStudio(Studio.join(computer, code, "Pixel", "serial"))
    }

    @Test
    fun `backup waits while Studio says that the device is down and goes on by itself`() = FakeStudio().use { studio ->
        FakeMedia.install(FakeMedia.Entry(1, "a.jpg", bytes(1)))
        allowPhotos()
        server.pair()
        home.decided = true
        join(studio)
        studio.call("""{"monument": {"state": "check", "kind": "silent", "since": 1}}""")
        work()
        assertEquals("0", server.call("""["uploads", [], {}]"""))
        assertEquals(Trouble.WATCHED to Home.OWED_ALL, home.watched.value to home.owed)
        assertEquals(1, androidx.work.WorkManager.getInstance(app).getWorkInfosForUniqueWork("again").get().size)     // it asks again later
        // what the user paused is not let go by Studio
        home.pause()
        studio.call("""{"monument": {"state": "ok"}}""")
        assertEquals(true, home.askStudio())
        assertNull(home.watched.value)
        work()
        assertEquals(true, home.paused)
        assertEquals("0", server.call("""["uploads", [], {}]"""))
        home.resume()
        // the phone learns of missing storage first, tells Studio and waits for its word
        server.call("""["set", [], {"no_volume": true}]""")
        work()
        assertEquals(Trouble.WATCHED_STORAGE, home.watched.value)
        assertEquals(true, home.halted)
        server.call("""["set", [], {"no_volume": false}]""")
        work()
        assertEquals(mapOf(State.MISSING to 1), counts)
        studio.call("""{"monument": {"state": "ok"}}""")
        work()
        assertEquals(mapOf(State.SAFE to 1), counts)
        assertEquals(0, home.owed)
        assertEquals(false, home.halted)
        studio.call("""{"monument": {}}""")     // it does not say
        assertEquals(true, home.mayGo())
    }

    @Test
    fun `with the way through the computer nothing goes to the device directly`() = FakeStudio().use { studio ->
        FakeMedia.install(FakeMedia.Entry(1, "a.jpg", bytes(1)))
        allowPhotos()
        server.pair()
        home.decided = true
        home.viaComputer = true
        fun why() = home.link.value!!.backup.rows(State.MISSING).single().run { "$why $detail" }
        work()
        assertEquals("STUDIO none", why())
        join(studio)
        studio.call("""{"share": false}""")
        work()
        assertEquals("STUDIO share", why())
        assertEquals("0", server.call("""["uploads", [], {}]"""))
        studio.call("""{"share": true, "filed": 77}""")
        work()
        assertEquals(mapOf(State.WAITING to 1), counts)
        assertEquals("0", server.call("""["uploads", [], {}]"""))
        home.viaComputer = false            // what the computer took is not sent once more
        work()
        assertEquals("0", server.call("""["uploads", [], {}]"""))
    }

    @Test
    fun `Studio that is off does not hold the backup, but does not lift a stop of the phone either`() {
        FakeMedia.install(FakeMedia.Entry(1, "a.jpg", bytes(1)))
        allowPhotos()
        server.pair()
        home.decided = true
        FakeStudio().use {
            join(it)
            it.call("""{"monument": {"state": "down", "kind": "silent", "since": 1}}""")
            work()
            assertEquals(Trouble.WATCHED, home.watched.value)
        }
        server.call("""["set", [], {"no_volume": true}]""")
        work()
        assertNull(home.watched.value)
        assertEquals(Trouble.NO_STORAGE, home.backup.value.trouble)
        server.call("""["set", [], {"no_volume": false}]""")
        work()
        assertEquals(mapOf(State.MISSING to 1), counts)
        home.resume()
        work()
        assertEquals(mapOf(State.SAFE to 1), counts)
    }

    @Test
    fun `when Studio says that the trouble is over the phone does not wait on its own`() = FakeStudio().use { studio ->
        FakeMedia.install(FakeMedia.Entry(1, "a.jpg", bytes(1)))
        allowPhotos()
        server.pair()
        home.decided = true
        join(studio)
        // the phone meets the silence several times, so that it would leave the device alone for a long time
        server.call("""["set", [], {"fail_next": 1000}]""")
        repeat(8) { home.refresh(byUser = true) }
        assertEquals(Trouble.UNREACHABLE, home.sync.value.trouble)
        studio.call("""{"monument": {"state": "down", "kind": "silent", "since": 1}}""")
        work()
        assertEquals(Trouble.WATCHED to Home.OWED_ALL, home.watched.value to home.owed)
        server.call("""["set", [], {"fail_next": 0}]""")
        home.refresh()
        assertEquals(Trouble.UNREACHABLE, home.sync.value.trouble)          // it was not asked
        studio.call("""{"monument": {"state": "ok"}}""")
        assertEquals(true, home.askStudio())
        assertNull(home.sync.value.trouble)
        work()
        assertEquals(mapOf(State.SAFE to 1), counts)
        assertEquals(true, home.heardAt.value > 0)
    }

    @Test
    fun `a running backup is cut short when Studio finds the device down`() = FakeStudio().use { studio ->
        FakeMedia.install(FakeMedia.Entry(1, "a.jpg", bytes(1, 20_000_000)))
        allowPhotos()
        server.pair()
        home.decided = true
        join(studio)
        Home.ASK_STUDIO = 200
        try {
            server.call("""["set", [], {"slow": 0.3}]""")
            val run = kotlin.concurrent.thread { home.backUp() }
            while ((home.backup.value.progress?.sent ?: 0) < 1_000_000) Thread.sleep(20)
            studio.call("""{"monument": {"state": "down", "kind": "storage", "since": 1}}""")
            run.join(10_000)
            assertEquals(false, run.isAlive)
            assertEquals(Trouble.WATCHED_STORAGE to Home.OWED_ALL, home.watched.value to home.owed)
            assertEquals(false, home.halted)
            assertEquals(mapOf(State.MISSING to 1), counts)
        } finally {
            Home.ASK_STUDIO = 20_000
        }
    }

    @Test
    fun `another device on the same address gets nothing`() {
        FakeMedia.install(FakeMedia.Entry(1, "a.jpg", bytes(1)))
        allowPhotos()
        home.pair(Pairing(server.credentials, "0".repeat(64)))
        home.backUp()
        assertEquals(Trouble.DIFFERENT_DEVICE, home.backup.value.trouble)
        assertEquals("0", server.call("""["uploads", [], {}]"""))
    }

    @Test
    fun `key is stored encrypted and disappears after disconnecting`() {
        server.pair()
        home.refresh()
        assertEquals("very-secret-key", home.pairing!!.who.auth)
        fun files() = app.dataDir.walk().filter(File::isFile).toList()
        assertTrue(files().any { "pairing" in it.readText() })
        assertFalse(files().any { "very-secret-key" in it.readText() })
        home.forget()
        assertNull(home.pairing)
        assertNull(home.link.value)
        server.pair()       // the emptied database can be used again
        home.refresh()
        assertNull(home.sync.value.trouble)
    }

    @Test
    fun `automatic backup is planned only when it is on`() {
        fun planned() = listOf("hourly", "watch").flatMap { WorkManager.getInstance(app).getWorkInfosForUniqueWork(it).get() }
            .count { !it.state.isFinished }
        server.pair()
        BackupWorker.schedule(app)
        assertEquals(0, planned())
        home.auto = true
        BackupWorker.schedule(app)
        assertEquals(2, planned())
        home.auto = false
        BackupWorker.schedule(app)
        assertEquals(0, planned())
    }

    @Test
    fun `the player reads a video from Studio piece by piece`() {
        val whole = ByteArray(1000) { it.toByte() }
        val asked = mutableListOf<Long>()
        val source = Pieces(1000) { from -> asked += from; whole.copyOfRange(from.toInt(), minOf(1000, from.toInt() + 300)) }
        fun read(position: Long, length: Long = -1): ByteArray {
            val spec = DataSpec.Builder().setUri("studio://1").setPosition(position).setLength(length).build()
            assertEquals(if (length < 0) 1000 - position else length, source.open(spec))
            val out = ByteArrayOutputStream()
            val buffer = ByteArray(70)
            while (true) source.read(buffer, 0, 70).let { n -> if (n < 0) null else out.write(buffer, 0, n) } ?: break
            source.close()
            return out.toByteArray()
        }
        assertArrayEquals(whole, read(0))
        assertEquals(listOf(0L, 300L, 600L, 900L), asked)
        assertArrayEquals(whole.copyOfRange(950, 1000), read(950))      // still held
        assertArrayEquals(whole.copyOfRange(100, 450), read(100, 350))
        assertEquals(listOf(0L, 300L, 600L, 900L, 100L, 400L), asked)
        assertEquals(0, read(1000).size)
    }

    @Test
    fun `photo is cut and turned the same way at any size`() {
        // four colors, each in its corner
        val b = Bitmap.createBitmap(80, 40, Bitmap.Config.ARGB_8888)
        val colors = listOf(Color.RED, Color.GREEN, Color.BLUE, Color.WHITE)
        Canvas(b).apply { colors.forEachIndexed { n, c -> drawRect(40f * (n % 2), 20f * (n / 2), 40f * (n % 2) + 40, 20f * (n / 2) + 20, Paint().apply { color = c }) } }
        fun corners(p: Bitmap) = listOf(2 to 2, p.width - 3 to 2, 2 to p.height - 3, p.width - 3 to p.height - 3).map { (x, y) -> colors.indexOf(p.getPixel(x, y)) }
        val whole = Leveled(2f, 0f).whole
        assertEquals(listOf(0, 1, 2, 3), corners(render(b, 0, Retouch(), whole, null, 80, 40)))
        assertEquals(listOf(0, 1, 2, 3), corners(render(b, 0, Retouch(), whole, null, 800, 400)))
        val side = Leveled(0.5f, 0f).whole
        assertEquals(listOf(2, 0, 3, 1), corners(render(b, 90, Retouch(), side, null, 400, 800)))
        assertEquals(listOf(1, 3, 0, 2), corners(render(b, 270, Retouch(), side, null, 40, 80)))
        // only the upper right quarter
        val quarter = Cut(0.25f, -0.125f, 0.4f, 0.2f)
        assertEquals(listOf(1, 1, 1, 1), corners(render(b, 0, Retouch(), quarter, null, 200, 100)))
        // no empty corner inside of the largest frame, and empty ones around it
        val level = Leveled(2f, 10f)
        val turned = render(b, 0, Retouch(angle = 10f), level.largest(), null, 300, 150)
        assertTrue((0 until 300).all { x -> (0 until 150).all { y -> turned.getPixel(x, y) ushr 24 == 255 } })
        assertEquals(0, render(b, 0, Retouch(angle = 10f), level.whole, null, 300, 150, open = true).getPixel(0, 0))
    }

    @Test
    fun `what the computer painted belongs to the same place of a photo that lies on its side`() {
        val patch = Patch(1, 20, 0, 20, 10, 40, 20)     // the right half of the top
        fun piece(p: Patch, most: Long) = Bitmap.createBitmap(p.width, p.height, Bitmap.Config.ARGB_8888).apply { assertTrue(most > 0); eraseColor(Color.GREEN) }
        for (turn in listOf(0, 90, 180, 270)) {
            val side = turn % 180 != 0
            val b = Bitmap.createBitmap(if (side) 200 else 400, if (side) 400 else 200, Bitmap.Config.ARGB_8888).apply { eraseColor(Color.RED) }
            lay(b, turn, listOf(patch), ::piece)
            val up = render(b, turn, Retouch(), Leveled(2f, 0f).whole, null, 400, 200)
            assertEquals(listOf(Color.RED, Color.GREEN, Color.RED, Color.RED), listOf(100 to 50, 300 to 50, 100 to 150, 300 to 150).map { (x, y) -> up.getPixel(x, y) })
        }
        // the strength of the colors
        val b = Bitmap.createBitmap(40, 20, Bitmap.Config.ARGB_8888).apply { eraseColor(Color.RED) }
        // paint keeps its color under a filter, moves with the photo and does not leave it
        val red = Line(.1f, listOf(.25f to .5f), ink = "#ff0000")
        fun inked(vararg l: Line, angle: Float = 0f) = render(b, 0, Retouch(Tune(Tint.GRAY), paint = l.toList(), angle = angle), Leveled(2f, angle).whole, null, 400, 200, open = true)
        inked(red).let { p -> assertEquals(Color.RED, p.getPixel(100, 100)); assertNotEquals(Color.RED, p.getPixel(150, 100)) }
        assertNotEquals(Color.RED, inked(red, red.copy(ink = "")).getPixel(100, 100))
        inked(Line(.1f, listOf(0f to .5f), ink = "#ff0000"), angle = 20f).let { p -> assertEquals(0, p.getPixel(0, 0)) }
        fun tinted(v: Int) = render(b, 0, Retouch(patches = listOf(patch.copy(colors = true)), tint = v), Leveled(2f, 0f).whole, null, 40, 20).getPixel(5, 5)
        assertEquals(Color.RED, tinted(100))
        assertEquals(Color.rgb(76, 76, 76), tinted(0))
    }

    @Test
    fun `faces are found and changed the same in a photo that lies on its side`() {
        val b = Bitmap.createBitmap(800, 600, Bitmap.Config.ARGB_8888)
        Canvas(b).apply { drawColor(Color.rgb(90, 120, 150)); person(this, 230f, 300f, 200f); person(this, 600f, 300f, 160f) }
        val context = ApplicationProvider.getApplicationContext<Application>()
        assertEquals(null, portraits(context, b) { true })
        val faces = portraits(context, b) { false }!!
        assertEquals(2, faces.size)
        val (left, right) = faces
        // the middle of the mouth and of an iris
        assertEquals(230f, left.mesh.x(13) * 800, 8f)
        assertEquals(370f, left.mesh.y(13) * 600, 8f)
        assertEquals(listOf(186f, 274f), listOf(468, 473).map { left.mesh.x(it) * 800 }.map { x -> listOf(186f, 274f).minBy { abs(it - x) }.also { assertEquals(it, x, 6f) } }.sorted())
        assertTrue(left.eyes && !left.gray)

        val made = b.copy(Bitmap.Config.ARGB_8888, true)
        beautify(made, 0, listOf(Worn(left, Beauty.of(Style.EVENING, 100)), Worn(right, Beauty.of(Style.EVENING, 0))))
        fun lips(p: Bitmap) = p.getPixel(230, 378).let { Color.red(it) - Color.green(it) }
        assertTrue(lips(made) > lips(b) + 30)
        // the other face and the background stay
        for (x in 0 until 800 step 7) for (y in 0 until 600 step 7) if (x > 380 || y < 60) assertEquals(b.getPixel(x, y), made.getPixel(x, y))
        for (turn in listOf(90, 180, 270)) {
            fun turned(p: Bitmap, by: Int) = Bitmap.createBitmap(p, 0, 0, p.width, p.height, Matrix().apply { postRotate(by.toFloat()) }, true).copy(Bitmap.Config.ARGB_8888, true)
            val stored = turned(b, -turn)
            beautify(stored, turn, listOf(Worn(left, Beauty.of(Style.EVENING, 100))))
            val up = turned(stored, turn)
            assertEquals(800 to 600, up.width to up.height)
            assertEquals(lips(made).toFloat(), lips(up).toFloat(), 12f)
            assertEquals(b.getPixel(600, 340), up.getPixel(600, 340))
        }
    }

    @Test
    fun `foreground is corrected by a finger`() {
        val mask = Bitmap.createBitmap(200, 100, Bitmap.Config.ARGB_8888).apply { eraseColor(Color.BLACK) }
        val add = Line(.1f, listOf(.25f to .5f, .75f to .5f))
        val once = correct(mask, listOf(add))
        assertEquals(listOf(Color.WHITE, Color.WHITE, Color.BLACK), listOf(50 to 50, 100 to 50, 100 to 10).map { (x, y) -> once.getPixel(x, y) })
        val twice = correct(mask, listOf(add, Line(.05f, listOf(.5f to .5f), add = false)))
        assertEquals(listOf(Color.WHITE, Color.BLACK), listOf(50 to 50, 100 to 50).map { (x, y) -> twice.getPixel(x, y) })
        assertEquals(Color.BLACK, mask.getPixel(100, 50))
    }
}
