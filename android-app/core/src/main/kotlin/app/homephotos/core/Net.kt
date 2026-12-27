package app.homephotos.core

import java.nio.ByteBuffer
import java.nio.ByteOrder
import java.util.stream.IntStream
import kotlin.math.exp
import kotlin.math.max
import kotlin.math.min

/**
 * Runs a small neural network stored as a TensorFlow Lite file, with only the operations that the face models need. It takes no library, so
 * nothing in the app can report its use anywhere, and the tests run just what the phone does. Not for more threads at once.
 */
class Net(file: ByteArray) {
    private class Tensor(val shape: IntArray, /** Known in advance: weights. */ var fixed: FloatArray?, val whole: IntArray?) {
        val size = shape.fold(1, Int::times)
        val height get() = shape[1]
        val width get() = shape[2]
        val depth get() = shape.last()
        var v = FloatArray(0)
    }

    private class Op(val code: Int, val from: IntArray, val to: Int, val same: Boolean, val stepX: Int, val stepY: Int, val sizeX: Int, val sizeY: Int)

    private val b = ByteBuffer.wrap(file).order(ByteOrder.LITTLE_ENDIAN)
    private val tensors: List<Tensor>
    private val ops: List<Op>
    private val inputs: IntArray
    private val outputs: IntArray

    init {
        val model = b.getInt(0)
        val codes = tables(model, 1).map { max(byte(it, 0), int(it, 3)) }
        val buffers = tables(model, 4)
        val graph = tables(model, 2).single()
        tensors = tables(graph, 0).map { t ->
            val shape = ints(t, 0)
            val at = vector(buffers[int(t, 2)], 0)
            val size = shape.fold(1, Int::times)
            when {
                at == 0 || b.getInt(at) == 0 -> Tensor(shape, null, null)
                byte(t, 1) == 0 -> Tensor(shape, FloatArray(size) { b.getFloat(at + 4 + 4 * it) }, null)
                byte(t, 1) == 1 -> Tensor(shape, FloatArray(size) { half(b.getShort(at + 4 + 2 * it).toInt()) }, null)
                byte(t, 1) == 2 -> Tensor(shape, null, IntArray(size) { b.getInt(at + 4 + 4 * it) })
                else -> throw IllegalArgumentException("Unknown numbers in a network")
            }
        }
        inputs = ints(graph, 1)
        outputs = ints(graph, 2)
        ops = tables(graph, 3).mapNotNull { o ->
            val code = codes[int(o, 0)]
            val from = ints(o, 1)
            val to = ints(o, 2).single()
            if (code == DEQUANTIZE) {
                tensors[to].fixed = tensors[from[0]].fixed
                return@mapNotNull null
            }
            val set = field(o, 4).let { if (it == 0) 0 else it + b.getInt(it) }
            val fused = when (code) { CONV, ADD -> if (code == CONV) 3 else 0; DEPTHWISE -> 4; POOL -> 5; CONCAT -> 1; else -> -1 }
            require(set == 0 || fused < 0 || byte(set, fused) == 0) { "Unknown operation in a network" }
            if (set == 0) Op(code, from, to, true, 1, 1, 1, 1)
            else Op(code, from, to, byte(set, 0) == 0, max(1, int(set, 1)), max(1, int(set, 2)), if (code == POOL) int(set, 3) else 1, if (code == POOL) int(set, 4) else 1)
        }
        tensors.forEach { t -> t.v = t.fixed ?: FloatArray(if (t.whole == null) t.size else 0) }
    }

    // ---- reading the file ----
    private fun field(table: Int, n: Int): Int {
        val list = table - b.getInt(table)
        val at = 4 + 2 * n
        val off = if (at < b.getShort(list).toInt()) b.getShort(list + at).toInt() and 0xffff else 0
        return if (off == 0) 0 else table + off
    }

    private fun int(table: Int, n: Int) = field(table, n).let { if (it == 0) 0 else b.getInt(it) }
    private fun byte(table: Int, n: Int) = field(table, n).let { if (it == 0) 0 else b.get(it).toInt() }
    private fun vector(table: Int, n: Int) = field(table, n).let { if (it == 0) 0 else it + b.getInt(it) }
    private fun ints(table: Int, n: Int) = vector(table, n).let { at -> if (at == 0) IntArray(0) else IntArray(b.getInt(at)) { b.getInt(at + 4 + 4 * it) } }
    private fun tables(table: Int, n: Int) = vector(table, n).let { at -> if (at == 0) emptyList() else List(b.getInt(at)) { val p = at + 4 + 4 * it; p + b.getInt(p) } }

