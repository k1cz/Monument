package app.homephotos.core

import java.io.OutputStream

/** Writes an animation that repeats for ever. Every picture gets its own 256 colors, chosen by what is in it, and the rest is mixed from them. */
class Gif(private val out: OutputStream, private val width: Int, private val height: Int) {
    init {
        text("GIF89a")
        short(width)
        short(height)
        bytes(0x70, 0, 0)       // no colors for the whole file
        bytes(0x21, 0xFF, 11)
        text("NETSCAPE2.0")
        bytes(3, 1, 0, 0, 0)
    }

    /** A picture of the size of the whole animation, as 0xRRGGBB, that stays for [ms]. */
    fun add(pixels: IntArray, ms: Int) {
        require(pixels.size == width * height)
        val colors = palette(pixels)
        val drawn = dither(pixels, colors)
        bytes(0x21, 0xF9, 4, 4)
        short(ms / 10)
        bytes(0, 0, 0x2C)
        repeat(2) { short(0) }
        short(width)
        short(height)
        bytes(0x87)
        repeat(256) { i -> colors.getOrElse(i) { 0 }.let { bytes(it shr 16, it shr 8, it) } }
        pack(drawn)
    }

    fun end() {
        bytes(0x3B)
        out.flush()
    }

    private fun bytes(vararg v: Int) = v.forEach(out::write)
    private fun short(v: Int) = bytes(v, v shr 8)
    private fun text(v: String) = out.write(v.toByteArray(Charsets.US_ASCII))

    /** The colors divided again and again where they differ most. */
    private fun palette(pixels: IntArray): IntArray {
        val counts = IntArray(1 shl 15)
        pixels.forEach { counts[rough(it)]++ }

        class Group(val colors: List<Int>) {
            val shift: Int
            val worth: Long

            init {
                val spread = SHIFTS.map { s -> colors.maxOf { it shr s and 31 } - colors.minOf { it shr s and 31 } }
                shift = SHIFTS[spread.indexOf(spread.max())]
                worth = if (colors.size < 2) 0 else spread.max().toLong() * spread.max() * colors.sumOf { counts[it].toLong() }
            }

            fun split(): List<Group> {
                val sorted = colors.sortedBy { it shr shift and 31 }
                val half = sorted.sumOf { counts[it].toLong() } / 2
                var sum = 0L
                val at = sorted.indexOfFirst { c -> sum += counts[c]; sum > half }.coerceIn(1, sorted.lastIndex)
                return listOf(Group(sorted.subList(0, at)), Group(sorted.subList(at, sorted.size)))
            }

            fun color(): Int {
                val all = colors.sumOf { counts[it].toLong() }
                return SHIFTS.fold(0) { c, s -> c shl 8 or (colors.sumOf { fine(it shr s and 31).toLong() * counts[it] } / all).toInt() }
            }
        }
        val groups = java.util.PriorityQueue<Group>(compareByDescending { it.worth })
        groups += Group(counts.indices.filter { counts[it] > 0 })
        while (groups.size < 256 && groups.peek()!!.worth > 0) groups += groups.poll()!!.split()
        return groups.map { it.color() }.toIntArray()
    }

    /** What a color lacks is given to its neighbors, so that the sky does not have stripes. */
    private fun dither(pixels: IntArray, colors: IntArray): ByteArray {
        val nearest = ShortArray(1 shl 15) { -1 }
        val drawn = ByteArray(pixels.size)
        var line = IntArray((width + 2) * 3)
        var below = IntArray((width + 2) * 3)
        val wanted = IntArray(3)
        for (y in 0 until height) {
            for (x in 0 until width) {
                val p = pixels[y * width + x]
                val at = (x + 1) * 3
                for (c in 0..2) wanted[c] = ((p shr (16 - 8 * c) and 255) + line[at + c] / 16).coerceIn(0, 255)
                val key = wanted[0] shr 3 shl 10 or (wanted[1] shr 3 shl 5) or (wanted[2] shr 3)
                if (nearest[key] < 0) nearest[key] = closest(key, colors).toShort()
                val n = nearest[key].toInt()
                drawn[y * width + x] = n.toByte()
                for (c in 0..2) {
                    val miss = wanted[c] - (colors[n] shr (16 - 8 * c) and 255)
                    line[at + 3 + c] += miss * 7
                    below[at - 3 + c] += miss * 3
                    below[at + c] += miss * 5
                    below[at + 3 + c] += miss
                }
            }
            line = below.also { below = line }
            below.fill(0)
        }
        return drawn
    }

    private fun closest(key: Int, colors: IntArray): Int = colors.indices.minBy { i ->
        SHIFTS.withIndex().sumOf { (n, s) -> (fine(key shr s and 31) - (colors[i] shr (16 - 8 * n) and 255)).let { it * it } }
    }

    private fun pack(drawn: ByteArray) {
        bytes(8)
        val block = ByteArray(255)
        var filled = 0
        var bits = 0
        var held = 0
        fun flush() {
            if (filled == 0) return
            out.write(filled)
            out.write(block, 0, filled)
            filled = 0
        }
        fun put(byte: Int) {
            block[filled++] = byte.toByte()
            if (filled == 255) flush()
        }
        fun code(v: Int, size: Int) {
            bits = bits or (v shl held)
            held += size
            while (held >= 8) {
                put(bits)
                bits = bits ushr 8
                held -= 8
            }
        }
        // known sequences: an earlier one with one more color
        val keys = IntArray(TABLE)
        val codes = IntArray(TABLE)
        fun forget() = keys.fill(-1)
        forget()
        var next = END + 1
        var size = 9
        code(CLEAR, size)
        var now = drawn[0].toInt() and 255
        for (i in 1 until drawn.size) {
            val color = drawn[i].toInt() and 255
            val key = now shl 8 or color
            var at = (key * 31 xor (key ushr 7)) and (TABLE - 1)
            while (keys[at] != -1 && keys[at] != key) at = (at + 1) and (TABLE - 1)
            if (keys[at] == key) {
                now = codes[at]
                continue
            }
            code(now, size)
            if (next < 4096) {
                if (next == 1 shl size) size++
                keys[at] = key
                codes[at] = next++
            } else {
                code(CLEAR, size)
                forget()
                next = END + 1
                size = 9
            }
            now = color
        }
        code(now, size)
        if (next == 1 shl size && size < 12) size++
        code(END, size)
        if (held > 0) put(bits)
        flush()
        out.write(0)
    }

    private companion object {
        val SHIFTS = listOf(10, 5, 0)
        const val CLEAR = 256
        const val END = 257
        const val TABLE = 1 shl 14

        fun rough(c: Int) = (c shr 19 and 31 shl 10) or (c shr 11 and 31 shl 5) or (c shr 3 and 31)
        fun fine(five: Int) = five shl 3 or (five shr 2)
    }
}
