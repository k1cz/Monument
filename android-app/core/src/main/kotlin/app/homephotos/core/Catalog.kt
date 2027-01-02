package app.homephotos.core

import java.time.LocalDate
import java.util.concurrent.ConcurrentHashMap
import kotlinx.serialization.json.JsonArray
import kotlinx.serialization.json.JsonNull
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.contentOrNull
import kotlinx.serialization.json.doubleOrNull
import kotlinx.serialization.json.longOrNull
import kotlin.math.abs

/**
 * [ratio] is width to height, kept within limits so that a panorama stays visible in a row. [local] is there only for a photo of the
 * phone that is not on the device, see [together].
 */
data class Item(val id: Long, val shot: Long?, val video: Boolean, val seconds: Long, val name: String, val version: Long,
                val favorite: Boolean, val mine: Boolean, val ratio: Float = 1f, val local: Local? = null,
                /** Known to have a short video inside, see [Motions]. */
                val moving: Boolean = false) {
    val date: LocalDate? get() = shot?.let { LocalDate.ofEpochDay(Math.floorDiv(it, 86400L)) }
}

/** Items in the trash and how much room they take. [replaced] are originals of videos whose smaller version is in the library, [last] those whose version is not. */
class LastLook(val ids: List<Long>, val size: Long, val replaced: List<String>, val last: List<String>)

data class Album(val id: Long, val name: String, val count: Long, val cover: Long?, val mine: Boolean)
data class User(val name: String, val count: Long, val mine: Boolean)
/** [version] changes with the photo that stands for the person, [guessed] is the number of faces waiting for a yes or no. */
data class Person(val id: Long, val name: String, val count: Long, val version: Long = 0, val guessed: Int = 0)
/**
 * Similar faces the device put together, with one photo as a sample. The box is in parts of its width and height. When the only photos
 * with the face are [edited], the box may be somewhere else now, [Faces] knows where.
 */
class Face(val id: Long, val sample: Item, val box: Box, val count: Int, val edited: Boolean)

/** Faces that belong to nobody: not put anywhere by the device, refused by the user, or put aside as unknown. */
enum class Loose { FREE, REFUSED, UNKNOWN, THROWN }

/** What there is to do with faces: groups without a name, guesses about named people, and single faces. */
class FaceWork(val groups: List<Person>, val checks: List<Person>, val loose: Map<Loose, Int>)

/** Who is in which photo: people the device is sure about, and those the user added. */
internal const val WHO = "(SELECT fc.content_id photo, f.person_id person FROM c_facecontent fc JOIN c_face f ON f.id=fc.face_id WHERE f.status=1 " +
    "UNION SELECT photo, person FROM b_who WHERE live=1)"

data class Details(val name: String, val size: Long, val width: Long, val height: Long, val shot: Long?, val stored: Long?,
                   val owner: String?, val camera: String?, val albums: List<String>, val people: List<String>, val aperture: Double?, val exposure: Double?,
                   val focal: Double?, val iso: Long?)

/** Which photos to show. */
sealed interface Shelf {
    data object Library : Shelf
    data object Favorites : Shelf
    data object Trash : Shelf
    data class InAlbum(val id: Long) : Shelf
    data class OfPerson(val id: Long) : Shelf

    /** Ordered by time of taking, so months and days make sense. */
    val dated get() = this != Trash && (this as? Picked)?.ranked != true

    // these are worked out by Library
    data class Matching(val filter: Filter) : Shelf
    data class Memories(val day: LocalDate) : Shelf
    data class OfTrip(val id: Long) : Shelf

    /** Photos somebody else found, narrowed by [filter] and [years]. With [ranked] they stay in the given order, at most [MOST] of them. */
    data class Picked(val ids: List<Long>, val filter: Filter, val years: Set<Int> = emptySet(), val ranked: Boolean = false) : Shelf {
        companion object {
            const val MOST = 300
        }
    }
}

/**
 * Local copy of the device's catalog. The device gives out no list of photos, only a numbered log of changes to its
 * tables, so the copy is built by replaying the log. Every page is stored together with its number: an interrupted first
 * download goes on where it stopped.
 */
class Catalog(internal val db: Db, private val clid: String) {
    /** People the device did not see. */
    val marks = PersonMarks(db)

    /** Faces the user does not want to be asked about. */
    val hidden = HiddenFaces(db)

    val births = Births(db)

