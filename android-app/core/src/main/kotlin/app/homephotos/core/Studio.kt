package app.homephotos.core

import java.io.IOException
import java.security.MessageDigest
import java.util.concurrent.TimeUnit
import kotlinx.serialization.json.JsonArray
import kotlinx.serialization.json.JsonElement
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonObjectBuilder
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.booleanOrNull
import kotlinx.serialization.json.buildJsonObject
import kotlinx.serialization.json.longOrNull
import kotlinx.serialization.json.put
import okhttp3.HttpUrl
import okhttp3.MediaType.Companion.toMediaType
import okhttp3.OkHttpClient
import okhttp3.Request
import okhttp3.RequestBody.Companion.toRequestBody

/** Where Monument Studio runs and how it is recognized. The computer may have more addresses, [hosts] are tried in turn. */
data class Computer(val hosts: List<String>, val port: Int, val fingerprint: String)

/** A paired computer. [key] was made for this phone only and can be taken back in Studio. */
data class StudioPairing(val computer: Computer, val key: String) {
    override fun toString() = "StudioPairing($computer)"        // the key must not reach a log
}

/** Photos by what Studio knows about their content. */
data class Heard(val text: List<Long>, val said: List<Long>, val years: Set<Int>)

/** Studio works for another device: its numbers would mean other photos here. */
class OtherLibrary : DeviceException("Studio is connected to another device", 409)

/** Asks Monument Studio on a computer in the same network about things the phone cannot find out by itself. */
class Studio(val pairing: StudioPairing) {
    private val client = pinnedClient(PinnedKey(pairing.computer.fingerprint), 3).newBuilder()
        // the first question by description waits until the computer loads the model
        .readTimeout(100, TimeUnit.SECONDS).build()

    @Volatile private var works: String? = null

    /** Whether Studio can search by description. Fails when it belongs to another device than the one with this [serial]. */
    fun describes(serial: String): Boolean {
        val r = ask("status")
        check(r.text("device"), serial)
        return ((r["search"] as? JsonObject)?.get("describe") as? JsonPrimitive)?.booleanOrNull == true
    }

    /** What is written in photos and said in videos. */
    fun find(words: String): Heard = ask("find") { put("q", words) }.run {
        fun ids(key: String) = list(key).mapNotNull { (it as? JsonObject)?.long("id") }
        Heard(ids("text"), ids("speech"), list("years").mapNotNull { (it as? JsonPrimitive)?.longOrNull?.toInt() }.toSet())
    }

    /** What looks like the description, from the best match. */
    fun look(words: String, language: String): List<Long> = ask("look") {
        put("q", words)
        put("lang", language)
    }.list("hits").mapNotNull { ((it as? JsonArray)?.firstOrNull() as? JsonPrimitive)?.longOrNull }

    /**
     * Gives Studio the names and photos chosen for trips here and gets all that both sides know. Null when that Studio is too old for it.
     * It is told which device they belong to, because elsewhere the numbers would mean other photos.
     */
    fun trips(mine: List<TripChoice>, serial: String): List<TripChoice>? = try {
        val r = ask("trips") {
            put("device", mark(serial))
            put("trips", JsonArray(mine.sortedBy { it.at }.takeLast(MOST_TRIPS).map { c ->
                buildJsonObject {
                    if (c.photo != null) put("photo", c.photo) else put("name", c.name.orEmpty())
                    put("ids", JsonArray(c.ids.map(::JsonPrimitive)))
                    put("at", c.at)
                }
            }))
        }
        check(r.text("device"), serial)
        r.list("trips").mapNotNull { c ->
            val o = c as? JsonObject ?: return@mapNotNull null
            val photo = o.long("photo")
            val ids = o.list("ids").mapNotNull { (it as? JsonPrimitive)?.longOrNull }
            val name = if (photo == null) o.text("name") ?: return@mapNotNull null else null
            if (ids.isEmpty()) null else TripChoice(photo, name, ids, o.long("at") ?: 0)
        }
    } catch (e: DeviceException) {
        when (e.status) {
            404 -> null
            409 -> throw OtherLibrary()
            else -> throw e
        }
    }

    private fun ask(what: String, body: JsonObjectBuilder.() -> Unit = {}): JsonObject =
        client.post(pairing.computer, "link/$what", buildJsonObject(body), pairing.key, works) { works = it }

    companion object {
        const val HELLO = "link/hello"
        private const val MOST_TRIPS = 300      // so many surely fit in what Studio reads

        private fun mark(serial: String) = MessageDigest.getInstance("SHA-256").digest(serial.toByteArray()).hex()

        /** Uses up the one-time [code] from the screen of the computer. Only the computer with the key from the code gets it. */
        fun join(computer: Computer, code: String, phone: String, serial: String): StudioPairing {
            val client = pinnedClient(PinnedKey(computer.fingerprint), 3).newBuilder().readTimeout(20, TimeUnit.SECONDS).build()
            var host: String? = null
            val r = client.post(computer, "link/pair", buildJsonObject {
                put("code", code)
                put("name", phone)
            }, null, null) { host = it }
            check(r.text("device"), serial)
            val key = r.text("key") ?: throw DeviceException("No key", 502)
            return StudioPairing(computer.copy(hosts = listOfNotNull(host) + (computer.hosts - setOfNotNull(host))), key)
        }

        private fun check(device: String?, serial: String) {
            if (device.isNullOrEmpty() || serial.isEmpty()) return      // one of the sides does not know, nothing to compare
            if (device != mark(serial)) throw OtherLibrary()
        }
    }
}

private fun JsonObject.list(key: String): List<JsonElement> = this[key] as? JsonArray ?: emptyList()

private val JSON = "application/json".toMediaType()

/** Only a computer that does not answer is replaced by its next address; an answer, even a refusal, is final. */
private fun OkHttpClient.post(computer: Computer, path: String, body: JsonObject, key: String?, first: String?, answered: (String) -> Unit): JsonObject {
    var silent: IOException? = null
    for (host in listOfNotNull(first) + (computer.hosts - setOfNotNull(first))) {
        try {
            val url = HttpUrl.Builder().scheme("https").host(host).port(computer.port).addPathSegments(path).build()
            val request = Request.Builder().url(url).post(body.toString().toRequestBody(JSON))
                .apply { key?.let { header("Authorization", "Bearer $it") } }.build()
            newCall(request).execute().use { r ->
                val o = parse(r.body.string()) as? JsonObject
                answered(host)
                if (!r.isSuccessful || o == null) throw DeviceException("HTTP ${r.code}", if (r.isSuccessful) 502 else r.code)
                return o
            }
        } catch (e: DeviceException) {
            throw e
        } catch (e: IOException) {
            silent = e
        } catch (e: IllegalArgumentException) {
            silent = IOException(e)
        }
    }
    throw DeviceException("No answer", cause = silent)
}
