package app.homephotos.core

import java.io.IOException
import java.io.InputStream
import java.security.MessageDigest
import java.util.Base64
import okhttp3.MediaType
import okhttp3.MediaType.Companion.toMediaTypeOrNull
import okhttp3.MultipartBody
import okhttp3.RequestBody
import okio.BufferedSink

/** A photo or video in the phone. It is only ever read. */
interface LocalFile {
    /** Stays the same for the same file between runs. */
    val key: String
    val name: String
    val size: Long
    val modified: Long
    val mime: String
    /** Unix seconds, when the phone knows it. */
    val takenAt: Long?
    /** Width to height, and the length of a video, when the phone knows them. */
    val ratio: Float get() = 1f
    val seconds: Long get() = 0

    fun open(): InputStream

    /** Looks at the file again: true while it still has the same size and time of change. */
    fun unchanged(): Boolean
}

/** When it was taken, as well as the phone can tell. */
internal val LocalFile.taken get() = takenAt ?: Dates.fromName(name)?.let(Dates::fromWall) ?: modified

val LocalFile.isVideo get() = mime.startsWith("video/")

class Refused : Exception()
class Stopped : Exception()

/** The file in the phone is no longer what it was when the run started. */
class FileChanged : IOException("File changed while reading")

internal fun sha1(text: String) = MessageDigest.getInstance("SHA-1").digest(text.toByteArray()).hex()

/** The device identifies most videos by name and size only, photos by their content. */
internal fun nameKey(name: String, size: Long) = sha1("${name.lowercase()}.$size")

internal fun LocalFile.sha1(stop: () -> Boolean = { false }): String {
    val md = MessageDigest.getInstance("SHA-1")
    var total = 0L
    open().use { input ->
        val buf = ByteArray(1 shl 16)
        while (true) {
            val n = input.read(buf)
            if (n < 0) break
            if (stop()) throw Stopped()
            md.update(buf, 0, n)
            total += n
        }
    }
    if (total != size) throw FileChanged()
    return md.digest().hex()
}

internal fun InputStream.fill(size: Int): ByteArray {
    val out = ByteArray(size)
    var at = 0
    while (at < size) {
        val n = read(out, at, size - at)
        if (n < 0) break
        at += n
    }
    return if (at == size) out else out.copyOf(at)
}

internal fun InputStream.skipFully(count: Long) {
    var left = count
    while (left > 0) {
        val n = skip(left)
        if (n > 0) left -= n
        else if (read() >= 0) left--
        else throw FileChanged()
    }
}

/** The smaller version of a video that Studio stored in place of the original: the item on the device, its size and its content. */
data class Smaller(val id: Long, val size: Long, val sha1: String)

/** [smaller] when the device got a smaller version, so the original is only in the phone. */
data class Sent(val id: Long?, val fresh: Boolean, val smaller: Smaller? = null)

