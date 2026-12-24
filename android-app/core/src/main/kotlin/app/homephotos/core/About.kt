package app.homephotos.core

import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.booleanOrNull

data class Disk(val name: String, val kind: String, val size: String, val where: String, val state: String)

/** What the device says about itself. An address is null when that way is not connected. */
data class About(val version: String?, val build: String?, val cable: String?, val wifi: String?, val network: String?, val disks: List<Disk>)

fun Device.about(): About {
    val s = json("GET", "settings").obj
    fun part(name: String) = s[name] as? JsonObject ?: JsonObject(emptyMap())
    val firmware = part("deviceFirmware")
    val net = part("networkInformation")
    fun on(name: String) = (net[name] as? JsonPrimitive)?.booleanOrNull == true
    // The list of disks exists only as a piece of a web page. Without it the rest is still worth showing.
    val disks = try {
        disks(json("GET", "mss/volumes_content").obj.text("html").orEmpty())
    } catch (e: DeviceException) {
        if (e.status !in 400..499) throw e
        emptyList()
    }
    return About(firmware.text("version"), firmware.text("build"), net.text("ethernetIp").orEmpty().takeIf { on("ethernetConnected") },
        net.text("wifiIp").orEmpty().takeIf { on("wifiConnected") }, net.text("wifiSsid"), disks)
}

/** The device is away for a few minutes after this. */
fun Device.restart() {
    json("POST", "device/restart")
    rest(RESTART)
}

private const val RESTART = 3 * 60_000L

private val KIND = Regex("""class="type">([^<]*)""")
private val WHERE = Regex("""class="icon [^"]*">([^<]*)""")
private val TITLE = Regex("""class="title">([^<]*)""")
private val STATE = Regex("""class="subtitle">([^<]+)""")

internal fun disks(html: String): List<Disk> = html.split("<a class=\"row\"").drop(1).map { row ->
    fun Regex.first() = find(row)?.groupValues?.get(1)?.plain().orEmpty()
    val titles = TITLE.findAll(row).map { it.groupValues[1].plain() }.toList()
    Disk(titles.getOrElse(0) { "" }, KIND.first(), titles.getOrElse(1) { "" }, WHERE.first(), STATE.first())
}

private fun String.plain() = replace("&nbsp;", " ").replace("&lt;", "<").replace("&gt;", ">").replace("&quot;", "\"").replace("&#39;", "'")
    .replace("&amp;", "&").trim()
