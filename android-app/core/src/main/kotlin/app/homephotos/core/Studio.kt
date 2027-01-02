package app.homephotos.core

import java.io.File
import java.io.IOException
import java.io.RandomAccessFile
import java.security.MessageDigest
import java.time.LocalDate
import java.time.format.DateTimeParseException
import java.util.concurrent.Semaphore
import java.util.concurrent.TimeUnit
import kotlinx.serialization.json.JsonArray
import kotlinx.serialization.json.JsonElement
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonObjectBuilder
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.add
import kotlinx.serialization.json.addJsonArray
import kotlinx.serialization.json.addJsonObject
import kotlinx.serialization.json.booleanOrNull
import kotlinx.serialization.json.buildJsonArray
import kotlinx.serialization.json.buildJsonObject
import kotlinx.serialization.json.contentOrNull
import kotlinx.serialization.json.doubleOrNull
import kotlinx.serialization.json.floatOrNull
import kotlinx.serialization.json.intOrNull
import kotlinx.serialization.json.longOrNull
import kotlinx.serialization.json.put
import kotlinx.serialization.json.putJsonArray
import okhttp3.HttpUrl
import okhttp3.MediaType.Companion.toMediaType
import okhttp3.OkHttpClient
import okhttp3.Request
import okhttp3.RequestBody
import okhttp3.RequestBody.Companion.toRequestBody
import okhttp3.Response

/** Where Monument Studio runs and how it is recognized. The computer may have more addresses, [hosts] are tried in turn. */
data class Computer(val hosts: List<String>, val port: Int, val fingerprint: String)

/** A paired computer. [key] was made for this phone only and can be taken back in Studio. */
data class StudioPairing(val computer: Computer, val key: String) {
    override fun toString() = "StudioPairing($computer)"        // the key must not reach a log
}

/** Photos by what Studio knows about their content. */
data class Heard(val text: List<Long>, val said: List<Long>, val years: Set<Int>)

/** Studio works for another device: its numbers would mean other photos here. */
class OtherLibrary : DeviceException("Studio is connected to another device", 409)

/** What Studio can do with a photo of this size. [ready] is false when it has nothing to restore photos with. */
data class RepairOffer(val ready: Boolean, val width: Int, val height: Int, val scales: List<Int>, val scale: Int, val lighten: Boolean = false)

/** [part] of the [phase] is done, from 0 to 1. [edited] says that the original is restored without the changes made on the device. */
data class RepairState(val phase: String, val part: Float, val error: String?, val edited: Boolean, val plain: Boolean = false)

/** Studio understood but did not do it, [why] is one of the words in its phone_link.py. */
class RepairFailed(val why: String) : DeviceException("Repair: $why", 200)

/** The same for changes of a photo. */
class EditingFailed(val why: String) : DeviceException("Editing: $why", 200)

/** What Studio can do with an open photo. */
enum class Step(internal val word: String) { OPEN("load"), FRONT("cut"), ERASE("erase"), STAMP("stamps"), WORDS("redraw"), COLORS("color"), PAINT("paint") }

/** A piece of a photo painted by Studio: where it belongs on the photo of [photoWidth] x [photoHeight] points. [colors] only add color, [paint] is what a real thing was made of. */
data class Patch(val id: Int, val x: Int, val y: Int, val width: Int, val height: Int, val photoWidth: Int, val photoHeight: Int, val colors: Boolean = false,
                 val paint: List<Line> = emptyList())

/** The [phase] "done" means that the mask or the [patch] is ready. */
class Edited(val phase: String, val part: Float, val patch: Patch?, val stamp: Stamp? = null)

/** A stamp that the phone or the camera put on a photo: [lines] cover it, [texts] is what it says. */
data class Stamp(val lines: List<Line>, val texts: List<String>, /** Why there is nothing to erase: "foreign" is somebody else's watermark, "ai" a label about AI. */ val skip: String?,
                 /** The days it may say, when the device does not know the right one. */ val days: List<Day>)

/** A wall time; [timed] when the hour is known too. */
data class Day(val at: Long, val timed: Boolean)

/** Photos with a stamp, those that have a copy without it already and how many Studio has not read yet. */
data class Stamps(val waiting: Set<Long>, val done: Set<Long>, val unread: Int)

/** The same for highlights. */
class FilmFailed(val why: String) : DeviceException("Film: $why", 200)

/** A finished film on the computer. [cover] is a photo from it, [made] is in seconds. */
data class Film(val key: String, val name: String, val cover: Long, val seconds: Long, val made: Long, val size: Long)

/** [skipped] photos could not be read, the film is made without them. [film] is the finished one. */
data class FilmWork(val job: String, val phase: String, val done: Int, val total: Int, val skipped: Int, val finished: Boolean, val cancelled: Boolean,
                    val error: String?, val film: String?) {
    /** Reading takes about a third of the time. */
    val part get() = (if (total > 0) done.toFloat() / total else 0f).let {
        when (phase) { "load" -> 0.35f * it; "render" -> 0.35f + 0.6f * it; else -> 0.96f }
    }
}

/** [ready] is false when Studio has nothing to make films with. [song] is the music chosen there. */
data class Films(val ready: Boolean, val song: String?, val work: FilmWork?, val films: List<Film>)

data class Shot(val id: Long, val video: Boolean, val text: String)

/** What Studio would put in the film, chosen from [of] photos. */
data class FilmPlan(val shots: List<Shot>, val of: Int, val seconds: Int)

/** The same for making videos smaller. */
class ShrinkFailed(val why: String) : DeviceException("Shrink: $why", 200)

/** Videos that would lose their colors when made smaller, [found] by the end of their files. Of [unknown] others it could not be told. */
data class LogVideos(val found: Set<Long> = emptySet(), val unknown: Int = 0)

enum class ShrinkState { QUEUED, READY, NOGAIN, ERROR, SEND, REVIEW, DONE }

/**
 * A video that Studio makes smaller. [score] says how close the picture is to the original (100 is the same), [losses] is what the new file
 * lacks, [lost] what could not be carried over on the device. [pictures] is how many pairs of pictures there are to compare. [halted] means that
 * it was confirmed, but the replacement of another one failed first. [newId] is the smaller video on the device.
 */
data class Shrunk(val id: Long, val name: String, val state: ShrinkState, val size: Long, val newSize: Long, val score: Float?, val losses: List<String>, val lost: List<String>,
                  val pictures: Int, val error: String?, val halted: Boolean = false, val newId: Long? = null,
                  /** Says more than [error], with a Studio that knows more. */ val reason: String? = null) {
    val why get() = reason ?: error

    /** Whose picture to show, the first that the device has. A replaced original loses its picture when the trash is emptied. */
    val shown get() = if (state == ShrinkState.DONE) listOfNotNull(newId, id) else listOf(id)

    /** Close to the original and without losing anything that could be missed; only these are offered to be replaced together. */
    val safe get() = (score == null || score >= ALIKE) && "telemetry" !in losses

    companion object {
        /** Below this the difference may be seen. */
        const val ALIKE = 90
    }
}

/** What is being done with one of them right now. */
data class ShrinkStep(val id: Long, val phase: String, val part: Float)

/** What came out when a video was made smaller once. */
data class ShrinkTry(val quality: String, val size: Long, val newSize: Long, val score: Float?)

/** What Studio remembers of a video for good. [replaced] is the quality of a video that has taken the place of its original. */
data class ShrinkPast(val tried: List<ShrinkTry>, val replaced: String?) {
    companion object {
        private val made = Regex("""_komprese\.\w+$""", RegexOption.IGNORE_CASE)

        /** Is this video the result of making another one smaller? Those from before Studio kept a memory are known by their names only. */
        fun done(name: String, past: ShrinkPast?) = past?.replaced != null || made.containsMatchIn(name)
    }
}

