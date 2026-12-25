package app.homephotos.core

import java.util.concurrent.atomic.AtomicLong

/** The user says that somebody is in a photo ([on]), or not any more. [at] in milliseconds says which of two is newer. */
data class PersonMark(val person: Long, val photo: Long, val on: Boolean, val at: Long)

/**
 * People in photos where the device did not find their face. The device takes only faces, so this list is ours: it is kept in the phone, in
 * the same form as Monument Studio has it (marks.json), and the device's own app does not see it. A mark taken back stays as a row, otherwise
 * it would return from the other side.
 */
class PersonMarks internal constructor(private val db: Db, private val now: () -> Long = System::currentTimeMillis) {
    init {
        db.exec("CREATE TABLE IF NOT EXISTS b_who(person INTEGER, photo INTEGER, live INTEGER, at INTEGER, PRIMARY KEY(person, photo))")
    }

    private val changes = AtomicLong()
    internal val stamp get() = changes.get()

    /** From the oldest. */
    fun all(): List<PersonMark> = rows("ORDER BY at, person, photo")

    private fun rows(rest: String, vararg args: Any?) = db.query("SELECT person, photo, live, at FROM b_who $rest", *args) {
        PersonMark(it.long(0)!!, it.long(1)!!, it.long(2) == 1L, it.long(3) ?: 0)
    }

    internal fun photos(person: Long): Set<Long> = rows("WHERE person=? AND live=1", person).map { it.photo }.toSet()

    fun put(person: Long, photos: Collection<Long>, on: Boolean) = db.tx {
        val known = rows("WHERE person=?", person).associateBy { it.photo }
        for (p in photos.toSet()) {
            val old = known[p]
            // the clock of the computer may be ahead
            if ((old?.on ?: false) != on) save(PersonMark(person, p, on, maxOf(now(), (old?.at ?: 0) + 1)))
        }
    }

    /** Two people became one. */
    internal fun move(from: Long, to: Long) {
        val photos = photos(from)
        put(to, photos, true)
        put(from, photos, false)
    }

    /** Puts marks made elsewhere together with these, the newer one decides. True when there was anything new. */
    fun merge(others: List<PersonMark>): Boolean = db.tx {
        val mine = all().associateBy { it.person to it.photo }
        val new = others.filter { o -> mine[o.person to o.photo]?.let { compareValuesBy(o, it, { m -> m.at }, { m -> m.on }) > 0 } ?: true }
        new.sortedWith(compareBy({ it.at }, { it.on })).forEach(::save)
        new.isNotEmpty()
    }

    private fun save(m: PersonMark) {
        db.exec("INSERT OR REPLACE INTO b_who VALUES(?,?,?,?)", m.person, m.photo, if (m.on) 1 else 0, m.at)
        changes.incrementAndGet()
    }
}
