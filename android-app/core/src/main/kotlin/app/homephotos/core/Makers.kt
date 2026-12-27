package app.homephotos.core

import kotlin.math.abs

/**
 * What took a video. The device knows that for hardly any, so it is told by the name of the file, and for phones, which name videos the same way as
 * photos, by the photos taken around that time. The same rules as video_source.py in Monument Studio.
 */
internal object Makers {
    class Shot(val id: Long, val video: Boolean, val name: String, val camera: String?, val at: Long?)

    private const val NEAR = 5          // how many of the closest photos decide
    private const val AGREE = 4         // and how many of them must be from one phone
    private const val FAR = 30 * 86_400L
    val WHATSAPP = Regex("""\d-WA\d+|whatsapp""", RegexOption.IGNORE_CASE)
    private val OWN = listOf(Regex("(GH|GX|GP)\\d|GOPR", RegexOption.IGNORE_CASE) to "GoPro", Regex("DJI_", RegexOption.IGNORE_CASE) to "DJI")
    private val PHONE = Regex("""(IMG_|VID_|WP_|)20\d{6}_\d\d|(CIMG)\d""", RegexOption.IGNORE_CASE)

    private fun style(name: String): String? = PHONE.matchAt(name, 0)?.run { (groupValues[1] + groupValues[2]).uppercase() }?.let { if (it == "VID_") "IMG_" else it }

    /** The device of every video, empty when it cannot be told. */
    fun of(all: List<Shot>): Map<Long, String> {
        val taken = HashMap<String, MutableList<Pair<Long, String>>>()
        for (s in all) if (!s.video && s.at != null && s.camera != null) style(s.name)?.let { taken.getOrPut(it) { ArrayList() } += s.at to s.camera }
        taken.values.forEach { it.sortBy { p -> p.first } }
        return all.filter { it.video }.associate { it.id to (it.camera ?: guess(it, taken)) }
    }

    private fun guess(video: Shot, taken: Map<String, List<Pair<Long, String>>>): String {
        if (WHATSAPP.containsMatchIn(video.name)) return "WhatsApp"
        OWN.find { it.first.matchesAt(video.name, 0) }?.let { return it.second }
        val rows = taken[style(video.name)] ?: return ""
        val at = video.at ?: return ""
        val i = rows.binarySearchBy(at) { it.first }.let { if (it < 0) -it - 1 else it }
        val near = rows.subList(maxOf(0, i - NEAR), minOf(rows.size, i + NEAR)).sortedBy { abs(it.first - at) }.take(NEAR)
        val (device, n) = near.groupingBy { it.second }.eachCount().maxByOrNull { it.value } ?: return ""
        return if (n >= AGREE && abs(near[0].first - at) <= FAR) device else ""
    }
}
