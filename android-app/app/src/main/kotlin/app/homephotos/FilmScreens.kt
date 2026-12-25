package app.homephotos

import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.horizontalScroll
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.aspectRatio
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.navigationBarsPadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.lazy.grid.GridCells
import androidx.compose.foundation.lazy.grid.GridItemSpan
import androidx.compose.foundation.lazy.grid.LazyGridScope
import androidx.compose.foundation.lazy.grid.LazyVerticalGrid
import androidx.compose.foundation.lazy.grid.items
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.Button
import androidx.compose.material3.FilterChip
import androidx.compose.material3.Icon
import androidx.compose.material3.LinearProgressIndicator
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.DisposableEffect
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Brush
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.lifecycle.Lifecycle
import androidx.lifecycle.compose.LocalLifecycleOwner
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import androidx.lifecycle.repeatOnLifecycle
import app.homephotos.core.DeviceException
import app.homephotos.core.Film
import app.homephotos.core.FilmFailed
import app.homephotos.core.FilmPlan
import app.homephotos.core.FilmSource
import app.homephotos.core.FilmWork
import app.homephotos.core.Films
import app.homephotos.core.Item
import app.homephotos.core.Journal
import app.homephotos.core.Shelf
import app.homephotos.core.Shot
import app.homephotos.core.Stopped
import app.homephotos.core.Studio
import java.io.File
import java.io.IOException
import java.time.LocalDate
import java.time.LocalDateTime
import java.time.ZoneOffset
import java.util.Locale
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.Job
import kotlinx.coroutines.delay
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.flow.update
import kotlinx.coroutines.isActive
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext

/** [films] is null until Studio answers. [mine] is the mark of the last film started or seen in the making here. */
data class Filmed(val films: Films? = null, val mine: String? = null, val trouble: Int? = null, val starting: Boolean = false)

/** A film on its way to the phone; [file] is there once it is whole. */
data class Fetched(val part: Float = 0f, val file: File? = null, val trouble: Int? = null)

/** Highlights are chosen, made and kept by Studio. The phone asks how far it is, so the work goes on without the app too. */
class Filming(private val home: Home, private val scope: CoroutineScope, private val trouble: (DeviceException) -> StudioTrouble) {
    private val _state = MutableStateFlow(Filmed())
    val state = _state.asStateFlow()

    private fun serial() = home.pairing?.who?.serial.orEmpty()

    private suspend fun <T> ask(what: (Studio) -> T): T? = home.studio.value?.let { withContext(Dispatchers.IO) { what(it) } }

    private fun why(e: DeviceException) = if (e is FilmFailed) {
        home.journal.add("Film: ${e.why}")
        filmTrouble(e.why)
    } else trouble(e).text

    /** Runs while the list of films is on the screen. */
    suspend fun watch() {
        while (true) {
            look()
            delay(if (_state.value.films?.work?.finished == false) 2000 else 15_000)
        }
    }

    suspend fun look() {
        try {
            val films = ask { it.films(serial()) } ?: return
            _state.update { s -> s.copy(films = films, mine = films.work?.takeIf { !it.finished }?.job ?: s.mine, trouble = null) }
        } catch (e: DeviceException) {
            // a computer that is off is written down once
            _state.update { it.copy(trouble = it.trouble ?: why(e)) }
        }
    }

    /** Null when there is no plan, [Filmed.trouble] says why. */
    suspend fun plan(from: FilmSource, seconds: Int, clips: Boolean, without: Set<Long>): FilmPlan? = try {
        _state.update { it.copy(trouble = null) }
        ask { it.filmPlan(from, seconds, clips, without, Locale.getDefault().language, serial()) }
    } catch (e: DeviceException) {
        _state.update { it.copy(trouble = why(e)) }
        null
    }

    fun start(shots: List<Shot>, title: String, subtitle: String, texts: Boolean, music: Boolean, started: () -> Unit) {
        if (_state.value.starting) return
        _state.update { it.copy(starting = true, trouble = null) }
        scope.launch {
            try {
                val job = ask { it.filmStart(shots.map { s -> s.id }, title, subtitle, texts, music, Locale.getDefault().language, serial()) }
                _state.update { it.copy(mine = job) }
                look()
                started()
            } catch (e: DeviceException) {
                _state.update { it.copy(trouble = why(e)) }
            } finally {
                _state.update { it.copy(starting = false) }
            }
        }
    }

    fun stop(job: String) = scope.launch {
        try {
            ask { it.filmStop(job) }
            look()
        } catch (e: DeviceException) {
            _state.update { it.copy(trouble = why(e)) }
        }
    }

