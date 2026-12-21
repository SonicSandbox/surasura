package dev.surasura.piyo.ui

import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

class HomeButtonsTest {
    /** Sync sends the results and fetches the packs while linked: the file buttons are for a phone without a PC. */
    @Test
    fun fileButtonsHideWhileLinked() {
        assertFalse(HomeButtons.files(linked = true))
        assertTrue(HomeButtons.files(linked = false))
    }
}
