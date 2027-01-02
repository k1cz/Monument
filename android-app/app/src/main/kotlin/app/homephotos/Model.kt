package app.homephotos

import android.app.Application
import android.content.Intent
import android.graphics.Bitmap
import android.net.Uri
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateListOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.setValue
import androidx.core.content.FileProvider
import androidx.lifecycle.AndroidViewModel
import androidx.lifecycle.viewModelScope
import app.homephotos.core.Actions
import app.homephotos.core.Computer
import app.homephotos.core.Credentials
import app.homephotos.core.DeviceException
import app.homephotos.core.Film
import app.homephotos.core.FilmSource
import app.homephotos.core.Filter
import app.homephotos.core.Item
import app.homephotos.core.Journal
import app.homephotos.core.Library
import app.homephotos.core.Local
import app.homephotos.core.LocalFile
import app.homephotos.core.Series
import app.homephotos.core.Shelf
import app.homephotos.core.Spot
import app.homephotos.core.Stopped
import app.homephotos.core.identify
import app.homephotos.core.restart
import app.homephotos.core.search
import java.io.File
import java.io.IOException
import java.time.LocalDate
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.currentCoroutineContext
import kotlinx.coroutines.delay
import kotlinx.coroutines.flow.MutableSharedFlow
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.asSharedFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.isActive
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import org.json.JSONException
import org.json.JSONObject

enum class Tab(val title: Int, val icon: Int) {
    PHOTOS(R.string.tab_photos, R.drawable.ic_photos),
    ALBUMS(R.string.tab_albums, R.drawable.ic_albums),
    PEOPLE(R.string.tab_people, R.drawable.ic_people),
    BACKUP(R.string.tab_backup, R.drawable.ic_backup),
}

/** Where one is among [photos]. */
class Walk(val photos: List<Item>, val at: Int) {
    val last get() = at == photos.size - 1
}

/** One step deeper than a tab; the last one is on the screen. */
sealed interface Page {
    data class Photos(val shelf: Shelf, val title: String) : Page
    data class Viewer(val items: List<Item>, val start: Int, val shelf: Shelf) : Page {
        /** The photo to come back to from a page opened over it. */
        var at: Long? = null
    }
    data object Pairing : Page
    data object Uploads : Page
    data object Search : Page
    data object Memories : Page
    data object Trips : Page
    /** [focus] is where to look first, otherwise all the photos fit in. */
    data class Map(val filter: Filter = Filter(), val focus: Spot? = null) : Page
    data object AboutDevice : Page
    data object Computer : Page
    /** Making a collage of the photos. */
    data class Making(val items: List<Item>) : Page
    /** Making an animation of the photos. */
    data class Moving(val items: List<Item>) : Page
    /** Restoring a photo in Studio. */
    data class Repairing(val item: Item) : Page
    /** Changing the look of a photo into a new copy. */
    data class Retouching(val work: PhotoWork, val walk: Walk? = null) : Page
    /** Highlights made by Studio. */
    data object Films : Page
    data class Filming(val from: FilmSource, val title: String, val subtitle: String) : Page
    data class Watching(val film: Film) : Page
    /** Videos made smaller by Studio. */
    data object Shrinking : Page
    data class Shrunk(val id: Long) : Page
    data object Cleaning : Page
    /** What Studio works on. */
    data object Chores : Page
    data object Best : Page
    /** Faces that Studio thinks are the person. */
    data class Offers(val person: Long, val name: String) : Page
    data object Approving : Page
    /** All faces put together under the person, and one of them in all its photos; [other] is who it could be. */
    data class Merged(val person: Long, val name: String) : Page
    data class MergedPhotos(val person: Long, val name: String, val face: Long, val other: Long? = null) : Page
    /** Faces that probably are under a wrong person. */
    data object Suspects : Page
    /** Photos without a date that belong together. */
    data object SeriesList : Page
    data class Dated(val one: Series) : Page
    /** Other copies of the photos that Studio compared with the device. */
    data object CopiesCheck : Page
    data class Checked(val copy: Long, val state: app.homephotos.core.Checked.State) : Page
    /** What went wrong, see [app.homephotos.core.Journal]. */
    data object Notes : Page
    data class Faces(val person: Long, val name: String) : Page
    /** Named people with faces to check. */
    data object Checks : Page
    /** Similar faces without a name, and one such group. */
    data object Groups : Page
    data class Group(val id: Long, val unknown: Boolean = false) : Page
    /** Faces that belong to nobody, to be given to the [person] or to anybody. */
    data class Loose(val person: Long? = null, val name: String = "") : Page
    /** The [faces] in all their photos, to be given to the [person] or to anybody. */
    data class Look(val faces: List<Long>, val person: Long? = null, val name: String = "") : Page
    data object Folders : Page
    /** Which folders of the phone are backed up. */
    data object Choosing : Page
    /** Drawings, screenshots and what came in messages. */
    data object Clutter : Page
    /** Backed up photos and videos that can leave the phone. */
    data object Freeing : Page
    /** Without a [path] all videos of the phone. */
    data class PhoneFolder(val path: String?) : Page
}

