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
