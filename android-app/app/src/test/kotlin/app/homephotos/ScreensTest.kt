package app.homephotos

import androidx.compose.ui.test.hasScrollAction
import android.app.ActivityManager
import android.app.NotificationManager
import android.appwidget.AppWidgetManager
import android.content.ComponentName
import android.content.Intent
import android.content.IntentFilter
import android.graphics.Bitmap
import android.graphics.BitmapFactory
import android.graphics.Canvas
import android.graphics.Color
import android.graphics.Color as AndroidColor
import android.graphics.Paint
import android.media.ExifInterface
import android.os.Looper
import android.view.View.MeasureSpec.EXACTLY
import android.view.View.MeasureSpec.makeMeasureSpec
import android.view.inspector.WindowInspector
import android.widget.TextView
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.graphics.asAndroidBitmap
import androidx.compose.ui.semantics.SemanticsActions
import androidx.compose.ui.test.ExperimentalTestApi
import androidx.compose.ui.test.assertCountEquals
import androidx.compose.ui.test.assertIsNotEnabled
import androidx.compose.ui.test.captureToImage
import androidx.compose.ui.test.click
import androidx.compose.ui.test.doubleClick
import androidx.compose.ui.test.assertIsNotSelected
import androidx.compose.ui.test.hasClickAction
import androidx.compose.ui.test.hasContentDescription
import androidx.compose.ui.test.hasScrollToIndexAction
import androidx.compose.ui.test.hasSetTextAction
import androidx.compose.ui.test.hasText
import androidx.compose.ui.test.isEnabled
import androidx.compose.ui.test.isRoot
import androidx.compose.ui.test.isSelectable
import androidx.compose.ui.test.junit4.createEmptyComposeRule
import androidx.compose.ui.test.longClick
import androidx.compose.ui.test.onAllNodesWithContentDescription
import androidx.compose.ui.test.onAllNodesWithText
import androidx.compose.ui.test.onFirst
import androidx.compose.ui.test.onLast
import androidx.compose.ui.test.onNodeWithText
import androidx.compose.ui.test.onRoot
import androidx.compose.ui.test.performClick
import androidx.compose.ui.test.onNodeWithContentDescription
import androidx.compose.ui.test.performScrollTo
import androidx.compose.ui.test.performScrollToIndex
import androidx.compose.ui.test.performScrollToNode
import androidx.compose.ui.test.performSemanticsAction
import androidx.compose.ui.test.performTextInput
import androidx.compose.ui.test.performTouchInput
import androidx.compose.ui.test.pinch
import androidx.compose.ui.test.swipe
import androidx.compose.ui.unit.dp
import androidx.lifecycle.ViewModelProvider
import androidx.test.core.app.ActivityScenario
import androidx.work.WorkInfo
import androidx.work.WorkManager
import androidx.work.testing.TestListenableWorkerBuilder
import app.homephotos.core.Care
import app.homephotos.core.Dates
import app.homephotos.core.Depth
import app.homephotos.core.End
import app.homephotos.core.Filter
import app.homephotos.core.Focus
import app.homephotos.core.Item
import app.homephotos.core.Journal
import app.homephotos.core.Leveled
import app.homephotos.core.Line
import app.homephotos.core.Lipstick
import app.homephotos.core.Local
import app.homephotos.core.Loose
import app.homephotos.core.Shelf
import app.homephotos.core.State
import app.homephotos.core.Studio
import app.homephotos.core.Style
import app.homephotos.core.Tint
import app.homephotos.core.Tune
import app.homephotos.core.Turned
import coil3.SingletonImageLoader
import java.io.ByteArrayOutputStream
import java.io.File
import java.nio.ByteBuffer
import java.time.Duration
import java.time.LocalDate
import java.time.LocalDateTime
import java.time.ZoneOffset
import java.time.ZonedDateTime
import java.time.format.DateTimeFormatter
import kotlin.concurrent.thread
import org.junit.Assert.assertArrayEquals
import kotlinx.coroutines.runBlocking
import org.junit.After
import org.junit.Assert.assertArrayEquals
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNotEquals
import org.junit.Assert.assertTrue
import org.junit.Before
import org.junit.Rule
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.Shadows.shadowOf
import org.robolectric.annotation.Config
import org.robolectric.shadows.ShadowToast

/** Walks through the app against the fake device and leaves pictures of the screens in build/shots. */
@OptIn(ExperimentalTestApi::class)
@RunWith(RobolectricTestRunner::class)
@Config(qualifiers = "cs-rCZ-w411dp-h860dp-xhdpi")
abstract class Screens {
    @get:Rule val rule = createEmptyComposeRule()
    protected val server = FakeServer(photos = 600)

    /** Robolectric looks this class up once, and aborts the process when a thread that decodes pictures is the first to need it. */
    @Before
    fun warmUp() = Bitmap.createBitmap(1, 1, Bitmap.Config.ARGB_8888).copyPixelsToBuffer(ByteBuffer.allocate(4))

    @After
    fun close() {
        SingletonImageLoader.get(app).shutdown()
        server.close()
    }

    protected fun shot(name: String, rounds: Int = 200) {
        repeat(rounds) {     // pictures come from the network, a few in every round
            rule.waitForIdle()
            rule.mainClock.advanceTimeBy(20)      // only this makes time pass for the app
            Thread.sleep(20)
        }
        val dir = File(System.getProperty("shots")!!).apply { mkdirs() }
        fun capture() = rule.onAllNodes(isRoot()).onLast().captureToImage().asAndroidBitmap()
        repeat(3) { capture(); Thread.sleep(100) }      // pictures fade in, and here only a capture draws the next frame
        val image = capture()
        dir.resolve("$name.png").outputStream().use { image.compress(Bitmap.CompressFormat.PNG, 100, it) }
    }

    /** A sheet or a dialog has its own window, which [shot] does not see. */
    protected fun window(name: String) {
        repeat(20) {
            rule.waitForIdle()
            rule.mainClock.advanceTimeBy(20)
        }
        val image = rule.runOnIdle {
            val views = WindowInspector.getGlobalWindowViews()
            Bitmap.createBitmap(views.maxOf { it.width }, views.maxOf { it.height }, Bitmap.Config.ARGB_8888).also { b ->
                val canvas = Canvas(b)
                views.forEach { v ->
                    canvas.save()
                    canvas.translate((b.width - v.width) / 2f, (b.height - v.height) / 2f)
                    v.draw(canvas)
                    canvas.restore()
                }
            }
        }
        File(System.getProperty("shots")!!).apply { mkdirs() }.resolve("$name.png").outputStream().use { image.compress(Bitmap.CompressFormat.PNG, 100, it) }
    }

    protected fun wait(text: String) = rule.waitUntilAtLeastOneExists(hasText(text, substring = true), 10_000)
    protected fun tap(text: String) = rule.onAllNodesWithText(text).onFirst().performClick()
    /** Tabs of the photo editor do not fit on the screen all at once. */
    protected fun tab(text: String) = rule.onNode(hasText(text) and hasClickAction()).performScrollTo().performClick()
    protected fun photo() = rule.onAllNodes(hasContentDescription("IMG_", substring = true)).onFirst()

    protected fun look(name: String) {
        rule.onNode(hasContentDescription("Zobrazení")).performClick()
        wait(name)
        tap(name)
        rule.waitForIdle()
    }

    protected fun pinch(apart: Boolean) {
        rule.onNode(hasScrollToIndexAction()).performTouchInput {
            val (near, far) = 60f to 330f
            fun ends(d: Float) = (center - Offset(d, 0f)) to (center + Offset(d, 0f))
            val (a, b) = ends(if (apart) near else far)
            val (c, d) = ends(if (apart) far else near)
            pinch(a, c, b, d, 300)
        }
        rule.waitForIdle()
    }

    protected fun start() {
        allowPhotos()
        server.pair()
        app.home.refresh()
    }
}

class LooksTest : Screens() {
    @Test
    fun `photos can be shown in several ways`() {
        start()
        ActivityScenario.launch(MainActivity::class.java).use {
            rule.waitUntilAtLeastOneExists(hasContentDescription("IMG_", substring = true), 10_000)
            val size = app.home.view.size
            pinch(apart = true)
            assertTrue(app.home.view.size < size)
            shot("a-priblizeno")
            pinch(apart = false)
            pinch(apart = false)
            assertTrue(app.home.view.size > size)
            shot("b-oddaleno")
            app.home.view = View()
            look("Mozaika")
            shot("c-mozaika")
            look("Po měsících")
            shot("d-mesice")
            look("Přehled let")
            shot("e-roky")
            assertEquals(Look.YEARS, app.home.view.look)
        }
    }
}

class PhoneFoldersTest : Screens() {
    @Test
    fun `folders of the phone show what is missing and send what was picked`() {
        val known = List(9) { n -> FakeMedia.Entry(n + 1L, "PXL_$n.jpg", ByteArray(500 + n) { (it * n).toByte() }) }
        val media = FakeMedia.install(*known.toTypedArray())
        start()
        app.home.decided = true
        assertEquals(End.FINISHED, app.home.backUp())
        media.entries += List(4) { n -> FakeMedia.Entry(n + 20L, "PXL_2$n.jpg", ByteArray(3000 + n) { (it * 3 + n).toByte() }) }
        media.entries += FakeMedia.Entry(30, "PXL_3.jpg", ByteArray(4000))
        media.entries += FakeMedia.Entry(40, "VID_1.mp4", ByteArray(45_000_000) { (it / 7).toByte() }, video = true)
        media.entries += List(3) { n -> FakeMedia.Entry(n + 50L, "IMG-WA$n.jpg", ByteArray(700 + n), "Pictures/WhatsApp Images/") }
        ActivityScenario.launch(MainActivity::class.java).use {
            wait("Alba")
            tap("Alba")
            wait("V tomto telefonu")
            tap("V tomto telefonu")
            wait("WhatsApp Images")
            shot("f-slozky")
            tap("Camera")
            wait("Chybí: 5")
            wait("Nejisté: 1")
            shot("g-slozka")
            tap("Chybí: 5")
            rule.onNode(hasContentDescription("VID_1.mp4", substring = true)).performClick()
            rule.onNode(hasContentDescription("PXL_21.jpg", substring = true)).performClick()
            wait("Nahrát 2 soubory")
            shot("h-vyber-ve-slozce")
            app.home.link.value!!.backup.choose(app.home.phone.files(setOf(Phone.CAMERA)).filter { it.name == "VID_1.mp4" || it.name == "PXL_21.jpg" })
            server.call("""["set", [], {"slow": 0.15}]""")
            val run = thread { app.home.backUp(chosen = true) }
            rule.onNode(hasContentDescription("Zpět")).performClick()
            rule.onNode(hasContentDescription("Zpět")).performClick()
            tap("Záloha")
            wait("Zobrazit soubory")
            rule.waitUntil(30_000) { (app.home.backup.value.progress?.sent ?: 0) in 9_000_000..31_000_000 }
            shot("i-zaloha-bezi", 5)
            tap("Zobrazit soubory")
            wait("Právě se nahrává")
            shot("j-nahravani", 25)
            server.call("""["set", [], {"lag": 4}]""")
            wait("Čeká na Monument")
            server.call("""["set", [], {"lag": 0}]""")
            run.join()
            wait("Odesláno: 2")
            shot("k-hotovo")
            media.entries += List(4) { n -> FakeMedia.Entry(60L + n, "VID_WA$n.mp4", ByteArray(if (n == 3) 50_000_000 else 9000 + n), "Pictures/WhatsApp Video/", video = true) }
            server.call("""["photo", [9001, "2025-07-12 18:30:00"], {"filename": "vid_wa0.mp4", "filesize": 9000, "checksum": "${nameSum("vid_wa0.mp4.9000")}"}]""")
            app.home.link.value!!.run { catalog.sync(device) }
            rule.onNode(hasContentDescription("Zpět")).performClick()
            rule.onNode(hasScrollToIndexAction()).performScrollToNode(hasText("Videa v telefonu"))
            rule.onNode(hasText("Videa v telefonu")).performScrollTo().performClick()
            wait("V Monumentu je 1 z 5")
            wait("Chybí: 3")
            wait("nad 50 MB: 1")
            shot("ka-videa")
        }
        assertEquals(4, app.home.link.value!!.backup.counts()[State.MISSING] ?: 0)
    }
}

class QueueTest : Screens() {
    @Test
    fun `the queue is paused, goes on, loses a file and is cancelled`() {
        FakeMedia.install(*Array(5) { n -> FakeMedia.Entry(n + 1L, "PXL_$n.jpg", ByteArray(20_000_000 + n) { (it / 9 + n).toByte() }) })
        start()
        app.home.decided = true
        server.call("""["set", [], {"slow": 0.8}]""")         // so that the first file is still on its way when the button is pressed
        ActivityScenario.launch(MainActivity::class.java).use {
            val first = thread { app.home.backUp() }
            tap("Záloha")
            wait("Zobrazit soubory")
            tap("Zobrazit soubory")
            rule.waitUntil(20_000) { (app.home.backup.value.progress?.sent ?: 0) > 1_000_000 }
            shot("qa-bezi", 2)
            tap("Pozastavit")
            wait("Nahrávání je pozastavené")
            first.join(5000)
            assertEquals(false, first.isAlive)
            shot("qb-pozastaveno")
            assertEquals(null, app.home.backUp())
            rule.waitUntilAtLeastOneExists(hasContentDescription("Vyřadit PXL_2.jpg z fronty"), 10_000)
            rule.onNode(hasContentDescription("Vyřadit PXL_2.jpg z fronty")).performClick()
            rule.waitUntilDoesNotExist(hasContentDescription("Vyřadit PXL_2.jpg z fronty"), 10_000)
            assertEquals(State.SKIPPED, app.home.link.value!!.backup.rows().values.single { it.name == "PXL_2.jpg" }.state)
            // the device has no storage
            app.home.resume()
            server.call("""["set", [], {"slow": 0, "no_volume": true}]""")
            app.home.backUp()
            wait("nemá kam ukládat")
            wait("Pokračovat")
            shot("qc-bez-disku")
            tap("Zrušit frontu")
            wait("4 soubory se nebudou nahrávat")
            window("qd-zrusit")
            rule.onAllNodes(hasText("Zrušit frontu")).onLast().performClick()
            wait("Ve frontě nic není")
            app.home.watched.value = Trouble.WATCHED_STORAGE
            wait("Studio hlásí")
            shot("qe-hlidac")
            assertEquals(mapOf(State.SKIPPED to 5), app.home.link.value!!.backup.counts())
        }
    }
}

class FreeingTest : Screens() {
    @Test
    fun `old files leave the phone only after they were compared with the device`() {
        val old = System.currentTimeMillis() / 1000 - 200 * 86_400L
        val media = FakeMedia.install(*Array(4) { FakeMedia.Entry(it + 1L, "PXL_$it.jpg", ByteArray(60_000 - it * 9000) { n -> (n * (it + 3)).toByte() }, taken = old) })
        media.entries += FakeMedia.Entry(9, "PXL_9.jpg", ByteArray(700) { 5 }, taken = System.currentTimeMillis() / 1000)
        start()
        app.home.backUp()
        media.entries += FakeMedia.Entry(10, "PXL_10.jpg", ByteArray(800) { 7 }, taken = old)       // not backed up
        val link = app.home.link.value!!
        assertEquals(5, link.backup.counts()[State.SAFE])
        ActivityScenario.launch(MainActivity::class.java).use { activity ->
            fun tile(name: String) = hasContentDescription("$name, ", substring = true)
            fun answer(yes: Boolean) = activity.onActivity {
                if (yes) media.agree()
                val asked = shadowOf(it).nextStartedActivityForResult
                it.activityResultRegistry.dispatchResult(asked.requestCode, if (yes) android.app.Activity.RESULT_OK else android.app.Activity.RESULT_CANCELED, null)
            }
            tap("Záloha")
            wait("Nastavení")
            rule.onNode(hasScrollToIndexAction()).performScrollToNode(hasText("Uvolnit místo"))
            rule.onNode(hasText("Uvolnit místo")).performScrollTo().performClick()
            wait("Vrať se zítra")
            rule.waitUntilAtLeastOneExists(tile("PXL_0.jpg"), 10_000)
            rule.onNode(tile("PXL_0.jpg")).performClick()
            wait("Porovnat 1 soubor")
            rule.onNode(hasText("Porovnat 1 soubor", substring = true)).assertIsNotEnabled()
            rule.onNode(tile("PXL_0.jpg")).performClick()
            // everything has been there for two days
            AndroidDb(app).exec("UPDATE b_top SET at=at-172800, id=${link.catalog.items(Shelf.Library).maxOf { it.id }}")
            app.home.changed()
            wait("Nahoře jsou největší")
            rule.onAllNodes(hasContentDescription("PXL_", substring = true)).assertCountEquals(4)
            rule.onAllNodes(tile("PXL_9.jpg")).assertCountEquals(0)
            tap("Vybrat všech 4")
            // one of them is deleted on the device from elsewhere
            server.call("""["write", ["DELETE", "content", [${link.catalog.items(Shelf.Library).single { it.name == "PXL_1.jpg" }.id}]], {}]""")
            rule.onNode(hasText("Porovnat 4 soubory", substring = true)).performClick()
            wait("Porovnává se s Monumentem")
            shot("yb-porovnani")
            wait("Smazat z telefonu 3 soubory")
            wait("1 v Monumentu není")
            shot("yc-uvolnit")
            rule.onNode(hasText("Smazat z telefonu 3 soubory", substring = true)).performClick()
            wait("Všechny appka právě porovnala")
            window("yd-smazat")
            // changed on the device while the question was open
            server.call("""["write", ["DELETE", "content", [${link.catalog.items(Shelf.Library).single { it.name == "PXL_2.jpg" }.id}]], {}]""")
            tap("Přesunout do koše")
            wait("Porovnej je znovu")
            assertEquals(null, media.request)
            rule.onNode(tile("PXL_2.jpg")).performClick()
            wait("Smazat z telefonu 2 soubory")
            rule.onNode(hasText("Smazat z telefonu 2 soubory", substring = true)).performClick()
            wait("Všechny appka právě porovnala")
            tap("Přesunout do koše")
            rule.waitUntil(20_000) { media.request != null }
            rule.waitForIdle()
            answer(true)
            wait("V koši telefonu jsou 2 soubory")
            assertEquals(setOf(1L, 4L), media.trash.map { it.id }.toSet())
            tap("Vrátit zpět")
            rule.waitForIdle()
            answer(true)
            rule.waitUntilAtLeastOneExists(tile("PXL_0.jpg"), 10_000)
            assertEquals(emptySet<FakeMedia.Entry>(), media.trash)
            // a video of which Studio stored a smaller version is marked, left out of "select all" and stays without Studio's word
            val video = FakeMedia.Entry(20, "VID_20.mp4", ByteArray(90_000) { n -> (n * 7).toByte() }, video = true, taken = old)
            val sum = java.security.MessageDigest.getInstance("SHA-1").digest(video.bytes).joinToString("") { b -> "%02x".format(b) }
            server.call("""["photo", [20, "2026-01-01 10:00:00"], {"filename": "VID_20_komprese.mp4", "filesize": 9000, "type": 2, "checksum": "s"}]""")
            link.catalog.sync(link.device)
            AndroidDb(app).exec("INSERT INTO b_hash VALUES('content://media/external/video/media/20', 90000, 1700000000, ?)", sum)
            AndroidDb(app).exec("INSERT INTO b_small VALUES(?, 20, 9000)", sum)
            media.entries += video
            app.home.changed()
            rule.waitUntilAtLeastOneExists(hasContentDescription("VID_20.mp4, 90", substring = true), 10_000)
            val full = FakeMedia.Entry(21, "VID_21.mp4", ByteArray(80_000) { n -> (n * 3).toByte() }, video = true, taken = old)
            server.call("""["photo", [21, "2026-01-01 11:00:00"], {"filename": "VID_21.mp4", "filesize": 80000, "type": 2, "checksum": "${java.security.MessageDigest.getInstance("SHA-1").digest("vid_21.mp4.80000".toByteArray()).joinToString("") { b -> "%02x".format(b) }}"}]""")
            link.catalog.sync(link.device)
            media.entries += full
            app.home.changed()
            rule.waitUntilAtLeastOneExists(hasContentDescription("VID_21.mp4, 80", substring = true) and hasContentDescription("Neoptimalizované", substring = true), 10_000)
            shot("ye-vsechno")
            tap("Neoptimalizovaná videa")
            wait("Vybrat všech 1")
            rule.onAllNodes(tile("VID_20.mp4")).assertCountEquals(0)
            tap("Optimalizovaná videa")
            rule.waitUntilAtLeastOneExists(hasContentDescription("Optimalizované, v Monumentu 9", substring = true), 10_000)
            rule.onAllNodes(tile("VID_21.mp4")).assertCountEquals(0)
            rule.onAllNodes(tile("PXL_0.jpg")).assertCountEquals(0)
            tap("Vybrat všech 1")
            shot("yf-optimalizovana")
            rule.onNode(hasText("Porovnat 1 soubor", substring = true)).performClick()
            wait("Studio nepotvrdilo")
        }
    }
}

