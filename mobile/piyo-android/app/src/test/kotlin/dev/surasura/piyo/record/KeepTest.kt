package dev.surasura.piyo.record

import dev.surasura.piyo.Fixtures
import dev.surasura.piyo.pack.PackReader
import dev.surasura.piyo.play.RoundPlay
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

class KeepTest {
    private val pack = PackReader.parse(Fixtures.PACK_JSON, Fixtures.AUDIO)
    private val note = AiNoteJson("Q1", "why", "claude-sonnet-5-5", "why?", "because")

    private fun finishedPlay() = RoundPlay(pack.rounds[0]).apply { choose(0); next() }

    private fun keep(play: RoundPlay, practiceOnly: Boolean, finished: Boolean, ai: List<AiNoteJson> = emptyList(),
                     chat: List<ChatLineJson> = emptyList()) =
        Keep.round(play, pack, "2026-12-20T10:00:00", "2026-12-20T10:05:00", practiceOnly, finished, ai, chat, "phone-x")

    @Test
    fun aFinishedFirstPlayIsARealRoundWithItsNotes() {
        val round = keep(finishedPlay(), practiceOnly = false, finished = true, ai = listOf(note))!!
        assertFalse(round.practice)
        assertTrue(round.results.isNotEmpty())
        assertEquals(listOf(note), round.ai)
        assertEquals("r-quiz-1", round.fromRound)
    }

    @Test
    fun aReplayWithNotesIsAPracticeEntry() {
        val round = keep(finishedPlay(), practiceOnly = true, finished = true, ai = listOf(note))!!
        assertTrue(round.practice)
        assertTrue(round.results.isEmpty())
        assertTrue(round.spoken.isEmpty())
        assertEquals(listOf(note), round.ai)
    }

    @Test
    fun anUnfinishedPlayWithNothingToKeepIsNothing() {
        assertNull(keep(RoundPlay(pack.rounds[0]), practiceOnly = false, finished = false))
        assertNull(keep(finishedPlay(), practiceOnly = true, finished = true))
    }

    @Test
    fun anUnfinishedPlayKeepsItsChatAsPractice() {
        val chat = listOf(ChatLineJson("learner", "こんにちは"))
        val round = keep(RoundPlay(pack.rounds[0]), practiceOnly = false, finished = false, chat = chat)!!
        assertTrue(round.practice)
        assertEquals(chat, round.chat)
    }
}