    init {
        db.exec("CREATE TABLE IF NOT EXISTS meta(name TEXT PRIMARY KEY, value INTEGER)")
        for ((table, columns) in TABLES) {
            val extra = if (table == "content") ", shot INTEGER, rv INTEGER NOT NULL DEFAULT 0" else ""
            db.exec("CREATE TABLE IF NOT EXISTS c_$table(id INTEGER PRIMARY KEY, ${columns.joinToString()}$extra)")
        }
        if (meta("layout") < LAYOUT) {
            for ((table, columns) in ADDED) {
                val now = db.query("SELECT name FROM pragma_table_info('c_$table')") { it.text(0) }
                columns.filter { it !in now }.forEach { db.exec("ALTER TABLE c_$table ADD COLUMN $it") }
            }
            // A copy made by an older version lacks what it did not know about. The log has to be read once more for that.
            if (meta("tid") > 0) setMeta("refill", 1)
            setMeta("layout", LAYOUT)
        }
        if (db.query("SELECT name FROM pragma_table_info('c_person')") { it.text(0) }.none { it == "rv" }) {
            db.exec("ALTER TABLE c_person ADD COLUMN rv INTEGER NOT NULL DEFAULT 0")
        }
        db.exec("CREATE TABLE IF NOT EXISTS b_motion(id INTEGER PRIMARY KEY, sum TEXT NOT NULL, moving INTEGER NOT NULL)")
        db.exec("CREATE TABLE IF NOT EXISTS b_log(id INTEGER PRIMARY KEY, sum TEXT NOT NULL, log INTEGER NOT NULL)")
        db.exec("CREATE INDEX IF NOT EXISTS c_shot ON c_content(shot DESC, id DESC)")
        db.exec("CREATE INDEX IF NOT EXISTS c_sum ON c_content(checksum)")
        db.exec("CREATE INDEX IF NOT EXISTS c_size ON c_content(filesize)")
        db.exec("CREATE INDEX IF NOT EXISTS c_name ON c_content(filename)")
        db.exec("CREATE INDEX IF NOT EXISTS c_ac ON c_albumcontent(album_id)")
        db.exec("CREATE INDEX IF NOT EXISTS c_fv ON c_fave(content_id)")
        db.exec("CREATE INDEX IF NOT EXISTS c_fc ON c_facecontent(face_id)")
        db.exec("CREATE INDEX IF NOT EXISTS c_fcc ON c_facecontent(content_id)")
        db.exec("CREATE INDEX IF NOT EXISTS c_tc ON c_tagcontent(content_id)")
        db.exec("CREATE INDEX IF NOT EXISTS c_fp ON c_face(person_id)")
    }

    private fun meta(name: String) = db.long("SELECT value FROM meta WHERE name=?", name) ?: 0
    private fun setMeta(name: String, value: Long) = db.exec("INSERT OR REPLACE INTO meta VALUES(?,?)", name, value)

    /** False until the whole log was read once. Before that nothing can be said about what is missing on the device. */
    val complete get() = meta("complete") == 1L

    /** False while places, things in photos and details of the camera are still being added to an older copy. */
    val detailed get() = meta("refill") == 0L

    /** Changes with every change of the copy. */
    internal val stamp: List<Any?> get() = listOf(meta("tid"), meta("refill"), resets, marks.stamp, hidden.stamp)

    /** Grows when the device was reset and its numbering started again. */
    val resets get() = meta("resets")

    /** The user these credentials belong to. */
    val me: Long? get() = db.long("SELECT user_id FROM c_client WHERE id=?", clid.toLongOrNull() ?: -1)

    /** Catches up with the device; true when something changed. */
    @Synchronized
    fun sync(device: Device, progress: (Long, Long) -> Unit = { _, _ -> }): Boolean {
        val target = (device.get("events") as? JsonObject)?.long("lastTransactionId")
            ?: throw DeviceException("Unexpected answer")
        var changed = false
        if (meta("tid") > target) {     // the device was reset
            db.tx {
                TABLES.keys.forEach { db.exec("DELETE FROM c_$it") }
                setMeta("tid", 0)
                setMeta("complete", 0)
                setMeta("refill", 0)
                setMeta("resets", resets + 1)
            }
            changed = true
        }
        while (true) {
            val last = meta("tid")
            progress(last, target)
            if (last >= target) break
            val page = device.get("transactions?since=${last + 1}") as? JsonArray ?: throw DeviceException("Unexpected answer")
            db.tx {
                page.forEach { apply(it as JsonObject) }
                val next = page.maxOfOrNull { (it as JsonObject).long("tid") ?: 0 } ?: target
                if (next <= last) throw DeviceException("The list of changes does not move on")
                setMeta("tid", next)
            }
            changed = true
        }
        if (!complete) setMeta("complete", 1)
        return changed
    }

    /**
     * Reads the log once more and takes from it only what an older copy lacks, page by page, so that it can go on another day.
     * Everything else stays as it is and the backup can run on. It ends when it catches up with [sync].
     */
    fun refill(device: Device, stop: () -> Boolean, progress: (Long, Long) -> Unit = { _, _ -> }) {
        while (!detailed && !stop()) {
            val last = meta("refill") - 1
            val target = meta("tid")
            progress(last, target)
            if (last >= target) return setMeta("refill", 0)
            val page = device.get("transactions?since=${last + 1}") as? JsonArray ?: throw DeviceException("Unexpected answer")
            synchronized(this) {
                if (meta("refill") != last + 1) return      // the device was reset in the meantime
                db.tx {
                    page.forEach { add(it as JsonObject) }
                    val next = page.maxOfOrNull { (it as JsonObject).long("tid") ?: 0 } ?: target
                    if (next <= last) throw DeviceException("The list of changes does not move on")
                    setMeta("refill", next + 1)
                }
            }
        }
    }

