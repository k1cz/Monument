package app.homephotos.core

import java.io.File
import java.io.IOException
import java.time.Instant
import java.time.ZoneId
import java.time.format.DateTimeFormatter

/**
 * What went wrong, kept in the phone until the user sends it to somebody. Keys, codes from the screen of the computer, addresses,
 * and names of people and files never get in: texts from outside go through [plain], and what was sent is not written at all.
 */
class Journal(dir: File, private val limit: Long = 256 * 1024, private val now: () -> Instant = Instant::now) {
    private val file = dir.resolve("journal.txt")
    private val older = dir.resolve("journal.old.txt")
    private var last: String? = null
    private var repeated = 0

    @Synchronized
    fun add(what: String) {
        if (what == last) {     // a silent device would fill the file with one sentence
            repeated++
            return
        }
        try {
            flush()
            write(what)
            last = what
            if (file.length() > limit) {
                older.delete()
                file.renameTo(older)
            }
        } catch (_: IOException) {
            // A full phone must not stop the app because of its notes.
        }
    }

    private fun flush() {
        if (repeated > 0) file.appendText("    (the same again, $repeated×)\n")
        repeated = 0
    }

    private fun write(what: String) = file.appendText("${TIME.format(now().atZone(ZoneId.systemDefault()))}  $what\n")

    @Synchronized
    fun text(): String = try {
        flush()
        listOf(older, file).filter { it.exists() }.joinToString("") { it.readText() }
    } catch (_: IOException) {
        ""
    }

    @Synchronized
    fun clear() {
        file.delete()
        older.delete()
        last = null
        repeated = 0
    }

    companion object {
        private val TIME = DateTimeFormatter.ofPattern("yyyy-MM-dd HH:mm:ss")
        private val WORD = Regex("[a-z]{1,20}")
        private val KNOWN = setOf("Person", "Validation", "Invalid", "No", "Not", "Missing", "Unknown", "Internal", "HTTP", "SQLite")

        /** Common words stay. Anything that could be a name, an address or a key becomes "…", and so does every word of [sent]. */
        fun plain(text: String, sent: String = ""): String {
            val secret = Regex("[\\p{L}\\p{N}]+").findAll(sent).map { it.value.lowercase() }.toSet()
            return text.take(300).split(Regex("\\s+")).map { raw ->
                val word = raw.trim('.', ',', ':', ';', '!', '?', '(', ')')
                if ((WORD.matches(word) || word in KNOWN) && word.lowercase() !in secret) word else "…"
            }.fold(mutableListOf<String>()) { all, w -> all.apply { if (w != "…" || lastOrNull() != "…") add(w) } }.joinToString(" ")
        }

        /** What happened and where in the code. */
        fun describe(e: Throwable): String = generateSequence(e) { it.cause }.take(5).joinToString("\n  caused by ") { t ->
            (listOf(brief(t)) + t.stackTrace.take(25).map { "    at $it" }).joinToString("\n")
        }

        fun brief(e: Throwable): String = e.javaClass.name.substringAfterLast('.') + (e.message?.let { ": ${plain(it)}" } ?: "")
    }
}
