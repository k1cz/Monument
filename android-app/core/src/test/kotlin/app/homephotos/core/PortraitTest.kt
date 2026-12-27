package app.homephotos.core

import java.io.File
import kotlin.test.Test
import kotlin.test.assertContentEquals
import kotlin.test.assertEquals
import kotlin.test.assertFalse
import kotlin.test.assertNull
import kotlin.test.assertTrue

class PortraitTest {
    /** A style must not look different in Studio and in the phone. */
    @Test
    fun `styles are those of Studio`() {
        val js = File(System.getProperty("repo"), "portrait.js").readText()
        val names = listOf("smooth", "spots", "shine", "under", "eyes", "teeth", "glow", "lips", "cheeks", "lids")
        val lips = Regex("const PT_LIPS=(.*)").find(js)!!.groupValues[1].let { Regex("#([0-9a-f]{6})").findAll(it).map { m -> m.groupValues[1].toInt(16) }.toList() }
        assertEquals(lips, Lipstick.entries.map { it.color })
        for (s in Style.entries.drop(1)) {
            val set = Regex("\\['${s.name.lowercase()}','[^']*',\\{([^}]*)\\}").find(js)!!.groupValues[1]
            assertEquals(names.zip(Care.entries).mapNotNull { (n, c) -> Regex("\\b$n:(\\d+)").find(set)?.let { c to it.groupValues[1].toInt() } }.toMap(), s.set, s.name)
            Regex("lip:'#(\\w+)'").find(set)?.let { assertEquals(it.groupValues[1].toInt(16), s.lipstick.color) }
        }
    }

    @Test
    fun `a style is known until something else is set`() {
        for (s in Style.entries) assertEquals(s, Beauty.of(s).style)
        val day = Beauty.of(Style.DAY)
        assertTrue(day.makeup)
        assertNull(day.with(Care.SMOOTH, 10).style)
        assertNull(day.copy(lipstick = Lipstick.RED).style)
        assertEquals(Style.DAY, day.copy(strength = 20).style)
        assertFalse(day.bare.makeup)
        assertEquals(day[Care.SPOTS], day.bare[Care.SPOTS])
        assertEquals(Style.NONE, Beauty().with(Care.EYES, 5).with(Care.EYES, 0).style)
        assertTrue(day.copy(strength = 0).plain && Beauty().plain && !day.plain)
        // the first ones have no make-up
        assertEquals(listOf(Style.DAY, Style.EVENING), Style.entries.filter { Beauty.of(it).makeup })
    }

    private class Flat(val v: IntArray, override val width: Int) : Pixels {
        override val height = v.size / width
        override fun read(to: IntArray, x: Int, y: Int, width: Int, height: Int) = repeat(height) { v.copyInto(to, it * width, (y + it) * this.width + x, (y + it) * this.width + x + width) }
        override fun write(from: IntArray, x: Int, y: Int, width: Int, height: Int) = repeat(height) { from.copyInto(v, (y + it) * this.width + x, it * width, (it + 1) * width) }
    }

    @Test
    fun `only the skin under the mask changes`() {
        val side = 300
        val skin = 0xffd2a078.toInt()
        val spot = 0xffc86450.toInt()
        val photo = IntArray(side * side) { val x = it % side; val y = it / side; if (x in 145..150 && y in 145..150 || x in 20..25 && y in 20..25) spot else skin }
        val face = Portrait(Mesh(FloatArray(2 * MESH) { .5f }), .5f, .5f, .6f, Rgb(.82f, .63f, .47f), .5f, eyes = true, gray = false)
        val region = Region(50, 50, 200, 200, 180f)
        val masks = List(4) { n -> IntArray(200 * 200) { if (n == 1 && it % 200 in 40..160 && it / 200 in 40..160) 0xffff0000.toInt() else 0xff000000.toInt() } }
        val before = photo.copyOf()
        val s = Skin.of(Flat(photo, side), region, face, masks, 200, 200)
        s.wear(Flat(photo, side), Beauty())
        s.wear(Flat(photo, side), Beauty.of(Style.FRESH, 0))
        assertContentEquals(before, photo)
        s.wear(Flat(photo, side), Beauty(strength = 100).with(Care.SPOTS, 100).with(Care.SMOOTH, 100))
        fun green(at: Int) = photo[at] shr 8 and 255
        assertTrue(green(148 * side + 148) > 130, "${green(148 * side + 148)}")       // from 100 towards 160
        assertEquals(spot, photo[22 * side + 22])        // a spot elsewhere stays
        assertTrue(photo.indices.filter { it % side !in 60..240 || it / side !in 60..240 }.all { photo[it] == before[it] })
    }
}