class Uploader(
    private val device: Device,
    private val part: Int = 10 * 1024 * 1024,
    /** Up to this size a file goes in one piece. */
    internal val whole: Long = WHOLE,
    private val pause: (Long) -> Unit = device::doze,
) {
    /** Gives the device time to breathe after work that began at [began]. A large photo is quickly sent, but the device has to make its pictures. */
    fun breathe(began: Long, size: Long = 0) = pause(maxOf((System.nanoTime() - began) / 1_000_000, size / DIGEST).coerceIn(1000, 10_000))

    /** A picture on the screen may have made the device rest. Nothing was sent then, so a short rest is waited out. */
    private fun <T> patiently(ask: () -> T): T {
        repeat(3) {
            try {
                return ask()
            } catch (e: DeviceResting) {
                if (e.left > 60_000) throw e
                pause(e.left)
            }
        }
        return ask()
    }

    /**
     * Files go in one piece, read from the phone on the way. Only a photo larger than [whole] goes in parts that can be continued after an
     * interruption: the device used to take videos like that too, but in December 2026 it threw most of them away a minute later, see [Carrier].
     */
    fun upload(f: LocalFile, takenAt: Long, stop: () -> Boolean, progress: (Long) -> Unit): Sent {
        val mark = mapOf("Content-Fingerprint-Encoded" to Base64.getEncoder().encodeToString("${f.name}.${f.size}".toByteArray()))
        if (f.size <= whole) {
            val tzo = (Dates.toWall(takenAt) - takenAt) / 60
            val body = form(f, Whole(f, stop, progress)) {
                addFormDataPart("taken_at", "$takenAt")
                addFormDataPart("filesize", "${f.size}")
                addFormDataPart("tzo", "$tzo")
            }
            val r = try {
                answer(patiently { device.send("POST", "content", body, mark, big = true) })
            } catch (e: Whole.Broken) {
                throw e.why
            } catch (e: DeviceException) {
                if (e.status != TOO_LARGE) throw e
                null        // nothing was kept, it has to go in parts
            }
            if (r != null) return r.sent ?: throw DeviceException("The device did not take the whole file")
        }
        val status = patiently { device.send("GET", "content/upload-status", headers = mark + ("taken_at" to "$takenAt")) }
        var at = if (status.status == 200) {
            status.header("content-offset")?.toLongOrNull() ?: status.obj.long("contentOffset") ?: 0
        } else {
            val a = answer(status)
            a.sent?.let { return it.copy(fresh = false) }
            a.next ?: throw DeviceException("Unexpected answer", status.status)
        }
        while (true) {
            if (stop()) throw Stopped()
            if (at !in 0 until f.size) throw DeviceException("The device wants to continue from a place that does not exist")
            progress(at)
            val want = minOf(part.toLong(), f.size - at).toInt()
            val body = f.open().use { it.skipFully(at); it.fill(want) }
            if (body.size != want) throw FileChanged()
            val began = System.nanoTime()
            val a = answer(patiently { device.send("POST", "content/chunk", form(f, Counted(body, f.mime.toMediaTypeOrNull()) { progress(at + it) }) {}, mark + ("Content-Offset" to "$at")) })
            a.sent?.let { return it }
            val next = a.next
            if (next == null || next <= at) throw DeviceException("The upload does not move on")
            at = next
            breathe(began)
        }
    }

    private fun form(f: LocalFile, body: RequestBody, more: MultipartBody.Builder.() -> Unit) =
        MultipartBody.Builder().setType(MultipartBody.FORM)
            .addFormDataPart("file", f.name, body)
            .apply(more).build()

    /** A file straight from the phone, so that its size does not matter. */
    private class Whole(private val f: LocalFile, private val stop: () -> Boolean, private val progress: (Long) -> Unit) : RequestBody() {
        /** Trouble in the phone. An IOException would look like trouble with the device. */
        class Broken(val why: Exception) : RuntimeException(why)

        override fun contentType() = f.mime.toMediaTypeOrNull()
        override fun contentLength() = f.size
        override fun writeTo(sink: BufferedSink) {
            val input = try {
                f.open()
            } catch (e: IOException) {
                throw Broken(e)
            }
            input.use {
                val b = ByteArray(SLICE)
                var at = 0L
                while (at < f.size) {
                    if (stop()) throw Broken(Stopped())
                    val n = try {
                        it.read(b, 0, minOf(SLICE.toLong(), f.size - at).toInt())
                    } catch (e: IOException) {
                        throw Broken(e)
                    }
                    if (n < 0) throw Broken(FileChanged())
                    sink.write(b, 0, n)
                    at += n
                    progress(at)
                }
            }
        }
    }

    /** The same bytes as a plain body, only it says how many of them have gone out. */
    private class Counted(private val bytes: ByteArray, private val type: MediaType?, private val progress: (Long) -> Unit) : RequestBody() {
        override fun contentType() = type
        override fun contentLength() = bytes.size.toLong()
        override fun writeTo(sink: BufferedSink) {
            for (at in bytes.indices step SLICE) {
                val n = minOf(SLICE, bytes.size - at)
                sink.write(bytes, at, n)
                progress(at + n.toLong())
            }
        }
    }

    private class Answer(val sent: Sent?, val next: Long?)

    private fun answer(r: Reply): Answer {
        val o = r.obj
        val next = o.long("nextOffset") ?: o.long("next_offset")
        val kind = o.long("status") ?: when {      // older firmware sent no status
            o.long("duplicateContentId") != null -> DUPLICATE
            next != null -> NEXT
            else -> null
        }
        val id = o.long("contentId") ?: o.long("duplicateContentId") ?: o.long("id") ?: (o["content"] as? kotlinx.serialization.json.JsonObject)?.long("id")
        return when {
            r.status == 400 && kind == UNSUPPORTED -> throw Refused()
            (r.status == 200 || r.status == 409) && kind == NEXT -> Answer(null, next)
            r.status == 409 -> Answer(Sent(id, false), null)
            r.status == 200 && (kind != null || id != null) -> Answer(Sent(id, true), null)
            NoStorage.says(r.message) -> throw NoStorage(r.message!!, r.status)
            else -> throw DeviceException(r.message ?: "HTTP ${r.status}", r.status)
        }
    }

    /** Whether the device gives out a video of this size: its start, middle and end. */
    fun gives(id: Long, size: Long): Same = try {
        val length = minOf(PROBE.toLong(), size).toInt()
        val checks = listOf(0L, (size - length) / 2, size - length).distinct().map { from ->
            pause(1000)
            device.piece(id, from, length) { input, start, total ->
                val there = if (total == size && start == from) input.fill(length) else ByteArray(0)
                when {
                    total != null && total != size -> Same.NO
                    there.size < length -> Same.UNKNOWN
                    // every video begins with a box of this name
                    from == 0L && (length < 8 || String(there, 4, 4, Charsets.ISO_8859_1) != "ftyp") -> Same.NO
                    else -> Same.YES
                }
            }
        }
        if (Same.NO in checks) Same.NO else if (checks.all { it == Same.YES }) Same.YES else Same.UNKNOWN
    } catch (e: DifferentDevice) {
        throw e
    } catch (e: DeviceException) {
        if (e.status == 0 || e.status >= 500) throw e
        Same.UNKNOWN
    }

    enum class Same { YES, NO, UNKNOWN }

    /**
     * Compares the start and the end of the file on the device with the one in the phone. Needed where the device knows
     * a file only by its name and size. Other [places] to compare at can be given, none of them closer to the end than [PROBE].
     */
    fun same(f: LocalFile, id: Long, places: List<Long> = listOf(0L, maxOf(0, f.size - PROBE))): Same = try {
        val length = minOf(PROBE.toLong(), f.size).toInt()
        val checks = places.distinct().map { from ->
            pause(1000)
            device.piece(id, from, length) { input, start, total ->
                when {
                    total != null && total != f.size -> Same.NO
                    start != from -> Same.UNKNOWN       // the device ignored the range
                    else -> {
                        val there = input.fill(length)
                        val here = f.open().use { it.skipFully(from); it.fill(length) }
                        if (there.size < length) Same.UNKNOWN else if (there.contentEquals(here)) Same.YES else Same.NO
                    }
                }
            }
        }
        if (Same.NO in checks) Same.NO else if (checks.all { it == Same.YES }) Same.YES else Same.UNKNOWN
    } catch (e: DifferentDevice) {
        throw e
    } catch (e: DeviceException) {
        if (e.status == 0 || e.status >= 500) throw e
        Same.UNKNOWN
    }

    companion object {
        /** The largest that went through; 67 MB was refused as too large. */
        const val WHOLE = 49_950_000L
        internal const val TOO_LARGE = 413
        internal const val NEXT = 2L
        internal const val DUPLICATE = 3L
        internal const val UNSUPPORTED = 6L
        internal const val PROBE = 256 * 1024
        internal const val SLICE = 64 * 1024
        /** How many bytes of a new file the device is given a millisecond for. */
        private const val DIGEST = 4000L
    }
}
