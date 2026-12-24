package app.homephotos.core

import java.time.DateTimeException
import java.time.Instant
import java.time.LocalDateTime
import java.time.ZoneId
import java.time.ZoneOffset

/**
 * Times on the timeline are the wall clock at the place of the photo, stored as if it were UTC. A photo taken at noon in
 * Japan is a noon photo wherever it is looked at.
 */
object Dates {
    private const val NAME_YMD = """(?<!\d)((?:19|20)\d\d)[-_.]?(0[1-9]|1[0-2])[-_.]?(0[1-9]|[12]\d|3[01])"""
    private val named = Regex("""$NAME_YMD(?:[-_. T]*([01]\d|2[0-3])[-_.:]?([0-5]\d)[-_.:]?([0-5]\d))?(?!\d)""")
    private val epoch = Regex("""(?<!\d)(1\d{9})\d{3}(?!\d)""")
    private val stamp = Regex("""(\d{4})\D(\d\d)\D(\d\d)\D(\d\d)\D(\d\d)\D(\d\d).*""")

    private fun wall(p: List<Int>): Long? = try {
        LocalDateTime.of(p[0], p[1], p[2], p[3], p[4], p[5]).toEpochSecond(ZoneOffset.UTC)
    } catch (_: DateTimeException) {
        null
    }

    private fun numbers(m: MatchResult) = m.groupValues.drop(1).map { it.toIntOrNull() ?: 0 }

    fun toWall(at: Long, zone: ZoneId = ZoneId.systemDefault()) = at + zone.rules.getOffset(Instant.ofEpochSecond(at)).totalSeconds

    fun fromWall(wall: Long, zone: ZoneId = ZoneId.systemDefault()) =
        LocalDateTime.ofEpochSecond(wall, 0, ZoneOffset.UTC).atZone(zone).toEpochSecond()

    /** Wall time written in a file name such as 20211024_162822 or in a millisecond stamp. */
    fun fromName(name: String, zone: ZoneId = ZoneId.systemDefault()): Long? {
        val now = System.currentTimeMillis() / 1000
        named.findAll(name).firstNotNullOfOrNull { m -> wall(numbers(m))?.takeIf { it < now + 86400 } }?.let { return it }
        return epoch.find(name)?.groupValues?.get(1)?.toLong()?.takeIf { it < now }?.let { toWall(it, zone) }
    }

    /** Photos without EXIF have taken_at 0 or a year around 1905 on the device; the file name often knows better. */
    fun shot(takenAt: Long, taken: String?, tzo: Long, name: String?): Long? {
        if (takenAt <= 86400) return fromName(name.orEmpty())
        return stamp.matchEntire(taken.orEmpty())?.let { wall(numbers(it)) } ?: (takenAt + 60 * tzo)
    }
}
