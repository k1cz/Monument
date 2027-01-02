package app.homephotos.core

/** What Studio works on. [until] is a number of seconds or the time of the day when it goes on, as [why] says; [part] is from 0 to 1. */
data class Chore(val kind: String, val running: Boolean, val waiting: Int, val part: Float?, val done: Long?, val total: Long?, val left: Long?,
                 val why: String?, val until: String?, val stuck: Boolean)

/** [down] when Studio holds all work with the device back. */
data class Chores(val down: Boolean, val all: List<Chore>) {
    /** How many items wait for the device. */
    val waiting get() = all.sumOf { it.waiting }
}

/** The best photos and videos of a year. Before the first change, [edited], they are only a suggestion that may be different the next time. */
data class Best(val year: Int, val ids: List<Long>, val count: Int, val videos: Boolean, val edited: Boolean, val of: Int, val fresh: Int? = null)

class BestFailed(val why: String) : DeviceException("Best of the year: $why", 200)

/** What Studio is sure about and only waits for a yes. */
sealed interface Proposal {
    val id: Long

    /** The photo is from [to], not from [from]. That is known from the photo [like], or from the name of the file. [rough] is only about the day, [timed] has also the time. */
    data class Redated(override val id: Long, val from: Long?, val to: Long, val like: Long?, val rough: Boolean, val timed: Boolean) : Proposal {
        val undated get() = from == null || from <= 86_400
    }

    /** The photo lies on its side, it should be turned by [degrees] clockwise. */
    data class Turned(override val id: Long, val degrees: Int) : Proposal
}

/** [datesLeft] and [turnsLeft] need more than a yes or no. */
data class Proposals(val down: Boolean, val all: List<Proposal>, val datesLeft: Int, val turnsLeft: Int)

class ApproveFailed(val why: String) : DeviceException("To approve: $why", 200)

/** Photos without a right date that were taken together, [ids] in order. With [clock] the camera had a wrong time, so the gaps between them are right. */
data class Series(val key: Long, val ids: List<Long>, val count: Int, val clock: Boolean, val why: String)

/** When a series was probably taken. [refs] are dated photos behind it: their id and why. Times are those of the place. */
data class Period(val start: Long, val end: Long, val sure: Boolean, val guess: Long?, val near: Long, val days: List<Long>, val refs: List<Pair<Long, String>>)

/** [pins] are photos whose time is known from a nearly identical one. Without them only the [day] is known, or at least a [period]. */
data class SeriesGuess(val pins: Map<Long, Long>, val sure: Boolean, val day: Long?, val until: Long?, val shift: Long?, val period: Period?)

/** A date for each photo of a series: [start] is the first one, [gaps] are seconds from it. */
class SeriesPlan(val start: Long?, val gaps: Map<Long, Long>) {
    fun dates(from: Long) = gaps.mapValues { from + it.value }

    companion object {
        const val STEP = 60L

        /** Two copies of one photo have the same name and get the same time. */
        fun of(series: Series, items: List<Item>, guess: SeriesGuess?): SeriesPlan {
            val first = items.firstOrNull()?.shot
            if (series.clock && first != null && items.all { it.shot != null }) {
                val least = items.minOf { it.shot!! }
                return SeriesPlan(guess?.shift?.let { least + it } ?: guess?.soon(), items.associate { it.id to it.shot!! - least })
            }
            var k = -1
            val line = items.mapIndexed { n, i ->
                if (n == 0 || items[n - 1].name != i.name) k++
                i.id to k
            }
            val pins = mutableListOf<Pair<Int, Long>>()
            line.forEach { (id, at) -> guess?.pins?.get(id)?.let { s -> if (pins.isEmpty() || at > pins.last().first && s > pins.last().second) pins += at to s } }
            if (pins.isEmpty()) return SeriesPlan(guess?.soon(), line.associate { (id, at) -> id to at * STEP })
            val (a, z) = pins.first() to pins.last()
            val pace = if (z.first > a.first) (z.second - a.second).toDouble() / (z.first - a.first) else STEP.toDouble()
            fun time(at: Int): Long {
                val before = pins.lastOrNull { it.first <= at } ?: return a.second - ((a.first - at) * pace).toLong()
                val after = pins.firstOrNull { it.first > at } ?: return before.second + ((at - before.first) * pace).toLong()
                return before.second + (after.second - before.second) * (at - before.first) / (after.first - before.first)
            }
            val start = time(0)
            return SeriesPlan(start, line.associate { (id, at) -> id to time(at) - start })
        }

        private fun SeriesGuess.soon() = day ?: period?.guess
    }
}

class SeriesFailed(val why: String) : DeviceException("Series: $why", 200)

/** Another copy of the photos that Studio compared with the device. [counts] are numbers of photos by [State]. */
data class Checked(val id: Long, val path: String, val running: Boolean, val waiting: Boolean, val scanned: Boolean, val finished: Long?, val error: Boolean, val done: Long, val total: Long, val counts: Map<State, Int>) {
    enum class State { DAMAGED, UNREAD, MISSING, VERSION, NAMED, PENDING, SAME }
}

/** [ready] is false until Studio has the catalog; [mine] is the number of photos that should be in every copy. */
data class Checks(val ready: Boolean, val mine: Int, val copies: List<Checked>)

class CheckFailed(val why: String) : DeviceException("Backup check: $why", 200)

/** A face that could be the person's; in the photos [odd] Studio sees somebody else. */
data class Offer(val face: Long, val sure: Boolean, val odd: List<Long>)

/** Faces that could belong to one person, the most alike first. While it is [busy], Studio wants to be asked again. [why] says why there is nothing yet. */
data class Offers(val ready: Boolean, val busy: Boolean, val why: String?, val seen: Int, val of: Int, val faces: List<Offer>, /** Faces Studio cannot judge, it has no previews of them. */ val missing: Int = 0)

class OffersFailed(val why: String) : DeviceException("Offers: $why", 200)

/** One face in one photo, [x] to [height] are in 1/10000 of it. [count] is the number of photos with the face. */
data class Crop(val face: Long?, val photo: Long, val x: Double, val y: Double, val width: Double, val height: Double, val count: Int = 1)

/** A face that probably is not the [person]: from before the birth, like somebody else ([other]), like nobody known ([odd]), or it looks [looks] years old. [whole] means all its photos. */
data class Suspect(val person: Long, val face: Long?, val photos: List<Long>, val count: Int, val whole: Boolean, val before: Boolean, val other: Long?, val sure: Boolean, val odd: Boolean, val looks: Double?,
                   val at: Crop, /** Surely the person. */ val own: Crop?, /** Surely the other one. */ val ref: Crop?) {
    val key get() = "$person ${face ?: -at.photo}"
}

/** [people] are the faces looked at and all faces of each person, [at] says whether it was ever done. [why] says why there is nothing yet. */
data class FaceCheck(val ready: Boolean, val busy: Boolean, val why: String?, val done: Int, val of: Int, val at: Boolean, val people: Map<Long, Pair<Int, Int>>, val items: List<Suspect>)

/** One of the faces put together under one person. The higher the [gap], the less it looks like the others. */
data class Merged(val at: Crop, val shot: Long?, val gap: Double?, val odd: Boolean) {
    val key get() = at.face ?: -at.photo
}

/** [marked] photos show the right person only in Studio and here, the device could not move the face. [late] means that the device has not confirmed it yet. */
data class Moved(val marked: Int, val late: Boolean)

class AgesFailed(val why: String) : DeviceException("Ages: $why", 200)
