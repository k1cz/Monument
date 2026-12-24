package app.homephotos

import android.graphics.Bitmap
import androidx.compose.ui.test.ExperimentalTestApi
import androidx.compose.ui.test.captureToImage
import androidx.compose.ui.test.hasContentDescription
import androidx.compose.ui.test.hasText
import androidx.compose.ui.test.isRoot
import androidx.compose.ui.test.junit4.createEmptyComposeRule
import androidx.compose.ui.test.longClick
import androidx.compose.ui.test.onAllNodesWithText
import androidx.compose.ui.test.onFirst
import androidx.compose.ui.test.onLast
import androidx.compose.ui.test.onNodeWithText
import androidx.compose.ui.test.performClick
import androidx.compose.ui.test.performTouchInput
import androidx.compose.ui.graphics.asAndroidBitmap
import androidx.test.core.app.ActivityScenario
import java.io.File
import org.junit.After
import org.junit.Rule
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.annotation.Config

/** Walks through the app against the fake device and leaves pictures of the screens in build/shots. */
@OptIn(ExperimentalTestApi::class)
@RunWith(RobolectricTestRunner::class)
@Config(qualifiers = "cs-rCZ-w411dp-h860dp-xhdpi")
class ScreensTest {
    @get:Rule val rule = createEmptyComposeRule()
    private val server = FakeServer(photos = 600)

    @After
    fun close() = server.close()

    private fun shot(name: String) {
        repeat(8) {     // pictures come from the network
            rule.waitForIdle()
            Thread.sleep(200)
        }
        val dir = File(System.getProperty("shots")!!).apply { mkdirs() }
        fun capture() = rule.onAllNodes(isRoot()).onLast().captureToImage().asAndroidBitmap()
        repeat(3) { capture(); Thread.sleep(100) }      // pictures fade in, and here only a capture draws the next frame
        val image = capture()
        dir.resolve("$name.png").outputStream().use { image.compress(Bitmap.CompressFormat.PNG, 100, it) }
    }

    private fun wait(text: String) = rule.waitUntilAtLeastOneExists(hasText(text, substring = true), 10_000)
    private fun tap(text: String) = rule.onAllNodesWithText(text).onFirst().performClick()
    private fun photo() = rule.onAllNodes(hasContentDescription("IMG_", substring = true)).onFirst()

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
