package app.homephotos.core

import kotlin.math.abs
import kotlin.math.max
import kotlin.test.Test
import kotlin.test.assertContentEquals
import kotlin.test.assertEquals
import kotlin.test.assertTrue

class ToneTest {
    private fun String.colors() = chunked(6) { 0xff000000.toInt() or it.toString().toInt(16) }.toIntArray()
    private fun apart(a: Int, b: Int) = intArrayOf(16, 8, 0).maxOf { abs((a shr it and 255) - (b shr it and 255)) }

    /** tones.txt was made by the shader of Monument Studio (photo_edit.js), without grain: the size and colors, then changes and what came out. */
    @Test
    fun `looks and sliders give the same colors as in Studio`() {
        val lines = javaClass.getResource("/tones.txt")!!.readText().trim().lines().map { it.split(' ') }
        val (width, height) = lines[0].take(2).map { it.toInt() }
        for (l in lines.drop(1)) {
            val n = l.subList(1, 9).map { it.toInt() }
            val pixels = lines[0][2].colors()
            val toner = Toner(Tune(Tint.valueOf(l[0]), n[0], n[1], n[2], n[3], n[4], n[5], n[6], n[7]), width, height, grain = false)
            val top = pixels.copyOf(width * 5)
            toner.rows(pixels, 0, height)
            val right = l[9].colors()
            assertTrue(pixels.indices.maxOf { apart(pixels[it], right[it]) } <= 2, l.take(9).joinToString(" ") + " " + pixels.indices.maxOf { apart(pixels[it], right[it]) })
            toner.rows(top, 0, 5)
            assertContentEquals(pixels.copyOf(width * 5), top)      // by parts it is the same
        }
    }

    @Test
    fun `no change is no change and grain stays small`() {
        val gray = IntArray(100 * 100) { 0x80808080.toInt() }
        assertContentEquals(gray, gray.copyOf().also { Toner(Tune(strength = 40), 100, 100).rows(it, 0, 100) })
        val film = gray.copyOf().also { Toner(Tune(Tint.FILM), 100, 100).rows(it, 0, 100) }
        val calm = gray.copyOf().also { Toner(Tune(Tint.FILM), 100, 100, grain = false).rows(it, 0, 100) }
        val far = film.indices.map { apart(film[it], calm[it]) }
        assertTrue(far.max() in 3..10 && film.distinct().size > 5)
        assertTrue(film.all { it ushr 24 == 0x80 })
    }

    @Test
    fun `cut stays inside a leveled photo`() {
        val flat = Leveled(1.5f, 0f)
        assertEquals(Cut(0f, 0f, 1f, 1 / 1.5f), flat.largest())
        val p = Leveled(1.5f, 10f)
        val (x, y) = p.at(0.2f to 0.9f)
        p.place(x, y).let { (u, v) -> assertEquals(0.2f, u, 1e-5f); assertEquals(0.9f, v, 1e-5f) }
        assertEquals(1f to 0f, flat.place(flat.width / 2, -flat.height / 2))
        val big = p.largest()
        assertTrue(p.holds(big) && big.width < 1 && abs(big.width / big.height - 1.5f) < 1e-3)
        assertTrue(!p.holds(big.copy(width = big.width * 1.02f, height = big.height * 1.02f)))
        assertTrue(!p.holds(p.whole) && p.whole.width > 1)
        val small = Cut(0f, 0f, .3f, .2f)
        assertEquals(Cut(.1f, -.05f, .3f, .2f), flat.move(small, .1f, -.05f))
        flat.move(small, 5f, 0f).let { assertTrue(flat.holds(it) && abs(it.x - .35f) < 1e-3 && it.width == .3f) }
        flat.pull(small, 1, 1, .1f, 0f, null).let { assertEquals(.4f, it.width, 1e-5f); assertEquals(.05f, it.x, 1e-5f); assertEquals(.2f, it.height, 1e-5f) }
        flat.pull(small, -1, -1, .2f, .2f, 1f).let { assertEquals(it.width, it.height, 1e-5f); assertEquals(.15f, it.x + it.width / 2, 1e-5f) }
        flat.pull(small, 1, 1, 9f, 9f, null).let { assertTrue(flat.holds(it)) }
        assertTrue(p.holds(p.keep(flat.largest())))
        assertEquals(small, p.keep(small))
    }

    /** A red square in front of a green background, with a soft edge that is half of each. */
    private val side = 60
    private val mask = IntArray(side * side) { i -> max(abs(i % side - 30), abs(i / side - 30)).let { if (it < 12) 255 else if (it == 12) 128 else 0 } }
    private val photo = IntArray(side * side) { i -> when (mask[i]) { 255 -> 0xffc80000.toInt(); 0 -> 0xff00c800.toInt(); else -> 0xff646400.toInt() } }

    @Test
    fun `background changes and the foreground does not`() {
        val l = layers(Small(photo, side, side), mask, 60)
        val middle = 30 * side + 30
        val edge = 30 * side + 18
        val corner = 3 * side + 3
        assertTrue(mask[edge] == 128)
        fun with(behind: Behind, color: Int = 0) = photo.copyOf().also { compose(it, mask, behind, l.foreground.pixels, l.background.pixels, l.wide!!.pixels, color) }
        for (b in Behind.entries) assertEquals(photo[middle], with(b)[middle])
        assertContentEquals(photo, with(Behind.NOTHING))
        // nothing red got into the blurred background, however close to the square
        assertTrue(l.wide!!.pixels.all { it ushr 24 == 0 || apart(it, 0xff00c800.toInt()) <= 2 })
        assertTrue(apart(with(Behind.BLUR)[corner], photo[corner]) <= 2)
        with(Behind.GRAY).let { assertTrue(it[corner] shr 16 and 255 == it[corner] and 255 && it[edge] != photo[edge]) }
        with(Behind.COLOR, 0xff0000ff.toInt()).let {
            assertEquals(0xff0000ff.toInt(), it[corner])
            assertTrue(apart(it[edge], 0xff640080.toInt()) <= 4, Integer.toHexString(it[edge]))     // half red, half blue and no green left
        }
        with(Behind.CUT).let {
            assertEquals(0, it[corner] ushr 24)
            assertTrue(it[edge] ushr 24 == 128 && apart(it[edge], 0xffc80000.toInt()) <= 4)
        }
    }

    @Test
    fun `sliders are set by the photo like in Studio`() {
        fun auto(color: (Int) -> Triple<Int, Int, Int>) = autoTune(IntArray(256) { color(it).let { (r, g, b) -> (255 shl 24) or (r shl 16) or (g shl 8) or b } }, Tune(Tint.FILM, corners = 7, light = 90))
        val kept = Tune(Tint.FILM, corners = 7)
        assertEquals(kept.copy(light = 45, contrast = 35), auto { Triple(it shr 2, it shr 2, it shr 2) })
        assertEquals(kept.copy(contrast = 35, warmth = -10, saturation = 12), auto { Triple(100 + (it shr 2), 95 + (it shr 2), 90 + (it shr 2)) })
        assertEquals(kept.copy(highlights = -18), auto { Triple(it, it, it) })
        assertEquals(kept, autoTune(IntArray(9), kept))
    }
}
