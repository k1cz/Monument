package app.homephotos.core

import kotlin.math.abs
import kotlin.math.ln

/** Places photos on one sheet in rows or in columns so that as little as possible is cut off. */
object Collage {
    const val MOST = 9
    private const val ROW = 4
    private const val OFFERED = 6

    private class Sheet(val places: List<Box>, val loss: Float)

    /**
     * Ways to put photos with these [ratios] of width to height on a sheet with the [aspect] of width to height, from the best one. Each has
     * the places of the photos in their order, in parts of the sheet.
     */
    fun layouts(ratios: List<Float>, aspect: Float): List<List<Box>> {
        if (ratios.isEmpty()) return emptyList()
        val across = splits(ratios.size).map { rows(ratios, it, aspect) }
        // columns are rows of a sheet laid on its side
        val down = splits(ratios.size).map { s ->
            rows(ratios.map { 1 / it }, s, 1 / aspect).let { sheet -> Sheet(sheet.places.map { Box(it.y, it.x, it.height, it.width) }, sheet.loss) }
        }
        return (across + down).sortedBy { it.loss }.map { it.places }.distinctBy { l -> l.map { b -> listOf(b.x, b.y, b.width).map { (it * 100).toInt() } } }.take(OFFERED)
    }

    /** All ways to divide the photos to groups that follow one another. */
    private fun splits(n: Int): List<List<Int>> =
        if (n == 0) listOf(emptyList()) else (1..minOf(n, ROW)).flatMap { first -> splits(n - first).map { listOf(first) + it } }

    private fun rows(ratios: List<Float>, split: List<Int>, aspect: Float): Sheet {
        var from = 0
        val rows = split.map { n -> ratios.subList(from, from + n).also { from += n } }
        val heights = rows.map { 1 / it.sum() }         // of a row as wide as the sheet with nothing cut off
        val total = heights.sum()
        var y = 0f
        val places = rows.zip(heights).flatMap { (row, h) ->
            val height = h / total
            var x = 0f
            row.map { r -> Box(x, y, r / row.sum(), height).also { x += it.width } }.also { y += height }
        }
        val areas = places.map { it.width * it.height }
        // a photo much smaller than the others looks like a mistake
        return Sheet(places, abs(ln(total * aspect)) + 0.2f * ln(areas.max() / areas.min()))
    }

    /** Which part of a photo with the [ratio] fills a place with the ratio [place], with ([x], [y]) as near to its middle as it goes. */
    fun crop(ratio: Float, place: Float, x: Float, y: Float): Box {
        val w = minOf(1f, place / ratio)
        val h = minOf(1f, ratio / place)
        return Box((x - w / 2).coerceIn(0f, 1 - w), (y - h / 2).coerceIn(0f, 1 - h), w, h)
    }
}
