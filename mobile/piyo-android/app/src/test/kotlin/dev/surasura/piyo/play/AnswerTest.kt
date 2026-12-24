package dev.surasura.piyo.play

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

class AnswerTest {
    @Test
    fun normalisingDropsSpacesAndPunctuationAndFoldsWidthAndCase() {
        assertEquals("ぱんを食べる", Answer.normalise(" パンを　食べる。"))
        assertEquals("abc12", Answer.normalise("ＡＢＣ　１２！"))
        assertEquals("ぱん", Answer.normalise("ﾊﾟﾝ"))
        assertEquals("我吃饭", Answer.normalise("我吃饭，"))
    }

    @Test
    fun anAnswerMatchesAnyAcceptedForm() {
        assertTrue(Answer.matches("のむ", listOf("飲む", "のむ")))
        assertTrue(Answer.matches("飲む。", listOf("飲む", "のむ")))
        assertFalse(Answer.matches("飲んだ", listOf("飲む", "のむ")))
        assertFalse(Answer.matches("  。", listOf("飲む")))
    }

    @Test
    fun katakanaCountsAsHiragana() {
        assertEquals("ぱんをたべる", Answer.normalise("パンをたべる"))
        assertTrue(Answer.matches("ぱんを食べる", listOf("パンを食べる")))
        assertEquals("らーめん", Answer.normalise("ラーメン"))
    }

    @Test
    fun partsAcceptAnyMixOfWrittenFormsAndReadings() {
        val parts = listOf(listOf("明日", "あした"), listOf("は"), listOf("雨", "あめ"), listOf("が"),
            listOf("降る", "ふる"), listOf("かもしれない"))
        assertTrue(Answer.matches("明日は雨がふるかもしれない。", emptyList(), parts))
        assertTrue(Answer.matches("あしたはアメが降るかもしれない", emptyList(), parts))
        assertFalse(Answer.matches("明日は雨が降る", emptyList(), parts))
        assertFalse(Answer.matches("明日は雪が降るかもしれない", emptyList(), parts))
        assertTrue(Answer.matches("のむ", listOf("のむ"), parts))
    }

    @Test
    fun theDiffShowsWhatWasMissedAndWhatWasExtra() {
        val pieces = Answer.diff("パンを食べる。", "パンお食べる")
        assertEquals("パンを食べる。", pieces.filter { it.kind != Answer.Kind.EXTRA }.joinToString("") { it.text })
        assertEquals("パンお食べる", pieces.filter { it.kind != Answer.Kind.MISSED }.joinToString("") { it.text })
        assertEquals(listOf("を", "。"), pieces.filter { it.kind == Answer.Kind.MISSED }.map { it.text })
        assertEquals(listOf("お"), pieces.filter { it.kind == Answer.Kind.EXTRA }.map { it.text })
    }

    @Test
    fun theDiffOfTheSameLineIsOnePiece() {
        assertEquals(listOf(Answer.Piece("我吃饭", Answer.Kind.SAME)), Answer.diff("我吃饭", "我吃饭"))
    }
}