sealed interface PairState {
    data object Idle : PairState
    data object Working : PairState
    data class Failed(val message: Int) : PairState
}

/** Reads the code that Monument Studio shows under Settings. */
fun fromCode(text: String): Credentials? = try {
    if (!text.startsWith("homephotos:")) null
    else JSONObject(text.substringAfter(':')).run {
        Credentials(getString("host"), getInt("port"), getString("clid"), getString("auth"), getString("serial"))
    }
} catch (_: JSONException) {
    null
}

/** Reads the code that Studio shows for connecting the phone to itself: which computer, and the one-time password. */
fun fromStudioCode(text: String): Pair<Computer, String>? = try {
    if (!text.startsWith("homephotos-studio:")) null
    else JSONObject(text.substringAfter(':')).run { computer("key") to getString("code") }
} catch (_: JSONException) {
    null
}

class Model(app: Application) : AndroidViewModel(app) {
    val home = app.home
    val tab = MutableStateFlow(Tab.PHOTOS)
    val pages = mutableStateListOf<Page>()

    private val _view = MutableStateFlow(home.view)
    val view = _view.asStateFlow()
    fun setView(v: View) {
        _view.value = v
        home.view = v
    }

    val editor = Editor(home, viewModelScope) { _messages.tryEmit(it) }

    val comparing = Comparing(home, viewModelScope) { _messages.tryEmit(it) }

    /** What is being searched for; it stays when a found photo is opened. */
    val filter = MutableStateFlow(Filter())

    /** The photo at which the viewer was left, when it is another one than was opened. The timeline moves to it. */
    var viewed: Long? = null

    /** Others are compared with this photo, wherever they are opened from. */
    var pinned by mutableStateOf<Pinned?>(null)

    private val _messages = MutableSharedFlow<Int>(extraBufferCapacity = 4)
    val clutter = Clutter()
    val logged = LogSaving(home, viewModelScope)
    val room = Room(home, viewModelScope, ::say)

    val messages = _messages.asSharedFlow()
    fun say(message: Int) {
        _messages.tryEmit(message)
    }

    val asking = Asking(home, viewModelScope)

    val onlyHere = OnlyHere(home)

    val repair = Repair(home, viewModelScope, asking::trouble)

    val updating = Updating(home, viewModelScope, asking::trouble)

    val filming = Filming(home, viewModelScope, asking::trouble)