/**
 * [ready] is false when the computer has no ffmpeg, [able] when its graphics card cannot do it. [waits] says that the device is left alone for now.
 * [past] is empty with a Studio that does not remember.
 */
data class Shrinks(val ready: Boolean, val able: Boolean, val videos: List<Shrunk>, val now: List<ShrinkStep>, val waits: Boolean, val past: Map<Long, ShrinkPast> = emptyMap())

/**
 * What Studio sees in photos and videos, by the names in [SEEN]. [ready] is false when it cannot look at them, [busy] while it is sorting them,
 * [failed] when that broke, and [unread] is how many it does not know yet.
 */
data class Kinds(val ready: Boolean, val busy: Boolean, val failed: Boolean, val unread: Int, val of: Map<String, Set<Long>>) {
    companion object {
        val SEEN = listOf("draw", "graphic", "screen", "doc", "blank")
    }
}

/** The same for sorting by content. */
class KindsFailed(val why: String) : DeviceException("Kinds: $why", 200)

/**
 * Who the faces could be, the best first, with whether it is likely. [odd] are photos of some of the faces (face to photo) with somebody else than the
 * first person. Only a hint: nothing is ever named by it without the user.
 */
data class Guess(val ready: Boolean, val busy: Boolean, val people: List<Pair<Long, Boolean>>, val odd: Set<Pair<Long, Long>>)

/** How the Monument is, as Studio sees it: it stops asking a device that is silent or has lost its [storage]. */
data class Health(val well: Boolean, val storage: Boolean = false)

/** A version of this app; [code] is what Android compares. */
data class AppOffer(val code: Long, val name: String, val size: Long, val sha256: String, /** What this and earlier versions brought, from the newest. */ val news: List<News> = emptyList())

data class News(val code: Long, val name: String, val cs: List<String>, val en: List<String>)

/** From a file that is a part of the app; what cannot be read is left out. */
fun news(json: String): List<News> = readNews(try { parse(json) } catch (_: IllegalArgumentException) { null })

internal fun readNews(json: JsonElement?): List<News> = (json as? JsonArray).orEmpty().mapNotNull { v ->
    fun texts(key: String) = ((v as JsonObject)[key] as? JsonArray).orEmpty().mapNotNull { (it as? JsonPrimitive)?.contentOrNull }
    if (v is JsonObject) News(v.long("code") ?: return@mapNotNull null, v.text("name").orEmpty(), texts("cs"), texts("en")) else null
}

/** What a film is made of: these photos, or a whole year. */
data class FilmSource(val ids: List<Long> = emptyList(), val year: Int? = null)

/** Asks Monument Studio on a computer in the same network about things the phone cannot find out by itself. */
class Studio(val pairing: StudioPairing) {
    private val client = pinnedClient(PinnedKey(pairing.computer.fingerprint), 3).newBuilder()
        // the first question by description waits until the computer loads the model
        .readTimeout(100, TimeUnit.SECONDS).build()

    /** A backup waits for the answer, so a computer that is off must not hold it for long. */
    private val brief = client.newBuilder().callTimeout(6, TimeUnit.SECONDS).build()

    @Volatile private var works: String? = null

    /** Studio drops the fifth connection from one phone without a word, so a question too many waits here. */
    private val turns = Semaphore(2, true)

    private fun <T> turn(what: () -> T): T {
        try {
            turns.acquire()
        } catch (e: InterruptedException) {
            throw DeviceException("Interrupted", cause = e)
        }
        try {
            return what()
        } finally {
            turns.release()
        }
    }

    /** Whether Studio can search by description. Fails when it belongs to another device than the one with this [serial]. */
    fun describes(serial: String): Boolean {
        val r = ask("status")
        check(r.text("device"), serial)
        return ((r["search"] as? JsonObject)?.get("describe") as? JsonPrimitive)?.booleanOrNull == true
    }

    /** Null when Studio does not say: it is off, too old, or works for another device than the one with this [serial]. */
    fun health(serial: String) = health { ask("status", brief).also { check(it.text("device"), serial) } }

    /** Tells Studio what it can't see: the device refused a photo sent straight from the phone, because it has no storage. */
    fun refused(serial: String) = health {
        ask("monument", brief) {
            put("device", mark(serial))
            put("refused", true)
        }
    }

    private fun health(what: () -> JsonObject): Health? = try {
        (what()["monument"] as? JsonObject)?.let { m -> m.text("state")?.let { Health(it == "ok", it != "ok" && m.text("kind") == "storage") } }
    } catch (_: DeviceException) {
        null
    }

    /** How many GB Studio still has to download for its second model for changes by words. Null when it does not have the choice yet. */
    fun qwen(): Float? = (ask("status")["qwen"] as? JsonPrimitive)?.floatOrNull

    /** What is written in photos and said in videos. */
    fun find(words: String): Heard = ask("find") { put("q", words) }.run {
        fun ids(key: String) = list(key).mapNotNull { (it as? JsonObject)?.long("id") }
        Heard(ids("text"), ids("speech"), list("years").mapNotNull { (it as? JsonPrimitive)?.longOrNull?.toInt() }.toSet())
    }

    /** What looks like the description, from the best match. */
    fun look(words: String, language: String): List<Long> = ask("look") {
        put("q", words)
        put("lang", language)
    }.list("hits").mapNotNull { ((it as? JsonArray)?.firstOrNull() as? JsonPrimitive)?.longOrNull }

    /**
     * Gives Studio the names and photos chosen for trips here and gets all that both sides know. Null when that Studio is too old for it.
     * It is told which device they belong to, because elsewhere the numbers would mean other photos.
     */
    fun trips(mine: List<TripChoice>, serial: String): List<TripChoice>? = shared {
        val r = ask("trips") {
            put("device", mark(serial))
            put("trips", JsonArray(mine.sortedBy { it.at }.takeLast(MOST_TRIPS).map { c ->
                buildJsonObject {
                    if (c.photo != null) put("photo", c.photo) else put("name", c.name.orEmpty())
                    put("ids", JsonArray(c.ids.map(::JsonPrimitive)))
                    put("at", c.at)
                }
            }))
        }
        check(r.text("device"), serial)
        r.list("trips").mapNotNull { c ->
            val o = c as? JsonObject ?: return@mapNotNull null
            val photo = o.long("photo")
            val ids = o.list("ids").mapNotNull { (it as? JsonPrimitive)?.longOrNull }
            val name = if (photo == null) o.text("name") ?: return@mapNotNull null else null
            if (ids.isEmpty()) null else TripChoice(photo, name, ids, o.long("at") ?: 0)
        }
    }

    /** The same for people the user added to photos. */
    fun marks(mine: List<PersonMark>, serial: String): List<PersonMark>? = shared {
        val r = ask("marks") {
            put("device", mark(serial))
            put("marks", JsonArray(mine.sortedBy { it.at }.takeLast(MOST_MARKS).map { m ->
                numbers(listOf(m.person, m.photo, if (m.on) 1 else 0, m.at))
            }))
        }
        check(r.text("device"), serial)
        r.list("marks").mapNotNull { m ->
            val (person, photo, on, at) = (m as? JsonArray)?.mapNotNull { (it as? JsonPrimitive)?.longOrNull }?.takeIf { it.size == 4 } ?: return@mapNotNull null
            PersonMark(person, photo, on == 1L, at)
        }
    }