    // ---- a film in the phone ----
    private val _fetched = MutableStateFlow(Fetched())
    val fetched = _fetched.asStateFlow()
    private var fetching: Job? = null

    /** The film is kept until another one is opened. What was downloaded before a break is not downloaded again. */
    fun fetch(film: Film) {
        val before = fetching
        before?.cancel()
        _fetched.value = Fetched()
        fetching = scope.launch(Dispatchers.IO) {
            before?.join()      // two downloads must not write to one file
            val all = home.context.cacheDir.resolve("films")
            val dir = all.resolve(film.key)
            all.listFiles()?.forEach { if (it != dir) it.deleteRecursively() }
            dir.mkdirs()
            val part = dir.resolve("part")
            val whole = dir.resolve(film.name.replace(Regex("""[\\/:*?"<>|\p{Cntrl}]"""), "_").trim().take(80).ifEmpty { "film" } + ".mp4")
            try {
                if (!whole.exists()) {
                    if (dir.usableSpace < film.size - part.length() + SPARE) throw FilmFailed("full")
                    val studio = home.studio.value ?: return@launch
                    var shown = 0f
                    studio.film(film, part, { !isActive }) {
                        if (it - shown > 0.005f) {
                            shown = it
                            _fetched.value = Fetched(it)
                        }
                    }
                    if (!part.renameTo(whole)) throw IOException("Cannot rename")
                }
                _fetched.value = Fetched(1f, whole)
            } catch (_: Stopped) {
                // the user left
            } catch (e: DeviceException) {
                if (isActive) _fetched.value = Fetched(trouble = why(e))
            } catch (e: IOException) {
                home.journal.add("Film: ${Journal.brief(e)}")
                _fetched.value = Fetched(trouble = R.string.film_download_failed)
            }
        }
    }

    fun leave() {
        fetching?.cancel()
    }

    private companion object {
        const val SPARE = 50_000_000L
    }
}

private fun filmTrouble(why: String?) = when (why) {
    "no_ffmpeg" -> R.string.film_no_ffmpeg
    "catalog" -> R.string.film_catalog
    "few" -> R.string.film_few
    "busy" -> R.string.film_busy
    "space" -> R.string.film_space
    "folder" -> R.string.film_folder
    "silent" -> R.string.film_silent
    "gone" -> R.string.film_gone
    "full" -> R.string.film_full
    "old" -> R.string.film_old
    else -> R.string.film_failed
}

private fun day(item: Item) = item.shot?.let { LocalDate.ofEpochDay(Math.floorDiv(it, 86_400L)) }

/** From when to when the photos are; empty when no day is known. */
@Composable
fun span(items: List<Item>): String {
    val days = remember(items) { items.mapNotNull(::day).run { if (isEmpty()) null else min() to max() } }
    return days?.let { range(it.first, it.second) }.orEmpty()
}

/** Offers highlights of what is on the screen, when there is a Studio to make them. */
@Composable
fun FilmAction(model: Model, shelf: Shelf, title: String, items: List<Item>) {
    val studio by model.home.studio.collectAsStateWithLifecycle()
    if (studio == null || items.size < 2 || !(shelf is Shelf.OfTrip || shelf is Shelf.InAlbum || shelf is Shelf.OfPerson || shelf == Shelf.Favorites)) return
    val dates = span(items)
    Action(R.drawable.ic_film, R.string.film_make) { model.pages += Page.Filming(FilmSource(items.map { it.id }), title, dates) }
}

private val WHOLE: (androidx.compose.foundation.lazy.grid.LazyGridItemSpanScope.() -> GridItemSpan) = { GridItemSpan(maxLineSpan) }

private fun LazyGridScope.wide(key: String, content: @Composable () -> Unit) = item(key, WHOLE) { content() }

@Composable
private fun Section(text: Int) = Text(stringResource(text), Modifier.padding(top = 4.dp), fontWeight = FontWeight.SemiBold, style = MaterialTheme.typography.titleMedium)