    private fun add(tx: JsonObject) {
        val table = tx.text("table")?.lowercase() ?: return
        val columns = ADDED[table] ?: return
        if (columns == TABLES[table]) return apply(tx)      // the whole table is new
        val kind = tx.long("type") ?: UPSERT
        val none = columns.joinToString { "$it=NULL" }
        if (kind == DELETE_ALL) return db.exec("UPDATE c_$table SET $none")
        for (row in tx["rows"] as? JsonArray ?: return) {
            val id = (row as? JsonObject)?.long("id") ?: continue
            if (kind == DELETE) db.exec("UPDATE c_$table SET $none WHERE id=?", id)
            else if (kind == UPSERT) {
                val now = columns.filter { it in row }
                if (now.isNotEmpty()) db.exec("UPDATE c_$table SET ${now.joinToString { "$it=?" }} WHERE id=?",
                    *now.map { value(row.getValue(it) as? JsonPrimitive) }.toTypedArray(), id)
            }
        }
    }

    private fun apply(tx: JsonObject) {
        val table = tx.text("table")?.lowercase() ?: return
        val columns = TABLES[table] ?: return
        val kind = tx.long("type") ?: UPSERT
        if (kind == DELETE_ALL) return db.exec("DELETE FROM c_$table")
        for (row in tx["rows"] as? JsonArray ?: return) {
            val id = (row as? JsonObject)?.long("id") ?: continue
            when (kind) {
                DELETE -> db.exec("DELETE FROM c_$table WHERE id=?", id)
                PICTURE -> if (table == "content" || table == "person") db.exec("UPDATE c_$table SET rv=? WHERE id=?", tx.long("tid"), id)
                UPSERT -> {
                    // A change carries only the columns that changed.
                    db.exec("INSERT OR IGNORE INTO c_$table(id) VALUES(?)", id)
                    val now = columns.filter { it in row }
                    if (now.isNotEmpty()) {
                        db.exec("UPDATE c_$table SET ${now.joinToString { "$it=?" }} WHERE id=?",
                            *now.map { value(row.getValue(it) as? JsonPrimitive) }.toTypedArray(), id)
                    }
                    if (table == "content" && now.any { it in DATED }) place(id)
                }
            }
        }
    }

    private fun value(v: JsonPrimitive?): Any? = when {
        v == null || v is JsonNull -> null
        v.isString -> v.contentOrNull
        else -> v.longOrNull ?: v.doubleOrNull ?: if (v.content == "true") 1L else 0L
    }

    private fun place(id: Long) {
        val shot = db.query("SELECT taken_at, taken, tzo, filename FROM c_content WHERE id=?", id) {
            Dates.shot(it.long(0) ?: 0, it.text(1), it.long(2) ?: 0, it.text(3))
        }.first()
        db.exec("UPDATE c_content SET shot=? WHERE id=?", shot, id)
    }

    // ---- views ----
    fun items(shelf: Shelf): List<Item> {
        val mine = me ?: -1
        val (where, arg) = when (shelf) {
            Shelf.Library -> "c.deleted_at IS NULL" to null
            Shelf.Favorites -> "c.deleted_at IS NULL AND f.id IS NOT NULL" to null
            Shelf.Trash -> "c.deleted_at IS NOT NULL AND c.user_id=$mine" to null
            is Shelf.InAlbum -> "c.deleted_at IS NULL AND c.id IN (SELECT content_id FROM c_albumcontent WHERE album_id=?)" to shelf.id
            is Shelf.OfPerson -> "c.deleted_at IS NULL AND c.id IN ($OF_PERSON)" to shelf.id
            is Shelf.Matching, is Shelf.Memories, is Shelf.OfTrip, is Shelf.Picked -> error("A question for Library")
        }
        val order = if (shelf == Shelf.Trash) "c.deleted_at DESC, c.id DESC" else "c.shot IS NULL, c.shot DESC, c.id DESC"
        return select(where, arg, order)
    }

    private fun select(where: String, arg: Any?, order: String): List<Item> {
        val mine = me ?: -1
        // GROUP BY: a photo must appear once even if the device lists a favorite twice
        return db.query("SELECT c.id, c.shot, c.type, c.duration, c.filename, c.rv, f.id, c.user_id, c.width, c.height, m.moving FROM c_content c " +
            "LEFT JOIN c_fave f ON f.content_id=c.id AND f.user_id=$mine LEFT JOIN b_motion m ON m.id=c.id AND m.sum=COALESCE(c.checksum,'') WHERE c.type>0 AND $where GROUP BY c.id ORDER BY $order",
            *listOfNotNull(arg).toTypedArray()) {
            Item(it.long(0)!!, it.long(1), it.long(2) == 2L, it.long(3) ?: 0, it.text(4).orEmpty(), it.long(5) ?: 0,
                it.long(6) != null, it.long(7) == mine, ratio(it.long(8) ?: 0, it.long(9) ?: 0), moving = it.long(10) == 1L)
        }
    }

