package app.homephotos.core

import java.text.Collator
import java.text.Normalizer
import java.time.LocalDate
import java.time.ZoneOffset
import java.util.Locale
import kotlin.math.abs
import kotlin.math.cos
import kotlin.math.floor
import kotlin.math.hypot
import kotlin.math.roundToInt

/** What to look for. Within one property any of the values is enough (people can be asked for all together), properties add up. */
data class Filter(
    val text: String = "",
    val people: Set<Long> = emptySet(),
    val together: Boolean = true,
    val countries: Set<String> = emptySet(),
    val places: Set<Place> = emptySet(),
    val things: Set<String> = emptySet(),
    val cameras: Set<Long> = emptySet(),
    val first: LocalDate? = null,
    val last: LocalDate? = null,
    val traits: Set<Trait> = emptySet(),
    val area: Area? = null,
) {
    val empty get() = this == Filter(together = together)
}

enum class Trait { VIDEO, PHOTO, FAVORITE, NO_ALBUM, NO_PLACE, NO_DATE, MINE, OTHERS }

data class Place(val country: String, val town: String)
data class Option<T>(val value: T, val name: String, val count: Int)

/** What the photos can be narrowed to, each with the number of photos it would give. */
class Options(val people: List<Option<Long>>, val countries: List<Option<String>>, val places: List<Option<Place>>, val things: List<Option<String>>,
              val cameras: List<Option<Long>>, val years: List<Option<Int>>, val traits: List<Option<Trait>>)

class Found(val items: List<Item>, val options: Options)

/** Days spent away from home. [id] is the first of them, [name] is what the user calls it. */
data class Trip(val id: Long, val first: LocalDate, val last: LocalDate, val place: Place?, val cover: Item, val items: List<Item>, val name: String? = null)

/**
 * Searching, memories and trips. Everything is worked out in the phone from the copy of the catalog, the device is not asked.
 * [locale] says in which language places and things are named.
 */
class Library(private val catalog: Catalog, private val db: Db, private val locale: () -> Locale = Locale::getDefault) {
    /** What is known about a photo besides [Item]. */
    private class Facts(val place: Int, val spot: Spot?, val camera: Long, val things: IntArray, val people: LongArray, val album: Boolean, val words: String)

    private class Index(val stamp: List<Any?>, val items: List<Item>, val facts: Array<Facts>, val places: List<Place>, val placeWords: List<String>,
                        val things: List<String>, val thingWords: List<String>, val cameras: Map<Long, String>, val people: Map<Long, String>) {
        val at by lazy { items.withIndex().associate { it.value.id to it.index } }
        val trips by lazy { findTrips(this) }
    }

    private var index: Index? = null
    private val choices = TripChoices(db)

    @Synchronized
    private fun index(): Index {
        val stamp = catalog.stamp + locale()
        index?.takeIf { it.stamp == stamp }?.let { return it }
        return build(stamp).also { index = it }
    }