/** Films that Studio has or is just making, and years to make more from. */
@Composable
fun FilmsScreen(model: Model) = Column {
    val s by model.filming.state.collectAsStateWithLifecycle()
    val owner = LocalLifecycleOwner.current
    LaunchedEffect(Unit) { owner.repeatOnLifecycle(Lifecycle.State.STARTED) { model.filming.watch() } }
    val years by read(model) { l ->
        l.library.items(Shelf.Library).filter { it.mine && it.shot != null }.groupBy { LocalDateTime.ofEpochSecond(it.shot!!, 0, ZoneOffset.UTC).year }
            .filterValues { it.size >= 20 }.toSortedMap(reverseOrder()).map { (year, items) ->
                Triple(year, items.size.toLong(), items.filter { !it.video }.run { find { it.favorite } ?: firstOrNull() })
            }
    }
    val context = LocalContext.current
    val dim = MaterialTheme.colorScheme.onSurfaceVariant
    Header(stringResource(R.string.films), model::back)
    LazyVerticalGrid(GridCells.Adaptive(110.dp), contentPadding = PaddingValues(16.dp, 8.dp, 16.dp, 24.dp), horizontalArrangement = Arrangement.spacedBy(12.dp),
        verticalArrangement = Arrangement.spacedBy(12.dp)) {
        val films = s.films
        s.trouble?.let { wide("trouble") { Text(stringResource(it), color = MaterialTheme.colorScheme.error) } }
        if (films == null && s.trouble == null) wide("asking") { LinearProgressIndicator(Modifier.fillMaxWidth()) }
        if (films?.ready == false) wide("ffmpeg") { Text(stringResource(R.string.film_no_ffmpeg), color = MaterialTheme.colorScheme.error) }
        films?.work?.takeIf { it.job == s.mine }?.let { w -> wide("work") { Work(w) { model.filming.stop(w.job) } } }
        if (!films?.films.isNullOrEmpty()) {
            wide("done") { Section(R.string.films_done) }
            films.films.forEach { f -> wide(f.key) { FilmRow(model, f) { model.pages += Page.Watching(f) } } }
        }
        wide("year") {
            Column(verticalArrangement = Arrangement.spacedBy(4.dp)) {
                Section(R.string.film_years)
                Text(stringResource(R.string.film_years_text), color = dim, style = MaterialTheme.typography.bodySmall)
            }
        }
        items(years.orEmpty(), key = { it.first }) { (year, count, cover) ->
            Tile("$year", count, RoundedCornerShape(16.dp), { model.pages += Page.Filming(FilmSource(year = year), "$year", "") }) { l ->
                cover?.let { thumbnail(context, l.device, it) }
            }
        }
    }
}

@Composable
private fun Work(w: FilmWork, onStop: () -> Unit) = Column(Modifier.fillMaxWidth().clip(RoundedCornerShape(16.dp)).background(MaterialTheme.colorScheme.surfaceContainer)
    .padding(16.dp), Arrangement.spacedBy(8.dp)) {
    if (w.finished) Text(stringResource(if (w.error != null) filmTrouble(w.error) else if (w.cancelled) R.string.film_stopped else R.string.film_finished),
        color = if (w.error != null) MaterialTheme.colorScheme.error else MaterialTheme.colorScheme.primary)
    else {
        Row(verticalAlignment = Alignment.CenterVertically) {
            Text(when (w.phase) {
                "load" -> stringResource(R.string.film_load, w.done, w.total)
                "render" -> stringResource(R.string.film_render, w.done, w.total)
                else -> stringResource(R.string.repair_finish)
            }, Modifier.weight(1f))
            TextButton(onStop, enabled = !w.cancelled) { Text(stringResource(R.string.stop)) }
        }
        LinearProgressIndicator({ w.part }, Modifier.fillMaxWidth())
        Text(stringResource(R.string.film_alone), color = MaterialTheme.colorScheme.onSurfaceVariant, style = MaterialTheme.typography.bodySmall)
    }
    if (w.skipped > 0) Text(stringResource(R.string.film_skipped, w.skipped), color = MaterialTheme.colorScheme.onSurfaceVariant, style = MaterialTheme.typography.bodySmall)
}

@Composable
private fun FilmRow(model: Model, film: Film, onClick: () -> Unit) = Row(Modifier.fillMaxWidth().clip(RoundedCornerShape(16.dp))
    .background(MaterialTheme.colorScheme.surfaceContainer).clickable(onClick = onClick).padding(10.dp), Arrangement.spacedBy(14.dp), Alignment.CenterVertically) {
    val context = LocalContext.current
    val device = model.home.link.collectAsStateWithLifecycle().value?.device
    val cover by read(model, film.cover) { it.catalog.item(film.cover) }
    Box(Modifier.width(112.dp).aspectRatio(16f / 9).clip(RoundedCornerShape(10.dp)).background(MaterialTheme.colorScheme.surfaceContainerHigh), Alignment.Center) {
        val item = cover
        if (item != null && device != null) Picture(remember(item.id, item.version, device) { thumbnail(context, device, item) }, null, Modifier.fillMaxSize(), ContentScale.Crop)
        Icon(painterResource(R.drawable.ic_play), null, Modifier.size(32.dp).background(Color(0x99000000), CircleShape).padding(6.dp), Color.White)
    }
    Column(Modifier.weight(1f)) {
        Text(film.name, style = MaterialTheme.typography.titleSmall, maxLines = 2, overflow = TextOverflow.Ellipsis)
        Text(duration(film.seconds), color = MaterialTheme.colorScheme.onSurfaceVariant, style = MaterialTheme.typography.bodySmall)
    }
}

