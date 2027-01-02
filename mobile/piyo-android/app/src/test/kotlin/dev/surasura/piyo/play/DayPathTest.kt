package dev.surasura.piyo.play

import dev.surasura.piyo.pack.DayWords
import dev.surasura.piyo.pack.Item
import dev.surasura.piyo.pack.Labels
import dev.surasura.piyo.pack.Pack
import dev.surasura.piyo.pack.Round
import dev.surasura.piyo.record.PhoneRound
import dev.surasura.piyo.record.ResultJson
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

class DayPathTest {
    private val none = Labels()

    private fun cloze(word: String) = Item.Cloze(word, "{}。", listOf(word), emptyList(), null, "about $word", null, none)
    private fun dictation(word: String) = Item.Dictation(word, "audio/a.mp3", word, listOf(word), emptyList(), null, null, none)
    private fun free(word: String) = Item.Free(word, "Say it", word, null, null, null, none)

    private fun round(id: String, kind: String, words: List<String>) = Round(id, kind, id, null, null, words.map {
        when (kind) { "cloze" -> cloze(it); "dictation" -> dictation(it); else -> free(it) }
    })

    private fun pack(words: List<String>, date: String? = "2026-12-22", vararg more: Round) = Pack("2026-12-22-day", "ja", null, "",
        words.chunked(20).flatMapIndexed { i, part -> listOf(round("c$i", "cloze", part), round("d$i", "dictation", part)) } + more,
        date = date)

    private fun played(from: String, kind: String, right: List<String>, missed: List<String> = emptyList(), practice: Boolean = false,
                       pack: String = "2026-12-22-day") = PhoneRound("p-$from", pack, from, "ja", kind, "", "",
        right.map { ResultJson(it, true, 1) } + missed.flatMap { listOf(ResultJson(it, false, 1), ResultJson(it, true, 2)) },
        practice = practice)

    private val words = listOf("冒険", "準備", "危険")

    @Test
    fun aStoneARoundWithTheNextOneMarked() {
        val stones = DayPath.of(pack(words, more = arrayOf(round("r", "reading", listOf("Q1")))),
            listOf(played("c0", "cloze", listOf("冒険", "準備"), listOf("危険"))))
        assertEquals(listOf(Stone.State.DONE, Stone.State.NEXT, Stone.State.LATER), stones.map { it.state })
        assertEquals(2 to 3, stones[0].right to stones[0].items)
        assertNull(stones[1].right)
        assertEquals(listOf(1, 1, 1), stones.map { it.parts })
    }

    /** Rounds may be played in any order: the next one is the first left. */
    @Test
    fun aRoundPlayedOutOfOrderLeavesTheFirstOneNext() =
        assertEquals(listOf(Stone.State.NEXT, Stone.State.DONE),
            DayPath.of(pack(words), listOf(played("d0", "dictation", words))).map { it.state })

    @Test
    fun aHundredWordsAreFiveOfEachKindNumbered() {
        val stones = DayPath.of(pack((1..100).map { "語$it" }), emptyList())
        assertEquals(10, stones.size)
        assertEquals(listOf(1 to 5, 1 to 5, 2 to 5), stones.take(3).map { it.part to it.parts })
    }

    @Test
    fun practiceAndOtherPacksDoNothingToThePath() =
        assertEquals(listOf(Stone.State.NEXT, Stone.State.LATER), DayPath.of(pack(words), listOf(
            played("c0", "cloze", emptyList(), practice = true), played("c0", "cloze", words, pack = "other"))).map { it.state })

    @Test
    fun theDaysWordsAreThoseBothRoundsHave() {
        assertEquals(words, DayWords.of(pack(words)))
        assertEquals(words, DayWords.of(Pack("x", "ja", null, "", listOf(round("c", "cloze", words), round("d", "dictation", words + "余分")), date = "2026-12-22")))
        assertEquals(emptyList<String>(), DayWords.of(pack(words, date = null)))     // a round made now is no day
        assertEquals(emptyList<String>(), DayWords.of(Pack("x", "ja", null, "", listOf(round("w", "write", listOf("Q1"))), date = "2026-12-22")))
    }

