package app.homephotos

import app.homephotos.core.Item
import java.time.LocalDate
import kotlin.math.roundToInt

/** How a list of photos is laid out. */
enum class Look(val title: Int) {
    DAYS(R.string.look_days),
    MONTHS(R.string.look_months),
    /** Whole photos in their own shape, in rows of the full width. */
    MOSAIC(R.string.look_mosaic),
    /** One picture for each month. */
    YEARS(R.string.look_years),
}

/** [size] is a position in [SIZES]; [before] is where the overview of years returns to. */
data class View(val look: Look = Look.DAYS, val size: Int = DEFAULT_SIZE, val before: Look = Look.DAYS) {
    fun with(new: Look) = copy(look = new, before = if (new != Look.YEARS) new else if (look == Look.YEARS) before else look)

    /** One step to larger (-1) or smaller (1) pictures. The overview of years lies behind the smallest ones. */
    fun step(by: Int, years: Boolean = true) = when {
        look == Look.YEARS -> if (by < 0) copy(look = before, size = SIZES.lastIndex) else this
        size + by > SIZES.lastIndex -> if (years) with(Look.YEARS) else this
        else -> copy(size = (size + by).coerceAtLeast(0))
    }
}

/** Wanted widths of a thumbnail in dp. */
val SIZES = listOf(400f, 200f, 136f, 102f, 80f, 58f, 41f)
const val DEFAULT_SIZE = 3
const val GAP = 2f

class Tile(val item: Item, val index: Int, val x: Float, val width: Float)
class DayLabel(val day: Long?, val x: Float, val width: Float)
class Month(val day: Long?, val cover: Item, val index: Int, val count: Int)

/** One row of the timeline. Everything is in dp; [day] says where in time it is. */
sealed class Row(val key: String, val day: Long?) {
    class Title(day: Long?, val year: Boolean, val count: Int) : Row("t$day", day)
    class Photos(val tiles: List<Tile>, val height: Float, val labels: List<DayLabel>) :
        Row("p${tiles[0].item.id}", tiles[0].item.day)
    class Months(val months: List<Month>) : Row("m${months[0].day}", months[0].day)
}

val Item.day get() = shot?.let { Math.floorDiv(it, 86400L) }

fun columns(size: Int, width: Float) = maxOf(1, (width / SIZES[size]).roundToInt())

private fun cell(columns: Int, width: Float) = (width - GAP * (columns - 1)) / columns

private fun month(day: Long?) = day?.let { LocalDate.ofEpochDay(it).withDayOfMonth(1).toEpochDay() }

/** Neighbours with the same [key], with the position of the first one in the whole list. */
private inline fun <K> List<Item>.runs(key: (Item) -> K): List<Triple<K, Int, List<Item>>> = buildList {
    var from = 0
    while (from < this@runs.size) {
        val k = key(this@runs[from])
        var to = from + 1
        while (to < this@runs.size && key(this@runs[to]) == k) to++
        add(Triple(k, from, this@runs.subList(from, to)))
        from = to
    }
}

/** Splits photos into rows for a screen [width] dp wide. Without [dated] there are no titles, as in the trash. */
fun arrange(items: List<Item>, view: View, width: Float, dated: Boolean = true): List<Row> {
    val columns = columns(view.size, width)
    if (!dated) return if (view.look == Look.MOSAIC) mosaic(items, 0, SIZES[view.size], width) else grid(items, 0, columns, width)
    val months = items.runs { month(it.day) }
    if (view.look == Look.YEARS) return years(months, width)
    return months.flatMap { (first, from, photos) ->
        listOf(Row.Title(first, year = false, photos.size)) + when {
            view.look == Look.MOSAIC -> mosaic(photos, from, SIZES[view.size], width)
            // names of days would not fit above the smallest pictures
            view.look == Look.DAYS && view.size < 5 && first != null -> days(photos, from, columns, width)
            else -> grid(photos, from, columns, width)
        }
    }
}

private fun grid(photos: List<Item>, from: Int, columns: Int, width: Float, labels: List<DayLabel> = emptyList()): List<Row.Photos> {
    val cell = cell(columns, width)
    return photos.chunked(columns).mapIndexed { n, line ->
        Row.Photos(line.mapIndexed { i, it -> Tile(it, from + n * columns + i, i * (cell + GAP), cell) }, cell, if (n == 0) labels else emptyList())
    }
}

/** Days with a few photos share a row, so that they do not leave most of the screen empty. */
private fun days(photos: List<Item>, from: Int, columns: Int, width: Float): List<Row.Photos> = buildList {
    val cell = cell(columns, width)
    val tiles = mutableListOf<Tile>()
    val labels = mutableListOf<DayLabel>()
    fun flush() {
        if (tiles.isNotEmpty()) add(Row.Photos(tiles.toList(), cell, labels.toList()))
        tiles.clear()
        labels.clear()
    }
    for ((day, at, list) in photos.runs { it.day }) {
        if (tiles.size + list.size > columns) flush()
        if (list.size > columns) {
            addAll(grid(list, from + at, columns, width, listOf(DayLabel(day, 0f, width))))
            continue
        }
        labels += DayLabel(day, tiles.size * (cell + GAP), list.size * (cell + GAP) - GAP)
        list.forEachIndexed { i, it -> tiles += Tile(it, from + at + i, tiles.size * (cell + GAP), cell) }
    }
    flush()
}

private fun mosaic(photos: List<Item>, from: Int, height: Float, width: Float): List<Row.Photos> = buildList {
    var start = 0
    var sum = 0f
    fun flush(end: Int, h: Float) {
        var x = 0f
        add(Row.Photos((start until end).map { n ->
            val w = photos[n].ratio * h
            Tile(photos[n], from + n, x, w).also { x += w + GAP }
        }, h, emptyList()))
        start = end
        sum = 0f
    }
    photos.forEachIndexed { n, it ->
        sum += it.ratio
        val fit = (width - GAP * (n - start)) / sum
        if (fit <= height) flush(n + 1, fit)
    }
    // the last row is not stretched, a single photo would fill the screen
    if (start < photos.size) flush(photos.size, height)
}

private fun years(months: List<Triple<Long?, Int, List<Item>>>, width: Float): List<Row> =
    months.groupBy { (first) -> first?.let { LocalDate.ofEpochDay(it).withDayOfYear(1).toEpochDay() } }.flatMap { (year, list) ->
        listOf(Row.Title(year, year = true, list.sumOf { it.third.size })) + list.map { (first, from, photos) ->
            Month(first, photos.firstOrNull { it.favorite } ?: photos[photos.size / 2], from, photos.size)
        }.chunked(maxOf(3, (width / 136).roundToInt())).map { Row.Months(it) }
    }

/** The row that contains the photo at [index] of the list. */
fun List<Row>.rowOf(index: Int): Int {
    var last = 0
    forEachIndexed { n, r ->
        val first = when (r) {
            is Row.Title -> return@forEachIndexed
            is Row.Photos -> r.tiles[0].index
            is Row.Months -> r.months[0].index
        }
        if (first > index) return last
        last = n
    }
    return last
}

/** Position in the list of the photo in this row that is closest to [x]; null for a title. */
fun Row.indexAt(x: Float, width: Float): Int? = when (this) {
    is Row.Title -> null
    is Row.Photos -> (tiles.lastOrNull { it.x <= x } ?: tiles[0]).index
    is Row.Months -> months[(x / width * maxOf(3, (width / 136).roundToInt())).toInt().coerceIn(0, months.lastIndex)].index
}