    val sorting = Sorting(home, asking::trouble)
    val stamps = Stamping(home, asking::trouble)
    val watching = Watching(home, asking::trouble)
    val choosing = Choosing(home, viewModelScope, asking::trouble)
    val approving = Approving(home, viewModelScope, asking::trouble, ::refreshed)
    val dating = Dating(home, viewModelScope, asking::trouble, ::refreshed)
    val offering = Offering(home, viewModelScope, asking::trouble)
    val belonging = Belonging(home, viewModelScope, asking::trouble, ::say, { asking.shareNow(); refreshed() })
    fun studioTrouble(e: DeviceException) = asking.trouble(e)
    private suspend fun refreshed() { withContext(Dispatchers.IO) { home.refresh(byUser = true) } }

    val naming = Naming(viewModelScope, { act(it) }) { if (it is Page.Group && pages.lastOrNull() is Page.Group) pages[pages.lastIndex] = it else pages += it }

    val shrinking = Shrinking(home, viewModelScope, asking::trouble)

    val pairState = MutableStateFlow<PairState>(PairState.Idle)
    val found = MutableStateFlow<List<String>?>(null)

    /** Runs while the app is on the screen. */
    suspend fun keepFresh() {
        var opened = true
        while (true) {
            withContext(Dispatchers.IO) { home.refresh(byUser = opened, stop = { !isActive }) }
            opened = false
            delay(60_000)
        }
    }

    private suspend fun goOn() {
        BackupWorker.again(home.context, 0)
        withContext(Dispatchers.IO) { home.refresh() }
    }

    val checking = MutableStateFlow(false)

    /** The user wants to know at once whether the device is well. While Studio says that it is not, only Studio is asked. */
    fun checkNow() = viewModelScope.launch(Dispatchers.IO) {
        if (!checking.compareAndSet(false, true)) return@launch
        try {
            val waited = home.watched.value != null
            val began = System.currentTimeMillis()
            home.mayGo()
            if (home.watched.value == null && waited) goOn()
            else if (home.watched.value == null || home.heardAt.value < began) home.refresh(byUser = true)      // Studio is off
        } finally {
            checking.value = false
        }
    }

    /** The same: what Studio knows about the device. It asks the computer only, so it may go on while the device is silent. */
    suspend fun keepWatch() {
        val began = System.currentTimeMillis()
        while (true) {
            if (home.link.value != null && home.studio.value != null && !home.isBusy && withContext(Dispatchers.IO) { home.askStudio() }) goOn()
            // what it said long ago no longer holds when it has been turned off since
            if (home.watched.value != null && System.currentTimeMillis() - maxOf(began, home.heardAt.value) > 180_000 && withContext(Dispatchers.IO) { home.mayGo() }) goOn()
            delay(if (home.watched.value != null) 20_000 else 60_000)
        }
    }

    fun refresh() = viewModelScope.launch(Dispatchers.IO) { if (home.link.value == null) home.changed() else home.refresh(byUser = true) }

    fun back() {
        (pages.removeLastOrNull() as? Page.Retouching)?.work?.close()
    }

    /** Runs a change on the device and says so when it failed. */
    fun change(done: Int? = null, what: Actions.() -> Unit) = viewModelScope.launch(Dispatchers.IO) { act { what(); done } }

    private suspend fun act(what: Actions.() -> Int?) {
        val link = home.link.value ?: return
        try {
            link.device.wake()
            link.actions.what()?.let { _messages.emit(it) }
        } catch (_: DeviceException) {
            _messages.emit(R.string.change_failed)
        }
        home.changed()
    }

    /** Deletes these from the trash of the device, after the user has confirmed exactly them. */
    fun deleteForGood(ids: List<Long>) = viewModelScope.launch(Dispatchers.IO) {
        val link = home.link.value ?: return@launch
        val left = try {
            link.device.wake()
            link.actions.deleteForGood(ids)
        } catch (e: DeviceException) {
            home.journal.add("Trash: deleting ${ids.size} items failed, " + if (e.status > 0) "HTTP ${e.status}" else Journal.brief(e.cause ?: e))
            null
        }
        if (left != null) home.journal.add("Trash: ${ids.size} items to delete for good, $left left")
        _messages.emit(when (left) {
            null -> R.string.gone_failed
            0 -> R.string.gone_done
            else -> R.string.gone_part
        })
        home.changed()
    }

