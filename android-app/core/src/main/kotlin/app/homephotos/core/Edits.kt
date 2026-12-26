package app.homephotos.core

import java.io.ByteArrayInputStream
import java.io.File
import java.io.IOException
import java.security.MessageDigest
import java.time.Instant
import java.time.temporal.ChronoUnit
import java.util.Base64
import java.util.zip.GZIPInputStream
import kotlinx.serialization.SerializationException
import kotlinx.serialization.json.Json
import kotlinx.serialization.json.JsonArray
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.booleanOrNull
import okhttp3.MediaType.Companion.toMediaType
import okhttp3.MultipartBody
import okhttp3.RequestBody.Companion.toRequestBody

/** A turned copy of a photo; [width] and [height] are those it had before. */
class Turned(val jpeg: ByteArray, val width: Int, val height: Int)

enum class Problem {
    /** The device did not answer, so nobody knows whether the change was made. */
    SILENT,
    /** The device said no. */
    REFUSED,
    /** The photo is of another user, in the trash or a video. */
    NOT_ALLOWED,
    /** Cropped or colored in the device's own app; turning it here would lose that. */
    EDITED_ELSEWHERE,
    TOO_LARGE,
    /** The device hands out a changed copy in place of the original, so it would be turned twice. */
    NOT_ORIGINAL,
    /** The device did not give back the same original afterwards, so the change was taken back. */
    ORIGINAL_CHANGED,
}

class EditFailed(val problem: Problem, cause: Throwable? = null) : IOException(problem.name, cause)

/**
 * Turns photos the way the device's own app does it: the device gets a turned copy and a description of the change, keeps the original
 * and can go back to it. The original is kept in [safe] until the device proves that it still has it.
 * [draw] turns the picture clockwise; it returns null when the phone has not enough memory for that.
 */