    private fun half(h: Int): Float {
        val sign = if (h and 0x8000 != 0) -1f else 1f
        val power = h shr 10 and 31
        val rest = h and 1023
        return sign * if (power == 0) rest / 16777216f else Float.fromBits((power + 112 shl 23) or (rest shl 13))
    }

    // ---- running ----
    /** The width of the picture that it wants. */
    val side get() = tensors[inputs[0]].width

    /** [input] holds red, green and blue of each point. The results stay valid until the next run. */
    fun run(input: FloatArray): List<FloatArray> {
        input.copyInto(tensors[inputs[0]].v)
        for (o in ops) {
            val a = tensors[o.from[0]]
            val out = tensors[o.to]
            when (o.code) {
                CONV -> if (tensors[o.from[1]].let { it.height == 1 && it.width == 1 }) mix(o, a, out) else conv(o, a, out)
                DEPTHWISE -> depthwise(o, a, out)
                ADD -> add(a, tensors[o.from[1]], out)
                PRELU -> prelu(a, tensors[o.from[1]], out)
                RELU -> for (i in 0 until out.size) out.v[i] = max(0f, a.v[i])
                LOGISTIC -> for (i in 0 until out.size) out.v[i] = 1 / (1 + exp(-a.v[i]))
                POOL -> pool(o, a, out)
                PAD -> pad(a, tensors[o.from[1]].whole!!, out)
                RESHAPE -> a.v.copyInto(out.v, 0, 0, out.size)
                CONCAT -> {
                    require(out.shape.size == 3 && out.shape[0] == 1)
                    var at = 0
                    o.from.forEach { n -> tensors[n].v.copyInto(out.v, at).also { at += tensors[n].size } }
                }
                else -> throw IllegalArgumentException("Unknown operation in a network")
            }
        }
        return outputs.map { tensors[it].v }
    }

    private fun rows(count: Int, what: (Int) -> Unit) = IntStream.range(0, count).parallel().forEach(what)

    private fun before(same: Boolean, from: Int, to: Int, step: Int, size: Int) = if (same) max(0, (to - 1) * step + size - from) / 2 else 0

    /** Weights turned so that all of one input come together, which runs several times faster. */
    private val turned = HashMap<Int, FloatArray>()

    private fun weights(n: Int) = turned.getOrPut(n) {
        val w = tensors[n]
        val all = w.shape[0]
        val each = w.size / all
        FloatArray(w.size).also { for (o in 0 until all) for (i in 0 until each) it[i * all + o] = w.v[o * each + i] }
    }

    private fun mix(o: Op, a: Tensor, out: Tensor) {
        val w = weights(o.from[1])
        val bias = tensors[o.from[2]].v
        rows(out.height) { y ->
            val sum = FloatArray(out.depth)
            for (x in 0 until out.width) {
                bias.copyInto(sum)
                blend(a.v, (y * o.stepY * a.width + x * o.stepX) * a.depth, a.depth, w, 0, sum)
                sum.copyInto(out.v, (y * out.width + x) * out.depth)
            }
        }
    }

    /** Adds [count] inputs times their weights to [sum]. */
    private fun blend(v: FloatArray, at: Int, count: Int, w: FloatArray, from: Int, sum: FloatArray) {
        val n = sum.size
        var i = 0
        while (i + 3 < count) {
            val a = v[at + i]
            val b = v[at + i + 1]
            val c = v[at + i + 2]
            val d = v[at + i + 3]
            val p = from + i * n
            val q = p + n
            val r = q + n
            val s = r + n
            for (o in 0 until n) sum[o] += a * w[p + o] + b * w[q + o] + c * w[r + o] + d * w[s + o]
            i += 4
        }
        while (i < count) {
            val a = v[at + i]
            val p = from + i * n
            for (o in 0 until n) sum[o] += a * w[p + o]
            i++
        }
    }

