package app.homephotos.core

import java.io.ByteArrayInputStream
import java.io.ByteArrayOutputStream
import java.util.Random
import javax.imageio.ImageIO
import javax.imageio.metadata.IIOMetadataNode
import kotlin.math.abs
import kotlin.test.Test
import kotlin.test.assertEquals
import kotlin.test.assertTrue

class GifTest {
    @Test
    fun `another program reads what was drawn`() {
        val w = 200
        val h = 150
        val random = Random(1)
        val frames = listOf(
            IntArray(w * h) { 0x336699 },                                                               // one color
            IntArray(w * h) { i -> (i % w * 255 / w shl 16) or (i / w * 255 / h shl 8) or 0x40 },      // more colors than fit in
            IntArray(w * h) { random.nextInt(1 shl 24) },                                              // the worst to pack
        )
        val file = ByteArrayOutputStream().also { o -> Gif(o, w, h).apply { frames.forEach { add(it, 350) } }.end() }.toByteArray()
        val reader = ImageIO.getImageReadersByFormatName("gif").next().apply { input = ImageIO.createImageInputStream(ByteArrayInputStream(file)) }
        assertEquals(3, reader.getNumImages(true))
        val control = (reader.getImageMetadata(1).getAsTree("javax_imageio_gif_image_1.0") as IIOMetadataNode)
            .getElementsByTagName("GraphicControlExtension").item(0) as IIOMetadataNode
        assertEquals("35", control.getAttribute("delayTime"))

        val first = reader.read(0)
        assertEquals(listOf(w, h), listOf(first.width, first.height))
        assertTrue((0 until h).all { y -> (0 until w).all { x -> near(first.getRGB(x, y), 0x336699) < 8 } })
        // mixed colors are right on average
        val second = reader.read(1)
        for (y in 0..h - 10 step 10) for (x in 0..w - 10 step 10) for (shift in listOf(16, 8, 0)) {
            fun mean(color: (Int, Int) -> Int) = (0 until 100).sumOf { color(x + it % 10, y + it / 10) shr shift and 255 } / 100
            assertTrue(abs(mean(second::getRGB) - mean { a, b -> frames[1][b * w + a] }) < 6, "$x $y")
        }
        val third = reader.read(2)
        assertTrue((0 until w * h).map { near(third.getRGB(it % w, it / w), frames[2][it]) }.average() < 45)
    }

    private fun near(a: Int, b: Int) = listOf(16, 8, 0).maxOf { abs((a shr it and 255) - (b shr it and 255)) }
}