class ClutterTest : Screens() {
    @Test
    fun `pictures from messages are looked through and go to the trash of the phone`() {
        val wa = "Android/media/com.whatsapp/WhatsApp/Media/WhatsApp Images/"
        val media = FakeMedia.install(FakeMedia.Entry(1, "PXL_1.jpg", ByteArray(500) { it.toByte() }))
        media.entries += List(6) { FakeMedia.Entry(10L + it, "IMG-WA$it.jpg", ByteArray(700 + it) { n -> (n * it).toByte() }, wa + if (it == 5) "Sent/" else "", camera = false, drawing = it < 3) }
        media.entries += FakeMedia.Entry(30, "Screenshot_1.jpg", ByteArray(900), "Pictures/Screenshots/", camera = false)
        start()
        val library = app.home.link.value!!.library
        val alena = app.home.link.value!!.catalog.people().first { it.name == "Alena" }.id
        val photo = library.items(Shelf.OfPerson(alena))[0].id
        // the Monument has one of them, with a person it knows
        server.call("""["photo", [$photo, "2026-12-20 10:00:00"], {"filename": "IMG-WA4.jpg", "filesize": 704, "checksum": "${media.entries.single { it.name == "IMG-WA4.jpg" }.bytes.let { java.security.MessageDigest.getInstance("SHA-1").digest(it).joinToString("") { b -> "%02x".format(b) } }}"}]""")
        app.home.link.value!!.run { catalog.sync(device) }
        ActivityScenario.launch(MainActivity::class.java).use { activity ->
            fun tile(name: String) = hasContentDescription("$name, ", substring = true)
            fun gone(name: String) = rule.waitUntil(10_000) { rule.onAllNodes(tile(name)).fetchSemanticsNodes().isEmpty() }
            fun answer(yes: Boolean) = activity.onActivity {
                if (yes) media.agree()
                val asked = shadowOf(it).nextStartedActivityForResult
                it.activityResultRegistry.dispatchResult(asked.requestCode, if (yes) android.app.Activity.RESULT_OK else android.app.Activity.RESULT_CANCELED, null)
            }
            tap("Záloha")
            wait("Nastavení")
            rule.onNode(hasScrollToIndexAction()).performScrollToNode(hasText("Úklid telefonu"))
            rule.onNode(hasText("Úklid telefonu")).performScrollTo().performClick()
            wait("Vše mimo foťák")
            rule.onAllNodes(tile("PXL_1.jpg")).assertCountEquals(0)
            rule.waitUntilAtLeastOneExists(hasContentDescription("IMG-WA4.jpg, Bezpečně", substring = true), 10_000)
            shot("zf-uklid")
            tap("Skrýt známé lidi")
            gone("IMG-WA4.jpg")
            wait("Na ostatních můžou být lidé taky")
            tap("Vypadá jako kresba")
            gone("IMG-WA3.jpg")
            rule.onNode(hasContentDescription("Složka")).performClick()
            wait("WhatsApp")
            tap("WhatsApp")
            wait("Vybrat všech 3")
            tap("Vybrat všech 3")
            wait("Smazat z telefonu 3")
            rule.onNode(tile("IMG-WA1.jpg")).performClick()
            wait("Smazat z telefonu 2")
            shot("zg-kresby")
            tap("Skrýt známé lidi")
            rule.onNode(hasText("Smazat z telefonu 2", substring = true)).performClick()
            wait("2 nejsou v Monumentu")
            window("zh-smazat")
            tap("Přesunout do koše")
            rule.waitUntil(10_000) { media.request != null }
            answer(false)
            rule.waitForIdle()
            rule.onNode(tile("IMG-WA0.jpg")).assertExists()
            rule.onNode(hasText("Smazat z telefonu 2", substring = true)).performClick()
            wait("2 nejsou v Monumentu")
            tap("Přesunout do koše")
            rule.waitForIdle()
            answer(true)
            gone("IMG-WA0.jpg")
            assertEquals(setOf(10L, 12L), media.trash.map { it.id }.toSet())
            wait("V koši telefonu jsou 2 obrázky")
            tap("Vrátit zpět")
            rule.waitForIdle()
            answer(true)
            rule.waitUntilAtLeastOneExists(tile("IMG-WA0.jpg"), 10_000)
            assertEquals(emptySet<FakeMedia.Entry>(), media.trash)
            // held, it opens in full and the page stays as it was
            rule.onNode(tile("IMG-WA1.jpg")).performTouchInput { longClick() }
            rule.waitUntilAtLeastOneExists(hasContentDescription("Podrobnosti"), 10_000)
            rule.onNode(hasContentDescription("Zpět")).performClick()
            wait("Vybrat všech 3")
        }
    }
}

private fun nameSum(text: String) = java.security.MessageDigest.getInstance("SHA-1").digest(text.toByteArray()).joinToString("") { "%02x".format(it) }

class SearchTest : Screens() {
    @Test
    fun `photos are found by words and filters and trips are recognized`() {
        start()
        ActivityScenario.launch(MainActivity::class.java).use {
            rule.waitUntilAtLeastOneExists(hasContentDescription("IMG_", substring = true), 10_000)
            rule.onNode(hasContentDescription("Hledat")).performClick()
            wait("Místo, člověk")
            rule.onNode(hasSetTextAction()).performTextInput("česko alena")
            rule.mainClock.advanceTimeBy(300)
            wait("Vymazat")
            shot("l-hledani")
            val words = app.home.link.value!!.library.find(Filter("česko alena")).items.size
            assertTrue(words > 0)
            tap("Místo")
            wait("celá země")
            window("m-misto")
            tap("Olomouc")
            tap("Hotovo")
            wait("Olomouc")
            shot("n-filtr", 60)
            tap("Období")
            wait("Vybrat dny")
            window("o-obdobi")
            tap("Vybrat dny")
            rule.waitForIdle()
            window("p-dny")
            tap("Zrušit")
            tap("Hotovo")
            rule.onNode(hasContentDescription("Zpět")).performClick()
            tap("Alba")
            wait("Výlety")
            shot("q-alba")
            tap("Výlety")
            wait("Rovinj")
            shot("r-vylety")
            tap("Rovinj, Chorvatsko")
            rule.waitUntilAtLeastOneExists(hasContentDescription("IMG_", substring = true), 10_000)
            rule.onNode(hasContentDescription("Další")).performClick()
            wait("Přejmenovat výlet")
            assertEquals(0, rule.onAllNodesWithText("Vrátit název", substring = true).fetchSemanticsNodes().size)
            // the dialog with the name cannot be typed into here, a text field in it never gets idle
            app.home.link.value!!.library.run { nameTrip(trips().first { it.place?.town == "Rovinj" }, "Moře s dětmi") }
            app.home.changed()
            wait("Vrátit název Rovinj, Chorvatsko")
            window("ra-vylet")
            tap("Vrátit název Rovinj, Chorvatsko")
            rule.waitUntil(10_000) { app.home.link.value!!.library.trips().none { it.name != null } }
            app.home.link.value!!.library.run { nameTrip(trips().first { it.place?.town == "Rovinj" }, "Moře s dětmi") }
            app.home.changed()
            rule.waitForIdle()
            rule.onAllNodes(hasContentDescription("IMG_", substring = true))[3].performClick()
            rule.waitUntilAtLeastOneExists(hasContentDescription("Podrobnosti"), 10_000)
            rule.onNode(hasContentDescription("Další")).performClick()
            wait("Dát jako hlavní fotku výletu")
            tap("Dát jako hlavní fotku výletu")
            fun trip() = app.home.link.value!!.library.trips().single { it.name == "Moře s dětmi" }
            rule.waitUntil(10_000) { trip().cover.id == trip().items[3].id }
            rule.onNode(hasContentDescription("Zpět")).performClick()
            rule.waitUntilAtLeastOneExists(hasContentDescription("Další"), 10_000)
            rule.onNode(hasContentDescription("Zpět")).performClick()
            wait("Moře s dětmi")
            shot("rb-vylety", 60)
            tap("Moře s dětmi")
            rule.waitUntilAtLeastOneExists(hasContentDescription("IMG_", substring = true), 10_000)
            photo().performClick()
            rule.waitUntilAtLeastOneExists(hasContentDescription("Podrobnosti"), 10_000)
            rule.onNode(hasContentDescription("Podrobnosti")).performClick()
            wait("Fotoaparát")
            window("s-podrobnosti")
            rule.waitUntil(20_000) { rule.onAllNodesWithText("Výlet má novou hlavní fotku").fetchSemanticsNodes().isEmpty() }     // the message covers the button
            tap("Porovnat s ostatními")
            wait("Teď přejdi")
            rule.onRoot().performTouchInput { swipe(Offset(width * 0.9f, height * 0.3f), Offset(width * 0.1f, height * 0.3f)) }
            wait("Druhý řádek: ")
            shot("sa-porovnani", 40)
            assertTrue(app.home.info)
            // stays open in the next photo that is opened, until it is turned off
            rule.onNode(hasContentDescription("Zpět")).performClick()
            rule.waitUntilAtLeastOneExists(hasContentDescription("IMG_", substring = true), 10_000)
            photo().performClick()
            wait("Fotoaparát")
            rule.onNode(hasContentDescription("Skrýt podrobnosti")).performClick()
            rule.onNode(hasContentDescription("Podrobnosti")).assertExists()
            rule.waitUntil(5_000) { rule.onAllNodesWithText("Fotoaparát").fetchSemanticsNodes().isEmpty() }
            assertTrue(!app.home.info)
        }
    }
}

class StudioTest : Screens() {
    @Test
    fun `Studio finds photos by what is in them`() = FakeStudio().use { studio ->
        start()
        val (computer, code) = fromStudioCode(studio.call("code"))!!
        val mine = app.home.link.value!!.library.items(Shelf.Library).map { it.id }
        studio.call("""{"text": [${mine[40]}, 999999], "look": ${mine.slice(listOf(90, 7, 300, 55, 21, 130)).map { listOf(it, 5.0) }}}""")
        ActivityScenario.launch(MainActivity::class.java).use {
            tap("Záloha")
            wait("Nastavení")
            rule.onNode(hasScrollToIndexAction()).performScrollToNode(hasText("Připojit Studio"))
            tap("Připojit Studio")
            wait("Naskenovat kód")
            shot("studio-0", 20)
            // a computer that the phone cannot get to
            it.onActivity { a -> ViewModelProvider(a)[Model::class.java].asking.join("""homephotos-studio:{"hosts":["127.0.0.1"],"port":1,"key":"k","code":"c"}""") }
            wait("Telefon zkoušel 127.0.0.1:1")
            shot("studio-nedostupne", 20)
            app.home.setStudio(Studio.join(computer, code, "Pixel", "serial"))
            rule.onNode(hasContentDescription("Zpět")).performClick()
            rule.onNode(hasScrollToIndexAction()).performScrollToNode(hasText("Studio v počítači"))
            tap("Studio v počítači")
            wait("Studio odpovídá")
            shot("studio-1", 20)
            rule.onNode(hasContentDescription("Zpět")).performClick()
            tap("Fotky")
            rule.waitUntilAtLeastOneExists(hasContentDescription("IMG_", substring = true), 10_000)
            rule.onNode(hasContentDescription("Hledat")).performClick()
            wait("Místo, člověk")
            rule.onNode(hasSetTextAction()).performTextInput("pes na sněhu")
            repeat(100) { rule.mainClock.advanceTimeBy(20); Thread.sleep(20); rule.waitForIdle() }
            wait("Podle popisu")
            wait("1 položka")           // the catalog has nothing, so what Studio found is shown at once; 999999 is not in the library
            shot("studio-2", 60)
            tap("Podle popisu")
            wait("6 položek")
            shot("studio-3", 60)
            studio.call("off")
            rule.onNode(hasSetTextAction()).performTextInput("x")
            repeat(100) { rule.mainClock.advanceTimeBy(20); Thread.sleep(20); rule.waitForIdle() }
            wait("Studio neodpovídá")
            shot("studio-4", 20)
        }
    }
}

class CollageTest : Screens() {
    @Test
    fun `chosen photos make a collage in the gallery`() {
        val media = FakeMedia.install()
        start()
        val library = app.home.link.value!!.library.items(Shelf.Library)
        ActivityScenario.launch(MainActivity::class.java).use {
            rule.waitUntilAtLeastOneExists(hasContentDescription("IMG_", substring = true), 10_000)
            val tiles = rule.onAllNodes(hasContentDescription("IMG_", substring = true))
            tiles[0].performTouchInput { longClick() }
            wait("Vybrána 1")
            for (n in 1..11) if (!library[n].video && rule.onAllNodesWithText("Vybrány 4").fetchSemanticsNodes().isEmpty()) tiles[n].performClick()
            wait("Vybrány 4")
            rule.onNode(hasContentDescription("Další")).performClick()
            wait("Vytvořit koláž")
            tap("Vytvořit koláž")
            wait("Klepnutím na dvě fotky")
            shot("x-kolaz")
            rule.onNode(hasContentDescription("Fotka 1")).performClick()
            wait("Teď klepni na druhou")
            rule.onNode(hasContentDescription("Fotka 3")).performClick()
            tap("Na výšku")
            rule.onNode(hasContentDescription("Rozložení 2")).performClick()
            tap("Černý rámeček")
            shot("xa-kolaz")
            tap("Uložit do telefonu")
            shot("xc-ulozeno", 100)
            rule.waitUntil(20_000) { rule.mainClock.advanceTimeBy(20); media.made.singleOrNull()?.first?.getAsInteger("is_pending") == 0 }
            wait("Koláž je v galerii telefonu")
        }
        val (values, file) = media.made.single()
        assertEquals("Pictures/Domácí fotky", values.getAsString("relative_path"))
        val picture = BitmapFactory.decodeFile(file.path)
        assertEquals(2048 to 2560, picture.width to picture.height)
        assertEquals(Color.BLACK, picture.getPixel(3, 3))
        File(System.getProperty("shots")!!).resolve("xb-kolaz.jpg").writeBytes(file.readBytes())
    }
}

class MemoriesTest : Screens() {
    @Test
    fun `memories go day by day`() {
        val yesterday = LocalDate.now().minusDays(1)
        for (n in 0 until 24) server.call("""["photo", [${5000 + n}, "${yesterday.minusYears(1L + n / 7)} 1${n % 10}:00:00"], {}]""")
        start()
        ActivityScenario.launch(MainActivity::class.java).use {
            wait("Alba")
            tap("Alba")
            wait("Vzpomínky")
            tap("Vzpomínky")
            wait("Fotky z těchto dní")
            rule.onNode(hasContentDescription("Den zpět")).performClick()
            rule.waitUntilAtLeastOneExists(hasContentDescription("Dnes"), 10_000)
            rule.waitUntilAtLeastOneExists(hasContentDescription("p50", substring = true), 10_000)
            shot("t-vzpominky", 60)
        }
    }
}

class EditingTest : Screens() {
    private val library get() = app.home.link.value!!.catalog.items(Shelf.Library)
    private fun rotation(id: Long) = server.call("""["rotation", [$id], {}]""").toInt()
    /** The made-up phone has no memory until it is given some. */
    @Before
    fun memory() = shadowOf(app.getSystemService(ActivityManager::class.java))
        .setMemoryInfo(ActivityManager.MemoryInfo().apply { availMem = 1L shl 32 })

    /** The queue of changes waits by the clock of the phone, not by the one of the screen. */
    private fun pass() {
        shadowOf(Looper.getMainLooper()).idleFor(Duration.ofMillis(100))
        rule.mainClock.advanceTimeBy(100)
    }

    private fun more() = rule.onNode(hasContentDescription("Další")).performClick()

    @Test
    fun `photos are turned and get another date`() {
        start()
        val one = library.first { it.mine && !it.video }
        ActivityScenario.launch(MainActivity::class.java).use {
            rule.waitUntilAtLeastOneExists(hasContentDescription(one.name), 10_000)
            rule.onNode(hasContentDescription(one.name)).performClick()
            rule.waitUntilAtLeastOneExists(hasContentDescription("Otočit doprava"), 10_000)
            shot("ea-pred", 40)
            rule.onNode(hasContentDescription("Otočit doprava")).performClick()
            rule.onNode(hasContentDescription("Otočit doprava")).performClick()
            rule.onNode(hasContentDescription("Otočit doprava")).performClick()
            shot("eb-otocena", 5)
            rule.waitUntil(40_000) { pass(); rotation(one.id) == 270 }
            wait("Otočení je uložené")
            more()
            wait("Změnit datum")
            window("ec-nabidka")
            tap("Změnit datum")
            wait("1 fotka je otočená nebo upravená")
            window("ec-drzi-datum")
            tap("Hotovo")
            rule.onNode(hasContentDescription("Zpět")).performClick()

            val (other, two) = library.filter { it.mine && !it.video && it.id != one.id }.take(3).let { it[2] to it.take(2) }
            rule.waitUntilAtLeastOneExists(hasContentDescription(other.name), 10_000)
            rule.onNode(hasContentDescription(other.name)).performClick()
            rule.waitUntilAtLeastOneExists(hasContentDescription("Otočit doprava"), 10_000)
            more()
            wait("Změnit datum")
            tap("Změnit datum")
            wait("Den")
            window("ed-datum")
            tap("Den")
            wait("Hotovo")
            window("ee-den")
            tap("Hotovo")
            tap("Čas")
            window("ef-cas")
            tap("Hotovo")
            tap("Uložit")
            wait("Datum je uložené")
            rule.onNode(hasContentDescription("Zpět")).performClick()

            rule.waitUntilAtLeastOneExists(hasContentDescription(two[0].name), 10_000)
            rule.onNode(hasContentDescription(two[0].name)).performTouchInput { longClick() }
            rule.onNode(hasContentDescription(two[1].name)).performClick()
            wait("Vybrány 2")
            more()
            wait("Změnit datum")
            tap("Změnit datum")
            wait("Den")
            window("eg-vic-dat")
            tap("Zrušit")
            more()
            wait("Otočit doleva")
            tap("Otočit doleva")
            wait("Otočit 2 fotky?")
            window("eh-vic-otoceni")
            tap("Otočit doleva")
            wait("Ukládají se změny")
            shot("ei-postup", 5)
            rule.waitUntil(60_000) { pass(); two.all { rotation(it.id) == 270 } }
        }
    }

    @Test
    fun `picture is turned as it was held`() {
        val b = Bitmap.createBitmap(40, 20, Bitmap.Config.ARGB_8888)
        Canvas(b).drawColor(Color.BLUE)
        Canvas(b).drawRect(0f, 0f, 10f, 10f, Paint().apply { color = Color.RED })    // upper left
        val jpeg = ByteArrayOutputStream().also { b.compress(Bitmap.CompressFormat.JPEG, 100, it) }.toByteArray()
        fun red(t: Turned, x: Int, y: Int) =
            BitmapFactory.decodeByteArray(t.jpeg, 0, t.jpeg.size).getPixel(x, y).let { Color.red(it) > 200 }
        val right = turnJpeg(app, jpeg, 90)!!
        assertEquals(40 to 20, right.width to right.height)
        assertTrue(red(right, 17, 2) && !red(right, 2, 2))
        // the same with a note that it has to be shown turned right
        val file = File.createTempFile("held", ".jpg").apply { writeBytes(jpeg) }
        ExifInterface(file).apply { setAttribute(ExifInterface.TAG_ORIENTATION, "6"); saveAttributes() }
        val held = turnJpeg(app, file.readBytes(), 90)!!
        assertEquals(20 to 40, held.width to held.height)
        assertTrue(red(held, 37, 17) && !red(held, 2, 2))
    }
}

class PeopleTest : Screens() {
    @Test
    fun `two people are put together`() {
        start()
        ActivityScenario.launch(MainActivity::class.java).use {
            wait("Lidé")
            tap("Lidé")
            wait("Alena")
            tap("Alena")
            rule.waitUntilAtLeastOneExists(hasContentDescription("IMG_", substring = true), 10_000)
            rule.onNode(hasContentDescription("Další")).performClick()
            wait("Sloučit s…")      // a text field in a dialog never comes to rest in Robolectric, so names are tested without the screen
            tap("Sloučit s…")
            wait("Kdo je stejný člověk")
            rule.onAllNodesWithText("Bořek").onLast().performClick()
            wait("Jsou Bořek a Alena jeden člověk?")
            window("ej-slouceni")
            tap("Sloučit")
            rule.waitUntil(10_000) { app.home.link.value!!.catalog.people().none { it.name == "Bořek" } }
            wait("Lidé jsou sloučení")
        }
    }
}

