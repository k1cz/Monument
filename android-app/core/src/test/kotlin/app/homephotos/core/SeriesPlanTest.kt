package app.homephotos.core

import kotlin.test.Test
import kotlin.test.assertEquals

class SeriesPlanTest {
    private fun item(id: Long, name: String, shot: Long? = null) = Item(id, shot, false, 0, name, 0, false, true)
    private val photos = listOf(item(1, "a1"), item(2, "a1"), item(3, "a2"), item(4, "a3"), item(5, "a4"))
    private val one = Series(1, photos.map { it.id }, 4, false, "none")
    private fun guess(pins: Map<Long, Long> = emptyMap(), day: Long? = null, shift: Long? = null, period: Period? = null) = SeriesGuess(pins, true, day, null, shift, period)

    @Test
    fun `without a known time they follow a minute apart and copies stay together`() {
        val plan = SeriesPlan.of(one, photos, null)
        assertEquals(null, plan.start)
        assertEquals(mapOf(1L to 500L, 2L to 500L, 3L to 560L, 4L to 620L, 5L to 680L), plan.dates(500))
        assertEquals(900, SeriesPlan.of(one, photos, guess(day = 900)).start)
        assertEquals(7, SeriesPlan.of(one, photos, guess(period = Period(1, 9, true, 7, 5, emptyList(), emptyList()))).start)
    }

    @Test
    fun `the others are spread around the known times`() {
        val plan = SeriesPlan.of(one, photos, guess(mapOf(3L to 10_000L, 5L to 12_000L)))
        assertEquals(9_000, plan.start)
        assertEquals(mapOf(1L to 9_000L, 2L to 9_000L, 3L to 10_000L, 4L to 11_000L, 5L to 12_000L), plan.dates(9_000))
        // a time that goes back is left out
        assertEquals(mapOf(1L to 9_940L, 2L to 9_940L, 3L to 10_000L, 4L to 10_060L, 5L to 10_120L), SeriesPlan.of(one, photos, guess(mapOf(3L to 10_000L, 5L to 8_000L))).run { dates(start!!) })
    }

    @Test
    fun `a wrong clock is only shifted`() {
        val taken = listOf(item(1, "a", 100), item(2, "b", 130), item(3, "c", 400))
        val plan = SeriesPlan.of(one.copy(clock = true), taken, guess(shift = 1_000))
        assertEquals(1_100, plan.start)
        assertEquals(mapOf(1L to 50L, 2L to 80L, 3L to 350L), plan.dates(50))
    }
}
