package dev.surasura.piyo.ui

import org.junit.Assert.assertEquals
import org.junit.Test

class TutorRowsTest {
    @Test
    fun theModelIsChosenForThePcToo() {
        assertEquals(true, TutorRows.model(viaPc = true, withKey = false))
        assertEquals(true, TutorRows.model(viaPc = false, withKey = true))
        assertEquals(false, TutorRows.model(viaPc = false, withKey = false))
    }
}
