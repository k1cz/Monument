package app.homephotos

import android.Manifest.permission.ACCESS_MEDIA_LOCATION
import android.Manifest.permission.READ_EXTERNAL_STORAGE
import android.Manifest.permission.READ_MEDIA_IMAGES
import android.Manifest.permission.READ_MEDIA_VIDEO
import android.Manifest.permission.READ_MEDIA_VISUAL_USER_SELECTED
import android.content.ContentUris
import android.content.Context
import android.content.pm.PackageManager
import android.database.ContentObserver
import android.net.Uri
import android.os.Build
import android.provider.MediaStore
import android.provider.MediaStore.MediaColumns
import app.homephotos.core.LocalFile
import java.io.FileNotFoundException
import java.io.IOException
import java.io.InputStream
import kotlinx.coroutines.channels.awaitClose
import kotlinx.coroutines.flow.Flow
import kotlinx.coroutines.flow.callbackFlow
import kotlinx.coroutines.flow.conflate

enum class Access { ALL, ONLY_SELECTED, NO_LOCATION, NONE }

data class Folder(val path: String, val count: Int, val newest: List<Uri> = emptyList()) {
    val cover get() = newest.firstOrNull()
}

/** The last part of the path; the whole one of some apps does not fit on the screen. */
fun folderName(path: String) = path.trimEnd('/').substringAfterLast('/').ifEmpty { "/" }

/** Photos and videos in the phone. The app has no permission to change them, it can only read; for the clean-up the system asks the user each time. */
class Phone(private val context: Context) {
    private fun has(permission: String) = context.checkSelfPermission(permission) == PackageManager.PERMISSION_GRANTED

    fun access(): Access = when {
        Build.VERSION.SDK_INT >= 33 && !(has(READ_MEDIA_IMAGES) && has(READ_MEDIA_VIDEO)) ->
            if (Build.VERSION.SDK_INT >= 34 && has(READ_MEDIA_VISUAL_USER_SELECTED)) Access.ONLY_SELECTED else Access.NONE
        Build.VERSION.SDK_INT < 33 && !has(READ_EXTERNAL_STORAGE) -> Access.NONE
        !has(ACCESS_MEDIA_LOCATION) -> Access.NO_LOCATION
        else -> Access.ALL
    }

    /** With a few of the newest files of each folder, the first one is its cover. */
    fun folders(): List<Folder> = COLLECTIONS.flatMap { c ->
        query(c, arrayOf(MediaColumns.RELATIVE_PATH, MediaColumns._ID, MediaColumns.DATE_MODIFIED)) {
            Triple(it.getString(0) ?: "", ContentUris.withAppendedId(c, it.getLong(1)), it.getLong(2))
        }
    }.groupBy { it.first }.map { (path, files) -> Folder(path, files.size, files.sortedByDescending { it.third }.take(4).map { it.second }) }.sortedByDescending { it.count }

    /** Files that are still being written or are in the phone's trash are left out by the system. */
    fun files(folders: Set<String>, also: Set<String> = emptySet()): List<LocalFile> = files(COLLECTIONS) { path, uri -> path in folders || uri in also }

    /** Everything in the phone. */
    fun files(): List<LocalFile> = files(COLLECTIONS) { _, _ -> true }

    /** All videos in the phone, whatever folder they are in. */
    fun videos(): List<LocalFile> = files(listOf(MediaStore.Video.Media.EXTERNAL_CONTENT_URI)) { _, _ -> true }

    /** All pictures in the phone with where they are. */
    fun images(): List<PhoneImage> {
        val c = MediaStore.Images.Media.EXTERNAL_CONTENT_URI
        val settings = if (Build.VERSION.SDK_INT >= 30) arrayOf(MediaStore.Images.Media.EXPOSURE_TIME, MediaStore.Images.Media.F_NUMBER, MediaStore.Images.Media.ISO) else emptyArray()
        val more = query(c, arrayOf(MediaColumns._ID, MediaColumns.RELATIVE_PATH) + settings) {
            ContentUris.withAppendedId(c, it.getLong(0)).toString() to
                ((it.getString(1) ?: "") to if (settings.isEmpty()) null else (2..4).any { n -> !it.isNull(n) })
        }.toMap()
        return files(listOf(c)) { _, _ -> true }.mapNotNull { f -> more[f.key]?.let { (folder, shot) -> PhoneImage(f, folder, shot) } }
    }

