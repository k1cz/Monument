package app.homephotos.core

import kotlin.test.AfterTest
import kotlin.test.Test
import kotlin.test.assertEquals
import kotlin.test.assertFailsWith
import kotlin.test.assertFalse
import kotlin.test.assertNull
import mockwebserver3.MockResponse
import mockwebserver3.MockWebServer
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
}