    private fun ratio(width: Long, height: Long) =
        if (width > 0 && height > 0) (width.toFloat() / height).coerceIn(0.5f, 2.5f) else 1f

    fun albums(): List<Album> = db.query(
        "SELECT a.id, a.name, COUNT(DISTINCT c.id), MAX(CASE WHEN c.id=a.cover_photo_id THEN c.id END), MAX(c.id), a.user_id " +
            "FROM c_album a LEFT JOIN c_albumcontent ac ON ac.album_id=a.id " +
            "LEFT JOIN c_content c ON c.id=ac.content_id AND c.type>0 AND c.deleted_at IS NULL " +
            "WHERE COALESCE(a.hidden,0)=0 GROUP BY a.id ORDER BY a.created_at DESC, a.id DESC") {
        Album(it.long(0)!!, it.text(1).orEmpty(), it.long(2) ?: 0, it.long(3) ?: it.long(4), it.long(5) == me)
    }

    /** Named people with at least one sure photo. */
    fun people(): List<Person> = db.query(
        "SELECT p.id, p.name, COUNT(DISTINCT c.id) n, p.rv, (SELECT COUNT(*) FROM c_face g WHERE g.person_id=+p.id AND g.status=0 AND $OFFERED AND NOT $ASIDE AND EXISTS " +
            "($LIVE_FACE)) FROM c_person p JOIN $WHO w ON w.person=p.id " +
            "JOIN c_content c ON c.id=w.photo AND c.type>0 AND c.deleted_at IS NULL " +
            "WHERE p.name<>'' GROUP BY p.id ORDER BY n DESC, p.name") {
        Person(it.long(0)!!, it.text(1).orEmpty(), it.long(2) ?: 0, it.long(3) ?: 0, (it.long(4) ?: 0).toInt())
    }

    /** Named people about whom the device guesses, from those with the most faces to check. Nobody has to be sure about any of their photos yet. */
    fun checks(): List<Person> {
        val sure = people().associateBy { it.id }
        return db.query("SELECT p.id, p.name, p.rv, COUNT(*) FROM c_person p JOIN c_face g ON g.person_id=+p.id AND g.status=0 AND EXISTS ($LIVE_FACE) AND $OFFERED AND NOT $ASIDE " +
                "WHERE p.name<>'' GROUP BY p.id ORDER BY 4 DESC, p.name") {
            Person(it.long(0)!!, it.text(1).orEmpty(), sure[it.long(0)!!]?.count ?: 0, it.long(2) ?: 0, (it.long(3) ?: 0).toInt())
        }
    }

    /**
     * Similar faces that nobody has named yet, from the group in the most photos. A group is [unknown] when most of its faces were put aside,
     * a few new photos do not bring it back. Faces that were thrown away do not count at all.
     */
    fun groups(unknown: Boolean = false): List<Person> {
        class Group(val version: Long) {
            /** Photos of each face, and whether it was put aside. */
            val faces = HashMap<Pair<Long, Boolean>, HashSet<Long>>()
            val aside get() = 2 * faces.count { it.key.second } >= faces.size
        }
        val found = LinkedHashMap<Long, Group>()
        db.query("SELECT p.id, p.rv, g.id, fc.content_id, $ASIDE FROM c_person p " +
                "JOIN c_face g ON g.person_id=+p.id AND g.status IN (0,1) JOIN c_facecontent fc ON fc.face_id=+g.id " +
                "JOIN c_content c ON c.id=fc.content_id AND c.type>0 AND c.deleted_at IS NULL WHERE COALESCE(p.name,'')='' AND NOT $AWAY") {
            found.getOrPut(it.long(0)!!) { Group(it.long(1) ?: 0) }.faces.getOrPut(it.long(2)!! to (it.long(4) == 1L)) { HashSet() } += it.long(3)!!
        }
        return found.filterValues { it.aside == unknown }
            .map { (id, g) -> Person(id, "", g.faces.filterKeys { unknown || !it.second }.values.flatten().distinct().size.toLong(), g.version) }
            .sortedWith(compareBy({ -it.count }, { it.id }))
    }

    fun faceWork() = FaceWork(groups(), checks(), looseCounts())

    fun looseCounts(): Map<Loose, Int> = Loose.entries.associateWith { kind ->
        (db.long("SELECT COUNT(*) FROM c_face g WHERE ${LOOSE.getValue(kind)} AND EXISTS ($LIVE_FACE)") ?: 0).toInt()
    }