class CleanupTest : Screens() {
    @Test
    fun `similar photos are compared and the worse ones go to the trash`() {
        fun add(id: Int, second: Int, like: Int, moved: Int, size: Int, name: String = "IMG_$id.jpg", video: Boolean = false) {
            server.call("""["alike", [$id, $like, $moved], {}]""")
            server.call("""["photo", [$id], {"taken": "2025-07-12 18:30:%02d", "taken_at": ${1752345000 + second}, "width": 4000, "height": 3000,
                "filesize": $size, "filename": "$name", "type": ${if (video) 2 else 1}, "duration": 75}]""".format(second).replace("\n", " "))
        }
        repeat(3) { add(701 + it, it, 25, it, 4_100_000 - it * 200_000) }
        repeat(4) { add(711 + it, 20 + it * 2, 30, it * 6, 5_200_000 + it * 90_000) }
        repeat(2) { add(721 + it, 50, 40 + it, 0, 900_000, "Screenshot_$it.jpg") }
        repeat(2) { add(731 + it, 55, 45 + it, 0, 310_000_000 * (it + 1), "VID_$it.mp4", true) }
        server.call("""["alike", [741, 45, 0], {}]""")
        server.call("""["photo", [741, "2024-03-01 08:00:00"], {"type": 2, "duration": 75.1, "width": 800, "height": 600, "filesize": 9000000, "filename": "VID_2.mp4"}]""")
        fun choose(filter: String, text: String) {
            rule.onNode(hasContentDescription(filter)).performClick()
            rule.waitUntilAtLeastOneExists(hasText(text) and !isSelectable() and hasClickAction(), 10_000)
            rule.onNode(hasText(text) and !isSelectable() and hasClickAction()).performClick()
        }
        fun tab(text: String) = choose("Co hledat", text)
        start()
        ActivityScenario.launch(MainActivity::class.java).use {
            wait("Alba")
            tap("Alba")
            wait("Úklid")
            tap("Úklid")
            wait("Porovnat fotky a videa")
            shot("ua-uklid", 10)
            tap("Porovnat fotky a videa")
            rule.waitUntil(30_000) { app.home.link.value!!.cleanup.suggestions(null).run { compared == comparable } }
            wait("12. 7. 2025")
            tap("Vybrat horší všude")
            wait("Přesunout do koše")
            shot("ub-stejne")
            tab("Série")
            wait("nechat")
            shot("uc-serie")
            tab("Snímky obrazovky")
            rule.waitUntilAtLeastOneExists(hasContentDescription("Screenshot_0.jpg"), 10_000)
            tab("Velká videa")
            rule.waitUntilAtLeastOneExists(hasContentDescription("VID_1.mp4"), 10_000)
            shot("ud-videa")
            choose("Rok", "2025")
            choose("Měsíc", "Červenec")
            choose("Zařízení", "Neznámé zařízení")
            rule.waitUntilAtLeastOneExists(hasContentDescription("VID_1.mp4"), 10_000)
            rule.onNode(hasContentDescription("Zařízení")).performClick()
            window("ue-zarizeni")
            rule.onNode(hasText("Všechna zařízení") and !isSelectable()).performClick()
            tab("Malůvky, WhatsApp, bez lidí")
            wait("Z WhatsAppu")     // Studio is not connected, so nothing that only it knows is offered
            wait("Nic takového tu není")
            choose("Co to je", "Cokoli")
            wait("Vyber nahoře")
            choose("Kdo na tom je", "Žádný nalezený obličej")
            rule.waitUntilAtLeastOneExists(hasContentDescription("IMG_701.jpg"), 10_000)
            assertEquals(0, rule.onAllNodesWithContentDescription("VID_1.mp4").fetchSemanticsNodes().size)
            shot("uf-bez-lidi")
            choose("Rok", "Všechny roky")
            tab("Stejné")
            choose("Fotky, nebo videa", "Jen videa")
            rule.waitUntilAtLeastOneExists(hasContentDescription("VID_2.mp4"), 10_000)
            wait("z různé doby")
            rule.waitUntil(10_000) { rule.onAllNodesWithContentDescription("IMG_701.jpg").fetchSemanticsNodes().isEmpty() }
            shot("uh-stejna-videa")
            tap("Vybrat horší všude")       // takes only what is surely the same
            wait("Přesunout do koše")
            rule.onNode(hasContentDescription("Vybrat VID_2.mp4")).assertIsNotSelected()
            choose("Fotky, nebo videa", "Fotky i videa")
            wait("Vybrat horší všude")
            tap("Vybrat horší všude")
            rule.onNode(hasContentDescription("Vybrat IMG_701.jpg")).performClick()
            val button = hasText("Přesunout do koše", substring = true)
            rule.waitUntilAtLeastOneExists(button, 10_000)
            rule.onNode(button).performClick()
            wait("skupin nezůstane nic")
            window("ue-varovani")
            tap("Zrušit")
            rule.onNode(hasContentDescription("Vybrat IMG_701.jpg")).performClick()
            rule.waitForIdle()
            rule.onNode(button).performClick()
            wait("do koše?")
            window("ug-kos"); tap("Přesunout do koše")
            fun left() = app.home.link.value!!.catalog.items(Shelf.Library).map { it.id }.filter { it in 701L..703L }
            rule.waitUntil(10_000) { left().size < 3 }
            assertEquals(listOf(703L, 701L), left())     // the third one is only in a series
        }
    }
}

class MotionTest : Screens() {
    private fun box(kind: String, body: ByteArray) = ByteBuffer.allocate(8).putInt(body.size + 8).put(kind.toByteArray()).array() + body

    /** A photo with a video at its end, as Google writes it. */
    private fun moving(video: ByteArray): ByteArray {
        val xmp = "http://ns.adobe.com/xap/1.0/\u0000<x GCamera:MicroVideo=\"1\" GCamera:MicroVideoOffset=\"${video.size}\">".toByteArray()
        return byteArrayOf(-1, -40, -1, -31, 0, (xmp.size + 2).toByte()) + xmp + ByteArray(40) + video
    }

    @Test
    fun `motion photos are marked, played and not lost in the clean-up`() {
        val video = box("ftyp", "mp42isommp42".toByteArray()) + box("mdat", ByteArray(600_000) { it.toByte() })
        val media = FakeMedia.install(FakeMedia.Entry(1, "PXL_1.jpg", ByteArray(500) { it.toByte() }))
        fun add(id: Int, second: Int, raw: ByteArray, width: Int) {
            server.call("""["alike", [$id, 25, 0], {}]""")
            server.call("""["hold_file", [$id, "${raw.joinToString("") { "%02x".format(it) }}"], {}]""")
            server.call("""["photo", [$id], {"taken": "2026-12-20 18:30:%02d", "taken_at": ${1797791400 + second}, "width": $width, "height": 3000, "camera_id": 77,
                "filesize": ${raw.size}, "filename": "IMG_$id.jpg"}]""".format(second).replace("\n", " "))
        }
        server.call("""["add", ["Camera", [{"id": 77, "display_name": "Samsung Galaxy S25 Ultra"}]], {}]""")
        add(701, 1, ByteArray(600_000) + byteArrayOf(-1, -39), 4080)
        add(702, 2, moving(video), 4000)
        start()
        app.home.decided = true
        app.home.backUp()
        val newest = app.home.link.value!!.library.items(Shelf.Library)[0].shot!!
        media.entries += FakeMedia.Entry(5, "PXL_5.jpg", moving(video), taken = Dates.fromWall(newest) + 60)
        val link = app.home.link.value!!
        ActivityScenario.launch(MainActivity::class.java).use {
            fun play() = hasText("Přehrát pohyb")
            // the one in the phone is known at once
            rule.waitUntilAtLeastOneExists(hasContentDescription("PXL_5.jpg, Nezálohováno"), 10_000)
            rule.onNode(hasContentDescription("PXL_5.jpg, Nezálohováno")).performClick()
            rule.waitUntilAtLeastOneExists(play(), 10_000)
            shot("zi-pohyb-telefon", 20)
            rule.onNode(hasContentDescription("Zpět")).performClick()

            wait("Alba")
            tap("Alba")
            wait("Úklid")
            tap("Úklid")
            wait("Porovnat fotky a videa")
            tap("Porovnat fotky a videa")
            rule.waitUntil(30_000) { link.cleanup.suggestions(null).run { compared == comparable } }
            val worse = hasContentDescription("Vybrat IMG_702.jpg")
            rule.waitUntilAtLeastOneExists(worse, 10_000)
            rule.onNode(worse).performClick()
            rule.waitUntilAtLeastOneExists(hasText("Přesunout do koše", substring = true), 10_000)
            assertEquals(true, link.motions.unknown(702))
            rule.onNode(hasText("Přesunout do koše", substring = true)).performClick()
            wait("1 je pohyblivá")
            rule.waitUntil(10_000) { rule.onAllNodes(hasText("Zjišťuje se", substring = true)).fetchSemanticsNodes().isEmpty() }
            window("zj-pohyb-uklid")
            tap("Nechat pohyblivé")
            rule.waitUntil(10_000) { rule.onAllNodes(hasText("do koše?", substring = true)).fetchSemanticsNodes().isEmpty() }
            assertEquals(702L, link.cleanup.suggestions(null).copies.first { g -> g.items.any { it.id == 701L } }.items[0].id)       // now it is the one to keep
            shot("zk-pohyb-kopie", 40)
            rule.onNode(hasContentDescription("Zpět")).performClick()

            tap("Fotky")
            rule.onNode(hasScrollToIndexAction()).performScrollToNode(hasContentDescription("IMG_702.jpg, Pohyblivá fotka"))
            shot("zl-pohyb-mrizka", 60)
            rule.onNode(hasContentDescription("IMG_702.jpg, Pohyblivá fotka")).performClick()
            rule.waitUntilAtLeastOneExists(play(), 10_000)
            shot("zm-pohyb", 60)
            rule.onNode(play()).performClick()
            rule.waitUntil(20_000) { motionFolder(app).listFiles().orEmpty().any { it.name.startsWith("702.") && it.extension == "mp4" } }
            assertArrayEquals(video, motionFolder(app).listFiles()!!.single { it.name.startsWith("702.") }.readBytes())
        }
    }
}

class FacesTest : Screens() {
    @Test
    fun `suggested faces are confirmed and refused`() {
        server.call("""["person", [90, "Vendula"], {}]""")
        server.call("""["face", [900, [502], 90, 1], {}]""")
        // far from the middle, in photos lying and standing, one of them small and one in a photo turned to the right after the face was found
        val places = listOf("300, 500, 1500, 2600", "8000, 6500, 1700, 2000", "7500, 200, 500, 700", "400, 7000, 2000, 2300", "1000, 500, 1500, 1400")
        places.forEachIndexed { n, place ->
            val photo = if (n == 4) 415 else 511 + n * 3
            server.call("""["face", [${901 + n}, [$photo], 90, 0], {}]""")
            server.call("""["place", [${901 + n}, $place], {}]""")
            server.call("""["mark", [$photo, ${if (n == 4) "8100, 1000, 1400, 1500" else place}], {}]""")
        }
        server.call("""["turned", [415, 90], {}]""")
        start()
        fun guessed() = app.home.link.value!!.catalog.people().first { it.id == 90L }.run { count to guessed }
        ActivityScenario.launch(MainActivity::class.java).use {
            wait("Lidé")
            tap("Lidé")
            wait("Vendula")
            tap("Vendula")
            rule.waitUntilAtLeastOneExists(hasContentDescription("IMG_", substring = true), 10_000)
            rule.onNode(hasContentDescription("Další")).performClick()
            wait("Navržené obličeje (5)")
            tap("Navržené obličeje (5)")
            wait("Je to Vendula?")
            val faces = hasContentDescription("1 položka")
            rule.waitUntil(10_000) { rule.onAllNodes(faces).fetchSemanticsNodes().size == 5 }
            shot("uf-obliceje")
            val screen = rule.onAllNodes(isRoot()).onLast().captureToImage().asAndroidBitmap()
            rule.onAllNodes(faces).fetchSemanticsNodes().forEachIndexed { n, tile ->
                // the face is around the middle of its tile, or at least in it when it is at the edge of the photo
                val b = tile.boundsInRoot
                val pixels = (1..19).flatMap { i -> (1..19).map { j -> i to j } }
                    .filter { (i, j) -> screen.getPixel((b.left + b.width * i / 20).toInt(), (b.top + b.height * j / 20).toInt()).let { AndroidColor.red(it) > 200 && AndroidColor.green(it) < 110 && AndroidColor.blue(it) > 200 } }
                assertTrue("face $n: ${pixels.size}", pixels.size > 60)
            }
            rule.onAllNodes(faces)[2].performTouchInput { longClick() }
            rule.waitUntilAtLeastOneExists(hasContentDescription("Podrobnosti"), 10_000)
            rule.onNode(hasContentDescription("Zpět")).performClick()
            rule.waitUntil(10_000) { rule.onAllNodes(faces).fetchSemanticsNodes().size == 5 }
            rule.onAllNodes(faces)[0].performClick()
            rule.onAllNodes(faces)[1].performClick()
            it.onActivity { a -> ViewModelProvider(a)[Model::class.java].naming.patience = 500 }
            wait("Ano, je")
            tap("Ano, je")
            rule.waitUntil(10_000) { guessed() == 3L to 3 }
            rule.waitUntil(10_000) { rule.onAllNodes(faces).fetchSemanticsNodes().size == 3 }
            rule.onAllNodes(faces)[0].performClick()
            wait("Ne, není")
            tap("Ne, není")
            rule.waitUntil(10_000) { guessed() == 3L to 2 }
        }
    }
}

class NamingTest : Screens() {
    @Test
    fun `everything about faces starts among the people`() {
        // groups, single faces and a refused one
        listOf(80 to 12, 81 to 9, 82 to 6).forEach { (group, n) ->
            server.call("""["person", [$group, ""], {}]""")
            repeat(3) { k -> server.call("""["face", [${group * 100 + k}, ${(0 until n).map { 420 + it * 3 + k }}, $group, 0], {}]""") }
        }
        repeat(4) { server.call("""["face", [${9000 + it}, [${450 + it * 5}], 0, ${if (it == 3) 100 else 0}], {}]""") }
        start()
        val catalog by lazy { app.home.link.value!!.catalog }
        fun loose() = catalog.faceWork().loose.values.toList()
        val tile = hasContentDescription("polož", substring = true)
        fun name(who: String) { wait("Je to $who?"); tap("Uložit") }
        ActivityScenario.launch(MainActivity::class.java).use {
            wait("Lidé")
            tap("Lidé")
            wait("podobných obličejů bez jména")
            shot("ug-lide", 60)
            val before = catalog.groups()
            val alena = catalog.people().first { it.name == "Alena" }
            tap("Kdo je to?")
            wait("dal podobné obličeje k sobě")
            shot("uh-kdo-je-to", 60)
            rule.onAllNodesWithText("Kdo je to?")[1].performClick()
            wait("které sem nepatří")
            rule.waitUntil(10_000) { rule.onAllNodes(tile).fetchSemanticsNodes().size == catalog.guesses(before[0].id).size }
            val faces = catalog.guesses(before[0].id).map { it.id }
            rule.onAllNodes(tile)[1].performClick()
            shot("ui-skupina", 60)
            tap("Pojmenovat…")
            wait("Jméno známého nebo nového")
            window("uj-jmeno")
            // nothing is saved before it is confirmed, and then it can be taken back
            tap("Alena")
            wait("Je to Alena?")
            window("uja-potvrdit")
            rule.onAllNodesWithText("Zpět").onLast().performClick()
            rule.waitUntilDoesNotExist(hasText("Je to Alena?"), 10_000)
            tap("Alena")
            name("Alena")
            wait("Alena: 2 obličeje")
            shot("ujb-vratit", 60)
            tap("Vrátit")
            wait("které sem nepatří")
            rule.waitUntil(10_000) { rule.onAllNodes(tile).fetchSemanticsNodes().size == faces.size }
            assertEquals(before.size, catalog.groups().size)
            rule.onAllNodes(tile)[1].performClick()
            it.onActivity { a -> ViewModelProvider(a)[Model::class.java].naming.patience = 500 }
            tap("Pojmenovat…")
            wait("Jméno známého nebo nového")
            tap("Alena")
            name("Alena")
            rule.waitUntil(20_000) { catalog.groups().size == before.size - 1 }
            assertTrue(catalog.people().first { it.name == "Alena" }.count > alena.count)
            assertEquals(listOf(faces[1]), catalog.loose(Loose.REFUSED).map { it.id } - 9003L)

            // the next group comes by itself
            rule.waitUntilAtLeastOneExists(hasText("Neznám") and isEnabled(), 10_000)
            tap("Neznám")
            rule.waitUntil(10_000) { catalog.groups(unknown = true).map { it.id } == listOf(before[1].id) }
            rule.waitUntilAtLeastOneExists(hasContentDescription("Zpět"), 10_000)
            rule.onNode(hasContentDescription("Zpět")).performClick()
            wait("Neznámí (1)")
            tap("Neznámí (1)")
            wait("u kterých padlo")
            rule.onAllNodesWithText("Kdo je to?")[1].performClick()
            rule.waitUntilAtLeastOneExists(hasText("Znovu nabízet") and isEnabled(), 10_000)
            tap("Znovu nabízet")
            rule.waitUntil(10_000) { catalog.groups(unknown = true).isEmpty() }
            rule.waitUntilAtLeastOneExists(hasText("Na jméno nikdo nečeká"), 10_000)
            rule.onNode(hasContentDescription("Zpět")).performClick()

            // more faces for somebody who is known already
            wait("Alena")
            tap("Alena")
            wait("Přidat další obličeje")
            shot("uk-osoba", 60)
            tap("Přidat další obličeje")
            wait("nedokázal zařadit")
            val (free, refused) = loose()
            rule.waitUntil(10_000) { rule.onAllNodes(tile).fetchSemanticsNodes().size == free }
            rule.onAllNodes(tile)[0].performClick()
            rule.onAllNodes(tile)[1].performClick()
            shot("ul-dalsi-obliceje", 60)
            tap("Ano, je to Alena")
            rule.waitUntil(20_000) { loose()[0] == free - 2 }
            tap("Zamítnuté ($refused)")
            wait("že k navržené osobě nepatří")
            rule.waitUntil(10_000) { rule.onAllNodes(tile).fetchSemanticsNodes().size == refused }
            // one of them is in more photos, and in some of those it is somebody else
            fun danny() = catalog.items(Shelf.OfPerson(alena.id)).map { it.id }.toSet()
            val mixed = catalog.loose(Loose.REFUSED).first { it.count > 1 }
            val had = danny()
            val there = catalog.places(listOf(mixed.id)).map { it.sample.id }
            rule.onAllNodes(tile)[0].performClick()
            wait("Prohlédnout všechny obličeje (${mixed.count})")
            shot("um-vybrany", 60)
            tap("Prohlédnout všechny obličeje (${mixed.count})")
            wait("Vybráno ${mixed.count} z ${mixed.count}")
            rule.onAllNodes(tile)[0].performClick()
            rule.onAllNodes(tile)[1].performClick()
            wait("Vybráno ${mixed.count - 2} z ${mixed.count}")
            shot("un-vsechny-obliceje", 60)
            tap("Ano, je to Alena")
            rule.waitUntil(20_000) { loose()[1] == refused - 1 && danny() == had + there.drop(2) }
            wait("že k navržené osobě nepatří")
            rule.waitUntil(10_000) { rule.onAllNodes(tile).fetchSemanticsNodes().size == refused - 1 }
            rule.onAllNodes(tile)[0].performClick()
            tap("Neznám")
            rule.waitUntil(10_000) { loose() == listOf(free - 2, refused - 2, 1, 0) }

            // no name at all: the whole choice is thrown away right where the name is asked for
            tap("Nezařazené (${free - 2})")
            wait("nedokázal zařadit")
            rule.waitUntil(10_000) { rule.onAllNodes(tile).fetchSemanticsNodes().size == free - 2 }
            fun ask() { rule.onAllNodes(tile)[0].performClick(); wait("Je to někdo jiný"); tap("Je to někdo jiný"); wait("Jméno známého nebo nového") }
            ask()
            window("uo-zahodit")
            tap("Zahodit")
            rule.waitUntil(10_000) { loose() == listOf(free - 3, refused - 2, 1, 1) }
            wait("Zahozené (1)")
            tap("Zahozené (1)")
            wait("Zahozené obličeje.")
            rule.waitUntil(10_000) { rule.onAllNodes(tile).fetchSemanticsNodes().size == 1 }
            shot("up-zahozene", 60)
            ask()
            tap("Neznámý")
            rule.waitUntil(10_000) { loose() == listOf(free - 3, refused - 2, 2, 0) }

            // faces left out while looking at all of them are asked about after the name
            val two = catalog.loose(Loose.UNKNOWN).map { it.id }
            app.home.link.value!!.catalog.hidden.put(two, false)
            app.home.changed()
            val (more, single) = two
            val spots = catalog.places(two)
            it.onActivity { a -> androidx.lifecycle.ViewModelProvider(a)[Model::class.java].pages += Page.Look(two, null, "") }
            wait("Vybráno ${spots.size} z ${spots.size}")
            val out = spots.indices.filter { n -> spots[n].id == single }
            out.forEach { n -> rule.onAllNodes(tile)[n].performClick() }
            wait("Vybráno ${spots.size - out.size} z")
            tap("Pojmenovat…")
            wait("Jméno známého nebo nového")
            tap("Alena")
            name("Alena")
            wait("Co s 1 vynechaným obličejem?")
            window("uq-vynechane")
            tap("Zahodit")
            rule.waitUntil(20_000) { catalog.loose(Loose.THROWN).map { f -> f.id } == listOf(single) && (catalog.loose(Loose.FREE) + catalog.loose(Loose.REFUSED)).none { f -> f.id == more } }
        }
    }
}

class SuggestedTest : Screens() {
    @Test
    fun `faces are by years, Studio suggests who it is and leaving the app saves the name`() = FakeStudio().use { studio ->
        // one child in 2016 to 2018, and somebody else in one photo
        val years = listOf(2016, 2016, 2017, 2018, 2018, 2018)
        years.forEachIndexed { n, y -> server.call("""["photo", [${760 + n}], {"taken": "$y-07-1$n 18:30:00", "width": 1920, "height": 1080, "filename": "IMG_${760 + n}.jpg"}]""") }
        server.call("""["person", [90, "Vendula"], {}]""")
        server.call("""["person", [91, ""], {}]""")
        server.call("""["photo", [770], {"taken": "2017-03-01 10:00:00", "width": 1920, "height": 1080, "filename": "IMG_770.jpg"}]""")
        server.call("""["photo", [771], {"taken": "2025-03-01 10:00:00", "width": 1920, "height": 1080, "filename": "IMG_771.jpg"}]""")
        server.call("""["face", [900, [770, 771], 90, 1], {}]""")
        years.indices.forEach { n -> server.call("""["face", [${910 + n}, [${760 + n}], 91, 0], {}]""") }
        start()
        val (computer, code) = fromStudioCode(studio.call("code"))!!
        app.home.setStudio(Studio.join(computer, code, "Pixel", "serial"))
        studio.call("""{"who": [{"ready": true, "busy": true, "people": []}, {"ready": true, "busy": false, "people": [{"person": 90, "level": "likely"}], "odd": [[915, 765, 0]]}]}""")
        val catalog = app.home.link.value!!.catalog
        assertEquals(listOf(770L, 771L), listOf("2017-07-10", "2026-01-01").map { catalog.near(90, java.time.LocalDate.parse(it).toEpochDay() * 86_400)!!.sample.id })
        ActivityScenario.launch(MainActivity::class.java).use {
            it.onActivity { a -> ViewModelProvider(a)[Model::class.java].pages += Page.Group(91, false) }
            wait("2018, před")
            wait("2016, před")
            wait("na 1 fotce někdo jiný")
            shot("wa-roky", 40)
            tap("Prohlédnout všechny obličeje")
            wait("Vybráno 6 z 6")
            wait("Odškrtnout je")
            tap("Odškrtnout je")
            wait("Vybráno 5 z 6")
            shot("wb-odskrtnuto", 40)
            tap("Pojmenovat…")
            wait("Podle Studia by to mohl být")
            wait("nejspíš · 2017")
            window("wc-navrh")
            rule.onNode(hasText("nejspíš", substring = true) and hasClickAction()).performClick()
            wait("roky 2016 až 2018")
            window("wd-potvrdit")
            tap("Uložit")
            wait("Vendula: 5 obličejů")
            assertEquals(6, catalog.guesses(91).size)       // nothing is saved yet
            wait("Co s 1 vynechaným obličejem?")
            tap("Nabízet dál")
            it.moveToState(androidx.lifecycle.Lifecycle.State.CREATED)
            rule.waitUntil(20_000) { catalog.items(Shelf.OfPerson(90)).size == 7 }
            assertEquals(listOf(915L), catalog.guesses(91).map { f -> f.id })
        }
    }
}

