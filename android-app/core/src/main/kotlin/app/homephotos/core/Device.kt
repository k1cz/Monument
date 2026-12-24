package app.homephotos.core

import java.io.IOException
import java.io.InputStream
import java.io.OutputStream
import java.net.InetSocketAddress
import java.net.Socket
import java.security.MessageDigest
import java.security.cert.CertificateException
import java.security.cert.X509Certificate
import java.util.TimeZone
import java.util.concurrent.Executors
import java.util.concurrent.TimeUnit
import javax.net.ssl.SSLContext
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
import okhttp3.Request
import okhttp3.RequestBody
import okhttp3.RequestBody.Companion.toRequestBody
import okhttp3.Response

/** What the user enters once. [auth] is the key to every photo on the device. */
data class Credentials(val host: String, val port: Int, val clid: String, val auth: String, val serial: String) {
    override fun toString() = "Credentials($host:$port)"    // the key must not reach a log
}

/** The device did not answer or answered with an error that is worth trying again later. */
open class DeviceException(message: String, val status: Int = 0, cause: Throwable? = null) : IOException(message, cause)

/** Somebody else answers on the saved address, or the device got a new certificate. */
class DifferentDevice(val fingerprint: String) : DeviceException("Certificate changed")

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

private fun pinnedClient(trust: PinnedKey, connectSeconds: Long): OkHttpClient {
    val ssl = SSLContext.getInstance("TLS").apply { init(null, arrayOf(trust), null) }
    return OkHttpClient.Builder()
        .sslSocketFactory(ssl.socketFactory, trust)
        .hostnameVerifier { _, _ -> true }      // identity is the pinned key, the name in the certificate is not used
        .followRedirects(false)                 // a redirect could carry the credentials elsewhere
        .followSslRedirects(false)
        .connectTimeout(connectSeconds, TimeUnit.SECONDS)
        .build()
}

internal fun ByteArray.hex() = joinToString("") { "%02x".format(it) }

data class FoundDevice(val fingerprint: String, val version: String?)