    /** Faces the device only thinks belong to the person, from the most frequent. For a group without a name all its faces. Of those put
     * aside only the unknown ones are shown, and only when asked for with [unknown]. */
    fun guesses(person: Long, unknown: Boolean = false): List<Face> = faces("g.person_id=? AND $OFFERED AND NOT ${if (unknown) AWAY else ASIDE} AND (g.status=0 OR g.status=1 AND EXISTS (SELECT 1 FROM c_person n " +
        "WHERE n.id=g.person_id AND COALESCE(n.name,'')=''))", person)

    /** Those of [ids] that still belong to nobody and were not refused for the [person], in the same order. */
    fun offered(person: Long, ids: List<Long>): List<Face> = if (ids.isEmpty()) emptyList() else
        faces("g.id IN (${ids.joinToString()}) AND (g.status<>1 OR $GROUPED) AND NOT $ASIDE AND NOT EXISTS (SELECT 1 FROM b_hidden o WHERE o.face=g.id AND o.person=? AND o.live=1)", person)
            .associateBy { it.id }.let { found -> ids.mapNotNull(found::get) }

    /** Faces of the group that were put aside. */
    internal fun aside(group: Long): List<Long> = db.query("SELECT g.id FROM c_face g WHERE g.person_id=? AND $ASIDE", group) { it.long(0)!! }

    /** Single faces, from those in the most photos. */
    fun loose(kind: Loose): List<Face> = faces(LOOSE.getValue(kind))

    /** These faces in every photo where they are, from the newest: the device takes a face as a whole, but it may have mixed more people up. */
    fun places(faces: Collection<Long>): List<Face> = if (faces.isEmpty()) emptyList() else
        shown(spots("g.id IN (${faces.joinToString()})").distinctBy { it.face to it.photo }.map { it to 1 }).sortedWith(compareBy({ -(it.sample.shot ?: 0) }, { it.sample.id }))

    /** A face that is surely the person's, from about the time of [shot]: children change quickly. Of more faces from one time the largest. */
    fun near(person: Long, shot: Long?): Face? {
        val at = db.query("SELECT fc.content_id, c.shot, fc.width*fc.height FROM c_face g JOIN c_facecontent fc ON fc.face_id=+g.id JOIN c_content c ON c.id=fc.content_id " +
            "AND c.type>0 AND c.deleted_at IS NULL WHERE g.person_id=? AND g.status=1 AND (? IS NULL OR c.shot IS NOT NULL) ORDER BY ABS(COALESCE(c.shot-?,0)), c.edited LIMIT 30", person, shot, shot) {
            Triple(it.long(0)!!, it.long(1), it.double(2) ?: 0.0)
        }
        fun away(t: Long?) = if (t == null || shot == null) 0L else Math.abs(t - shot)
        val photo = at.filter { away(it.second) <= away(at[0].second) + 60 * 86_400L }.maxByOrNull { it.third }?.first ?: return null
        return shown(spots("g.person_id=? AND g.status=1 AND fc.content_id=?", person, photo).take(1).map { it to 1 }).firstOrNull()
    }

    /** Who in the photo has a birthday, by name. */
    fun born(photo: Long): Map<String, LocalDate> = births.days().let { days ->
        if (days.isEmpty()) emptyMap() else db.query("SELECT DISTINCT p.id, p.name FROM $WHO w JOIN c_person p ON p.id=w.person WHERE w.photo=? AND p.name<>''", photo) { it.long(0)!! to it.text(1)!! }
            .mapNotNull { (id, name) -> days[id]?.let { name to it } }.toMap()
    }

    /** Faces as Studio tells about them. A photo that is not here any more is left out. */
    fun crops(all: Collection<Crop>): Map<Crop, Face> = all.distinct().let { some ->
        val edited = some.map { it.photo }.distinct().chunked(500).flatMap { ids -> db.query("SELECT id FROM c_content WHERE edited<>0 AND id IN (${ids.joinToString()})") { it.long(0)!! } }.toSet()
        // without a number the face still has to differ from the others
        val faces = shown(some.map { c -> Spot(c.face ?: -c.photo, c.photo, c.x, c.y, c.width, c.height, c.photo in edited) to c.count }).associateBy { it.id to it.sample.id }
        some.mapNotNull { c -> faces[(c.face ?: -c.photo) to c.photo]?.let { c to it } }.toMap()
    }

    private class Spot(val face: Long, val photo: Long, val x: Double, val y: Double, val width: Double, val height: Double, val edited: Boolean)

    private fun spots(where: String, vararg args: Any?): List<Spot> =
        db.query("SELECT g.id, fc.content_id, fc.posx, fc.posy, fc.width, fc.height, c.edited FROM c_face g JOIN c_facecontent fc ON fc.face_id=+g.id " +
            "JOIN c_content c ON c.id=fc.content_id AND c.type>0 AND c.deleted_at IS NULL WHERE $where", *args) {
            Spot(it.long(0)!!, it.long(1)!!, it.double(2) ?: 0.0, it.double(3) ?: 0.0, it.double(4) ?: 0.0, it.double(5) ?: 0.0, (it.long(6) ?: 0) != 0L)
        }