class WhoTest : Screens() {
    @Test
    fun `names are on faces and can be changed there`() {
        server.call("""["photo", [750], {"taken": "2025-07-12 18:30:00", "taken_at": 1752345000, "width": 96, "height": 128, "filename": "IMG_750.jpg"}]""")
        server.call("""["alike", [750, 31, 0], {}]""")
        server.call("""["person", [90, "Vendula"], {}]""")
        listOf(listOf(900, 90, 1, 1500, 3000, 1300, 2400), listOf(901, 90, 0, 4300, 2500, 1300, 2400), listOf(902, 0, 0, 7000, 3500, 1400, 2600)).forEach { f ->
            server.call("""["face", [${f[0]}, [750], ${f[1]}, ${f[2]}], {}]""")
            server.call("""["place", [${f[0]}, ${f.drop(3).joinToString()}], {}]""")
        }
        start()
        fun names() = app.home.link.value!!.faces.of(750)!!.faces.map { it.name to it.sure }
        fun who() = rule.onNode(hasContentDescription("Kdo je na fotce")).performClick()
        ActivityScenario.launch(MainActivity::class.java).use {
            wait("Lidé")
            tap("Lidé")
            wait("Vendula")
            tap("Vendula")
            rule.waitUntilAtLeastOneExists(hasContentDescription("IMG_", substring = true), 10_000)
            photo().performClick()
            rule.waitUntilAtLeastOneExists(hasContentDescription("Kdo je na fotce"), 10_000)
            rule.onAllNodesWithText("Kdo je to?").assertCountEquals(0)
            who()
            wait("Vendula?")
            wait("Kdo je to?")
            shot("va-kdo-je-kdo", 60)
            tap("Vendula?")
            wait("jistý si není")
            window("vb-odhad")
            tap("Není to Vendula")
            rule.waitUntil(10_000) { names() == listOf("Vendula" to true, null to false, null to false) }
            rule.waitUntil(10_000) { rule.onAllNodesWithText("Kdo je to?").fetchSemanticsNodes().size == 2 }
            tap("Vendula")
            wait("Ukázat další fotky")
            window("vc-jmeno")
            tap("Není to Vendula")
            wait("Jméno zmizí jen z téhle fotky")
            tap("Odebrat")
            rule.waitUntil(10_000) { names() == listOf(null to false, null to false) }
            // somebody whose face the device did not find
            fun shown() = app.home.link.value!!.catalog.marked(750).map { it.second }
            rule.onNode(hasContentDescription("Další")).performClick()
            wait("Na fotce je i…")
            tap("Na fotce je i…")
            wait("obličej Monument nenašel")
            wait("Alena")
            window("vd-kdo-jeste")
            tap("Alena")
            rule.waitUntil(10_000) { shown() == listOf("Alena") }
            rule.onNode(hasContentDescription("Podrobnosti")).performClick()
            wait("Alena, přidáno ručně")
            window("ve-podrobnosti")
            rule.onNodeWithText("Odebrat").performScrollTo().performClick()
            rule.waitUntil(10_000) { shown().isEmpty() }
        }
    }
}

class MapTest : Screens() {
    @Test
    fun `photos are found on the map and the device says what it is`() {
        start()
        ActivityScenario.launch(MainActivity::class.java).use {
            wait("Alba")
            tap("Alba")
            wait("Mapa")
            tap("Mapa")
            wait("odsud")
            shot("u-mapa")
            rule.onNode(hasContentDescription("Ukázat vše")).performClick()
            rule.waitUntilAtLeastOneExists(hasContentDescription("Rovinj, ", substring = true), 10_000)
            shot("ub-cela-mapa", 60)
            rule.onNode(hasContentDescription("Rovinj, ", substring = true)).performClick()
            shot("v-mapa-zblizka", 100)
            rule.onNode(hasText("odsud", substring = true)).performClick()
            wait("Oblast na mapě")
            rule.waitUntilAtLeastOneExists(hasContentDescription("IMG_", substring = true), 10_000)
            shot("w-oblast", 60)
            photo().performClick()
            rule.waitUntilAtLeastOneExists(hasContentDescription("Podrobnosti"), 10_000)
            rule.onNode(hasContentDescription("Podrobnosti")).performClick()
            wait("Ukázat na mapě")
            window("x-podrobnosti")
            tap("Ukázat na mapě")
            wait("odsud")
            shot("y-jedna-na-mape", 100)
            repeat(4) { rule.onNode(hasContentDescription("Zpět")).performClick() }
            tap("Záloha")
            rule.onNode(hasScrollToIndexAction()).performScrollToNode(hasText("O zařízení"))
            tap("O zařízení")
            wait("3.3.5")
            shot("z-zarizeni", 30)
            tap("Restartovat")
            wait("Několik minut")
            window("z2-restart")
        }
    }
}

class ScreensTest : Screens() {
    @Test
    fun `from pairing to the first backup`() {
        ActivityScenario.launch(MainActivity::class.java).use {
            wait("Přístup k fotkám")
            shot("0-poprve", 20)
            tap("Připojit Monument")
            wait("Připojit zařízení")
            shot("1-pripojeni")
        }
        FakeMedia.install(*Array(3) { n -> FakeMedia.Entry(n + 1L, "PXL_$n.jpg", ByteArray(500) { (it * n).toByte() }) })
        allowPhotos()
        server.pair()
        app.home.refresh()
        ActivityScenario.launch(MainActivity::class.java).use {
            rule.waitUntilAtLeastOneExists(hasContentDescription("IMG_", substring = true), 10_000)
            shot("2-fotky")
            photo().performTouchInput { longClick() }
            wait("Vybrána 1")
            shot("3-vyber")
            rule.onNode(hasContentDescription("Zpět")).performClick()
            photo().performClick()
            rule.waitUntilAtLeastOneExists(hasContentDescription("Podrobnosti"), 10_000)
            shot("4-prohlizec")
            rule.onNode(hasContentDescription("Zpět")).performClick()
            tap("Alba")
            wait("Beskydy")
            shot("5-alba")
            tap("Lidé")
            wait("Alena")
            shot("6-lide")
            tap("Záloha")
            wait("Porovnat")
            tap("Porovnat")
            wait("Chybí: 3")
            shot("7-prvni-zaloha")
            app.home.decided = true
            app.home.backUp()
            wait("Všechno je zálohované")
            shot("8-zaloha")
        }
    }
}

class ChooseFoldersTest : Screens() {
    @Test
    fun `folders for the backup show what is inside and the trouble can be checked again`() = FakeStudio().use { studio ->
        val wa = "Android/media/com.whatsapp/WhatsApp/Media/WhatsApp Images/"
        FakeMedia.install(*Array(5) { n -> FakeMedia.Entry(n + 1L, "PXL_$n.jpg", ByteArray(500) { (it * n).toByte() }) },
            *Array(3) { n -> FakeMedia.Entry(n + 20L, "IMG-WA$n.jpg", ByteArray(500) { (it + n).toByte() }, wa) })
        start()
        app.home.decided = true
        val (computer, code) = fromStudioCode(studio.call("code"))!!
        app.home.setStudio(Studio.join(computer, code, "Pixel", "serial"))
        ActivityScenario.launch(MainActivity::class.java).use {
            wait("Záloha")
            tap("Záloha")
            rule.onNode(hasScrollToIndexAction()).performScrollToNode(hasText("Složky"))
            rule.onAllNodesWithText("Změnit")[0].performClick()
            wait("WhatsApp Images")
            shot("zz-vyber-slozek", 40)
            rule.onNode(hasContentDescription("WhatsApp Images")).performClick()
            assertEquals(setOf(Phone.CAMERA, wa), app.home.folders)
            rule.onNode(hasText("WhatsApp Images")).performClick()
            rule.waitUntilAtLeastOneExists(hasContentDescription("IMG-WA1.jpg", substring = true), 10_000)
            rule.onNode(hasContentDescription("Zpět")).performClick()
            wait("WhatsApp Images")
            rule.onNode(hasContentDescription("Zpět")).performClick()
            studio.call("""{"monument": {"state": "down", "kind": "silent", "since": 1}}""")
            app.home.askStudio()
            rule.onNode(hasScrollToIndexAction()).performScrollToIndex(0)
            wait("Naposledy ověřeno v")
            shot("zz-overeno", 20)
            studio.call("""{"monument": {"state": "ok"}}""")
            tap("Zkontrolovat teď")
            rule.waitUntil(15_000) { app.home.watched.value == null }
        }
    }
}

class RouteTest : Screens() {
    @Test
    fun `the way through the computer is chosen in the settings of the backup`() = FakeStudio().use { studio ->
        FakeMedia.install(FakeMedia.Entry(1, "PXL_1.jpg", ByteArray(500) { it.toByte() }))
        start()
        app.home.decided = true
        ActivityScenario.launch(MainActivity::class.java).use {
            fun show(text: String) = rule.onNode(hasScrollToIndexAction()).performScrollToNode(hasText(text))
            wait("Záloha")
            tap("Záloha")
            show("Jak soubory posílat")
            tap("Přes počítač")
            assertEquals(false, app.home.viaComputer)       // there is no computer
            val (computer, code) = fromStudioCode(studio.call("code"))!!
            app.home.setStudio(Studio.join(computer, code, "Pixel", "serial"))
            studio.call("""{"share": false}""")
            wait("Fotky i videa jdou do Studia")
            tap("Přes počítač")
            rule.waitUntil(10_000) { app.home.viaComputer }
            shot("zz-cesta", 20)
            app.home.backUp()
            rule.onNode(hasScrollToIndexAction()).performScrollToIndex(0)
            wait("Soubory čekají na cestu přes počítač")
            shot("zz-cesta-ceka", 20)
            show("Jak soubory posílat")
            tap("Přímo do Monumentu")
            rule.waitUntil(10_000) { !app.home.viaComputer }
        }
    }
}

class OnlyHereTest : Screens() {
    @Test
    fun `photos that are only in the phone are among the others`() {
        val media = FakeMedia.install(FakeMedia.Entry(1, "PXL_1.jpg", ByteArray(500) { it.toByte() }))
        start()
        app.home.decided = true
        assertEquals(End.FINISHED, app.home.backUp())
        val newest = app.home.link.value!!.library.items(Shelf.Library)[0].shot!!
        fun photo(id: Long, name: String, video: Boolean = false) =
            FakeMedia.Entry(id, name, FakeMedia.Entry(id, name, ByteArray(0)).thumb, video = video, taken = Dates.fromWall(newest) + 60 * id)
        media.entries += listOf(photo(5, "PXL_5.jpg"), photo(6, "VID_6.mp4", video = true), photo(7, "PXL_7.jpg"))
        ActivityScenario.launch(MainActivity::class.java).use {
            fun phone(name: String) = hasContentDescription("$name, Nezálohováno")
            rule.waitUntilAtLeastOneExists(phone("PXL_7.jpg"), 10_000)
            rule.onNode(phone("VID_6.mp4")).assertExists()
            rule.onAllNodes(hasContentDescription("PXL_1.jpg", substring = true)).assertCountEquals(0)     // it is on the device
            shot("zb-telefon")
            rule.onNode(phone("PXL_7.jpg")).performClick()
            wait("Nezálohováno")
            shot("zc-telefon-fotka", 40)
            rule.onNode(hasContentDescription("Podrobnosti")).performClick()
            wait("Tenhle soubor je jen v telefonu")
            window("zd-telefon-podrobnosti")
            rule.onNode(hasContentDescription("Zpět")).performClick()
        }
        ActivityScenario.launch(MainActivity::class.java).use {
            rule.waitUntilAtLeastOneExists(hasContentDescription("PXL_7.jpg", substring = true), 10_000)
            rule.onNode(hasContentDescription("Zobrazení")).performClick()
            wait("Nezálohované z telefonu")
            window("ze-telefon-volba")
            tap("Nezálohované z telefonu")
            rule.waitUntil(10_000) { rule.onAllNodes(hasContentDescription("PXL_7.jpg", substring = true)).fetchSemanticsNodes().isEmpty() }
            app.home.link.value!!.backup.choose(app.home.phone.files(setOf(Phone.CAMERA)).filter { it.name == "PXL_7.jpg" })
            app.home.backUp(chosen = true)
            rule.onNode(hasContentDescription("Zobrazení")).performClick()
            wait("Nezálohované z telefonu")
            tap("Nezálohované z telefonu")
            rule.waitUntilAtLeastOneExists(hasContentDescription("PXL_5.jpg, Nezálohováno"), 10_000)
            rule.onAllNodes(hasContentDescription("PXL_7.jpg, Nezálohováno")).assertCountEquals(0)
        }
    }
}

class NotesTest : Screens() {
    @Test
    fun `errors can be looked at in the app`() {
        start()
        app.home.journal.add("The app crashed\n${Journal.describe(IllegalStateException("bad state"))}")
        app.home.journal.add("GET events: no answer, SocketTimeoutException, 120.0 s")
        ActivityScenario.launch(MainActivity::class.java).use {
            wait("Záloha")
            tap("Záloha")
            rule.onNode(hasScrollToIndexAction()).performScrollToNode(hasText("Záznam chyb"))
            shot("y-zaloha", 40)
            tap("Záznam chyb")
            wait("SocketTimeoutException")
            shot("ya-zaznam", 40)
            tap("Poslat")
            rule.waitUntil(10_000) { rule.mainClock.advanceTimeBy(20); app.cacheDir.resolve("share").list()?.size == 1 }
            tap("Vymazat")
            wait("Žádná chyba")
        }
    }
}

class GifScreenTest : Screens() {
    @Test
    fun `chosen photos make an animation in the gallery`() {
        val media = FakeMedia.install()
        start()
        val library = app.home.link.value!!.library.items(Shelf.Library)
        ActivityScenario.launch(MainActivity::class.java).use {
            rule.waitUntilAtLeastOneExists(hasContentDescription("IMG_", substring = true), 10_000)
            val tiles = rule.onAllNodes(hasContentDescription("IMG_", substring = true))
            tiles[0].performTouchInput { longClick() }
            wait("Vybrána 1")
            for (n in 1..11) if (!library[n].video && rule.onAllNodesWithText("Vybrány 4").fetchSemanticsNodes().isEmpty()) tiles[n].performClick()
            wait("Vybrány 4")
            rule.onNode(hasContentDescription("Další")).performClick()
            wait("Vytvořit GIF")
            tap("Vytvořit GIF")
            rule.mainClock.autoAdvance = false      // the animation never comes to rest
            fun until(what: () -> Boolean) = rule.waitUntil(20_000) { rule.mainClock.advanceTimeBy(20); what() }
            fun gone() = rule.onAllNodesWithText("Načítají se", substring = true).fetchSemanticsNodes().isEmpty()
            until { rule.onAllNodesWithText("Čtverec").fetchSemanticsNodes().isNotEmpty() }
            until(::gone)
            tap("Čtverec")
            tap("Rychle")
            tap("Tam a zpět")
            repeat(20) { rule.mainClock.advanceTimeBy(20) }
            until(::gone)
            shot("z-gif", 5)
            tap("Uložit do telefonu")
            until { media.made.singleOrNull()?.first?.getAsInteger("is_pending") == 0 }
        }
        val (values, file) = media.made.single()
        assertEquals("image/gif", values.getAsString("mime_type"))
        File(System.getProperty("shots")!!).resolve("za.gif").writeBytes(file.readBytes())
        assertEquals("GIF89a", file.readBytes().decodeToString(0, 6))
    }
}

class RepairTest : Screens() {
    @Test
    fun `photo is restored by Studio and compared in the phone`() = FakeStudio().use { studio ->
        start()
        val (computer, code) = fromStudioCode(studio.call("code"))!!
        app.home.setStudio(Studio.join(computer, code, "Pixel", "serial"))
        val pictures = listOf(0.35f, 1f).map { saturation ->
            val b = Bitmap.createBitmap(1200, 900, Bitmap.Config.ARGB_8888)
            val canvas = Canvas(b)
            canvas.drawColor(Color.HSVToColor(floatArrayOf(205f, 0.5f * saturation, 0.95f)))
            canvas.drawCircle(600f, 900f, 420f, Paint().apply { color = Color.HSVToColor(floatArrayOf(110f, 0.6f * saturation, 0.6f)) })
            canvas.drawCircle(900f, 200f, 90f, Paint().apply { color = Color.HSVToColor(floatArrayOf(45f, 0.8f * saturation, 1f)) })
            File.createTempFile("picture", ".jpg").apply { outputStream().use { b.compress(Bitmap.CompressFormat.JPEG, 90, it) } }
        }
        studio.call("""{"pictures": ["${pictures[0]}", "${pictures[1]}"], "hold": true}""")
        fun until(what: () -> Boolean) = rule.waitUntil(20_000) { rule.mainClock.advanceTimeBy(20); what() }
        fun sees(text: String) = rule.onAllNodesWithText(text, substring = true).fetchSemanticsNodes().isNotEmpty()
        /** The app waits between questions by the clock of the phone. */
        fun pass() = shadowOf(Looper.getMainLooper()).idleFor(Duration.ofMillis(100))
        ActivityScenario.launch(MainActivity::class.java).use {
            rule.waitUntilAtLeastOneExists(hasContentDescription("IMG_", substring = true), 10_000)
            photo().performClick()
            rule.waitUntilAtLeastOneExists(hasContentDescription("Další"), 10_000)
            rule.onNode(hasContentDescription("Další")).performClick()
            wait("Opravit na počítači")
            tap("Opravit na počítači")
            wait("2× větší")
            rule.onNode(hasText("Zesvětlit tmavá místa")).performScrollTo().performClick()
            shot("r-volby", 40)
            rule.mainClock.autoAdvance = false      // the progress never comes to rest
            tap("Opravit")
            until { pass(); sees("Opravuje se") }
            shot("ra-prubeh", 5)
            studio.call("""{"hold": false}""")
            until { pass(); sees("Uložit kopii do zařízení") }
            rule.mainClock.autoAdvance = true
            shot("rb-porovnani", 20)
            val photo = rule.onNode(hasContentDescription("Dvěma prsty", substring = true))
            photo.performTouchInput { down(center.copy(x = width * 0.8f)); advanceEventTime(1000) }
            rule.waitUntil(5_000) { rule.onAllNodesWithText("Původní").fetchSemanticsNodes().size == 2 }
            photo.performTouchInput { up() }
            rule.waitUntil(5_000) { rule.onAllNodesWithText("Původní").fetchSemanticsNodes().size == 1 }
            photo.performTouchInput { doubleClick(center.copy(x = width * 0.8f)) }
            shot("rc-priblizena", 20)
            tap("Uložit kopii do zařízení")
            until { sees("Kopie je uložená") }
            assertEquals("[80]", studio.call("saved"))
            // trouble on the computer is told in words
            studio.call("""{"repair": "Na grafické kartě není dost volné paměti. Zavři hru nebo jiný náročný program."}""")
            rule.onAllNodesWithText("Opravit znovu").onFirst().performScrollTo().performClick()
            rule.mainClock.autoAdvance = false
            until { pass(); sees("Na grafické kartě") }
        }
    }
}

class RetouchTest : Screens() {
    @Before
    fun memory() = shadowOf(app.getSystemService(ActivityManager::class.java)).setMemoryInfo(ActivityManager.MemoryInfo().apply { availMem = 1L shl 32 })