/** Asks an address who it is, without sending any credentials. */
fun identify(host: String, port: Int, timeoutSeconds: Long = 5): FoundDevice {
    val trust = PinnedKey(null)
    val client = pinnedClient(trust, timeoutSeconds).newBuilder().callTimeout(timeoutSeconds * 2, TimeUnit.SECONDS).build()
    try {
        val url = HttpUrl.Builder().scheme("https").host(host).port(port).addPathSegments("v2/device/version").build()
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

private fun parse(text: String): JsonElement = try {
    Json.parseToJsonElement(text)
} catch (_: Exception) {
    JsonNull
}

/**
 * Looks through home networks (prefixes such as "192.168.1") for photo devices. Given the [fingerprint] of the paired one it
 * finds just that one, for example after the router gave it another address. No credentials are sent.
 */
fun search(networks: Collection<String>, port: Int, fingerprint: String? = null): Map<String, FoundDevice> {
    val pool = Executors.newFixedThreadPool(48)
    try {
        return networks.flatMap { n -> (1..254).map { "$n.$it" } }.map { host ->
            host to pool.submit<FoundDevice?> {
                try {
                    // most addresses are empty: a bare connection finds that out cheaply
                    Socket().use { it.connect(InetSocketAddress(host, port), 1000) }
                    identify(host, port, 4)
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

class Device internal constructor(private val base: HttpUrl, private val who: Credentials, private val trust: PinnedKey) {
    constructor(who: Credentials, fingerprint: String) :
        this(HttpUrl.Builder().scheme("https").host(who.host).port(who.port).build(), who, PinnedKey(fingerprint))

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

    /** A few requests at once at most: the device stops responding under load. */
    val pictures: OkHttpClient = client.newBuilder()
        .dispatcher(Dispatcher().apply { maxRequests = PICTURES_AT_ONCE; maxRequestsPerHost = PICTURES_AT_ONCE })
        .readTimeout(30, TimeUnit.SECONDS).addInterceptor(Rest()).build()

    /** After a few unanswered requests in a row the device gets half a minute of peace instead of a queue of more. */
    private class Rest : Interceptor {
        private var failures = 0
        private var since: Long? = null

        @Synchronized
        private fun resting() = since?.let { System.nanoTime() - it < 30_000_000_000 } == true

        @Synchronized
        private fun note(ok: Boolean) {
            failures = if (ok) 0 else failures + 1
            since = if (failures >= 4) System.nanoTime() else null
        }

        override fun intercept(chain: Interceptor.Chain): Response {
            if (resting()) throw IOException("The device is resting")
            try {
                return chain.proceed(chain.request()).also { note(it.code !in 502..504) }
            } catch (e: IOException) {
                if (!chain.call().isCanceled()) note(false)
                throw e
            }
        }
    }

    private val slow = client.newBuilder().readTimeout(5, TimeUnit.MINUTES).writeTimeout(5, TimeUnit.MINUTES).build()

    fun url(path: String) = "${base}v2/$path".toHttpUrl()
    fun thumbnail(id: Long) = url("content/$id?size=tn&format=jpeg")
    fun preview(id: Long, video: Boolean) = url("content/$id?size=fs" + if (video) "" else "&format=jpeg")
    fun original(id: Long) = url("content/$id?size=orig")
    fun face(person: Long) = url("person/$person/thumbnail")

    internal fun <T> run(call: Call, read: (Response) -> T): T {
        try {
            return call.execute().use(read)
        } catch (e: IOException) {
            if (e is DeviceException) throw e
            if (generateSequence(e as Throwable) { it.cause }.any { it is CertificateException }) {
                throw DifferentDevice(trust.seen.orEmpty())
            }
            throw DeviceException(e.message ?: "No answer", cause = e)
        }
    }

    fun send(method: String, path: String, body: RequestBody? = null, headers: Map<String, String> = emptyMap()): Reply {
        val req = Request.Builder().url(url(path)).apply { headers.forEach { (k, v) -> header(k, v) } }
            .method(method, body ?: if (method == "POST") ByteArray(0).toRequestBody() else null).build()
        return run(slow.newCall(req)) { r ->
            val h = r.headers
            Reply(r.code, { h[it] }, parse(r.body.string()))
        }
    }

    fun json(method: String, path: String, body: JsonElement? = null): Reply {
        val r = send(method, path, body?.toString()?.toRequestBody(JSON))
        if (r.status !in 200..299) throw DeviceException(r.message ?: "HTTP ${r.status}", r.status)
        return r
    }

    /** The device drops out for a while after a restart, so reading is tried again before giving up. */
    fun get(path: String, attempts: Int = 4, pause: (Long) -> Unit = Thread::sleep): JsonElement {
        for (n in 0 until attempts) {
            try {
                return json("GET", path).json
            } catch (e: DeviceException) {
                if (e is DifferentDevice || e.status in 400..499 || n == attempts - 1) throw e
                pause(1000L shl n)
            }
        }
        error("unreachable")
    }

    /** Opens part of the original; the callback gets the position where the stream starts and the full size. */
    internal fun <T> piece(id: Long, from: Long, length: Int, read: (InputStream, Long, Long?) -> T): T {
        val req = Request.Builder().url(original(id)).header("Range", "bytes=$from-${from + length - 1}").build()
        return run(pictures.newCall(req)) { r ->
            when (r.code) {
                206 -> read(r.body.byteStream(), from, r.header("Content-Range")?.substringAfter('/')?.toLongOrNull())
                200 -> read(r.body.byteStream(), 0, r.body.contentLength().takeIf { it >= 0 })
                else -> throw DeviceException("HTTP ${r.code}", r.code)
            }
        }
    }

    /**
     * Downloads the original in small parts with pauses. One long answer stalls the device: a big video stopped after
     * 100 to 200 MB, while the same amount in parts went through. A slow answer makes the next pause longer.
     */
    fun download(id: Long, out: OutputStream, part: Int = PART, stop: () -> Boolean = { false }, pause: (Long) -> Unit = Thread::sleep) {
        var at = 0L
        var size: Long
        var failures = 0
        do {
            if (stop()) throw Stopped()
            val began = System.nanoTime()
            try {
                val (data, total) = piece(id, at, part) { input, start, total ->
                    if (start != at || total == null) throw DeviceException("Parts are not supported")
                    input.fill(minOf(part.toLong(), total - at).toInt()) to total
                }
                size = total
                if (data.size.toLong() != minOf(part.toLong(), total - at)) throw DeviceException("The answer ended early")
                out.write(data)
                at += data.size
                failures = 0
            } catch (e: DeviceException) {
                if (e is DifferentDevice || e.status in 400..499 || ++failures > 3) throw e
                size = Long.MAX_VALUE
            }
            if (at < size) pause(maxOf(1000L, (System.nanoTime() - began) / 1_000_000) shl failures)
        } while (at < size)
    }

    fun close() {
        client.connectionPool.evictAll()
    }

    companion object {
        const val PICTURES_AT_ONCE = 4
        private const val PART = 4 * 1024 * 1024
        private val JSON = "application/json; charset=UTF-8".toMediaType()

        /** Tests talk to the fake device over plain HTTP. */
        internal fun plain(port: Int, who: Credentials) =
            Device("http://127.0.0.1:$port/".toHttpUrl(), who, PinnedKey(null))
    }
}
