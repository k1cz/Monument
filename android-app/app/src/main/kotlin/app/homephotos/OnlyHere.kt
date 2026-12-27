package app.homephotos

import android.database.SQLException
import app.homephotos.core.Item
import app.homephotos.core.Local
import app.homephotos.core.LocalFile
import app.homephotos.core.item
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.FlowPreview
import kotlinx.coroutines.coroutineScope
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.flow.collectLatest
import kotlinx.coroutines.flow.combine
import kotlinx.coroutines.flow.debounce
import kotlinx.coroutines.flow.onStart
import kotlinx.coroutines.isActive
import kotlinx.coroutines.withContext

/**
 * Photos and videos from the folders that are backed up which are not on the device yet, for the timeline. Without a device it is all of them. Everything is found
 * out in the phone. Files that somebody deleted on the device are left out: they would come back to the timeline from the trash.
 */
class OnlyHere(private val home: Home) {
    private val _items = MutableStateFlow(emptyList<Item>())
    /** From the newest. */
    val items = _items.asStateFlow()

    private val _ready = MutableStateFlow(false)
    /** The phone has been looked through. */
    val ready = _ready.asStateFlow()

    /** All of one folder of the phone, from the newest. */
    fun of(folder: String) = home.phone.files(setOf(folder)).alone()
    private fun List<LocalFile>.alone() = map { Local(it, null).item() }.sortedByDescending { it.shot }

    private val _shown = MutableStateFlow(home.showPhone)
    val shown = _shown.asStateFlow()
    fun show(on: Boolean) {
        home.showPhone = on
        _shown.value = on
    }

    /** Runs while the app is on the screen. */
    @OptIn(FlowPreview::class)
    suspend fun keep() = combine(home.link, home.changes, home.phone.changes.onStart { emit(Unit) }, shown) { link, _, _, on -> link to on }
        .debounce(300)
        .collectLatest { (link, on) ->
            if (link != null && !on || home.phone.access() !in listOf(Access.ALL, Access.ONLY_SELECTED)) {
                _items.value = emptyList()
                _ready.value = true
                return@collectLatest
            }
            withContext(Dispatchers.IO) {
                if (link == null) {
                    _items.value = home.phone.files().alone()
                    _ready.value = true
                    return@withContext
                }
                try {
                    find(link)
                } catch (e: SQLException) {
                    if (home.link.value === link) throw e       // disconnecting takes the tables away under it
                }
            }
        }

    private suspend fun find(link: Link) = coroutineScope {
        if (!link.catalog.complete) return@coroutineScope      // it would look as if nothing was backed up
        val files = home.phone.files(home.folders)
        fun List<Local>.items() = map { it.item() }.sortedByDescending { it.shot }
        // What is certain comes at once, the content of the rest has to be read first.
        val (sure, rest) = link.backup.notThere(files, read = false) { !isActive }.partition { it.state != null }
        val before = _items.value.mapTo(HashSet()) { it.local!!.file.key }
        if (rest.none { it.file.key in before }) _items.value = sure.items()
        if (rest.isNotEmpty()) _items.value = (sure + link.backup.notThere(rest.map { it.file }, read = true) { !isActive }).items()
    }
}
