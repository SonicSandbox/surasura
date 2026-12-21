package dev.surasura.piyo.ui

import dev.surasura.piyo.tutor.Helpers
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

class FreeJudgeTest {
    private fun help(busy: Boolean, verdict: String? = null) = Help(0, Helpers.JUDGE, "", verdict, busy, null)

    /** No tutor way answered (away from home, no key): the learner marks it, at once, never stuck. */
    @Test
    fun freeFallsBackToSelfWhenNoWayAnswers() {
        assertTrue(FreeJudge.selfMark(awaiting = true, help = null))
        assertTrue(FreeJudge.selfMark(awaiting = true, help = help(busy = false)))
    }

    @Test
    fun noSelfMarkWhileTheTutorIsAsked() {
        assertFalse(FreeJudge.selfMark(awaiting = true, help = help(busy = true)))
        assertFalse(FreeJudge.selfMark(awaiting = false, help = null))
    }
}
