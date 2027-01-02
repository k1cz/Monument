package app.homephotos

import android.text.format.DateFormat
import androidx.activity.compose.BackHandler
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.RowScope
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.material3.Badge
import androidx.compose.material3.BadgedBox
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.LinearProgressIndicator
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Scaffold
import androidx.compose.material3.ShortNavigationBar
import androidx.compose.material3.ShortNavigationBarItem
import androidx.compose.material3.SnackbarHost
import androidx.compose.material3.SnackbarHostState
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.material3.TopAppBar
import androidx.compose.material3.darkColorScheme
import androidx.compose.runtime.Composable
import androidx.compose.runtime.CompositionLocalProvider
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.State
import androidx.compose.runtime.getValue
import androidx.compose.runtime.key
import androidx.compose.runtime.produceState
import androidx.compose.runtime.remember
import androidx.compose.runtime.saveable.rememberSaveableStateHolder
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.platform.LocalResources
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.lifecycle.Lifecycle
import androidx.lifecycle.compose.LocalLifecycleOwner
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import androidx.lifecycle.repeatOnLifecycle
import app.homephotos.core.Shelf
import java.util.Date
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext

@Composable
fun AppTheme(content: @Composable () -> Unit) = MaterialTheme(
    darkColorScheme(
        primary = Color(0xFFF5B301), onPrimary = Color(0xFF1B1400),
        primaryContainer = Color(0xFF3A2E08), onPrimaryContainer = Color(0xFFFFDF92),
        secondary = Color(0xFFF5B301), onSecondary = Color(0xFF1B1400), tertiary = Color(0xFF7FB2FF), onTertiary = Color(0xFF0B1826),
        secondaryContainer = Color(0xFF2E2A1C), onSecondaryContainer = Color(0xFFF5B301),
        background = Color(0xFF0E0F13), onBackground = Color(0xFFE7E9EE),
        surface = Color(0xFF0E0F13), onSurface = Color(0xFFE7E9EE), onSurfaceVariant = Color(0xFF9AA1B1),
        surfaceContainer = Color(0xFF15171D), surfaceContainerHigh = Color(0xFF1F222B), surfaceContainerHighest = Color(0xFF262A35),
        surfaceContainerLow = Color(0xFF15171D), surfaceVariant = Color(0xFF1F222B),
        outline = Color(0xFF4A5062), outlineVariant = Color(0xFF2B2F3B), error = Color(0xFFFF6B79),
    ), content = content)

/** Reads from the local catalog off the main thread, and again after every change. Null until the first answer. */
@Composable
fun <T> read(model: Model, vararg keys: Any?, query: (Link) -> T): State<T?> {
    val link by model.home.link.collectAsStateWithLifecycle()
    val changes by model.home.changes.collectAsStateWithLifecycle()
    return produceState<T?>(null, link, changes, *keys) {
        value = link?.let { l -> withContext(Dispatchers.IO) { query(l) } }
    }
}

/** Reads the photos of the phone off the main thread, and again after they change. Null until the first answer. */
@Composable
fun <T> phone(model: Model, vararg keys: Any?, query: () -> T): State<T?> {
    val items by model.onlyHere.items.collectAsStateWithLifecycle()
    val changes by model.home.changes.collectAsStateWithLifecycle()
    val link by model.home.link.collectAsStateWithLifecycle()
    val looked by model.onlyHere.ready.collectAsStateWithLifecycle()
    val ready = link != null || looked
    return produceState<T?>(null, items, changes, ready, *keys) { if (ready) value = withContext(Dispatchers.IO) { query() } }
}

/** Without a device the app is a gallery of the phone: these tabs, and the names they have then. */
private val ALONE = mapOf(Tab.PHOTOS to R.string.tab_photos, Tab.ALBUMS to R.string.tab_folders, Tab.BACKUP to R.string.tab_more)

