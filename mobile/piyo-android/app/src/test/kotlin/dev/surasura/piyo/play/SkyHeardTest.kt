package dev.surasura.piyo.play

import dev.surasura.piyo.pack.Item
import dev.surasura.piyo.pack.Labels
import dev.surasura.piyo.pack.Pack
import dev.surasura.piyo.pack.Round
import dev.surasura.piyo.record.PhoneRound
import dev.surasura.piyo.record.ResultJson
import org.junit.Assert.assertEquals
import org.junit.Test

/** A dictation's star is about its word: a slip elsewhere in the line doesn't put it out. */
class SkyHeardTest {
    private fun lit(word: String, text: String, parts: List<List<String>>, typed: String): Boolean {
        val round = Round("d", "dictation", "d", null, null, listOf(Item.Dictation(word, "audio/d.mp3", text, emptyList(), parts, null, null, Labels())))
        val pack = Pack("p", "ja", null, "", listOf(round), date = "2026-12-22")
        val play = PhoneRound("1", "p", "d", "ja", "dictation", "", "", listOf(ResultJson(word, false, 1, note = typed), ResultJson(word, true, 2)))
        return Sky.of(pack, listOf(play)).single().lit
    }

    private val jump = listOf(listOf("瞬間", "しゅんかん"), listOf("移動", "いどう"), listOf("できたら"), listOf("楽", "らく"), listOf("な"), listOf("のに"), listOf("なあ"))

    @Test
    fun aSlipElsewhereInTheLineLeavesTheWordRight() {
        assertEquals(true, lit("瞬間移動", "瞬間移動できたら楽なのになあ。", jump, "瞬間移動できたら楽なのにな"))
        assertEquals(true, lit("瞬間移動", "瞬間移動できたら楽なのになあ。", jump, "しゅんかん移動できたららく"))
    }

    @Test
    fun theWordItselfWrongStaysDark() {
        val parts = listOf(listOf("急", "きゅう"), listOf("に"), listOf("言われて", "いわれて"), listOf("戸惑い", "とまどい"), listOf("しか"), listOf("なかった"), listOf("よ"))
        assertEquals(false, lit("戸惑い", "急に言われて、戸惑いしかなかったよ。", parts, "急に言われて、ともどい"))
    }

    /** One kana is found in nearly any line, so it proves nothing; one kanji does. */
    @Test
    fun aSingleKanaProvesNothing() {
        assertEquals(false, lit("は", "それは樽。", listOf(listOf("それ"), listOf("は"), listOf("樽", "たる")), "はい"))
        assertEquals(true, lit("樽", "それは樽。", listOf(listOf("それ"), listOf("は"), listOf("樽", "たる")), "これは樽"))
    }

    @Test
    fun aWordTheLineWritesInAnotherFormIsLeftAlone() =
        assertEquals(false, lit("歩く", "駅まで歩いた。", listOf(listOf("駅", "えき"), listOf("まで"), listOf("歩いた", "あるいた")), "駅に歩いた"))
}
