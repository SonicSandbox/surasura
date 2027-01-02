package dev.surasura.piyo.tutor

import java.io.File
import java.io.FileOutputStream
import java.io.IOException
import java.nio.file.Files
import java.nio.file.StandardCopyOption

/** Writes [file] whole to a temporary file, synced, then renamed over the old one: a crash never leaves half a file. */
internal fun writeSafely(file: File, text: String) = writeSafely(file, text.toByteArray(Charsets.UTF_8))

internal fun writeSafely(file: File, bytes: ByteArray) {
    file.parentFile?.mkdirs()
    val tmp = File(file.path + ".tmp")
    FileOutputStream(tmp).use { out ->
        out.write(bytes)
        out.flush()
        out.fd.sync()
    }
    try {
        Files.move(tmp.toPath(), file.toPath(), StandardCopyOption.REPLACE_EXISTING, StandardCopyOption.ATOMIC_MOVE)
    } catch (e: IOException) {
        tmp.delete()
        throw e
    }
}