    /** Tells Studio which faces were put aside here or are offered again. Returns all that are hidden and from whom, null when Studio is too old. */
    fun hidden(mine: List<Pair<Long, Boolean>>, serial: String): List<Pair<Long, Long>>? = shared {
        val r = ask("hidden") {
            put("device", mark(serial))
            put("faces", JsonArray(mine.map { (face, on) -> numbers(listOf(face, if (on) 1 else 0)) }))
        }
        check(r.text("device"), serial)
        r.list("faces").mapNotNull { f ->
            val (face, person) = (f as? JsonArray)?.mapNotNull { (it as? JsonPrimitive)?.longOrNull }?.takeIf { it.size == 2 } ?: return@mapNotNull null
            face to person
        }
    }

    /** Birthdays, the newer one wins. Null when Studio does not know them yet, or can't read its own. */
    fun births(mine: List<Birth>, serial: String): List<Birth>? = try {
        shared {
            ask("ages") {
                put("device", mark(serial))
                put("do", "born")
                put("born", buildJsonArray { mine.forEach { b -> add(buildJsonArray { add(JsonPrimitive(b.person)); add(JsonPrimitive(b.day?.toString())); add(JsonPrimitive(b.at)) }) } })
            }.list("born").mapNotNull { r ->
                val (person, day, at) = (r as? JsonArray)?.takeIf { it.size == 3 }?.map { it as? JsonPrimitive } ?: return@mapNotNull null
                val on = day?.contentOrNull?.let { try { LocalDate.parse(it) } catch (_: DateTimeParseException) { return@mapNotNull null } }
                Birth(person?.longOrNull ?: return@mapNotNull null, on, at?.longOrNull ?: return@mapNotNull null)
            }
        }
    } catch (e: DeviceException) {
        if (e.status != 400) throw e
        null
    }

    /** The motion photos that Studio has found. */
    fun motion(serial: String): List<Long>? = shared {
        ask("motion") { put("device", mark(serial)) }.list("ids").mapNotNull { (it as? JsonPrimitive)?.longOrNull }
    }

    private fun <T> shared(what: () -> T): T? = try {
        what()
    } catch (e: DeviceException) {
        when (e.status) {
            404 -> null
            409 -> throw OtherLibrary()
            else -> throw e
        }
    }

    // ---- restoring a photo; the computer works on one at a time ----
    fun repairOffer(photo: Long, serial: String): RepairOffer = repair("info") { photo(photo, serial) }.run {
        RepairOffer(flag("ready"), long("w")?.toInt() ?: 0, long("h")?.toInt() ?: 0,
            list("scales").mapNotNull { (it as? JsonPrimitive)?.longOrNull?.toInt() }, long("scale")?.toInt() ?: 1, flag("lighten"))
    }

    /** Starts the work and returns its mark for the other calls. */
    fun repairStart(photo: Long, serial: String, sharp: Boolean, scale: Int, revive: Boolean, lighten: Boolean = false): String = repair("start") {
        photo(photo, serial)
        put("mode", if (sharp) "sharp" else "faithful")
        put("scale", scale)
        put("revive", revive)
        put("lighten", lighten)
    }.text("job") ?: throw DeviceException("No job", 502)

    fun repairState(job: String): RepairState = repair("status") { put("job", job) }.run {
        RepairState(text("phase").orEmpty(), (this["part"] as? JsonPrimitive)?.floatOrNull ?: 0f, text("error"),
            flag("edited"), flag("plain"))
    }

    fun repairStop(job: String) {
        repair("stop") { put("job", job) }
    }

    /** Writes the picture before or after the repair to the file; both cover the same area. */
    fun repairPicture(job: String, after: Boolean, to: File) = picture("repair", ::RepairFailed, to) {
        put("do", "picture")
        put("job", job)
        put("kind", if (after) "after" else "before")
    }

    private fun picture(kind: String, failed: (String) -> DeviceException, to: File, question: JsonObjectBuilder.() -> Unit) = turn {
        client.post(pairing.computer, "link/$kind", buildJsonObject(question), pairing.key, works, { works = it }) { r ->
            if (r.body.contentType()?.type != "image") throw failed((parse(r.body.string()) as? JsonObject)?.text("failed") ?: "failed")
            to.outputStream().use { r.body.byteStream().copyTo(it) }
        }
    }

    /** Studio saves a new copy to the device. False when the device has the same one already, so it can be tried again safely. */
    fun repairSave(job: String, strength: Int, language: String): Boolean = (repair("save", patient) {
        put("job", job)
        put("strength", strength)
        put("lang", language)
    }["new"] as? JsonPrimitive)?.booleanOrNull != false

    // ---- changes of a photo that need the computer; the phone puts the photo together and saves it by itself ----
    /** Opens a photo that is on the device and returns the mark of the work. A photo opened by this phone before gets closed. */
    fun editOpen(photo: Long, serial: String): String = edit("open") { photo(photo, serial) }.text("job") ?: throw DeviceException("No job", 502)

    /** Opens a photo that is only in the phone, which needs no device at all. */
    fun editSend(f: LocalFile, stop: () -> Boolean, progress: (Float) -> Unit): String {
        val job = edit("open") {
            put("name", f.name)
            put("size", f.size)
        }.text("job") ?: throw DeviceException("No job", 502)
        var at = 0L
        var stuck = 0
        while (at < f.size) {
            if (stop()) throw Stopped()
            progress(at.toFloat() / f.size)
            val part = f.open().use { it.skipFully(at); it.fill(minOf(PART, f.size - at).toInt()) }
            if (part.isEmpty()) throw FileChanged()
            val told = turn {
                client.post(pairing.computer, "link/edit_part", part.toRequestBody(), headers(pairing.key) + mapOf("X-Video" to job, "X-From" to "$at"), works, { works = it }, ::json)
            }
            told.text("failed")?.let { throw EditingFailed(it) }
            val next = told.long("from") ?: throw DeviceException("Unexpected answer", 502)
            if (next <= at && ++stuck > 3) throw DeviceException("The photo does not move on", 502)
            at = next
        }
        return job
    }

    /** Finds the foreground. [after] are the patches that the photo has on it already, here and below. */
    fun editFront(job: String, after: List<Int>) = start(Step.FRONT, job, after)

    /** Removes what the lines cover and paints there what may be behind it. */
    fun editErase(job: String, lines: List<Line>, after: List<Int>) = start(Step.ERASE, job, after) { strokes(lines) }

    /** Looks for the name of the phone or a date stamped on the photo; the answer are lines for the eraser. */
    fun editStamp(job: String, after: List<Int>) = try {
        start(Step.STAMP, job, after)
    } catch (e: DeviceException) {
        throw if (e.status == 400) EditingFailed("old") else e
    }

    /** Makes a real thing of what is painted. [words] say what it is, they may be empty. */
    fun editPaint(job: String, lines: List<Line>, words: String, after: List<Int>) = start(Step.PAINT, job, after) {
        strokes(lines)
        put("text", words)
    }

    private fun JsonObjectBuilder.strokes(lines: List<Line>) = putJsonArray("strokes") {
        fun short(v: Float) = Math.round(v * 10_000.0) / 10_000.0      // a long painting has to fit in one question
        lines.forEach { l ->
            addJsonObject {
                l.ink?.let { put("c", it) }
                put("r", maxOf(.0001, short(l.r)))
                putJsonArray("p") { l.points.forEach { (x, y) -> addJsonArray { add(short(x)); add(short(y)) } } }
            }
        }
    }

    /** Paints the photo again by the user's words. With [keep] the foreground stays from the photo. */
    fun editWords(job: String, words: String, keep: Boolean, after: List<Int>, qwen: Boolean = false) = start(Step.WORDS, job, after) {
        if (qwen) put("model", "qwen")
        put("text", words)
        put("keep", keep)
    }

