package app.homephotos

import android.app.Application
import android.content.Context
import android.net.ConnectivityManager
import android.net.NetworkCapabilities
import androidx.core.content.edit
import app.homephotos.core.Actions
import app.homephotos.core.Backup
import app.homephotos.core.Carrier
import app.homephotos.core.Catalog
import app.homephotos.core.Device
import app.homephotos.core.DeviceException
import app.homephotos.core.DeviceResting
import app.homephotos.core.NoStorage
import app.homephotos.core.DifferentDevice
import app.homephotos.core.End
import app.homephotos.core.Faces
import app.homephotos.core.Freeing
import app.homephotos.core.Health
import app.homephotos.core.Journal
import app.homephotos.core.Library
import app.homephotos.core.LogShots
import app.homephotos.core.Motions
import app.homephotos.core.LocalFile
import app.homephotos.core.Progress
import app.homephotos.core.Cleanup
import app.homephotos.core.Redate
import app.homephotos.core.Sent
import app.homephotos.core.Smaller
import app.homephotos.core.Studio
import app.homephotos.core.StudioPairing
import app.homephotos.core.Turner
import app.homephotos.core.Uploader
import app.homephotos.core.search
import coil3.ImageLoader
import coil3.PlatformContext
import coil3.SingletonImageLoader
import coil3.disk.DiskCache
import coil3.disk.directory
import coil3.key.Keyer
import coil3.network.okhttp.OkHttpNetworkFetcherFactory
import coil3.request.crossfade
import java.net.Inet4Address
import java.util.concurrent.atomic.AtomicBoolean
import kotlin.concurrent.thread
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.flow.update
import okhttp3.Call

open class HomeApp : Application(), SingletonImageLoader.Factory {
    protected open fun vault() = Vault(this)
    val home by lazy { Home(this, vault(), journal) }
    val journal by lazy { Journal(filesDir) }
    val watch by lazy { Watch(journal) }

    override fun onCreate() {
        super.onCreate()
        journal.keepCrashes()
        thread { journal.addExits(this) }
    }

    override fun newImageLoader(context: PlatformContext) = ImageLoader.Builder(context)
        .components {
            add(PhoneThumbs.Factory())
            add(Keyer<PhoneThumb> { data, _ -> data.key })
            add(OkHttpNetworkFetcherFactory(callFactory = {
                Call.Factory { r -> (home.link.value ?: throw IllegalStateException("Not paired")).device.pictures.newCall(r) }
            }))
        }
        .diskCache { DiskCache.Builder().directory(cacheDir.resolve("pictures")).maxSizeBytes(1L shl 30).build() }
        .crossfade(true).build()
}

val Context.home get() = (applicationContext as HomeApp).home

/** Everything that exists only while the app is paired with a device. */
class Link(context: Context, val device: Device, db: AndroidDb, clid: String,
           smaller: (List<Pair<String, Long>>, Long) -> Map<String, Pair<Smaller, String>>?, viaComputer: () -> Boolean, carrier: () -> Carrier?) {
    val catalog = Catalog(db, clid)
    val library = Library(catalog, db)
    val backup = Backup(db, catalog, device, carrier = carrier, viaComputer = viaComputer)
    val actions = Actions(device, catalog)
    val turner = Turner(device, catalog, context.filesDir.resolve("originals")) { jpeg, by -> turnJpeg(context, jpeg, by) }
    val faces = Faces(device, catalog)
    val motions = Motions(device, catalog, db)
    val logs = LogShots(device, db)
    val cleanup = Cleanup(device, catalog, db)
    val freeing = Freeing(db, catalog, backup, device, smaller = smaller)
    val redate = Redate(device, catalog, db)
}

/** The last two come from Studio, which watches the device all the time. */
enum class Trouble { UNREACHABLE, DIFFERENT_DEVICE, REJECTED, NO_ACCESS, HALTED, NO_STORAGE, WATCHED, WATCHED_STORAGE }

data class SyncStatus(val running: Boolean = false, val at: Long = 0, val target: Long = 0, val trouble: Trouble? = null,
                      /** Places and other details are being added to a copy made by an older version, in percent. */
                      val details: Int? = null,
                      /** When the trouble was found, in milliseconds. */
                      val tried: Long = 0)
/** [progress] stays after the run, so that its result can still be looked at. [paused] by the user: nothing is sent until they say so. */
data class BackupStatus(val running: Boolean = false, val progress: Progress? = null, val trouble: Trouble? = null, val checked: Long = 0,
                        val paused: Boolean = false)

