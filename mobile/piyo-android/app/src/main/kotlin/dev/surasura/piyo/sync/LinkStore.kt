package dev.surasura.piyo.sync

import kotlinx.serialization.Serializable
import kotlinx.serialization.json.Json
import java.io.File
import java.io.FileOutputStream
import java.nio.file.Files
import java.nio.file.StandardCopyOption

/** What the phone keeps of its link to the PC (docs/sync.md): never the pairing code. */
@Serializable
data class Linked(val host: String, val port: Int, val pin: String, val token: String, val pc: String)

/** `link.json` in the app's own storage, written whole and renamed into place. */
class LinkStore(private val file: File) {
    private val json = Json { ignoreUnknownKeys = true }

    fun load(): Linked? = runCatching {
        if (!file.isFile) null else json.decodeFromString(Linked.serializer(), file.readText())
    }.getOrNull()?.takeIf { Address.local(it.host) }

    fun save(link: Linked) {
        file.parentFile?.mkdirs()
        val tmp = File(file.path + ".tmp")
        FileOutputStream(tmp).use { out ->
            out.write(json.encodeToString(Linked.serializer(), link).toByteArray())
            out.fd.sync()
        }
        Files.move(tmp.toPath(), file.toPath(), StandardCopyOption.REPLACE_EXISTING, StandardCopyOption.ATOMIC_MOVE)
    }

    fun forget() {
        file.delete()
    }
}
