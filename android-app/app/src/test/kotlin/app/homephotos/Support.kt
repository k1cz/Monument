package app.homephotos

import android.content.Intent
import android.app.PendingIntent
import android.content.ClipData
import android.Manifest
import android.app.Application
import android.content.ContentProvider
import android.content.ContentValues
import android.content.res.AssetFileDescriptor
import android.database.MatrixCursor
import android.graphics.Bitmap
import android.graphics.Canvas
import android.graphics.Color
import android.graphics.LinearGradient
import android.graphics.Paint
import android.graphics.Shader
import android.net.Uri
import android.os.Bundle
import android.os.ParcelFileDescriptor
import android.provider.MediaStore
import android.provider.MediaStore.MediaColumns
import androidx.test.core.app.ApplicationProvider
import androidx.work.testing.WorkManagerTestInitHelper
import app.homephotos.core.Credentials
import app.homephotos.core.identify
import java.io.ByteArrayOutputStream
import java.io.Closeable
import java.io.File
import javax.crypto.spec.SecretKeySpec
import org.robolectric.Shadows.shadowOf
import org.robolectric.android.controller.ContentProviderController

/** There is no secure hardware in a test, so the vault gets a key made up here. */
class TestApp : HomeApp() {
    override fun onCreate() {
        super.onCreate()
        WorkManagerTestInitHelper.initializeTestWorkManager(this)
    }

    override fun vault() = Vault(this) { SecretKeySpec(ByteArray(32) { it.toByte() }, "AES") }
}

val app: HomeApp get() = ApplicationProvider.getApplicationContext()

/** The fake device of Monument Studio behind TLS. */
class FakeServer(photos: Int = 0) : Closeable {
    private val process = ProcessBuilder(listOfNotNull("python3", "${System.getProperty("repo")}/android-app/core/src/test/resources/fake_device.py",
        System.getProperty("repo"), "tls", if (photos > 0) "$photos" else null)).redirectError(ProcessBuilder.Redirect.INHERIT).start()
    private val output = process.inputStream.bufferedReader()
    val port = output.readLine().toInt()
    val credentials = Credentials("127.0.0.1", port, "1", "very-secret-key", "serial")

    fun pair() = app.home.pair(Pairing(credentials, identify("127.0.0.1", port).fingerprint))

    fun call(command: String): String {
        process.outputStream.apply { write("$command\n".toByteArray()); flush() }
        return output.readLine()
    }

    override fun close() {
        process.destroy()
    }
}

/** Studio's entry for the phone with made-up search results, see fake_studio.py. */
class FakeStudio : Closeable {
    private val process = ProcessBuilder("python3", "${System.getProperty("repo")}/android-app/core/src/test/resources/fake_studio.py",
        System.getProperty("repo")).redirectError(ProcessBuilder.Redirect.INHERIT).start()
    private val output = process.inputStream.bufferedReader()
    val port = output.readLine().toInt()

    fun call(line: String): String {
        process.outputStream.apply { write("$line\n".toByteArray()); flush() }
        return output.readLine()
    }

    override fun close() = process.destroy()
}

/** Media library of the phone. Like the real one it wipes the place from a photo unless the original is asked for. */
class FakeMedia : ContentProvider() {
    class Entry(val id: Long, val name: String, val bytes: ByteArray, val folder: String = Phone.CAMERA, val video: Boolean = false,
                val taken: Long = 1_700_000_000, val camera: Boolean = true, val drawing: Boolean = false, /** The bytes are a real picture. */ val real: Boolean = false) {
        /** What the system would show as a small picture of it. */
        val thumb: ByteArray by lazy {
            if (real) return@lazy bytes
            val seed = id.toInt()
            val bitmap = Bitmap.createBitmap(160, 160, Bitmap.Config.ARGB_8888)
            Canvas(bitmap).apply {
                val sky = Color.HSVToColor(floatArrayOf(seed * 47f % 360, 0.45f, 0.95f))
                val ground = Color.HSVToColor(floatArrayOf(seed * 83f % 360, 0.5f, 0.45f))
                if (drawing) {
                    drawColor(Color.WHITE)
                    drawCircle(80f, 80f, 40f, Paint().apply { color = ground; strokeWidth = 6f; style = Paint.Style.STROKE })
                    return@apply
                }
                drawPaint(Paint().apply { shader = LinearGradient(0f, 0f, 0f, 160f, sky, Color.WHITE, Shader.TileMode.CLAMP) })
                drawCircle(seed * 31f % 160, 190f, 90f, Paint().apply { color = ground })
            }
            ByteArrayOutputStream().also { bitmap.compress(Bitmap.CompressFormat.PNG, 100, it) }.toByteArray()
        }
    }

