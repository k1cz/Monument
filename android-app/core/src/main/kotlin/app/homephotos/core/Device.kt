package app.homephotos.core

import java.io.IOException
import java.io.InputStream
import java.io.OutputStream
import java.net.InetAddress
import java.net.InetSocketAddress
import java.net.Socket
import java.security.MessageDigest
import java.security.cert.CertificateException
import java.security.cert.X509Certificate
import java.util.TimeZone
import java.util.concurrent.Executors
import java.util.concurrent.TimeUnit
import java.util.concurrent.atomic.AtomicBoolean
import javax.net.ssl.SSLContext
import javax.net.ssl.SSLSocketFactory
import javax.net.ssl.X509TrustManager
import kotlinx.serialization.json.Json
import kotlinx.serialization.json.JsonElement
import kotlinx.serialization.json.JsonNull
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.contentOrNull
import kotlinx.serialization.json.doubleOrNull
import kotlinx.serialization.json.longOrNull
import okhttp3.Call
import okhttp3.Dispatcher
import okhttp3.HttpUrl
import okhttp3.HttpUrl.Companion.toHttpUrl
import okhttp3.MediaType.Companion.toMediaType
import okhttp3.Interceptor
import okhttp3.OkHttpClient
import okhttp3.Protocol
import okhttp3.Request
import okhttp3.RequestBody
import okhttp3.RequestBody.Companion.toRequestBody
import okhttp3.Response
import okhttp3.ResponseBody.Companion.asResponseBody
import okio.ForwardingSource
import okio.buffer

/** What the user enters once. [auth] is the key to every photo on the device. */
data class Credentials(val host: String, val port: Int, val clid: String, val auth: String, val serial: String) {
    override fun toString() = "Credentials($host:$port)"    // the key must not reach a log
}

/** The device did not answer or answered with an error that is worth trying again later. */
open class DeviceException(message: String, val status: Int = 0, cause: Throwable? = null) : IOException(message, cause)

/** Somebody else answers on the saved address, or the device got a new certificate. */
class DifferentDevice(val fingerprint: String) : DeviceException("Certificate changed")

/** The device has no place for files: its storage is full, gone or not ready. No other file would fare better. */
class NoStorage(message: String, status: Int) : DeviceException(message, status) {
    companion object {
        fun says(message: String?) = message?.contains("no volume available", ignoreCase = true) == true
    }
}

/** An answer that is not JSON. */
internal class Raw(val header: (String) -> String?, val bytes: ByteArray)

class Reply(val status: Int, val header: (String) -> String?, val json: JsonElement) {
    val obj get() = json as? JsonObject ?: JsonObject(emptyMap())
    val message get() = obj.message()
}

private fun JsonObject.message(): String? =
    text("message") ?: (this["ui"] as? JsonObject)?.text("message") ?: (this["error"] as? JsonObject)?.text("message")

internal fun JsonObject.text(key: String) = (this[key] as? JsonPrimitive)?.contentOrNull
internal fun JsonObject.long(key: String) =
    (this[key] as? JsonPrimitive)?.takeIf { !it.isString }?.let { it.longOrNull ?: it.doubleOrNull?.toLong() }

/**
 * The device signs its certificate itself, so the usual check against known authorities cannot work.
 * Instead the app remembers the key of the device it was paired with and talks to no other one. Without it the
 * credentials would go to whatever answers on the same address in a foreign Wi-Fi.
 */
internal class PinnedKey(private val pin: String?) : X509TrustManager {
    @Volatile var seen: String? = null

    override fun checkServerTrusted(chain: Array<X509Certificate>, authType: String) {
        val key = MessageDigest.getInstance("SHA-256").digest(chain[0].publicKey.encoded).hex()
        seen = key
        if (pin != null && key != pin) throw CertificateException("Unexpected device key")
    }

    override fun checkClientTrusted(chain: Array<X509Certificate>, authType: String) = throw CertificateException()
    override fun getAcceptedIssuers() = emptyArray<X509Certificate>()
}

