package dev.surasura.piyo.pack

import java.io.File
import java.io.InputStream
import java.nio.file.Files
import java.nio.file.StandardCopyOption

/**
 * The packs kept on the phone, in the app's own storage: `packs/<id>/pack.json` and `packs/<id>/audio/`. One pack is
 * the current one. Opening a pack again replaces its copy; results are kept apart ([dev.surasura.piyo.record]),
 * so removing a pack never removes a result.
 */
class PackStore(private val root: File) {
    private val packs = File(root, "packs")
    private val current = File(root, "current_pack")

    /** Reads [zip] into a fresh folder, then puts it in place as the current pack. -> the pack, or [PackProblem]. */
    fun install(zip: InputStream): Pack {
        packs.mkdirs()
        val incoming = File(packs, ".incoming")
        incoming.deleteRecursively()
        try {
            val audio = File(incoming, "audio")
            val read = zip.use { PackReader.read(it, audio) }
            val pack = read.pack
            File(incoming, "pack.json").writeText(read.json)
            val home = File(packs, pack.id)
            home.deleteRecursively()
            if (!incoming.renameTo(home)) throw PackProblem("The pack couldn't be put in place.")
            writeCurrent(pack.id)
            // Only the current pack is kept: its results are already in the results file.
            packs.listFiles()?.filter { it.isDirectory && it.name != pack.id }?.forEach { it.deleteRecursively() }
            return pack
        } finally {
            incoming.deleteRecursively()
        }
    }

    /** The current pack, or null when there is none (or its folder can't be read). */
    fun current(): Pack? {
        val id = current.takeIf { it.isFile }?.readText()?.trim() ?: return null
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