class Home(val context: Application, private val vault: Vault, val journal: Journal) {
    private val prefs = context.getSharedPreferences("settings", Context.MODE_PRIVATE)
    private val db by lazy { AndroidDb(context) }
    val phone = Phone(context)

    val link = MutableStateFlow(vault.load()?.let(::connect))
    private fun connect(p: Pairing) = Link(context, Device(p.who, p.fingerprint, journal::add), db, p.who.clid, { originals, user ->
        try {
            studio.value?.smaller(originals, user, p.who.serial)
        } catch (_: DeviceException) {
            null
        }
    }, { viaComputer }) {
        studio.value?.let { s -> Carrier { f, sum, user, stop, progress -> s.carry(f, sum, user, p.who.serial, stop, progress) } }
    }

    /** Monument Studio on a computer. The app works without it, only the search by content does not. */
    val studio = MutableStateFlow(vault.studio()?.let(::Studio))

    fun setStudio(p: StudioPairing?) {
        vault.saveStudio(p)
        studio.value = p?.let(::Studio)
        hold(null)
    }

    /** What Studio says is wrong with the device. The backup waits and goes on by itself when Studio says that it is over. */
    val watched = MutableStateFlow(Trouble.entries.find { it.name == prefs.getString("held", "") })

    /** When Studio last said how the device is, in milliseconds; 0 when it has not yet. */
    val heardAt = MutableStateFlow(0L)

    private fun hold(h: Trouble?) {
        if (h != watched.value) journal.add("Studio: the Monument is ${when (h) { null -> "no longer held"; Trouble.WATCHED_STORAGE -> "without storage"; else -> "silent" }}")
        held = h?.name.orEmpty()
        val over = h == null && watched.value != null
        watched.value = h
        if (!over) return
        // The phone has met the same trouble. Without this it would leave the device alone for up to 15 more minutes and say that it is silent.
        link.value?.device?.recovered()
        _sync.update { if (it.trouble == Trouble.UNREACHABLE) it.copy(trouble = null) else it }
        _backup.update { if (it.trouble == Trouble.UNREACHABLE) it.copy(trouble = null) else it }
    }

    private fun heard(h: Health): Boolean {
        heardAt.value = System.currentTimeMillis()
        val before = watched.value
        hold(if (h.well) null else if (h.storage) Trouble.WATCHED_STORAGE else Trouble.WATCHED)
        if (before == null || !h.well) return false
        if (halted) {       // it was the same trouble, only the phone met it first
            halted = false
            link.value?.device?.wake()
            _backup.update { it.copy(trouble = null) }
        }
        return true
    }

    /** True when Studio has just said that the trouble is over. What the user paused stays paused. Blocks. */
    @Synchronized
    fun askStudio() = studio.value?.health(pairing?.who?.serial.orEmpty())?.let(::heard) == true

    /** Nothing stands in the way of sending. A Studio that does not answer is no reason to wait. Blocks. */
    @Synchronized
    fun mayGo(): Boolean {
        val serial = pairing?.who?.serial.orEmpty()
        val s = studio.value
        val health = s?.health(serial) ?: if (watched.value != null) s?.health(serial) else null
        if (health != null) heard(health) else if (!halted) hold(null)
        return !halted && watched.value == null
    }

    /** What could not be sent because of the device: nothing, all, or only what was chosen by hand. */
    var owed by Setting("owed", 0)
        private set

    private fun owe(chosen: Boolean) {
        owed = if (chosen && owed != OWED_ALL) OWED_CHOSEN else OWED_ALL
    }

    /** Names and photos of trips and people added to photos are the same here and in Studio, the newer choice wins. False when Studio is too old for that. Blocks. */
    fun share(with: Studio): Boolean {
        val l = link.value ?: return true
        val serial = pairing?.who?.serial.orEmpty()
        val trips = with.trips(l.library.tripChoices(), serial) ?: return false
        if (link.value === l && l.library.addTripChoices(trips)) changed()
        val marks = with.marks(l.catalog.marks.all(), serial) ?: return false
        if (link.value === l && l.catalog.marks.merge(marks)) changed()
        val told = l.catalog.hidden.unsent().take(5000)
        with.hidden(told, serial)?.let { if (link.value === l && l.catalog.hidden.merge(told, it)) changed() }
        with.births(l.catalog.births.all(), serial)?.let { if (link.value === l && l.catalog.births.merge(it)) changed() }
        val moving = with.motion(serial) ?: return true      // Studio from before it knew them
        if (link.value === l && l.motions.add(moving)) changed()
        return true
    }