    @Test
    fun `photo gets another look and background and is saved as a new one`() = FakeStudio().use { studio ->
        val media = FakeMedia.install()
        start()
        val (computer, code) = fromStudioCode(studio.call("code"))!!
        app.home.setStudio(Studio.join(computer, code, "Pixel", "serial"))
        val link = app.home.link.value!!
        val one = link.catalog.items(Shelf.Library).first { it.mine && !it.video && it.ratio > 1.2f && link.library.spot(it.id) != null }
        val mask = File.createTempFile("mask", ".png").apply {
            val b = Bitmap.createBitmap(640, 480, Bitmap.Config.ARGB_8888)
            Canvas(b).apply { drawColor(Color.BLACK); drawOval(200f, 160f, 440f, 640f, Paint(Paint.ANTI_ALIAS_FLAG).apply { color = Color.WHITE }) }
            outputStream().use { b.compress(Bitmap.CompressFormat.PNG, 100, it) }
        }
        studio.call("""{"mask": "$mask", "hold": true}""")
        fun until(what: () -> Boolean) = rule.waitUntil(20_000) { shadowOf(Looper.getMainLooper()).idleFor(Duration.ofMillis(100)); rule.mainClock.advanceTimeBy(20); what() }
        fun sees(text: String) = rule.onAllNodesWithText(text, substring = true).fetchSemanticsNodes().isNotEmpty()
        fun new() = link.catalog.items(Shelf.Library).filter { "_upraveno" in it.name }
        ActivityScenario.launch(MainActivity::class.java).use {
            lateinit var model: Model
            it.onActivity { a -> model = ViewModelProvider(a)[Model::class.java]; model.pages += Page.Viewer(listOf(one), 0, Shelf.Library) }
            rule.waitUntilAtLeastOneExists(hasContentDescription("Upravit fotku"), 10_000)
            shot("ta-prohlizec", 40)
            rule.onNode(hasContentDescription("Upravit fotku")).performClick()
            val work = (model.pages.last() as Page.Retouching).work
            until { work.state.value.run { picture != null || trouble != null } }
            wait("Živý")
            /** The picture of the last change is on the screen. */
            fun settled() {
                var last: Bitmap? = null
                until { work.state.value.picture.let { p -> (p === last && p != null).also { last = p } } }
            }
            tap("Film")
            wait("Síla filtru")
            settled()
            shot("tb-vzhled", 20)
            tab("Ladění")
            tap("Automaticky")
            assertTrue(work.edit.value.run { auto != null && tune.tint == Tint.FILM })
            shot("tc-automaticky", 20)
            tap("Automaticky")
            assertEquals(Retouch(Tune(Tint.FILM)), work.edit.value)
            rule.onNode(hasContentDescription("Světlo")).performScrollTo().performTouchInput { down(center); moveTo(center.copy(x = width * 0.8f)); up() }
            assertTrue(work.edit.value.tune.light in 40..80)
            shot("tc-ladeni", 20)

            tab("Ořez")
            until { work.state.value.whole }
            rule.onNode(hasContentDescription("Srovnat horizont")).performTouchInput { down(center); moveTo(center.copy(x = width * 0.65f)); up() }
            val level = work.edit.value.angle
            assertTrue(level in 3f..9f)
            val largest = work.cut()
            rule.onNode(hasContentDescription("Tažením za rohy", substring = true)).performTouchInput {
                val whole = Leveled(work.ratio, level).whole
                val k = (width - 40.dp.toPx()) / whole.width
                val corner = center + Offset(-largest.width / 2 * k, -largest.height / 2 * k)
                down(corner)
                repeat(10) { moveBy(Offset(12f, 12f)) }
                up()
            }
            assertTrue("${work.cut()} of $largest", work.cut().width < largest.width * 0.95f && Leveled(work.ratio, level).holds(work.cut()))
            settled()
            shot("td-orez", 20)
            tap("1:1")
            assertEquals(1f, work.cut().run { width / height }, 0.001f)

            tab("Pozadí")
            wait("Najít popředí")
            shot("te-pozadi", 20)
            rule.mainClock.autoAdvance = false      // the progress never comes to rest
            tap("Najít popředí")
            until { sees("Studio hledá popředí") }
            studio.call("""{"hold": false}""")
            until { sees("Rozmazat") }
            rule.mainClock.autoAdvance = true
            tap("Rozmazat")
            wait("Rozmazání")
            settled()
            shot("tf-rozmazane", 20)
            tap("Barva")
            wait("Barva")
            settled()
            shot("tg-barva", 20)

            rule.mainClock.autoAdvance = false
            tap("Do Monumentu")
            until { sees("Nová fotka je v Monumentu") }
            rule.mainClock.autoAdvance = true
            until { new().isNotEmpty() }
            assertEquals(listOf(one.name.substringBeforeLast('.') + "_upraveno.jpg" to one.shot), new().map { n -> n.name to n.shot })
            val copy = File.createTempFile("copy", ".jpg").apply { outputStream().use { out -> link.device.download(new()[0].id, out) } }
            val exif = ExifInterface(copy)
            assertEquals(LocalDateTime.ofEpochSecond(one.shot!!, 0, ZoneOffset.UTC).format(DateTimeFormatter.ofPattern("yyyy:MM:dd HH:mm:ss")), exif.getAttribute(ExifInterface.TAG_DATETIME_ORIGINAL))
            val place = FloatArray(2)
            assertTrue(exif.getLatLong(place))
            assertEquals(link.library.spot(one.id)!!.lat.toFloat(), place[0], 0.0001f)
            assertEquals(link.library.spot(one.id)!!.lon.toFloat(), place[1], 0.0001f)
            val saved = BitmapFactory.decodeFile(copy.path)
            assertEquals(saved.width, saved.height)
            assertTrue(saved.getPixel(1, 1) and 0xff > 150)     // the white background with a filter
            assertTrue(link.catalog.item(one.id) != null)

            // without the background it is a PNG for the phone
            rule.onNode(hasText("Bez pozadí")).performScrollTo().performClick()
            wait("průhledným pozadím")
            settled()
            shot("th-bez-pozadi", 20)
            rule.mainClock.autoAdvance = false
            tap("Do telefonu")
            until { sees("v galerii telefonu") }
            rule.mainClock.autoAdvance = true
            val png = BitmapFactory.decodeFile(media.made.single().second.path)
            assertEquals(0, png.getPixel(1, 1) ushr 24)
            assertEquals(255, png.getPixel(png.width / 2, png.height * 3 / 4) ushr 24)

            // leaving asks only when something would be lost
            tap("Začít znovu")
            tab("Vzhled")
            tap("Živý")
            rule.waitForIdle()
            rule.onNode(hasContentDescription("Zpět")).performClick()
            wait("Odejít bez uložení?")
            tap("Odejít")
            rule.waitUntilAtLeastOneExists(hasContentDescription("Sdílet"), 10_000)
            until { studio.call("open") == "0" }
        }
    }
}

class FromStudioTest : Screens() {
    private fun studio(studio: FakeStudio) {
        val (computer, code) = fromStudioCode(studio.call("code"))!!
        app.home.setStudio(Studio.join(computer, code, "Pixel", "serial"))
    }

    @Test
    fun `work, the best of a year and proposals are in the albums`() = FakeStudio().use { studio ->
        start()
        studio(studio)
        val all = app.home.link.value!!.library.items(Shelf.Library).filter { !it.video && it.shot != null }
        val ids = all.take(6).map { it.id }
        studio.call("""{"work": {"down": false, "jobs": [{"k": "phone", "run": true, "wait": 2, "part": 0.4, "done": 3, "total": 6}, {"k": "turn", "run": false, "wait": 4, "why": "night", "until": "23:00"}]}, "best": $ids,
            "approve": {"down": false, "dates": [{"id": ${ids[0]}, "old": 1700000000, "s": 1500000000, "ref": ${ids[3]}, "rough": false, "timed": true}], "turns": [{"id": ${ids[1]}, "deg": 90}, {"id": ${ids[2]}, "deg": 270}],
            "other": {"dates": 4, "turns": 5}}, "refuse": [${ids[1]}]}""".replace("\n", " "))
        fun until(what: () -> Boolean) = rule.waitUntil(20_000) { shadowOf(Looper.getMainLooper()).idleFor(Duration.ofMillis(100)); rule.mainClock.advanceTimeBy(20); what() }
        fun sees(text: String) = rule.onAllNodesWithText(text, substring = true).fetchSemanticsNodes().isNotEmpty()
        ActivityScenario.launch(MainActivity::class.java).use {
            lateinit var model: Model
            it.onActivity { a -> model = ViewModelProvider(a)[Model::class.java] }
            tap("Alba")
            until { sees("Čeká na Monument: 6") }
            shot("st-alba", 20)
            rule.onNode(hasText("Co Studio dělá")).performScrollTo().performClick()
            until { sees("čeká na noc, začne v 23:00") && sees("3 z 6") }
            shot("st-prace", 20)

            it.onActivity { model.back(); model.pages += Page.Best }
            until { model.choosing.state.value.best?.ids == ids.take(3) && rule.onAllNodesWithContentDescription(all[1].name).fetchSemanticsNodes().isNotEmpty() }
            val year = model.choosing.state.value.best!!.year
            assertTrue(sees("$year") && sees("3 fotky z 6"))
            rule.onNodeWithContentDescription(all[1].name).performClick()
            wait("Vyměnit (1)")
            shot("st-nejlepsi", 20)
            tap("Vyměnit (1)")
            until { model.choosing.state.value.run { !working && best?.ids == listOf(ids[0], ids[2], ids[3]) } && sees("Začít znovu od návrhu") }
            assertTrue(sees("Vytvořit album") && sees("Vytvořit koláž"))

            it.onActivity { model.back(); model.pages += Page.Approving }
            until { sees("1 z 3") && sees("Podle téhle skoro stejné fotky") }
            shot("st-datum", 20)
            rule.mainClock.advanceTimeBy(500)
            until { rule.onAllNodes(hasText("Změnit").and(isEnabled())).fetchSemanticsNodes().isNotEmpty() }
            tap("Změnit")
            until { studio.call("answers").contains("date") && sees("2 z 3") && model.approving.state.value.saved }
            until { rule.onAllNodes(hasText("Otočit").and(isEnabled())).fetchSemanticsNodes().isNotEmpty() }
            shot("st-otocit", 20)
            tap("Otočit")       // refused, so it comes back at the end
            until { model.approving.state.value.run { trouble != null && line?.map { p -> p.id } == listOf(ids[2], ids[1]) } }
            until { rule.onAllNodes(hasText("Nechat").and(isEnabled())).fetchSemanticsNodes().isNotEmpty() }
            tap("Nechat")
            until { model.approving.state.value.saved }
            tap("Vrátit")
            until { model.approving.state.value.line?.map { p -> p.id } == listOf(ids[2], ids[1]) }
            repeat(2) { n ->
                until { model.approving.state.value.line?.size == 2 - n && rule.onAllNodes(hasText("Otočit").and(isEnabled())).fetchSemanticsNodes().isNotEmpty() }
                tap("Otočit")
            }
            wait("Hotovo, nic dalšího tu nečeká.")
            until { model.approving.state.value.saved }
            shot("st-hotovo", 20)
            assertEquals("""[["date", ${ids[0]}, 1500000000], ["turn_ok", ${ids[2]}, 270], ["turn_back", ${ids[2]}, true], ["turn", ${ids[2]}, 270], ["turn", ${ids[1]}, 90]]""", studio.call("answers"))
        }
    }
}

class SeriesTest : Screens() {
    @Test
    fun `a series gets dates, other copies are looked at and similar photos are compared`() = FakeStudio().use { studio ->
        start()
        val (computer, code) = fromStudioCode(studio.call("code"))!!
        app.home.setStudio(Studio.join(computer, code, "Pixel", "serial"))
        val all = app.home.link.value!!.library.items(Shelf.Library).filter { !it.video && it.mine && it.shot != null }
        val ids = all.take(4).map { it.id }
        fun one(key: Long, of: List<Long>) = """{"key": $key, "ids": $of, "count": ${of.size}, "clock": false, "why": "none"}"""
        studio.call("""{"series": [${one(1, ids)}, ${one(2, ids.take(3))}], "guess": {"pins": [], "sure": false, "day": null, "until": null, "shift": null,
            "period": {"start": 1170288000, "end": 1177804800, "sure": true, "guess": 1173528000, "near": 1173528000, "days": [], "refs": [{"id": ${all[5].id}, "s": 1173528000, "why": "look"}, {"id": ${all[6].id}, "s": 1173528000, "why": "person"}]}},
            "copies": [{"id": 5, "path": "E:/Fotky", "want": false, "phase": null, "waiting": null, "n": {"missing": 2, "version": 1, "same": 1231}, "scanned": 1700000000, "finished": 1700000000, "error": null, "done": 0, "total": 0}],
            "copied": {"missing": {"2020-05": [${ids[0]}, ${ids[1]}]}}}""".replace("\n", " "))
        fun until(what: () -> Boolean) = rule.waitUntil(20_000) { shadowOf(Looper.getMainLooper()).idleFor(Duration.ofMillis(100)); rule.mainClock.advanceTimeBy(20); what() }
        fun sees(text: String) = rule.onAllNodesWithText(text, substring = true).fetchSemanticsNodes().isNotEmpty()
        fun can(text: String) = rule.onAllNodes(hasText(text).and(isEnabled())).fetchSemanticsNodes().isNotEmpty()
        ActivityScenario.launch(MainActivity::class.java).use {
            lateinit var model: Model
            it.onActivity { a -> model = ViewModelProvider(a)[Model::class.java]; model.pages += Page.SeriesList }
            until { sees("4 položky") }
            shot("se-serie", 20)
            tap("4 položky")
            until { sees("Nejspíš únor 2007 – duben 2007") && can("Změnit") }
            shot("se-odhad", 20)
            tap("Změnit")
            until { sees("Změní se datum u 4 fotek") }
            window("se-potvrdit")
            rule.onAllNodes(hasText("Změnit"))[1].performClick()
            until { model.dating.state.value.run { written == null && series?.size == 1 } && model.pages.last() == Page.SeriesList }
            assertEquals("""[["set", ${ids.mapIndexed { n, id -> listOf(id, 1173528000 + 60 * n) }}]]""", studio.call("answers"))
            until { sees("3 položky") }
            tap("3 položky")
            until { can("Nechat") }
            tap("Nechat")
            until { sees("Série zůstane, jak je") && sees("Žádná série bez data tu není.") }
            tap("Vrátit")
            until { sees("3 položky") }

            it.onActivity { model.back(); model.pages += Page.CopiesCheck }
            until { sees("E:/Fotky") }
            shot("se-kopie", 20)
            tap("Chybí v kopii")
            until { sees("květen 2020") && rule.onAllNodesWithContentDescription(all[0].name).fetchSemanticsNodes().isNotEmpty() }
            shot("se-chybi", 20)

            it.onActivity { model.back(); model.back(); model.pages += Page.Cleaning }
            until { rule.onAllNodesWithText("Porovnat").fetchSemanticsNodes().isNotEmpty() }
            shot("se-uklid", 20)
            rule.onAllNodesWithText("Porovnat")[0].performClick()
            until { sees("přiblížení platí pro obě") }
            rule.onAllNodesWithText("Do koše")[1].performClick()
            shot("se-vedle", 20)
            it.onActivity { a -> a.onBackPressedDispatcher.onBackPressed() }
            until { sees("1 · Přesunout do koše") }
            assertEquals(Page.Cleaning, model.pages.last())
        }
    }
}

class OffersTest : Screens() {
    @Test
    fun `a person is offered more faces right above the photos`() = FakeStudio().use { studio ->
        val years = listOf(2016, 2017, 2017, 2018, 2019, 2020)
        years.forEachIndexed { n, y -> server.call("""["photo", [${760 + n}], {"taken": "$y-07-1$n 18:30:00", "width": 1920, "height": 1080, "filename": "IMG_${760 + n}.jpg"}]""") }
        server.call("""["person", [90, "Vendula"], {}]""")
        server.call("""["person", [91, ""], {}]""")
        server.call("""["photo", [770], {"taken": "2017-03-01 10:00:00", "width": 1920, "height": 1080, "filename": "IMG_770.jpg"}]""")
        server.call("""["face", [900, [770], 90, 1], {}]""")
        years.indices.forEach { n -> server.call("""["face", [${910 + n}, ${if (n == 5) "[765, 764]" else "[${760 + n}]"}, ${if (n < 2) 91 else 0}, 0], {}]""") }
        start()
        val (computer, code) = fromStudioCode(studio.call("code"))!!
        app.home.setStudio(Studio.join(computer, code, "Pixel", "serial"))
        fun offer(face: Int, sure: Boolean, odd: String = "[]") = """{"id": $face, "sure": $sure, "odd": $odd}"""
        studio.call("""{"offers": [{"ready": true, "busy": false, "why": "learn", "seen": 0, "of": 0, "faces": []}, {"ready": true, "busy": true, "seen": 30, "of": 90, "faces": []},
            {"ready": true, "busy": false, "seen": 90, "of": 90, "missing": 7, "faces": [${offer(913, true)}, ${offer(910, true)}, ${offer(911, true)}, ${offer(900, true)}, ${offer(912, false)}, ${offer(914, false)}, ${offer(915, false, "[764]")}]}]}""".replace("\n", " "))
        val catalog = app.home.link.value!!.catalog
        fun until(what: () -> Boolean) = rule.waitUntil(20_000) { shadowOf(Looper.getMainLooper()).idleFor(Duration.ofMillis(100)); rule.mainClock.advanceTimeBy(20); what() }
        fun sees(text: String) = rule.onAllNodesWithText(text, substring = true).fetchSemanticsNodes().isNotEmpty()
        fun tile(year: Int) = rule.onAllNodes(hasText("$year") and hasClickAction()).onFirst()
        ActivityScenario.launch(MainActivity::class.java).use {
            lateinit var model: Model
            it.onActivity { a -> model = ViewModelProvider(a)[Model::class.java]; model.naming.patience = 500; model.pages += Page.Photos(Shelf.OfPerson(90), "Vendula") }
            until { sees("ještě nenaučilo") }
            shot("of-uceni", 20)
            tap("Začít se učit")
            until { sees("30 z 90") }
            shot("of-hleda", 20)
            until { sees("Studio našlo další: 6") }      // the one that is hers already is left out
            tile(2018).performClick()
            tile(2016).performClick()
            shot("of-nabidka", 20)
            tap("Ano, je (2)")
            wait("roky 2016 až 2018")
            window("of-potvrdit")
            tap("Uložit")
            until { catalog.items(Shelf.OfPerson(90)).size == 3 && sees("Studio našlo další: 4") }
            tile(2017).performClick()
            tap(app.getString(R.string.faces_no))
            until { sees("Studio našlo další: 3") && studio.call("answers").contains("no") }
            tap("Vrátit")
            until { sees("Studio našlo další: 4") }
            tile(2017).performClick()
            tap(app.getString(R.string.faces_no))
            until { catalog.offered(90, listOf(911, 912)).size == 1 }
            tap("Ukázat všechny")
            until { model.pages.last() is Page.Offers && sees("Vyber obličeje") }
            shot("of-vsechny", 20)
            it.onActivity { model.back() }
            studio.call("off")
            it.onActivity { model.back(); model.pages += Page.Photos(Shelf.OfPerson(90), "Vendula") }
            until { sees("Zkusit znovu") }
            shot("of-vypnute", 20)
        }
    }
}

class StampsTest : Screens() {
    @Before
    fun memory() = shadowOf(app.getSystemService(ActivityManager::class.java)).setMemoryInfo(ActivityManager.MemoryInfo().apply { availMem = 1L shl 32 })

