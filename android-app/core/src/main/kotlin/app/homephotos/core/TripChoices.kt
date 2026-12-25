package app.homephotos.core

/**
 * What the user chose for a trip: its main [photo], or its [name] when that is null; an empty name means the automatic one again. A trip is
 * recognized by any of its photos in [ids], because its first day moves when photos are added. [at] says which of two choices is newer.
 */
data class TripChoice(val photo: Long?, val name: String?, val ids: List<Long>, val at: Long)

/** Names and main photos of trips. Kept in the phone, in the same form as Monument Studio has them (covers.json). */
internal class TripChoices(private val db: Db, private val now: () -> Long = System::currentTimeMillis) {
    init {
        db.exec("CREATE TABLE IF NOT EXISTS b_trip(photo INTEGER, name TEXT, ids TEXT, at INTEGER)")      // goes with the pairing, like all b_ tables
    }

    fun all(): List<TripChoice> = db.query("SELECT photo, name, ids, at FROM b_trip ORDER BY at, photo, name") {
        TripChoice(it.long(0), it.text(1), it.text(2).orEmpty().split(',').mapNotNull(String::toLongOrNull), it.long(3) ?: 0)
    }

    fun shown(trips: List<Trip>): List<Trip> {
        val rows = all().ifEmpty { return trips }
        return trips.map { t ->
            val items = t.items.associateBy { it.id }
            val mine = rows.filter { r -> r.ids.any(items::containsKey) }
            // the chosen photo may be gone since
            t.copy(name = mine.lastOrNull { it.photo == null }?.name?.ifEmpty { null }, cover = mine.mapNotNull { items[it.photo] }.lastOrNull() ?: t.cover)
        }
    }

    fun name(trip: Trip, name: String) {
        val ids = trip.items.map { it.id }
        save(trip, null, name.trim().take(LONGEST).dropLastWhile(Char::isHighSurrogate), ids.filterIndexed { i, _ -> i % ((ids.size + MARKS - 1) / MARKS) == 0 })
    }

    fun photo(trip: Trip, photo: Long) = save(trip, photo, null, listOf(photo))

    private fun save(trip: Trip, photo: Long?, name: String?, ids: List<Long>) = db.tx {
        val known = trip.items.map { it.id }.toSet()
        val rows = all()
        rows.filter { (it.photo == null) == (photo == null) && it.ids.any(known::contains) }.forEach(::drop)
        add(TripChoice(photo, name, ids, maxOf(now(), (rows.lastOrNull()?.at ?: 0) + 1)))
    }

    private fun add(r: TripChoice) = db.exec("INSERT INTO b_trip(photo, name, ids, at) VALUES(?,?,?,?)", r.photo, r.name, r.ids.joinToString(","), r.at)
    private fun drop(r: TripChoice) = db.exec("DELETE FROM b_trip WHERE at=? AND ids=? AND photo IS ? AND name IS ?", r.at, r.ids.joinToString(","), r.photo, r.name)

    /** Puts choices made elsewhere together with these; the newest one for a trip decides. True when there was anything new. */
    fun merge(others: List<TripChoice>): Boolean = db.tx {
        val mine = all().toSet()
        val new = others.toSet() - mine
        if (new.isEmpty()) return@tx false
        // an older one that a newer one covers completely says nothing any more
        val kept = (mine + new).filter { r -> (new + mine).none { n -> (n.photo == null) == (r.photo == null) && newer(n, r) && n.ids.containsAll(r.ids) } }.toSet()
        (mine - kept).forEach(::drop)
        (new intersect kept).forEach(::add)
        (new intersect kept).isNotEmpty()
    }

    private fun newer(a: TripChoice, b: TripChoice) =
        compareValuesBy(a, b, { it.at }, { it.photo ?: 0 }, { it.name.orEmpty() }) > 0

    private companion object {
        const val MARKS = 20
        const val LONGEST = 100
    }
}
