package app.homephotos.core

/** The little bit of SQLite the core needs. The app backs it with Android's database, the tests with JDBC. */
interface Db {
    fun exec(sql: String, vararg args: Any?)
    fun <T> query(sql: String, vararg args: Any?, read: (Row) -> T): List<T>

    /** Runs the block in a transaction; an exception rolls everything back. */
    fun <T> tx(block: () -> T): T
}

interface Row {
    fun long(i: Int): Long?
    fun double(i: Int): Double?
    fun text(i: Int): String?
}

fun Db.long(sql: String, vararg args: Any?): Long? = query(sql, *args) { it.long(0) }.firstOrNull()