private val LENGTHS = listOf(30, 60, 120, 180, 300, 600)
private val SHADE = Brush.verticalGradient(0.5f to Color.Transparent, 1f to Color(0xCC000000))

/** What the film will be made of. A photo that is tapped is replaced by another one. */
@Composable
fun FilmScreen(model: Model, page: Page.Filming) = Column(Modifier.fillMaxSize()) {
    val s by model.filming.state.collectAsStateWithLifecycle()
    var title by rememberSaveable { mutableStateOf(page.title) }
    var subtitle by rememberSaveable { mutableStateOf(page.subtitle) }
    var seconds by rememberSaveable { mutableIntStateOf(120) }
    var clips by rememberSaveable { mutableStateOf(true) }
    var texts by rememberSaveable { mutableStateOf(true) }
    var music by rememberSaveable { mutableStateOf(true) }
    var without by rememberSaveable { mutableStateOf(emptyList<Long>()) }
    var attempt by remember { mutableIntStateOf(0) }
    var plan by remember { mutableStateOf<FilmPlan?>(null) }
    var choosing by remember { mutableStateOf(true) }
    LaunchedEffect(attempt) { if (s.films == null) model.filming.look() }
    LaunchedEffect(seconds, clips, without, attempt) {
        choosing = true
        plan = model.filming.plan(page.from, seconds, clips, without.toSet())
        choosing = false
    }
    val shown = plan
    val items by read(model, shown) { l -> shown?.shots.orEmpty().mapNotNull { p -> l.catalog.item(p.id)?.let { p.id to it } }.toMap() }
    val dim = MaterialTheme.colorScheme.onSurfaceVariant
    val song = s.films?.song

    Header(stringResource(R.string.film), model::back)
    LazyVerticalGrid(GridCells.Adaptive(92.dp), Modifier.weight(1f), contentPadding = PaddingValues(16.dp, 4.dp), horizontalArrangement = Arrangement.spacedBy(6.dp),
        verticalArrangement = Arrangement.spacedBy(6.dp)) {
        wide("form") {
            Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
                OutlinedTextField(title, { title = it.take(80) }, Modifier.fillMaxWidth(), label = { Text(stringResource(R.string.film_title)) }, singleLine = true)
                OutlinedTextField(subtitle, { subtitle = it.take(80) }, Modifier.fillMaxWidth(), label = { Text(stringResource(R.string.film_subtitle)) }, singleLine = true)
                Row(Modifier.horizontalScroll(rememberScrollState()), Arrangement.spacedBy(8.dp)) {
                    LENGTHS.forEach { n ->
                        FilterChip(n == seconds, { seconds = n }, { Text(if (n < 60) stringResource(R.string.film_seconds, n) else stringResource(R.string.film_minutes, n / 60)) })
                    }
                }
                Choice(R.string.film_clips, clips) { clips = it }
                Choice(R.string.film_texts, texts) { texts = it }
                if (song != null) {
                    Choice(R.string.film_music, music) { music = it }
                    Text(song, color = dim, style = MaterialTheme.typography.bodySmall, maxLines = 1, overflow = TextOverflow.Ellipsis)
                } else if (s.films != null) Text(stringResource(R.string.film_no_song), color = dim, style = MaterialTheme.typography.bodySmall)
                Row(verticalAlignment = Alignment.CenterVertically) {
                    Text(when {
                        choosing -> stringResource(R.string.film_choosing)
                        shown == null -> ""
                        shown.shots.size < 2 -> stringResource(R.string.film_few)
                        else -> stringResource(R.string.film_chosen, shown.shots.size, shown.of, duration(shown.seconds.toLong()))
                    }, Modifier.weight(1f), dim, style = MaterialTheme.typography.bodyMedium)
                    if (without.isNotEmpty()) TextButton({ without = emptyList() }) { Text(stringResource(R.string.film_return)) }
                }
            }
        }
        items(shown?.shots.orEmpty(), key = { it.id }) { p -> ShotTile(model, p, items?.get(p.id), texts) { if (!choosing) without = without + p.id } }
    }
    Column(Modifier.padding(16.dp, 8.dp).navigationBarsPadding(), Arrangement.spacedBy(6.dp)) {
        s.trouble?.let { Text(stringResource(it), color = MaterialTheme.colorScheme.error) }
        if (s.films?.ready == false) Text(stringResource(R.string.film_no_ffmpeg), color = MaterialTheme.colorScheme.error)
        if (shown == null && !choosing) OutlinedButton({ attempt++ }, Modifier.fillMaxWidth()) { Text(stringResource(R.string.try_again)) }
        else Button({
            model.filming.start(shown!!.shots, title.trim(), subtitle.trim(), texts, music && song != null) {
                // unless the user went somewhere else in the meantime
                if (model.pages.lastOrNull() == page) {
                    model.back()
                    if (model.pages.lastOrNull() != Page.Films) model.pages += Page.Films
                }
            }
        }, Modifier.fillMaxWidth(), enabled = !choosing && !s.starting && s.films?.ready == true && (shown?.shots?.size ?: 0) >= 2) {
            Text(stringResource(R.string.film_start))
        }
    }
}

