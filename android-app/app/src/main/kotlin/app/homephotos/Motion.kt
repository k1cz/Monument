package app.homephotos

import android.content.Context
import android.media.ExifInterface
import android.media.MediaMetadataRetriever
import android.view.TextureView
import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.BoxWithConstraints
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.requiredSize
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.material3.FilledTonalButton
import androidx.compose.material3.Icon
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.DisposableEffect
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableFloatStateOf
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.rotate
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.res.pluralStringResource
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.min
import androidx.compose.ui.viewinterop.AndroidView
import androidx.core.net.toUri
import androidx.lifecycle.compose.LifecycleStartEffect
import androidx.media3.common.MediaItem
import androidx.media3.common.PlaybackException
import androidx.media3.common.Player
import androidx.media3.common.VideoSize
import androidx.media3.exoplayer.ExoPlayer
import app.homephotos.core.Clip
import app.homephotos.core.DeviceException
import app.homephotos.core.Item
import app.homephotos.core.LocalFile
import app.homephotos.core.Stopped
import app.homephotos.core.clip
import app.homephotos.core.copy
import java.io.ByteArrayInputStream
import java.io.File
import java.io.IOException
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.delay
import kotlinx.coroutines.isActive
import kotlinx.coroutines.withContext

/** The video of a motion photo. To lie like the photo it has to be [turned] by so many degrees clockwise. */
class MotionClip(val file: File, val turned: Int)

/** What the opened photo does. Another photo starts anew. */
class MotionState {
    var clip by mutableStateOf<MotionClip?>(null)
    var loading by mutableStateOf(false)
}

/** So many videos stay in the phone for the next time. */
private const val KEPT = 20
fun motionFolder(context: Context): File = context.cacheDir.resolve("motion")

/** Blocks. Null when the photo has no video after all. */
private fun motionClip(context: Context, link: Link?, item: Item, stop: () -> Boolean): MotionClip? {
    val folder = motionFolder(context).apply { mkdirs() }
    val file = folder.resolve("${item.id}.${item.version}.mp4")
    if (!file.exists()) {
        val part = folder.resolve("${file.name}.part")
        try {
            val local = item.local?.file
            if (local != null) local.copy(local.clip() ?: return null, part) else (link ?: return null).motions.run { load(item.id, clip(item.id) ?: return null, part, stop) }
            if (!part.renameTo(file)) throw IOException("No room for the video")
        } finally {
            part.delete()
        }
        folder.listFiles().orEmpty().sortedByDescending { it.lastModified() }.drop(KEPT).forEach { it.delete() }
    }
    return MotionClip(file, if (item.local != null) 0 else link?.turned(item, file) ?: 0)
}

private fun LocalFile.copy(clip: Clip, to: File) = to.outputStream().use { copy(clip, it) }

/** A photo is turned without its video, on the device or by rewriting its description. */
private fun Link.turned(item: Item, video: File): Int {
    motions.turn(item.id)?.let { return it }
    val about = MediaMetadataRetriever()
    val (width, height, lies) = try {
        about.setDataSource(video.path)
        listOf(MediaMetadataRetriever.METADATA_KEY_VIDEO_WIDTH, MediaMetadataRetriever.METADATA_KEY_VIDEO_HEIGHT, MediaMetadataRetriever.METADATA_KEY_VIDEO_ROTATION)
            .map { about.extractMetadata(it)?.toIntOrNull() ?: 0 }
    } catch (_: RuntimeException) {
        return 0        // the player will say what is wrong with it
    } finally {
        about.release()
    }
    val wide = if (lies % 180 == 0) width > height else height > width
    // the same shape means that both lie the same way
    if (width == height || item.ratio == 1f || wide == item.ratio > 1) return 0
    val held = if (item.name.substringAfterLast('.').lowercase() in listOf("jpg", "jpeg")) try {
        when (ExifInterface(ByteArrayInputStream(motions.head(item.id))).getAttributeInt(ExifInterface.TAG_ORIENTATION, ExifInterface.ORIENTATION_NORMAL)) {
            ExifInterface.ORIENTATION_ROTATE_90, ExifInterface.ORIENTATION_TRANSPOSE -> 90
            ExifInterface.ORIENTATION_ROTATE_180, ExifInterface.ORIENTATION_FLIP_VERTICAL -> 180
            ExifInterface.ORIENTATION_ROTATE_270, ExifInterface.ORIENTATION_TRANSVERSE -> 270
            else -> 0
        }
    } catch (_: IOException) {
        lies
    } else lies
    return Math.floorMod(held - lies, 360).let { if (it % 180 == 0) 90 else it }
}