    // ---- building ----
    private fun build(stamp: List<Any?>): Index {
        val items = catalog.items(Shelf.Library)
        val at = HashMap<Long, Int>(items.size * 2)
        items.forEachIndexed { i, item -> at[item.id] = i }

        val rows = db.query("SELECT id, location_id, geo_lat, geo_lon, camera_id FROM c_content WHERE type>0 AND deleted_at IS NULL") {
            Raw(it.long(0)!!, it.long(1), spot(it.double(2), it.double(3)), it.long(4) ?: -1)
        }.associateBy { it.id }
        val places = ArrayList<Place>()
        val placeWords = ArrayList<StringBuilder>()
        val placeOf = places(rows.values, places, placeWords)

        val czech = locale().language == "cs"
        val names = db.query("SELECT id, name FROM c_tag") { it.long(0)!! to it.text(1).orEmpty() }.toMap()
        // two of the device's words can mean the same thing: "bike" and "bicycle"
        val shown = names.mapValues { (id, n) -> (if (czech) CZECH[n.lowercase()] else null) ?: n.ifEmpty { "$id" } }
        val things = shown.values.distinct()
        val thingNo = things.withIndex().associate { it.value to it.index }
        val thingWords = MutableList(things.size) { words(things[it]) }
        for ((id, n) in names) thingNo.getValue(shown.getValue(id)).let { thingWords[it] += " " + words(n) }

        val tagged = arrayOfNulls<MutableSet<Int>>(items.size)
        db.query("SELECT content_id, tag_id FROM c_tagcontent") { (it.long(0) ?: -1) to (it.long(1) ?: -1) }.forEach { (c, t) ->
            val i = at[c] ?: return@forEach
            val n = shown[t]?.let(thingNo::get) ?: return@forEach
            (tagged[i] ?: HashSet<Int>(4).also { tagged[i] = it }) += n
        }
        val people = catalog.people().associate { it.id to it.name }
        val faces = arrayOfNulls<MutableSet<Long>>(items.size)
        db.query("SELECT photo, person FROM $WHO") {
            (it.long(0) ?: -1) to (it.long(1) ?: -1)
        }.forEach { (c, p) ->
            val i = at[c] ?: return@forEach
            if (p in people) (faces[i] ?: HashSet<Long>(4).also { faces[i] = it }) += p
        }
        val inAlbum = db.query("SELECT DISTINCT ac.content_id FROM c_albumcontent ac JOIN c_album a ON a.id=ac.album_id") { it.long(0) }.toHashSet()
        val cameras = db.query("SELECT id, COALESCE(display_name, model) FROM c_camera") { it.long(0)!! to it.text(1).orEmpty() }
            .filter { it.second.isNotBlank() }.toMap()
        val facts = Array(items.size) { i ->
            val raw = rows[items[i].id]
            Facts(placeOf[items[i].id] ?: -1, raw?.spot, raw?.camera ?: -1, tagged[i]?.toIntArray() ?: NOTHING, faces[i]?.toLongArray() ?: NOBODY,
                items[i].id in inAlbum, words(items[i].name))
        }
        return Index(stamp, items, facts, places, placeWords.map { it.toString() }, things, thingWords, cameras, people)
    }

    private class Raw(val id: Long, val location: Long?, val spot: Spot?, val camera: Long)

    private fun spot(lat: Double?, lon: Double?): Spot? {
        if (lat == null || lon == null || lat !in -85.0..85.0 || lon !in -180.0..180.0) return null
        return if (abs(lat) < 0.01 && abs(lon) < 0.01) null else Spot(lat, lon)     // cameras without a signal write 0,0
    }

    /** Fills [places] and returns which photo is where. A photo the device found no name for gets the one of the nearest within 3 km. */
    private fun places(rows: Collection<Raw>, places: MutableList<Place>, search: MutableList<StringBuilder>): Map<Long, Int> {
        val names = HashMap<Pair<Long, Long>, MutableList<Pair<String, String>>>()
        db.query("SELECT type, record_id, language, string FROM c_translation") {
            Triple(it.long(0) ?: 0, it.long(1) ?: 0, it.text(2).orEmpty() to it.text(3).orEmpty())
        }.forEach { (type, id, name) -> if (name.second.isNotBlank()) names.getOrPut(type to id) { ArrayList(2) } += name }
        fun all(type: Long, id: Long?) = id?.let { names[type to it] }.orEmpty()
        val language = locale().language
        fun one(list: List<Pair<String, String>>) =
            (list.find { it.first == language } ?: list.find { it.first == "en" } ?: list.firstOrNull())?.second

        val known = HashMap<Place, Int>()
        val ofLocation = HashMap<Long, Int>()
        db.query("SELECT id, name, district, city_id, county_id, state_id, country_id FROM c_location") {
            val own = listOfNotNull(it.text(1), it.text(2)).filter(String::isNotBlank)
            val city = all(1, it.long(3))
            val county = all(2, it.long(4))
            val state = all(3, it.long(5))
            val country = all(4, it.long(6))
            val place = Place(country(country.find { c -> c.first == "en" }?.second ?: one(country)).orEmpty(),
                one(city) ?: own.lastOrNull() ?: one(county) ?: one(state) ?: "")
            val n = known.getOrPut(place) {
                places += place
                search += StringBuilder(words(place.country + " " + place.town))
                places.lastIndex
            }
            ofLocation[it.long(0)!!] = n
            val more = words((own + (city + county + state + country).map { c -> c.second }).distinct().joinToString(" "))
            if (more.isNotEmpty() && more !in search[n]) search[n].append(' ').append(more)
        }

        val out = HashMap<Long, Int>(rows.size * 2)
        val grid = HashMap<Pair<Int, Int>, HashMap<Pair<Double, Double>, Int>>()
        fun cell(s: Spot) = floor(s.lat / 0.03).toInt() to floor(s.lon / 0.05).toInt()
        val unnamed = ArrayList<Raw>()
        for (r in rows) {
            val n = r.location?.let(ofLocation::get)
            if (n != null) {
                out[r.id] = n
                // thousands of photos are taken within a few steps at home, one point for a hundredth of a degree is enough
                r.spot?.let { s ->
                    val rough = Spot((s.lat * 100).roundToInt() / 100.0, (s.lon * 100).roundToInt() / 100.0)
                    grid.getOrPut(cell(rough)) { HashMap() }[rough.lat to rough.lon] = n
                }
            } else if (r.spot != null) unnamed += r
        }
        val seen = HashMap<Pair<Int, Int>, Int?>()
        for (r in unnamed) {
            val s = r.spot!!
            val n = seen.getOrPut((s.lat * 1000).roundToInt() to (s.lon * 1000).roundToInt()) {
                val (y, x) = cell(s)
                var best = 3.0
                var found = -1
                for (dy in -1..1) for (dx in -1..1) grid[y + dy to x + dx]?.forEach { (p, place) ->
                    val d = distance(s, Spot(p.first, p.second))
                    if (d <= best) {
                        best = d
                        found = place
                    }
                }
                found
            }
            if (n != null && n >= 0) out[r.id] = n
        }
        return out
    }