    private fun files(from: List<Uri>, wanted: (String?, String) -> Boolean): List<LocalFile> = from.flatMap { c ->
        query(c, arrayOf(MediaColumns._ID, MediaColumns.DISPLAY_NAME, MediaColumns.SIZE, MediaColumns.DATE_MODIFIED,
            MediaColumns.MIME_TYPE, MediaColumns.DATE_TAKEN, MediaColumns.RELATIVE_PATH, MediaColumns.WIDTH, MediaColumns.HEIGHT,
            MediaColumns.ORIENTATION, MediaColumns.DURATION)) {
            val uri = ContentUris.withAppendedId(c, it.getLong(0))
            if (!wanted(it.getString(6), uri.toString()) || it.getLong(2) == 0L) null
            else MediaFile(uri, it.getString(1) ?: "${it.getLong(0)}", it.getLong(2),
                it.getLong(3), it.getString(4) ?: "image/jpeg", if (it.isNull(5) || it.getLong(5) <= 0) null else it.getLong(5) / 1000,
                ratio(it.getLong(7), it.getLong(8), it.getLong(9)), it.getLong(10) / 1000)
        }.filterNotNull()
    }

    /** Says that photos in the phone were added, changed or deleted. */
    val changes: Flow<Unit> = callbackFlow {
        val observer = object : ContentObserver(null) {
            override fun onChange(selfChange: Boolean) {
                trySend(Unit)
            }
        }
        COLLECTIONS.forEach { context.contentResolver.registerContentObserver(it, true, observer) }
        awaitClose { context.contentResolver.unregisterContentObserver(observer) }
    }.conflate()

    /** The size is that of the picture in the file, which may lie on its side. */
    private fun ratio(width: Long, height: Long, turned: Long) = when {
        width <= 0 || height <= 0 -> 1f
        turned % 180 == 0L -> width.toFloat() / height
        else -> height.toFloat() / width
    }.coerceIn(0.5f, 3f)

    private fun <T> query(collection: Uri, columns: Array<String>, read: (android.database.Cursor) -> T): List<T> =
        context.contentResolver.query(collection, columns, null, null, null)?.use { c ->
            buildList { while (c.moveToNext()) add(read(c)) }
        }.orEmpty()

    private inner class MediaFile(private val uri: Uri, override val name: String, override val size: Long,
                                  override val modified: Long, override val mime: String, override val takenAt: Long?,
                                  override val ratio: Float, override val seconds: Long) : LocalFile {
        override val key = uri.toString()

        // The untouched file with its place. The plain address gives out a copy with the place wiped: a different file, which
        // would not match what the device already has.
        override fun open(): InputStream = try {
            context.contentResolver.openInputStream(MediaStore.setRequireOriginal(uri)) ?: throw FileNotFoundException(name)
        } catch (e: SecurityException) {
            throw IOException("No permission to read the original", e)
        } catch (e: UnsupportedOperationException) {
            throw IOException("No permission to read the original", e)
        }

        override fun unchanged() = query(uri, arrayOf(MediaColumns.SIZE, MediaColumns.DATE_MODIFIED)) {
            it.getLong(0) == size && it.getLong(1) == modified
        }.singleOrNull() == true
    }

    companion object {
        val COLLECTIONS: List<Uri> = listOf(MediaStore.Images.Media.EXTERNAL_CONTENT_URI, MediaStore.Video.Media.EXTERNAL_CONTENT_URI)
        const val CAMERA = "DCIM/Camera/"
    }
}
