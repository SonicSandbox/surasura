package dev.surasura.piyo.tutor

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Rule
import org.junit.Test
import org.junit.rules.TemporaryFolder
import java.io.File

class TutorRequestTest {
    @get:Rule val tmp = TemporaryFolder()

    private fun params(model: TutorModel) =
        TutorClient("test-key", model, Usage(File(tmp.root, "usage.json"))).params(Ask("system", "context", "why?"), 400, null)

    @Test
    fun theModelsAreTheCurrentOnes() =
        assertEquals(listOf("claude-opus-5-6", "claude-sonnet-5-6", "claude-haiku-5-5"), TutorModel.entries.map { it.id })

    /** The current models answer 400 to a request that turns thinking off. */
    @Test
    fun noRequestSetsThinking() = TutorModel.entries.forEach { model ->
        assertFalse(params(model).thinking().isPresent)
    }

    /** Thinking counts toward the limit: without room for it an answer could stop before its first word. */
    @Test
    fun theLimitLeavesRoomForThinking() = TutorModel.entries.forEach { model ->
        assertTrue(params(model).maxTokens() >= 400 + 1024)
    }
}
