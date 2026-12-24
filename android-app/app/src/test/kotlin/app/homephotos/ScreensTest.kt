package app.homephotos

import android.graphics.Bitmap
import android.graphics.Canvas
import android.view.inspector.WindowInspector
import androidx.compose.ui.test.ExperimentalTestApi
import androidx.compose.ui.test.captureToImage
import androidx.compose.ui.test.hasContentDescription
import androidx.compose.ui.test.hasSetTextAction
import androidx.compose.ui.test.hasText
import androidx.compose.ui.test.hasScrollToIndexAction
import androidx.compose.ui.test.isRoot
import androidx.compose.ui.test.junit4.createEmptyComposeRule
import androidx.compose.ui.test.longClick
import androidx.compose.ui.test.onAllNodesWithText
import androidx.compose.ui.test.onFirst
import androidx.compose.ui.test.onLast
import androidx.compose.ui.test.onNodeWithText
import androidx.compose.ui.test.performClick
import androidx.compose.ui.test.performScrollToNode
import androidx.compose.ui.test.performTextInput
import androidx.compose.ui.test.performTouchInput
import androidx.compose.ui.test.pinch
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.graphics.asAndroidBitmap
import androidx.test.core.app.ActivityScenario
import app.homephotos.core.End
import app.homephotos.core.Filter
import app.homephotos.core.State
import coil3.SingletonImageLoader
import java.io.File
import java.nio.ByteBuffer
import java.time.LocalDate
import kotlin.concurrent.thread
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Before
import org.junit.Rule
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.annotation.Config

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
        media.entries += FakeMedia.Entry(40, "VID_1.mp4", ByteArray(55_000_000) { (it / 7).toByte() }, video = true)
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
            run.join()
            wait("Odesláno: 2")
            shot("k-hotovo")
        }
        assertEquals(4, app.home.link.value!!.backup.counts()[State.MISSING] ?: 0)
    }
}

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
            rule.waitUntilAtLeastOneExists(hasContentDescription("Vytvořit album"), 10_000)
            photo().performClick()
            rule.waitUntilAtLeastOneExists(hasContentDescription("Podrobnosti"), 10_000)
            rule.onNode(hasContentDescription("Podrobnosti")).performClick()
            wait("Fotoaparát")
            window("s-podrobnosti")
        }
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
            wait("Bezpečně na zařízení")
            shot("8-zaloha")
        }
    }
}
