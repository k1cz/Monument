package app.homephotos.core

import java.time.LocalDate
import java.time.temporal.ChronoUnit
import java.util.concurrent.atomic.AtomicLong

/** When somebody was born. Without a [day] it was taken back. [at] in milliseconds says which of two is newer. */
data class Birth(val person: Long, val day: LocalDate?, val at: Long)

/** Full [years], [months] of the year that has begun, and [days] of somebody younger than a month. */
data class Age(val years: Int, val months: Int, val days: Int, val unborn: Boolean = false) {
    companion object {
        fun of(born: LocalDate, on: LocalDate): Age {
            if (on < born) return Age(0, 0, 0, unborn = true)
            // who was born on the 31st has the day in a shorter month on its last one
            val short = on.dayOfMonth == on.lengthOfMonth() && on.dayOfMonth < born.dayOfMonth
            val months = ChronoUnit.MONTHS.between(born, on).toInt() + if (short) 1 else 0
            return Age(months / 12, months % 12, if (months > 0) 0 else ChronoUnit.DAYS.between(born, on).toInt())
        }
    }
}

/**
 * Birthdays of people. The device does not know them, so they are kept in the phone and in Monument Studio (births.json), nowhere else.
 */
class Births internal constructor(private val db: Db, private val now: () -> Long = System::currentTimeMillis) {
    init {
        db.exec("CREATE TABLE IF NOT EXISTS b_born(person INTEGER PRIMARY KEY, day TEXT, at INTEGER)")
    }

    private val changes = AtomicLong()
    internal val stamp get() = changes.get()

    fun all(): List<Birth> = db.query("SELECT person, day, at FROM b_born ORDER BY at, person") { r -> Birth(r.long(0)!!, r.text(1)?.let(LocalDate::parse), r.long(2) ?: 0) }

    fun days(): Map<Long, LocalDate> = all().mapNotNull { b -> b.day?.let { b.person to it } }.toMap()

    fun put(person: Long, day: LocalDate?) = db.tx {
        val old = all().find { it.person == person }
        // the clock of the computer may be ahead
        if (old?.day != day) save(Birth(person, day, maxOf(now(), (old?.at ?: 0) + 1)))
    }

    /** Two people became one. Who stays keeps their own day. */
    internal fun move(from: Long, to: Long) {
        val days = days()
        val day = days[from] ?: return
        if (to !in days) put(to, day)
        put(from, null)
    }

    /** Puts birthdays from Studio together with these, the newer one decides. True when there was anything new. */
    fun merge(others: List<Birth>): Boolean = db.tx {
        val mine = all().associateBy { it.person }
        val new = others.filter { o -> o.at > (mine[o.person]?.at ?: 0) }
        new.forEach(::save)
        new.isNotEmpty()
    }

    private fun save(b: Birth) {
        db.exec("INSERT OR REPLACE INTO b_born VALUES(?,?,?)", b.person, b.day?.toString(), b.at)
        changes.incrementAndGet()
    }
}