    /** The device names countries in English. */
    private fun country(english: String?): String? {
        val code = OTHER_NAMES[english] ?: COUNTRIES[english] ?: return english
        return Locale.Builder().setRegion(code).build().getDisplayCountry(locale())
    }

    // ---- questions ----
    fun place(id: Long): Place? = index().run { at[id]?.let { facts[it].place }?.let(places::getOrNull) }
    fun spot(id: Long): Spot? = index().run { at[id]?.let { facts[it].spot } }
    fun things(id: Long): List<String> = index().run { at[id]?.let { i -> facts[i].things.map { things[it] }.sorted() } }.orEmpty()

    /** What of it belongs on the map, from the newest. */
    fun points(filter: Filter): List<Point> {
        val items = find(filter).items
        return index().run { items.mapNotNull { i -> at[i.id]?.let { n -> facts[n].spot?.let { Point(i, it, places.getOrNull(facts[n].place)) } } } }
    }

    fun items(shelf: Shelf): List<Item> = when (shelf) {
        is Shelf.Matching -> find(shelf.filter).items
        is Shelf.Memories -> memories(shelf.day)
        is Shelf.Picked -> picked(shelf)
        is Shelf.OfTrip -> trips().find { it.id == shelf.id }?.items.orEmpty()
        else -> catalog.items(shelf)
    }

    private fun picked(shelf: Shelf.Picked): List<Item> {
        if (shelf.ids.isEmpty()) return emptyList()
        val fits = find(shelf.filter).items.filter { shelf.years.isEmpty() || it.date?.year in shelf.years }
        if (!shelf.ranked) return shelf.ids.toHashSet().let { ids -> fits.filter { it.id in ids } }
        val byId = fits.associateBy { it.id }
        return shelf.ids.mapNotNull(byId::get).take(Shelf.Picked.MOST)
    }

    /** Photos taken on this day, the one before and the one after, in earlier years. */
    fun memories(day: LocalDate): List<Item> {
        val near = (-1L..1L).map { day.plusDays(it) }.map { it.monthValue to it.dayOfMonth }.toSet()
        return index().items.filter { i -> i.date?.let { it.year < day.year && (it.monthValue to it.dayOfMonth) in near } == true }
    }

    /**
     * At most [most] photos to remember on that day, from as many years as possible and favorites first. A day without any gets one of the
     * favorites, another one every day.
     */
    fun picks(day: LocalDate, most: Int): List<Item> {
        val years = memories(day).filter { !it.video }.groupBy { it.date!!.year }.toSortedMap(reverseOrder()).values.map { all ->
            val stars = all.filter { it.favorite }
            stars + (all - stars.toSet()).let { it.drop(it.size / 2) + it.take(it.size / 2) }      // the first ones of a day are seldom the best
        }
        val picked = (0 until most).flatMap { n -> years.mapNotNull { it.getOrNull(n) } }.take(most)
        if (picked.isNotEmpty()) return picked
        val stars = index().items.filter { it.favorite && !it.video && it.date != null }
        return if (stars.isEmpty()) emptyList() else listOf(stars[Math.floorMod(day.toEpochDay() * 7919, stars.size)])
    }

