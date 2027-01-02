package app.homephotos.core

import java.util.concurrent.atomic.AtomicLong

/**
 * Faces that are not to be offered any more. The device has no way to put an unknown group aside, it can only delete it for good, so this list
 * is ours, in the same form as Monument Studio has it (hidden.json): a face and a person it does not belong to, where person 0 means nobody the
 * user knows. It is about faces and not about groups, because the device puts groups together again under other numbers.
 */
class HiddenFaces internal constructor(private val db: Db) {
    init {
        db.exec("CREATE TABLE IF NOT EXISTS b_hidden(face INTEGER, person INTEGER, live INTEGER, sent INTEGER, PRIMARY KEY(face, person))")
        // Those the user threw away, for example a statue. To Studio they are unknown like the others, only the app keeps them apart.
        db.exec("CREATE TABLE IF NOT EXISTS b_thrown(face INTEGER PRIMARY KEY)")
    }

    private val changes = AtomicLong()
    internal val stamp get() = changes.get()

    fun put(faces: Collection<Long>, on: Boolean, thrown: Boolean = false) {
        if (faces.isEmpty()) return
        db.tx {
            faces.forEach {
                db.exec("INSERT OR REPLACE INTO b_hidden VALUES(?,?,?,0)", it, NOBODY, if (on) 1 else 0)
                db.exec(if (on && thrown) "INSERT OR IGNORE INTO b_thrown VALUES(?)" else "DELETE FROM b_thrown WHERE face=?", it)
            }
        }
        changes.incrementAndGet()
    }

    /** Studio already knows that these faces are not the [person]. */
    fun refused(faces: Collection<Long>, person: Long, on: Boolean) {
        db.tx { faces.forEach { if (on) db.exec("INSERT OR IGNORE INTO b_hidden VALUES(?,?,1,1)", it, person) else db.exec("DELETE FROM b_hidden WHERE face=? AND person=?", it, person) } }
        changes.incrementAndGet()
    }

    /** What Studio does not know yet: the face and whether it is hidden. */
    fun unsent(): List<Pair<Long, Boolean>> = db.query("SELECT face, live FROM b_hidden WHERE sent=0 ORDER BY face") { it.long(0)!! to (it.long(1) == 1L) }

    /** Studio has taken [told] and answered with [all] it hides now. What was changed meanwhile stays. True when there was anything new. */
    fun merge(told: List<Pair<Long, Boolean>>, all: List<Pair<Long, Long>>): Boolean {
        val before = live()
        db.tx {
            told.forEach { (face, on) -> db.exec("UPDATE b_hidden SET sent=1 WHERE face=? AND person=? AND live=?", face, NOBODY, if (on) 1 else 0) }
            db.exec("DELETE FROM b_hidden WHERE sent=1")
            all.forEach { (face, person) -> db.exec("INSERT OR IGNORE INTO b_hidden VALUES(?,?,1,1)", face, person) }
            db.exec("DELETE FROM b_thrown WHERE face NOT IN (SELECT face FROM b_hidden WHERE person=? AND live=1)", NOBODY)
        }
        return (live() != before).also { if (it) changes.incrementAndGet() }
    }

    private fun live() = db.query("SELECT face, person FROM b_hidden WHERE live=1") { it.long(0)!! to it.long(1)!! }.toSet()

    internal companion object {
        const val NOBODY = 0L
    }
}