    /** Gives colors to a black and white photo. */
    fun editColors(job: String, after: List<Int>) = start(Step.COLORS, job, after)

    private fun start(step: Step, job: String, after: List<Int>, more: JsonObjectBuilder.() -> Unit = {}) {
        edit(step.word) {
            put("job", job)
            putJsonArray("after") { after.forEach { add(it) } }
            more()
        }
    }

    fun editState(job: String, step: Step): Edited = edit("status") {
        put("job", job)
        put("step", step.word)
    }.run {
        text("error")?.let { if (text("phase") == "error") throw EditingFailed(it) }
        fun n(key: String) = long(key)?.toInt() ?: 0
        Edited(text("phase").orEmpty(), (this["part"] as? JsonPrimitive)?.floatOrNull ?: 0f, long("id")?.let { Patch(it.toInt(), n("x"), n("y"), n("w"), n("h"), n("W"), n("H"), step == Step.COLORS) },
            if (step == Step.STAMP && text("phase") == "done") stamp() else null)
    }

    private fun JsonObject.stamp(): Stamp {
        fun pair(v: JsonElement) = (v as? JsonArray)?.takeIf { it.size == 2 }
        fun number(v: JsonElement) = (v as? JsonPrimitive)?.floatOrNull
        return Stamp(list("strokes").mapNotNull { l ->
            val o = l as? JsonObject ?: return@mapNotNull null
            val points = o.list("p").mapNotNull { p -> pair(p)?.let { (x, y) -> (number(x) ?: return@let null) to (number(y) ?: return@let null) } }
            Line((o["r"]?.let(::number)) ?: return@mapNotNull null, points.ifEmpty { return@mapNotNull null })
        }, list("texts").mapNotNull { (it as? JsonPrimitive)?.contentOrNull }, text("skip"),
            if (!flag("undated")) emptyList() else list("dates").mapNotNull { d ->
                pair(d)?.let { (at, timed) -> Day((at as? JsonPrimitive)?.longOrNull ?: return@let null, (timed as? JsonPrimitive)?.booleanOrNull == true) }
            })
    }

    /** Photos of the library with a stamp, by the texts that Studio has read. It reads nothing from the device. */
    fun stamps(serial: String): Stamps = task("stamps", "list", ::EditingFailed, client) { put("device", mark(serial)) }.run {
        fun ids(key: String) = list(key).mapNotNull { (it as? JsonPrimitive)?.longOrNull }.toSet()
        Stamps(ids("stamps"), ids("stamped"), long("unread")?.toInt() ?: 0)
    }

    /** The photo has a copy without the stamp, or ([erased] is false) it is not a stamp. */
    fun stampMark(photo: Long, erased: Boolean, serial: String) {
        task("stamps", "mark", ::EditingFailed, client) {
            photo(photo, serial)
            put("as", if (erased) "done" else "no")
        }
    }

    /** White is the foreground, turned the way the photo is shown. */
    fun editMask(job: String, to: File) = picture("edit", ::EditingFailed, to) {
        put("do", "mask")
        put("job", job)
    }

    fun editPatch(job: String, patch: Int, to: File) = picture("edit", ::EditingFailed, to) {
        put("do", "patch")
        put("job", job)
        put("n", patch)
    }

    /** Ends what is being computed, the photo stays open. */
    fun editStop(job: String) {
        edit("stop") { put("job", job) }
    }

    fun editClose(job: String) {
        edit("close") { put("job", job) }
    }

    private fun edit(what: String, body: JsonObjectBuilder.() -> Unit) = task("edit", what, ::EditingFailed, client, body)

    // ---- highlights; Studio chooses, makes the film and keeps it ----
    fun films(serial: String): Films = film("state") { put("device", mark(serial)) }.run {
        val job = this["job"] as? JsonObject
        Films(flag("ready"), text("song")?.ifEmpty { null }, job?.let {
            FilmWork(it.text("job").orEmpty(), it.text("phase").orEmpty(), it.long("done")?.toInt() ?: 0, it.long("total")?.toInt() ?: 0,
                it.long("skipped")?.toInt() ?: 0, it.flag("finished"), it.flag("cancelled"), it.text("error"), it.text("film"))
        }, list("films").mapNotNull { f ->
            val o = f as? JsonObject ?: return@mapNotNull null
            Film(o.text("key") ?: return@mapNotNull null, o.text("name").orEmpty(), o.long("cover") ?: 0, o.long("seconds") ?: 0, o.long("made") ?: 0, o.long("size") ?: 0)
        })
    }

    /** Photos in [without] are replaced by others. */
    fun filmPlan(from: FilmSource, seconds: Int, clips: Boolean, without: Set<Long>, language: String, serial: String): FilmPlan = film("plan") {
        put("device", mark(serial))
        if (from.year != null) put("year", from.year) else put("ids", numbers(few(from.ids)))
        put("skip", numbers(without))
        put("seconds", seconds)
        put("clips", clips)
        put("lang", language)
    }.run {
        FilmPlan(list("picks").mapNotNull { p -> (p as? JsonObject)?.let { Shot(it.long("id") ?: return@mapNotNull null, it.long("v") == 1L, it.text("text").orEmpty()) } },
            long("of")?.toInt() ?: 0, long("seconds")?.toInt() ?: 0)
    }

    /** Starts making the film from exactly these photos and returns its mark. */
    fun filmStart(shots: List<Long>, title: String, subtitle: String, texts: Boolean, music: Boolean, language: String, serial: String): String =
        film("start") {
            put("device", mark(serial))
            put("ids", numbers(shots))
            put("title", title)
            put("subtitle", subtitle)
            put("texts", texts)
            put("music", music)
            put("lang", language)
        }.text("job") ?: throw DeviceException("No job", 502)

    fun filmStop(job: String) {
        film("stop") { put("job", job) }
    }

    /** Downloads the film to a file and goes on where it ended the last time. */
    fun film(film: Film, to: File, stop: () -> Boolean, progress: (Float) -> Unit) = fetch("film", film.size, to, stop, progress, ::FilmFailed) {
        put("do", "file")
        put("key", film.key)
    }

    // ---- making videos smaller; the original goes to the trash only after the user confirms that one video ----
    fun shrinks(serial: String): Shrinks = shrink("state", serial).run {
        fun JsonObject.words(key: String) = list(key).mapNotNull { (it as? JsonPrimitive)?.contentOrNull }
        Shrinks(flag("ffmpeg"), flag("gpu"), list("jobs").mapNotNull { j ->
            val o = j as? JsonObject ?: return@mapNotNull null
            val state = ShrinkState.entries.find { it.name.equals(o.text("state"), ignoreCase = true) } ?: return@mapNotNull null
            Shrunk(o.long("id") ?: return@mapNotNull null, o.text("name").orEmpty(), state, o.long("size") ?: 0, o.long("new_size") ?: 0, (o["score"] as? JsonPrimitive)?.floatOrNull,
                o.words("losses"), o.words("lost"), o.long("pictures")?.toInt() ?: 0, o.text("error"), o.flag("halted"), o.long("new_id"), o.text("reason"))
        }, list("now").mapNotNull { n ->
            val o = n as? JsonObject ?: return@mapNotNull null
            ShrinkStep(o.long("id") ?: return@mapNotNull null, o.text("phase").orEmpty(), (o["part"] as? JsonPrimitive)?.floatOrNull ?: 0f)
        }, flag("resting") || flag("settling"), (get("past") as? JsonObject).orEmpty().mapNotNull { (id, p) ->
            val o = p as? JsonObject ?: return@mapNotNull null
            val tried = (o["tried"] as? JsonObject).orEmpty().mapNotNull { (quality, r) ->
                val n = (r as? JsonArray)?.map { (it as? JsonPrimitive)?.floatOrNull }?.takeIf { it.size >= 2 } ?: return@mapNotNull null
                fun size(i: Int) = (r[i] as? JsonPrimitive)?.longOrNull
                ShrinkTry(quality, size(0) ?: return@mapNotNull null, size(1) ?: return@mapNotNull null, n.getOrNull(2))
            }
            (id.toLongOrNull() ?: return@mapNotNull null) to ShrinkPast(tried, o.text("replaced"))
        }.toMap())
    }

