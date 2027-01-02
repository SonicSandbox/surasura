package dev.surasura.piyo.play

import dev.surasura.piyo.Fixtures
import dev.surasura.piyo.pack.Labels
import dev.surasura.piyo.pack.PackReader
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Assert.assertThrows
import org.junit.Test

class RoundPlayTest {
    private val pack = PackReader.parse(Fixtures.PACK_JSON, Fixtures.AUDIO)

    @Test
    fun aMissGivesOneRetryAndEachAttemptIsAResult() {
        val play = RoundPlay(pack.rounds[0])
        play.choose(1)
        assertEquals(RoundPlay.Step.RETRY, play.step)
        assertEquals(2, play.attempt)
        play.choose(0)
        assertEquals(RoundPlay.Step.SHOWN, play.step)
        assertTrue(play.rightInTheEnd)
        val labels = Labels(pattern = "casual refusal")
        assertEquals(listOf(AttemptResult("Q1", false, 1, labels, "はい、暇でございます。"), AttemptResult("Q1", true, 2, labels)),
            play.results)
        assertEquals(0, play.firstTry)
    }

    @Test
    fun twoMissesShowTheAnswer() {
        val play = RoundPlay(pack.rounds[1])
        play.type("食べる")
        play.type("のんだ")
        assertEquals(RoundPlay.Step.SHOWN, play.step)
        assertFalse(play.rightInTheEnd)
        assertEquals(listOf(false, false), play.results.map { it.ok })
        assertEquals(listOf(1, 2), play.results.map { it.attempt })
        assertEquals(listOf("食べる", "のんだ"), play.results.map { it.missed })
    }

    @Test
    fun rightFirstTimeIsOneResultAndTheRoundEnds() {
        val play = RoundPlay(pack.rounds[2])
        play.type("ぱんを たべる")
        assertEquals(listOf(AttemptResult("食べる", true, 1, Labels(review = "rule-te-shimau"))), play.results)
        assertEquals(null, play.results.single().missed)
        assertTrue(play.isLast)
        play.next()
        assertTrue(play.finished)
        assertEquals(1, play.firstTry)
    }

    @Test(expected = IllegalStateException::class)
    fun anAnsweredItemTakesNoMoreAnswers() {
        val play = RoundPlay(pack.rounds[2])
        play.type("パンを食べる")
        play.type("パンを食べる")
    }

    @Test
    fun aSceneCountsSpokenTriesAndGradesNothing() {
        val play = RoundPlay(PackReader.parse(Fixtures.SCENE_JSON, Fixtures.SCENE_AUDIO).rounds.single())
        assertEquals(RoundPlay.Step.ASKING, play.step)
        play.said()
        assertEquals(RoundPlay.Step.SHOWN, play.step)
        play.tryAgain()
        assertEquals(RoundPlay.Step.ASKING, play.step)
        assertEquals(1, play.view().tries)
        play.said()
        play.next()
        play.said()
        play.next()
        assertTrue(play.finished)
        assertEquals(emptyList<AttemptResult>(), play.results)
        assertEquals(listOf(Spoken("手伝う", 2), Spoken("運ぶ", 1)), play.spoken)
        assertEquals(emptyList<Badge>(), Badges.of(play))
    }

    @Test
    fun aSceneTakesNoTypedOrChosenAnswer() {
        val play = RoundPlay(PackReader.parse(Fixtures.SCENE_JSON, Fixtures.SCENE_AUDIO).rounds.single())
        assertTrue(runCatching { play.type("手伝う") }.isFailure)
        assertTrue(runCatching { play.choose(0) }.isFailure)
        assertTrue(runCatching { play.tryAgain() }.isFailure)
        assertEquals(RoundPlay.Step.ASKING, play.step)
    }

    private val reading = PackReader.parse(Fixtures.READING_JSON, Fixtures.READING_AUDIO)

    private fun atFree(): RoundPlay = RoundPlay(reading.rounds[0]).apply { choose(0); next() }

    @Test
    fun freeAnswerWaitsForItsMark() {
        val play = atFree()
        play.typeFree("I waited for a friend at the station.")
        assertTrue(play.awaitingMark)
        assertEquals(1, play.results.size)                      // only the choice's
        assertThrows(IllegalStateException::class.java) { play.next() }
    }

    @Test
    fun tutorRightCountsAsRight() {
        val play = atFree()
        play.typeFree("I waited for a friend at the station.")
        play.markFree(ok = true, by = "tutor")
        assertFalse(play.awaitingMark)
        assertEquals(RoundPlay.Step.SHOWN, play.step)
        assertTrue(play.rightInTheEnd)
        assertEquals(AttemptResult("待つ", true, 1, Labels(), by = "tutor", answer = "I waited for a friend at the station."),
            play.results.last())
    }

    @Test
    fun selfMarkIsKeptAsSelf() {
        val play = atFree()
        play.typeFree("hmm")
        play.markFree(ok = true, by = "self")
        assertEquals("self", play.results.last().by)
    }

    @Test
    fun closeCountsAsWrong() {
        val play = atFree()
        play.typeFree("I wait friend station")
        play.markFree(ok = Verdicts.right("close"), by = "tutor")
        assertFalse(play.results.last().ok)
        assertTrue(Verdicts.right("also_right"))
    }

    @Test
    fun alsoRightOnClozeCountsRight() {
        val play = RoundPlay(pack.rounds[1])
        play.type("食べる")
        play.type("のんだ")
        play.judgedRight()
        assertTrue(play.rightInTheEnd)
        assertEquals(AttemptResult("飲む", true, 2, play.results.last().labels, by = "tutor", answer = "のんだ"), play.results.last())
    }

    @Test
    fun theSameAnswerRefusedTwiceWasRightTheFirstTime() {
        val play = RoundPlay(pack.rounds[1])
        play.type("のんだ")
        play.type("のんだ")
        play.judgedRight()
        assertEquals(listOf(AttemptResult("飲む", true, 1, play.results[0].labels, by = "tutor", answer = "のんだ")), play.results)
        assertTrue(play.rightInTheEnd)
        assertEquals(1, play.firstTry)
        assertEquals(1, play.rightAtLast)
    }

    @Test
    fun aRefusedAnswerAfterAnotherLeavesTheFirstMiss() {
        val play = RoundPlay(pack.rounds[1])
        play.type("たべる")
        play.type("のんだ")
        play.judgedRight()
        assertEquals(listOf(false, true), play.results.map { it.ok })
        assertEquals(0, play.firstTry)
    }

    @Test
    fun eachResultHasTheTimeItWasAnswered() {
        val times = ArrayDeque(listOf("2026-12-20T23:58:00", "2026-12-21T00:01:00"))
        val play = RoundPlay(pack.rounds[1]) { times.removeFirst() }
        play.type("たべる")
        play.type("のんだ")
        play.judgedRight()
        assertEquals(listOf("2026-12-20T23:58:00", "2026-12-21T00:01:00"), play.results.map { it.at })
        assertEquals("2026-12-21T00:01:00", dev.surasura.piyo.record.ResultJson.of(play.results.last()).at)
    }
}