    private val _changes = MutableStateFlow(0)
    /** Grows whenever the catalog or the backup changed and the screens should read again. */
    val changes = _changes.asStateFlow()
    fun changed() = _changes.update { it + 1 }

    private val _sync = MutableStateFlow(SyncStatus())
    val sync = _sync.asStateFlow()
    private val _backup = MutableStateFlow(BackupStatus(checked = prefs.getLong("checked", 0),
        trouble = (if (prefs.getBoolean("no_storage", false)) Trouble.NO_STORAGE else Trouble.HALTED).takeIf { prefs.getBoolean("halted", false) },
        paused = prefs.getBoolean("paused", false)))
    val backup = _backup.asStateFlow()

    // ---- settings ----
    var auto by Setting("auto", false)
    var mobileData by Setting("mobile_data", false)
    /** The backup sends everything through Studio and the network drive of the device, nothing to the device directly. */
    var viaComputer by Setting("via_computer", false)
    /** A notification in the morning about photos from this day in earlier years. */
    var morning by Setting("morning", false)
    /** Photos that are only in the phone are among the others. */
    var showPhone by Setting("show_phone", true)
    /** Details are open next to a photo. */
    var info by Setting("info", false)
    /** Changes of a photo by words are left to the second model of Studio. */
    var qwen by Setting("qwen", false)
    /** A face was moved from one person to another at least once, and the device took it. */
    var movedFace by Setting("moved_face", false)
    /** The user has decided what to do with the photos that were in the phone before. */
    var decided by Setting("decided", false)
    /** The device stopped answering during an upload. Nothing more is sent until the user says so. */
    var halted by Setting("halted", false)
        private set
    /** It was halted because the device said that it has no storage. */
    private var noStorage by Setting("no_storage", false)
    /** The name of [watched], for the next start of the app. */
    private var held by Setting("held", "")
    /** The user wants nothing to be sent for now, not even automatically. */
    var paused by Setting("paused", false)
        private set
    var folders: Set<String>
        get() = prefs.getStringSet("folders", null) ?: setOf(Phone.CAMERA)
        set(v) = prefs.edit { putStringSet("folders", v) }

    /** How photos are laid out, see [View]. */
    var view: View
        get() = View(Look.entries.getOrElse(prefs.getInt("look", 0)) { Look.DAYS }, prefs.getInt("size", DEFAULT_SIZE).coerceIn(SIZES.indices),
            Look.entries.getOrElse(prefs.getInt("look_before", 0)) { Look.DAYS })
        set(v) = prefs.edit {
            putInt("look", v.look.ordinal)
            putInt("size", v.size)
            putInt("look_before", v.before.ordinal)
        }

    private inner class Setting<T : Any>(private val name: String, private val default: T) {
        @Suppress("UNCHECKED_CAST")
        operator fun getValue(self: Any?, p: Any?): T = (prefs.all[name] ?: default) as T
        operator fun setValue(self: Any?, p: Any?, v: T) = prefs.edit {
            when (v) {
                is Boolean -> putBoolean(name, v)
                is Int -> putInt(name, v)
                else -> putString(name, "$v")
            }
        }
    }

    val pairing get() = vault.load()

    fun pair(p: Pairing) {
        val old = vault.load()
        // Another device or user: the old catalog says nothing about it.
        if (old != null && (old.fingerprint != p.fingerprint || old.who.clid != p.who.clid)) forget()
        vault.save(p)
        link.value?.device?.close()
        link.value = connect(p)
        _sync.value = SyncStatus()
        changed()
    }

    /** Blocks until a running backup lets go of the database. */
    fun forget() {
        leaving = true
        while (!busy.compareAndSet(false, true)) Thread.sleep(50)
        try {
            link.value?.device?.close()
            link.value = null
            wipe()
        } finally {
            leaving = false
            busy.set(false)
        }
    }

    private fun wipe() {
        vault.clear()
        studio.value = null
        prefs.edit(commit = true) { clear() }
        db.query("SELECT name FROM sqlite_master WHERE type='table' AND (name LIKE 'c\\_%' ESCAPE '\\' OR name LIKE 'b\\_%' ESCAPE '\\' OR name='meta')") {
            it.text(0)!!
        }.forEach { db.exec("DROP TABLE $it") }
        context.cacheDir.resolve("pictures").deleteRecursively()
        motionFolder(context).deleteRecursively()
        context.noBackupFilesDir.resolve(Memories.DIR).deleteRecursively()
        if (MemoriesWidget.ids(context).isNotEmpty()) MemoriesWidget.draw(context, null, java.time.LocalDate.now())
        _backup.value = BackupStatus()
        watched.value = null
    }

