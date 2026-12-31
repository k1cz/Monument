package app.homephotos.core

import java.io.IOException
import java.net.InetAddress
import java.net.ServerSocket
import java.util.concurrent.ConcurrentLinkedQueue
import java.util.concurrent.Executors
import java.util.concurrent.TimeUnit
import java.util.concurrent.atomic.AtomicInteger
import kotlin.test.AfterTest
import kotlin.test.Test
import kotlin.test.assertEquals
import kotlin.test.assertFailsWith
import kotlin.test.assertFalse
import kotlin.test.assertNull
import kotlin.test.assertTrue
import mockwebserver3.Dispatcher
import mockwebserver3.MockResponse
import mockwebserver3.MockWebServer
import mockwebserver3.RecordedRequest
import okhttp3.HttpUrl.Companion.toHttpUrl
import okhttp3.Request
import okhttp3.tls.HandshakeCertificates
import okhttp3.tls.HeldCertificate

class DeviceTest {
    private fun server() = MockWebServer().apply {
        val own = HeldCertificate.Builder().commonName("whatever").build()
        useHttps(HandshakeCertificates.Builder().heldCertificate(own).build().sslSocketFactory())
        start()
    }

    private val real = server()
    private val other = server()
    private fun who(s: MockWebServer) = Credentials("127.0.0.1", s.port, "1", "secret", "serial")
    private fun MockWebServer.answer(body: String, code: Int = 200) =
        enqueue(MockResponse.Builder().code(code).body(body).build())

    @AfterTest
    fun close() {
        real.close()
        other.close()
    }

    @Test
    fun `pairing sends no credentials`() {
        real.answer("""{"version":"3.3.5"}""")
        assertEquals("3.3.5", identify("127.0.0.1", real.port).version)
        val asked = real.takeRequest()
        assertNull(asked.headers["Authorization"])
        assertNull(asked.headers["clid"])
    }

    @Test
    fun `a device that takes the connection and says nothing is given up soon`() {
        ServerSocket(0, 5, InetAddress.getByName("127.0.0.1")).use { silent ->
            val client = pinnedClient(PinnedKey(null), 10, helloSeconds = 1).newBuilder().readTimeout(5, TimeUnit.MINUTES).build()
            val began = System.nanoTime()
            assertFailsWith<IOException> { client.newCall(Request.Builder().url("https://127.0.0.1:${silent.localPort}/").build()).execute() }
            assertTrue(System.nanoTime() - began < 20_000_000_000)
        }
        // the limit is for the first word only, an answer may take longer
        real.enqueue(MockResponse.Builder().body("late").headersDelay(3, TimeUnit.SECONDS).build())
        val client = pinnedClient(PinnedKey(null), 10, helloSeconds = 1).newBuilder().readTimeout(1, TimeUnit.MINUTES).build()
        assertEquals("late", client.newCall(Request.Builder().url(real.url("/")).build()).execute().use { it.body.string() })
    }

    @Test
    fun `credentials go only to the paired device`() {
        real.answer("""{"version":"1"}""")
        val pin = identify("127.0.0.1", real.port).fingerprint
        real.takeRequest()
        real.answer("""{"ok":1}""")
        Device(who(real), pin).get("events")
        assertEquals("secret", real.takeRequest().headers["Authorization"])

        other.answer("""{"ok":1}""")
        assertFailsWith<DifferentDevice> { Device(who(other), pin).get("events") }
        assertEquals(0, other.requestCount)
    }

    @Test
    fun `credentials do not leave with a foreign address or a redirect`() {
        real.answer("""{"version":"1"}""")
        val device = Device(who(real), identify("127.0.0.1", real.port).fingerprint)
        assertFailsWith<java.io.IOException> {
            device.pictures.newCall(Request.Builder().url(other.url("/x")).build()).execute()
        }
        real.enqueue(MockResponse.Builder().code(302).addHeader("Location", other.url("/v2/events").toString()).build())
        assertFailsWith<DeviceException> { device.json("GET", "events") }
        assertEquals(0, other.requestCount)
    }