class Turner(private val device: Device, private val catalog: Catalog, private val safe: File,
             private val pause: (Long) -> Unit = Thread::sleep, private val draw: (ByteArray, Int) -> Turned?) {

    /** Turns the photo by so many degrees clockwise from how it is shown now. */
    fun turn(id: Long, by: Int) {
        try {
            val stored = catalog.byId(id)
            if (stored == null || stored.video || stored.trashed) throw EditFailed(Problem.NOT_ALLOWED)
            val (now, source) = source(id)
            val to = Math.floorMod(now + by, 360)
            if (to == now) return
            safe.mkdirs()
            val copy = safe.resolve("$id")
            copy.outputStream().use { device.download(id, it, pause = pause) }
            val before = copy.sum()
            if (stored.edited && stored.checksum.length == before.length && !stored.checksum.equals(before, ignoreCase = true)) {
                copy.delete()
                throw EditFailed(Problem.NOT_ORIGINAL)
            }
            val picture = if (to == 0) null else draw(source, to) ?: run { copy.delete(); throw EditFailed(Problem.TOO_LARGE) }
            val version = catalog.version(id)
            pause(500)
            catalog.turned += id
            val failure = try {
                save(id, to, picture)
                null
            } catch (e: DeviceException) {
                e
            }
            // Checked only when the device has finished its work, as it could change its mind about the original until then.
            if (failure == null) settle(id, version)
            check(id, before, source)
            copy.delete()
            // An error may come after the change was made, and only the photo itself says what is true.
            if (failure != null) {
                val left = source(id).first
                if (left == 0) catalog.turned -= id
                if (left != to) throw EditFailed(if (failure.status == 0) Problem.SILENT else Problem.REFUSED, failure)
                settle(id, version)
            }
            if (to == 0) catalog.turned -= id
        } catch (e: DeviceException) {
            throw EditFailed(if (e.status in 400..499) Problem.REFUSED else Problem.SILENT, e)
        }
    }

    /** By how many degrees the device shows the photo turned. Null when it was changed in another way too. */
    fun turned(id: Long): Int? = if (catalog.db.long("SELECT 1 FROM c_content WHERE id=? AND COALESCE(edited,0)<>0", id) == null) 0 else device.rotation(id)

    /** Downloads the original and says by how many degrees it has to be turned to look like on the device. */
    fun original(id: Long, to: File, stop: () -> Boolean): Int {
        val turned = turned(id) ?: throw EditFailed(Problem.EDITED_ELSEWHERE)
        to.outputStream().use { device.download(id, it, stop = stop, pause = pause) }
        if (turned == 0) return 0
        val sum = catalog.db.query("SELECT checksum FROM c_content WHERE id=?", id) { it.text(0) }.firstOrNull().orEmpty()
        val now = to.sum()
        // in place of the original the device may hand out a copy that is turned already
        return if (sum.length == now.length && !sum.equals(now, ignoreCase = true)) 0 else turned
    }

    /** How the photo is turned now, and its original as JPEG. */
    private fun source(id: Long): Pair<Int, ByteArray> {
        val r = device.bytes("content/$id?size=orig&format=jpeg")
        return (rotation(r.header("X-Monument-Edits")) ?: throw EditFailed(Problem.EDITED_ELSEWHERE)) to r.bytes
    }

    private fun save(id: Long, to: Int, picture: Turned?) {
        if (picture == null) {
            device.json("DELETE", "content/$id/edit")
            return
        }
        val now = Instant.now().truncatedTo(ChronoUnit.SECONDS).toString().replace("Z", "+00:00")
        fun obj(vararg p: Pair<String, Any>) = JsonObject(p.associate { (k, v) ->
            k to when (v) {
                is Int -> JsonPrimitive(v)
                is Boolean -> JsonPrimitive(v)
                is String -> JsonPrimitive(v)
                else -> v as kotlinx.serialization.json.JsonElement
            }
        })
        // the format of the editor in the device's own app, so that it can open the change and take it back
        val edits = obj("version" to "3.10.0", "image" to obj("width" to picture.width, "height" to picture.height, "type" to "image/jpeg"),
            "meta" to obj("platform" to "android", "version" to "3.10.0", "createdAt" to now),
            "operations" to JsonArray(listOf(obj("type" to "orientation",
                "options" to obj("rotation" to to, "flipHorizontally" to false, "flipVertically" to false)))))
        val r = device.send("POST", "content/$id/edit", MultipartBody.Builder().setType(MultipartBody.FORM)
            .addFormDataPart("file", "image_$id.jpg", picture.jpeg.toRequestBody("image/jpg".toMediaType()))
            .addFormDataPart("filesize", "${picture.jpeg.size}").addFormDataPart("edits", "$edits").addFormDataPart("editor_version", "1").build())
        if (r.status !in 200..299) throw DeviceException(r.message ?: "HTTP ${r.status}", r.status)
    }

    private fun check(id: Long, before: String, source: ByteArray) {
        val now = safe.resolve("$id.now")
        val same = try {
            now.outputStream().use { device.download(id, it, pause = pause) }
            // the same picture may come in another wrapping
            now.sum() == before || device.bytes("content/$id?size=orig&format=jpeg").bytes.contentEquals(source)
        } finally {
            now.delete()
        }
        if (same) return
        val version = catalog.version(id)
        device.json("DELETE", "content/$id/edit")
        settle(id, version)
        catalog.turned -= id
        throw EditFailed(Problem.ORIGINAL_CHANGED)
    }

    /** The device answers at once, but draws the new thumbnails a few seconds later and only then says so in its log. */
    private fun settle(id: Long, version: Long) {
        for (wait in longArrayOf(500, 1500, 2000, 3000, 5000, 10_000)) {
            pause(wait)
            try {
                catalog.sync(device)
            } catch (_: DeviceException) {
                return      // the change is saved, the copy of the catalog catches up later
            }
            if (catalog.version(id) != version) return
        }
    }

    private fun File.sum(): String {
        val md = MessageDigest.getInstance("SHA-1")
        inputStream().use { i ->
            val b = ByteArray(1 shl 16)
            while (true) md.update(b, 0, i.read(b).also { if (it < 0) return@use })
        }
        return md.digest().hex()
    }

    companion object {
        /** Degrees described by the header; null when the photo was changed in another way too. */
        internal fun rotation(header: String?): Int? {
            if (header.isNullOrEmpty()) return 0
            try {
                var raw = Base64.getDecoder().decode(header)
                if (raw.size > 1 && raw[0] == 0x1f.toByte() && raw[1] == 0x8b.toByte()) raw = GZIPInputStream(ByteArrayInputStream(raw)).use { it.readBytes() }
                val steps = (Json.parseToJsonElement(raw.decodeToString()) as? JsonObject)?.get("operations") as? JsonArray ?: return null
                var out = 0L
                for (s in steps) {
                    val o = (s as? JsonObject)?.get("options") as? JsonObject ?: return null
                    fun flip(name: String) = (o[name] as? JsonPrimitive)?.booleanOrNull == true
                    if (s.text("type") != "orientation" || flip("flipHorizontally") || flip("flipVertically")) return null
                    out += o.long("rotation") ?: 0
                }
                return if (steps.isNotEmpty() && out % 90 == 0L) Math.floorMod(out, 360L).toInt() else null
            } catch (_: IllegalArgumentException) {
                return null
            } catch (_: SerializationException) {
                return null
            } catch (_: IOException) {
                return null
            }
        }
    }
}