    // ---- work with the device; everything here blocks and belongs to a background thread ----
    fun refresh(byUser: Boolean = false, stop: () -> Boolean = { false }) {
        val l = link.value ?: return
        if (busy.get()) return      // a running backup reads the changes itself
        if (!byUser && watched.value != null) return        // it needs peace
        if (byUser) l.device.wake()
        _sync.update { it.copy(running = true, trouble = null) }
        try {
            var shown = 0L
            val new = l.catalog.sync(l.device) { at, target ->
                _sync.update { it.copy(at = at, target = target) }
                if (at - shown > 20_000) {      // the first download takes minutes, show what is already here
                    shown = at
                    changed()
                }
            }
            if (new) changed()
            l.freeing.remember()
            _sync.value = SyncStatus()
            l.catalog.refill(l.device, { stop() || busy.get() || link.value !== l }) { at, target ->
                _sync.update { it.copy(details = (100 * at / maxOf(1, target)).toInt()) }
                Thread.sleep(200)       // photos can be looked at in the meantime
            }
            if (_sync.value.details != null) {
                _sync.value = SyncStatus()
                changed()
            }
        } catch (e: DeviceException) {
            _sync.value = SyncStatus(trouble = trouble(e), tried = System.currentTimeMillis())
        }
    }

    fun trouble(e: DeviceException) = when {
        e is DifferentDevice -> Trouble.DIFFERENT_DEVICE
        e.status in 400..499 -> Trouble.REJECTED
        else -> Trouble.UNREACHABLE
    }

    private val busy = AtomicBoolean()
    @Volatile private var leaving = false

    /** The user wants to go on after the device stopped answering. */
    fun resume(stayPaused: Boolean = false) {
        halted = false
        if (!stayPaused) paused = false
        link.value?.device?.wake()
        _backup.update { it.copy(trouble = null, paused = paused) }
    }

    /** What is being sent now ends at once and starts over later. */
    @Volatile private var cut = false

    /** Nothing more is sent, by hand or automatically, until [resume]. */
    fun pause() {
        paused = true
        _backup.update { it.copy(paused = true) }
        journal.add("Backup: paused by the user")
        cutShort()
    }

    private fun cutShort() {
        cut = true
        if (busy.get()) link.value?.device?.cut()
    }

    /** Takes everything out of the queue. Nothing happens to the files, and new ones are sent as before. Blocks for a moment. */
    fun cancelQueue() {
        val l = link.value ?: return
        l.backup.drop()
        cutShort()
        _backup.update { it.copy(progress = null) }
        owed = 0
        journal.add("Backup: the queue was cancelled by the user")
        changed()
    }

    fun drop(keys: List<String>) {
        link.value?.backup?.drop(keys)
        changed()
    }

    val isBusy get() = busy.get()

    /** Returns null when a backup is already running or waits for the user. With [chosen] it sends only what was picked by hand. */
    fun backUp(send: Boolean = true, chosen: Boolean = false, stop: () -> Boolean = { false }): End? {
        val l = link.value ?: return null
        if (busy.get() || send && paused && !chosen) return null
        if (send && !mayGo()) {
            owe(chosen)
            return null
        }
        if (!busy.compareAndSet(false, true)) return null
        var guard: Guard? = null
        cut = false
        try {
            if (send && paused && !chosen) return null      // asked only now, so that a pause is never missed
            if (phone.access() !in listOf(Access.ALL, Access.ONLY_SELECTED)) {
                _backup.update { it.copy(trouble = Trouble.NO_ACCESS) }
                return End.STOPPED
            }
            _backup.update { it.copy(running = true, trouble = null, progress = null) }
            journal.add("Backup: " + if (send) "started" else "comparing")
            if (send && (!chosen || owed == OWED_CHOSEN)) owed = 0
            if (send && studio.value != null) guard = Guard()
            val picked = l.backup.chosen()
            val files: List<LocalFile> = phone.files(folders, picked)
            var last: Progress? = null
            val end = l.backup.run(files, send, { leaving || cut || stop() }, picked.takeIf { chosen }) { p ->
                val percent = maxOf(1, (p.file?.size ?: 0) / 100)
                val before = last
                if (!cut && (before == null || before.done != p.done || p.sent / percent != before.sent / percent || (p.waits == null) != (before.waits == null))) {
                    if (before?.done != p.done && p.done % 20 == 0) changed()
                    last = p
                    _backup.update { it.copy(progress = p) }
                }
            }
            journal.add("Backup: ended as $end, ${last?.done ?: 0} of ${last?.total ?: 0} files" +
                (l.backup.error?.takeIf { end == End.BROKE || end == End.UNREACHABLE }?.let { ", ${Journal.brief(it)}" } ?: ""))
            if (end == End.FINISHED) {
                val now = System.currentTimeMillis() / 1000
                prefs.edit { putLong("checked", now) }
                _backup.update { it.copy(checked = now) }
            }
            // Losing the home network in the middle of a file is normal, silence or an error on it is not.
            if (end == End.BROKE && (l.backup.error?.status != 0 || atHome())) {
                noStorage = l.backup.error is NoStorage
                halted = true
                _backup.update { it.copy(trouble = if (noStorage) Trouble.NO_STORAGE else Trouble.HALTED) }
                if (noStorage) studio.value?.refused(pairing?.who?.serial.orEmpty())?.let(::heard)
            } else if (end == End.UNREACHABLE || end == End.BROKE) _backup.update { it.copy(trouble = Trouble.UNREACHABLE) }
            if (send && end != End.FINISHED && !leaving && (halted || watched.value != null)) owe(chosen)
            return end
        } catch (e: DeviceException) {
            journal.add("Backup: ended as ${trouble(e)}, HTTP ${e.status}")
            _backup.update { it.copy(trouble = trouble(e)) }
            return End.UNREACHABLE
        } finally {
            guard?.end()
            _backup.update { it.copy(running = false) }
            busy.set(false)
            changed()
        }
    }

