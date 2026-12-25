package app.homephotos.core

import kotlin.math.abs
import kotlin.test.Test
import kotlin.test.assertEquals
import kotlin.test.assertTrue

class CollageTest {
    private val wide = 4f / 3
    private val tall = 3f / 4

    @Test
    fun `photos cover the whole sheet and little is cut off`() {
        val sets = listOf(listOf(wide, wide), listOf(wide, tall, tall), List(4) { wide }, listOf(wide, tall, wide, tall, wide), List(9) { if (it % 2 == 0) tall else wide })
        for (ratios in sets) for (aspect in listOf(1f, 0.8f, 16f / 9, 9f / 16)) {
            val all = Collage.layouts(ratios, aspect)
            assertTrue(all.isNotEmpty() && all.size <= 6)
            for (places in all) {
                assertEquals(ratios.size, places.size)
                assertEquals(1f, places.map { it.width * it.height }.sum(), 0.001f)
                assertTrue(places.all { it.x >= 0 && it.y >= 0 && it.x + it.width < 1.001f && it.y + it.height < 1.001f })
                for ((i, a) in places.withIndex()) for (b in places.drop(i + 1))        // nothing lies over another
                    assertTrue(a.x + a.width <= b.x + .001f || b.x + b.width <= a.x + .001f || a.y + a.height <= b.y + .001f || b.y + b.height <= a.y + .001f)
            }
            val kept = all[0].mapIndexed { i, b -> Collage.crop(ratios[i], b.width * aspect / b.height, .5f, .5f).run { width * height } }
            assertTrue(kept.min() > 0.5f, "$ratios on $aspect: ${kept.min()}")
        }
        // two lying photos on a square go under each other, two standing ones side by side
        assertTrue(Collage.layouts(listOf(wide, wide), 1f)[0].all { it.width > 0.99f })
        assertTrue(Collage.layouts(listOf(tall, tall), 1f)[0].all { it.height > 0.99f })
    }

    @Test
    fun `the cut keeps to the faces and inside the photo`() {
        Collage.crop(2f, 1f, 0.6f, 0.5f).run { assertTrue(abs(x - 0.35f) < .001f && width == .5f && y == 0f && height == 1f) }
        assertEquals(.5f, Collage.crop(2f, 1f, 0.95f, 0.5f).x)
        assertEquals(0f, Collage.crop(.5f, 1f, 0.5f, 0.1f).y)
    }
}