    /** Changes something that the device does not know about: names and photos of trips and people added to photos, which are shared with Studio. */
    fun arrange(done: Int? = null, what: Library.() -> Unit) = viewModelScope.launch(Dispatchers.IO) {
        home.link.value?.library?.what() ?: return@launch
        home.changed()
        asking.shareNow()
        done?.let { _messages.emit(it) }
    }

    /** The birthday stays in the phone and in Studio. */
    fun bornOn(person: Long, day: LocalDate?) = viewModelScope.launch(Dispatchers.IO) {
        home.link.value?.catalog?.births?.put(person, day) ?: return@launch
        home.changed()
        asking.shareNow()
    }

    /** Gives faces to somebody, without the photos that are [wrong]. */
    fun give(faces: List<Long>, name: String, wrong: List<Long> = emptyList(), back: Page? = null) = naming.give(name, faces, back = back) {
        if (nameFaces(faces, name, wrong) == 0) R.string.who_saved else R.string.look_left
    }

    /** Puts faces aside as unknown or [thrown] away, or offers them again. The device is not told, Studio is. */
    fun hide(faces: List<Long>, on: Boolean, thrown: Boolean = false, quiet: Boolean = false) = viewModelScope.launch(Dispatchers.IO) {
        home.link.value?.catalog?.hidden?.put(faces, on, thrown) ?: return@launch
        home.changed()
        asking.shareNow()
        if (!quiet) _messages.emit(if (thrown) R.string.faces_thrown else if (on) R.string.faces_hidden else R.string.faces_offered)
    }

    fun restart() = viewModelScope.launch(Dispatchers.IO) {
        val device = home.link.value?.device ?: return@launch
        _messages.emit(try {
            device.wake()
            device.restart()
            R.string.restarting
        } catch (e: DeviceException) {
            if (e.status == 0) R.string.restart_silent else R.string.change_failed
        })
    }

    // ---- pairing ----
    fun find(port: Int) = viewModelScope.launch(Dispatchers.IO) {
        pairState.value = PairState.Working
        found.value = search(home.networks(), port).keys.toList()
        pairState.value = PairState.Idle
    }

    fun pairFromCode(text: String) {
        val who = fromCode(text)
        if (who != null) pair(who) else pairState.value = PairState.Failed(R.string.pair_bad_code)
    }

    fun pair(who: Credentials) = viewModelScope.launch(Dispatchers.IO) {
        pairState.value = PairState.Working
        pairState.value = try {
            val p = Pairing(who, identify(who.host, who.port).fingerprint)
            app.homephotos.core.Device(p.who, p.fingerprint).run {
                try {
                    get("events")     // checks the credentials before they are stored
                } finally {
                    close()
                }
            }
            home.pair(p)
            BackupWorker.schedule(getApplication())
            pages.clear()
            home.refresh()
            PairState.Idle
        } catch (e: DeviceException) {
            home.journal.add("Pairing with the device failed, " + if (e.status > 0) "HTTP ${e.status}" else Journal.brief(e.cause ?: e))
            PairState.Failed(if (e.status in 400..499) R.string.trouble_rejected else R.string.pair_no_answer)
        } catch (_: IllegalArgumentException) {
            PairState.Failed(R.string.pair_bad_input)   // characters that cannot be sent
        }
    }

    fun forget() = viewModelScope.launch(Dispatchers.IO) {
        home.forget()
        BackupWorker.schedule(getApplication())
        coil3.SingletonImageLoader.get(getApplication()).memoryCache?.clear()
        pages.clear()
        tab.value = Tab.PHOTOS
    }