    /** Studio makes smaller copies on the computer. Nothing changes on the device. [quality] is high, normal or small. */
    fun shrinkAdd(videos: List<Long>, quality: String, serial: String) {
        videos.chunked(MOST_VIDEOS).forEach { shrink("add", serial) { put("ids", numbers(it)); put("quality", quality) } }
    }

    /**
     * Which of the videos were shot in Log. The phone shows them in colors of its own (LUT) that are not in the file. It can take twenty seconds
     * for every hundred. A Studio that cannot tell yet says nothing about any.
     */
    fun shrinkLogs(videos: List<Long>, serial: String): LogVideos = videos.chunked(MOST_VIDEOS).map { some ->
        try {
            shrink("log", serial) { put("ids", numbers(some)) }.run { LogVideos(list("log").mapNotNull { (it as? JsonPrimitive)?.longOrNull }.toSet(), long("unknown")?.toInt() ?: 0) }
        } catch (e: DeviceException) {
            if (e.status != 400) throw e
            LogVideos()
        }
    }.fold(LogVideos()) { a, b -> LogVideos(a.found + b.found, a.unknown + b.unknown) }

    /** The user confirmed this one: Studio uploads the new version, checks it and then puts the original in the trash. */
    fun shrinkReplace(video: Long, serial: String) = shrinkDo("replace", video, serial)

    /** Puts the original in the trash although something could not be carried over. */
    fun shrinkAccept(video: Long, serial: String) = shrinkDo("accept_loss", video, serial)

    /** Keeps the original; the new version goes to the trash. */
    fun shrinkUndo(video: Long, serial: String) = shrinkDo("undo", video, serial)
    fun shrinkRetry(video: Long, serial: String) = shrinkDo("retry", video, serial)

    /** Stops the work or forgets it. Nothing changes on the device. */
    fun shrinkDiscard(video: Long, serial: String) = shrinkDo("discard", video, serial)

    /** The same for more videos at once. Those that are no longer in the [state] are left alone. */
    fun shrinkRetry(videos: List<Long>, state: ShrinkState, serial: String) = shrinkMany("retry", videos, state, serial)
    fun shrinkDiscard(videos: List<Long>, state: ShrinkState, serial: String) = shrinkMany("discard", videos, state, serial)

    private fun shrinkMany(what: String, videos: List<Long>, state: ShrinkState, serial: String) = videos.chunked(MOST_VIDEOS).forEach { some ->
        try {
            shrink(what, serial) {
                put("ids", numbers(some))
                put("state", state.name.lowercase())
            }
        } catch (e: DeviceException) {
            if (e.status != 400) throw e
            some.forEach { shrinkDo(what, it, serial) }       // an older Studio takes one at a time
        }
    }

    private fun shrinkDo(what: String, video: Long, serial: String) {
        shrink(what, serial) { put("id", video) }
    }

    private fun shrink(what: String, serial: String, body: JsonObjectBuilder.() -> Unit = {}) = task("compress", what, ::ShrinkFailed, client) {
        put("device", mark(serial))
        body()
    }

    /** The same moment of the original and of the new version. */
    fun shrinkPicture(video: Long, n: Int, after: Boolean, serial: String, to: File) = picture("compress", ::ShrinkFailed, to) {
        put("do", "picture")
        put("device", mark(serial))
        put("id", video)
        put("n", n)
        put("after", after)
    }

    /** A piece of the new version from this place on, as long as Studio gives at once. */
    fun shrinkPiece(video: Long, from: Long, serial: String): ByteArray = turn {
        client.post(pairing.computer, "link/compress", buildJsonObject {
            put("do", "file")
            put("device", mark(serial))
            put("id", video)
            put("from", from)
        }, pairing.key, works, { works = it }) { r ->
            if (r.body.contentType()?.subtype == "json") throw ShrinkFailed((parse(r.body.string()) as? JsonObject)?.text("failed") ?: "failed")
            r.body.bytes()
        }
    }

    /** Drawings, documents and the like among photos of the library. With [start] Studio sorts what it has not sorted yet; it reads nothing from the device. */
    fun kinds(start: Boolean, serial: String): Kinds = task("kinds", if (start) "start" else "state", ::KindsFailed, client) { put("device", mark(serial)) }.run {
        val kinds = (this["kinds"] as? JsonObject).orEmpty()
        Kinds(flag("ready"), flag("busy"), flag("broken"), long("unread")?.toInt() ?: 0,
            Kinds.SEEN.associateWith { k -> (kinds[k] as? JsonArray).orEmpty().mapNotNull { (it as? JsonPrimitive)?.longOrNull }.toSet() })
    }

    fun chores(serial: String): Chores = ask("work") { put("device", mark(serial)) }.run {
        Chores(flag("down"), list("jobs").mapNotNull { it as? JsonObject }.map { j ->
            fun n(key: String) = j.long(key) ?: 0
            Chore(j.text("k").orEmpty(), j.flag("run"), (n("wait") + n("filing")).toInt(), (j["part"] as? JsonPrimitive)?.floatOrNull, j.long("done"), j.long("total"), j.long("left"),
                j.text("why"), (j["until"] as? JsonPrimitive)?.contentOrNull, j.flag("stuck"))
        })
    }

    private fun best(year: Int, what: String?, serial: String, body: JsonObjectBuilder.() -> Unit = {}): Best {
        val r = try {
            ask("best") {
                put("device", mark(serial))
                put("year", year)
                what?.let { put("do", it) }
                body()
            }
        } catch (e: DeviceException) {
            throw when (e.status) {
                404 -> BestFailed("old")
                409 -> OtherLibrary()
                else -> e
            }
        }
        r.text("failed")?.let { throw BestFailed(it) }
        return Best(year, r.list("ids").mapNotNull { (it as? JsonPrimitive)?.longOrNull }, r.long("count")?.toInt() ?: 0, r.flag("videos"), r.flag("edited"), r.long("of")?.toInt() ?: 0, r.long("fresh")?.toInt())
    }

    fun best(year: Int, serial: String) = best(year, null, serial)
    fun bestSet(year: Int, count: Int, videos: Boolean, serial: String) = best(year, "set", serial) { put("count", count); put("videos", videos) }
    /** Takes [ids] out; with [swap] others come instead of them. [seen] is what the user had on the screen, from then on it stays as it is. */
    fun bestDrop(year: Int, ids: Collection<Long>, swap: Boolean, seen: List<Long>, serial: String) =
        best(year, if (swap) "swap" else "remove", serial) { put("ids", numbers(ids)); put("seen", numbers(seen)) }
    /** Back to the suggestion. */
    fun bestReset(year: Int, serial: String) = best(year, "reset", serial)