/**
 * A device that hangs still takes connections, it only never says a word. Without this the first answer would be awaited as long as the
 * answer to a whole sent file. Once the connection stands, the client sets its own limit.
 */
private class QuickHello(private val real: SSLSocketFactory, private val limit: Int) : SSLSocketFactory() {
    override fun createSocket(s: Socket, host: String, port: Int, autoClose: Boolean): Socket {
        s.soTimeout = limit
        return real.createSocket(s, host, port, autoClose)
    }

    override fun createSocket(): Socket = real.createSocket()
    override fun createSocket(host: String, port: Int): Socket = real.createSocket(host, port)
    override fun createSocket(host: String, port: Int, local: InetAddress, localPort: Int): Socket = real.createSocket(host, port, local, localPort)
    override fun createSocket(host: InetAddress, port: Int): Socket = real.createSocket(host, port)
    override fun createSocket(address: InetAddress, port: Int, local: InetAddress, localPort: Int): Socket = real.createSocket(address, port, local, localPort)
    override fun getDefaultCipherSuites(): Array<String> = real.defaultCipherSuites
    override fun getSupportedCipherSuites(): Array<String> = real.supportedCipherSuites
}

internal fun pinnedClient(trust: PinnedKey, connectSeconds: Long, helloSeconds: Long = HELLO): OkHttpClient {
    val ssl = SSLContext.getInstance("TLS").apply { init(null, arrayOf(trust), null) }
    return OkHttpClient.Builder()
        .sslSocketFactory(QuickHello(ssl.socketFactory, (helloSeconds * 1000).toInt()), trust)
        .hostnameVerifier { _, _ -> true }      // identity is the pinned key, the name in the certificate is not used
        // The device expects a new connection for every request, as its own app makes them. Connections kept open stay
        // open on its side too, and it may have only a few to give.
        .protocols(listOf(Protocol.HTTP_1_1))
        .addInterceptor { it.proceed(it.request().newBuilder().header("Connection", "close").build()) }
        .retryOnConnectionFailure(false)
        .followRedirects(false)                 // a redirect could carry the credentials elsewhere
        .followSslRedirects(false)
        .connectTimeout(connectSeconds, TimeUnit.SECONDS)
        .build()
}

internal fun ByteArray.hex() = joinToString("") { "%02x".format(it) }

data class FoundDevice(val fingerprint: String, val version: String?)

/** How long the device may take before it answers a new connection. */
private const val HELLO = 30L

private const val VERSION = "v2/device/version"

/** Asks an address who it is, without sending any credentials. */
fun identify(host: String, port: Int, timeoutSeconds: Long = 5, path: String = VERSION): FoundDevice {
    val trust = PinnedKey(null)
    val client = pinnedClient(trust, timeoutSeconds).newBuilder().callTimeout(timeoutSeconds * 2, TimeUnit.SECONDS).build()
    try {
        val url = HttpUrl.Builder().scheme("https").host(host).port(port).addPathSegments(path).build()
        client.newCall(Request.Builder().url(url).build()).execute().use { r ->
            val info = parse(r.peekBody(4096).string()) as? JsonObject
            if (!r.isSuccessful || info == null || ("version" !in info && "build" !in info)) {
                throw DeviceException("Not a photo device", r.code)
            }
            return FoundDevice(trust.seen!!, info.text("version"))
        }
    } catch (e: DeviceException) {
        throw e
    } catch (e: IOException) {
        throw DeviceException(e.message ?: "No answer", cause = e)
    } catch (e: IllegalArgumentException) {
        throw DeviceException("Bad address", cause = e)
    } finally {
        client.connectionPool.evictAll()
        client.dispatcher.executorService.shutdown()
    }
}

internal fun parse(text: String): JsonElement = try {
    Json.parseToJsonElement(text)
} catch (_: Exception) {
    JsonNull
}

/**
 * Looks through home networks (prefixes such as "192.168.1") for photo devices. Given the [fingerprint] of the paired one it
 * finds just that one, for example after the router gave it another address. No credentials are sent.
 */