    private fun conv(o: Op, a: Tensor, out: Tensor) {
        val shape = tensors[o.from[1]]
        val w = weights(o.from[1])
        val bias = tensors[o.from[2]].v
        val top = before(o.same, a.height, out.height, o.stepY, shape.height)
        val left = before(o.same, a.width, out.width, o.stepX, shape.width)
        rows(out.height) { y ->
            val sum = FloatArray(out.depth)
            for (x in 0 until out.width) {
                bias.copyInto(sum)
                val fromX = x * o.stepX - left
                val first = max(0, -fromX)
                val last = min(shape.width, a.width - fromX)
                for (ky in 0 until shape.height) {
                    val ay = y * o.stepY - top + ky
                    if (ay < 0 || ay >= a.height || last <= first) continue
                    blend(a.v, (ay * a.width + fromX + first) * a.depth, (last - first) * a.depth, w, (ky * shape.width + first) * a.depth * out.depth, sum)
                }
                sum.copyInto(out.v, (y * out.width + x) * out.depth)
            }
        }
    }

    private fun depthwise(o: Op, a: Tensor, out: Tensor) {
        val shape = tensors[o.from[1]]
        val w = shape.v
        val bias = tensors[o.from[2]].v
        val n = out.depth
        require(a.depth == n) { "Unknown operation in a network" }
        val top = before(o.same, a.height, out.height, o.stepY, shape.height)
        val left = before(o.same, a.width, out.width, o.stepX, shape.width)
        val v = a.v
        rows(out.height) { y ->
            val sum = FloatArray(n)
            for (x in 0 until out.width) {
                bias.copyInto(sum)
                for (ky in 0 until shape.height) {
                    val ay = y * o.stepY - top + ky
                    if (ay < 0 || ay >= a.height) continue
                    for (kx in 0 until shape.width) {
                        val ax = x * o.stepX - left + kx
                        if (ax < 0 || ax >= a.width) continue
                        val p = (ay * a.width + ax) * n
                        val q = (ky * shape.width + kx) * n
                        for (c in 0 until n) sum[c] += v[p + c] * w[q + c]
                    }
                }
                sum.copyInto(out.v, (y * out.width + x) * n)
            }
        }
    }

    private fun add(a: Tensor, b: Tensor, out: Tensor) {
        require(a.size == b.size) { "Unknown operation in a network" }
        for (i in 0 until out.size) out.v[i] = a.v[i] + b.v[i]
    }

    private fun prelu(a: Tensor, slope: Tensor, out: Tensor) {
        val n = slope.size
        require(n == a.depth) { "Unknown operation in a network" }
        rows(a.height) { y ->
            val each = a.width * n
            for (x in y * each until (y + 1) * each step n) for (c in 0 until n) a.v[x + c].let { out.v[x + c] = if (it < 0) it * slope.v[c] else it }
        }
    }

    private fun pool(o: Op, a: Tensor, out: Tensor) {
        val n = a.depth
        val top = before(o.same, a.height, out.height, o.stepY, o.sizeY)
        val left = before(o.same, a.width, out.width, o.stepX, o.sizeX)
        rows(out.height) { y ->
            for (x in 0 until out.width) for (c in 0 until n) {
                var most = Float.NEGATIVE_INFINITY
                for (ay in max(0, y * o.stepY - top) until min(a.height, y * o.stepY - top + o.sizeY))
                    for (ax in max(0, x * o.stepX - left) until min(a.width, x * o.stepX - left + o.sizeX)) most = max(most, a.v[(ay * a.width + ax) * n + c])
                out.v[(y * out.width + x) * n + c] = most
            }
        }
    }

    /** [around] says for every dimension how many zeros are before and after. */
    private fun pad(a: Tensor, around: IntArray, out: Tensor) {
        out.v.fill(0f)
        for (y in 0 until a.height) for (x in 0 until a.width)
            a.v.copyInto(out.v, ((y + around[2]) * out.width + x + around[4]) * out.depth + around[6], (y * a.width + x) * a.depth, (y * a.width + x + 1) * a.depth)
    }

    private companion object {
        const val ADD = 0
        const val CONCAT = 2
        const val CONV = 3
        const val DEPTHWISE = 4
        const val DEQUANTIZE = 6
        const val LOGISTIC = 14
        const val POOL = 17
        const val RELU = 19
        const val RESHAPE = 22
        const val PAD = 34
        const val PRELU = 54
    }
}