    val entries = mutableListOf<Entry>()

    override fun onCreate() = true
    override fun query(uri: Uri, columns: Array<String>?, where: String?, args: Array<String>?, order: String?) = MatrixCursor(columns!!).apply {
        val video = "video" in uri.path!!
        val one = uri.lastPathSegment!!.toLongOrNull()
        entries.filter { it !in trash && it.video == video && (one == null || it.id == one) }.forEach { e ->
            addRow(columns.map {
                when (it) {
                    MediaColumns._ID -> e.id
                    MediaColumns.DISPLAY_NAME -> e.name
                    MediaColumns.SIZE -> e.bytes.size
                    MediaColumns.DATE_MODIFIED -> 1_700_000_000
                    MediaColumns.DATE_TAKEN -> e.taken * 1000
                    MediaColumns.WIDTH -> 4000
                    MediaColumns.HEIGHT -> 3000
                    MediaColumns.ORIENTATION -> 0
                    MediaColumns.DURATION -> if (e.video) 75_000 else null
                    MediaColumns.MIME_TYPE -> if (e.video) "video/mp4" else "image/jpeg"
                    MediaColumns.RELATIVE_PATH -> e.folder
                    MediaStore.Images.Media.EXPOSURE_TIME, MediaStore.Images.Media.F_NUMBER, MediaStore.Images.Media.ISO -> if (e.camera) 1 else null
                    else -> error(it)
                }
            })
        }
    }

    override fun openFile(uri: Uri, mode: String): ParcelFileDescriptor {
        if ("made" in uri.pathSegments) return ParcelFileDescriptor.open(made[uri.lastPathSegment!!.toInt()].second, ParcelFileDescriptor.parseMode(mode))
        check(mode == "r") { "The app must only read" }
        val e = entries.single { it.id == uri.lastPathSegment!!.toLong() }
        val f = File.createTempFile("media", null)
        f.writeBytes(if (MediaStore.getRequireOriginal(uri)) e.bytes else e.thumb)
        return ParcelFileDescriptor.open(f, ParcelFileDescriptor.MODE_READ_ONLY)
    }

    override fun openTypedAssetFile(uri: Uri, type: String, options: Bundle?): AssetFileDescriptor {
        if (type == "*/*") return AssetFileDescriptor(openFile(uri, "r"), 0, -1)     // the file itself
        val e = entries.single { it.id == uri.lastPathSegment!!.toLong() }
        val f = File.createTempFile("thumb", null).apply { writeBytes(e.thumb) }
        return AssetFileDescriptor(ParcelFileDescriptor.open(f, ParcelFileDescriptor.MODE_READ_ONLY), 0, -1)
    }

    /** Files in the trash of the phone, and what the system was asked to do with which ones; it happens only after [agree]. */
    val trash = mutableSetOf<Entry>()
    var request: Pair<List<Long>, Boolean>? = null
    fun agree() {
        val (ids, away) = request!!
        entries.filter { it.id in ids }.forEach { if (away) trash += it else trash -= it }
        request = null
    }