    // ---- backup ----
    fun check() = viewModelScope.launch(Dispatchers.IO) {
        home.link.value?.device?.wake()
        home.backUp(send = false)
    }

    fun startBackup(sendOld: Boolean) = viewModelScope.launch(Dispatchers.IO) {
        if (!sendOld) home.link.value?.backup?.skipMissing()
        home.decided = true
        home.auto = true
        BackupWorker.schedule(getApplication())
        BackupWorker.now(getApplication())
        home.changed()
    }

    fun setAuto(on: Boolean) {
        home.auto = on
        BackupWorker.schedule(getApplication())
        home.changed()
    }

    fun setMobileData(on: Boolean) {
        home.mobileData = on
        BackupWorker.schedule(getApplication())
        home.changed()
    }

    fun setViaComputer(on: Boolean) {
        home.viaComputer = on
        home.changed()
    }

    fun sendAgain(keys: List<String>) = viewModelScope.launch(Dispatchers.IO) {
        home.link.value?.backup?.sendAgain(keys)
        home.changed()
        if (home.paused) say(R.string.paused_queued) else BackupWorker.now(getApplication())
    }

    fun pause() = viewModelScope.launch(Dispatchers.IO) { home.pause() }
    fun cancelQueue() = viewModelScope.launch(Dispatchers.IO) { home.cancelQueue() }
    fun drop(keys: List<String>) = viewModelScope.launch(Dispatchers.IO) { home.drop(keys) }

    /** Picked by hand in a folder of the phone. */
    fun send(files: List<LocalFile>) = viewModelScope.launch(Dispatchers.IO) {
        home.link.value?.backup?.choose(files) ?: return@launch
        home.changed()
        BackupWorker.chosen(getApplication())
    }

