package app.homephotos.core

import kotlinx.serialization.json.JsonArray
import kotlinx.serialization.json.JsonElement
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive

/** Changes on the device. The catalog learns about them from the next [Catalog.sync], which is run right away. */
class Actions(private val device: Device, private val catalog: Catalog) {
    private fun list(ids: Collection<Long>) = JsonArray(ids.map(::JsonPrimitive))

    private fun change(method: String, path: String, body: JsonElement?) {
        device.json(method, path, body)
        // The change reaches the log a moment later.
        for (pause in longArrayOf(0, 400, 800, 1500)) {
            Thread.sleep(pause)
            if (catalog.sync(device)) return
        }
    }

    fun favorite(ids: Collection<Long>, on: Boolean) = change(if (on) "POST" else "DELETE", "faves", list(ids))
    /** Many photos go in parts with a rest in between. */
    fun trash(ids: Collection<Long>) = ids.chunked(200).forEachIndexed { n, part ->
        if (n > 0) Thread.sleep(1000)
        change("DELETE", "content", list(part))
    }
    /**
     * Deletes for good, what is still in the user's trash: somebody may have taken a photo back meanwhile, and the device may not ask. Only the ids
     * that were confirmed are ever sent, never "everything". Ends at the first error, nothing is repeated. Returns how many are left.
     */
    fun deleteForGood(ids: Collection<Long>, pause: (Long) -> Unit = Thread::sleep): Int {
        catalog.sync(device)
        val now = catalog.inTrash(ids)
        var error: DeviceException? = null
        for ((n, part) in now.chunked(200).withIndex()) {
            if (n > 0) pause(1000)
            try {
                device.json("DELETE", "content/now", list(part))
            } catch (e: DeviceException) {
                error = e
                break
            }
        }
        var left = now.size
        for (wait in longArrayOf(0, 400, 800, 1500, 3000)) {
            if (left == 0) break
            pause(wait)
            try {
                catalog.sync(device)
            } catch (e: DeviceException) {
                throw error ?: e
            }
            left = catalog.inTrash(now).size
        }
        if (error != null && left == now.size) throw error
        return left
    }

    fun recover(ids: Collection<Long>) = change("POST", "content/recover", list(ids))

    fun createAlbum(name: String, ids: Collection<Long>) =
        change("POST", "album", JsonObject(mapOf("name" to JsonPrimitive(name), "cids" to list(ids), "folder_id" to JsonPrimitive(0))))

    fun renameAlbum(id: Long, name: String) = change("PUT", "album/$id", JsonObject(mapOf("name" to JsonPrimitive(name))))
    fun albumCover(id: Long, photo: Long) = change("PUT", "album/$id", JsonObject(mapOf("cover_photo_id" to JsonPrimitive(photo))))
    fun deleteAlbum(id: Long) = change("DELETE", "album/$id", null)
    fun addToAlbum(id: Long, ids: Collection<Long>) = change("POST", "album/$id/content", list(ids))
    fun removeFromAlbum(id: Long, ids: Collection<Long>) = change("DELETE", "album/$id/content", list(ids))

    fun renamePerson(id: Long, name: String) = change("PUT", "person/$id", JsonObject(mapOf("name" to JsonPrimitive(name))))

    /** Says which of the guessed faces belong to the person and which do not. */
    fun reviewFaces(id: Long, yes: Collection<Long>, no: Collection<Long>) {
        fun send(yes: Collection<Long>) = change("PUT", "person/$id", JsonObject(mapOf("acceptFaceIds" to list(yes), "rejectFaceIds" to list(no))))
        if (yes.isNotEmpty()) return send(yes)
        // The device refuses a change with nothing accepted, and the person's own name as taken. A face it already knows changes nothing.
        try {
            send(catalog.confirmed(id, no).take(1))
        } catch (e: DeviceException) {
            if (e.status != 400) throw e
            send(emptyList())       // this is what the device's own app sends
        }
    }

    /** The face in the photo is not theirs. With no other face surely of the person, only the whole photo can be taken from them. */
    fun notPerson(id: Long, face: Long, photo: Long) =
        if (catalog.confirmed(id, listOf(face)).isEmpty()) removePerson(id, listOf(photo)) else reviewFaces(id, emptyList(), listOf(face))

    /** Says who the face is, in all photos where the device sees it. Somebody of that name gets it, otherwise a new person is made. */
    fun nameFace(face: Long, name: String) {
        val known = catalog.namesakes(-1, name).firstOrNull()
        if (known != null) change("PUT", "person/${known.id}", JsonObject(mapOf("acceptFaceIds" to list(listOf(face)))))
        else change("POST", "person", JsonObject(mapOf("name" to JsonPrimitive(name), "fid" to JsonPrimitive(face))))
    }

    fun personPhoto(id: Long, photo: Long) {
        change("PUT", "person/$id", JsonObject(mapOf("profilePhotoContentId" to JsonPrimitive(photo))))
        catalog.redrawn(id)
    }

    /** The person is not in these photos. */
    fun removePerson(id: Long, ids: Collection<Long>) {
        val marked = ids intersect catalog.marks.photos(id)
        catalog.marks.put(id, marked, false)
        // the device does not know about those the user added
        val rest = ids.filter { it !in marked } + catalog.seen(id, marked)
        if (rest.isNotEmpty()) change("DELETE", "person/$id/content", list(rest))
    }

    /** Puts two people together under the name of the first one. There is no way back. Returns who is left. */
    fun mergePeople(keep: Long, other: Long): Long {
        val name = catalog.personName(keep).orEmpty()
        val both = listOf(keep, other)
        change("POST", "person/merge", JsonObject(mapOf("pids" to list(both), "fids" to list(catalog.faces(both)))))
        // Which of them stays is up to the device, so the name may have to be put back.
        val left = both.filter { catalog.personName(it) != null }.singleOrNull() ?: return keep
        both.filter { it != left }.forEach { catalog.marks.move(it, left) }
        if (name.isNotEmpty() && catalog.personName(left) != name) renamePerson(left, name)
        return left
    }
}
