package dev.surasura.piyo.audio

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

class SoundsTest {
    /** The phone on vibrate no longer silences the app: only the learner's own switch and the media volume do. */
    @Test
    fun soundsPlayWhateverTheRingerMode() {
        assertTrue(Sounds.audible(true))
        assertFalse(Sounds.audible(false))
    }

    /** A bell or a chirp over a line being read would spoil the listening. */
    @Test
    fun anEffectNeverPlaysOverAVoice() {
        assertTrue(Sounds.mayPlay(enabled = true, voice = false))
        assertFalse(Sounds.mayPlay(enabled = true, voice = true))
        assertFalse(Sounds.mayPlay(enabled = false, voice = false))
    }

    @Test
    fun aNoteBendsTheSoundWithinWhatThePhoneCanPlay() {
        assertEquals(1f, Sounds.rate(0), 0.001f)
        assertEquals(2f, Sounds.rate(12), 0.001f)
        assertEquals(0.5f, Sounds.rate(-12), 0.001f)
        assertEquals(2f, Sounds.rate(40), 0.001f)
    }
}
