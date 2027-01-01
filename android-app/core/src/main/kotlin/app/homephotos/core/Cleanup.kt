package app.homephotos.core

import java.time.LocalDate
import java.time.ZoneOffset
import kotlin.math.abs
import kotlin.math.max
import kotlin.math.min
import kotlin.math.pow
import kotlin.math.roundToInt
import kotlin.math.sqrt

/**
 * What a photo looks like in a few numbers: which places are brighter than their neighbors (128 bits), the average color, the shape,
 * contrast and sharpness. The same measure as in Monument Studio, computed from the thumbnail.
 */
class Look(val across: Long, val down: Long, val color: Int, val ratio: Double, val contrast: Double, val sharp: Double) {
    /** Number of different bits; [NEVER] when the shape or the color does not match. */
    fun differs(o: Look, tint: Int): Int {
        if (abs(ratio - o.ratio) > 0.03 * ratio) return NEVER
        for (shift in intArrayOf(0, 8, 16)) if (abs((color shr shift and 255) - (o.color shr shift and 255)) > tint) return NEVER
        return (across xor o.across).countOneBits() + (down xor o.down).countOneBits()
    }

    companion object {
        const val NEVER = 128
        private const val N = 9
        private const val TILES = 8

        /** [pixels] are ARGB, row by row. */
        fun of(pixels: IntArray, width: Int, height: Int): Look {
            val gray = FloatArray(pixels.size)
            val cell = DoubleArray(N * N)
            val count = IntArray(N * N)
            var red = 0L
            var green = 0L
            var blue = 0L
            for (y in 0 until height) for (x in 0 until width) {
                val p = pixels[y * width + x]
                val r = p shr 16 and 255
                val g = p shr 8 and 255
                val b = p and 255
                val light = .299f * r + .587f * g + .114f * b
                gray[y * width + x] = light
                val c = y * N / height * N + x * N / width
                cell[c] += light.toDouble()
                count[c]++
                red += r
                green += g
                blue += b
            }
            for (c in cell.indices) cell[c] /= max(1, count[c]).toDouble()
            fun bits(step: Int): Long {
                var out = 0L
                for (y in 0 until 8) for (x in 0 until 8) out = out shl 1 or if (cell[y * N + x + step] > cell[y * N + x]) 1 else 0
                return out
            }
            val mean = cell.average()
            val n = pixels.size.toDouble()
            val color = ((red / n).roundToInt() shl 16) or ((green / n).roundToInt() shl 8) or (blue / n).roundToInt()
            return Look(bits(1), bits(N), color, width.toDouble() / height, sqrt(cell.sumOf { (it - mean).pow(2) } / cell.size), sharpness(gray, width, height))
        }

        /** Part by part: a portrait with a blurred background is all right. */
        private fun sharpness(gray: FloatArray, width: Int, height: Int): Double {
            val out = ArrayList<Double>()
            for (ty in 0 until TILES) for (tx in 0 until TILES) {
                var edges = 0.0
                var sum = 0.0
                var squares = 0.0
                var m = 0
                for (y in max(1, ty * height / TILES) until min(height - 1, (ty + 1) * height / TILES))
                    for (x in max(1, tx * width / TILES) until min(width - 1, (tx + 1) * width / TILES)) {
                        val p = y * width + x
                        val g = gray[p]
                        val l = 4 * g - gray[p - 1] - gray[p + 1] - gray[p - width] - gray[p + width]
                        edges += l * l
                        sum += g
                        squares += g * g
                        m++
                    }
                if (m > 0) out += edges / m / (squares / m - (sum / m).pow(2) + 30)
            }
            out.sortDescending()
            return out.getOrElse((out.size * .1).toInt()) { 0.0 }
        }
    }
}

/**
 * Photos that belong together. The first one is the suggestion what to keep; [extra] are the worse ones that nobody put in an album or favorites.
 * A motion photo is among them only when the kept one has a video as well. Unless it is [sure], copies of a video are from different times and
 * somebody has to see them before choosing.
 */
