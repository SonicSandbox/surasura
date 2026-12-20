package dev.surasura.piyo.audio

import android.content.Context
import android.media.AudioAttributes
import android.media.AudioManager
import android.media.SoundPool
import dev.surasura.piyo.R
import dev.surasura.piyo.play.Cheer
import java.io.File

/**
 * The short feedback sounds (res/raw, made by tools/make_sounds.sh). Quiet when the learner turned them off in the
 * app ([offFile] exists) or the phone is on silent or vibrate.
 */
class Sounds(context: Context, private val offFile: File) {
    private val audio = context.getSystemService(AudioManager::class.java)
    private val pool = SoundPool.Builder()
        .setMaxStreams(2)
        .setAudioAttributes(
            AudioAttributes.Builder()
                .setUsage(AudioAttributes.USAGE_ASSISTANCE_SONIFICATION)
                .setContentType(AudioAttributes.CONTENT_TYPE_SONIFICATION)
                .build(),
        )
        .build()
    private val right = pool.load(context, R.raw.sound_right, 1)
    private val miss = pool.load(context, R.raw.sound_miss, 1)
    private val streak = pool.load(context, R.raw.sound_streak, 1)
    private val roundEnd = pool.load(context, R.raw.sound_round_end, 1)

    /** The learner's own switch, kept across launches. */
    var enabled: Boolean = !offFile.exists()
        set(value) {
            field = value
            runCatching { if (value) offFile.delete() else offFile.createNewFile() }
        }

    /** Whether a sound would play now. */
    val audible: Boolean get() = enabled && audio?.ringerMode == AudioManager.RINGER_MODE_NORMAL

    fun play(cheer: Cheer) = play(
        when (cheer) {
            Cheer.Right -> right
            Cheer.Miss -> miss
            is Cheer.Streak -> streak
        },
    )

    fun roundEnd() = play(roundEnd)

    private fun play(id: Int) {
        if (audible) pool.play(id, 1f, 1f, 1, 0, 1f)
    }

    fun release() = pool.release()
}