    fun trips(): List<Trip> = choices.shown(index().trips)

    /** An empty name brings the automatic one back. */
    fun nameTrip(trip: Trip, name: String) = choices.name(trip, name)
    /** Everything the user chose for trips, to be shared with Studio. */
    fun tripChoices(): List<TripChoice> = choices.all()
    fun addTripChoices(others: List<TripChoice>): Boolean = choices.merge(others)
    fun tripPhoto(trip: Trip, photo: Long) = choices.photo(trip, photo)

    /** Says that the person is in these photos, or takes that back. The device does not know about it. */
    fun mark(person: Long, photos: Collection<Long>, on: Boolean) =
        catalog.marks.put(person, if (on) photos - catalog.items(Shelf.OfPerson(person)).map { it.id }.toSet() else photos, on)

    fun find(filter: Filter): Found {
        val x = index()
        val checks = Checks(x, filter)
        val out = ArrayList<Item>()
        val people = HashMap<Long, Int>()
        val things = IntArray(x.things.size)
        val places = IntArray(x.places.size)
        val cameras = HashMap<Long, Int>()
        val years = HashMap<Int, Int>()
        val traits = IntArray(Trait.entries.size)
        val countries = HashMap<String, Int>()
        for (i in x.items.indices) {
            val item = x.items[i]
            val f = x.facts[i]
            // What an option would give is counted without the other options of the same kind, because they widen each other.
            val failed = checks.failed(item, f)
            if (failed == 0) out += item
            if (failed and PEOPLE.inv() == 0 && (failed == 0 || !filter.together)) f.people.forEach { people.merge(it, 1, Int::plus) }
            if (failed and THINGS.inv() == 0) f.things.forEach { things[it]++ }
            if (failed and PLACES.inv() == 0 && f.place >= 0) {
                places[f.place]++
                countries.merge(x.places[f.place].country, 1, Int::plus)
            }
            if (failed and CAMERAS.inv() == 0 && f.camera in x.cameras) cameras.merge(f.camera, 1, Int::plus)
            if (failed and DATES.inv() == 0) item.date?.let { years.merge(it.year, 1, Int::plus) }
            if (failed == 0) Trait.entries.forEach { if (has(item, f, it)) traits[it.ordinal]++ }
        }
        fun <T> list(all: Iterable<Option<T>>, picked: Set<T>) = all.filter { it.count > 0 || it.value in picked }.sortedByDescending { it.count }
        val byName = Collator.getInstance(locale())
        return Found(out, Options(
            list(x.people.map { (id, name) -> Option(id, name, people[id] ?: 0) }, filter.people),
            list(countries.map { (c, n) -> Option(c, c, n) }, filter.countries),
            list(x.places.mapIndexed { i, p -> Option(p, p.town, places[i]) }, filter.places),
            list(x.things.mapIndexed { i, t -> Option(t, t, things[i]) }, filter.things).sortedWith { a, b -> byName.compare(a.name, b.name) },
            list(x.cameras.map { (id, name) -> Option(id, name, cameras[id] ?: 0) }, filter.cameras),
            years.map { (y, n) -> Option(y, "$y", n) }.sortedByDescending { it.value },
            list(Trait.entries.map { Option(it, it.name, traits[it.ordinal]) }, filter.traits).sortedBy { it.value }))
    }

    /** The filter prepared for asking about tens of thousands of photos. */
    private class Checks(x: Index, private val filter: Filter) {
        private class Word(val text: String, val places: BooleanArray, val things: BooleanArray, val cameras: Set<Long>, val people: Set<Long>)

        private val words = tokens(filter.text).map { w ->
            Word(w, BooleanArray(x.places.size) { w in " " + x.placeWords[it] }, BooleanArray(x.things.size) { w in " " + x.thingWords[it] },
                x.cameras.filterValues { w in " " + words(it) }.keys, x.people.filterValues { w in " " + words(it) }.keys)
        }
        private val places = if (filter.places.isEmpty() && filter.countries.isEmpty()) null
            else BooleanArray(x.places.size) { x.places[it] in filter.places || x.places[it].country in filter.countries }
        private val things = if (filter.things.isEmpty()) null else BooleanArray(x.things.size) { x.things[it] in filter.things }
        private val first = filter.first?.atStartOfDay()?.toEpochSecond(ZoneOffset.UTC)
        private val last = filter.last?.plusDays(1)?.atStartOfDay()?.toEpochSecond(ZoneOffset.UTC)

