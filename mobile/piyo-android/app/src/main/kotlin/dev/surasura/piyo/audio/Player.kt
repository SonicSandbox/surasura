package dev.surasura.piyo.audio

import android.media.MediaPlayer
import android.os.Handler
import android.os.Looper
import java.io.File

/**
 * Plays one audio file at a time; a new play stops the last one (and what was queued after it). [waitMs]: how long a
 * file that is ready still waits (headphones that are waking, [Awake]).
 */
class Player(private val waitMs: () -> Long = { 0 }) {
    private val later = Handler(Looper.getMainLooper())
    private var player: MediaPlayer? = null
    private var queued: List<File> = emptyList()
    private var onPlay: (File?) -> Unit = {}

    /** A line is being read, or about to be. */
    val speaking: Boolean get() = player != null

    fun play(file: File) = playAll(listOf(file))

    /** Plays [files] one after another; [onPlay] hears each file as it starts, and null once nothing plays. */
    fun playAll(files: List<File>, onPlay: (File?) -> Unit = {}) {
        stop()
        queued = files.filter { it.isFile }
        this.onPlay = onPlay
        next()
    }

    private fun next() {
        val file = queued.firstOrNull()
        if (file == null) {
            onPlay(null)
            return
        }
        queued = queued.drop(1)
        onPlay(file)
        player = MediaPlayer().apply {
            setDataSource(file.path)
            setOnCompletionListener { done ->
                done.release()
                if (player === done) {
                    player = null
                    next()
                }
            }
            setOnPreparedListener { ready ->
                val wait = waitMs()
                if (wait <= 0) ready.start() else later.postDelayed({ if (player === ready) ready.start() }, wait)
            }
            prepareAsync()
        }
    }

    fun stop() {
        queued = emptyList()
        onPlay(null)
        onPlay = {}
        player?.let {
            runCatching { it.stop() }
            it.release()
        }
        player = null
    }
}