class Alike(val items: List<Item>, val same: Boolean, val extra: Set<Long>, val sure: Boolean = true)

/**
 * What could be thrown away. [compared] of [comparable] photos have been looked at so far; the rest is known from the catalog. [all] are own photos
 * and videos from the newest and [traits] say what the catalog knows of them. [makers] is what took each of [videos], empty when unknown.
 */
class Suggestions(val copies: List<Alike>, val series: List<Alike>, val blurry: List<Item>, val screenshots: List<Item>, val videos: List<Item>,
                  val sizes: Map<Long, Long>, val compared: Int, val comparable: Int, val all: List<Item>, val makers: Map<Long, String>,
                  val traits: Map<Sign, Set<Long>>)

/**
 * [WHATSAPP] is told by the name of the file, [PLAIN] is a photo without details of a camera. In [NO_FACE] the device found no face, or has not looked yet,
 * and [STRANGER] has only faces without a name. Videos are in neither, the device looks for no faces in them.
 */
enum class Sign { WHATSAPP, PLAIN, NO_FACE, STRANGER }

/**
 * Finds own photos that are the same, alike, blurred or just screenshots. Only photos taken a few seconds from each other are compared, because
 * looking at all of them would keep the device busy for hours; copies from different times are found by Monument Studio. Videos are compared
 * whenever they are from, but only those of the same length and shape. The rules for them are the same as in Studio.
 */
class Cleanup(private val device: Device, private val catalog: Catalog, private val db: Db, private val pause: (Long) -> Unit = Thread::sleep) {
    init {
        db.exec("CREATE TABLE IF NOT EXISTS b_look(id INTEGER PRIMARY KEY, sum TEXT NOT NULL, rv INTEGER NOT NULL, across INTEGER, down INTEGER, color INTEGER, " +
            "ratio REAL, contrast REAL, sharp REAL)")
    }

    private class Photo(val id: Long, val at: Long?, val video: Boolean, val pixels: Long, val size: Long, val sum: String, val version: Long,
                        val screenshot: Boolean, val look: Look?, val seen: Boolean, val moving: Boolean, val name: String, val camera: Long, val maker: String?,
                        val length: Double, val shape: Double, val placed: Boolean)

    /** Years with something to look at, from the newest; [UNDATED] comes last. */
    fun years(): List<Int> = own(null).map { p -> p.at?.let { time(it).year } ?: UNDATED }.distinct().sortedDescending()

    private fun time(wall: Long) = java.time.LocalDateTime.ofEpochSecond(wall, 0, ZoneOffset.UTC)

    private fun own(year: Int?): List<Photo> = everything().of(year)

    private fun List<Photo>.of(year: Int?): List<Photo> {
        if (year == null) return this
        if (year == UNDATED) return filter { it.at == null }
        val from = LocalDate.of(year, 1, 1).atStartOfDay().toEpochSecond(ZoneOffset.UTC)
        val to = LocalDate.of(year + 1, 1, 1).atStartOfDay().toEpochSecond(ZoneOffset.UTC)
        return filter { it.at != null && it.at in from until to }
    }

    private fun everything(): List<Photo> {
        return db.query("SELECT c.id, c.shot, c.type, c.width, c.height, c.filesize, c.checksum, c.rv, c.filename, c.camera_id, l.id, l.across, l.down, l.color, " +
            "l.ratio, l.contrast, l.sharp, m.moving, COALESCE(NULLIF(k.display_name,''), k.model), c.duration, " +
            "(c.location_id>0 OR c.geo_lat<>0 OR c.geo_lon<>0) FROM c_content c LEFT JOIN c_camera k ON k.id=c.camera_id LEFT JOIN b_look l ON l.id=c.id AND l.rv=c.rv AND l.sum=COALESCE(c.checksum,'') " +
            "LEFT JOIN b_motion m ON m.id=c.id AND m.sum=COALESCE(c.checksum,'') " +
            "WHERE c.type>0 AND c.deleted_at IS NULL AND c.user_id=? ORDER BY c.shot, c.id", catalog.me ?: -1) {
            val width = it.long(3) ?: 0
            val height = it.long(4) ?: 0
            val look = it.double(16)?.let { sharp ->
                Look(it.long(11) ?: 0, it.long(12) ?: 0, (it.long(13) ?: 0).toInt(), it.double(14) ?: 1.0, it.double(15) ?: 0.0, sharp)
            }
            Photo(it.long(0)!!, it.long(1), it.long(2) == 2L, width * height, it.long(5) ?: 0, it.text(6).orEmpty(), it.long(7) ?: 0,
                screenshot(it.text(8).orEmpty(), it.long(9) ?: 0, width, height), look, it.long(10) != null, it.long(17) == 1L,
                it.text(8).orEmpty(), it.long(9) ?: 0, it.text(18)?.ifEmpty { null },
                it.double(19) ?: 0.0, if (min(width, height) > 0) max(width, height).toDouble() / min(width, height) else 0.0, it.long(20) == 1L)
        }
    }