fun search(networks: Collection<String>, port: Int, fingerprint: String? = null, path: String = VERSION): Map<String, FoundDevice> {
    val pool = Executors.newFixedThreadPool(48)
    try {
        return networks.flatMap { n -> (1..254).map { "$n.$it" } }.map { host ->
            host to pool.submit<FoundDevice?> {
                try {
                    // most addresses are empty: a bare connection finds that out cheaply
                    Socket().use { it.connect(InetSocketAddress(host, port), 1000) }
                    identify(host, port, 4, path)
                } catch (_: IOException) {
                    null
                }
            }
        }.mapNotNull { (host, f) -> f.get()?.let { host to it } }.toMap()
            .filterValues { fingerprint == null || it.fingerprint == fingerprint }
    } finally {
        pool.shutdownNow()
    }
}

class Device internal constructor(
    private val base: HttpUrl,
    private val who: Credentials,
    private val trust: PinnedKey,
    now: () -> Long = ::uptime,
    /** Gets failed and slow requests, see [Journal]. */
    internal val log: (String) -> Unit = {},
) {
    constructor(who: Credentials, fingerprint: String, log: (String) -> Unit = {}) :
        this(HttpUrl.Builder().scheme("https").host(who.host).port(who.port).build(), who, PinnedKey(fingerprint), log = log)

    private val client = pinnedClient(trust, 10).newBuilder()
        .addInterceptor { chain ->
            val r = chain.request()
            // Pictures come through this client too: never sign a request that leaves the device.
            if (r.url.host != base.host || r.url.port != base.port) throw IOException("Foreign address")
            chain.proceed(r.newBuilder()
                .header("clid", who.clid).header("Authorization", who.auth)
                .header("X-Monument-Serial", who.serial).header("X-Monument-Client-Type", "android")
                .header("X-Monument-Client-Timezone", TimeZone.getDefault().id).header("mduid", "1")
                .build())
        }.build()

    private val calm = Calm(now)

    @Volatile private var worker: Thread? = null
    @Volatile private var ended = false
    @Volatile private var current: Call? = null

    /** Long work that [cut] can end, also while it waits for a device that is silent. */
    internal fun <T> long(work: () -> T): T {
        ended = false
        worker = Thread.currentThread()
        try {
            return work()
        } finally {
            worker = null
        }
    }

    /** Ends what goes on in [long] with [Stopped], even in the middle of a request. Everything else goes on. */
    fun cut() {
        if (worker == null) return
        ended = true
        current?.cancel()
    }

    /** A pause that ends early when the work is [cut]. */
    internal fun doze(time: Long) {
        if (Thread.currentThread() !== worker) return Thread.sleep(time)
        val end = System.nanoTime() + time * 1_000_000
        while (true) {
            if (ended) throw Stopped()
            val left = (end - System.nanoTime()) / 1_000_000
            if (left <= 0) return
            Thread.sleep(minOf(left, 200))
        }
    }

    /** The user asks for something right now, see [Calm.wake]. */
    fun wake() = calm.wake()

    /** See [Calm.over]. */
    fun recovered() = calm.over()

    /** Leaves the device alone for a while, for example when it is starting. */
    fun rest(time: Long) = calm.rest(time)

    /** For small pictures and playing videos. Waits while anything else is being sent. */
    val pictures: OkHttpClient = client.newBuilder()
        .dispatcher(Dispatcher().apply { maxRequests = Calm.PICTURES; maxRequestsPerHost = Calm.PICTURES })
        .readTimeout(30, TimeUnit.SECONDS).addInterceptor(::picture).build()

    private fun picture(chain: Interceptor.Chain): Response {
        // A look into the phone's own cache ends here with a made-up 504, it says nothing about the device.
        if (chain.request().cacheControl.onlyIfCached) return chain.proceed(chain.request())
        calm.picture()
        var reading = false
        val began = System.nanoTime()
        try {
            if (chain.call().isCanceled()) throw IOException("Canceled")    // scrolled away while waiting
            val r = chain.proceed(chain.request())
            calm.note(!Calm.down(r.code))
            note(chain.request(), began, r.code)
            // A video is read as long as it plays, it must not hold up everything else.
            if (r.body.contentType()?.type != "image") return r
            val once = AtomicBoolean()
            val source = object : ForwardingSource(r.body.source()) {
                override fun close() = try {
                    super.close()
                } finally {
                    if (once.compareAndSet(false, true)) calm.done()
                }
            }
            reading = true
            return r.newBuilder().body(source.buffer().asResponseBody(r.body.contentType(), r.body.contentLength())).build()
        } catch (e: IOException) {
            if (!chain.call().isCanceled()) {
                note(chain.request(), began, error = e)
                if (!e.badKey()) calm.note(false)
            }
            throw e
        } finally {
            if (!reading) calm.done()
        }
    }

    private val slow = client.newBuilder().readTimeout(2, TimeUnit.MINUTES).writeTimeout(2, TimeUnit.MINUTES).build()

    /** A big file goes out in one piece and the device may think about it for a while. */
    private val patient = slow.newBuilder().readTimeout(5, TimeUnit.MINUTES).build()

    fun url(path: String) = "${base}v2/$path".toHttpUrl()
    fun thumbnail(id: Long) = url("content/$id?size=tn&format=jpeg")
    fun preview(id: Long, video: Boolean) = url("content/$id?size=fs" + if (video) "" else "&format=jpeg")
    fun original(id: Long) = url("content/$id?size=orig")
    fun face(person: Long) = url("person/$person/thumbnail")

    private fun Throwable.badKey() = generateSequence(this) { it.cause }.any { it is CertificateException }

    /** The path has only numbers in it. What was sent, and with it names and dates, stays out. */
    private fun note(r: Request, began: Long, status: Int = 0, error: IOException? = null) {
        val ms = (System.nanoTime() - began) / 1_000_000
        if (error == null && status < 400 && ms < SLOW) return
        val path = r.url.encodedPath.removePrefix("/v2/") + (r.url.query?.let { "?$it" } ?: "")
        log("${r.method} $path: ${error?.let { "no answer, ${it.javaClass.simpleName}" } ?: "HTTP $status"}, ${seconds(ms)}")
    }

    private fun <T> run(call: Call, read: (Response) -> T): T = calm.alone {
        val began = System.nanoTime()
        val long = Thread.currentThread() === worker
        try {
            if (long) {
                current = call
                if (ended) throw Stopped()
            }
            call.execute().use { r ->
                calm.note(!Calm.down(r.code))
                read(r).also { note(call.request(), began, r.code) }
            }
        } catch (e: IOException) {
            if (long && ended && call.isCanceled()) throw Stopped()     // it says nothing about the device
            note(call.request(), began, (e as? DeviceException)?.status ?: 0, e.takeIf { it !is DeviceException || it.status == 0 })
            if (e is DeviceException) throw e
            if (e.badKey()) throw DifferentDevice(trust.seen.orEmpty())
            calm.note(false)
            throw DeviceException(e.message ?: "No answer", cause = e)
        } finally {
            if (long) current = null
        }
    }

    fun send(method: String, path: String, body: RequestBody? = null, headers: Map<String, String> = emptyMap(), big: Boolean = false): Reply {
        val req = Request.Builder().url(url(path)).apply { headers.forEach { (k, v) -> header(k, v) } }
            .method(method, body ?: if (method == "POST") ByteArray(0).toRequestBody() else null).build()
        return run((if (big) patient else slow).newCall(req)) { r ->
            val h = r.headers
            Reply(r.code, { h[it] }, parse(r.body.string()))
        }
    }

    /** A whole picture at once, for those the device makes on the way and cannot give in parts. */
    internal fun bytes(path: String): Raw = run(slow.newCall(Request.Builder().url(url(path)).build())) { r ->
        if (!r.isSuccessful) throw DeviceException("HTTP ${r.code}", r.code)
        val h = r.headers
        Raw({ h[it] }, r.body.bytes())
    }

    /** Only what the answer says about the picture, without the picture itself. */
    internal fun header(path: String, name: String, range: String?): String? =
        run(slow.newCall(Request.Builder().url(url(path)).apply { range?.let { header("Range", it) } }.build())) { r ->
            if (!r.isSuccessful) throw DeviceException("HTTP ${r.code}", r.code)
            r.header(name)
        }

    fun json(method: String, path: String, body: JsonElement? = null): Reply {
        val r = send(method, path, body?.toString()?.toRequestBody(JSON))
        if (r.status !in 200..299) {
            r.message?.let { log("The device says: ${Journal.plain(it, body?.toString().orEmpty())}") }
            throw DeviceException(r.message ?: "HTTP ${r.status}", r.status)
        }
        return r
    }

    /** Not tried again here: a device that is starting up needs peace, and the next refresh comes anyway. */
    fun get(path: String): JsonElement = json("GET", path).json

    /** Opens part of the original; the callback gets the position where the stream starts and the full size. */
    internal fun <T> piece(id: Long, from: Long, length: Int, read: (InputStream, Long, Long?) -> T): T {
        val req = Request.Builder().url(original(id)).header("Range", "bytes=$from-${from + length - 1}").build()
        return run(slow.newCall(req)) { r ->
            when (r.code) {
                206 -> read(r.body.byteStream(), from, r.header("Content-Range")?.substringAfter('/')?.toLongOrNull())
                200 -> read(r.body.byteStream(), 0, r.body.contentLength().takeIf { it >= 0 })
                else -> throw DeviceException("HTTP ${r.code}", r.code)
            }
        }
    }

    /**
     * Downloads the original in small parts with pauses. One long answer stalls the device: a big video stopped after
     * 100 to 200 MB, while the same amount in parts went through. A slow answer makes the next pause longer. [only] is a place inside the file.
     */
    fun download(id: Long, out: OutputStream, part: Int = PART, stop: () -> Boolean = { false }, pause: (Long) -> Unit = Thread::sleep, only: Clip? = null) {
        var at = only?.at ?: 0L
        var size: Long
        var failures = 0
        do {
            if (stop()) throw Stopped()
            val began = System.nanoTime()
            var rest = 0L
            try {
                val (data, total) = piece(id, at, part) { input, start, total ->
                    if (start != at || total == null) throw DeviceException("Parts are not supported")
                    val end = if (only == null) total else minOf(total, only.at + only.size)
                    input.fill(minOf(part.toLong(), end - at).toInt()) to end
                }
                size = total
                if (data.size.toLong() != minOf(part.toLong(), total - at)) throw DeviceException("The answer ended early")
                out.write(data)
                at += data.size
                failures = 0
            } catch (e: DeviceException) {
                if (e is DifferentDevice || e.status in 400..499 || ++failures > 3) throw e
                rest = (e as? DeviceResting)?.left ?: 5000
                size = Long.MAX_VALUE
            }
            // a failure makes the device rest, and asking earlier would only be refused
            if (at < size) pause(maxOf(1000L, (System.nanoTime() - began) / 1_000_000, rest) shl failures)
        } while (at < size)
    }

    fun close() {
        client.connectionPool.evictAll()
    }

    companion object {
        private const val SLOW = 5000L
        private fun seconds(ms: Long) = "${ms / 1000}.${ms / 100 % 10} s"
        private const val PART = 4 * 1024 * 1024
        private val JSON = "application/json; charset=UTF-8".toMediaType()

        /** Tests talk to the fake device over plain HTTP. */
        internal fun plain(port: Int, who: Credentials, now: () -> Long = ::uptime, log: (String) -> Unit = {}) =
            Device("http://127.0.0.1:$port/".toHttpUrl(), who, PinnedKey(null), now, log)

        private fun uptime() = System.nanoTime() / 1_000_000
    }
}
