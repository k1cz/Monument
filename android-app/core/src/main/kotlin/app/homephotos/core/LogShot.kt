package app.homephotos.core

private const val MARK = "Log_Video_Version_Info"
private const val TAIL = 4096

/** Samsung writes the mark of a video shot in Log at the very end of the file. The same rule is in Monument Studio (video_compress.py). */
private fun marked(tail: ByteArray) = MARK in String(tail, Charsets.ISO_8859_1)

/** Was this video of the phone shot in Log? */
fun LocalFile.isLog(): Boolean = isVideo && size > TAIL && open().use { it.skipFully(size - TAIL); marked(it.fill(TAIL)) }

/**
 * Which videos on the device were shot in Log. The device does not know, so a video is asked about when it is opened, by one small read of the
 * end of its original, and the answer is kept.
 */
class LogShots(private val device: Device, private val db: Db) {
    private class Known(val size: Long, val name: String, val taken: Long, val sum: String, val log: Boolean?) {
        val able get() = size > TAIL && name.endsWith(".mp4", ignoreCase = true) && (taken <= 86_400 || taken >= SINCE)
    }

    private fun row(id: Long) = db.query("SELECT c.filesize, c.filename, c.taken_at, COALESCE(c.checksum,''), l.log FROM c_content c " +
        "LEFT JOIN b_log l ON l.id=c.id AND l.sum=COALESCE(c.checksum,'') WHERE c.id=? AND c.type=2", id) {
        Known(it.long(0) ?: 0, it.text(1).orEmpty(), it.long(2) ?: 0, it.text(3).orEmpty(), it.long(4)?.let { l -> l == 1L })
    }.firstOrNull()

    /** Could it be in Log, and nobody has checked it yet? */
    fun unknown(id: Long) = row(id)?.let { it.log == null && it.able } == true

    /** Reads the end of the original unless the answer is known already. */
    fun check(id: Long): Boolean {
        val r = row(id) ?: return false
        if (r.log != null || !r.able) return r.log == true
        val tail = device.piece(id, r.size - TAIL, TAIL) { input, start, total ->
            if (start != r.size - TAIL || total != r.size) throw DeviceException("The original is not the one from the catalog")
            input.fill(TAIL)
        }
        if (tail.size != TAIL) throw DeviceException("The answer ended early")
        return marked(tail).also { db.exec("INSERT OR REPLACE INTO b_log VALUES(?,?,?)", id, r.sum, if (it) 1 else 0) }
    }

    fun size(id: Long): Long = row(id)?.size ?: 0

    companion object {
        private const val SINCE = 1_704_067_200L    // 2024, older phones could not do it
    }
}
