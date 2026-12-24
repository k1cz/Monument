package app.homephotos

import app.homephotos.core.Item
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Test

class TimelineTest {
    private val width = 411f
    private var id = 0L

    /** [count] photos taken on one day, given as the number of days since 1970. */
    private fun day(day: Long?, count: Int, ratio: Float = 1f) = List(count) { Item(++id, day?.let { d -> d * 86400 + 100 }, false, 0, "$id", 0, false, true, ratio) }
    private fun photos(rows: List<Row>) = rows.filterIsInstance<Row.Photos>()

    @Test
    fun `every photo is there once and in order in all layouts and sizes`() {
        val items = day(20000, 3) + day(19999, 9) + day(19998, 1) + day(19900, 2, 2f) + day(19400, 30, 0.7f) + day(null, 5)
        for (look in Look.entries - Look.YEARS) for (size in SIZES.indices) for (dated in listOf(true, false)) for (w in listOf(320f, 411f, 900f)) {
            val rows = arrange(items, View(look, size), w, dated)
            assertEquals(items.indices.toList(), photos(rows).flatMap { r -> r.tiles.map { it.index } })
            assertTrue(photos(rows).all { r -> r.tiles.last().let { it.x + it.width } <= w + 0.5f })
            assertEquals(rows.size, rows.map { it.key }.distinct().size)
            for (n in listOf(0, 13, items.lastIndex)) assertTrue((rows[rows.rowOf(n)] as Row.Photos).tiles.any { it.index == n })
        }
    }

    @Test
    fun `short days share a row and long ones do not`() {
        val rows = photos(arrange(day(20000, 1) + day(19999, 2) + day(19998, 1) + day(19997, 6), View(), width))
        assertEquals(listOf(4, 4, 2), rows.map { it.tiles.size })
        assertEquals(listOf(20000L, 19999L, 19998L), rows[0].labels.map { it.day })
        assertEquals(listOf(1, 0), rows.drop(1).map { it.labels.size })
    }

    @Test
    fun `mosaic fills the width and does not blow up the last row`() {
        val rows = photos(arrange(day(20000, 7, 1.5f), View(Look.MOSAIC), width))
        assertTrue(rows.dropLast(1).all { r -> kotlin.math.abs(r.tiles.last().let { it.x + it.width } - width) < 0.5f })
        assertTrue(rows.last().height <= SIZES[DEFAULT_SIZE])
    }

    @Test
    fun `overview of years has a picture for every month`() {
        val rows = arrange(day(20000, 3) + day(19990, 2) + day(19500, 1) + day(null, 4), View(Look.YEARS), width)
        val months = rows.filterIsInstance<Row.Months>().flatMap { it.months }
        assertEquals(10, months.sumOf { it.count })
        assertEquals(rows.count { it is Row.Title }, 3)
        assertEquals(null, months.last().day)
    }

    @Test
    fun `steps go from the largest photos to the overview and back`() {
        var view = View(Look.MOSAIC, 0)
        assertEquals(view, view.step(-1))
        repeat(SIZES.size) { view = view.step(1) }
        assertEquals(Look.YEARS, view.look)
        assertEquals(view, view.step(1))
        assertEquals(View(Look.MOSAIC, SIZES.lastIndex, Look.MOSAIC), view.step(-1))
    }

    @Test
    fun `large library is laid out quickly`() {
        val items = (0 until 80_000).map { Item(it + 1L, 1_700_000_000L - it * 7000L, false, 0, "a", 0, false, true, 1.3f) }
        arrange(items, View(), width)
        val began = System.nanoTime()
        Look.entries.forEach { arrange(items, View(it, 6), width) }
        assertTrue((System.nanoTime() - began) / 1_000_000 < 1500)
    }
}