    fun proposals(serial: String): Proposals = task("approve", "list", ::ApproveFailed, client) { put("device", mark(serial)) }.run {
        fun rows(key: String) = list(key).mapNotNull { it as? JsonObject }
        val other = get("other") as? JsonObject
        Proposals(flag("down"), rows("dates").mapNotNull { d -> Proposal.Redated(d.long("id") ?: return@mapNotNull null, d.long("old"), d.long("s") ?: return@mapNotNull null, d.long("ref"), d.flag("rough"), d.flag("timed")) } +
            rows("turns").mapNotNull { t -> Proposal.Turned(t.long("id") ?: return@mapNotNull null, t.long("deg")?.toInt() ?: return@mapNotNull null) },
            other?.long("dates")?.toInt() ?: 0, other?.long("turns")?.toInt() ?: 0)
    }

    /** The proposal is right, or ([yes] is false) the photo is fine as it is. Studio makes the change. */
    fun approve(p: Proposal, yes: Boolean, serial: String) {
        val kind = if (p is Proposal.Redated) "date" else "turn"
        task("approve", if (yes) kind else kind + "_ok", ::ApproveFailed, client) {
            photo(p.id, serial)
            if (p is Proposal.Redated) put("s", p.to)
            if (p is Proposal.Turned) put("deg", p.degrees)
        }
    }

    /** Takes the answer back; [yes] is what it was. */
    fun approveBack(p: Proposal, yes: Boolean, serial: String) {
        task("approve", if (p is Proposal.Redated) "date_back" else "turn_back", ::ApproveFailed, client) {
            photo(p.id, serial)
            put("kept", !yes)
        }
    }

    fun series(serial: String): List<Series> = task("series", "list", ::SeriesFailed, client) { put("device", mark(serial)) }.list("series").mapNotNull { it as? JsonObject }.mapNotNull { g ->
        Series(g.long("key") ?: return@mapNotNull null, g.list("ids").mapNotNull { (it as? JsonPrimitive)?.longOrNull }, g.long("count")?.toInt() ?: 0, g.flag("clock"), g.text("why").orEmpty())
    }

    /** Studio compares the photos with the whole library, so it takes a while. */
    fun seriesGuess(key: Long, serial: String): SeriesGuess = task("series", "look", ::SeriesFailed, patient) { put("device", mark(serial)); put("key", key) }.run {
        fun numbers(a: List<JsonElement>?) = a.orEmpty().mapNotNull { (it as? JsonPrimitive)?.longOrNull }
        val p = get("period") as? JsonObject
        SeriesGuess(list("pins").map { numbers(it as? JsonArray) }.filter { it.size == 2 }.associate { it[0] to it[1] }, flag("sure"), long("day"), long("until"), long("shift"), p?.run {
            Period(long("start") ?: return@run null, long("end") ?: return@run null, flag("sure"), long("guess"), long("near") ?: return@run null, numbers(list("days")),
                list("refs").mapNotNull { it as? JsonObject }.mapNotNull { r -> (r.long("id") ?: return@mapNotNull null) to r.text("why").orEmpty() })
        })
    }

    /** Studio writes the dates to the device. Returns how many were not accepted. */
    fun seriesSet(dates: Map<Long, Long>, serial: String): Int = task("series", "set", ::SeriesFailed, client) {
        put("device", mark(serial))
        put("items", buildJsonArray { dates.forEach { (id, s) -> add(buildJsonObject { put("id", id); put("s", s) }) } })
    }.long("left")?.toInt() ?: 0

    /** The dates are fine as they are, or ([on] is false) they should be offered again. */
    fun seriesKeep(ids: List<Long>, on: Boolean, serial: String) {
        task("series", if (on) "keep" else "back", ::SeriesFailed, client) { put("device", mark(serial)); put("ids", numbers(ids)) }
    }

    fun checks(serial: String): Checks = task("check", "state", ::CheckFailed, client) { put("device", mark(serial)) }.run {
        Checks(flag("ready"), long("mine")?.toInt() ?: 0, list("copies").mapNotNull { it as? JsonObject }.mapNotNull { c ->
            val n = c["n"] as? JsonObject
            Checked(c.long("id") ?: return@mapNotNull null, c.text("path").orEmpty(), c.text("phase") != null, c.text("waiting") != null, (c.long("scanned") ?: 0) > 0, c.long("finished")?.takeIf { it > 0 },
                c.text("error") != null, c.long("done") ?: 0, c.long("total") ?: 0, Checked.State.entries.associateWith { s -> n?.long(s.name.lowercase())?.toInt() ?: 0 }.filterValues { it > 0 })
        })
    }

    private fun checked(id: Long, state: Checked.State, serial: String, month: String?) = task("check", "list", ::CheckFailed, client) {
        put("device", mark(serial)); put("id", id); put("state", state.name.lowercase())
        month?.let { put("month", it) }
    }

    /** Months ("2020-05", or "none") with photos in this state and how many, the newest first. */
    fun checkMonths(id: Long, state: Checked.State, serial: String): List<Pair<String, Int>> = checked(id, state, serial, null).list("months").mapNotNull { m ->
        (m as? JsonArray)?.takeIf { it.size == 2 }?.let { ((it[0] as? JsonPrimitive)?.contentOrNull ?: return@mapNotNull null) to ((it[1] as? JsonPrimitive)?.intOrNull ?: 0) }
    }

    fun checkPhotos(id: Long, state: Checked.State, month: String, serial: String) = checked(id, state, serial, month).list("ids").mapNotNull { (it as? JsonPrimitive)?.longOrNull }

    /** What Studio offers for this person. With [learn] it starts to learn the faces that are known. */
    fun offers(person: Long, learn: Boolean, serial: String): Offers = task("person", if (learn) "learn" else "list", ::OffersFailed, client) { put("device", mark(serial)); put("person", person) }.run {
        Offers(flag("ready"), flag("busy"), text("why"), long("seen")?.toInt() ?: 0, long("of")?.toInt() ?: 0, list("faces").mapNotNull { it as? JsonObject }.mapNotNull { f ->
            Offer(f.long("id") ?: return@mapNotNull null, f.flag("sure"), f.list("odd").mapNotNull { (it as? JsonPrimitive)?.longOrNull })
        }, long("missing")?.toInt() ?: 0)
    }

    /** These faces are not the person, or ([no] is false) they may be offered again. Studio remembers it. */
    fun refuse(person: Long, faces: List<Long>, no: Boolean, serial: String) {
        task("person", if (no) "no" else "back", ::OffersFailed, client) { put("device", mark(serial)); put("person", person); put("faces", numbers(faces)) }
    }

    private fun JsonObject.decimal(key: String) = (this[key] as? JsonPrimitive)?.doubleOrNull

    private fun crop(o: JsonObject, face: Long?, count: Int = 1): Crop? {
        val (x, y, w, h) = o.list("box").mapNotNull { (it as? JsonPrimitive)?.doubleOrNull }.takeIf { it.size == 4 } ?: return null
        return Crop(face, o.long("cid") ?: return null, x, y, w, h, count)
    }

    /** Faces that probably are not who they are said to be. With [start] Studio goes through them again. */
    fun suspects(start: Boolean, serial: String): FaceCheck = task("ages", if (start) "start" else "state", ::AgesFailed, client) { put("device", mark(serial)) }.run {
        FaceCheck(flag("ready"), flag("busy"), text("why"), long("done")?.toInt() ?: 0, long("of")?.toInt() ?: 0, decimal("at") != null,
            (get("people") as? JsonObject).orEmpty().mapNotNull { (id, n) ->
                val (seen, all) = (n as? JsonArray)?.mapNotNull { (it as? JsonPrimitive)?.intOrNull }?.takeIf { it.size == 2 } ?: return@mapNotNull null
                (id.toLongOrNull() ?: return@mapNotNull null) to (seen to all)
            }.toMap(),
            list("items").mapNotNull { it as? JsonObject }.mapNotNull { x ->
                val face = x.long("face")
                fun some(key: String, face: Long? = null) = (x[key] as? JsonObject)?.let { crop(it, face) }
                Suspect(x.long("person") ?: return@mapNotNull null, face, x.list("ids").mapNotNull { (it as? JsonPrimitive)?.longOrNull }, x.long("n")?.toInt() ?: 1, x.flag("whole"), x.flag("before"),
                    x.long("other")?.takeIf { it > 0 }, x.flag("sure"), x.flag("odd"), x.decimal("looks"), some("at", face) ?: return@mapNotNull null, some("own"), some("ref"))
            }.distinctBy { it.key })
    }

