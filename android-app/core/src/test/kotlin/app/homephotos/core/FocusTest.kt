package app.homephotos.core

import java.nio.ByteBuffer
import java.nio.ByteOrder
import kotlin.math.abs
import kotlin.test.Test
import kotlin.test.assertContentEquals
import kotlin.test.assertEquals
import kotlin.test.assertNotNull
import kotlin.test.assertNull
import kotlin.test.assertTrue

private fun little(vararg n: Int) = ByteBuffer.allocate(4 * n.size).order(ByteOrder.LITTLE_ENDIAN).apply { n.forEach(::putInt) }.array()

/** Only the parts of a JPEG that are looked at. */
private fun jpeg(w: Int, h: Int, held: Int = 1, more: Int = 0): ByteArray {
    fun part(kind: Int, body: ByteArray) = byteArrayOf(-1, kind.toByte(), (body.size + 2 shr 8).toByte(), (body.size + 2).toByte()) + body
    val exif = "Exif\u0000\u0000MM\u0000*".toByteArray() + byteArrayOf(0, 0, 0, 8, 0, 1, 1, 0x12, 0, 3, 0, 0, 0, 1, 0, held.toByte(), 0, 0, 0, 0, 0, 0)
    return byteArrayOf(-1, -40) + part(0xe1, exif) + part(0xc0, byteArrayOf(8, (h shr 8).toByte(), h.toByte(), (w shr 8).toByte(), w.toByte(), 1, 1, 17, 0)) + ByteArray(more) { 5 } + byteArrayOf(-1, -39)
}

internal class Portrayed(val raw: ByteArray, val plain: ByteArray, val depth: ByteArray)

internal fun portrait(w: Int = 64, h: Int = 36, held: Int = 1, mw: Int = 64, mh: Int = 36, plain: ByteArray = jpeg(w, h, held, 200)): Portrayed {
    val depth = ByteArray(mw * mh) { (200 - 2 * (it / mw) + it % mw / 16).toByte() }
    val items = listOf(Triple(0x0ab1, "DualShot_DepthMap_1", depth), Triple(1, "DualShot_2", jpeg(w, h)), Triple(1, "DualShot_1", plain), Triple(0x0a01, "Image_UTC_Data", byteArrayOf(49)))
    val blocks = items.map { (kind, name, data) -> little(kind shl 16, name.length) + name.toByteArray() + data }
    var left = blocks.sumOf { it.size }
    var list = "SEFH".toByteArray() + little(107, items.size)
    blocks.forEachIndexed { n, b -> list += little(items[n].first shl 16, left, b.size); left -= b.size }
    return Portrayed(jpeg(w, h, held) + blocks.reduce { a, b -> a + b } + list + little(list.size) + "SEFT".toByteArray(), plain, depth)
}

private fun find(raw: ByteArray) = findDeep(raw.size.toLong()) { at, size -> raw.copyOfRange(at.toInt(), minOf(raw.size, at.toInt() + size)) }
private fun Depth.all() = ByteArray(width * height) { this[it % width, it / width].toByte() }

class FocusTest {
    @Test
    fun `sharp picture and depth are found`() {
        val p = portrait()
        val deep = assertNotNull(find(p.raw))
        assertContentEquals(p.plain, p.raw.copyOfRange(deep.plain.at.toInt(), (deep.plain.at + deep.plain.size).toInt()))
        assertEquals(64 to 36, deep.depth.width to deep.depth.height)
        assertContentEquals(p.depth, deep.depth.all())
    }

    @Test
    fun `depth turns with the photo`() {
        val d = portrait().depth
        for ((held, size, first) in listOf(Triple(6, 36 to 64, d[35 * 64]), Triple(3, 64 to 36, d.last()), Triple(8, 36 to 64, d[63]))) {
            val deep = find(portrait(held = held).raw)!!.depth
            assertEquals(size to first, (deep.width to deep.height) to deep[0, 0].toByte(), "$held")
        }
        val once = find(portrait().raw)!!.depth
        assertContentEquals(d, once.turned(90).turned(180).turned(-270).turned(0).all())
    }

    @Test
    fun `what does not fit is an ordinary photo`() {
        val raw = portrait().raw
        for ((n, bad) in listOf(ByteArray(0), jpeg(64, 36, more = 100), raw.copyOf(raw.size - 1), raw.copyOf(raw.size - 300), portrait(mw = 36, mh = 64).raw, portrait(mw = 50, mh = 50).raw,
            portrait(held = 2).raw, portrait(plain = jpeg(32, 18)).raw, portrait(plain = jpeg(64, 36, 6)).raw).withIndex()) assertNull(find(bad), "$n")
    }

    // near stripes on the left, far ones on the right
    private val w = 320
    private val h = 180
    private fun stripes() = Small(IntArray(w * h) { if (it % w / 4 % 2 == 0) 0xffe0e0e0.toInt() else 0xff303030.toInt() }, w, h)
    private val depth = Depth(160, 90, ByteArray(160 * 90) { if (it % 160 < 80) 100 else 200.toByte() })
    /** How strong the stripes are. */
    private fun Small.edges(from: Int, to: Int) = (from until to).sumOf { x -> abs((pixels[90 * w + x] and 255) - (pixels[90 * w + x - 1] and 255)) }

    @Test
    fun `chosen depth stays as it was and the other one is blurred`() {
        val before = stripes()
        for ((at, sharp, soft) in listOf(Triple(100, 10..140, 180..310), Triple(200, 180..310, 10..140))) {
            val s = stripes()
            refocus(s, depth, Focus(at, 50))
            for (x in sharp) assertEquals(before.pixels[90 * w + x] and 255, s.pixels[90 * w + x] and 255, 1, "$at $x")
            assertTrue(s.edges(soft.first, soft.last) < .5 * before.edges(soft.first, soft.last), "$at")
            assertTrue(s.pixels.all { it ushr 24 == 255 })
            val more = stripes().also { refocus(it, depth, Focus(at, 100)) }
            assertTrue(more.edges(soft.first, soft.last) < s.edges(soft.first, soft.last))
        }
        assertContentEquals(before.pixels, stripes().also { refocus(it, depth, Focus(100, 0)) }.pixels)
    }

    private fun assertEquals(a: Int, b: Int, by: Int, why: String) = assertTrue(abs(a - b) <= by, "$why: $a, $b")

    @Test
    fun `blur keeps the light and nothing leaks over what is in front`() {
        // a dark figure in front of a white wall: its edge must not start to glow, and the wall stays white
        val s = Small(IntArray(w * h) { if (it % w < 160) 0xff202020.toInt() else -1 }, w, h)
        refocus(s, depth, Focus(100, 100))
        for (x in 0 until 156) assertEquals(0x20, s.pixels[90 * w + x] and 255, 2, "$x")
        for (x in 200 until w) assertEquals(255, s.pixels[90 * w + x] and 255, 1, "$x")
    }

    @Test
    fun `finds what the phone focused on`() {
        val plain = stripes()
        for (at in listOf(100, 200)) {
            val phone = stripes().also { refocus(it, depth, Focus(at, 100)) }
            assertTrue(abs(focused(plain, phone, depth) - at) <= 4)
        }
        assertEquals(100, depth.at(.2f, .5f))
        assertEquals(200, depth.at(1f, 1f))
    }
}