@Composable
private fun ShotTile(model: Model, shot: Shot, item: Item?, texts: Boolean, onClick: () -> Unit) {
    val context = LocalContext.current
    val device = model.home.link.collectAsStateWithLifecycle().value?.device
    val about = stringResource(R.string.film_replace)
    Box(Modifier.aspectRatio(4f / 3).clip(RoundedCornerShape(8.dp)).background(MaterialTheme.colorScheme.surfaceContainerHigh)
        .semantics { contentDescription = about }.clickable(onClick = onClick)) {
        if (item != null && device != null) Picture(remember(item.id, item.version, device) { thumbnail(context, device, item) }, null, Modifier.fillMaxSize(), ContentScale.Crop)
        if (shot.video) Icon(painterResource(R.drawable.ic_play), null, Modifier.align(Alignment.TopEnd).padding(4.dp).size(18.dp)
            .background(Color(0x99000000), CircleShape).padding(3.dp), Color.White)
        if (texts && shot.text.isNotEmpty()) {
            Box(Modifier.fillMaxSize().background(SHADE))
            Text(shot.text, Modifier.align(Alignment.BottomStart).padding(6.dp, 3.dp), Color.White, style = MaterialTheme.typography.labelSmall, maxLines = 1,
                overflow = TextOverflow.Ellipsis)
        }
    }
}

/** Plays a film from Studio. It is downloaded first, so it can be saved or sent without asking the computer again. */
@Composable
fun WatchScreen(model: Model, film: Film) = Column(Modifier.fillMaxSize().background(Color.Black)) {
    val context = LocalContext.current
    val s by model.filming.fetched.collectAsStateWithLifecycle()
    val saving by model.drawing.collectAsStateWithLifecycle()
    DisposableEffect(film.key) {
        model.filming.fetch(film)
        onDispose { model.filming.leave() }
    }
    val file = s.file
    Header(film.name, model::back)
    Box(Modifier.fillMaxWidth().weight(1f), Alignment.Center) {
        when {
            file != null -> Player(file.path, null, Modifier.fillMaxSize())
            s.trouble != null -> Column(Modifier.padding(24.dp), Arrangement.spacedBy(12.dp), Alignment.CenterHorizontally) {
                Text(stringResource(s.trouble!!), color = MaterialTheme.colorScheme.error)
                OutlinedButton({ model.filming.fetch(film) }) { Text(stringResource(R.string.try_again)) }
            }
            else -> Column(Modifier.padding(32.dp), Arrangement.spacedBy(10.dp)) {
                Text(stringResource(R.string.film_downloading, (100 * s.part).toInt()), color = Color.White)
                LinearProgressIndicator({ s.part }, Modifier.fillMaxWidth())
            }
        }
    }
    if (file != null) Row(Modifier.fillMaxWidth().padding(16.dp, 10.dp).navigationBarsPadding(), Arrangement.spacedBy(12.dp)) {
        Button({ model.saveFilm(file) }, Modifier.weight(1f), enabled = !saving) { Text(stringResource(R.string.film_save)) }
        OutlinedButton({ model.shareFilm(file) { context.startActivity(it) } }, Modifier.weight(1f)) { Text(stringResource(R.string.share)) }
    }
}