    private fun near(photos: List<Photo>): List<Photo> {
        val list = photos.filter { !it.video && it.at != null }
        return list.filterIndexed { i, p -> i > 0 && p.at!! - list[i - 1].at!! <= GAP || i < list.lastIndex && list[i + 1].at!! - p.at!! <= GAP }
    }

    /** Pairs of videos that may be one: as long and of the same shape. A turned one may have its sides swapped in the catalog. */
    private fun twins(photos: List<Photo>): List<Pair<Photo, Photo>> {
        val list = photos.filter { it.video && it.length > 0 }.sortedWith(compareBy({ it.length }, { it.id }))
        return list.flatMapIndexed { i, a ->
            list.subList(i + 1, list.size).takeWhile { it.length - a.length <= TWIN_LENGTH }
                .filter { a.shape == 0.0 || it.shape == 0.0 || abs(a.shape - it.shape) <= 0.03 * a.shape }.map { a to it }
        }
    }

    /** The checksum of a video is sometimes made of its name and size only, so these decide as well. */
    private fun same(a: Photo, b: Photo) = a.sum.isNotEmpty() && a.sum == b.sum || a.name.isNotEmpty() && a.size > 0 && a.name == b.name && a.size == b.size

    /** Two videos of one length from one place can't begin while the other one is still being taken, so those that do are one. */
    private fun together(a: Photo, b: Photo) = a.at != null && b.at != null && abs(a.at - b.at) <= min(GAP.toDouble(), min(a.length, b.length) / 2)

    private fun oneClip(a: Photo, b: Photo): Boolean {
        val x = a.look ?: return false
        val y = b.look ?: return false
        if (together(a, b)) return x.differs(y, 16) <= COPY_BITS
        val named = a.name.substringBeforeLast('.').trim().lowercase().let { it.isNotEmpty() && it == b.name.substringBeforeLast('.').trim().lowercase() }
        return min(x.contrast, y.contrast) >= (if (named) NAME_CONTRAST else FAR_CONTRAST) && x.differs(y, 16) <= FAR_BITS
    }

    /** What has to be looked at: videos that may be there twice, which are few, come first. */
    private fun comparable(year: Int?): List<Photo> = everything().let { all -> watched(twins(all), all.of(year)) + near(all.of(year)).asReversed() }

    private fun watched(twins: List<Pair<Photo, Photo>>, here: List<Photo>): List<Photo> {
        val ids = here.map { it.id }.toHashSet()
        return twins.filter { (a, b) -> !same(a, b) && (a.id in ids || b.id in ids) }.flatMap { it.toList() }.distinctBy { it.id }
    }