    @Test
    fun aStarIsLitByEachKindOfRoundItWasRightFirstTimeIn() {
        val day = pack(words, more = arrayOf(round("p", "produce", listOf("冒険"))))
        val stars = Sky.of(day, listOf(played("c0", "cloze", listOf("冒険", "準備"), listOf("危険")),
            played("d0", "dictation", listOf("冒険"), listOf("準備", "危険")), played("p", "produce", listOf("冒険"))))
        assertEquals(listOf(3, 1, 0), stars.map { it.level })
        assertEquals(listOf("cloze", "dictation", "produce"), stars[0].kinds)
        assertEquals(2, stars.count { it.lit })
    }

    /** A name in the sky must not give away a Fill in still to come. */
    @Test
    fun anUnlitWordIsNamedOnlyOnceItsRoundsArePlayed() {
        assertFalse(Sky.of(pack(words), emptyList())[2].named)
        val half = Sky.of(pack(words), listOf(played("c0", "cloze", listOf("冒険"), listOf("準備", "危険"))))
        assertEquals(listOf(true, false, false), half.map { it.named })
        val done = Sky.of(pack(words), listOf(played("c0", "cloze", listOf("冒険"), listOf("準備", "危険")), played("d0", "dictation", emptyList(), words)))
        assertTrue(done.all { it.named })
    }

    /** A day made again keeps the light of the words still in it. */
    @Test
    fun aDayMadeAgainKeepsTheStarsOfItsWords() =
        assertEquals(listOf(1, 0), Sky.of(pack(listOf("冒険", "旅")), listOf(played("gone", "cloze", listOf("冒険", "準備")))).map { it.level })

    @Test
    fun starsKeepApartAndInsideTheSkyWhateverTheNumber() {
        for (n in listOf(1, 2, 5, 12, 13, 20, 21, 37, 60, 100, 140)) {
            val stars = Sky.of(pack((1..n).map { "語$it" }), emptyList())
            assertEquals(n, stars.size)
            assertTrue("$n inside", stars.all { it.x in 0f..1f && it.y in 0f..1f })
            val least = stars.indices.flatMap { a -> (a + 1 until n).map { b ->
                Math.hypot((stars[a].x - stars[b].x) * 350.0, (stars[a].y - stars[b].y) * 440.0) } }.minOrNull() ?: 999.0
            assertTrue("$n: $least dp apart", least > (if (n <= 20) 44 else if (n <= 100) 18 else 14))
        }
    }

    @Test
    fun theSameDayIsAlwaysTheSameSky() = assertEquals(Sky.of(pack(words), emptyList()), Sky.of(pack(words), emptyList()))

    @Test
    fun linesJoinOnlyLitNeighbours() {
        val all = (1..12).map { "語$it" }
        val stars = Sky.of(pack(all), listOf(played("c0", "cloze", all - "語4" - "語9", listOf("語4", "語9"))))
        val lines = Sky.lines(stars)
        assertTrue(lines.isNotEmpty() && lines.all { (a, b) -> b == a + 1 && stars[a].lit && stars[b].lit })
    }

    @Test
    fun atMostTwelveBellsRiseUpTheScale() {
        assertEquals(emptyList<Int>(), Sky.bells(0))
        assertEquals(3, Sky.bells(3).size)
        assertEquals(12, Sky.bells(100).size)
        assertTrue(Sky.bells(100).zipWithNext().all { (a, b) -> b > a })
    }

    @Test
    fun aTapFindsTheNearestStarWithinReach() {
        val stars = Sky.of(pack(words), emptyList())
        assertEquals(1, Sky.at(stars, stars[1].x * 350 + 10, stars[1].y * 440 - 10, 350f, 440f, reach = 30f))
        assertNull(Sky.at(stars, -200f, -200f, 350f, 440f, reach = 30f))
    }
}
