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

private fun InputStream.skipFully(count: Long) {
    var left = count
    while (left > 0) {
        val n = skip(left)
        if (n > 0) left -= n
        else if (read() >= 0) left--
        else throw FileChanged()
    }
}

data class Sent(val id: Long?, val fresh: Boolean)

class Uploader(
    private val device: Device,
    private val part: Int = 10 * 1024 * 1024,
    private val pause: (Long) -> Unit = Thread::sleep,
) {
    /** Gives the device time to breathe after work that began at [began]. */
    fun breathe(began: Long) = pause(((System.nanoTime() - began) / 1_000_000).coerceIn(1000, 10_000))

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

    /** Photos below one part go in one piece, everything else in parts that can be continued after an interruption. */
    fun upload(f: LocalFile, takenAt: Long, stop: () -> Boolean, progress: (Long) -> Unit): Sent {
        val mark = mapOf("Content-Fingerprint-Encoded" to Base64.getEncoder().encodeToString("${f.name}.${f.size}".toByteArray()))
        if (!f.isVideo && f.size < part) {
            val body = f.open().use { it.fill(f.size.toInt()) }
            if (body.size.toLong() != f.size) throw FileChanged()
            val tzo = (Dates.toWall(takenAt) - takenAt) / 60
            val r = answer(patiently { device.send("POST", "content", form(f, body, progress) {
                addFormDataPart("taken_at", "$takenAt")
                addFormDataPart("filesize", "${f.size}")
                addFormDataPart("tzo", "$tzo")
            }, mark) })
            return r.sent ?: throw DeviceException("The device did not take the whole file")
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
            val a = answer(patiently { device.send("POST", "content/chunk", form(f, body, { progress(at + it) }) {}, mark + ("Content-Offset" to "$at")) })
            a.sent?.let { return it }
            val next = a.next
            if (next == null || next <= at) throw DeviceException("The upload does not move on")
            at = next
            breathe(began)
        }
    }

    private fun form(f: LocalFile, body: ByteArray, progress: (Long) -> Unit, more: MultipartBody.Builder.() -> Unit) =
        MultipartBody.Builder().setType(MultipartBody.FORM)
            .addFormDataPart("file", f.name, Counted(body, f.mime.toMediaTypeOrNull(), progress))
            .apply(more).build()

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
            else -> throw DeviceException(r.message ?: "HTTP ${r.status}", r.status)
        }
    }

    enum class Same { YES, NO, UNKNOWN }

    /**
     * Compares the start and the end of the file on the device with the one in the phone. Needed where the device knows
     * a file only by its name and size.
     */
    fun same(f: LocalFile, id: Long): Same = try {
        val length = minOf(PROBE.toLong(), f.size).toInt()
        val checks = listOf(0L, f.size - length).distinct().map { from ->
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

    private companion object {
        const val NEXT = 2L
        const val DUPLICATE = 3L
        const val UNSUPPORTED = 6L
        const val PROBE = 256 * 1024
        const val SLICE = 64 * 1024
    }
}
