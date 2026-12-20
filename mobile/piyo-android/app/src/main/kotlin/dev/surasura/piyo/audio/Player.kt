package dev.surasura.piyo.audio

import android.media.MediaPlayer
import java.io.File

/** Plays one audio file at a time; a new play stops the last one. */
class Player {
    private var player: MediaPlayer? = null

    fun play(file: File) {
        stop()
        if (!file.isFile) return
        player = MediaPlayer().apply {
            setDataSource(file.path)
            setOnCompletionListener { it.release(); if (player === it) player = null }
            setOnPreparedListener { it.start() }
            prepareAsync()
        }
    }

    fun stop() {
        player?.let {
            runCatching { it.stop() }
            it.release()
        }
        player = null
    }
}