    private fun faces(where: String, vararg args: Any?): List<Face> = shown(spots(where, *args).groupBy { it.face }.values.map { all ->
        // in a turned photo the face may be elsewhere
        all.maxWith(compareBy({ !it.edited }, { it.width * it.height })) to all.distinctBy { it.photo }.size
    }).sortedWith(compareBy({ -it.count }, { it.id }))

    /** The best place of each face with the number of its photos. */
    private fun shown(found: List<Pair<Spot, Int>>): List<Face> {
        val photos = found.map { it.first.photo }.distinct().chunked(500).flatMap { some ->
            select("c.deleted_at IS NULL AND c.id IN (${some.joinToString()})", null, "c.id")
        }.associateBy { it.id }
        return found.mapNotNull { (best, count) ->
            fun part(v: Double) = (v / 10_000).toFloat()
            photos[best.photo]?.let { Face(best.face, it, Box(part(best.x), part(best.y), part(best.width), part(best.height)), count, best.edited) }
        }
    }

    /** The device draws another picture of the person under the same address. */
    internal fun redrawn(person: Long) = db.exec("UPDATE c_person SET rv=rv+1 WHERE id=?", person)

    /** People with the same name written in any case, without [id]. */
    fun namesakes(id: Long, name: String): List<Person> = people().filter { it.id != id && it.name.equals(name, ignoreCase = true) }

    /** Who has this name on the device, also when nothing is sure about them yet. The device wants every name only once. */
    internal fun nameTaken(name: String, except: Long = -1): Long? = db.query("SELECT id, name FROM c_person WHERE name<>'' AND id<>?", except) { it.long(0)!! to it.text(1)!! }
        .firstOrNull { it.second.equals(name, ignoreCase = true) }?.first

    internal fun personName(id: Long): String? = db.query("SELECT name FROM c_person WHERE id=?", id) { it.text(0).orEmpty() }.firstOrNull()

    /** Photos of these where the device itself sees the person, even if it only guesses. */
    internal fun seen(person: Long, photos: Collection<Long>): List<Long> = db.query("SELECT DISTINCT fc.content_id FROM c_facecontent fc " +
        "JOIN c_face f ON f.id=fc.face_id WHERE f.person_id=? AND f.status IN (0,1)", person) { it.long(0)!! }.toHashSet().let { all -> photos.filter { it in all } }

    /** People who are in the photo only because the user said so. */
    fun marked(photo: Long): List<Pair<Long, String>> = db.query("SELECT p.id, p.name FROM b_who m JOIN c_person p ON p.id=m.person WHERE m.photo=? AND m.live=1 " +
        "AND p.name<>'' AND NOT EXISTS (SELECT 1 FROM c_facecontent fc JOIN c_face f ON f.id=fc.face_id WHERE fc.content_id=m.photo AND f.person_id=p.id " +
        "AND f.status=1) ORDER BY p.name", photo) { it.long(0)!! to it.text(1)!! }

    /** Faces surely of the person, without those in [except]. */
    internal fun confirmed(person: Long, except: Collection<Long>): List<Long> =
        db.query("SELECT id FROM c_face WHERE person_id=? AND status=1 ORDER BY id", person) { it.long(0)!! }.filter { it !in except }

    /** The photo with the largest of the faces. */
    internal fun photoOf(faces: Collection<Long>): Long? = db.long("SELECT fc.content_id FROM c_facecontent fc JOIN c_content c ON c.id=fc.content_id AND c.type=1 " +
        "AND c.deleted_at IS NULL WHERE fc.face_id IN (${faces.joinToString()}) ORDER BY fc.width*fc.height DESC LIMIT 1")

    /** Faces the device gives to these people, confirmed or only guessed. */
    internal fun faces(people: Collection<Long>): List<Long> = people.flatMap { p ->
        db.query("SELECT id FROM c_face WHERE person_id=? AND status IN (0,1) ORDER BY id", p) { it.long(0)!! }
    }

    /** Grows with every new picture the device draws. */
    internal fun version(id: Long): Long = db.long("SELECT rv FROM c_content WHERE id=?", id) ?: 0

    /** The wall time stored on the device; null when it has none and the date is at best read from the name. */
    fun taken(id: Long): Long? = db.query("SELECT shot, taken_at FROM c_content WHERE id=?", id) { r ->
        r.long(0)?.takeIf { (r.long(1) ?: 0) > 86_400 }
    }.firstOrNull()

    /** The photo as it is now; null when it is no longer in the library. */
    fun item(id: Long): Item? = select("c.deleted_at IS NULL AND c.id=?", id, "c.id").firstOrNull()