/** Is this a motion photo? One on the device is asked about only when the user stays at it, and only once. */
@Composable
fun moves(model: Model, item: Item): Boolean {
    var here by remember(item.id) { mutableStateOf(item.moving) }
    LaunchedEffect(item.id, item.moving) {
        if (item.moving) here = true
        if (here || item.video) return@LaunchedEffect
        val local = item.local
        val link = model.home.link.value
        if (local == null) {
            if (link == null) return@LaunchedEffect
            if (!withContext(Dispatchers.IO) { link.motions.unknown(item.id) }) return@LaunchedEffect
            delay(700)
            if (model.home.isBusy) return@LaunchedEffect
        }
        here = withContext(Dispatchers.IO) {
            try {
                if (local != null) local.file.clip() != null else link!!.motions.check(item.id).also { if (it) model.home.changed() }
            } catch (_: IOException) {
                false       // asked again the next time
            }
        }
    }
    return here
}

@Composable
fun MotionButton(model: Model, item: Item, state: MotionState) {
    val context = LocalContext.current
    if (state.loading) LaunchedEffect(item.id) {
        try {
            state.clip = withContext(Dispatchers.IO) { motionClip(context, model.home.link.value, item) { !isActive } }
            if (state.clip == null) model.say(R.string.motion_failed)
        } catch (_: IOException) {
            model.say(R.string.motion_failed)
        } catch (_: Stopped) {
            // another photo is on the screen
        } finally {
            state.loading = false
        }
    }
    FilledTonalButton({ if (state.clip != null) state.clip = null else state.loading = !state.loading }) {
        Icon(painterResource(if (state.clip != null) R.drawable.ic_close else R.drawable.ic_motion), null, Modifier.padding(end = 8.dp).size(18.dp))
        Text(stringResource(if (state.clip != null) R.string.motion_stop else if (state.loading) R.string.motion_loading else R.string.motion_play))
    }
}

/** Plays the video once over the photo, in the same place. */
@Composable
fun MotionPlayer(clip: MotionClip, onEnd: (failed: Boolean) -> Unit) {
    val context = LocalContext.current
    var ratio by remember(clip) { mutableFloatStateOf(0f) }
    var shown by remember(clip) { mutableStateOf(false) }
    val player = remember(clip) {
        ExoPlayer.Builder(context).build().apply {
            setMediaItem(MediaItem.fromUri(clip.file.toUri()))
            playWhenReady = true
            prepare()
        }
    }
    DisposableEffect(player) {
        player.addListener(object : Player.Listener {
            override fun onVideoSizeChanged(size: VideoSize) {
                if (size.width > 0 && size.height > 0) ratio = size.width * size.pixelWidthHeightRatio / size.height
            }

            override fun onRenderedFirstFrame() {
                shown = true
            }

            override fun onPlaybackStateChanged(state: Int) {
                if (state == Player.STATE_ENDED) onEnd(false)
            }

            override fun onPlayerError(e: PlaybackException) = onEnd(true)
        })
        onDispose { player.release() }
    }
    LifecycleStartEffect(player) { onStopOrDispose { player.pause() } }
    // the photo is seen until there is something to cover it with
    BoxWithConstraints(Modifier.fillMaxSize().then(if (shown) Modifier.background(Color.Black) else Modifier), Alignment.Center) {
        val side = clip.turned % 180 != 0
        val across = if (ratio == 0f) 1f else if (side) 1 / ratio else ratio
        val width = min(maxWidth, maxHeight * across)
        val height = width / across
        AndroidView({ TextureView(it).also(player::setVideoTextureView) }, (if (side) Modifier.requiredSize(height, width) else Modifier.requiredSize(width, height)).rotate(clip.turned.toFloat()))
    }
}

/** On a small picture of a motion photo. */
@Composable
fun MotionMark(modifier: Modifier) = Icon(painterResource(R.drawable.ic_motion), null, modifier.background(Color(0x88000000), CircleShape).padding(2.dp), Color.White)

/** Before [photos] go to the trash: are some of them motion photos, when those that stay are not known to be? */
@Composable
fun MotionCheck(model: Model, photos: List<Item>, onKeep: (Set<Long>) -> Unit) {
    var left by remember { mutableIntStateOf(0) }
    var silent by remember { mutableStateOf(false) }
    LaunchedEffect(Unit) {
        val link = model.home.link.value ?: return@LaunchedEffect
        try {
            withContext(Dispatchers.IO) {
                val todo = photos.filter { link.motions.unknown(it.id) }
                todo.forEachIndexed { n, i ->
                    left = todo.size - n
                    if (link.motions.check(i.id)) model.home.changed()
                    delay(300)
                }
            }
            left = 0
        } catch (_: DeviceException) {
            silent = true
        }
    }
    val lost = photos.filter { it.moving }
    Column(verticalArrangement = Arrangement.spacedBy(6.dp)) {
        if (lost.isNotEmpty()) {
            Text(pluralStringResource(R.plurals.motion_lost, lost.size, lost.size), color = MaterialTheme.colorScheme.error)
            TextButton({ onKeep(lost.map { it.id }.toSet()) }) { Text(stringResource(R.string.motion_keep)) }
        }
        if (silent) Text(stringResource(R.string.motion_unknown))
        else if (left > 0) Text(stringResource(R.string.motion_checking, left), color = MaterialTheme.colorScheme.onSurfaceVariant)
    }
}