        fun failed(item: Item, f: Facts): Int {
            var out = 0
            if (!words.all { says(it, item, f) }) out = out or TEXT
            if (filter.people.isNotEmpty() && !(if (filter.together) filter.people.all { it in f.people } else filter.people.any { it in f.people })) out = out or PEOPLE
            if (places != null && (f.place < 0 || !places[f.place])) out = out or PLACES
            if (things != null && f.things.none { things[it] }) out = out or THINGS
            if (filter.cameras.isNotEmpty() && f.camera !in filter.cameras) out = out or CAMERAS
            if ((first != null || last != null) && (item.shot == null || item.shot < (first ?: Long.MIN_VALUE) || item.shot >= (last ?: Long.MAX_VALUE))) out = out or DATES
            if (filter.area != null && (f.spot == null || f.spot !in filter.area)) out = out or AREA
            if (!filter.traits.all { has(item, f, it) }) out = out or TRAITS
            return out
        }

        private fun says(w: Word, item: Item, f: Facts): Boolean =
            w.text in " " + f.words || f.place >= 0 && w.places[f.place] || f.things.any { w.things[it] } || f.camera in w.cameras ||
                f.people.any { it in w.people } || item.date?.let { d ->
                    " %04d%02d%02d".format(Locale.ROOT, d.year, d.monthValue, d.dayOfMonth).startsWith(w.text) || MONTHS[d.monthValue - 1].any { w.text in " $it" }
                } == true
    }