    fun users(): List<User> = db.query("SELECT u.name, COUNT(c.id), u.id=? FROM c_user u LEFT JOIN c_content c ON c.user_id=u.id AND c.type>0 " +
            "AND c.deleted_at IS NULL GROUP BY u.id ORDER BY 2 DESC", me) {
        User(it.text(0).orEmpty(), it.long(1) ?: 0, it.long(2) == 1L)
    }

    /** Those of the photos in which somebody with a name was recognized or marked. The others need not be without people. */
    fun withPeople(ids: Collection<Long>): Set<Long> = ids.chunked(500).flatMapTo(HashSet()) { some ->
        db.query("SELECT DISTINCT w.photo FROM $WHO w JOIN c_person p ON p.id=w.person WHERE p.name<>'' AND w.photo IN (${some.joinToString()})") { it.long(0)!! }
    }

    /** Which of these are in the user's own trash right now. */
    fun inTrash(ids: Collection<Long>): List<Long> = db.query("SELECT id FROM c_content WHERE type>0 AND deleted_at IS NOT NULL AND user_id=?", me ?: -1) { it.long(0)!! }
        .toSet().let { there -> ids.distinct().filter { it in there } }

    /** What would be lost by deleting these from the trash for good. */
    fun lastLook(ids: Collection<Long>): LastLook {
        val chosen = inTrash(ids).toSet()
        class File(val id: Long, val name: String, val size: Long, val seconds: Long, val video: Boolean, val live: Boolean)
        val all = db.query("SELECT id, filename, filesize, duration, type, deleted_at FROM c_content WHERE type>0 AND user_id=? AND (deleted_at IS NOT NULL OR type=2)", me ?: -1) {
            File(it.long(0)!!, it.text(1).orEmpty(), it.long(2) ?: 0, it.long(3) ?: 0, it.long(4) == 2L, it.long(5) == null)
        }
        // Studio names a smaller video after its original
        val smaller = all.filter { it.video && it.name.substringBeforeLast('.').endsWith(SMALLER) }.groupBy { it.name.substringBeforeLast('.').removeSuffix(SMALLER) }
        val gone = all.filter { it.id in chosen }
        val replaced = gone.filter { it.video }.mapNotNull { f ->
            smaller[f.name.substringBeforeLast('.')]?.filter { abs(it.seconds - f.seconds) <= 1 }?.takeIf { it.isNotEmpty() }?.let { new -> f.name to new.any { it.live } }
        }
        return LastLook(gone.map { it.id }, gone.sumOf { it.size }, replaced.filter { it.second }.map { it.first }, replaced.filter { !it.second }.map { it.first })
    }

    fun details(id: Long): Details? {
        val albums = db.query("SELECT DISTINCT a.name FROM c_album a JOIN c_albumcontent ac ON ac.album_id=a.id " +
            "WHERE ac.content_id=? AND COALESCE(a.hidden,0)=0 ORDER BY a.name", id) { it.text(0).orEmpty() }
        val people = db.query("SELECT DISTINCT p.name FROM $WHO w JOIN c_person p ON p.id=w.person WHERE w.photo=? AND p.name<>'' " +
            "ORDER BY p.name", id) { it.text(0)!! }
        return db.query("SELECT c.filename, c.filesize, c.width, c.height, c.shot, c.stored_at, u.name, " +
            "COALESCE(k.display_name, k.model), c.aperture, c.exposure_time, c.focal_length, c.iso FROM c_content c LEFT JOIN c_user u ON u.id=c.user_id " +
            "LEFT JOIN c_camera k ON k.id=c.camera_id WHERE c.id=?", id) {
            Details(it.text(0).orEmpty(), it.long(1) ?: 0, it.long(2) ?: 0, it.long(3) ?: 0, it.long(4), it.long(5),
                it.text(6), it.text(7), albums, people, it.double(8), it.double(9), it.double(10), it.long(11))
        }.firstOrNull()
    }

    // ---- questions of the backup; only own photos count, a copy at somebody else is not a backup ----
    internal data class Stored(val id: Long, val trashed: Boolean, val dated: Boolean, val checksum: String, val video: Boolean, val edited: Boolean, val size: Long,
                               private val taken: Long = 0, private val stored: Long = 0) {
        /**
         * Whether the device lacks the date the phone knows. To a file without a date inside, when nobody told it, it may also give the time
         * it got the file; times may differ by a time zone.
         */
        fun misses(known: Long) = !dated || stored > 0 && taken > stored - DAY && known < stored - 2 * DAY
    }

    /** Turned from here, though the device may not have said so in its log yet. */
    internal val turned: MutableSet<Long> = ConcurrentHashMap.newKeySet()

    /**
     * Whether another date would harm the photo. After a photo was turned and then got a date, the device handed out the turned copy without
     * EXIF in place of the original, so changed photos keep the date they have.
     */
    fun dateHeld(id: Long) = byId(id)?.edited == true

