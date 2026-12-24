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
    fun trash(ids: Collection<Long>) = change("DELETE", "content", list(ids))
    fun recover(ids: Collection<Long>) = change("POST", "content/recover", list(ids))

    fun createAlbum(name: String, ids: Collection<Long>) =
        change("POST", "album", JsonObject(mapOf("name" to JsonPrimitive(name), "cids" to list(ids), "folder_id" to JsonPrimitive(0))))

    fun renameAlbum(id: Long, name: String) = change("PUT", "album/$id", JsonObject(mapOf("name" to JsonPrimitive(name))))
    fun deleteAlbum(id: Long) = change("DELETE", "album/$id", null)
    fun addToAlbum(id: Long, ids: Collection<Long>) = change("POST", "album/$id/content", list(ids))
    fun removeFromAlbum(id: Long, ids: Collection<Long>) = change("DELETE", "album/$id/content", list(ids))
}
