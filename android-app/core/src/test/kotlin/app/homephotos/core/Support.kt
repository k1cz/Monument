package app.homephotos.core

import java.io.ByteArrayInputStream
import java.io.Closeable
import java.sql.Connection
import java.sql.DriverManager
import java.sql.PreparedStatement
import kotlinx.serialization.json.Json
import kotlinx.serialization.json.JsonArray
import kotlinx.serialization.json.JsonElement
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.buildJsonArray

class JdbcDb : Db {
    private val c: Connection = DriverManager.getConnection("jdbc:sqlite::memory:")

    private fun PreparedStatement.bind(args: Array<out Any?>) = apply { args.forEachIndexed { i, a -> setObject(i + 1, a) } }

    override fun exec(sql: String, vararg args: Any?) {
        c.prepareStatement(sql).use { it.bind(args).execute() }
    }

    override fun <T> query(sql: String, vararg args: Any?, read: (Row) -> T): List<T> =
        c.prepareStatement(sql).use { s ->
            val r = s.bind(args).executeQuery()
            val row = object : Row {
                override fun long(i: Int) = r.getLong(i + 1).takeIf { !r.wasNull() }
                override fun double(i: Int) = r.getDouble(i + 1).takeIf { !r.wasNull() }
                override fun text(i: Int): String? = r.getString(i + 1)
            }
            buildList { while (r.next()) add(read(row)) }
        }

    override fun <T> tx(block: () -> T): T {
        c.autoCommit = false
        try {
            return block().also { c.commit() }
        } catch (e: Throwable) {
            c.rollback()
            throw e
        } finally {
            c.autoCommit = true
        }
    }
}

/** The fake device from tests/fake_monument.py in its own process. */
class FakeDevice(photos: Int = 0) : Closeable {
    private val process = ProcessBuilder(listOf("python3", javaClass.getResource("/fake_device.py")!!.path, System.getProperty("repo")) +
        if (photos > 0) listOf("plain", "$photos") else emptyList())
        .redirectError(ProcessBuilder.Redirect.INHERIT).start()
    private val output = process.inputStream.bufferedReader()
    private val input = process.outputStream.bufferedWriter()
    val port = output.readLine().toInt()

    private fun json(v: Any?): JsonElement = when (v) {
        null -> JsonPrimitive(null as String?)
        is Boolean -> JsonPrimitive(v)
        is Number -> JsonPrimitive(v)
        is List<*> -> JsonArray(v.map(::json))
        is Map<*, *> -> JsonObject(v.entries.associate { it.key.toString() to json(it.value) })
        else -> JsonPrimitive(v.toString())
    }

    @Synchronized
    fun call(name: String, vararg args: Any?, kw: Map<String, Any?> = emptyMap()): JsonPrimitive {
        input.write(buildJsonArray { add(JsonPrimitive(name)); add(json(args.toList())); add(json(kw)) }.toString())
        input.newLine()
        input.flush()
        return Json.parseToJsonElement(output.readLine()) as JsonPrimitive
    }

    fun set(vararg values: Pair<String, Any?>) = call("set", kw = values.toMap())
    val uploads get() = call("uploads").content.toInt()

    override fun close() {
        input.close()
        process.destroy()
    }
}

class MemoryFile(override val key: String, override val name: String, var bytes: ByteArray, override val mime: String = "image/jpeg",
                 override val takenAt: Long? = 1_700_000_000, override val modified: Long = 1_700_000_500) : LocalFile {
    override val size = bytes.size.toLong()
    var edited = false
    override fun open() = ByteArrayInputStream(bytes)
    override fun unchanged() = !edited
}

fun bytes(seed: Int, size: Int) = ByteArray(size).also { java.util.Random(seed.toLong()).nextBytes(it) }