    companion object {
        private const val TEXT = 1
        private const val PEOPLE = 2
        private const val PLACES = 4
        private const val THINGS = 8
        private const val CAMERAS = 16
        private const val DATES = 32
        private const val TRAITS = 64
        private const val AREA = 128
        private val NOTHING = IntArray(0)
        private val NOBODY = LongArray(0)
        private const val HOME_KM = 30
        private const val TRIP_MIN = 12

        private val CZECH: Map<String, String> by lazy {
            Library::class.java.getResourceAsStream("/tags_cs.txt")!!.bufferedReader().readLines().filter { '=' in it }
                .associate { it.substringBefore('=') to it.substringAfter('=') }
        }
        private val COUNTRIES by lazy { Locale.getISOCountries().associateBy { Locale.Builder().setRegion(it).build().getDisplayCountry(Locale.ENGLISH) } }
        private val OTHER_NAMES = mapOf("Czech Republic" to "CZ", "Czechia" to "CZ", "The Netherlands" to "NL", "United States of America" to "US",
            "Turkey" to "TR", "Türkiye" to "TR", "Bosnia and Herzegovina" to "BA", "North Macedonia" to "MK", "Vatican City" to "VA")
        private val MONTHS by lazy {
            (1..12).map { m -> listOf(Locale.ENGLISH, Locale.forLanguageTag("cs")).flatMap { l ->
                listOf(java.time.format.TextStyle.FULL, java.time.format.TextStyle.FULL_STANDALONE).map { words(java.time.Month.of(m).getDisplayName(it, l)) }
            }.distinct() }
        }

        private fun has(item: Item, f: Facts, t: Trait) = when (t) {
            Trait.VIDEO -> item.video
            Trait.PHOTO -> !item.video
            Trait.FAVORITE -> item.favorite
            Trait.NO_ALBUM -> !f.album
            Trait.NO_PLACE -> f.spot == null && f.place < 0
            Trait.NO_DATE -> item.shot == null
            Trait.MINE -> item.mine
            Trait.OTHERS -> !item.mine
        }

        private val MARKS = Regex("\\p{M}+")
        private val SPLIT = Regex("[^\\p{L}\\p{N}]+")

        /** Lower case, without accents and punctuation. */
        internal fun words(s: String): String {
            // most file names need no work
            if (s.all { it in 'a'..'z' || it in '0'..'9' }) return s
            return Normalizer.normalize(s, Normalizer.Form.NFKD).replace(MARKS, "").lowercase().replace(SPLIT, " ").trim()
        }

        private val DAY = Regex("""\b(\d{1,2})\. ?(\d{1,2})\. ?(\d{4})\b""")
        private val MONTH = Regex("""\b(\d{1,2})[./] ?(\d{4})\b""")
        private val ISO = Regex("""\b(\d{4})-(\d{2})(?:-(\d{2}))?\b""")

        /** Words to be found at the beginning of a word; dates become 20211024 or 202110. */
        internal fun tokens(text: String): List<String> {
            val s = text.replace(DAY) { m -> m.groupValues.let { "%s%02d%02d".format(Locale.ROOT, it[3], it[2].toInt(), it[1].toInt()) } }
                .replace(MONTH) { m -> m.groupValues.let { "%s%02d".format(Locale.ROOT, it[2], it[1].toInt()) } }
                .replace(ISO) { m -> m.groupValues.let { it[1] + it[2] + it[3] } }
            return words(s).split(' ').filter { it.isNotEmpty() }.map { " $it" }
        }

        /** Good enough for hundreds of kilometers. */
        private fun distance(a: Spot, b: Spot): Double {
            val dx = ((a.lon - b.lon + 540) % 360 - 180) * 111.3 * cos(Math.toRadians((a.lat + b.lat) / 2))
            return hypot((a.lat - b.lat) * 111.2, dx)
        }

        /** Trips are days in a row when photos were taken far from where most of them were taken that year. */
        private fun findTrips(x: Index): List<Trip> {
            val days = sortedMapOf<Long, MutableList<Int>>()
            x.items.forEachIndexed { i, item -> item.date?.let { days.getOrPut(it.toEpochDay()) { ArrayList() } += i } }
            fun spot(i: Int) = x.facts[i].spot
            // where photos were taken on the most days, not where most photos were taken: a wedding is not a home
            val cells = HashMap<Int, HashMap<Pair<Int, Int>, Int>>()
            for ((d, list) in days) {
                val year = LocalDate.ofEpochDay(d).year
                list.mapNotNull(::spot).map { (it.lat * 5).roundToInt() to (it.lon * 5).roundToInt() }.toSet()
                    .forEach { cells.getOrPut(year) { HashMap() }.merge(it, 1, Int::plus) }
            }
            if (cells.isEmpty()) return emptyList()
            val total = HashMap<Pair<Int, Int>, Int>()
            cells.values.forEach { y -> y.forEach { (c, n) -> total.merge(c, n, Int::plus) } }
            val home = cells.mapValues { (_, n) ->      // a year with a few days of photos says nothing about home
                val best = (if (n.values.sum() >= 20) n else total).maxWith(compareBy({ it.value }, { it.key.first }, { it.key.second })).key
                Spot(best.first / 5.0, best.second / 5.0)
            }
            class Run(val first: Long, var last: Long, val away: MutableList<Int> = ArrayList())
            val runs = ArrayList<Run>()
            var now: Run? = null
            for ((d, list) in days) {
                val located = list.filter { spot(it) != null }
                if (located.isEmpty()) continue
                val base = home.getValue(LocalDate.ofEpochDay(d).year)
                val away = located.filter { distance(spot(it)!!, base) > HOME_KM }
                if (away.isEmpty() || 2 * away.size < located.size) {
                    now = null
                    continue
                }
                val run = now?.takeIf { d - it.last <= 2 } ?: Run(d, d).also { runs += it }
                run.last = d
                run.away += away
                now = run
            }
            return runs.asReversed().mapNotNull { run ->
                val away = run.away.toHashSet()
                val owners = run.away.map { x.items[it].mine }.toSet()
                // photos without a position from the same days and the same person most likely belong to the trip
                val all = days.subMap(run.first, run.last + 1).values.flatten().sorted().filter { it in away || spot(it) == null && x.items[it].mine in owners }
                if (all.size < TRIP_MIN) return@mapNotNull null
                val items = all.map { x.items[it] }
                val place = run.away.map { x.facts[it].place }.filter { it >= 0 }.groupingBy { it }.eachCount().maxByOrNull { it.value }?.key
                val photos = items.filter { !it.video }.ifEmpty { items }
                Trip(run.first, LocalDate.ofEpochDay(run.first), LocalDate.ofEpochDay(run.last), place?.let(x.places::get),
                    photos.find { it.favorite } ?: photos[photos.size / 2], items)
            }
        }
    }
}