    /**
     * Looks at the photos that were not compared yet, from the newest, one at a time and resting as long as each of them took.
     * [cached] gives a thumbnail that is already in the phone, [open] its pixels. What is done stays done. A failure ends it.
     */
    fun compare(year: Int?, cached: (Long, Long) -> ByteArray?, stop: () -> Boolean, progress: (Int, Int) -> Unit, open: (ByteArray) -> Pixels?) {
        val near = comparable(year)
        val todo = near.filter { !it.seen }
        for ((n, p) in todo.withIndex()) {
            if (stop()) return
            progress(near.size - todo.size + n, near.size)
            val began = System.nanoTime()
            val here = cached(p.id, p.version)
            val jpeg = here ?: try {
                device.bytes("content/${p.id}?size=tn&format=jpeg").bytes
            } catch (e: DeviceException) {
                if (e.status !in 400..499) throw e
                null        // this one has no thumbnail
            }
            val look = jpeg?.let(open)?.let { Look.of(it.argb, it.width, it.height) }
            db.exec("INSERT OR REPLACE INTO b_look VALUES(?,?,?,?,?,?,?,?,?)", p.id, p.sum, p.version, look?.across, look?.down, look?.color?.toLong(),
                look?.ratio, look?.contrast, look?.sharp)
            if (here == null) pause(((System.nanoTime() - began) / 1_000_000).coerceIn(100, 5000))
        }
        progress(near.size, near.size)
    }

    class Pixels(val argb: IntArray, val width: Int, val height: Int)

    fun suggestions(year: Int?): Suggestions {
        val every = everything()
        val all = every.of(year)
        val items = catalog.items(Shelf.Library).associateBy { it.id }
        val inAlbum = db.query("SELECT DISTINCT ac.content_id FROM c_albumcontent ac JOIN c_album a ON a.id=ac.album_id") { it.long(0) }.toHashSet()
        fun kept(p: Photo) = p.id in inAlbum || items[p.id]?.favorite == true
        fun alike(group: List<Photo>): Alike {
            val videos = group.filter { it.moving }.map { it.sum }.toSet()      // the same file has the same video
            val big = group.maxOf { it.pixels }
            // in an album or a favorite, not a reduced copy, with a video inside, then larger and sharper
            val sorted = group.sortedWith(compareBy<Photo>({ !kept(it) }, { it.pixels < big / 2 }, { it.sum !in videos }, { -it.pixels }, { -(it.look?.sharp ?: 0.0) }, { -it.size }, { it.id }))
            return Alike(sorted.mapNotNull { items[it.id] }, group.map { it.sum.ifEmpty { "${it.id}" } }.distinct().size == 1,
                sorted.drop(1).filter { !kept(it) && (it.sum !in videos || sorted[0].sum in videos) }.map { it.id }.toSet())
        }

        /** The one with the best picture stays. What would take the only date or place with it is not offered. */
        fun clips(group: List<Photo>): Alike {
            val big = group.maxOf { it.pixels }
            val sorted = group.sortedWith(compareBy<Photo>({ !kept(it) }, { it.pixels < big / 2 }, { -it.pixels }, { -it.size }, { it.at == null }, { it.id }))
            val best = sorted[0]
            val same = sorted.all { same(best, it) }
            return Alike(sorted.mapNotNull { items[it.id] }, same,
                sorted.drop(1).filter { !kept(it) && (best.at != null || it.at == null) && (best.placed || !it.placed) }.map { it.id }.toSet(),
                same || sorted.all { a -> sorted.all { together(a, it) } })
        }

        val photos = all.filter { !it.video && it.look != null && it.at != null }
        val groupOf = HashMap<Long, MutableList<Photo>>()
        for (g in groups(photos, COPY_BITS, 16)) g.forEach { groupOf[it.id] = g }
        // the same files belong together even when nobody has looked at them yet
        for (same in all.filter { it.sum.isNotEmpty() }.groupBy { it.sum }.values) {
            if (same.size < 2) continue
            val whole = same.flatMap { groupOf[it.id] ?: listOf(it) }.distinct().toMutableList()
            whole.forEach { groupOf[it.id] = whole }
        }
        val twins = twins(every)
        for ((a, b) in twins) {
            val one = groupOf[a.id] ?: listOf(a)
            if (one.any { it.id == b.id } || !same(a, b) && !oneClip(a, b)) continue
            val whole = (one + (groupOf[b.id] ?: listOf(b))).toMutableList()
            whole.forEach { groupOf[it.id] = whole }
        }
        val copies = groupOf.values.distinctBy { System.identityHashCode(it) }.filter { it.size > 1 }
        val inside = HashMap<Long, Int>()
        copies.forEachIndexed { n, g -> g.forEach { inside[it.id] = n } }
        // a series that is whole among the copies would only repeat them
        val series = groups(photos, SERIES_BITS, 40).filter { g -> g.size > 1 && g.map { inside[it.id]?.toLong() ?: -it.id - 1 }.distinct().size > 1 }
        val here = all.map { it.id }.toHashSet()
        fun List<List<Photo>>.shown() = map { g -> g to if (g[0].video) clips(g) else alike(g) }.filter { (_, a) -> a.items.size > 1 && a.items[0].id in here }
            .sortedByDescending { (g, a) -> g.sumOf { it.size } - (g.find { it.id == a.items[0].id }?.size ?: 0) }.map { it.second }
        val near = near(all) + watched(twins, all)
        return Suggestions(copies.shown(), series.shown(),
            photos.filter { it.look!!.sharp < BLUR && !it.screenshot }.sortedBy { it.look!!.sharp }.mapNotNull { items[it.id] },
            all.filter { it.screenshot && !it.video }.asReversed().mapNotNull { items[it.id] },
            all.filter { it.video }.sortedByDescending { it.size }.mapNotNull { items[it.id] },
            all.associate { it.id to it.size }, near.count { it.seen }, near.size,
            all.asReversed().mapNotNull { items[it.id] }, Makers.of(every.map { Makers.Shot(it.id, it.video, it.name, it.maker, it.at) }), traits(all))
    }

