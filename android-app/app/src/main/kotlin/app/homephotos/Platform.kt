package app.homephotos

import android.content.Context
import android.database.sqlite.SQLiteCursor
import android.database.sqlite.SQLiteDatabase
import android.security.keystore.KeyGenParameterSpec
import android.security.keystore.KeyProperties
import android.util.Base64
import androidx.core.content.edit
import app.homephotos.core.Computer
import app.homephotos.core.Credentials
import app.homephotos.core.Db
import app.homephotos.core.Row
import app.homephotos.core.StudioPairing
import java.security.GeneralSecurityException
import java.security.KeyStore
import javax.crypto.Cipher
import javax.crypto.KeyGenerator
import javax.crypto.SecretKey
import javax.crypto.spec.GCMParameterSpec
import org.json.JSONArray
import org.json.JSONException
import org.json.JSONObject

class AndroidDb(context: Context) : Db {
    private val db: SQLiteDatabase = context.openOrCreateDatabase("home.db", Context.MODE_PRIVATE, null).apply {
        enableWriteAheadLogging()       // the timeline can be read while the backup writes
    }

    override fun exec(sql: String, vararg args: Any?) = db.execSQL(sql, args)

    override fun <T> query(sql: String, vararg args: Any?, read: (Row) -> T): List<T> =
        // rawQuery binds everything as text, and to SQLite the text '5' is not the number 5.
        db.rawQueryWithFactory({ _, driver, table, q ->
            args.forEachIndexed { i, a ->
                when (a) {
                    null -> q.bindNull(i + 1)
                    is Number -> q.bindLong(i + 1, a.toLong())
                    else -> q.bindString(i + 1, a.toString())
                }
            }
            SQLiteCursor(driver, table, q)
        }, sql, null, "").use { c ->
            val row = object : Row {
                override fun long(i: Int) = if (c.isNull(i)) null else c.getLong(i)
                override fun double(i: Int) = if (c.isNull(i)) null else c.getDouble(i)
                override fun text(i: Int): String? = c.getString(i)
            }
            buildList { while (c.moveToNext()) add(read(row)) }
        }

    override fun <T> tx(block: () -> T): T {
        db.beginTransactionNonExclusive()
        try {
            return block().also { db.setTransactionSuccessful() }
        } finally {
            db.endTransaction()
        }
    }
}

/** Which computer to talk to; the same in the vault and in the code from its screen, where the key is called differently. */
fun JSONObject.computer(fingerprint: String = "fingerprint") = getJSONArray("hosts").let { h ->
    Computer(List(h.length()) { h.getString(it) }, getInt("port"), getString(fingerprint))
}

data class Pairing(val who: Credentials, val fingerprint: String)

/** Keeps the credentials encrypted with a key that never leaves the phone's secure hardware. */
class Vault(context: Context, private val key: () -> SecretKey = ::keystoreKey) {
    private val prefs = context.getSharedPreferences("vault", Context.MODE_PRIVATE)

    fun load(): Pairing? = read("pairing") { o ->
        Pairing(Credentials(o.getString("host"), o.getInt("port"), o.getString("clid"), o.getString("auth"), o.getString("serial")),
            o.getString("fingerprint"))
    }

    fun save(p: Pairing) = write("pairing", JSONObject().put("host", p.who.host).put("port", p.who.port).put("clid", p.who.clid)
        .put("auth", p.who.auth).put("serial", p.who.serial).put("fingerprint", p.fingerprint))

    fun studio(): StudioPairing? = read("studio") { o -> StudioPairing(o.computer(), o.getString("key")) }

    fun saveStudio(p: StudioPairing?) = if (p == null) prefs.edit(commit = true) { remove("studio") } else write("studio",
        JSONObject().put("hosts", JSONArray(p.computer.hosts)).put("port", p.computer.port).put("fingerprint", p.computer.fingerprint).put("key", p.key))

    private fun <T> read(name: String, make: (JSONObject) -> T): T? {
        val raw = prefs.getString(name, null)?.let { Base64.decode(it, Base64.NO_WRAP) } ?: return null
        return try {
            val c = Cipher.getInstance(MODE)
            c.init(Cipher.DECRYPT_MODE, key(), GCMParameterSpec(128, raw, 0, IV))
            make(JSONObject(c.doFinal(raw, IV, raw.size - IV).decodeToString()))
        } catch (_: GeneralSecurityException) {
            null        // the phone lost its key, e.g. after a restore: pair again
        } catch (_: JSONException) {
            null
        }
    }

    private fun write(name: String, what: JSONObject) {
        val c = Cipher.getInstance(MODE)
        c.init(Cipher.ENCRYPT_MODE, key())
        prefs.edit(commit = true) { putString(name, Base64.encodeToString(c.iv + c.doFinal(what.toString().encodeToByteArray()), Base64.NO_WRAP)) }
    }

    fun clear() = prefs.edit(commit = true) { clear() }

    private companion object {
        const val MODE = "AES/GCM/NoPadding"
        const val IV = 12

        fun keystoreKey(): SecretKey {
            val store = KeyStore.getInstance("AndroidKeyStore").apply { load(null) }
            (store.getKey("pairing", null) as? SecretKey)?.let { return it }
            return KeyGenerator.getInstance(KeyProperties.KEY_ALGORITHM_AES, "AndroidKeyStore").run {
                init(KeyGenParameterSpec.Builder("pairing", KeyProperties.PURPOSE_ENCRYPT or KeyProperties.PURPOSE_DECRYPT)
                    .setBlockModes(KeyProperties.BLOCK_MODE_GCM)
                    .setEncryptionPaddings(KeyProperties.ENCRYPTION_PADDING_NONE).build())
                generateKey()
            }
        }
    }
}
