package dev.surasura.piyo.play

import dev.surasura.piyo.pack.Item
import dev.surasura.piyo.pack.Labels
import dev.surasura.piyo.pack.Pack
import dev.surasura.piyo.pack.Round
import dev.surasura.piyo.record.Back
import dev.surasura.piyo.record.Extra
import dev.surasura.piyo.record.ExtraStore
import dev.surasura.piyo.record.Light
import dev.surasura.piyo.record.PhoneRound
import dev.surasura.piyo.record.ResultJson
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Rule
import org.junit.Test
import org.junit.rules.TemporaryFolder
import java.io.File
import java.time.LocalDate

class BonusTest {
    @get:Rule val folder = TemporaryFolder()
    private val none = Labels()
    private val words = listOf("冒険", "準備", "危険", "樽")

    private fun cloze(word: String, hint: String? = "about it", answer: String = word) =
        Item.Cloze(word, "それは{}だ。", listOf(answer, "かな"), listOf(listOf(answer, "かな")), "audio/c.mp3", hint, null, none)
    private fun dictation(word: String, text: String = "これは${word}です。") = Item.Dictation(word, "audio/d.mp3", text, listOf(text), emptyList(), null, null, none)

    private fun pack(date: String = "2026-12-22", hint: String? = "about it", kinds: List<String> = listOf("cloze", "dictation"), words: List<String> = this.words) =
        Pack("$date-day", "ja", null, "", kinds.map { kind ->
            Round("$date-$kind", kind, kind, null, null, words.map { if (kind == "cloze") cloze(it, hint) else dictation(it) })
        }, date = date)

    private fun played(pack: Pack, kind: String, right: List<String>) = PhoneRound("p$kind${pack.id}", pack.id, "${pack.date}-$kind", "ja", kind, "", "",
        words.map { ResultJson(it, it in right, 1) })

    private fun win(pack: Pack, extra: Extra, task: BonusTask) = extra.copy(lights = extra.lights + Light(pack.id, task.word, task.kind!!, ""))

    @Test
    fun aDarkWordIsHeardChosenAndWritten() {
        val pack = pack()
        val offer = Bonus.offer(pack, Sky.of(pack, listOf(played(pack, "cloze", words - "樽"), played(pack, "dictation", words - "樽"))))!!
        assertEquals(1, offer.dark)
        assertEquals("樽", offer.tasks.first().word)
        assertTrue(offer.tasks[0].item is Item.Look)
        val choice = offer.tasks[1].item as Item.Choice
        assertEquals("樽", choice.choices[choice.answer])
        assertEquals(3, choice.choices.distinct().size)
        assertFalse("樽" in choice.prompt)
        assertEquals(listOf(null, null, "cloze"), offer.tasks.take(3).map { it.kind })
        assertEquals(listOf(1, 2, 3), offer.tasks.take(3).map { it.step })
    }

    /** The button stays until every star is full, and it always gets there, whatever the pack holds. */
    @Test
    fun everyRoundBringsAWordOneMoreWayUntilAllAreFull() {
        for (pack in listOf(pack(), pack(hint = null), pack(words = (1..15).map { "語$it" }))) {
            var extra = Extra()
            var rounds = 0
            while (true) {
                val stars = Sky.of(pack, emptyList(), extra = extra)
                val offer = Bonus.offer(pack, stars) ?: break
                assertTrue(offer.words <= Bonus.WORDS)
                val before = stars.associate { it.word to it.level }
                offer.tasks.filter { it.kind != null }.forEach { extra = win(pack, extra, it) }
                Sky.of(pack, emptyList(), extra = extra).forEach { if (it.word in offer.tasks.map { t -> t.word }) assertEquals(before[it.word]!! + 1, it.level) }
                assertTrue(++rounds < 50)
            }
            assertTrue(Sky.of(pack, emptyList(), extra = extra).all { it.level == 3 })
        }
    }

    @Test
    fun nothingIsOfferedThatThePackCannotAsk() {
        val pack = pack(kinds = listOf("dictation"), words = listOf("樽"))
        val extra = Extra(listOf(Light(pack.id, "樽", "dictation", "")))
        assertNull(Bonus.offer(pack, Sky.of(pack, emptyList(), extra = extra)))
    }

    @Test
    fun theDaysOwnRoundsCount() {
        val pack = pack()
        val offer = Bonus.offer(pack, Sky.of(pack, listOf(played(pack, "cloze", words), played(pack, "dictation", words))))!!
        assertEquals(0, offer.dark)
        assertEquals(List(4) { Bonus.RECALL }, offer.tasks.map { it.kind })
        assertEquals("{}", (offer.tasks[0].item as Item.Cloze).line)
    }

    /** Another word that fits the sentence is right there, but not when only the meaning is given. */
    @Test
    fun fromTheMeaningOnlyTheWordItselfIsRight() {
        val fits = Item.Cloze("上出来", "それは{}だ。", listOf("上出来", "まし"), listOf(listOf("上出来", "じょうでき")), null, "very good", null, none)
        val pack = Pack("2026-12-22-day", "ja", null, "", listOf(Round("c", "cloze", "c", null, null, listOf(fits))), date = "2026-12-22")
        val task = Bonus.offer(pack, listOf(Star("上出来", null, null, listOf("cloze"), true, 0f, 0f)))!!.tasks.single()
        assertEquals(Bonus.RECALL, task.kind)
        fun first(typed: String) = BonusPlay("", listOf(task), carry = false).let { it.play.type(typed); it.play.results.first().ok }
        assertFalse(first("まし"))
        assertTrue(first("上出来"))
        assertTrue(first("じょうでき"))
    }

