package dev.surasura.piyo.play

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

class AnswerTest {
    @Test
    fun normalisingDropsSpacesAndPunctuationAndFoldsWidthAndCase() {
        assertEquals("パンを食べる", Answer.normalise(" パンを　食べる。"))
        assertEquals("abc12", Answer.normalise("ＡＢＣ　１２！"))
        assertEquals("ﾊﾟﾝ".let { Answer.normalise(it) }, "パン")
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
