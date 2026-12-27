package app.homephotos

import android.app.Application
import android.graphics.Bitmap
import android.graphics.Canvas
import android.graphics.Paint
import android.graphics.Rect
import androidx.compose.foundation.Image
import androidx.compose.foundation.horizontalScroll
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.navigationBarsPadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.rememberScrollState
import androidx.compose.material3.Button
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.FilterChip
import androidx.compose.material3.LinearProgressIndicator
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.asImageBitmap
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.unit.dp
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import app.homephotos.core.Collage
import app.homephotos.core.Device
import app.homephotos.core.Gif
import app.homephotos.core.Item
import app.homephotos.core.Journal
import java.io.IOException
import java.io.OutputStream
import kotlin.math.roundToInt
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.delay
import kotlinx.coroutines.withContext

const val MOST_FRAMES = 30
private const val LONGER_SIDE = 640

private enum class Speed(val title: Int, val ms: Int) {
    SLOW(R.string.gif_slow, 1000), NORMAL(R.string.gif_normal, 500), FAST(R.string.gif_fast, 200)
}

/** One picture of the animation, cut so that the faces stay in it. */
private suspend fun frame(context: Application, device: Device?, photo: Item, ratio: Float, middle: Pair<Float, Float>): Bitmap {
    val width = if (ratio >= 1) LONGER_SIDE else (LONGER_SIDE * ratio).roundToInt()
    val height = if (ratio >= 1) (LONGER_SIDE / ratio).roundToInt() else LONGER_SIDE
    val picture = picture(context, device, photo, width, height)
    val out = Bitmap.createBitmap(width, height, Bitmap.Config.ARGB_8888)
    val part = picture.part(Collage.crop(picture.width.toFloat() / picture.height, ratio, middle.first, middle.second))
    Canvas(out).drawBitmap(picture, part, Rect(0, 0, width, height), Paint(Paint.FILTER_BITMAP_FLAG))
    return out
}

fun OutputStream.gif(frames: List<Bitmap>, ms: Int) = buffered().let { out ->
    val width = frames[0].width
    val height = frames[0].height
    val gif = Gif(out, width, height)
    val pixels = IntArray(width * height)
    frames.forEach { f ->
        f.getPixels(pixels, 0, width, 0, 0, width, height)
        gif.add(pixels, ms)
    }
    gif.end()
}

@Composable
fun GifScreen(model: Model, page: Page.Moving) = Column(Modifier.fillMaxSize()) {
    val context = LocalContext.current
    val link = model.home.link.collectAsStateWithLifecycle().value
    val photos = remember(page) { page.items.sortedBy { it.shot ?: Long.MAX_VALUE } }
    var sheet by rememberSaveable { mutableStateOf<Sheet?>(null) }
    var speed by rememberSaveable { mutableStateOf(Speed.NORMAL) }
    var back by rememberSaveable { mutableStateOf(false) }
    var attempt by rememberSaveable { mutableIntStateOf(0) }
    var frames by remember { mutableStateOf(emptyList<Bitmap>()) }
    var failed by remember { mutableStateOf(false) }
    var at by remember { mutableIntStateOf(0) }
    val working by model.drawing.collectAsStateWithLifecycle()
    val ratio = sheet?.ratio ?: photos[0].ratio.coerceIn(9f / 16, 16f / 9)

    LaunchedEffect(photos, ratio, attempt) {
        frames = emptyList()
        failed = false
        try {
            for (photo in photos) frames += withContext(Dispatchers.Default) {
                frame(context.applicationContext as Application, link?.device, photo, ratio, link?.faces?.middle(photo.id) ?: MIDDLE)
            }
        } catch (e: IOException) {
            model.home.journal.add("Getting photos for an animation failed, ${Journal.brief(e)}")
            failed = true
        }
    }
    val whole = frames.size == photos.size
    val played = if (back && whole) frames + frames.subList(1, frames.lastIndex).asReversed() else frames
    LaunchedEffect(speed, played.size) {
        while (whole) {
            delay(speed.ms.toLong())
            at++
        }
    }

    Header(stringResource(R.string.gif), model::back)
    Box(Modifier.fillMaxWidth().weight(1f).padding(16.dp), Alignment.Center) {
        // until all photos are here, the last one that came is shown
        (if (whole) played[at % played.size] else frames.lastOrNull())?.let {
            Image(it.asImageBitmap(), stringResource(R.string.gif), Modifier.fillMaxSize())
        }
        if (failed) Column(horizontalAlignment = Alignment.CenterHorizontally) {
            Text(stringResource(R.string.gif_failed), color = MaterialTheme.colorScheme.error)
            OutlinedButton({ link?.device?.wake(); attempt++ }) { Text(stringResource(R.string.try_again)) }
        }
    }
    if (!whole && !failed) Column(Modifier.padding(16.dp, 0.dp)) {
        Text(stringResource(R.string.gif_getting, frames.size, photos.size), style = MaterialTheme.typography.bodySmall)
        LinearProgressIndicator({ frames.size.toFloat() / photos.size }, Modifier.fillMaxWidth().padding(top = 6.dp))
    }
    Row(Modifier.horizontalScroll(rememberScrollState()).padding(horizontal = 16.dp), Arrangement.spacedBy(8.dp)) {
        FilterChip(sheet == null, { sheet = null }, { Text(stringResource(R.string.gif_as_photo)) })
        Sheet.entries.forEach { s -> FilterChip(s == sheet, { sheet = s }, { Text(stringResource(s.title)) }) }
    }
    Row(Modifier.horizontalScroll(rememberScrollState()).padding(horizontal = 16.dp), Arrangement.spacedBy(8.dp)) {
        Speed.entries.forEach { s -> FilterChip(s == speed, { speed = s }, { Text(stringResource(s.title)) }) }
        if (photos.size > 2) FilterChip(back, { back = !back }, { Text(stringResource(R.string.gif_back)) })
    }
    Row(Modifier.fillMaxWidth().padding(16.dp, 8.dp).navigationBarsPadding(), Arrangement.spacedBy(8.dp), Alignment.CenterVertically) {
        val ready = whole && !working
        OutlinedButton({ model.shareGif(played, speed.ms) { context.startActivity(it) } }, Modifier.weight(1f), enabled = ready) { Text(stringResource(R.string.share)) }
        Button({ model.saveGif(played, speed.ms) }, Modifier.weight(1f), enabled = ready) { Text(stringResource(R.string.collage_save)) }
        if (working) CircularProgressIndicator(Modifier.size(28.dp))
    }
}
