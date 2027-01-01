package app.homephotos.core

import java.io.IOException
import java.util.concurrent.CancellationException
import kotlinx.serialization.json.JsonArray
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive

enum class State {
    /** The device lists the file. The only state that means "backed up". */
    SAFE,
    /** Not on the device yet. */
    MISSING,
    /** The device accepted the file but does not list it yet; it may still throw it away. */
    WAITING,
    /** In the device's trash. Not sent again: the user deleted it there. */
    TRASHED,
    /** Used to be on the device and was deleted for good. Not sent again on its own. */
    REMOVED,
    /** The device does not take this type of file. */
    REFUSED,
    /** Was in the phone before the backup was turned on and the user chose to leave it out. */
    SKIPPED,
    /** Several attempts failed; see the reason. Tried again later. */
    FAILED,
}

/** Why a file failed; the app turns it into words. */
enum class Why { UNREADABLE, CHANGED, NO_ANSWER, REJECTED, DIFFERENT_THERE, NOT_LISTED, THROWN_AWAY,
    /** Needs Monument Studio, which could not do it; the detail is a word from [StudioTrouble]. */
    STUDIO }

/** Takes files to the device through the computer and the network drive. Throws [StudioTrouble] when it cannot. */
fun interface Carrier {
    fun carry(f: LocalFile, sum: String, user: Long, stop: () -> Boolean, progress: (Long) -> Unit): Sent
}

/** The device is not to blame, so other files can still be sent to it. */
class StudioTrouble(val word: String) : Exception(word) {
    /** It would be the same with every other file, and it may be fine the next time. The file is just missing until then. */
    val lasts get() = word in setOf(NONE, OFF, "old", "share", "space", "user", "catalog", "library", "slow", "refused_key")

    companion object {
        const val NONE = "none"
        const val OFF = "off"
    }
}

/** What the phone itself knows about a file, without asking the device. */
data class Mark(val state: State?, val certain: Boolean)

data class BackupRow(val key: String, val name: String, val size: Long, val state: State, val why: Why?, val detail: String?)

/**
 * [queue] is everything this run sends, in order; the file at [done] is on its way and [sent] of its bytes have gone out.
 * [waits] is since when, in milliseconds, there is nothing to do but wait for the device: for its connection or its answer.
 */
data class Progress(val done: Int, val queue: List<LocalFile>, val sent: Long = 0, val waits: Long? = null) {
    val total get() = queue.size
    val file get() = queue.getOrNull(done)
}

enum class End {
    FINISHED,
    STOPPED,
    /** No answer before anything was sent, for example away from home. */
    UNREACHABLE,
    /** The device stopped answering while it was being sent files. */
    BROKE,
}

/**
 * Keeps the device up to date with the phone. Nothing in the phone is ever changed or deleted, and nothing is reported as
 * backed up until the device itself lists the file.
 */
