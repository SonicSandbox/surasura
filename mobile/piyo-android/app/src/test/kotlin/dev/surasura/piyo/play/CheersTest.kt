package dev.surasura.piyo.play

import dev.surasura.piyo.pack.Item
import dev.surasura.piyo.pack.Labels
import dev.surasura.piyo.pack.Round
import org.junit.Assert.assertEquals
import org.junit.Test

class CheersTest {
    private fun round(kind: String, items: Int) = Round("r", kind, "t", null, null, List(items) { i ->
        Item.Choice("Q$i", "p", null, listOf("a", "b"), 0, null, null, null, null, Labels())
    })

    /** Plays [answers]: per item, the choices picked in order (0 is right). */
    private fun play(kind: String, vararg answers: List<Int>): Pair<RoundPlay, List<Cheer>> {
        val play = RoundPlay(round(kind, answers.size))
        val cheers = mutableListOf<Cheer>()
        answers.forEachIndexed { i, picks ->
            picks.forEach { play.choose(it); cheers += Cheers.after(play.view()) }
            if (i < answers.lastIndex) play.next()
        }
        play.next()
        return play to cheers
    }

    @Test
    fun eachAnswerGetsItsCheerAndAStreakOnItsMilestones() {
        val (_, cheers) = play("quiz", listOf(0), listOf(0), listOf(0), listOf(1, 0), listOf(0))
        assertEquals(listOf(Cheer.Right, Cheer.Right, Cheer.Streak(3), Cheer.Miss, Cheer.Right, Cheer.Right), cheers)
    }

    @Test
    fun aRunSoundsHigherWithEachAnswerWithinWhatThePhoneCanPlay() {
        val notes = (0..30).map(Cheers::note)
        assertEquals(notes.sorted(), notes)
        assertEquals(0 to 12, notes[1] to notes.last())
    }

    @Test
    fun aSecondMissIsStillAMissNeverAStreak() {
        val (play, cheers) = play("quiz", listOf(1, 1))
        assertEquals(listOf(Cheer.Miss, Cheer.Miss), cheers)
        assertEquals(0, play.view().streak)
    }

    @Test
    fun allRightFirstTimeIsAPerfectRound() {
        val (play, _) = play("quiz", listOf(0), listOf(0))
        assertEquals(listOf(Badge.Perfect), Badges.of(play))
    }

    @Test
    fun aPerfectDictationIsSharpEars() {
        val (play, _) = play("dictation", listOf(0), listOf(0))
        assertEquals(listOf(Badge.SharpEars), Badges.of(play))
    }

    @Test
    fun everyMissPutRightIsAComebackAndALongStreakCounts() {
        val (play, _) = play("quiz", listOf(1, 0), listOf(0), listOf(0), listOf(0), listOf(0), listOf(0))
        assertEquals(listOf(Badge.Streak(5), Badge.Comeback), Badges.of(play))
    }

    @Test
    fun aRoundWithAnItemLeftWrongEarnsNothing() {
        val (play, _) = play("quiz", listOf(1, 1), listOf(0))
        assertEquals(emptyList<Badge>(), Badges.of(play))
    }
}