    override fun call(method: String, arg: String?, extras: Bundle?): Bundle {
        check(method == "create_trash_request") { "The app must only read" }
        @Suppress("DEPRECATION")
        val uris = extras!!.getParcelable<ClipData>("clip_data")!!.run { List(itemCount) { getItemAt(it).uri } }
        request = uris.map { it.lastPathSegment!!.toLong() } to (extras.getParcelable<ContentValues>("content_values")!!.getAsInteger("is_trashed") == 1)
        return Bundle().apply { putParcelable("result", PendingIntent.getActivity(app, 0, Intent("trash"), PendingIntent.FLAG_IMMUTABLE)) }
    }

    override fun getType(uri: Uri): String? = null
    /** New pictures the app made. */
    val made = mutableListOf<Pair<ContentValues, File>>()

    override fun insert(uri: Uri, values: ContentValues?): Uri {
        made += values!! to File.createTempFile("made", null)
        return Uri.withAppendedPath(uri, "made/${made.lastIndex}")
    }

    /** Only its own unfinished file, never anything that was in the phone. */
    override fun delete(uri: Uri, where: String?, args: Array<String>?): Int {
        check("made" in uri.pathSegments) { "The app must only read" }
        made.removeAt(uri.lastPathSegment!!.toInt())
        return 1
    }
    override fun update(uri: Uri, values: ContentValues?, where: String?, args: Array<String>?): Int {
        check("made" in uri.pathSegments) { "The app must only read" }
        made[uri.lastPathSegment!!.toInt()].first.putAll(values!!)
        return 1
    }

    companion object {
        fun install(vararg entries: Entry) = ContentProviderController.of(FakeMedia()).create(MediaStore.AUTHORITY).get().apply { this.entries += entries }
    }
}

fun allowPhotos() = shadowOf(app as Application).grantPermissions(Manifest.permission.READ_MEDIA_IMAGES,
    Manifest.permission.READ_MEDIA_VIDEO, Manifest.permission.ACCESS_MEDIA_LOCATION, Manifest.permission.POST_NOTIFICATIONS)

/** A drawn face that the networks take for a real one, [w] points wide, so that no photo of anybody has to be here. */
fun person(on: android.graphics.Canvas, x: Float, y: Float, w: Float) {
    fun paint(r: Int, g: Int, b: Int, soft: Float = 0f) = android.graphics.Paint(android.graphics.Paint.ANTI_ALIAS_FLAG).apply {
        color = android.graphics.Color.rgb(r, g, b)
        if (soft > 0) maskFilter = android.graphics.BlurMaskFilter(soft * w, android.graphics.BlurMaskFilter.Blur.NORMAL)
    }
    fun oval(cx: Float, cy: Float, rx: Float, ry: Float, p: android.graphics.Paint) = on.drawOval(x + (cx - rx) * w, y + (cy - ry) * w, x + (cx + rx) * w, y + (cy + ry) * w, p)
    oval(0f, -.12f, .62f, .78f, paint(60, 40, 30))
    on.drawRect(x - .2f * w, y + .5f * w, x + .2f * w, y + .95f * w, paint(190, 140, 115))
    oval(0f, 0f, .5f, .68f, paint(215, 165, 140))
    oval(0f, .16f, .1f, .03f, paint(150, 100, 85, .02f))
    oval(0f, .02f, .035f, .14f, paint(232, 186, 162, .02f))
    for (s in listOf(-1f, 1f)) {
        oval(s * .22f, -.12f, .13f, .07f, paint(185, 135, 115, .03f))
        oval(s * .22f, -.12f, .095f, .042f, paint(245, 243, 240))
        oval(s * .22f, -.12f, .042f, .042f, paint(70, 50, 40))
        oval(s * .22f, -.165f, .1f, .012f, paint(60, 40, 35))
        oval(s * .22f, -.25f, .13f, .02f, paint(70, 48, 38, .008f))
        oval(s * .05f, .165f, .02f, .012f, paint(110, 65, 55))
    }
    oval(0f, .35f, .17f, .05f, paint(180, 90, 90))
    oval(0f, .35f, .15f, .006f, paint(100, 40, 45))
}
