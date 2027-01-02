package dev.surasura.piyo.record

import kotlinx.serialization.Serializable
import kotlinx.serialization.encodeToString
import kotlinx.serialization.json.Json
import java.io.File
import java.io.FileOutputStream
import java.nio.file.Files
import java.nio.file.StandardCopyOption

/** A word right first time in a bonus round, one more way ([kind]). [of] is its pack: a day made again keeps the light of its words. */
@Serializable
data class Light(val of: String, val word: String, val kind: String, val at: String)

/** A word of an earlier day asked again on [day], and whether it was right first time then. */
@Serializable
data class Back(val of: String, val word: String, val day: String, val ok: Boolean)

/** What the practice beside the day's rounds gave. Only on this phone: it is in no result and no score. */
@Serializable
data class Extra(val lights: List<Light> = emptyList(), val back: List<Back> = emptyList())

/** `extra.json` in the app's own storage, written whole and renamed into place. */
class ExtraStore(private val file: File) {
    private val json = Json { ignoreUnknownKeys = true }

    @Synchronized
    fun load(): Extra = runCatching { if (file.isFile) json.decodeFromString<Extra>(file.readText()) else Extra() }.getOrDefault(Extra())

    @Synchronized
    fun save(extra: Extra) = writeWhole(file, json.encodeToString(extra))
}

/** Writes [text] beside [file], then renames it into place: a crash never leaves half a file. */
internal fun writeWhole(file: File, text: String) {
    file.parentFile?.mkdirs()
    val tmp = File(file.path + ".tmp")
    FileOutputStream(tmp).use { out ->
        out.write(text.toByteArray())
        out.fd.sync()
    }
    Files.move(tmp.toPath(), file.toPath(), StandardCopyOption.REPLACE_EXISTING, StandardCopyOption.ATOMIC_MOVE)
}
