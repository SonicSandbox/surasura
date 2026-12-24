package dev.surasura.piyo.pack

import java.io.File
import java.io.InputStream
import java.nio.file.Files
import java.nio.file.StandardCopyOption
import java.time.LocalDate
import java.time.LocalDateTime

/** The day Anki counts [now] in: it turns at 04:00, so 01:00 on the 22nd is still the 21st. */
fun ankiDay(now: LocalDateTime): LocalDate = now.minusHours(4).toLocalDate()

/** When Home picks its pack again, and when a round may start. */
object HomeDay {
    /** Anki's day is no longer the one Home's pack was picked for ([shown]): pick again. */
    fun turned(shown: LocalDate?, now: LocalDateTime): Boolean = shown != ankiDay(now)

    /** A Sync can replace the pack being played and ends by picking Home's pack again: no round starts meanwhile. */
    fun mayStart(syncing: Boolean, busy: Boolean): Boolean = !syncing && !busy

    /** A pack other than today's is open (a coming day opened early): Home offers the way back. */
    fun awayFromToday(openId: String?, todayId: String?): Boolean = openId != null && todayId != null && openId != todayId
}

/**
 * The packs kept on the phone, in the app's own storage: `packs/<id>/pack.json`, `packs/<id>/audio/` and, for a pack
 * from the PC, `packs/<id>/sha256`. One pack is the current one; packs prepared for a day carry its date. Opening a
 * pack again replaces its copy; results are kept apart ([dev.surasura.piyo.record]), so removing a pack never
 * removes a result.
 */
class PackStore(private val root: File) {
    private val packs = File(root, "packs")
    private val current = File(root, "current_pack")

    /**
     * Reads [zip] into a fresh folder, then puts it in place, as the current pack unless [makeCurrent] is false;
     * [sha256], the PC's, is kept with it. -> the pack, or [PackProblem]. Other packs stay ([prune] removes them).
     */
    fun install(zip: InputStream, makeCurrent: Boolean = true, sha256: String? = null): Pack {
        packs.mkdirs()
        val incoming = File(packs, ".incoming")
        incoming.deleteRecursively()
        try {
            val audio = File(incoming, "audio")
            val read = zip.use { PackReader.read(it, audio) }
            val pack = read.pack
            File(incoming, "pack.json").writeText(read.json)
            sha256?.let { File(incoming, "sha256").writeText(it) }
            val home = File(packs, pack.id)
            home.deleteRecursively()
            if (!incoming.renameTo(home)) throw PackProblem("The pack couldn't be put in place.")
            if (makeCurrent) writeCurrent(pack.id)
            return pack
        } finally {
            incoming.deleteRecursively()
        }
    }

    /** The current pack, or null when there is none (or its folder can't be read). */
    fun current(): Pack? = currentId()?.let { read(it) }

    private fun currentId(): String? = current.takeIf { it.isFile }?.readText()?.trim()?.takeIf { it.isNotEmpty() }

    /** Every pack kept that reads. */
    fun all(): List<Pack> = packs.listFiles()?.filter { it.isDirectory && !it.name.startsWith(".") }
        ?.mapNotNull { read(it.name) }.orEmpty()

    /**
     * The pack for [day]: the one dated that day; else the current pack when it has no date (opened by hand); else
     * the newest dated pack before [day]; else the current pack.
     */
    fun today(day: LocalDate): Pack? {
        val all = all()
        val key = day.toString()
        all.firstOrNull { it.date == key }?.let { return it }
        val current = currentId()?.let { id -> all.firstOrNull { it.id == id } }
        if (current != null && current.date == null) return current
        return all.filter { it.date != null && it.date < key }.maxByOrNull { it.date!! } ?: current
    }

    /** The packs dated after [day], the soonest first. */
    fun coming(day: LocalDate): List<Pack> = all().filter { it.date != null && it.date > day.toString() }.sortedBy { it.date }

    /** Makes the kept pack [id] the current one. */
    fun open(id: String): Pack? = read(id)?.also { writeCurrent(it.id) }

    /** The PC's SHA-256 of the kept pack [id], when it came from the PC. */
    fun sha256(id: String): String? = File(File(packs, id), "sha256").takeIf { it.isFile }?.readText()?.trim()

    /**
     * Removes packs no longer needed: a dated pack over a week before [day] whose rounds are all [done] (played or
     * shared), and an undated pack that isn't the current one. Never a result, never the current pack.
     */
    fun prune(day: LocalDate, done: (Pack) -> Boolean) {
        val keep = currentId()
        val weekAgo = day.minusDays(7).toString()
        for (pack in all()) {
            if (pack.id == keep) continue
            val old = pack.date?.let { it < weekAgo && done(pack) } ?: true
            if (old) File(packs, pack.id).deleteRecursively()
        }
    }

    private fun read(id: String): Pack? {
        val home = File(packs, id)
        val json = File(home, "pack.json").takeIf { it.isFile } ?: return null
        val audio = File(home, "audio").listFiles()?.map { "audio/${it.name}" }?.toSet() ?: emptySet()
        return try {
            PackReader.parse(json.readText(), audio)
        } catch (e: PackProblem) {
            null
        }
    }

    /** The file behind an audio path of the current pack (`audio/x.mp3`). */
    fun audioFile(pack: Pack, path: String): File = File(File(File(packs, pack.id), "audio"), path.removePrefix("audio/"))

    private fun writeCurrent(id: String) {
        val tmp = File(root, "current_pack.tmp")
        tmp.writeText(id)
        Files.move(tmp.toPath(), current.toPath(), StandardCopyOption.REPLACE_EXISTING, StandardCopyOption.ATOMIC_MOVE)
    }
}
