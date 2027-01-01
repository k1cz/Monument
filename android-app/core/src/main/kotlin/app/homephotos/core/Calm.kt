package app.homephotos.core

import java.util.concurrent.Semaphore
import java.util.concurrent.TimeUnit

/** Nothing was sent: the device is being left alone for another [left] milliseconds. */
class DeviceResting(val left: Long) : DeviceException("The device is resting")

/**
 * Keeps the load on the device low. It is a small computer that stops responding when too much comes at once, and needs
 * minutes after a restart. Requests go one at a time, only small pictures may go two at once and never next to anything
 * else. After a failure all of them wait, longer after each further one.
 */
internal class Calm(private val now: () -> Long) {
    private val turns = Semaphore(PICTURES, true)
    private var failures = 0
    private var until = Long.MIN_VALUE

    /** Waits for the turn of a picture. The caller has to call [done] once it is read. */
    fun picture() {
        turns.acquire()
        try {
            check()
        } catch (e: DeviceResting) {
            done()
            throw e
        }
    }

    fun done() = turns.release()

    fun <T> alone(ask: () -> T): T {
        if (!turns.tryAcquire(PICTURES, 3, TimeUnit.MINUTES)) throw DeviceException("The device is busy")
        try {
            check()
            return ask()
        } finally {
            turns.release(PICTURES)
        }
    }

    @Synchronized
    private fun check() {
        val left = until - now()
        if (until != Long.MIN_VALUE && left > 0) throw DeviceResting(left)
    }

    @Synchronized
    fun note(answered: Boolean) {
        if (answered) {
            failures = 0
            until = Long.MIN_VALUE
        } else {
            until = now() + minOf(FIRST shl minOf(failures++, 10), LONGEST)
        }
    }

    @Synchronized
    fun rest(time: Long) {
        until = now() + time
    }

    /** The user asks for something right now: one request may try it, and another failure makes the rest longer still. */
    @Synchronized
    fun wake() {
        until = Long.MIN_VALUE
    }

    /** Somebody else who watches the device says that it is well: failures from before no longer count. */
    @Synchronized
    fun over() {
        failures = 0
        until = Long.MIN_VALUE
    }

    companion object {
        const val PICTURES = 2
        private const val FIRST = 5_000L
        private const val LONGEST = 15 * 60_000L

        /** The device's web server answers with these while the part behind it is down or starting. */
        fun down(status: Int) = status in 502..504
    }
}