    /** All faces put together under the person. */
    fun merged(person: Long, serial: String): List<Merged> = task("ages", "faces", ::AgesFailed, client) { put("device", mark(serial)); put("person", person) }.list("faces").mapNotNull { it as? JsonObject }.mapNotNull { f ->
        Merged(crop(f, f.long("f"), f.long("n")?.toInt() ?: 1) ?: return@mapNotNull null, f.long("s"), f.decimal("gap"), f.flag("odd"))
    }.distinctBy { it.key }

    /** One of the faces in every photo where it is. */
    fun mergedPhotos(person: Long, face: Long, serial: String): List<Merged> = task("ages", "photos", ::AgesFailed, client) { put("device", mark(serial)); put("person", person); put("face", face) }
        .list("photos").mapNotNull { it as? JsonObject }.mapNotNull { f -> Merged(crop(f, face) ?: return@mapNotNull null, f.long("s"), null, f.flag("odd")) }.distinctBy { it.at.photo }

    /** The person is right in these photos, or ([on] is false) they may be offered again. */
    fun rightFace(person: Long, photos: List<Long>, on: Boolean, serial: String) {
        task("ages", if (on) "fine" else "back", ::AgesFailed, client) { put("device", mark(serial)); put("person", person); put("ids", numbers(photos)) }
    }

    /** Studio moves whole [faces] on the device from one person [to] another, or only takes them away. */
    fun moveFaces(person: Long, to: Long?, faces: List<Long>, serial: String) = move(person, to, serial) { put("faces", numbers(faces)) }

    /** The same for some photos only. Without a [face] all faces of the person in them. */
    fun movePhotos(person: Long, to: Long?, face: Long?, photos: List<Long>, serial: String) = move(person, to, serial) {
        face?.let { put("face", it) }
        put("ids", numbers(photos))
    }

    private fun move(person: Long, to: Long?, serial: String, what: JsonObjectBuilder.() -> Unit): Moved = task("ages", "change", ::AgesFailed, patient) {
        put("device", mark(serial))
        put("person", person)
        put("to", to)
        what()
    }.run { Moved(long("marked")?.toInt() ?: 0, flag("late")) }

    /** Who these faces could be. While it is busy, Studio wants to be asked again with the same ones. Null when it does not know how to tell. */
    fun who(faces: List<Long>, serial: String): Guess? {
        val r = try {
            ask("who") {
                put("device", mark(serial))
                put("faces", numbers(faces.take(MOST_FACES)))
            }
        } catch (e: DeviceException) {
            if (e.status == 404) return null
            throw e
        }
        fun rows(key: String) = (r[key] as? JsonArray).orEmpty()
        return Guess(r.flag("ready"), r.flag("busy"),
            rows("people").mapNotNull { it as? JsonObject }.mapNotNull { p -> p.long("person")?.let { it to (p.text("level") == "likely") } }.take(3),
            rows("odd").mapNotNull { o -> (o as? JsonArray)?.mapNotNull { (it as? JsonPrimitive)?.longOrNull }?.takeIf { it.size >= 2 }?.let { it[0] to it[1] } }.toSet())
    }

    // ---- files that do not go to the device from the phone; Studio sends them the way that is set there ----
    /**
     * Sends the file to the computer, goes on where it ended the last time, and waits until the device lists it. [progress] counts what
     * the computer has.
     */
    fun carry(f: LocalFile, sum: String, user: Long, serial: String, stop: () -> Boolean, progress: (Long) -> Unit, pause: (Long) -> Unit = Thread::sleep): Sent = try {
        val offer = buildJsonObject {
            put("device", mark(serial))
            put("user", user)
            put("name", f.name)
            put("size", f.size)
            put("sha1", sum)
            put("taken", f.taken)    // for Studio that sends it over the web service
            put("small", f.isVideo)  // the app knows what to do with a smaller version; whether one is made is chosen in Studio
        }
        var told = post("video", offer)
        var copied = -1L
        var still = 0
        var lost = 0
        while (true) {
            if (stop()) throw Stopped()
            val from = told.long("from")
            told.long("id")?.let { id ->
                val small = (told["small"] as? JsonObject)?.let { Smaller(id, it.long("size") ?: throw StudioTrouble("copy"), it.text("sha1").orEmpty()) }
                return Sent(id, told.flag("new"), small)
            }
            told = if (told.text("failed") == "gone" && lost++ < 3) post("video", offer)
            else if (told.text("failed") == "name" && !f.isVideo && !told.flag("photos")) throw StudioTrouble("old")
            else if (told.text("failed") != null) throw StudioTrouble(told.text("failed")!!)
            else if (from != null) {
                if (from !in 0 until f.size) throw StudioTrouble("copy")
                progress(from)
                val want = minOf(PART, f.size - from).toInt()
                val part = f.open().use { it.skipFully(from); it.fill(want) }
                if (part.size != want) throw FileChanged()
                turn {
                    client.post(pairing.computer, "link/video_part", part.toRequestBody(), headers(pairing.key) + mapOf("X-Video" to told.text("key").orEmpty(), "X-From" to "$from"),
                        works, { works = it }, ::json)
                }
            } else {
                progress(f.size)
                val sent = told.long("sent") ?: throw StudioTrouble("copy")
                still = if (sent == copied && "making" !in told) still + 1 else 0      // making it smaller takes minutes
                copied = sent
                if (still > STILL) throw StudioTrouble("slow")      // it goes on without the phone, the next run finds the result
                pause(3000)
                post("video", offer)
            }
        }
        @Suppress("UNREACHABLE_CODE") throw IllegalStateException()
    } catch (e: DeviceException) {
        throw StudioTrouble(when (e.status) { 0, 503 -> StudioTrouble.OFF; 401 -> "refused_key"; 404 -> "old"; 409 -> "library"; else -> "copy" })
    }

    /**
     * Which of the [originals], given by content and size, Studio has stored in a smaller version that is still in the library, with what the
     * catalog of the device says about its content. Nothing with a Studio that does not know them.
     */
    fun smaller(originals: List<Pair<String, Long>>, user: Long, serial: String): Map<String, Pair<Smaller, String>> = originals.chunked(MOST_SMALL).flatMap { some ->
        val r = try {
            ask("small") {
                put("device", mark(serial))
                put("user", user)
                put("files", JsonArray(some.map { (sum, size) -> buildJsonObject { put("sha1", sum); put("size", size) } }))
            }
        } catch (e: DeviceException) {
            if (e.status == 404) return emptyMap() else throw e
        }
        r.list("found").mapNotNull { f ->
            val o = f as? JsonObject ?: return@mapNotNull null
            val small = Smaller(o.long("id") ?: return@mapNotNull null, o.long("size") ?: return@mapNotNull null, o.text("sha1").orEmpty())
            (o.text("original") ?: return@mapNotNull null) to (small to o.text("checksum").orEmpty())
        }
    }.toMap()

    private fun post(what: String, question: JsonObject) = turn { client.post(pairing.computer, "link/$what", question, pairing.key, works) { works = it } }