    @Test
    fun `key is not printed`() {
        assertFalse("secret" in who(real).toString())
    }

    @Test
    fun `something else on the address is recognized`() {
        real.answer("<html>router</html>")
        assertFailsWith<DeviceException> { identify("127.0.0.1", real.port) }
    }

    private fun paired(now: () -> Long = { 0 }): Device {
        real.answer("""{"version":"1"}""")
        val pin = identify("127.0.0.1", real.port).fingerprint
        real.takeRequest()
        return Device("https://127.0.0.1:${real.port}/".toHttpUrl(), who(real), PinnedKey(pin), now)
    }

    @Test
    fun `every request has its own connection that is closed afterwards`() {
        val device = paired()
        repeat(3) { real.answer("{}") }
        real.enqueue(MockResponse.Builder().addHeader("Content-Type", "image/jpeg").body("x").build())
        repeat(3) { device.get("events") }
        device.pictures.newCall(Request.Builder().url(device.thumbnail(1)).build()).execute().close()
        val asked = List(4) { real.takeRequest() }
        assertEquals(4, asked.map { it.connectionIndex }.distinct().size)
        assertTrue(asked.all { it.headers["Connection"] == "close" && it.version == "HTTP/1.1" })
    }

    @Test
    fun `nothing runs next to an upload`() {
        val device = paired()
        val running = AtomicInteger()
        val together = ConcurrentLinkedQueue<Pair<Boolean, Int>>()      // is it a picture, how many ran with it
        real.dispatcher = object : Dispatcher() {
            override fun dispatch(request: RecordedRequest): MockResponse {
                val picture = "size=tn" in request.url.toString()
                together += picture to running.incrementAndGet()
                Thread.sleep(40)
                together += picture to running.getAndDecrement()
                return MockResponse.Builder().addHeader("Content-Type", if (picture) "image/jpeg" else "application/json").body("{}").build()
            }
        }
        val pool = Executors.newFixedThreadPool(12)
        repeat(24) { n ->
            pool.execute {
                if (n % 4 == 0) device.send("POST", "content")
                else device.pictures.newCall(Request.Builder().url(device.thumbnail(n.toLong())).build()).execute().close()
            }
        }
        pool.shutdown()
        assertTrue(pool.awaitTermination(30, TimeUnit.SECONDS))
        assertEquals(48, together.size)
        assertEquals(1, together.filter { !it.first }.maxOf { it.second })
        assertEquals(2, together.maxOf { it.second })
    }

    @Test
    fun `a look into the cache says nothing about the device`() {
        val device = paired()
        real.answer("{}")
        val cached = Request.Builder().url(device.thumbnail(1)).cacheControl(okhttp3.CacheControl.FORCE_CACHE).build()
        device.pictures.newCall(cached).execute().use { assertEquals(504, it.code) }
        device.get("events")
        assertEquals(1, real.requestCount - 1)      // pairing was the first one
    }

    @Test
    fun `failing device is asked less and less`() {
        var now = 0L
        val device = paired { now }
        real.dispatcher = object : Dispatcher() {
            override fun dispatch(request: RecordedRequest) = MockResponse.Builder().code(502).build()
        }
        val before = real.requestCount
        // an hour of refreshing every minute and a picture every second
        repeat(3600) {
            now += 1000
            if (it % 60 == 0) assertFailsWith<DeviceException> { device.get("events") }
            assertTrue(runCatching {
                device.pictures.newCall(Request.Builder().url(device.thumbnail(1)).build()).execute().use { r -> check(r.isSuccessful) }
            }.isFailure)
        }
        val asked = real.requestCount - before
        assertTrue(asked in 8..13, "$asked requests")
        // the user tries at once, and success ends the waiting
        real.dispatcher = object : Dispatcher() {
            override fun dispatch(request: RecordedRequest) = MockResponse.Builder().body("{}").build()
        }
        assertFailsWith<DeviceResting> { device.get("events") }
        device.wake()
        repeat(3) { device.get("events") }
    }
}
