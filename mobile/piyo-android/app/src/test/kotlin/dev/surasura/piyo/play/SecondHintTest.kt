package dev.surasura.piyo.play

import dev.surasura.piyo.pack.Item
import dev.surasura.piyo.pack.Labels
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Test

class SecondHintTest {
    @Test
    fun kanaFormIsPreferred() {
        assertEquals("う＿＿＿＿ (5)", SecondHint.shape(listOf("打ち切った", "うちきった"), emptyList()))
    }

    @Test
    fun katakanaCountsAsKana() {
        assertEquals("か＿＿ (3)", SecondHint.shape(listOf("カメラ"), emptyList()))
    }

    @Test
    fun partsGiveTheShape() {
        assertEquals("あ＿＿＿ (4)", SecondHint.shape(emptyList(), listOf(listOf("歩いて", "あるいて"))))
    }

    /** Other words may fit the blank too: the hint is for the word asked for, not for a shorter one. */
    @Test
    fun aSynonymThatAlsoFitsNeverGivesTheShape() {
        val accepted = listOf("上出来", "じょうでき", "まし")
        assertEquals("じ＿＿＿＿ (5)", SecondHint.shape(accepted, listOf(listOf("上出来", "じょうでき"))))
        assertEquals("じ＿＿＿＿ (5)", SecondHint.shape(accepted, emptyList()))
        assertEquals("じ＿＿＿＿ (5)", SecondHint.shape(accepted, listOf(listOf("上出来"))))
        assertEquals("上＿＿ (3)", SecondHint.shape(listOf("上出来", "最高"), emptyList()))
    }

    /** No kana-only form: the shortest form's first character, and never a one-character answer itself. */
    @Test
    fun kanjiOnlyAnswerShowsOnlyItsShape() {
        assertEquals("＿ (1)", SecondHint.shape(listOf("樽"), emptyList()))
        assertEquals("梅＿＿ (3)", SecondHint.shape(listOf("梅干し"), emptyList()))
    }

    @Test
    fun greyedSkipsAnswerAndChosen() {
        val item = Item.Choice("Q1", "?", null, listOf("a", "b", "c", "d"), answer = 0, explanation = null,
            exampleAudio = null, hint = null, translation = null, labels = Labels())
        assertEquals(2, SecondHint.greyed(item, listOf(1)))
        assertEquals(1, SecondHint.greyed(item, emptyList()))
        val two = item.copy(choices = listOf("a", "b"))
        assertNull(SecondHint.greyed(two, listOf(1)))
    }

    @Test
    fun greyingNeverLeavesOnlyTheAnswer() {
        val three = Item.Choice("Q1", "?", null, listOf("a", "b", "c"), answer = 0, explanation = null,
            exampleAudio = null, hint = null, translation = null, labels = Labels())
        assertNull(SecondHint.greyed(three, listOf(1)))
    }
}