    // ---- the app itself ----
    /** The newest version that the computer has, not necessarily newer than this one. Null when it has none or is too old to offer it. */
    fun newestApp(): AppOffer? = try {
        (ask("app")["app"] as? JsonObject)?.run {
            AppOffer(long("code") ?: return@run null, text("name").orEmpty(), long("size") ?: return@run null, text("sha256") ?: return@run null, readNews(this["news"]))
        }
    } catch (e: DeviceException) {
        if (e.status == 404) null else throw e
    }

    /** Downloads the version to a file. A file that is not the promised one is deleted. */
    fun app(offer: AppOffer, to: File, stop: () -> Boolean, progress: (Float) -> Unit) {
        fetch("app_file", offer.size, to, stop, progress, { DeviceException("App: $it", 502) }) { put("sha256", offer.sha256) }
        val digest = MessageDigest.getInstance("SHA-256")
        to.inputStream().use { input ->
            val part = ByteArray(1 shl 16)
            while (true) digest.update(part, 0, input.read(part).takeIf { it >= 0 } ?: break)
        }
        if (digest.digest().hex() != offer.sha256.lowercase()) {
            to.delete()
            throw DeviceException("The downloaded app is damaged", 502)
        }
    }

    private fun fetch(path: String, size: Long, to: File, stop: () -> Boolean, progress: (Float) -> Unit, failed: (String) -> DeviceException,
                      question: JsonObjectBuilder.() -> Unit) {
        val start = to.length().takeIf { it <= size } ?: 0
        if (size > 0 && start == size) return
        val body = buildJsonObject {
            question()
            put("from", start)
        }
        client.post(pairing.computer, "link/$path", body, pairing.key, works, { works = it }) { r ->
            if (r.body.contentType()?.subtype == "json") throw failed((parse(r.body.string()) as? JsonObject)?.text("failed") ?: "failed")
            RandomAccessFile(to, "rw").use { out ->
                out.setLength(start)
                out.seek(start)
                val input = r.body.byteStream()
                val part = ByteArray(1 shl 16)
                var at = start
                while (true) {
                    if (stop()) throw Stopped()
                    val n = input.read(part)
                    if (n < 0) break
                    out.write(part, 0, n)
                    at += n
                    progress(at.toFloat() / size)
                }
            }
        }
        if (to.length() != size) throw DeviceException("The answer ended early")
    }

    private fun film(what: String, body: JsonObjectBuilder.() -> Unit): JsonObject = task("film", what, ::FilmFailed, client, body)

    /** Sending a large picture to the device takes a while. */
    private val patient by lazy { client.newBuilder().readTimeout(10, TimeUnit.MINUTES).build() }

    private fun JsonObjectBuilder.photo(id: Long, serial: String) {
        put("id", id)
        put("device", mark(serial))
    }

    private fun repair(what: String, with: OkHttpClient = client, body: JsonObjectBuilder.() -> Unit) = task("repair", what, ::RepairFailed, with, body)

    private fun task(kind: String, what: String, failed: (String) -> DeviceException, with: OkHttpClient, body: JsonObjectBuilder.() -> Unit): JsonObject {
        val r = try {
            ask(kind, with) {
                put("do", what)
                body()
            }
        } catch (e: DeviceException) {
            throw when (e.status) {
                404 -> failed("old")
                409 -> OtherLibrary()
                else -> e
            }
        }
        r.text("failed")?.let { throw failed(it) }
        return r
    }

    private fun ask(what: String, with: OkHttpClient = client, body: JsonObjectBuilder.() -> Unit = {}): JsonObject =
        turn { with.post(pairing.computer, "link/$what", buildJsonObject(body), pairing.key, works) { works = it } }

    companion object {
        private const val MOST_SMALL = 200
        private const val MOST_FACES = 400
        const val HELLO = "link/hello"
        private const val MOST_TRIPS = 300      // so many surely fit in what Studio reads

        private const val PART = 4L shl 20
        private const val STILL = 200           // ten minutes
        private const val MOST_SHOTS = 15000
        private const val MOST_MARKS = 10000
        private const val MOST_VIDEOS = 100

        /** Studio reads a question only up to a size. From a large album every other or third photo is still plenty to choose from. */
        private fun few(ids: List<Long>) = if (ids.size <= MOST_SHOTS) ids else ids.indices.step(ids.size / MOST_SHOTS + 1).map { ids[it] }

        private fun numbers(ids: Collection<Long>) = JsonArray(ids.map(::JsonPrimitive))

        private fun mark(serial: String) = MessageDigest.getInstance("SHA-256").digest(serial.toByteArray()).hex()

        /** Uses up the one-time [code] from the screen of the computer. Only the computer with the key from the code gets it. */
        fun join(computer: Computer, code: String, phone: String, serial: String): StudioPairing {
            val client = pinnedClient(PinnedKey(computer.fingerprint), 3).newBuilder().readTimeout(20, TimeUnit.SECONDS).build()
            var host: String? = null
            val r = client.post(computer, "link/pair", buildJsonObject {
                put("code", code)
                put("name", phone)
            }, null, null) { host = it }
            check(r.text("device"), serial)
            val key = r.text("key") ?: throw DeviceException("No key", 502)
            return StudioPairing(computer.copy(hosts = listOfNotNull(host) + (computer.hosts - setOfNotNull(host))), key)
        }

        private fun check(device: String?, serial: String) {
            if (device.isNullOrEmpty() || serial.isEmpty()) return      // one of the sides does not know, nothing to compare
            if (device != mark(serial)) throw OtherLibrary()
        }
    }
}

private fun JsonObject.list(key: String): List<JsonElement> = this[key] as? JsonArray ?: emptyList()

private fun JsonObject.flag(key: String) = (this[key] as? JsonPrimitive)?.booleanOrNull == true

private val JSON = "application/json".toMediaType()

/** Only a computer that does not answer is replaced by its next address; an answer, even a refusal, is final. */
private fun OkHttpClient.post(computer: Computer, path: String, body: JsonObject, key: String?, first: String?, answered: (String) -> Unit): JsonObject =
    post(computer, path, body, key, first, answered, ::json)

private fun json(r: Response) = parse(r.body.string()) as? JsonObject ?: throw DeviceException("HTTP ${r.code}", 502)

private fun headers(key: String?) = if (key == null) emptyMap() else mapOf("Authorization" to "Bearer $key")

private fun <T> OkHttpClient.post(computer: Computer, path: String, body: JsonObject, key: String?, first: String?, answered: (String) -> Unit,
                                  read: (Response) -> T): T =
    post(computer, path, body.toString().toRequestBody(JSON), headers(key), first, answered, read)

private fun <T> OkHttpClient.post(computer: Computer, path: String, body: RequestBody, headers: Map<String, String>, first: String?, answered: (String) -> Unit,
                                  read: (Response) -> T): T {
    var silent: IOException? = null
    for (host in listOfNotNull(first) + (computer.hosts - setOfNotNull(first))) {
        try {
            val url = HttpUrl.Builder().scheme("https").host(host).port(computer.port).addPathSegments(path).build()
            val request = Request.Builder().url(url).post(body).apply { headers.forEach { (k, v) -> header(k, v) } }.build()
            newCall(request).execute().use { r ->
                answered(host)
                if (!r.isSuccessful) throw DeviceException("HTTP ${r.code}", r.code)
                return read(r)
            }
        } catch (e: DeviceException) {
            throw e
        } catch (e: IOException) {
            silent = e
        } catch (e: IllegalArgumentException) {
            silent = IOException(e)
        }
    }
    throw DeviceException("No answer", cause = silent)
}
