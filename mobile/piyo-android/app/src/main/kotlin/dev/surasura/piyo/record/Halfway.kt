package dev.surasura.piyo.record

import dev.surasura.piyo.pack.Pack
import dev.surasura.piyo.play.RoundPlay
import kotlinx.serialization.Serializable
import kotlinx.serialization.encodeToString
import kotlinx.serialization.json.Json
import java.io.File
import java.io.FileOutputStream
import java.nio.file.Files
import java.nio.file.StandardCopyOption

/** A round begun and not finished, as it was left: it goes on from there. Only on this phone, until it is finished. */
@Serializable
data class Halfway(val packId: String, val roundId: String, val language: String, val kind: String, val started: String,
                   val practice: Boolean, val play: RoundPlay.State, val ai: List<AiNoteJson> = emptyList(),
                   val chat: List<ChatLineJson> = emptyList()) {
    fun isOf(packId: String, roundId: String) = this.packId == packId && this.roundId == roundId

    companion object {
        /**
         * Those that can go on, and those that can't: their pack is gone, was made again, or is of a day before [day] and
         * not the one on Today ([home]).
         */
        fun sort(all: List<Halfway>, packs: List<Pack>, day: String, home: String?): Pair<List<Halfway>, List<Halfway>> =
            all.partition { h -> packs.any { p ->
                p.id == h.packId && p.rounds.any { it.roundId == h.roundId } && (p.id == home || p.date == null || p.date >= day)
            } }
    }
}

/** `halfway.json` in the app's own storage, written whole and renamed into place. */
class HalfwayStore(private val file: File) {
    private val json = Json { ignoreUnknownKeys = true }

    @Synchronized
    fun load(): List<Halfway> =
        runCatching { if (file.isFile) json.decodeFromString<List<Halfway>>(file.readText()) else emptyList() }.getOrDefault(emptyList())

    @Synchronized
    fun save(all: List<Halfway>) {
        file.parentFile?.mkdirs()
        val tmp = File(file.path + ".tmp")
        FileOutputStream(tmp).use { out ->
            out.write(json.encodeToString(all).toByteArray())
            out.fd.sync()
        }
        Files.move(tmp.toPath(), file.toPath(), StandardCopyOption.REPLACE_EXISTING, StandardCopyOption.ATOMIC_MOVE)
    }
}