    /** A blank that asks for another form can't be asked for from the word's meaning. */
    @Test
    fun aBentWordIsChosenInstead() {
        val pack = Pack("2026-12-22-day", "ja", null, "", listOf(
            Round("c", "cloze", "c", null, null, listOf(cloze("歩く", answer = "歩いた"), cloze("走る", answer = "走った"))),
            Round("d", "dictation", "d", null, null, listOf(dictation("歩く", "駅まで歩いた。"), dictation("走る", "走った。")))), date = "2026-12-22")
        val star = Star("歩く", null, null, listOf("cloze", "dictation"), true, 0f, 0f)
        val task = Bonus.offer(pack, listOf(star))!!.tasks.single()
        assertEquals(Bonus.CHOOSE, task.kind)
        assertEquals(setOf("歩いた", "走った"), (task.item as Item.Choice).choices.toSet())
    }

    @Test
    fun aDayMadeAgainKeepsTheLightOfItsWords() {
        val old = pack()
        val new = old.copy(rounds = old.rounds.map { it.copy(roundId = "new-" + it.roundId) })
        val extra = Extra(listOf(Light(old.id, "樽", "cloze", "")))
        assertEquals(listOf("樽"), Sky.of(new, emptyList(), extra = extra).filter { it.lit }.map { it.word })
    }

    private fun BonusPlay.answer(right: Boolean) {
        when (val item = play.item) {
            is Item.Look -> Unit
            is Item.Choice -> { if (!right) play.choose((item.answer + 1) % item.choices.size); play.choose(item.answer) }
            else -> { if (!right) play.type("ちがう"); play.type((item as? Item.Cloze)?.answer ?: (item as Item.Dictation).text) }
        }
    }

    @Test
    fun aWordMissedIsAskedOnceMoreAtTheEnd() {
        val pack = pack()
        val full = Star("樽", null, null, listOf("dictation"), true, 0f, 0f)
        val bonus = BonusPlay("", Bonus.offer(pack, listOf(full, full.copy(word = "危険")))!!.tasks, carry = false)
        bonus.answer(false)
        assertEquals(false, bonus.settle()!!.right)
        assertNull(bonus.settle())                                  // once an item
        bonus.play.next()
        bonus.answer(true)
        assertEquals(true, bonus.settle()!!.right)
        bonus.play.next()
        assertTrue(bonus.task.again)
        bonus.answer(true)
        assertEquals("樽", bonus.settle()!!.task.word)
        bonus.play.next()
        assertTrue(bonus.play.finished)
        assertEquals(2 to 2, bonus.won to bonus.words)
    }

    @Test
    fun twoMissesEndIt() {
        val bonus = BonusPlay("", Bonus.offer(pack(), listOf(Star("樽", null, null, listOf("dictation"), true, 0f, 0f)))!!.tasks, carry = false)
        repeat(2) { bonus.answer(false); bonus.settle(); bonus.play.next() }
        assertTrue(bonus.play.finished)
        assertEquals(0, bonus.won)
    }

    private val today = LocalDate.parse("2026-12-23")

    @Test
    fun onlyWordsAnsweredAndNeverRightComeBack() {
        val pack = pack()
        val kept = listOf(played(pack, "cloze", listOf("冒険")), played(pack, "dictation", listOf("準備")))
        val lit = Extra(listOf(Light(pack.id, "樽", "cloze", "")))      // lit in the evening: still asked after the night
        val carry = Carry.of(listOf(pack), kept, lit, null, today)!!
        assertEquals(listOf("危険", "樽"), carry.left.map { it.second })
        assertTrue(carry.yesterday)
        assertNull("a day never played", Carry.of(listOf(pack), emptyList(), Extra(), null, today))
        assertEquals("new today", listOf("危険"), Carry.of(listOf(pack), kept, lit, pack("2026-12-23", words = listOf("樽")), today)!!.left.map { it.second })
    }

    @Test
    fun aWordComesBackUntilItIsRightForThreeDaysAtMost() {
        val pack = pack()
        val kept = listOf(played(pack, "cloze", listOf("冒険", "準備")))
        fun on(day: String, vararg back: Back) = Carry.of(listOf(pack), kept, Extra(back = back.toList()), null, LocalDate.parse(day))
        val missed = Back(pack.id, "樽", "2026-12-23", false)
        val right = Back(pack.id, "危険", "2026-12-23", true)
        on("2026-12-23", missed, right)!!.let { assertEquals(0 to 2, it.left.size to it.done) }
        on("2026-12-24", missed, right)!!.let { assertEquals(listOf("樽"), it.left.map { w -> w.second }); assertFalse(it.yesterday) }
        assertEquals(1, on("2026-12-25", missed, right)!!.left.size)
        assertNull(on("2026-12-26", missed, right))
    }

    @Test
    fun aWordMissedAfterTheNightIsGoneThroughButNotCleared() {
        val pack = pack()
        val carry = Carry.of(listOf(pack), listOf(played(pack, "cloze", words - "樽")), Extra(), null, today)!!
        val play = BonusPlay("", carry.tasks, carry = true)
        play.answer(false)
        assertEquals(false, play.settle()!!.right)
        assertEquals(4, play.play.round.items.size)
        repeat(3) {
            play.play.next()
            play.answer(true)
            assertNull(play.settle())
        }
        play.play.next()
        assertTrue(play.play.finished)
        assertEquals(0, play.won)
    }

    @Test
    fun whatWasEarnedIsKept() {
        val file = File(folder.root, "extra.json")
        assertEquals(Extra(), ExtraStore(file).load())
        val extra = Extra(listOf(Light("r", "樽", "cloze", "2026-12-22T20:00:00")), listOf(Back("r", "樽", "2026-12-23", true)))
        ExtraStore(file).save(extra)
        assertEquals(extra, ExtraStore(file).load())
    }
}