    private fun traits(all: List<Photo>): Map<Sign, Set<Long>> {
        val named = db.query("SELECT DISTINCT w.photo FROM $WHO w JOIN c_person p ON p.id=w.person AND p.name<>''") { it.long(0)!! }.toHashSet()
        val faces = db.query("SELECT DISTINCT content_id FROM c_facecontent") { it.long(0)!! }.toHashSet()
        fun ids(which: (Photo) -> Boolean) = all.filter(which).map { it.id }.toSet()
        return mapOf(Sign.WHATSAPP to ids { Makers.WHATSAPP.containsMatchIn(it.name) }, Sign.PLAIN to ids { !it.video && it.camera == 0L },
            Sign.NO_FACE to ids { !it.video && it.id !in named && it.id !in faces }, Sign.STRANGER to ids { !it.video && it.id !in named && it.id in faces })
    }

    /** Photos of one moment that look like the first of them, not one like another, otherwise a series would go on and on. */
    private fun groups(photos: List<Photo>, bits: Int, tint: Int): List<MutableList<Photo>> {
        var open = emptyList<MutableList<Photo>>()
        val out = ArrayList<MutableList<Photo>>()
        for (p in photos) {
            open = open.filter { p.at!! - it.last().at!! <= GAP }
            val best = open.minByOrNull { it[0].look!!.differs(p.look!!, tint) }
            if (best != null && best[0].look!!.differs(p.look!!, tint) <= bits) best += p
            else mutableListOf(p).let { out += it; open = open + listOf(it) }
        }
        return out
    }

    companion object {
        /** In place of a year: photos without a date. */
        const val UNDATED = 0
        private const val GAP = 10
        private const val COPY_BITS = 8
        private const val SERIES_BITS = 26
        private const val TWIN_LENGTH = 0.3     // seconds
        private const val FAR_BITS = 4
        private const val FAR_CONTRAST = 18
        private const val NAME_CONTRAST = 8
        private const val BLUR = 0.2
        private val SHOT = Regex("screen[ _-]?(shot|record|cap)|sn[ií]mek[ _-]obrazovky|z[aá]znam[ _-]obrazovky", RegexOption.IGNORE_CASE)

        internal fun screenshot(name: String, camera: Long, width: Long, height: Long) =
            SHOT.containsMatchIn(java.text.Normalizer.normalize(name, java.text.Normalizer.Form.NFC)) ||
                name.endsWith(".png", ignoreCase = true) && camera == 0L && width > 0 && height > 1.7 * width
    }
}