/** [wrong] photos did not get their date, [held] of them because they are turned or edited. A [silent] device should not be asked for anything more now. */
data class Redated(val wrong: Int, val silent: Boolean, val held: Int = 0)

/** Dates on the device, with a memory of what they were before. The files themselves stay as they are. */
class Redate(private val device: Device, private val catalog: Catalog, private val db: Db, private val pause: (Long) -> Unit = Thread::sleep) {
    init {
        db.exec("CREATE TABLE IF NOT EXISTS b_dates(id INTEGER PRIMARY KEY, old INTEGER NOT NULL, new INTEGER NOT NULL)")
    }

    /**
     * Writes wall times and says how many of the photos did not get theirs. Photos of others are left out, and so are turned and edited ones, see
     * [Catalog.dateHeld]. [stop] is asked between requests.
     */
    fun set(dates: Map<Long, Long>, stop: () -> Boolean = { false }, progress: (Int) -> Unit = {}): Redated {
        var silent = false
        try {
            catalog.sync(device)        // a photo may have been turned elsewhere a moment ago
        } catch (_: DeviceException) {
            return Redated(dates.size, true)
        }
        val held = dates.keys.count(catalog::dateHeld)
        val own = dates.filter { (id, at) -> at > NONE && catalog.byId(id)?.let { !it.trashed && !it.edited } == true }
        val before = own.keys.associateWith { catalog.taken(it) }
        var done = 0
        for ((at, ids) in own.entries.groupBy({ it.value }, { it.key })) {
            if (stop()) break
            if (done > 0) pause(500)
            try {
                device.json("PUT", "content", JsonObject(mapOf("cids" to JsonArray(ids.map(::JsonPrimitive)), "taken_at" to JsonPrimitive(at))))
            } catch (e: DeviceException) {
                if (e.status !in 400..499) {      // it does not answer, so it is left alone
                    silent = true
                    break
                }
            }
            done += ids.size
            progress(done)
        }
        fun right() = own.count { (id, at) -> catalog.taken(id) == at }
        for (wait in longArrayOf(0, 400, 800, 1500, 3000)) {
            pause(wait)
            try {
                catalog.sync(device)
            } catch (_: DeviceException) {
                silent = true
                break
            }
            if (right() == own.size) break
        }
        for ((id, at) in own) {
            val old = before[id]
            if (catalog.taken(id) != at || old == null || old == at) continue
            val first = db.long("SELECT old FROM b_dates WHERE id=? AND new=?", id, old) ?: old
            if (first == at) db.exec("DELETE FROM b_dates WHERE id=?", id)
            else db.exec("INSERT OR REPLACE INTO b_dates VALUES(?,?,?)", id, first, at)
        }
        return Redated(dates.size - right(), silent, held)
    }

    /** What the date was before it was changed here, unless somebody else has changed it since. */
    fun original(id: Long): Long? = db.long("SELECT old FROM b_dates WHERE id=? AND new=?", id, catalog.taken(id) ?: return null)

    private companion object {
        const val NONE = 86_400L        // up to here it means "no date" to the device
    }
}