    /** The highest number of an item, whoever it belongs to. */
    internal fun top() = db.long("SELECT MAX(id) FROM c_content") ?: 0

    internal fun bySum(sum: String): Stored? = stored("checksum=?", sum).minByOrNull { it.trashed }
    internal fun bySize(size: Long): List<Stored> = stored("filesize=?", size)
    internal fun byId(id: Long): Stored? = stored("id=?", id).firstOrNull()

    internal fun named(name: String) = db.long("SELECT 1 FROM c_content WHERE filename=? AND type>0 AND deleted_at IS NULL AND user_id=?", name, me) != null

    private fun stored(where: String, arg: Any) = db.query(
        "SELECT id, deleted_at, taken_at, checksum, type, edited, filesize, stored_at FROM c_content WHERE type>0 AND user_id=? AND $where", me, arg) {
        Stored(it.long(0)!!, it.long(1) != null, (it.long(2) ?: 0) > 0, it.text(3).orEmpty(), it.long(4) == 2L,
            (it.long(5) ?: 0) != 0L || it.long(0) in turned, it.long(6) ?: 0, it.long(2) ?: 0, it.long(7) ?: 0)
    }

    private companion object {
        const val SMALLER = "_komprese"
        const val UPSERT = 10L
        const val PICTURE = 11L
        const val DELETE = 20L
        const val DELETE_ALL = 21L
        // Columns of the copy have no type. Without the plus SQLite would turn their values into numbers first, and so not use the index: with
        // a real library that took most of a minute instead of a few milliseconds.
        const val LIVE_FACE = "SELECT 1 FROM c_facecontent h JOIN c_content d ON d.id=h.content_id AND d.type>0 AND d.deleted_at IS NULL WHERE h.face_id=+g.id"
        const val ASIDE = "EXISTS (SELECT 1 FROM b_hidden b WHERE b.face=g.id AND b.person=0 AND b.live=1)"
        const val AWAY = "($ASIDE AND EXISTS (SELECT 1 FROM b_thrown t WHERE t.face=g.id))"
        const val GROUPED = "EXISTS (SELECT 1 FROM c_person n WHERE n.id=g.person_id AND COALESCE(n.name,'')='')"
        /** The user has not said yet that the face does not belong to that person. */
        const val OFFERED = "NOT EXISTS (SELECT 1 FROM b_hidden o WHERE o.face=g.id AND o.person=g.person_id AND o.live=1)"
        const val ALONE = "NOT EXISTS (SELECT 1 FROM c_person n WHERE n.id=g.person_id)"
        val LOOSE = mapOf(Loose.FREE to "g.status=0 AND $ALONE AND NOT $ASIDE",
            Loose.REFUSED to "(g.status=100 OR g.status=0 AND NOT ($ALONE) AND NOT ($OFFERED)) AND NOT $ASIDE",
            Loose.UNKNOWN to "(g.status=100 OR g.status=0 AND NOT ($GROUPED AND $OFFERED)) AND $ASIDE AND NOT $AWAY",
            Loose.THROWN to "(g.status IN (0,100) OR g.status=1 AND $GROUPED) AND $AWAY")
        const val OF_PERSON = "SELECT photo FROM $WHO WHERE person=?"
        const val DAY = 86_400L
        val DATED = setOf("taken_at", "taken", "tzo", "filename")
        const val LAYOUT = 2L
        val MORE_CONTENT = listOf("location_id", "geo_lat", "geo_lon", "aperture", "exposure_time", "focal_length", "iso", "status", "edited")
        val MORE_FACE = listOf("person_id", "posx", "posy", "width", "height")
        val NEW = mapOf(
            "location" to listOf("name", "district", "city_id", "county_id", "state_id", "country_id"),
            "translation" to listOf("type", "record_id", "language", "string"),
            "tag" to listOf("name"),
            "tagcontent" to listOf("content_id", "tag_id"),
            "albumfolder" to listOf("name"),
            "albumfolderalbum" to listOf("album_id", "folder_id"),
        )
        val TABLES = mapOf(
            "content" to listOf("type", "user_id", "camera_id", "stored_at", "taken_at", "taken", "tzo", "width", "height",
                "checksum", "filename", "filesize", "deleted_at", "duration") + MORE_CONTENT,
            "album" to listOf("name", "hidden", "created_at", "cover_photo_id", "user_id"),
            "albumcontent" to listOf("album_id", "content_id"),
            "fave" to listOf("content_id", "user_id"),
            "person" to listOf("name"),
            "face" to listOf("person_id", "status"),
            "facecontent" to listOf("content_id", "face_id") + MORE_FACE,
            "camera" to listOf("display_name", "model"),
            "client" to listOf("user_id"),
            "user" to listOf("name"),
        ) + NEW

        /** What version 0.5 added. All that later versions may need is here at once, so that the log is not read again for each. */
        val ADDED = NEW + mapOf("content" to MORE_CONTENT, "facecontent" to MORE_FACE)
    }
}