@Composable
fun Root(model: Model) = Surface(Modifier.fillMaxSize()) {
    val link by model.home.link.collectAsStateWithLifecycle()
    val alone = link == null
    val owner = LocalLifecycleOwner.current
    LaunchedEffect(link) { owner.repeatOnLifecycle(Lifecycle.State.STARTED) { model.keepFresh() } }
    LaunchedEffect(link) { owner.repeatOnLifecycle(Lifecycle.State.STARTED) { model.keepWatch() } }
    LaunchedEffect(link) { owner.repeatOnLifecycle(Lifecycle.State.STARTED) { model.asking.keepSharing() } }
    LaunchedEffect(link) { owner.repeatOnLifecycle(Lifecycle.State.STARTED) { model.onlyHere.keep() } }

    val studio by model.home.studio.collectAsStateWithLifecycle()
    LaunchedEffect(link, studio) { owner.repeatOnLifecycle(Lifecycle.State.STARTED) { model.updating.keep() } }
    val update by model.updating.state.collectAsStateWithLifecycle()

    val snack = remember { SnackbarHostState() }
    val resources = LocalResources.current
    LaunchedEffect(resources) { model.messages.collect { snack.showSnackbar(resources.getString(it)) } }

    val saved = rememberSaveableStateHolder()   // coming back from a photo must not lose the place on the timeline
    val page = model.pages.lastOrNull()
    val tab by model.tab.collectAsStateWithLifecycle()
    BackHandler(page != null || tab != Tab.PHOTOS) { if (page != null) model.back() else model.tab.value = Tab.PHOTOS }

    Box {
        when (page) {
            is Page.Viewer -> ViewerScreen(model, page)
            is Page.Photos -> saved.SaveableStateProvider("${page.shelf}") {
                val person = page.shelf as? Shelf.OfPerson
                CompositionLocalProvider(LocalBorn provides person?.let { born(model)[it.id] }) {
                    PhotosScreen(model, page.shelf, page.title, onBack = model::back, above = person?.let { { PersonWork(model, it.id) } })
                }
            }
            Page.Pairing -> PairScreen(model)
            Page.Uploads -> UploadsScreen(model)
            Page.Search -> saved.SaveableStateProvider("search") { SearchScreen(model) }
            Page.Memories -> saved.SaveableStateProvider("memories") { MemoriesScreen(model) }
            Page.Trips -> saved.SaveableStateProvider("trips") { TripsScreen(model) }
            is Page.Map -> saved.SaveableStateProvider("$page") { MapScreen(model, page) }
            Page.Chores -> ChoresScreen(model)
            Page.Best -> saved.SaveableStateProvider("best") { BestScreen(model) }
            Page.Approving -> ApproveScreen(model)
            is Page.Offers -> saved.SaveableStateProvider("$page") { OffersScreen(model, page) }
            Page.SeriesList -> saved.SaveableStateProvider("series") { SeriesListScreen(model) }
            is Page.Dated -> key(page.one.key) { SeriesScreen(model, page.one) }
            Page.CopiesCheck -> saved.SaveableStateProvider("copies") { CopiesCheckScreen(model) }
            is Page.Checked -> saved.SaveableStateProvider("$page") { CheckedScreen(model, page.copy, page.state) }
            Page.Cleaning -> saved.SaveableStateProvider("cleaning") { CleanupScreen(model) }
            is Page.Faces -> FacesScreen(model, page)
            Page.Checks -> saved.SaveableStateProvider("checks") { ChecksScreen(model) }
            Page.Groups -> saved.SaveableStateProvider("groups") { GroupsScreen(model) }
            is Page.Group -> GroupScreen(model, page)
            is Page.Merged -> saved.SaveableStateProvider("$page") { MergedScreen(model, page) }
            is Page.MergedPhotos -> saved.SaveableStateProvider("$page") { MergedPhotosScreen(model, page) }
            Page.Suspects -> saved.SaveableStateProvider("suspects") { SuspectsScreen(model) }
            is Page.Look -> saved.SaveableStateProvider("$page") { LookScreen(model, page) }
            is Page.Loose -> saved.SaveableStateProvider("$page") { LooseScreen(model, page) }
            is Page.Making -> saved.SaveableStateProvider("collage") { CollageScreen(model, page) }
            is Page.Moving -> saved.SaveableStateProvider("gif") { GifScreen(model, page) }
            Page.Films -> saved.SaveableStateProvider("films") { FilmsScreen(model) }
            is Page.Filming -> FilmScreen(model, page)
            is Page.Watching -> WatchScreen(model, page.film)
            Page.Shrinking -> saved.SaveableStateProvider("shrinking") { ShrinkingScreen(model) }
            is Page.Shrunk -> ShrunkScreen(model, page.id)
            is Page.Retouching -> key(page.work) { RetouchScreen(model, page.work, page.walk) }
            is Page.Repairing -> RepairScreen(model, page.item)
            Page.Computer -> StudioScreen(model)
            Page.Notes -> NotesScreen(model)
            Page.AboutDevice -> DeviceScreen(model)
            Page.Choosing -> saved.SaveableStateProvider("choosing") { ChooseFoldersScreen(model) }
            Page.Folders -> saved.SaveableStateProvider("folders") { FoldersScreen(model) }
            Page.Clutter -> ClutterScreen(model)
            Page.Freeing -> FreeingScreen(model)
            is Page.PhoneFolder -> if (alone && page.path != null) saved.SaveableStateProvider("folder ${page.path}") {
                PhotosScreen(model, Shelf.Library, page.path.trimEnd('/').substringAfterLast('/').ifEmpty { "/" }, model::back, folder = page.path)
            } else FolderScreen(model, page.path)
            null -> Scaffold(bottomBar = {
                ShortNavigationBar(containerColor = MaterialTheme.colorScheme.surfaceContainerLow) {
                    Tab.entries.filter { !alone || it in ALONE }.forEach { t ->
                        ShortNavigationBarItem(t == tab, { model.tab.value = t }, {
                            BadgedBox({ if (t == Tab.BACKUP && update != null) Badge() }) { Icon(painterResource(if (alone && t == Tab.BACKUP) R.drawable.ic_more else t.icon), null) }
                        },
                            label = { Text(stringResource(ALONE[t].takeIf { alone } ?: t.title), maxLines = 1) })
                    }
                }
            }) { pad ->
                Box(Modifier.padding(bottom = pad.calculateBottomPadding())) {
                    saved.SaveableStateProvider(if (alone) "alone ${tab.name}" else tab.name) {
                        if (alone) when (tab) {
                            Tab.ALBUMS -> FoldersScreen(model)
                            Tab.BACKUP -> MoreScreen(model)
                            else -> GalleryScreen(model)
                        } else when (tab) {
                            Tab.PHOTOS -> PhotosScreen(model, Shelf.Library, stringResource(R.string.tab_photos))
                            Tab.ALBUMS -> AlbumsScreen(model)
                            Tab.PEOPLE -> PeopleScreen(model)
                            Tab.BACKUP -> BackupScreen(model)
                        }
                    }
                }
            }
        }
        // the pages with faces have more buttons at the bottom, and a message must not lie over them
        Column(Modifier.align(Alignment.BottomCenter).padding(bottom = if (page is Page.Loose || page is Page.Look || page is Page.Faces) 200.dp else 88.dp)) {
            SnackbarHost(snack)
            NamedBar(model)
            MovedBar(model)
        }
    }
}