    /** While files are being sent, Studio may find out that the device needs peace. */
    private inner class Guard {
        @Volatile private var over = false
        private val thread = thread(isDaemon = true) {
            while (!over) {
                try {
                    Thread.sleep(ASK_STUDIO)
                } catch (_: InterruptedException) {
                    break
                }
                askStudio()
                if (watched.value != null && !over) {
                    cutShort()
                    break
                }
            }
        }

        fun end() {
            over = true
            thread.interrupt()
        }
    }

    /** Sends one picture that was made here. Null when a backup is running or waits for the user. */
    fun put(file: LocalFile, takenAt: Long): Sent? {
        val l = link.value ?: return null
        if (halted || !busy.compareAndSet(false, true)) return null
        try {
            l.device.wake()
            return Uploader(l.device).upload(file, takenAt, { leaving }) {}.also { journal.add("Edited photo: " + if (it.fresh) "sent" else "already there") }
        } finally {
            busy.set(false)
        }
    }

    /** Work with the device that must not meet a backup. Null when one is running or waits for the user. */
    fun <T> alone(what: (Link) -> T): T? {
        val l = link.value ?: return null
        if (halted || !busy.compareAndSet(false, true)) return null
        try {
            l.device.wake()
            return what(l)
        } finally {
            busy.set(false)
        }
    }

    /** Disconnecting waits for the work to stop. */
    val isLeaving get() = leaving

    /** The phone is in the same network as the device. */
    fun atHome() = pairing?.let { it.who.host.substringBeforeLast('.') in networks() } == true

    /**
     * The router may have given the device another address. It is recognized by its key, not by what it says.
     * True only when the address did change: a device that is silent on the known one is left alone.
     */
    fun findAgain(): Boolean {
        val error = link.value?.backup?.error ?: return false
        if (error is DeviceResting || error.status != 0 || !atHome()) return false
        val p = vault.load() ?: return false
        val host = search(networks(), p.who.port, p.fingerprint).keys.firstOrNull() ?: return false
        if (host == p.who.host) return false
        pair(p.copy(who = p.who.copy(host = host)))
        return true
    }

    /** First three numbers of the Wi-Fi or cable networks the phone is in. */
    fun networks(): List<String> {
        val cm = context.getSystemService(ConnectivityManager::class.java)
        @Suppress("DEPRECATION")
        return cm.allNetworks.filter { n ->
            cm.getNetworkCapabilities(n)?.run {
                hasTransport(NetworkCapabilities.TRANSPORT_WIFI) || hasTransport(NetworkCapabilities.TRANSPORT_ETHERNET)
            } == true
        }.flatMap { cm.getLinkProperties(it)?.linkAddresses.orEmpty() }.map { it.address }
            .filter { it is Inet4Address && it.isSiteLocalAddress }.map { it.hostAddress!!.substringBeforeLast('.') }.distinct()
    }

    companion object {
        const val OWED_CHOSEN = 1
        const val OWED_ALL = 2
        /** How often a running backup asks Studio about the device, in ms. */
        var ASK_STUDIO = 20_000L
    }
}
