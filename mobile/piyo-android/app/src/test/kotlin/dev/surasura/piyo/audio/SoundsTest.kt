package dev.surasura.piyo.audio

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
}
