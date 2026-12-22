package dev.surasura.piyo.sync

import java.io.File
import java.security.MessageDigest

/**
 * The last link the app was opened with, so a spent one isn't asked about again: Android hands the app the same link
 * when it is started afresh. Kept as a hash, never the code (docs/sync.md).
 */
class SeenLink(private val file: File) {
    /** Whether [link] is of no more use at [now]: it was used, or first seen longer ago than a code lives. */
    fun spent(link: LinkInfo, now: Long): Boolean {
        val (mark, first) = runCatching { file.readText().split(' ') }.getOrNull()?.takeIf { it.size == 2 } ?: listOf("", "")
        if (mark == hash(link)) {
            if (first == USED) return true
            val age = first.toLongOrNull()?.let { now - it }
            if (age != null && age >= 0) return age >= CODE_MS
        }
        keep(link, "$now")
        return false
    }

    fun used(link: LinkInfo) = keep(link, USED)

    private fun keep(link: LinkInfo, what: String) {
        runCatching { file.writeText(hash(link) + " " + what) }           // (not kept: the learner is only asked once more)
    }

    private fun hash(link: LinkInfo): String =
        MessageDigest.getInstance("SHA-256").digest("${link.host}:${link.port}/${link.code}/${link.pin}".toByteArray())
            .joinToString("") { "%02x".format(it) }

    private companion object {
        const val USED = "used"
        const val CODE_MS = 10 * 60_000L
    }
}
