package app.homephotos.core

import java.io.IOException

/** Whether a file may leave the phone. Only [HERE] says yes. */
enum class Proof {
    /** The device lists it as the user's own, has had it for at least a day, and gave out the same content a moment ago. */
    HERE,
    /** Not on the device, or in its trash. */
    ABSENT,
    /** The device has something else of the same name and size. */
    DIFFERENT,
    /** On the device for less than a day. It has thrown files away some time after it took them. */
    FRESH,
    /** The file in the phone could not be read or was changed. */
    UNREADABLE,
    /** The device did not give the file out. */
    SILENT,
    /** The device has a smaller version only, and Studio, which made it, did not confirm that. */
    UNCONFIRMED,
    /** The device has a smaller version of a video of the same name and size, but nothing is left to tell that it is this one. */
    UNSURE,
}

/** A file of the phone that the device had at the last look. [last]: the device has a smaller version only, of [size] bytes, so this is the last copy in full quality. */
data class Leaving(val file: LocalFile, val id: Long, val last: Boolean = false, val size: Long = 0)

/**
 * Finds what can leave the phone because the device has it. What the app remembers about a backup is good enough for an offer only: before
 * a file is deleted, its content is compared with the device again. This never deletes anything itself.
 */
class Freeing(private val db: Db, private val catalog: Catalog, private val backup: Backup, private val device: Device,
              private val uploader: Uploader = Uploader(device),
              /** Asks Studio about the originals of which it stored a smaller version, see [Studio.smaller]. Null when it does not answer. */
              private val smaller: (List<Pair<String, Long>>, Long) -> Map<String, Pair<Smaller, String>>? = { _, _ -> null },
              private val now: () -> Long = { System.currentTimeMillis() / 1000 }) {
    init {
        // The highest number on the device at a time. Numbers only grow, so what is under an old mark has been there at least since then.
        db.exec("CREATE TABLE IF NOT EXISTS b_top(at INTEGER PRIMARY KEY, id INTEGER NOT NULL, resets INTEGER NOT NULL)")
    }

    /** To be called now and then after the catalog was read. */
    fun remember() {
        if (!catalog.complete) return
        val at = now()
        db.tx {
            db.exec("DELETE FROM b_top WHERE resets<>? OR at>?", catalog.resets, at)
            if ((db.long("SELECT MAX(at) FROM b_top") ?: 0) > at - HOUR) return@tx
            db.exec("INSERT OR REPLACE INTO b_top VALUES(?,?,?)", at, catalog.top(), catalog.resets)
            db.exec("DELETE FROM b_top WHERE at<(SELECT MAX(at) FROM b_top WHERE at<=?)", at - DAY)
        }
    }

    /** Everything up to this number has been on the device for at least a day. */
    private fun settled() = db.long("SELECT MAX(id) FROM b_top WHERE at<=? AND resets=?", now() - DAY, catalog.resets) ?: 0

    /** False on the first day, when nothing can be proved yet. */
    val ready get() = settled() > 0

    /** Files taken before a time that are on the device as far as the phone knows. */
    fun offer(files: List<LocalFile>, before: Long): List<Leaving> {
        if (!catalog.complete || catalog.me == null) return emptyList()
        return files.filter { (it.takenAt ?: it.modified) < before }.mapNotNull { f ->
            val row = backup.stored(f)
            if (row == null || row.trashed || row.video != f.isVideo) null else backup.isSmaller(f).let { Leaving(f, row.id, it, if (it) row.size else 0) }
        }
    }

    /**
     * Asks Studio about the videos whose original is not on the device, or is in its trash: a smaller version may have taken its place.
     * Nothing is read, neither here nor on the device. True when something new was learned, null when Studio did not answer.
     */
    fun learn(files: List<LocalFile>): Boolean? {
        val me = catalog.me?.takeIf { catalog.complete } ?: return false
        val open = files.filter { f -> f.isVideo && backup.stored(f).let { it == null || it.trashed } }.flatMap { f -> backup.keys(f).map { it to f.size } }
        if (open.isEmpty()) return false
        val found = smaller(open, me) ?: return null
        found.forEach { (sum, it) -> backup.pair(sum, it.first) }
        return found.isNotEmpty()
    }

    /** Compares the files with the device one by one. Trouble with the device ends it with an exception; [each] has told what was found by then. */
    fun prove(files: List<LocalFile>, stop: () -> Boolean, each: (Leaving, Proof) -> Unit) {
        catalog.sync(device)
        remember()
        val settled = settled()
        for (f in files) {
            if (stop()) throw Stopped()
            var id = 0L
            var last = false
            val proof = prove(f, settled, stop) { n, small ->
                id = n
                last = small
            }
            each(Leaving(f, id, last), proof)
        }
    }

    private fun prove(f: LocalFile, settled: Long, stop: () -> Boolean, found: (Long, Boolean) -> Unit): Proof {
        val sum = try {
            // read anew: what is remembered may belong to another content by now
            if (f.unchanged()) f.sha1(stop) else return Proof.UNREADABLE
        } catch (_: IOException) {
            return Proof.UNREADABLE
        }
        val exact = catalog.bySum(sum)
        // the device knows most videos, and maybe what came over its network drive, by their name and size only
        val row = exact ?: backup.compared(sum) ?: (if (f.isVideo) catalog.bySum(nameKey(f.name, f.size)) else null)
        if (f.isVideo && (row == null || row.trashed)) {
            // Studio may know the content although it was asked by the name only so far
            if (backup.smaller(sum) == null) catalog.me?.let { smaller(listOf(sum to f.size), it) }?.get(sum)?.let { backup.pair(sum, it.first) }
            backup.smaller(sum)?.let {
                found(it.id, true)
                return small(f, sum, it, settled)
            }
            val named = nameKey(f.name, f.size)
            backup.smaller(named)?.let {
                found(it.id, true)
                // A name and a size are not enough for the last copy in full quality: it is compared with the original in the device's trash.
                if (row == null) return Proof.UNSURE
                val same = compare(f, row.id, exact != null)
                return if (same == Proof.HERE) small(f, named, it, settled) else if (same == Proof.SILENT) Proof.UNSURE else same
            }
        }
        if (row == null || row.trashed || row.video != f.isVideo) return Proof.ABSENT
        found(row.id, false)
        return if (row.id > settled) Proof.FRESH else compare(f, row.id, exact != null)
    }

    private fun compare(f: LocalFile, id: Long, exact: Boolean): Proof {
        val end = maxOf(0, f.size - Uploader.PROBE)
        val same = try {
            uploader.same(f, id, if (exact) listOf(0L, end) else (0..PLACES).map { end * it / PLACES })
        } catch (e: DeviceException) {
            throw e
        } catch (_: IOException) {
            return Proof.UNREADABLE
        }
        return when {
            same == Uploader.Same.NO -> Proof.DIFFERENT
            same == Uploader.Same.UNKNOWN -> Proof.SILENT
            !f.unchanged() -> Proof.UNREADABLE
            else -> Proof.HERE
        }
    }

    /** The content is another one by nature, so Studio has to say again that it belongs together, and the device has to have exactly that item. */
    private fun small(f: LocalFile, sum: String, row: Catalog.Stored, settled: Long): Proof {
        if (row.trashed) return Proof.ABSENT
        if (row.id > settled) return Proof.FRESH
        val (it, checksum) = smaller(listOf(sum to f.size), catalog.me ?: return Proof.ABSENT)?.get(sum) ?: return Proof.UNCONFIRMED
        if (it.id != row.id || it.size != row.size || checksum != row.checksum) return Proof.UNCONFIRMED
        return when (uploader.gives(row.id, row.size)) {
            Uploader.Same.NO -> Proof.DIFFERENT
            Uploader.Same.UNKNOWN -> Proof.SILENT
            Uploader.Same.YES -> if (f.unchanged()) Proof.HERE else Proof.UNREADABLE
        }
    }

    /** The last look before the system is asked to delete: those of the proved files that are still on the device and unchanged in the phone. */
    fun still(proved: List<Leaving>): List<LocalFile> {
        catalog.sync(device)
        return proved.filter { (f, id, _) -> catalog.byId(id)?.let { !it.trashed && it.video == f.isVideo } == true && f.unchanged() }.map { it.file }
    }

    private companion object {
        const val HOUR = 3600L
        const val DAY = 24 * HOUR
        /** Into how many stretches a file known by its name is divided; it is compared at the ends of all of them. */
        const val PLACES = 8
    }
}
