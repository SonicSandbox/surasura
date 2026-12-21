package dev.surasura.piyo.audio

import android.media.MediaPlayer
import java.io.File

/** Plays one audio file at a time; a new play stops the last one (and what was queued after it). */
class Player {
    private var player: MediaPlayer? = null
    private var queued: List<File> = emptyList()

    fun play(file: File) = playAll(listOf(file))

    /** Plays [files] one after another. */
    fun playAll(files: List<File>) {
        stop()
        queued = files.filter { it.isFile }
        next()
    }

    private fun next() {
        val file = queued.firstOrNull() ?: return
        queued = queued.drop(1)
        player = MediaPlayer().apply {
            setDataSource(file.path)
            setOnCompletionListener { done ->
                done.release()
                if (player === done) {
                    player = null
                    next()
                }
            }
            setOnPreparedListener { it.start() }
            prepareAsync()
        }
    }

    fun stop() {
        queued = emptyList()
        player?.let {
            runCatching { it.stop() }
            it.release()
        }
        player = null
    }
}
