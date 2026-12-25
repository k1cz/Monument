package app.homephotos.core

/** A photo that is only in the phone, as far as is known. [state] is null when only the device could tell. */
data class Local(val file: LocalFile, val state: State?)

/** Wall time at which the photo was taken, by the same rules as when it is sent. */
private val LocalFile.shot get() = takenAt?.let { Dates.toWall(it) } ?: Dates.fromName(name) ?: Dates.toWall(modified)

/** The device numbers its photos from one up, so those of the phone are below zero and cannot be mistaken for them. */
fun Local.item(): Item {
    val number = file.key.substringAfterLast('/').toLongOrNull() ?: (file.key.hashCode().toLong() and 0xFFFFFFFF)
    return Item(-(2 * number + if (file.isVideo) 2 else 1), file.shot, file.isVideo, file.seconds, file.name, file.modified,
        favorite = false, mine = true, file.ratio, this)
}

/** Puts photos of the phone among those of the device. Both lists are from the newest, those without a date are the last. */
fun together(there: List<Item>, here: List<Item>): List<Item> {
    if (here.isEmpty()) return there
    return buildList(there.size + here.size) {
        var n = 0
        for (item in there) {
            while (n < here.size && (here[n].shot ?: Long.MIN_VALUE) > (item.shot ?: Long.MIN_VALUE)) add(here[n++])
            add(item)
        }
        while (n < here.size) add(here[n++])
    }
}
