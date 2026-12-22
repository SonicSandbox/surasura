package dev.surasura.piyo.audio

import android.content.Context
import android.media.AudioAttributes
import android.media.SoundPool
import dev.surasura.piyo.R
import dev.surasura.piyo.play.Cheer
import dev.surasura.piyo.play.Cheers
import java.io.File
import kotlin.math.pow

/** A moment outside the answers that has a sound (docs of each: tools/make_sounds.sh). */
enum class Effect(val sound: Int) {
    /** A round opens. */
    Pop(R.raw.sound_pop),
    /** Piyo. */
    Chirp(R.raw.sound_chirp),
    /** The road lights up. */
    Run(R.raw.sound_run),
    /** A star, or a day that is ready. */
    Bell(R.raw.sound_bell),
    /** Every star lit, or every day ready. */
    Chord(R.raw.sound_chord),
    /** Yes to making days again. */
    Go(R.raw.sound_go),
    /** A warning. */
    Low(R.raw.sound_low),
}

/**
 * The short feedback sounds (res/raw, made by tools/make_sounds.sh), on the media stream like a game's: the phone's
 * media volume and the learner's own switch in the app ([offFile] exists when off) are what quiet them, not the ringer.
 */
class Sounds(context: Context, private val offFile: File, private val voice: () -> Boolean = { false }) {
    private val pool = SoundPool.Builder()
        .setMaxStreams(STREAMS)
        .setAudioAttributes(
            AudioAttributes.Builder()
                .setUsage(AudioAttributes.USAGE_GAME)
                .setContentType(AudioAttributes.CONTENT_TYPE_SONIFICATION)
                .build(),
        )
        .build()
    private val right = pool.load(context, R.raw.sound_right, 1)
    private val miss = pool.load(context, R.raw.sound_miss, 1)
    private val streak = pool.load(context, R.raw.sound_streak, 1)
    private val wow = pool.load(context, R.raw.sound_wow, 1)
    private val roundEnd = pool.load(context, R.raw.sound_round_end, 1)

    private val effects = Effect.entries.associateWith { pool.load(context, it.sound, 1) }

    /** The learner's own switch, kept across launches. */
    var enabled: Boolean = !offFile.exists()
        set(value) {
            field = value
            runCatching { if (value) offFile.delete() else offFile.createNewFile() }
        }

    /** Whether a sound would play now. */
    val audible: Boolean get() = audible(enabled)

    /** An answer's sound; [note]: a right one, so many semitones up. */
    fun play(cheer: Cheer, note: Int = 0) = when (cheer) {
        Cheer.Right -> play(right, note)
        Cheer.Miss -> play(miss)
        is Cheer.Streak -> play(if (cheer.count >= Cheers.BIG) wow else streak)
    }

    fun roundEnd() = play(roundEnd)

    /** Plays [effect], bent [note] semitones up or down; not over a line being read. */
    fun play(effect: Effect, note: Int = 0) {
        if (mayPlay(enabled, voice())) pool.play(effects.getValue(effect), 1f, 1f, 0, 0, rate(note))
    }

    private fun play(id: Int, note: Int = 0) {
        if (audible) pool.play(id, 1f, 1f, 1, 0, rate(note))
    }

    fun release() = pool.release()

    companion object {
        /** Whether a sound plays: whenever the learner's switch is on, whatever the ringer mode. */
        fun audible(enabled: Boolean): Boolean = enabled

        /** Whether an [Effect] plays: never while a line is being read. */
        fun mayPlay(enabled: Boolean, voice: Boolean): Boolean = audible(enabled) && !voice

        /** How fast a sound plays to be [note] semitones higher: half to double, all a SoundPool can. */
        fun rate(note: Int): Float = 2f.pow(note.coerceIn(-12, 12) / 12f)

        /** The stars' bells ring over one another. */
        private const val STREAMS = 12
    }
}