@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun Header(title: String, onBack: (() -> Unit)? = null, backIcon: Int = R.drawable.ic_back, actions: @Composable RowScope.() -> Unit = {}) =
    TopAppBar({
        // the main tabs carry a larger name than pages opened from them
        Text(title, style = if (onBack == null) MaterialTheme.typography.headlineSmall else MaterialTheme.typography.titleLarge,
            fontWeight = FontWeight.SemiBold, maxLines = 1, overflow = TextOverflow.Ellipsis)
    },
        navigationIcon = { onBack?.let { IconButton(it) { Icon(painterResource(backIcon), stringResource(R.string.back)) } } },
        actions = actions, expandedHeight = 52.dp)

@Composable
fun Action(icon: Int, label: Int, enabled: Boolean = true, tint: Color = Color.Unspecified, onClick: () -> Unit) =
    IconButton(onClick, enabled = enabled) {
        Icon(painterResource(icon), stringResource(label), tint = if (tint == Color.Unspecified) androidx.compose.material3.LocalContentColor.current else tint)
    }

@Composable
fun Empty(text: String) = Box(Modifier.fillMaxSize().padding(32.dp), Alignment.Center) {
    Text(text, color = MaterialTheme.colorScheme.onSurfaceVariant, textAlign = TextAlign.Center)
}