class Backup(
    private val db: Db,
    private val catalog: Catalog,
    private val device: Device,
    private val uploader: Uploader = Uploader(device),
    /** Null while no computer is connected. */
    private val carrier: () -> Carrier? = { null },
    private val now: () -> Long = { System.currentTimeMillis() / 1000 },
    private val pause: (Long) -> Unit = device::doze,
    /** The user wants every file to go through the computer, not only videos too large for the device. Nothing is then sent to the device directly. */
    private val viaComputer: () -> Boolean = { false },
) {
    init {
        db.exec("CREATE TABLE IF NOT EXISTS b_file(file TEXT PRIMARY KEY, name TEXT, size INTEGER, modified INTEGER, sum TEXT, " +
            "state TEXT NOT NULL, error TEXT, fails INTEGER NOT NULL DEFAULT 0, retry_at INTEGER NOT NULL DEFAULT 0, " +
            "force INTEGER NOT NULL DEFAULT 0)")
        // Files the user picked by hand. They take part in every run, whatever folder they are in.
        db.exec("CREATE TABLE IF NOT EXISTS b_chosen(file TEXT PRIMARY KEY)")
        db.exec("CREATE TABLE IF NOT EXISTS b_hash(file TEXT PRIMARY KEY, size INTEGER, modified INTEGER, sum TEXT)")
        db.exec("CREATE INDEX IF NOT EXISTS b_state ON b_file(state)")
        // Accepted by the device, not confirmed yet. Survives a restart of the phone.
        db.exec("CREATE TABLE IF NOT EXISTS b_sent(sum TEXT PRIMARY KEY, id INTEGER, file TEXT, name TEXT, size INTEGER, " +
            "taken_at INTEGER, fresh INTEGER, sent_at INTEGER)")
        // Everything that was once seen on the device, to tell a deleted photo from a new one.
        db.exec("CREATE TABLE IF NOT EXISTS b_seen(sum TEXT PRIMARY KEY)")
        db.exec("CREATE TABLE IF NOT EXISTS b_undated(id INTEGER PRIMARY KEY, taken_at INTEGER, tries INTEGER NOT NULL DEFAULT 0)")
        db.exec("CREATE TABLE IF NOT EXISTS b_drop(sum TEXT PRIMARY KEY, n INTEGER NOT NULL)")
        // Originals in the phone of which the device has a smaller version only, as Studio told. By their content or by [nameKey].
        db.exec("CREATE TABLE IF NOT EXISTS b_small(sum TEXT PRIMARY KEY, id INTEGER NOT NULL, size INTEGER NOT NULL)")
        // Items whose content was compared with the phone, because the device knows them by something else than their content.
        db.exec("CREATE TABLE IF NOT EXISTS b_same(sum TEXT PRIMARY KEY, id INTEGER NOT NULL)")
        db.exec("CREATE TABLE IF NOT EXISTS b_meta(name TEXT PRIMARY KEY, value INTEGER)")
    }

    fun counts(): Map<State, Int> =
        db.query("SELECT state, COUNT(*) FROM b_file GROUP BY state") { State.valueOf(it.text(0)!!) to it.long(1)!!.toInt() }.toMap()

    fun rows(state: State, limit: Int = 500): List<BackupRow> =
        db.query("SELECT $ROW FROM b_file WHERE state=? ORDER BY modified DESC LIMIT ?", state.name, limit, read = ::row)

    fun rows(): Map<String, BackupRow> = db.query("SELECT $ROW FROM b_file", read = ::row).associateBy { it.key }

    private fun row(r: Row): BackupRow {
        val error = r.text(4)?.split(':', limit = 2)
        return BackupRow(r.text(0)!!, r.text(1).orEmpty(), r.long(2) ?: 0, State.valueOf(r.text(3)!!),
            error?.let { e -> Why.valueOf(e[0]) }, error?.getOrNull(1))
    }

    fun chosen(): Set<String> = db.query("SELECT file FROM b_chosen") { it.text(0)!! }.toSet()

    /** The user picked these files to be sent. They wait for the next run like all others. */
    fun choose(files: List<LocalFile>) {
        db.tx {
            for (f in files) {
                db.exec("INSERT OR IGNORE INTO b_chosen VALUES(?)", f.key)
                db.exec("INSERT OR IGNORE INTO b_file(file, name, size, modified, state) VALUES(?,?,?,?,'MISSING')", f.key, f.name, f.size, f.modified)
            }
        }
        sendAgain(files.map { it.key })
    }

    /** The smaller version that stands on the device for the original with this content. */
    internal fun smaller(sum: String): Catalog.Stored? =
        db.query("SELECT id, size FROM b_small WHERE sum=?", sum) { it.long(0)!! to it.long(1)!! }.firstOrNull()
            ?.let { (id, size) -> catalog.byId(id)?.takeIf { it.video && it.size == size } }

    /** The item that was compared with this content once. */
    internal fun compared(sum: String): Catalog.Stored? =
        db.query("SELECT id FROM b_same WHERE sum=?", sum) { it.long(0)!! }.firstOrNull()?.let(catalog::byId)

    private fun same(sum: String, row: Catalog.Stored) = db.exec("INSERT OR REPLACE INTO b_same VALUES(?,?)", sum, row.id)

    /** Whether the device has only a smaller version of this file, as far as the phone knows. */
    fun isSmaller(f: LocalFile): Boolean = stored(f)?.let { it.id == smaller(f)?.id } == true

    /** By what is known of the file without reading it. */
    internal fun smaller(f: LocalFile): Catalog.Stored? = if (!f.isVideo) null else keys(f).firstNotNullOfOrNull(::smaller)

    /** What the device or Studio may know the file by. */
    internal fun keys(f: LocalFile): List<String> = listOfNotNull(known(f), nameKey(f.name, f.size).takeIf { f.isVideo })

    /** Studio said that [it] stands on the device for the original with this content or [nameKey]. */
    internal fun pair(sum: String, it: Smaller) = db.exec("INSERT OR REPLACE INTO b_small VALUES(?,?,?)", sum, it.id, it.size)

    private fun known(f: LocalFile): String? =
        db.query("SELECT sum FROM b_file WHERE file=? AND modified=? AND size=? AND sum IS NOT NULL", f.key, f.modified, f.size) { it.text(0) }.firstOrNull()
            ?: db.query("SELECT sum FROM b_hash WHERE file=? AND modified=? AND size=?", f.key, f.modified, f.size) { it.text(0) }.firstOrNull()

    /**
     * Says from the copy of the catalog in the phone whether a file is on the device; the device is not asked. Some files need
     * their content [read] in the phone, and of some only the device could tell: these are not [Mark.certain].
     */
    fun lookUp(f: LocalFile, read: Boolean, stop: () -> Boolean = { false }): Mark {
        if (!catalog.complete || catalog.me == null) return Mark(null, false)
        val old = db.query("SELECT state, sum FROM b_file WHERE file=? AND modified=? AND size=? AND name=?", f.key, f.modified, f.size, f.name) {
            State.valueOf(it.text(0)!!) to it.text(1)
        }.firstOrNull()
        // It was there at the last backup, but the device may have lost it since.
        val lost = old?.first == State.SAFE && catalog.bySize(f.size).none { it.video == f.isVideo && !it.trashed } &&
            (old.second?.let(::smaller) ?: smaller(f))?.trashed != false
        if (old != null && !lost && old.first !in listOf(State.MISSING, State.SKIPPED)) return Mark(old.first, true)
        val named = nameKey(f.name, f.size)
        if (f.isVideo) catalog.bySum(named)?.let { return Mark(if (it.trashed) State.TRASHED else State.SAFE, true) }
        if (f.isVideo) (old?.second?.let(::smaller) ?: smaller(f))?.let { return Mark(if (it.trashed) State.TRASHED else State.SAFE, true) }
        val sameSize = catalog.bySize(f.size).filter { it.video == f.isVideo }
        if (sameSize.isNotEmpty()) {
            val sum = old?.second ?: db.query("SELECT sum FROM b_hash WHERE file=? AND modified=? AND size=?", f.key, f.modified, f.size) { it.text(0) }.firstOrNull()
                ?: if (read) f.sha1(stop).also { db.exec("INSERT OR REPLACE INTO b_hash VALUES(?,?,?,?)", f.key, f.size, f.modified, it) } else return Mark(null, false)
            (catalog.bySum(sum) ?: compared(sum))?.let { return Mark(if (it.trashed) State.TRASHED else State.SAFE, true) }
            // the device knows these by name only, their content may be the same
            if (f.isVideo || sameSize.any { it.checksum == named }) return Mark(null, false)
        }
        // the same name with other content: an edited copy, or a different photo from another camera
        if (catalog.named(f.name)) return Mark(null, false)
        return Mark(State.MISSING, true)
    }

    /** The number of the file on the device, from what is known by now; the content is not read. */
    fun there(f: LocalFile): Long? = stored(f)?.id

    /** An original in the trash gives way to its smaller version. */
    internal fun stored(f: LocalFile): Catalog.Stored? {
        val exact = known(f)?.let { catalog.bySum(it) ?: compared(it) } ?: catalog.bySum(nameKey(f.name, f.size))
        return exact?.takeIf { !it.trashed } ?: smaller(f)?.takeIf { !it.trashed } ?: exact
    }

    /**
     * Those of the [files] that are not on the device and were not deleted there either, see [lookUp]. A file that cannot be read
     * or that only the device could tell has no state.
     */
    fun notThere(files: List<LocalFile>, read: Boolean, stop: () -> Boolean = { false }): List<Local> {
        class Before(val name: String?, val size: Long?, val modified: Long?, val state: State)
        val known = db.query("SELECT file, name, size, modified, state FROM b_file") {
            it.text(0)!! to Before(it.text(1), it.long(2), it.long(3), State.valueOf(it.text(4)!!))
        }.toMap()
        return files.mapNotNull { f ->
            if (stop()) throw CancellationException()
            val old = known[f.key]?.takeIf { it.name == f.name && it.size == f.size && it.modified == f.modified }?.state
            // sent, and the device lists it by now: the next run only confirms it
            if (old == State.WAITING && listed(f.key)) return@mapNotNull null
            // most files are there and need no more questions
            if (old == State.SAFE || old == State.TRASHED || old == State.REMOVED) return@mapNotNull null
            val mark = try {
                lookUp(f, read, stop)
            } catch (_: Stopped) {
                throw CancellationException()
            } catch (_: IOException) {
                Mark(null, false)
            }
            // The last comparison with the device knew more than the phone alone.
            val state = mark.state ?: old
            Local(f, state).takeIf { state != State.SAFE && state != State.TRASHED && state != State.REMOVED }
        }
    }

    private fun listed(file: String) =
        db.query("SELECT sum, id FROM b_sent WHERE file=?", file) { it.text(0)!! to it.long(1) }
            .any { (sum, id) -> catalog.bySum(sum) != null || id != null && catalog.byId(id) != null }

    /** The user wants the file on the device even though it was deleted there or failed. */
    fun sendAgain(keys: Collection<String>) = db.tx {
        for (k in keys) {
            db.exec("DELETE FROM b_drop WHERE sum=(SELECT sum FROM b_file WHERE file=?)", k)
            db.exec("UPDATE b_file SET state='MISSING', error=NULL, fails=0, retry_at=0, force=1 WHERE file=?", k)
        }
    }

    /** Leaves everything that is missing now out; only what comes later is sent. */
    fun skipMissing() = db.exec("UPDATE b_file SET state='SKIPPED', error=NULL WHERE state IN ('MISSING','FAILED')")

    /** Takes waiting files out of the queue, all of them or those with these [keys]. They stay in the phone and go only when the user asks for it. */
    fun drop(keys: Collection<String>? = null) {
        if (keys == null) skipMissing()
        else db.tx { for (k in keys) db.exec("UPDATE b_file SET state='SKIPPED', error=NULL WHERE file=? AND state IN ('MISSING','FAILED')", k) }
    }

    /** With [send] false it only finds out what is missing, with [only] it sends just these files. */
    @Synchronized
    fun run(files: List<LocalFile>, send: Boolean = true, stop: () -> Boolean = { false }, only: Set<String>? = null,
            progress: (Progress) -> Unit = {}): End = device.long { work(files, send, stop, only, progress) }

    private fun work(files: List<LocalFile>, send: Boolean, stop: () -> Boolean, only: Set<String>?, progress: (Progress) -> Unit): End {
        var sending = false
        try {
            catalog.sync(device)
            forgetAfterReset()
            confirm(files.associateBy { it.key }, stop)
            compare(files, stop)
            if (!send) return End.FINISHED
            sending = true
            val sent = sendMissing(if (only == null) files else files.filter { it.key in only }, stop, progress)
            // The device usually lists a photo within seconds. What takes longer is confirmed by the next run.
            for (wait in longArrayOf(2, 5, 15, 40)) {
                if (!sent || stop()) break
                pause(wait * 1000)
                catalog.sync(device)
                if (confirm(files.associateBy { it.key }, stop) == 0) break
            }
            if (fixDates()) catalog.sync(device)
            return End.FINISHED
        } catch (_: Stopped) {
            return End.STOPPED
        } catch (e: DifferentDevice) {
            throw e
        } catch (e: DeviceException) {
            if (e.status in 400..499 && e !is NoStorage) throw e       // wrong credentials will not get better by waiting
            error = e
            return if (sending) End.BROKE else End.UNREACHABLE
        }
    }

    /** What the last run that did not get through ended with. */
    @Volatile var error: DeviceException? = null
        private set

    /** A wiped device has none of the photos it used to have, so "deleted there" no longer says what the user wants. */
    private fun forgetAfterReset() {
        val known = db.long("SELECT value FROM b_meta WHERE name='resets'")
        if (known == catalog.resets) return
        db.tx {
            if (known != null) listOf("b_seen", "b_sent", "b_undated", "b_drop", "b_small", "b_same").forEach { db.exec("DELETE FROM $it") }
            db.exec("INSERT OR REPLACE INTO b_meta VALUES('resets', ?)", catalog.resets)
        }
    }

    private class Known(val modified: Long, val size: Long, val sum: String?, val state: State, val force: Boolean, val name: String?)

    /** Decides about every file in the phone. Content is read only where the device has a file of the same size. */
    private fun compare(files: List<LocalFile>, stop: () -> Boolean) {
        if (catalog.me == null) throw DeviceException("The device does not know these credentials", 401)
        val known = HashMap<String, Known>()
        db.query("SELECT file, modified, size, sum, state, force, name FROM b_file") {
            known[it.text(0)!!] = Known(it.long(1) ?: 0, it.long(2) ?: 0, it.text(3), State.valueOf(it.text(4)!!), it.long(5) == 1L, it.text(6))
        }
        val gone = known.keys - files.mapTo(HashSet()) { it.key }
        db.tx { gone.filter { known.getValue(it).state != State.SKIPPED }.forEach { db.exec("DELETE FROM b_file WHERE file=?", it) } }
        for (f in files) {
            if (stop()) throw Stopped()
            val old = known[f.key]?.takeIf { it.modified == f.modified && it.size == f.size && it.name == f.name }
            if (old == null) {
                db.exec("INSERT OR REPLACE INTO b_file(file, name, size, modified, state) VALUES(?,?,?,?,'MISSING')",
                    f.key, f.name, f.size, f.modified)
            }
            if (old?.state == State.REFUSED) continue
            if (old?.state == State.WAITING && db.long("SELECT 1 FROM b_sent WHERE sum=?", old.sum) != null) continue
            try {
                val state = judge(f, old, stop)
                if (state != old?.state && !(state == State.MISSING && (old?.state == State.FAILED || old?.state == State.SKIPPED))) set(f.key, state)
            } catch (e: IOException) {
                if (e is DeviceException) throw e
                fail(f.key, reason(e), e.message)    // e.g. deleted a moment ago
            }
        }
    }

    private fun judge(f: LocalFile, old: Known?, stop: () -> Boolean): State {
        val force = old?.force == true
        val named = nameKey(f.name, f.size)
        // The usual case for videos the official app or this one uploaded: same name, same size.
        val byName = if (f.isVideo) catalog.bySum(named) else null
        if (byName != null) {
            // After a failure the name alone is not believed: the device may hold a damaged copy.
            if (old?.state == State.FAILED && uploader.same(f, byName.id) != Uploader.Same.YES) return State.FAILED
            return found(byName, named, force)
        }
        val sameSize = catalog.bySize(f.size)
        val sum = old?.sum ?: if (sameSize.isNotEmpty() || seenBefore()) {
            f.sha1(stop).also { db.exec("UPDATE b_file SET sum=? WHERE file=?", it, f.key) }
        } else null
        if (sum != null) {
            (catalog.bySum(sum) ?: compared(sum) ?: smaller(sum).takeIf { f.isVideo })?.let { return found(it, sum, force) }
            if (db.long("SELECT 1 FROM b_sent WHERE sum=?", sum) != null) return State.WAITING
        }
        // A video renamed in the phone, or a photo the device knows by name only.
        for (there in sameSize.filter { it.video == f.isVideo && it.checksum != sum && (f.isVideo || it.checksum == named) }) {
            if (uploader.same(f, there.id) == Uploader.Same.YES) {
                if (sum != null) same(sum, there)
                return found(there, sum ?: named, force)
            }
        }
        // its original is not even in the trash any more
        if (f.isVideo) smaller(named)?.let { return found(it, sum ?: named, force) }
        if (!force && listOfNotNull(sum, named.takeIf { f.isVideo }).any { db.long("SELECT 1 FROM b_seen WHERE sum=?", it) != null }) {
            return State.REMOVED
        }
        return State.MISSING
    }

    /** Hashing every photo is needed only once something is remembered that could have been deleted since. */
    private fun seenBefore() = db.long("SELECT 1 FROM b_seen LIMIT 1") != null

    private fun found(row: Catalog.Stored, sum: String, force: Boolean): State {
        db.exec("INSERT OR IGNORE INTO b_seen VALUES(?)", sum)
        if (!row.trashed) return State.SAFE
        if (!force) return State.TRASHED
        // Sending it again would only get "duplicate" back; the following upload attempt then confirms the result.
        device.json("POST", "content/recover", JsonArray(listOf(JsonPrimitive(row.id))))
        return State.MISSING
    }

    private fun set(key: String, state: State) = db.exec("UPDATE b_file SET state=?, error=NULL WHERE file=?", state.name, key)

    private fun reason(e: IOException) = if (e is FileChanged) Why.CHANGED else Why.UNREADABLE

    private fun fail(key: String, why: Why, detail: String? = null) {
        val fails = (db.long("SELECT fails FROM b_file WHERE file=?", key) ?: 0) + 1
        // 15 minutes, 30, 60 ... at most a day: a file that keeps failing is never given up silently
        val wait = if (why == Why.THROWN_AWAY) 86400L else minOf(900L shl minOf(fails.toInt() - 1, 7), 86400L)
        db.exec("UPDATE b_file SET state='FAILED', error=?, fails=?, retry_at=? WHERE file=? AND state<>'SKIPPED'",
            why.name + (detail?.let { ":$it" } ?: ""), fails, now() + wait, key)
    }

    private fun sendMissing(files: List<LocalFile>, stop: () -> Boolean, progress: (Progress) -> Unit): Boolean {
        val due = db.query("SELECT file FROM b_file WHERE state='MISSING' OR (state='FAILED' AND retry_at<=?)", now()) { it.text(0)!! }.toHashSet()
        // the newest photos matter most; large videos take long and wait for the rest
        val todo = files.filter { it.key in due }.sortedWith(compareBy<LocalFile> { tooLarge(it) }.thenByDescending { it.modified })
        var trouble: StudioTrouble? = null
        var unfiled = 0
        var sent = false
        todo.forEachIndexed { n, f ->
            if (stop()) throw Stopped()
            if (db.long("SELECT 1 FROM b_file WHERE file=? AND state='SKIPPED'", f.key) != null) return@forEachIndexed      // dropped in the meantime
            progress(Progress(n, todo))
            val began = System.nanoTime()
            val far = viaComputer() || tooLarge(f)      // may be changed during the run
            trouble?.takeIf { far }?.let {
                waits(f.key, it)
                return@forEachIndexed
            }
            sent = true
            try {
                sendOne(f, far, stop) {
                    val waits = if (far || it in 1 until f.size) null else System.currentTimeMillis()
                    progress(Progress(n, todo, it, waits))
                }
                if (far) unfiled = 0
            } catch (_: Refused) {
                set(f.key, State.REFUSED)
            } catch (e: StudioTrouble) {
                device.log("Backup: a file of ${f.size} B did not go through Studio, ${e.word}")
                when {
                    e.lasts -> {
                        trouble = e
                        waits(f.key, e)
                    }
                    e.word == "refused" -> {
                        fail(f.key, Why.THROWN_AWAY)
                        // Each of them means minutes of waiting, and the device may be in trouble.
                        if (++unfiled == UNFILED) trouble = e
                    }
                    else -> fail(f.key, Why.STUDIO, e.word)
                }
            } catch (e: DifferentDevice) {
                throw e
            } catch (e: NoStorage) {
                device.log("Backup: the device has no storage, HTTP ${e.status}")
                throw e         // not the fault of this file, it just waits
            } catch (e: DeviceException) {
                if (e is DeviceResting || e.status == 401 || e.status == 403) throw e
                device.log("Backup: a file of ${f.size} B was not sent, " + if (e.status == 0) "no answer" else "HTTP ${e.status}")
                fail(f.key, if (e.status == 0) Why.NO_ANSWER else Why.REJECTED, e.message)
                // The device is in trouble, and another file would only add to it.
                if (e.status == 0 || e.status >= 500) throw e
            } catch (e: IOException) {
                device.log("Backup: a file of ${f.size} B was not sent, ${reason(e)}")
                fail(f.key, reason(e), e.message)
            }
            if (n < todo.lastIndex) uploader.breathe(began, f.size)
        }
        progress(Progress(todo.size, todo))
        return sent
    }

    private fun tooLarge(f: LocalFile) = f.isVideo && f.size > uploader.whole

    private fun waits(key: String, e: StudioTrouble) =
        db.exec("UPDATE b_file SET state='MISSING', error=? WHERE file=? AND state<>'SKIPPED'", "${Why.STUDIO}:${e.word}", key)

    private fun sendOne(f: LocalFile, far: Boolean, stop: () -> Boolean, progress: (Long) -> Unit) {
        val carrier = if (far) carrier() ?: throw StudioTrouble(StudioTrouble.NONE) else null
        val sum = f.sha1(stop)
        db.exec("UPDATE b_file SET sum=? WHERE file=?", sum, f.key)
        if (db.long("SELECT 1 FROM b_sent WHERE sum=?", sum) != null) return set(f.key, State.WAITING)  // a copy in another folder
        val taken = f.takenAt ?: Dates.fromName(f.name)?.let(Dates::fromWall) ?: f.modified
        progress(0)     // from here on it is up to the device
        val r = carrier?.carry(f, sum, catalog.me!!, stop, progress) ?: uploader.upload(f, taken, stop, progress)
        if (!f.unchanged()) throw FileChanged()
        db.tx {
            db.exec("INSERT OR REPLACE INTO b_sent VALUES(?,?,?,?,?,?,?,?)",
                sum, r.id, f.key, f.name, f.size, taken, if (r.fresh) 1 else 0, now())
            r.smaller?.let { db.exec("INSERT OR REPLACE INTO b_small VALUES(?,?,?)", sum, it.id, it.size) }
                ?: db.exec("DELETE FROM b_small WHERE sum=?", sum)
            set(f.key, State.WAITING)
        }
    }

    private class Pending(val sum: String, val id: Long?, val key: String, val name: String, val size: Long, val taken: Long,
                          val fresh: Boolean, val at: Long)

    /** Looks for accepted files in the catalog and finds out about those the device threw away. Returns how many are not listed. */
    private fun confirm(files: Map<String, LocalFile>, stop: () -> Boolean): Int {
        var unlisted = 0
        val pending = db.query("SELECT sum, id, file, name, size, taken_at, fresh, sent_at FROM b_sent") {
            Pending(it.text(0)!!, it.long(1), it.text(2)!!, it.text(3)!!, it.long(4)!!, it.long(5)!!, it.long(6) == 1L, it.long(7)!!)
        }
        for (p in pending) {
            if (stop()) throw Stopped()
            val exact = catalog.bySum(p.sum) ?: smaller(p.sum)
            val row = exact ?: p.id?.let(catalog::byId)
            if (row == null) unlisted++
            when {
                // Listed, but identified by name only, so its content has to be looked at. Not right after the upload: the
                // device is still busy converting the video.
                row != null && exact == null && p.fresh && now() - p.at < PATIENCE -> Unit
                // The device threw videos away about a minute after it took them, so they are believed only some time later.
                row != null && p.fresh && (row.video || p.size >= LARGE) && now() - p.at < PATIENCE -> Unit
                row != null && exact == null -> {
                    val f = files[p.key]
                    if (f == null || f.size != p.size || !f.unchanged()) forget(p)  // changed in the phone, judged anew
                    else when (uploader.same(f, row.id)) {
                        Uploader.Same.YES -> {
                            same(p.sum, row)
                            settled(p, row)
                        }
                        Uploader.Same.NO -> lost(p, Why.DIFFERENT_THERE)
                        Uploader.Same.UNKNOWN -> Unit
                    }
                }
                row != null -> settled(p, row)
                p.id == null -> if (now() - p.at > PATIENCE) lost(p, Why.NOT_LISTED)
                now() - p.at > PATIENCE && gone(p.id) -> dropped(p)
            }
        }
        return unlisted
    }

    private fun forget(p: Pending) = db.exec("DELETE FROM b_sent WHERE sum=?", p.sum)

    private fun settled(p: Pending, row: Catalog.Stored) = db.tx {
        forget(p)
        db.exec("INSERT OR IGNORE INTO b_seen VALUES(?)", p.sum)
        db.exec("DELETE FROM b_drop WHERE sum=?", p.sum)
        db.exec("UPDATE b_file SET state=?, error=NULL, fails=0, force=0 WHERE sum=?",
            (if (row.trashed) State.TRASHED else State.SAFE).name, p.sum)
        if (p.fresh && row.misses(p.taken) && !row.trashed) db.exec("INSERT OR IGNORE INTO b_undated(id, taken_at) VALUES(?,?)", row.id, p.taken)
    }

    private fun lost(p: Pending, why: Why) = db.tx {
        forget(p)
        db.query("SELECT file FROM b_file WHERE sum=?", p.sum) { it.text(0)!! }.forEach { fail(it, why) }
    }

    private fun dropped(p: Pending) {
        db.exec("DELETE FROM b_small WHERE sum=?", p.sum)
        db.exec("INSERT OR REPLACE INTO b_drop VALUES(?, COALESCE((SELECT n FROM b_drop WHERE sum=?),0)+1)", p.sum, p.sum)
        if (db.long("SELECT n FROM b_drop WHERE sum=?", p.sum)!! >= if (p.size > uploader.whole) 1 else DROPS) return lost(p, Why.THROWN_AWAY)
        db.tx {
            forget(p)
            db.exec("UPDATE b_file SET state='MISSING' WHERE sum=?", p.sum)
        }
    }

    /** A file in processing answers 400 "Please wait", one that was thrown away 404. */
    private fun gone(id: Long) = device.send("GET", "content/$id?size=tn&format=jpeg").status == 404

    /** After an upload in parts the device ignores the date it was given, and over the network drive it is given none, so files without their own get it now. */
    private fun fixDates(): Boolean {
        var any = false
        for ((id, taken) in db.query("SELECT id, taken_at FROM b_undated WHERE tries<5") { it.long(0)!! to it.long(1)!! }) {
            val row = catalog.byId(id)
            if (row == null || !row.misses(taken) || row.trashed || row.edited) {
                db.exec("DELETE FROM b_undated WHERE id=?", id)
                continue
            }
            db.exec("UPDATE b_undated SET tries=tries+1 WHERE id=?", id)
            // without a time zone the device reads taken_at as local time
            val body = JsonObject(mapOf("cids" to JsonArray(listOf(JsonPrimitive(id))), "taken_at" to JsonPrimitive(Dates.toWall(taken))))
            try {
                device.json("PUT", "content", body)
            } catch (e: DeviceException) {
                if (e.status != 400) throw e        // the photo is safe, only its date is not
            }
            any = true
        }
        return any
    }

    private companion object {
        const val PATIENCE = 600L
        const val DROPS = 3
        /** After so many files in a row that the device did not file from its network drive the others wait for the next run. */
        const val UNFILED = 2
        const val LARGE = 10L * 1024 * 1024
        const val ROW = "file, name, size, state, error"
    }
}
