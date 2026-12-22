package dev.surasura.piyo.record

import dev.surasura.piyo.pack.Item
import dev.surasura.piyo.pack.Labels
import dev.surasura.piyo.pack.Pack
import dev.surasura.piyo.pack.Round
import dev.surasura.piyo.play.DayPath
import dev.surasura.piyo.play.RoundPlay
import dev.surasura.piyo.play.Sky
import dev.surasura.piyo.play.Stone
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Rule
import org.junit.Test
import org.junit.rules.TemporaryFolder
import java.io.File

/** A round left before its end waits as it was, and its words already light their stars. */
class HalfwayTest {
    @get:Rule val tmp = TemporaryFolder()
    private val file get() = File(tmp.root, "halfway.json")

    private val words = listOf("冒険", "準備", "危険")
    private fun cloze(word: String) = Item.Cloze(word, "{}。", listOf(word), emptyList(), null, "about $word", null, Labels(pattern = "p"))
    private val fill = Round("c", "cloze", "Fill in", null, null, words.map(::cloze))
    private val hear = Round("d", "dictation", "Listen", null, null,
        words.map { Item.Dictation(it, "audio/a.mp3", it, listOf(it), emptyList(), null, null, Labels()) })
    private val pack = Pack("2026-12-22-day", "ja", null, "", listOf(fill, hear), date = "2026-12-22")
    private val note = AiNoteJson("冒険", "why", "m", "why?", "because")

    private fun half(play: RoundPlay, practice: Boolean = false, ai: List<AiNoteJson> = emptyList()) =
        Halfway(pack.id, play.round.roundId, "ja", play.round.kind, "2026-12-22T10:00:00", practice, play.state(), ai)

    /** Right first time, then missed once and right, then missed once. */
    private fun played() = RoundPlay(fill) { "2026-12-22T10:01:00" }.apply {
        type("冒険"); next(); type("x"); type("準備"); next(); type("y")
    }

    @Test
    fun aRoundGoesOnExactlyWhereItWasLeft() {
        val left = played()
        HalfwayStore(file).save(listOf(half(left, ai = listOf(note))))
        val back = HalfwayStore(file).load().single()
        val on = RoundPlay.from(fill, back.play)!!
        assertEquals(left.view(), on.view())
        assertEquals(left.results, on.results)
        assertEquals(listOf(note), back.ai)
        for (play in listOf(left, on)) { play.type("危険"); play.next() }
        assertTrue(on.finished)
        assertEquals(left.results.map { it.copy(at = null) }, on.results.map { it.copy(at = null) })
        assertEquals(left.bestStreak to left.rightAtLast, on.bestStreak to on.rightAtLast)
    }

    @Test
    fun aFreeAnswerStillWaitingForItsMarkWaitsOn() {
        val round = Round("w", "write", "Write", null, null, listOf(Item.Free("Q1", "Say it", "はい", null, null, null, Labels())))
        val on = RoundPlay.from(round, RoundPlay(round).apply { typeFree("うん") }.state())!!
        assertTrue(on.awaitingMark)
        on.markFree(true, "self")
        assertEquals("うん", on.results.single().answer)
    }

    @Test
    fun aSceneKeepsHowOftenItWasSaid() {
        val round = Round("s", "scene", "Scene", null, null, listOf("a", "b").map { Item.Scene(it, "line", "audio/a.mp3", "ask", emptyList(), null, null, Labels()) })
        val on = RoundPlay.from(round, RoundPlay(round).apply { said(); tryAgain(); said(); next() }.state())!!
        assertEquals(1, on.index)
        assertEquals(listOf(2), on.spoken.map { it.tries })
    }

    @Test
    fun whatDoesNotFitTheRoundStartsItAnew() {
        val state = played().state()
        assertNull(RoundPlay.from(fill.copy(items = fill.items.take(2)), state))
        assertNull(RoundPlay.from(fill, state.copy(index = -1)))
        file.writeText("{ half")
        assertEquals(emptyList<Halfway>(), HalfwayStore(file).load())
    }

    @Test
    fun aRoundOnlyLookedAtIsNotHalfway() {
        assertFalse(RoundPlay(fill).begun)
        assertTrue(RoundPlay(fill).apply { type("x") }.begun)
    }

    @Test
    fun theWordsRightSoFarLightTheirStars() {
        assertEquals(listOf(1, 0, 0), Sky.of(pack, emptyList(), listOf(half(played()))).map { it.level })
        assertEquals(listOf(true, false, false), Sky.of(pack, emptyList(), listOf(half(played()))).map { it.named })
        assertEquals(listOf(0, 0, 0), Sky.of(pack, emptyList(), listOf(half(played(), practice = true))).map { it.level })
        assertEquals(listOf(0, 0, 0), Sky.of(pack, emptyList(), listOf(half(played()).copy(packId = "other"))).map { it.level })
    }

    @Test
    fun theStoneSaysHowFarItCame() {
        val stones = DayPath.of(pack, emptyList(), listOf(half(played())))
        assertEquals(listOf(2, null), stones.map { it.begun })                  // the third is still being asked
        assertEquals(Stone.State.NEXT, stones[0].state)
        val shown = DayPath.of(pack, emptyList(), listOf(half(RoundPlay(fill).apply { type("冒険") })))
        assertEquals(1, shown[0].begun)
        val replay = PhoneRound("p", pack.id, "c", "ja", "cloze", "", "", emptyList())
        assertNull(DayPath.of(pack, listOf(replay), listOf(half(played(), practice = true)))[0].begun)
    }

    /** Once the day has turned no screen leads to it, unless its pack is still the one on Today. */
    @Test
    fun aRoundOfADayGoneByCannotGoOn() {
        val left = listOf(half(played()))
        assertEquals(left, Halfway.sort(left, listOf(pack), "2026-12-23", home = pack.id).first)
        assertEquals(left, Halfway.sort(left, listOf(pack), "2026-12-23", home = "2026-12-23-day").second)
        assertEquals(left, Halfway.sort(left, listOf(pack), "2026-12-21", home = "2026-12-21-day").first)
        assertEquals(left, Halfway.sort(left, listOf(pack.copy(date = null)), "2026-12-23", home = "2026-12-23-day").first)
    }

    /** Its pack made again or gone: the round can't go on, but what the tutor and the learner wrote is kept. */
    @Test
    fun aRoundWhosePackIsGoneKeepsOnlyItsNotes() {
        val (stay, gone) = Halfway.sort(listOf(half(played()), half(played(), ai = listOf(note)).copy(roundId = "old")), listOf(pack), "2026-12-22", pack.id)
        assertEquals(listOf("c"), stay.map { it.roundId })
        val kept = Keep.left(gone.single(), "2026-12-22T11:00:00", "phone-x")
        assertNotNull(kept)
        assertTrue(kept!!.practice && kept.results.isEmpty())
        assertEquals(listOf(note), kept.ai)
        assertNull(Keep.left(half(played()), "", "phone-x"))
    }
}