/** A thin strip under the header: first download, or why the device cannot be reached. */
/** When the trouble with the device was last looked at, and a way to look at it again. */
@Composable
fun CheckNow(model: Model) {
    val watched by model.home.watched.collectAsStateWithLifecycle()
    val heard by model.home.heardAt.collectAsStateWithLifecycle()
    val sync by model.home.sync.collectAsStateWithLifecycle()
    val checking by model.checking.collectAsStateWithLifecycle()
    val context = LocalContext.current
    val at = if (watched != null) heard else sync.tried
    Row(Modifier.fillMaxWidth(), Arrangement.SpaceBetween, Alignment.CenterVertically) {
        Text(if (at > 0) stringResource(R.string.checked_at, DateFormat.getTimeFormat(context).format(Date(at))) else "", Modifier.weight(1f),
            MaterialTheme.colorScheme.onSurfaceVariant, style = MaterialTheme.typography.bodySmall)
        TextButton({ model.checkNow() }, enabled = !checking) { Text(stringResource(if (checking) R.string.checking_now else R.string.check_now)) }
    }
}

@Composable
fun SyncStrip(model: Model) {
    val s by model.home.sync.collectAsStateWithLifecycle()
    val complete by read(model, s.running) { it.catalog.complete }
    val edits by model.editor.state.collectAsStateWithLifecycle()
    val watched by model.home.watched.collectAsStateWithLifecycle()
    when {
        edits != null -> Row(Modifier.fillMaxWidth().padding(start = 16.dp, end = 4.dp), verticalAlignment = Alignment.CenterVertically) {
            Text(stringResource(R.string.saving_changes, edits!!.done, edits!!.total), Modifier.weight(1f), style = MaterialTheme.typography.bodySmall)
            TextButton({ model.editor.stop() }) { Text(stringResource(R.string.stop)) }
        }
        watched != null || s.trouble != null -> Surface(color = MaterialTheme.colorScheme.surfaceContainerHigh, modifier = Modifier.fillMaxWidth()) {
            Column(Modifier.padding(start = 16.dp, top = 8.dp, end = 16.dp)) {
                Text(stringResource((watched ?: s.trouble!!).text), style = MaterialTheme.typography.bodySmall)
                CheckNow(model)
            }
        }
        s.details != null -> Column(Modifier.padding(16.dp, 8.dp)) {
            Text(stringResource(R.string.adding_details, s.details!!), style = MaterialTheme.typography.bodySmall)
            LinearProgressIndicator({ s.details!! / 100f }, Modifier.fillMaxWidth().padding(top = 6.dp))
        }
        s.running && complete == false && s.target > 0 -> Column(Modifier.padding(16.dp, 8.dp)) {
            Text(stringResource(R.string.first_sync, (100 * s.at / s.target).toInt()), style = MaterialTheme.typography.bodySmall)
            LinearProgressIndicator({ s.at.toFloat() / s.target }, Modifier.fillMaxWidth().padding(top = 6.dp))
        }
    }
}

val Trouble.text get() = when (this) {
    Trouble.UNREACHABLE -> R.string.trouble_unreachable
    Trouble.DIFFERENT_DEVICE -> R.string.trouble_different
    Trouble.REJECTED -> R.string.trouble_rejected
    Trouble.NO_ACCESS -> R.string.trouble_access
    Trouble.HALTED -> R.string.trouble_halted
    Trouble.NO_STORAGE -> R.string.trouble_storage
    Trouble.WATCHED -> R.string.watched_silent
    Trouble.WATCHED_STORAGE -> R.string.watched_storage
}