    @Test
    fun `photos with a stamp are gone through one by one`() = FakeStudio().use { studio ->
        start()
        val (computer, code) = fromStudioCode(studio.call("code"))!!
        app.home.setStudio(Studio.join(computer, code, "Pixel", "serial"))
        val patch = File.createTempFile("patch", ".png").apply { outputStream().use { Bitmap.createBitmap(200, 60, Bitmap.Config.ARGB_8888).apply { eraseColor(Color.GREEN) }.compress(Bitmap.CompressFormat.PNG, 100, it) } }
        val ids = app.home.link.value!!.cleanup.suggestions(null).all.filter { !it.video }.take(3).map { it.id }
        studio.call("""{"patch": "$patch", "at": [40, 500, 200, 60, 800, 600], "stamps": $ids, "undated": [${ids[1]}],
            "stamp": {"strokes": [{"r": 0.03, "p": [[0.05, 0.9], [0.3, 0.9]]}], "texts": ["Redmi Note 8 Pro"], "dates": [[1000000000, false]]}}""".replace("\n", " "))
        fun until(what: () -> Boolean) = rule.waitUntil(20_000) { shadowOf(Looper.getMainLooper()).idleFor(Duration.ofMillis(100)); rule.mainClock.advanceTimeBy(20); what() }
        fun sees(text: String) = rule.onAllNodesWithText(text, substring = true).fetchSemanticsNodes().isNotEmpty()
        ActivityScenario.launch(MainActivity::class.java).use {
            lateinit var model: Model
            it.onActivity { a -> model = ViewModelProvider(a)[Model::class.java] }
            tap("Alba")
            wait("Úklid")
            tap("Úklid")
            wait("Všechny roky")
            rule.onNode(hasContentDescription("Co hledat")).performClick()
            wait("Razítka ve fotkách")
            tap("Razítka ve fotkách")
            wait("Projít po jedné (3)")
            wait("Text ještě není přečtený u fotek: 4")
            shot("tz-razitka", 20)
            tap("Projít po jedné (3)")
            fun page() = model.pages.last() as Page.Retouching
            val order = page().walk!!.photos.map { p -> p.id }
            val saved = mutableListOf<Long>()
            repeat(3) { n ->
                val work = page().work
                val id = work.item.id
                until { work.state.value.run { phase == null && stamp != null || trouble != null } || work.edit.value.patches.isNotEmpty() && work.state.value.phase == null }
                assertEquals(null, work.state.value.trouble)
                when (id) {
                    ids[1] -> {     // the date would be lost, so nothing is erased by itself
                        until { sees("Monument správné datum téhle fotky nezná") }
                        assertEquals(1, work.lines.value.size)
                        shot("tz-razitko-datum", 20)
                        rule.onNode(hasText("Není to razítko")).performClick()
                    }
                    else -> {
                        until { work.edit.value.patches.size == 1 && sees("Vymazáno") }
                        if (n == 0) shot("tz-razitko", 20)
                        rule.onNode(hasText(if (n == 2) "Uložit kopii" else "Uložit kopii a další")).performClick()
                        saved += id
                    }
                }
                until { model.pages.last() != Page.Retouching(work, null) && (model.pages.last() as? Page.Retouching)?.work !== work }
            }
            assertEquals(ids, order)
            until { studio.call("open") == "0" }
            saved.forEach { id -> assertTrue(""""$id": "done"""" in studio.call("said")) }
            assertTrue(""""${ids[1]}": "no"""" in studio.call("said"))
            wait("Žádná fotka s razítkem nečeká")
            tap("Ukázat hotové")
            wait("Tyhle fotky už mají kopii bez razítka")
        }
    }
}

class RetouchStudioTest : Screens() {
    @Before
    fun memory() = shadowOf(app.getSystemService(ActivityManager::class.java)).setMemoryInfo(ActivityManager.MemoryInfo().apply { availMem = 1L shl 32 })

    private fun picture(width: Int, height: Int, what: Canvas.() -> Unit) = File.createTempFile("picture", ".png").apply {
        val b = Bitmap.createBitmap(width, height, Bitmap.Config.ARGB_8888)
        Canvas(b).what()
        outputStream().use { b.compress(Bitmap.CompressFormat.PNG, 100, it) }
    }

    @Test
    fun `Studio erases, paints and colors a photo that is only in the phone`() = FakeStudio().use { studio ->
        val bytes = picture(1600, 1200) { drawColor(Color.rgb(90, 90, 90)); drawRect(700f, 500f, 900f, 700f, Paint().apply { color = Color.RED }) }.readBytes()
        val media = FakeMedia.install(FakeMedia.Entry(1, "PXL_1.png", bytes, real = true))
        start()
        val (computer, code) = fromStudioCode(studio.call("code"))!!
        app.home.setStudio(Studio.join(computer, code, "Pixel", "serial"))
        val file = app.home.phone.files(setOf(Phone.CAMERA)).single()
        val item = Item(-1, 1_700_000_000, false, 0, file.name, 1, false, true, 4f / 3, Local(file, null))
        // Studio works with its own size of the photo
        val patch = picture(200, 200) { drawColor(Color.GREEN) }
        val mask = picture(800, 600) { drawColor(Color.BLACK); drawRect(300f, 200f, 500f, 400f, Paint().apply { color = Color.WHITE }) }
        studio.call("""{"mask": "$mask", "patch": "$patch", "at": [300, 200, 200, 200, 800, 600], "hold": true}""")
        fun until(what: () -> Boolean) = rule.waitUntil(20_000) { shadowOf(Looper.getMainLooper()).idleFor(Duration.ofMillis(100)); rule.mainClock.advanceTimeBy(20); what() }
        fun sees(text: String) = rule.onAllNodesWithText(text, substring = true).fetchSemanticsNodes().isNotEmpty()
        ActivityScenario.launch(MainActivity::class.java).use {
            lateinit var model: Model
            it.onActivity { a -> model = ViewModelProvider(a)[Model::class.java]; model.retouch(item) }
            val work = (model.pages.last() as Page.Retouching).work
            fun at(x: Float, y: Float) = work.state.value.picture!!.let { p -> p.getPixel((p.width * x).toInt(), (p.height * y).toInt()) }
            /** Taps the button while Studio is held, looks at it working and lets it finish. */
            fun run(button: String, working: String, name: String? = null) {
                wait(button)
                studio.call("""{"hold": true}""")
                rule.onNode(hasText(button) and hasClickAction()).performScrollTo()
                rule.mainClock.autoAdvance = false      // the progress never comes to rest
                rule.onNode(hasText(button) and hasClickAction()).performClick()
                until { sees(working) }
                name?.let { shot(it, 5) }
                studio.call("""{"hold": false}""")
                until { work.state.value.phase == null }
                rule.mainClock.autoAdvance = true
                assertEquals(null, work.state.value.trouble)
            }
            until { work.state.value.run { picture != null || trouble != null } }
            assertEquals(Color.RED, at(.5f, .5f))

            tab("Guma")
            wait("Začmárej")
            val paper = rule.onNode(hasContentDescription("Jedním prstem maluj", substring = true))
            // two fingers zoom and leave no line behind
            paper.performTouchInput {
                down(0, center - Offset(40f, 0f))
                down(1, center + Offset(40f, 0f))
                repeat(5) { updatePointerBy(0, Offset(-8f, 0f)); updatePointerBy(1, Offset(8f, 0f)); move() }
                up(0)
                up(1)
            }
            rule.waitForIdle()
            assertEquals(emptyList<Line>(), work.lines.value)
            paper.performTouchInput { down(center); repeat(10) { moveBy(Offset(8f, 0f)) }; up() }
            rule.waitForIdle()
            val line = work.lines.value.single()
            assertEquals(.5f, line.points[0].first, .01f)
            assertEquals(.5f, line.points[0].second, .01f)
            // twice as large, so the finger went half as far on the photo
            val far = line.points.last().first - .5f
            var wide = 0
            paper.performTouchInput { wide = width }
            assertEquals(80f / wide / 2, far, .03f)
            shot("ua-guma", 20)
            rule.onNode(hasText("Do telefonu")).assertIsNotEnabled()
            run("Vymazat", "Studio maže", "ub-guma-bezi")
            until { at(.5f, .5f) == Color.GREEN }
            assertEquals(emptyList<Line>(), work.lines.value)
            wait("Vymazáno")
            assertTrue(""""sent"""" in studio.call("edits"))
            shot("uc-vymazano", 20)
            studio.call("""{"stamp": {"skip": "foreign"}}""")
            run("Najít razítko", "Studio hledá razítko")
            wait("nejspíš chrání cizí práci")
            studio.call("""{"stamp": {"strokes": [{"r": 0.02, "p": [[0.1, 0.9], [0.3, 0.9]]}], "texts": ["Galaxy S20+"]}}""")
            run("Najít razítko", "Studio hledá razítko")
            wait("Našel jsem: Galaxy S20+")
            shot("uc-razitko", 20)
            assertEquals(1, work.lines.value.size)
            rule.onNode(hasText("Zpět o tah")).performScrollTo().performClick()
            assertEquals(emptyList<Line>(), work.lines.value)

            tab("Pozadí")
            run("Najít popředí", "Studio hledá popředí")
            tap("Přidat do popředí")
            until { Color.red(at(.1f, .1f)) > 150 }
            rule.onNode(hasContentDescription("Jedním prstem maluj", substring = true)).performTouchInput { down(Offset(width * .3f, height * .5f)); moveBy(Offset(0f, 40f)); up() }
            rule.waitForIdle()
            assertTrue(work.edit.value.strokes.single().add)
            shot("ud-vyber", 20)
            rule.onNode(hasText("Barva")).performScrollTo().performClick()
            until { at(.02f, .02f) == Color.WHITE }

            studio.call("""{"qwen": 11.4}""")
            tab("Textem")
            wait("Co se má změnit?")
            tap("Akvarel")
            until { sees("Qwen-Image 2.1") }
            rule.onNode(hasText("Qwen-Image 2.1")).performScrollTo()
            until { rule.onAllNodes(hasText("Qwen-Image 2.1") and isEnabled()).fetchSemanticsNodes().size == 1 }
            rule.onNode(hasText("Qwen-Image 2.1")).performClick()
            until { sees("Jeho licence dovoluje jen výzkum") }
            shot("ue-text", 20)
            run("Překreslit", "Studio kreslí")
            assertTrue(""""text": "Převeď to na akvarel", "keep": false, "model": "qwen"""" in studio.call("edits").replace(Regex("\\\\u([0-9a-f]{4})")) { m -> m.groupValues[1].toInt(16).toChar().toString() })
            studio.call("""{"editing": "Tohle neudělám: svlečené nebo sexuální obrázky lidí tenhle nástroj nevytváří"}""")
            rule.mainClock.autoAdvance = false
            rule.onNode(hasText("Překreslit")).performScrollTo().performClick()
            until { sees("Tohle neudělám") }
            rule.mainClock.autoAdvance = true
            studio.call("""{"editing": ""}""")

            rule.onNode(hasText("Barvy") and hasClickAction()).performScrollTo().performClick()
            wait("Kolorovat")
            run("Kolorovat", "Studio přidává barvy")
            wait("Zkusit jiné barvy")
            shot("uf-barvy", 20)
            assertEquals(listOf(1, 2, 3), work.edit.value.patches.map { p -> p.id })
            rule.onNode(hasText("Vrátit poslední úpravu")).performScrollTo().performClick()
            until { work.state.value.phase == null && work.edit.value.patches.size == 2 }

            // painting is over everything, also over the white background
            rule.onNode(hasText("Malování") and hasClickAction()).performScrollTo().performClick()
            wait("Maluj prstem")
            rule.onNode(hasContentDescription("Modrá")).performScrollTo().performClick()
            // the photo is still zoomed in from before
            fun draw() = rule.onNode(hasContentDescription("Jedním prstem maluj", substring = true)).performTouchInput { down(Offset(width * .1f, height * .3f)); repeat(10) { moveBy(Offset(width * .02f, 0f)) }; up() }
            draw()
            val blue = Color.parseColor("#1e88e5")
            until { work.state.value.inked.size == 1 }
            val (x, y) = work.edit.value.paint.single().run { assertEquals("#1e88e5", ink); points[points.size / 2] }
            assertEquals(blue, at(x, y))
            tap("Gumovat malbu")
            draw()
            until { work.state.value.inked.size == 2 }
            assertEquals(Color.WHITE, at(x, y))
            tap("Zpět o tah")
            until { work.state.value.inked.size == 1 }
            shot("ug-malba", 20)
            rule.onNode(hasText("Co jsi namaloval?")).performScrollTo()
            shot("uh-malba-dole", 20)
            studio.call("""{"editing": "Napiš, co jsi namaloval. Na fotce je nejspíš dítě a bez popisu to neudělám."}""")
            rule.onNode(hasText("Proměnit")).performScrollTo()
            rule.mainClock.autoAdvance = false
            rule.onNode(hasText("Proměnit")).performClick()
            until { sees("Na fotce je nejspíš dítě") }
            rule.mainClock.autoAdvance = true
            studio.call("""{"editing": ""}""")
            assertEquals(1, work.edit.value.paint.size)
            run("Proměnit", "Studio proměňuje malbu")
            assertEquals(3 to 0, work.edit.value.run { patches.size to paint.size })
            run("Zkusit jinou verzi", "Studio proměňuje malbu")
            assertEquals(3 to 0, work.edit.value.run { patches.size to paint.size })
            rule.onNode(hasText("Vrátit poslední úpravu")).performScrollTo().performClick()
            until { work.state.value.phase == null && work.edit.value.run { patches.size == 2 && paint.size == 1 } }
            until { work.state.value.inked.size == 1 }

            tap("Do telefonu")
            until { sees("v galerii telefonu") }
            val saved = BitmapFactory.decodeFile(media.made.single().second.path)
            assertEquals(1600 to 1200, saved.width to saved.height)
            assertTrue(saved.getPixel(800, 600).let { c -> Color.green(c) > 230 && Color.red(c) < 40 })
            assertTrue(Color.red(saved.getPixel(10, 10)) > 240)
            assertTrue(saved.getPixel((1600 * x).toInt(), (1200 * y).toInt()).let { c -> Color.blue(c) > 210 && Color.red(c) < 50 })
            rule.onNode(hasContentDescription("Zpět")).performClick()
            until { studio.call("open") == "0" }
            assertTrue(bytes.contentEquals(media.entries.single().bytes))
        }
    }
}

class RetouchPortraitTest : Screens() {
    @Before
    fun memory() = shadowOf(app.getSystemService(ActivityManager::class.java)).setMemoryInfo(ActivityManager.MemoryInfo().apply { availMem = 1L shl 32 })

    @Test
    fun `faces get a style each, without Studio`() {
        val b = Bitmap.createBitmap(1600, 1200, Bitmap.Config.ARGB_8888)
        Canvas(b).apply { drawColor(Color.rgb(90, 120, 150)); person(this, 460f, 600f, 400f); person(this, 1200f, 600f, 320f) }
        val bytes = java.io.ByteArrayOutputStream().also { b.compress(Bitmap.CompressFormat.PNG, 100, it) }.toByteArray()
        val media = FakeMedia.install(FakeMedia.Entry(1, "PXL_1.png", bytes, real = true))
        start()
        val file = app.home.phone.files(setOf(Phone.CAMERA)).single()
        val item = Item(-1, 1_700_000_000, false, 0, file.name, 1, false, true, 4f / 3, Local(file, null))
        fun until(what: () -> Boolean) = rule.waitUntil(30_000) { shadowOf(Looper.getMainLooper()).idleFor(Duration.ofMillis(100)); rule.mainClock.advanceTimeBy(20); what() }
        fun red(p: Bitmap, x: Float, y: Float) = p.getPixel((p.width * x).toInt(), (p.height * y).toInt()).let { Color.red(it) - Color.green(it) }
        ActivityScenario.launch(MainActivity::class.java).use {
            lateinit var model: Model
            it.onActivity { a -> model = ViewModelProvider(a)[Model::class.java]; model.retouch(item) }
            val work = (model.pages.last() as Page.Retouching).work
            until { work.state.value.run { picture != null || trouble != null } }
            rule.mainClock.autoAdvance = false      // the progress never comes to rest
            tap("Portrét")
            until { work.state.value.styles.isNotEmpty() }
            rule.mainClock.autoAdvance = true
            wait("Večerní")
            // the larger one is chosen, and nothing is done by itself
            assertEquals(0, work.state.value.face)
            assertEquals(emptyList<Worn>(), work.edit.value.beauty)
            rule.onNode(hasText("Do telefonu")).assertIsNotEnabled()
            shot("ui-portret", 20)
            val mouths = listOf(460f / 1600, 1200f / 1600).zip(listOf(756f / 1200, 725f / 1200))
            val before = mouths.map { (x, y) -> red(work.state.value.picture!!, x, y) }
            rule.onNode(hasText("Večerní")).performScrollTo().performClick()
            until { red(work.state.value.picture!!, mouths[0].first, mouths[0].second) > before[0] + 15 }
            assertEquals(before[1], red(work.state.value.picture!!, mouths[1].first, mouths[1].second))
            rule.onNode(hasText("Síla")).performScrollTo()
            shot("uj-portret-styl", 20)
            // the other face gets all but the make-up
            rule.onNode(hasText("Použít i na ostatní obličeje")).performScrollTo().performClick()
            rule.waitForIdle()
            assertEquals(listOf(true, false), work.edit.value.beauty.map { w -> w.look.makeup })
            assertEquals(Style.EVENING.set[Care.SMOOTH], work.edit.value.beauty[1].look[Care.SMOOTH])
            // a tap in the photo chooses the other one
            rule.onNode(hasContentDescription("Podržením", substring = true)).performTouchInput { click(Offset(width * .75f, height * .5f)) }
            until { work.state.value.face == 1 }
            rule.onNode(hasText("Doladit")).performScrollTo().performClick()
            rule.onNode(hasContentDescription("Vínová")).performScrollTo().performClick()
            until { work.beauty().run { lipstick == Lipstick.BERRY && this[Care.LIPS] == 60 } }
            shot("uk-portret-doladit", 20)
            tap("Do telefonu")
            wait("v galerii telefonu")
            val saved = BitmapFactory.decodeFile(media.made.single().second.path)
            assertEquals(1600 to 1200, saved.width to saved.height)
            mouths.forEachIndexed { n, (x, y) -> assertEquals(red(work.state.value.picture!!, x, y).toFloat(), red(saved, x, y).toFloat(), 8f); assertNotEquals(before[n], red(saved, x, y)) }
            assertEquals(b.getPixel(800, 100).let(Color::blue).toFloat(), Color.blue(saved.getPixel(800, 100)).toFloat(), 4f)
            // started over, nothing is left
            tap("Začít znovu")
            until { work.edit.value == Retouch() && red(work.state.value.picture!!, mouths[0].first, mouths[0].second) == before[0] }
            assertTrue(bytes.contentEquals(media.entries.first().bytes))
        }
    }
}

class RetouchFocusTest : Screens() {
    @Before
    fun memory() = shadowOf(app.getSystemService(ActivityManager::class.java)).setMemoryInfo(ActivityManager.MemoryInfo().apply { availMem = 1L shl 32 })

    private fun jpeg(b: Bitmap) = java.io.ByteArrayOutputStream().also { b.compress(Bitmap.CompressFormat.JPEG, 95, it) }.toByteArray()
    private fun numbers(vararg n: Int) = java.nio.ByteBuffer.allocate(4 * n.size).order(java.nio.ByteOrder.LITTLE_ENDIAN).apply { n.forEach(::putInt) }.array()

    /** As from a Samsung phone: the left half is near and sharp, the right one far and blurred, both have the same stripes. */
    private fun portrait(): ByteArray {
        val (w, h) = 1600 to 1200
        val plain = Bitmap.createBitmap(w, h, Bitmap.Config.ARGB_8888)
        Canvas(plain).apply { drawColor(Color.rgb(220, 220, 220)); for (x in 0 until w step 40) drawRect(x.toFloat(), 0f, x + 20f, h.toFloat(), Paint().apply { color = Color.rgb(40, 60, 90) }) }
        val depth = ByteArray(400 * 300) { if (it % 400 < 200) 100 else 200.toByte() }
        val photo = plain.copy(Bitmap.Config.ARGB_8888, true).also { refocus(it, Depth(400, 300, depth), Focus(100, 80)) }
        val records = listOf(Triple(0x0ab1, "DualShot_DepthMap_1", depth), Triple(1, "DualShot_1", jpeg(plain))).map { (kind, name, data) -> kind to numbers(kind shl 16, name.length) + name.toByteArray() + data }
        var left = records.sumOf { it.second.size }
        var list = "SEFH".toByteArray() + numbers(107, records.size)
        records.forEach { (kind, b) -> list += numbers(kind shl 16, left, b.size); left -= b.size }
        return jpeg(photo) + records.map { it.second }.reduce { a, b -> a + b } + list + numbers(list.size) + "SEFT".toByteArray()
    }

    /** How strong the stripes are in a part of the picture. */
    private fun Bitmap.stripes(from: Float, to: Float) = ((width * from).toInt() until (width * to).toInt()).map { Color.green(getPixel(it, height / 2)) }.let { l -> l.zipWithNext { a, b -> kotlin.math.abs(a - b) }.sum() }

    @Test
    fun `another place of a portrait becomes sharp`() = FakeStudio().use { studio ->
        val bytes = portrait()
        val media = FakeMedia.install(FakeMedia.Entry(1, "20261221_144642.jpg", bytes, real = true))
        start()
        val (computer, code) = fromStudioCode(studio.call("code"))!!
        app.home.setStudio(Studio.join(computer, code, "Galaxy", "serial"))
        val patch = File.createTempFile("patch", ".png").apply {
            val b = Bitmap.createBitmap(200, 200, Bitmap.Config.ARGB_8888).apply { eraseColor(Color.GREEN) }
            outputStream().use { b.compress(Bitmap.CompressFormat.PNG, 100, it) }
        }
        studio.call("""{"patch": "$patch", "at": [300, 400, 200, 200, 800, 600]}""")
        val file = app.home.phone.files(setOf(Phone.CAMERA)).single()
        val item = Item(-1, 1_700_000_000, false, 0, file.name, 1, false, true, 4f / 3, Local(file, null))
        fun until(what: () -> Boolean) = rule.waitUntil(30_000) { shadowOf(Looper.getMainLooper()).idleFor(Duration.ofMillis(100)); rule.mainClock.advanceTimeBy(20); what() }
        ActivityScenario.launch(MainActivity::class.java).use {
            lateinit var model: Model
            it.onActivity { a -> model = ViewModelProvider(a)[Model::class.java]; model.retouch(item) }
            val work = (model.pages.last() as Page.Retouching).work
            until { work.state.value.run { picture != null && deep || trouble != null } }
            fun near() = work.state.value.picture!!.stripes(.05f, .4f)
            fun far() = work.state.value.picture!!.stripes(.6f, .95f)
            val (near, far) = near() to far()
            assertTrue(far < .6 * near)
            rule.mainClock.autoAdvance = false      // the progress never comes to rest
            tab("Ostrost")
            until { work.state.value.run { sharp != null || blind } }
            rule.mainClock.autoAdvance = true
            // nothing is done by itself, and it is known what the phone focused on
            assertEquals(100f, work.state.value.sharp!!.focused.toFloat(), 4f)
            assertEquals(null, work.edit.value.focus)
            rule.onNode(hasText("Do telefonu")).assertIsNotEnabled()
            shot("ul-ostrost", 20)
            rule.onNode(hasContentDescription("Klepni", substring = true)).performTouchInput { click(Offset(width * .75f, height * .5f)) }
            until { far() > 1.5 * far && near() < .7 * near }
            work.edit.value.focus!!.let { f -> assertEquals(200 to Focus.BLUR, f.depth to f.blur); assertEquals(.5f, f.y!!, .02f) }
            shot("um-ostrost-pozadi", 20)

            // Studio gets the photo as it is focused now, and then the focus stays
            work.paint(Line(.05f, listOf(.5f to .8f)))
            rule.mainClock.autoAdvance = false
            work.erase()
            until { work.state.value.run { phase == null && (trouble != null || photo!!.getPixel(photo.width / 2, (photo.height * .83f).toInt()) == Color.GREEN) } }
            rule.mainClock.autoAdvance = true
            assertEquals(null, work.state.value.trouble)
            val sum = java.security.MessageDigest.getInstance("SHA-1").digest(bytes).joinToString("") { b -> "%02x".format(b) }
            studio.call("edits").let { e -> assertTrue(""""sent"""" in e); assertFalse(sum in e) }
            until { far() > 1.5 * far }
            wait("Nejdřív je vrať")
            work.focus(.1f, .5f)
            assertEquals(200, work.edit.value.focus!!.depth)
            rule.onNode(hasText("Vrátit poslední úpravu")).performScrollTo().performClick()
            until { work.edit.value.patches.isEmpty() && work.state.value.run { photo!!.getPixel(photo.width / 2, (photo.height * .83f).toInt()) != Color.GREEN } }

            tap("Do telefonu")
            wait("v galerii telefonu")
            val saved = BitmapFactory.decodeFile(media.made.single().second.path)
            assertEquals(1600 to 1200, saved.width to saved.height)
            assertTrue(saved.stripes(.6f, .95f) > 1.5 * saved.stripes(.05f, .4f))

            tap("Všechno ostré")
            until { near() > .9 * near && far() > 1.5 * far }
            shot("un-vse-ostre", 20)
            tap("Jako z telefonu")
            until { work.edit.value == Retouch() && far() == far && near() == near }
            assertTrue(bytes.contentEquals(media.entries.first().bytes))
        }
    }

}

class RetouchNoFocusTest : Screens() {
    @Test
    fun `other photos do not offer it`() {
        val b = Bitmap.createBitmap(800, 600, Bitmap.Config.ARGB_8888).apply { eraseColor(Color.GRAY) }
        FakeMedia.install(FakeMedia.Entry(1, "a.jpg", java.io.ByteArrayOutputStream().also { b.compress(Bitmap.CompressFormat.JPEG, 95, it) }.toByteArray(), real = true))
        start()
        val file = app.home.phone.files(setOf(Phone.CAMERA)).single()
        ActivityScenario.launch(MainActivity::class.java).use {
            lateinit var model: Model
            it.onActivity { a -> model = ViewModelProvider(a)[Model::class.java]; model.retouch(Item(-1, 1_700_000_000, false, 0, file.name, 1, false, true, 4f / 3, Local(file, null))) }
            wait("Portrét")
            rule.waitForIdle()
            assertFalse((model.pages.last() as Page.Retouching).work.state.value.deep)
            rule.onAllNodesWithText("Ostrost").assertCountEquals(0)
        }
    }
}

class RetouchManyTest : Screens() {
    @Before
    fun memory() = shadowOf(app.getSystemService(ActivityManager::class.java)).setMemoryInfo(ActivityManager.MemoryInfo().apply { availMem = 1L shl 32 })

    @Test
    fun `one look is given to more photos`() {
        val media = FakeMedia.install()
        start()
        val three = app.home.link.value!!.catalog.items(Shelf.Library).filter { it.mine && !it.video }.take(3)
        fun until(what: () -> Boolean) = rule.waitUntil(30_000) { shadowOf(Looper.getMainLooper()).idleFor(Duration.ofMillis(100)); rule.mainClock.advanceTimeBy(20); what() }
        ActivityScenario.launch(MainActivity::class.java).use {
            lateinit var model: Model
            it.onActivity { a -> model = ViewModelProvider(a)[Model::class.java]; model.retouch(*three.toTypedArray()) }
            val work = (model.pages.last() as Page.Retouching).work
            until { work.state.value.run { picture != null || trouble != null } }
            wait("Upravit 3 fotky")
            rule.onNode(hasText("Pozadí")).assertDoesNotExist()
            tap("Film")
            rule.onNode(hasContentDescription(three[1].name)).performClick()
            until { work.item.id == three[1].id && work.state.value.picture != null }
            assertEquals(Tint.FILM, work.edit.value.tune.tint)
            shot("va-vic-fotek", 40)
            rule.mainClock.autoAdvance = false
            tap("Do telefonu")
            until { rule.onAllNodesWithText("Uloženo: 3 z 3.", substring = true).fetchSemanticsNodes().isNotEmpty() && work.state.value.phase == null }
            rule.mainClock.autoAdvance = true
            shot("vb-ulozeno", 20)
            assertEquals(3, media.made.size)
            assertTrue(!work.changed)
        }
    }
}

class TrashTest : Screens() {
    @Test
    fun `trash of the device is emptied after a question`() {
        start()
        val link = app.home.link.value!!
        val three = link.catalog.items(Shelf.Library).filter { it.mine }.take(3)
        val before = link.catalog.items(Shelf.Trash).size
        val all = link.catalog.items(Shelf.Library).size
        link.actions.trash(three.map { it.id })
        fun left() = link.catalog.items(Shelf.Trash).size - before
        ActivityScenario.launch(MainActivity::class.java).use {
            lateinit var model: Model
            it.onActivity { a -> model = ViewModelProvider(a)[Model::class.java]; model.pages += Page.Photos(Shelf.Trash, "Koš") }
            wait("Vysypat koš")
            tap("Vysypat koš")
            wait("Vrátit to nepůjde")
            window("xa-vysypat-kos")
            tap("Zrušit")
            assertEquals(3, left())
            // one by one in the viewer
            rule.onNode(hasContentDescription(three[0].name)).performClick()
            rule.waitUntilAtLeastOneExists(hasContentDescription("Smazat nadobro"), 10_000)
            rule.onNode(hasContentDescription("Smazat nadobro")).performClick()
            wait("Smazat nadobro 1 položku?")
            tap("Smazat nadobro")
            rule.waitUntil(20_000) { rule.mainClock.advanceTimeBy(20); left() == 2 }
            it.onActivity { while (model.pages.last() is Page.Viewer) model.back() }
            wait("Vysypat koš")
            tap("Vysypat koš")
            wait("Vrátit to nepůjde")
            tap("Smazat nadobro")
            rule.waitUntil(20_000) { rule.mainClock.advanceTimeBy(20); link.catalog.items(Shelf.Trash).isEmpty() }
            assertEquals(all - 3, link.catalog.items(Shelf.Library).size)
        }
    }
}

class AloneTest : Screens() {
    @Before
    fun memory() = shadowOf(app.getSystemService(ActivityManager::class.java)).setMemoryInfo(ActivityManager.MemoryInfo().apply { availMem = 1L shl 32 })

    @Test
    fun `without a device the app is a gallery of the phone`() = FakeStudio().use { studio ->
        fun jpeg(n: Int) = File.createTempFile("photo", ".jpg").apply {
            val b = Bitmap.createBitmap(1200, 900, Bitmap.Config.ARGB_8888)
            Canvas(b).apply { drawColor(Color.HSVToColor(floatArrayOf(n * 47f % 360, .4f, .9f))); drawCircle(200f * n % 1200, 900f, 420f, Paint().apply { color = Color.HSVToColor(floatArrayOf(n * 83f % 360, .5f, .4f)) }) }
            outputStream().use { b.compress(Bitmap.CompressFormat.JPEG, 90, it) }
            ExifInterface(path).apply {
                setAttribute(ExifInterface.TAG_MAKE, "Google")
                setAttribute(ExifInterface.TAG_MODEL, "Pixel")
                setAttribute(ExifInterface.TAG_GPS_LATITUDE, "50/1,30/1,0/1")
                setAttribute(ExifInterface.TAG_GPS_LATITUDE_REF, "N")
                setAttribute(ExifInterface.TAG_GPS_LONGITUDE, "14/1,15/1,0/1")
                setAttribute(ExifInterface.TAG_GPS_LONGITUDE_REF, "E")
                saveAttributes()
            }
        }.readBytes()
        val media = FakeMedia.install(*Array(12) { n -> FakeMedia.Entry(n + 1L, "PXL_$n.jpg", jpeg(n), real = true, taken = 1_700_000_000L + n * 40_000) })
        media.entries += FakeMedia.Entry(50, "IMG-WA1.jpg", jpeg(20), "Pictures/WhatsApp Images/", real = true, taken = 1_690_000_000)
        media.entries += FakeMedia.Entry(60, "VID_1.mp4", ByteArray(900), video = true, taken = 1_699_000_000)
        allowPhotos()
        fun until(what: () -> Boolean) = rule.waitUntil(30_000) { shadowOf(Looper.getMainLooper()).idleFor(Duration.ofMillis(100)); rule.mainClock.advanceTimeBy(20); what() }
        fun there(name: String) = rule.waitUntilAtLeastOneExists(hasContentDescription(name), 10_000)
        ActivityScenario.launch(MainActivity::class.java).use {
            lateinit var model: Model
            it.onActivity { a -> model = ViewModelProvider(a)[Model::class.java] }
            there("PXL_11.jpg")
            there("VID_1.mp4")
            shot("wa-galerie", 40)
            // nothing that belongs to a device
            listOf("Alba", "Lidé", "Záloha").forEach { t -> rule.onNode(hasText(t)).assertDoesNotExist() }
            rule.onNode(hasContentDescription("Hledat")).assertDoesNotExist()
            rule.onAllNodes(hasContentDescription("Nezálohováno", substring = true)).assertCountEquals(0)

            rule.onNode(hasContentDescription("PXL_11.jpg")).performClick()
            wait("PXL_11.jpg")
            rule.onNode(hasText("Zálohovat")).assertDoesNotExist()
            rule.onNode(hasContentDescription("Podrobnosti")).performClick()
            wait("Google Pixel")
            wait("mapě")
            rule.onNode(hasText("Vlastník")).assertDoesNotExist()
            shot("wb-fotka", 40)
            rule.onNode(hasContentDescription("Upravit fotku")).performClick()
            val work = (model.pages.last() as Page.Retouching).work
            until { work.state.value.run { picture != null || trouble != null } }
            tap("Živý")
            rule.waitForIdle()
            rule.onNode(hasText("Do Monumentu")).assertDoesNotExist()
            rule.mainClock.autoAdvance = false
            tap("Do telefonu")
            until { rule.onAllNodesWithText("v galerii telefonu", substring = true).fetchSemanticsNodes().isNotEmpty() }
            rule.mainClock.autoAdvance = true
            val place = FloatArray(2)
            assertTrue(ExifInterface(media.made.single().second.path).getLatLong(place))
            assertEquals(50.5f, place[0], .001f)
            it.onActivity { model.back(); model.back() }
            there("PXL_11.jpg")

            // more photos at once
            rule.onNode(hasContentDescription("PXL_11.jpg")).performSemanticsAction(SemanticsActions.OnLongClick)
            rule.onNode(hasContentDescription("PXL_10.jpg")).performClick()
            rule.onNode(hasContentDescription("Další")).performClick()
            wait("Vytvořit koláž")
            it.onActivity { model.pages += Page.Making(listOf(model.onlyHere.items.value[0], model.onlyHere.items.value[1])) }
            wait("Uložit do telefonu")
            shot("wc-kolaz", 40)
            tap("Uložit do telefonu")
            until { media.made.size == 2 }
            it.onActivity { model.pages.clear() }

            wait("Složky")
            tap("Složky")
            wait("WhatsApp Images")
            shot("wd-slozky", 40)
            tap("WhatsApp Images")
            there("IMG-WA1.jpg")
            rule.onAllNodes(hasContentDescription("PXL_11.jpg")).assertCountEquals(0)
            it.onActivity { model.back() }

            tap("Více")
            wait("Připojit Monument")
            shot("we-vice", 40)
            tap("Úklid telefonu")
            there("IMG-WA1.jpg")
            rule.onNode(hasText("Skrýt známé lidi")).assertDoesNotExist()
            rule.onNode(hasContentDescription("IMG-WA1.jpg")).performClick()
            rule.onNode(hasText("Smazat", substring = true)).performClick()
            wait("Appka neví")
            rule.onNode(hasText("Nejdřív je zálohovat")).assertDoesNotExist()
            tap("Zrušit")
            it.onActivity { model.back() }

            // Studio is joined and stays even when a device comes later
            model.asking.join(studio.call("code"))
            until { app.home.studio.value != null && model.asking.health.value.describes == true }
            server.pair()
            app.home.refresh()
            wait("Alba")
            wait("Lidé")
            assertTrue(app.home.studio.value != null)
            it.onActivity { model.forget() }
            until { rule.onAllNodesWithText("Složky").fetchSemanticsNodes().isNotEmpty() }
            there("PXL_11.jpg")
            assertEquals(14, media.entries.size)
        }
    }
}

/** ViewModels get the application of the first test in the process, so every class here has only one test. */
class UpdateTest : Screens() {
    @Test
    fun `newer app is offered and handed to Android`() = FakeStudio().use { studio ->
        start()
        val (computer, code) = fromStudioCode(studio.call("code"))!!
        app.home.setStudio(Studio.join(computer, code, "Pixel", "serial"))
        val apk = File.createTempFile("app", ".apk").apply { writeBytes(ByteArray(100_000) { (it / 5).toByte() }) }
        studio.call("""{"app": "$apk", "code": 1}""")      // older than this one
        ActivityScenario.launch(MainActivity::class.java).use {
            tap("Záloha")
            wait("Nastavení")
            Thread.sleep(500)
            rule.onNode(hasText("Aktualizovat")).assertDoesNotExist()
        }
        ActivityScenario.launch(MainActivity::class.java).use {
            tap("Záloha")
            rule.onNode(hasScrollToIndexAction()).performScrollToNode(hasText("Zkontrolovat"))
            wait("novější neměl")
            rule.onNode(hasText("Co je nového")).performScrollTo().performClick()
            wait("Výběr složek k záloze")
            rule.onNode(hasText("Skrýt, co je nového")).performScrollTo()
            shot("t-verze", 20)
            studio.call("""{"code": 1000, "news": [{"code": 1000, "name": "9.9", "cs": ["Opravená záloha"], "en": ["x"]}, {"code": 2, "name": "0.1", "cs": ["Stará věc"], "en": ["x"]}]}""")
            tap("Zkontrolovat")
            rule.waitForIdle()
            rule.waitUntil(10_000) { rule.onAllNodesWithText("Zkontrolovat").fetchSemanticsNodes().isEmpty() }
            rule.onNode(hasScrollToIndexAction()).performScrollToNode(hasText("Aktualizovat"))
            wait("je připravená verze 9.9")
            wait("Opravená záloha")
            rule.onNode(hasText("Stará věc")).assertDoesNotExist()
            shot("t-aktualizace", 20)
            tap("Aktualizovat")
            var intent: Intent? = null
            rule.waitUntil(10_000) { rule.waitForIdle(); intent = intent ?: shadowOf(app).nextStartedActivity; intent != null }
            assertEquals("application/vnd.android.package-archive", intent!!.type)
            assertTrue(apk.readBytes().contentEquals(app.contentResolver.openInputStream(intent!!.data!!)!!.use { it.readBytes() }))
        }
    }
}

class FilmTest : Screens() {
    @Test
    fun `highlights are chosen, made by Studio and brought to the phone`() = FakeStudio().use { studio ->
        start()
        val (computer, code) = fromStudioCode(studio.call("code"))!!
        app.home.setStudio(Studio.join(computer, code, "Pixel", "serial"))
        val made = File.createTempFile("film", ".mp4").apply { writeBytes(ByteArray(200_000) { it.toByte() }) }
        studio.call("""{"film": "$made", "hold": true}""")
        fun until(what: () -> Boolean) = rule.waitUntil(20_000) { rule.mainClock.advanceTimeBy(20); what() }
        fun sees(text: String) = rule.onAllNodesWithText(text, substring = true).fetchSemanticsNodes().isNotEmpty()
        fun pass() = shadowOf(Looper.getMainLooper()).idleFor(Duration.ofMillis(100))
        ActivityScenario.launch(MainActivity::class.java).use {
            tap("Alba")
            wait("Výlety")
            shot("s-alba", 20)
            tap("Výlety")
            wait("Rovinj")
            rule.onAllNodesWithText("Rovinj", substring = true).onFirst().performClick()
            rule.waitUntilAtLeastOneExists(hasContentDescription("Udělat sestřih"), 10_000)
            rule.onNode(hasContentDescription("Udělat sestřih")).performClick()
            wait("Vybráno")
            tap("30 s")
            until { sees("Vybráno 6 z") }
            shot("sa-vyber", 40)
            rule.onAllNodes(hasContentDescription("Nahradit jinou fotkou")).onFirst().performClick()
            wait("Vrátit")
            until { !sees("Studio vybírá") }
            rule.mainClock.autoAdvance = false
            tap("Vytvořit na počítači")
            until { pass(); sees("Skládají se záběry") }
            shot("sb-prubeh", 10)
            studio.call("""{"hold": false}""")
            until { pass(); sees("Sestřih je hotový") }
            rule.mainClock.autoAdvance = true
            shot("sc-hotove", 20)
            val asked = studio.call("films")
            assertTrue(asked, "\"title\": \"Rovinj, Chorvatsko\"" in asked && "\"music\": true" in asked)
            rule.onNode(hasText("Rovinj", substring = true)).performClick()
            wait("Uložit do telefonu")
            val file = app.cacheDir.resolve("films").walk().single { it.isFile }
            assertTrue(file.name.startsWith("Rovinj, ") && file.name.endsWith(".mp4"))
            assertTrue(made.readBytes().contentEquals(file.readBytes()))
        }
    }
}

class LogTest : Screens() {
    @Test
    fun `a video shot in Log is opened in Samsung Gallery, from the device it is saved first`() {
        val log = box("ftyp", "mp42isommp42".toByteArray()) + ByteArray(9_000_000) { it.toByte() } + "Log_Video_Version_Info".toByteArray() + ByteArray(100)
        val media = FakeMedia.install(FakeMedia.Entry(1, "PXL_1.jpg", ByteArray(500) { it.toByte() }))
        fun add(id: Int, raw: ByteArray) {
            val file = File.createTempFile("log", ".hex").apply { writeText(raw.toHexString()) }
            server.call("""["hold_file", [$id, "${file.readText()}"], {}]""")
            server.call("""["photo", [$id], {"taken": "2026-12-20 18:30:%02d", "taken_at": ${1797791400 + id}, "width": 1920, "height": 1080, "type": 2, "duration": 9, "filesize": ${raw.size}, "filename": "VID_$id.mp4"}]""".format(id - 700))
        }
        add(701, log)
        add(702, ByteArray(6000))
        start()
        app.home.decided = true
        app.home.backUp()
        val shadow = shadowOf(app)
        fun until(what: () -> Boolean) = rule.waitUntil(30_000) { shadowOf(Looper.getMainLooper()).idleFor(Duration.ofMillis(100)); what() }
        fun sees(text: String) = rule.onAllNodesWithText(text, substring = true).fetchSemanticsNodes().isNotEmpty()
        ActivityScenario.launch(MainActivity::class.java).use {
            rule.waitUntilAtLeastOneExists(hasContentDescription("VID_702.mp4", substring = true), 10_000)
            rule.onNode(hasContentDescription("VID_702.mp4", substring = true)).performClick()
            until { server.call("""["reads", [], {}]""").toInt() > 0 }
            assertEquals(false, sees("Natočeno v Logu"))
            rule.onNode(hasContentDescription("Zpět")).performClick()
            rule.waitUntilAtLeastOneExists(hasContentDescription("VID_701.mp4", substring = true), 10_000)
            rule.onNode(hasContentDescription("VID_701.mp4", substring = true)).performClick()
            until { sees("Natočeno v Logu") }
            shot("u1-log", 20)
            tap("Natočeno v Logu · Galerie Samsung")
            until { sees("Uložit do telefonu") }
            window("u2-log-monument")
            tap("Uložit do telefonu")
            until { sees("Ukládá se") && media.made.isNotEmpty() }
            window("u3-log-uklada")
            tap("Zastavit")
            until { media.made.isEmpty() && sees("Uložit do telefonu") }       // nothing unfinished is left
            tap("Uložit do telefonu")
            until { sees("Originál je uložený") }
            val (values, file) = media.made.single()
            assertEquals(listOf<Any?>("VID_701.mp4", 0, "Movies/Domácí fotky"), listOf("_display_name", "is_pending", "relative_path").map { values.get(it) })
            assertArrayEquals(log, file.readBytes())
            window("u4-log-ulozene")
            while (shadow.nextStartedActivity != null) Unit
            rule.waitUntilAtLeastOneExists(hasText("Otevřít v Galerii Samsung") and isEnabled(), 10_000)
            tap("Otevřít v Galerii Samsung")
            val opened = shadow.nextStartedActivity
            assertEquals(listOf(Intent.ACTION_VIEW, "com.sec.android.gallery3d", "video/mp4", true),
                listOf(opened.action, opened.`package`, opened.type, "made" in opened.data!!.pathSegments))

            // the same video is found in the phone, and nothing is downloaded; without Gallery another app is offered
            media.entries += FakeMedia.Entry(9, "VID_701.mp4", log, video = true)
            val read = server.call("""["reads", [], {}]""")
            shadow.checkActivities(true)
            tap("Natočeno v Logu · Galerie Samsung")
            rule.waitUntilAtLeastOneExists(hasText("Otevřít v Galerii Samsung") and isEnabled(), 10_000)
            tap("Otevřít v Galerii Samsung")
            until { ShadowToast.getTextOfLatestToast() == "Video v tomhle telefonu nemá co otevřít." }
            shadowOf(app.packageManager).addActivityIfNotPresent(ComponentName("other.player", "other.player.Main"))
            shadowOf(app.packageManager).addIntentFilterForActivity(ComponentName("other.player", "other.player.Main"), IntentFilter(Intent.ACTION_VIEW, "video/mp4").apply {
                addCategory(Intent.CATEGORY_DEFAULT); addDataScheme("content") })
            tap("Natočeno v Logu · Galerie Samsung")
            rule.waitUntilAtLeastOneExists(hasText("Otevřít v Galerii Samsung") and isEnabled(), 10_000)
            tap("Otevřít v Galerii Samsung")
            until { ShadowToast.getTextOfLatestToast().startsWith("Galerie Samsung v telefonu není") }
            assertEquals(read, server.call("""["reads", [], {}]"""))
        }
    }

    private fun box(kind: String, body: ByteArray) = ByteBuffer.allocate(8).putInt(body.size + 8).put(kind.toByteArray()).array() + body
}

class ReplacingTest : Screens() {
    @Test
    fun `videos confirmed in the list are handed over to the computer`() = FakeStudio().use { studio ->
        start()
        val (computer, code) = fromStudioCode(studio.call("code"))!!
        app.home.setStudio(Studio.join(computer, code, "Pixel", "serial"))
        studio.call("""{"becomes": "ready", "slow": true, "refuse": [742], "begin": [740, 741, 742, 743, 744, 745]}""")
        fun replaced() = Regex(""""replace", (\d+)""").findAll(studio.call("shrunk")).map { it.groupValues[1].toInt() }.toList()
        ActivityScenario.launch(MainActivity::class.java).use {
            it.onActivity { a -> androidx.lifecycle.ViewModelProvider(a)[Model::class.java].pages += Page.Shrinking }
            wait("Nahradit všechna (6)")
            rule.onAllNodesWithText("Nahradit").onFirst().performClick()
            wait("Nahradit originál videa")
            rule.onAllNodesWithText("Nahradit originál").onLast().performClick()
            wait("Počítač převzal 1 video")
            assertEquals(listOf(740), replaced())
            wait("Čeká na výměnu: 1")

            // one of the others is refused, the rest goes on
            wait("Nahradit všechna (5)")
            tap("Nahradit všechna (5)")
            wait("Nahradit originály: 5")
            rule.onAllNodesWithText("Nahradit").onLast().performClick()
            wait("Počítač převzal 4 videa")
            wait("Video už je v jiném stavu")
            wait("Čeká na výměnu: 5")
            assertEquals(listOf(740, 741, 742, 743, 744, 745), replaced())
            shot("ti-predano", 20)
        }
    }
}

class FailuresTest : Screens() {
    @Test
    fun `videos that failed are settled by the reason`() = FakeStudio().use { studio ->
        val media = (0..5).map { n -> server.call("""["photo", [${751 + n}], {"taken": "2025-07-12 18:30:5$n", "width": 1920, "height": 1080, "filesize": ${90_000_000 * (n + 1)}, "filename": "VID_${751 + n}.mp4", "type": 2, "duration": 75}]""") }
        assertEquals(6, media.size)
        start()
        val (computer, code) = fromStudioCode(studio.call("code"))!!
        app.home.setStudio(Studio.join(computer, code, "Pixel", "serial"))
        val unfiled = "Monument video ze složky QuickImport nezařadil do knihovny"
        val log = "Video je natočené v Logu, zůstává v původní podobě"
        studio.call("""{"errors": {"751": "$unfiled", "752": "$unfiled", "753": "$unfiled", "754": "$log", "755": "$log", "756": "V převedeném videu chybí snímky"}, "begin": [751, 752, 753, 754, 755, 756]}""")
        fun told(what: String) = Regex(""""$what", (\d+)""").findAll(studio.call("shrunk")).map { it.groupValues[1].toInt() }.toList()
        ActivityScenario.launch(MainActivity::class.java).use {
            it.onActivity { a -> ViewModelProvider(a)[Model::class.java].pages += Page.Shrinking }
            wait("ale do knihovny ho nezařadil")
            wait("nenašla všechny snímky")
            assertEquals(1, rule.onAllNodesWithText("ale do knihovny ho nezařadil", substring = true).fetchSemanticsNodes().size)
            shot("zx-nepovedlo", 20)
            tap("Zkusit znovu všechny (3)")
            wait("Hotovo")
            assertEquals(listOf(751, 752, 753), told("retry"))
            // only what is ticked
            rule.onNode(hasText("VID_755.mp4") and hasClickAction()).performClick()
            wait("Odebrat ze seznamu (1)")
            tap("Odebrat ze seznamu (1)")
            rule.waitUntilDoesNotExist(hasText("VID_755.mp4"), 10_000)
            assertEquals(listOf(755), told("discard"))
            tap("Otevřít")
            wait("Video natočené v Logu")
            tap("Zrušit")
            rule.onNode(hasText("Odebrat všechny (3)")).performScrollTo().performClick()
            rule.waitUntilDoesNotExist(hasText("VID_751.mp4"), 10_000)
            assertEquals(listOf(755, 751, 752, 753), told("discard"))
        }
    }
}

class FailedFilesTest : Screens() {
    @Test
    fun `files that could not be sent are settled by the reason`() {
        FakeMedia.install(*Array(4) { n -> FakeMedia.Entry(n + 1L, "PXL_$n.jpg", ByteArray(2000 + n) { (it / 9 + n).toByte() }) })
        start()
        app.home.decided = true
        val backup = app.home.link.value!!.backup
        server.call("""["set", [], {"refuse": true}]""")
        app.home.backUp()
        assertEquals(4, backup.rows(State.FAILED).size)
        ActivityScenario.launch(MainActivity::class.java).use {
            it.onActivity { a -> ViewModelProvider(a)[Model::class.java].pages += Page.Uploads }
            wait("Vynechat všechny (4)")
            shot("zx-nenahrano", 20)
            rule.onNode(hasText("PXL_0.jpg") and hasClickAction()).performClick()
            wait("Vynechat (1)")
            tap("Vynechat (1)")
            rule.waitUntilDoesNotExist(hasText("PXL_0.jpg"), 10_000)
            assertEquals(3, backup.rows(State.FAILED).size)
            server.call("""["set", [], {"refuse": false}]""")
            tap("Zkusit znovu všechny (3)")
            rule.waitUntil(20_000) { backup.rows(State.FAILED).isEmpty() }
        }
    }
}

class ShrinkTest : Screens() {
    @Test
    fun `a video is made smaller by Studio and replaced after it was compared`() = FakeStudio().use { studio ->
        repeat(4) {
            server.call("""["photo", [${731 + it}], {"taken": "2025-07-12 18:30:5$it", "taken_at": ${1752345050 + it}, "width": 1920, "height": 1080, "filesize": ${310_000_000 * (it + 1)}, "filename": "VID_${731 + it}${if (it == 3) "_komprese" else ""}.mp4", "type": 2, "duration": 75}]""")
        }
        start()
        val (computer, code) = fromStudioCode(studio.call("code"))!!
        app.home.setStudio(Studio.join(computer, code, "Pixel", "serial"))
        val (before, after) = listOf(90, 60).map { size ->
            val picture = Bitmap.createBitmap(1920, 1080, Bitmap.Config.ARGB_8888)
            Canvas(picture).run {
                drawColor(Color.rgb(40, 90, 120))
                val paint = Paint().apply { color = Color.rgb(240, 180, 60) }
                repeat(8) { drawCircle(200f + it * 220, 540f + 60 * (it % 3), size.toFloat(), paint) }
            }
            File.createTempFile("frame", ".jpg").apply { outputStream().use { picture.compress(Bitmap.CompressFormat.JPEG, 90, it) } }
        }
        studio.call("""{"pictures": ["$before", "$after"], "film": "$after", "past": {"731": {"tried": {"small": [310000000, 90000000, 88.2]}},
            "733": {"tried": {"normal": [930000000, 310000000, 95.4]}, "replaced": "normal"}}, "kinds": {"draw": [732]}, "log": [731]}""".replace("\n", " "))
        fun until(what: () -> Boolean) = rule.waitUntil(20_000) {
            shadowOf(Looper.getMainLooper()).idleFor(Duration.ofMillis(100))
            rule.mainClock.advanceTimeBy(20)
            what()
        }
        fun sees(text: String) = rule.onAllNodesWithText(text, substring = true).fetchSemanticsNodes().isNotEmpty()
        ActivityScenario.launch(MainActivity::class.java).use {
            tap("Alba")
            wait("Úklid")
            tap("Úklid")
            wait("Všechny roky")
            rule.onNode(hasContentDescription("Co hledat")).performClick()
            wait("Malůvky, WhatsApp, bez lidí")
            tap("Malůvky, WhatsApp, bez lidí")
            rule.waitUntilAtLeastOneExists(hasContentDescription("VID_732.mp4"), 10_000)        // the drawings that Studio told of
            assertEquals(0, rule.onAllNodes(hasContentDescription("VID_731.mp4")).fetchSemanticsNodes().size)
            shot("t1-malby", 20)
            rule.onNode(hasContentDescription("Co hledat")).performClick()
            wait("Velká videa")
            tap("Velká videa")
            rule.waitUntilAtLeastOneExists(hasContentDescription("Vybrat VID_731.mp4"), 10_000)
            wait("Zkoušeno: Nejmenší soubor −71\u00a0%")
            tap("Zobrazit i zmenšená (2)")
            wait("Vyvážená −67\u00a0%")
            shot("t0-stitky", 20)
            tap("Skrýt zmenšená (2)")
            rule.waitUntilDoesNotExist(hasContentDescription("Vybrat VID_733.mp4"), 10_000)
            rule.onNode(hasContentDescription("Vybrat VID_731.mp4")).performClick()
            rule.onNode(hasContentDescription("Vybrat VID_732.mp4")).performClick()
            wait("Zmenšit na počítači")
            shot("ta-vyber", 20)
            tap("Zmenšit na počítači")
            wait("Natočené v Logu, vynechá se: VID_731.mp4")
            wait("Zmenšit videa: 1")
            window("tl-log")
            tap("Otevřít v Galerii Samsung")
            wait("Video natočené v Logu")
            wait("V tomhle telefonu video není")
            tap("Zrušit")
            wait("Zmenšit videa: 1")
            tap("Zrušit")
            assertTrue("add" !in studio.call("shrunk"))
            studio.call("""{"log": []}""")
            tap("Zmenšit na počítači")
            wait("Zmenšit videa: 2")
            rule.waitUntil(10_000) { rule.onAllNodes(hasText("Zmenšit") and isEnabled()).fetchSemanticsNodes().isNotEmpty() }
            window("tb-dotaz")
            rule.mainClock.autoAdvance = false
            tap("Zmenšit")
            until { sees("Převádí se") && sees("Ve frontě") }
            shot("tc-prubeh", 10)
            studio.call("""{"becomes": "ready"}""")
            until { sees("Čeká na tvoje potvrzení") }
            shot("td-ceka", 10)
            tap("Nahradit všechna (2)")
            until { sees("Nahradit originály: 2") }
            window("tk-vsechna")
            tap("Zrušit")
            assertTrue("replace" !in studio.call("shrunk"))
            rule.onAllNodesWithText("Porovnat").onFirst().performClick()
            until { sees("Zmenšené") }
            shot("te-porovnani", 10)
            tap("Nahradit originál")
            until { sees("Nahradit originál videa") }
            assertTrue(rule.onAllNodesWithText("Údaje z kamery (GPS trasa, senzory) se nepřenesou.", substring = true).fetchSemanticsNodes().size == 2)
            assertTrue("replace" !in studio.call("shrunk"))
            window("tf-potvrzeni")
            rule.onAllNodesWithText("Nahradit originál").onLast().performClick()
            until { sees("Hotovo") }
            shot("tg-hotovo", 10)
            // started on the computer, seen in the phone among the albums
            studio.call("""{"becomes": null, "begin": [733]}""")
            rule.onNode(hasContentDescription("Zpět")).performClick()
            until { rule.onAllNodesWithContentDescription("Co hledat").fetchSemanticsNodes().isNotEmpty() }
            rule.onNode(hasContentDescription("Zpět")).performClick()
            until { sees("Převádí se 40") }
            assertTrue(sees("Čeká na tebe: 1"))
            shot("th-alba", 10)
            rule.mainClock.autoAdvance = true
        }
        val told = studio.call("shrunk")
        assertTrue(told, Regex("\"replace\"").findAll(told).count() == 1)
    }
}

class WidgetTest : Screens() {
    @Test
    fun `memories come to the home screen and in the morning`() {
        val today = LocalDate.now()
        for (n in 0 until 3) server.call("""["photo", [${5000 + n}, "${today.minusYears(1L + n)} 1$n:00:00"], {}]""")
        val dir = app.noBackupFilesDir.resolve(Memories.DIR)
        val id = shadowOf(AppWidgetManager.getInstance(app)).createWidget(MemoriesWidget::class.java, R.layout.memories)
        fun view() = shadowOf(AppWidgetManager.getInstance(app)).getViewFor(id)
        fun text(id: Int) = view().findViewById<TextView>(id).run { text.toString().takeIf { visibility == android.view.View.VISIBLE } }
        fun work(vararg tags: String) = runBlocking { TestListenableWorkerBuilder<MemoriesWorker>(app).setTags(tags.toList()).build().doWork() }
        rule.waitUntil(10_000) { WorkManager.getInstance(app).getWorkInfosForUniqueWork("memories-now").get().all { it.state.isFinished } }   // two at once confuse the made-up launcher
        work()
        assertEquals("Dnes žádné vzpomínky", text(R.id.memory_empty))       // not connected to any device
        start()
        work()
        val title = text(R.id.memory_text)!!
        assertTrue(title, Regex("Před ([23] lety|1 rokem) · .*").matches(title))
        assertTrue(dir.list()!!.size in 3..5)
        val shown = view()
        shown.measure(makeMeasureSpec(800, EXACTLY), makeMeasureSpec(560, EXACTLY))
        shown.layout(0, 0, 800, 560)
        val picture = Bitmap.createBitmap(800, 560, Bitmap.Config.ARGB_8888).also { shown.draw(Canvas(it)) }
        File(System.getProperty("shots")!!).apply { mkdirs() }.resolve("w-plocha.png").outputStream().use { picture.compress(Bitmap.CompressFormat.PNG, 100, it) }

        // the morning only when the user wants it
        val notices = shadowOf(app.getSystemService(NotificationManager::class.java))
        work(MemoriesWorker.MORNING)
        assertEquals(null, notices.getNotification(MemoriesWorker.NOTICE))
        app.home.morning = true
        server.close()      // and away from home too
        work(MemoriesWorker.MORNING)
        val notice = notices.getNotification(MemoriesWorker.NOTICE)
        assertTrue(notice.extras.getString("android.text")!!, "z těchto dní" in notice.extras.getString("android.text")!!)
        val next = WorkManager.getInstance(app).getWorkInfosForUniqueWork(MemoriesWorker.MORNING).get().single()
        assertEquals(WorkInfo.State.ENQUEUED, next.state)

        // the tap goes to the memories
        ActivityScenario.launch<MainActivity>(Intent(app, MainActivity::class.java).putExtra("tab", "memories")).use {
            wait("Ráno připomenout")
            wait("Fotky z těchto dní")
            shot("wa-vzpominky", 20)
            tap("Ráno připomenout")
            rule.waitUntil(5_000) { !app.home.morning }
        }
        app.home.forget()
        assertTrue(!dir.exists())
        assertEquals("Dnes žádné vzpomínky", text(R.id.memory_empty))
    }

    @Test
    fun `morning is at eight`() {
        fun until(now: String) = MemoriesWorker.untilMorning(ZonedDateTime.parse("$now[Europe/Prague]")).toMinutes()
        assertEquals(listOf(60L, 1440L, 480L), listOf("2026-12-25T07:00+01:00", "2026-12-25T08:00+01:00", "2026-12-26T00:00+01:00").map(::until))
        assertEquals(60L * 11, until("2026-03-28T20:00+01:00"))     // the clocks go forward that night
    }
}

class PickGroupsTest : Screens() {
    @Test
    fun `more unnamed groups are put aside at once and brought back`() {
        start()
        val catalog = app.home.link.value!!.catalog
        val all = catalog.groups().map { it.id }
        fun until(what: () -> Boolean) = rule.waitUntil(20_000) { shadowOf(Looper.getMainLooper()).idleFor(Duration.ofMillis(100)); rule.mainClock.advanceTimeBy(20); what() }
        fun sees(text: String) = rule.onAllNodesWithText(text, substring = true).fetchSemanticsNodes().isNotEmpty()
        fun tile(n: Int) = rule.onAllNodes(hasText("Kdo je to?") and hasClickAction())[n]
        ActivityScenario.launch(MainActivity::class.java).use {
            it.onActivity { a -> ViewModelProvider(a)[Model::class.java].pages += Page.Groups }
            until { sees("položek") }
            tile(0).performTouchInput { longClick() }
            until { sees("Skrýt (1)") }
            tile(2).performClick()
            until { sees("Skrýt (2)") }
            shot("sk-vyber", 20)
            tap("Skrýt (2)")
            until { sees("Skryto: 2") && catalog.groups().size == all.size - 2 }
            assertEquals(setOf(all[0], all[2]), catalog.groups(unknown = true).map { it.id }.toSet())
            shot("sk-skryto", 20)
            tap("Vrátit")
            until { catalog.groups().map { it.id } == all && !sees("Skryto:") }
            tap("Vybrat")
            tap("Vše")
            until { sees("Skrýt (${all.size})") }
            it.onActivity { a -> a.onBackPressedDispatcher.onBackPressed() }
            until { sees("Vybrat") && !sees("Skrýt") }      // back only ends the picking
        }
    }
}

class AgesTest : Screens() {
    @Test
    fun `the age is shown, and wrong faces leave a person only after a while`() = FakeStudio().use { studio ->
        server.call("""["person", [90, "Vendula"], {}]""")
        server.call("""["person", [92, "Ema"], {}]""")
        (2013..2018).forEachIndexed { n, y ->
            server.call("""["photo", [${760 + n}], {"taken": "$y-07-1$n 18:30:00", "width": 1920, "height": 1080, "filename": "IMG_${760 + n}.jpg"}]""")
            server.call("""["face", [${910 + n}, [${760 + n}], ${if (n == 5) 92 else 90}, 1], {}]""")
        }
        start()
        val (computer, code) = fromStudioCode(studio.call("code"))!!
        app.home.setStudio(Studio.join(computer, code, "Pixel", "serial"))
        fun at(n: Int) = """"cid": ${760 + n}, "box": [4000, 3000, 1000, 2000], "s": 0"""
        fun merged(n: Int, gap: Double, odd: Boolean) = """{"f": ${910 + n}, "n": 1, ${at(n)}, "gap": $gap, "odd": $odd}"""
        fun item(n: Int, more: String) = """{"person": 90, "face": ${910 + n}, "ids": [${760 + n}], "n": 1, "whole": true, "before": false, "other": 0, "sure": true, "odd": false, "looks": null, "at": {${at(n)}}, "own": {${at(3)}}, "ref": 0, $more}"""
            .let { s -> s.replace(Regex(""""(before|other|looks|ref)": [^,{}]+, (?=.*"\1": )"""), "") }
        studio.call("""{"merged": {"90": [${merged(0, 0.1, true)}, ${merged(1, -0.2, false)}, ${merged(2, 0.0, false)}, ${merged(3, -0.4, false)}, ${merged(4, -0.1, false)}]},
            "check": [{"ready": true, "busy": false, "why": "learn", "done": 0, "of": 9, "at": null, "people": {"90": [0, 5]}, "items": []}, {"ready": true, "busy": true, "why": null, "done": 3, "of": 9, "at": null, "people": {}, "items": []},
            {"ready": true, "busy": false, "why": null, "done": 9, "of": 9, "at": 1.0, "people": {"90": [5, 5], "92": [1, 3]}, "items": [${item(0, """"before": true""")}, ${item(4, """"other": 92, "ref": {${at(5)}}""")}, ${item(2, """"looks": 7.2""")}]}]}""".replace("\n", " "))
        fun until(what: () -> Boolean) = rule.waitUntil(20_000) { shadowOf(Looper.getMainLooper()).idleFor(Duration.ofMillis(100)); rule.mainClock.advanceTimeBy(20); what() }
        fun sees(text: String) = rule.onAllNodesWithText(text, substring = true).fetchSemanticsNodes().isNotEmpty()
        fun press(text: String) = rule.onAllNodes(hasText(text) and hasClickAction()).onFirst().performScrollTo().performClick()
        ActivityScenario.launch(MainActivity::class.java).use {
            lateinit var model: Model
            it.onActivity { a -> model = ViewModelProvider(a)[Model::class.java]; model.belonging.patience = 600_000; model.pages += Page.Photos(Shelf.OfPerson(90), "Vendula") }
            until { sees("Narozeniny") }
            it.onActivity { model.bornOn(90, LocalDate.of(2014, 1, 31)) }
            until { sees("teď ") && sees("3 roky") }
            shot("ve-osoba", 20)
            val photo = app.home.link.value!!.catalog.item(762)!!
            it.onActivity { model.pages += Page.Viewer(listOf(photo), 0, Shelf.Library) }
            until { rule.onAllNodes(hasContentDescription("Kdo je na fotce")).fetchSemanticsNodes().isNotEmpty() }
            rule.onNode(hasContentDescription("Kdo je na fotce")).performClick()
            until { sees("Vendula, 1 rok a 5 měsíců") }
            shot("ve-fotka", 20)

            it.onActivity { model.back(); model.pages += Page.Merged(90, "Vendula") }
            until { sees("před narozením") }
            rule.onAllNodes(hasText("před narozením") and hasClickAction()).onFirst().performClick()
            until { sees("Nepatří sem (1)") }
            shot("ve-obliceje", 20)
            tap("Nepatří sem (1)")
            until { sees("Jen odebrat") && sees("Napoprvé zkus jen jeden") }
            tap("Jen odebrat od osoby Vendula")
            until { sees("Odebírám od osoby Vendula: 1") && !sees("před narozením") }
            shot("ve-vratit", 20)
            tap("Vrátit")
            until { sees("před narozením") }
            assertEquals("[]", studio.call("answers"))

            it.onActivity { model.back(); model.pages += Page.Suspects }
            until { sees("ještě nenaučilo") }
            tap("Začít se učit")
            until { sees("3 z 9") }
            until { sees("Podobá se jinému (1)") }
            shot("ve-kontrola", 20)
            rule.onAllNodes(hasScrollAction()).onFirst().performScrollToNode(hasText("Je to Ema"))
            shot("ve-karta", 20)
            press("Je to Ema")
            until { sees("Přesouvám k osobě Ema: 1") && !sees("Je to Ema") }
            it.onActivity { model.belonging.now() }
            until { studio.call("answers") == """[["start"], ["change", 90, 92, [914]]]""" }
            until { !sees("Přesouvám") && !model.belonging.state.value.moving && !sees("Napoprvé zkus jen jeden") }
            press("Je to Vendula")
            until { "fine" in studio.call("answers") && sees("Označeno jako správné") }
            studio.call("off")
            it.onActivity { model.back() }
            until { sees("Přidat další obličeje") }
            it.onActivity { model.pages += Page.Suspects }
            until { sees("Zkusit znovu") }
            shot("ve-vypnute", 20)
        }
    }
}
