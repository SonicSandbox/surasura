package dev.surasura.piyo.ui

import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

class SettingsStateTest {
    /** Sync sends the results while linked: sharing the file is for a phone without a PC, once there is something to share. */
    @Test
    fun sharingIsForAPhoneWithoutAPc() {
        assertTrue(SettingsState(tutorOn = false, soundOn = true, pc = null, toShare = 2, busy = false).shares)
        assertFalse(SettingsState(tutorOn = false, soundOn = true, pc = "PC", toShare = 2, busy = false).shares)
        assertFalse(SettingsState(tutorOn = false, soundOn = true, pc = null, toShare = null, busy = false).shares)
    }
}
