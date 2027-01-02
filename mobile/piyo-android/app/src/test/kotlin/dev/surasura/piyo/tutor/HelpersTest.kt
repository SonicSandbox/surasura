package dev.surasura.piyo.tutor

import dev.surasura.piyo.pack.Item
import dev.surasura.piyo.pack.Labels
import dev.surasura.piyo.play.RoundPlay.Step
import kotlinx.coroutines.runBlocking
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

class HelpersTest {
    private val director = Item.Cloze("院長", "この{}です。", emptyList(), listOf(listOf("院長", "いんちょう")),
        null, "Den som leder ett barnhem.", null, Labels())
    private val choice = Item.Choice("Q1", "暇？", null, listOf("a", "b"), 0, null, null, "Casual.", null, Labels())
    private val scene = Item.Scene("遊ぶ", "遊ぼう！", "audio/s1.mp3", null, emptyList(), "Play.", null, Labels())

    @Test fun nothingShowsWhenTheTutorIsOff() =
        assertEquals(emptySet<String>(), Helpers.shown(director, Step.SHOWN, rightInTheEnd = false, typed = "院長さん", ready = false))

    @Test fun aNewHintShowsBesideTheHintOnTheRetry() =
        assertEquals(setOf(Helpers.HINT), Helpers.shown(director, Step.RETRY, false, "いん", true))

    @Test fun noNewHintWithoutAHint() =
        assertEquals(emptySet<String>(), Helpers.shown(director.copy(hint = null), Step.RETRY, false, "いん", true))

    @Test fun aTypedMissGetsWhyAndJudge() =
        assertEquals(setOf(Helpers.WHY, Helpers.JUDGE), Helpers.shown(director, Step.SHOWN, false, "院長さん", true))

    @Test fun whyOnAChoiceSendsThePickedOption() =
        assertEquals("b", Helpers.learnerAnswer(choice, typed = null, chosen = listOf(1)))

    @Test fun whyOnATypedItemSendsWhatWasTyped() =
        assertEquals("院長さん", Helpers.learnerAnswer(director, typed = "院長さん", chosen = emptyList()))

    @Test fun aChoiceMissGetsOnlyWhy() =
        assertEquals(setOf(Helpers.WHY), Helpers.shown(choice, Step.SHOWN, false, null, true))

    @Test fun aFreeAnswerGetsWhyOnlyOnceItIsMarked() {
        val free = Item.Free("待つ", "Translate: 駅で友達を待っていた。", "I was waiting for a friend at the station.", null,
            null, null, Labels())
        assertEquals(emptySet<String>(), Helpers.shown(free, Step.SHOWN, false, "I waited.", true, awaitingMark = true))
        assertEquals(setOf(Helpers.WHY), Helpers.shown(free, Step.SHOWN, false, "I waited.", true))
    }

    @Test fun aRightAnswerGetsNothing() =
        assertEquals(emptySet<String>(), Helpers.shown(director, Step.SHOWN, true, "院長", true))

    @Test fun aSceneGetsNothing() =
        assertEquals(emptySet<String>(), Helpers.shown(scene, Step.RETRY, false, null, true))

    @Test fun aRefusedHintIsAskedOnceMore() = runBlocking {
        val replies = ArrayDeque(listOf("Det är 院長.", "Den som leder ett barnhem."))
        var asked = 0
        assertEquals("Den som leder ett barnhem.", Helpers.newHint(director) { asked++; replies.removeFirst() })
        assertEquals(2, asked)
    }

    @Test fun twoRefusedHintsGiveNone() = runBlocking {
        var asked = 0
        assertEquals(null, Helpers.newHint(director) { asked++; "いんちょう" })
        assertEquals(2, asked)
    }

    @Test
    fun readyWithThePcAlone() {
        assertTrue(Helpers.ready(viaPc = true, linked = true, withKey = false, hasKey = false))
        assertFalse(Helpers.ready(viaPc = true, linked = false, withKey = false, hasKey = true))
        assertTrue(Helpers.ready(viaPc = false, linked = false, withKey = true, hasKey = true))
        assertFalse(Helpers.ready(viaPc = false, linked = true, withKey = false, hasKey = true))
    }
}