    /** A file of the phone can be given to another app as it is. */
    fun shareLocal(what: List<Local>, open: (Intent) -> Unit) {
        val files = what.map { Uri.parse(it.file.key) }
        val send = if (files.size == 1) Intent(Intent.ACTION_SEND).setType(what[0].file.mime).putExtra(Intent.EXTRA_STREAM, files[0])
        else Intent(Intent.ACTION_SEND_MULTIPLE).setType(what.map { it.file.mime.substringBefore('/') }.distinct().singleOrNull()?.let { "$it/*" } ?: "*/*")
            .putParcelableArrayListExtra(Intent.EXTRA_STREAM, ArrayList(files))
        open(Intent.createChooser(send.addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION), null))
    }

    // ---- collages and animations ----
    val drawing = MutableStateFlow(false)

    private fun making(failed: Int, what: suspend () -> Unit) = viewModelScope.launch {
        if (!drawing.compareAndSet(expect = false, update = true)) return@launch
        try {
            what()
        } catch (e: IOException) {
            home.journal.add("Making a picture failed, ${Journal.brief(e)}")
            _messages.emit(failed)
        } finally {
            drawing.value = false
        }
    }

    private fun collage(plan: CollagePlan, use: suspend (Bitmap) -> Unit) = making(R.string.collage_failed) {
        use(withContext(Dispatchers.Default) { draw(getApplication(), home.link.value?.device, plan) })
    }

    fun saveCollage(plan: CollagePlan) = collage(plan) { picture ->
        withContext(Dispatchers.IO) {
            saveToGallery(getApplication(), madeName("collage", "jpg"), "image/jpeg") { picture.compress(Bitmap.CompressFormat.JPEG, 92, it) }
        }
        _messages.emit(R.string.collage_saved)
    }

    fun shareCollage(plan: CollagePlan, open: (Intent) -> Unit) = collage(plan) { picture ->
        open(sending(withContext(Dispatchers.IO) {
            shared().resolve(madeName("collage", "jpg")).also { f -> f.outputStream().use { picture.compress(Bitmap.CompressFormat.JPEG, 92, it) } }
        }))
    }

    fun saveGif(frames: List<Bitmap>, ms: Int) = making(R.string.gif_failed) {
        withContext(Dispatchers.Default) { saveToGallery(getApplication(), madeName("animation", "gif"), "image/gif") { it.gif(frames, ms) } }
        _messages.emit(R.string.gif_saved)
    }

    fun shareGif(frames: List<Bitmap>, ms: Int, open: (Intent) -> Unit) = making(R.string.gif_failed) {
        open(sending(withContext(Dispatchers.Default) {
            shared().resolve(madeName("animation", "gif")).also { f -> f.outputStream().use { it.gif(frames, ms) } }
        }))
    }

    fun saveFilm(file: File) = making(R.string.film_save_failed) {
        withContext(Dispatchers.IO) { saveToGallery(getApplication(), file.name, "video/mp4") { out -> file.inputStream().use { it.copyTo(out) } } }
        _messages.emit(R.string.film_saved)
    }

    /** The film is given away from where it is, a copy would take its room once more. */
    fun shareFilm(file: File, open: (Intent) -> Unit) = open(sending(file))

    // ---- notes about errors ----
    fun shareNotes(open: (Intent) -> Unit) = viewModelScope.launch {
        open(sending(withContext(Dispatchers.IO) { shared().resolve(notesName()).apply { writeText(notes()) } }))
    }

    fun saveNotes(to: Uri) = viewModelScope.launch(Dispatchers.IO) {
        _messages.emit(try {
            getApplication<Application>().contentResolver.openOutputStream(to, "wt")!!.use { it.write(notes().toByteArray()) }
            R.string.notes_saved
        } catch (_: IOException) {
            R.string.notes_failed
        })
    }

    private fun notes() = "${aboutPhone(getApplication())}\n\n${home.journal.text()}"

    fun retouch(vararg items: Item) {
        pages += Page.Retouching(PhotoWork(home, viewModelScope, items.toList(), asking::trouble, ::say))
    }

    /** Goes through photos with a stamp one by one, see [PhotoWork.findStamp]. */
    fun walk(photos: List<Item>, at: Int) {
        pages += Page.Retouching(PhotoWork(home, viewModelScope, listOf(photos[at]), asking::trouble, ::say, stamp = true), Walk(photos, at))
    }

    fun next(walk: Walk) {
        if ((pages.lastOrNull() as? Page.Retouching)?.walk !== walk) return
        back()
        if (walk.last) say(R.string.stamp_end) else walk(walk.photos, walk.at + 1)
    }

    // ---- sharing ----
    /** An empty place for a file that is given to another app. */
    private fun shared() = getApplication<Application>().cacheDir.resolve("share").apply { deleteRecursively(); mkdirs() }

    private fun sending(file: File): Intent {
        val app = getApplication<Application>()
        val uri = FileProvider.getUriForFile(app, "${app.packageName}.share", file)
        return Intent.createChooser(Intent(Intent.ACTION_SEND).setType(app.contentResolver.getType(uri) ?: "*/*")
            .putExtra(Intent.EXTRA_STREAM, uri).addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION), null)
    }

    fun share(item: Item, open: (Intent) -> Unit) = viewModelScope.launch {
        val app = getApplication<Application>()
        if (item.video) _messages.emit(R.string.downloading)
        try {
            val file = withContext(Dispatchers.IO) {
                val device = home.link.value?.device ?: throw IOException()
                val dir = shared()
                val name = item.name.substringAfterLast('/').substringAfterLast('\\').ifBlank { "${item.id}" }
                val context = currentCoroutineContext()
                dir.resolve(name).also { f -> f.outputStream().use { device.download(item.id, it, stop = { !context.isActive }) } }
            }
            open(sending(file))
        } catch (e: IOException) {
            home.journal.add("Download failed, ${Journal.brief(e)}")
            _messages.emit(R.string.download_failed)
        } catch (_: Stopped) {
            // the app was closed meanwhile
        }
    }
}
