package dev.surasura.piyo.sync

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

class DaysTest {
    private val today = "2026-12-22"

    private fun here(date: String, vararg words: String) = LocalDay(date, "$date-day", words.toList())
    private fun check(date: String, stay: List<String>, moved: List<String> = emptyList(), new: List<String> = emptyList()) =
        DayCheck(date, "$date-day", stay, moved, new)

    @Test
    fun aDaysStateSaysHowManyWordsMovedOrCameIn() {
        val rows = Days.rows(listOf(here("2026-12-23", "a", "b"), here("2026-12-24", "c", "d"), here("2026-12-25", "e"), here("2026-12-21", "z")),
            DaysAnswer(true, days = listOf(check("2026-12-23", listOf("a", "b")), check("2026-12-24", listOf("c"), listOf("d"), listOf("x")),
                check("2026-12-25", listOf("e"), new = listOf("f", "g", "h")))), today)
        assertEquals(listOf("2026-12-23", "2026-12-24", "2026-12-25"), rows.map { it.date })          // a day gone isn't listed
        assertEquals(listOf(DayState.Matches, DayState.Moved(1, 2), DayState.Added(3)), rows.map { it.state })
        assertEquals(listOf("2026-12-24", "2026-12-25"), Days.changed(rows).map { it.date })
    }

    @Test
    fun withoutAnAnswerFromAnkiNothingIsCalledChanged() {
        for (answer in listOf(null, DaysAnswer(false, "Open Anki on the PC, then try again.", listOf(DayCheck("2026-12-23", "2026-12-23-day"))))) {
            val rows = Days.rows(listOf(here("2026-12-23", "a")), answer, today)
            assertEquals(listOf(DayState.NotChecked), rows.map { it.state })
            assertTrue(Days.changed(rows).isEmpty())
        }
    }

    /** The PC made the day again, or a new one: the phone has it after the next Sync. */
    @Test
    fun aPackOnlyThePcHasWaitsForSync() {
        val rows = Days.rows(listOf(here("2026-12-23", "a")),
            DaysAnswer(true, days = listOf(check("2026-12-23", listOf("b")), check("2026-12-24", listOf("c")))), today)
        assertEquals(listOf(DayState.OnPc, DayState.OnPc), rows.map { it.state })
        assertEquals(listOf(listOf("b"), listOf("c")), rows.map { it.words })
    }

    @Test
    fun oneDayAloneWarnsWhenOthersChangedToo() {
        val rows = Days.rows(emptyList(), DaysAnswer(true, days = listOf(check("2026-12-23", listOf("a")),
            check("2026-12-24", emptyList(), listOf("b")), check("2026-12-25", emptyList(), listOf("c")))), today)
        assertEquals(listOf("2026-12-24", "2026-12-25"), Days.togetherWith("2026-12-24", rows))
        assertEquals(listOf("2026-12-23"), Days.togetherWith("2026-12-23", rows))                 // it matches: nothing moves
        assertEquals(listOf("2026-12-24"), Days.togetherWith("2026-12-24", rows.take(2)))
    }

    @Test
    fun moreThanThreeDaysIsFarAhead() {
        assertFalse(Days.far(3))
        assertTrue(Days.far(4))
    }

    @Test
    fun theAnswerIsReadAndAnOddOneIsNone() {
        val answer = PrepareReplies.days("""{"checked": true, "later": 1, "days": [{"date": "2026-12-23", "pack": "p", "stay": ["a"], "moved": [], "new": ["b"]}]}""")!!
        assertEquals(DayCheck("2026-12-23", "p", listOf("a"), emptyList(), listOf("b")), answer.days.single())
        assertNull(PrepareReplies.days("[]"))
    }

    /** Its old pack is still there, so only the asking tells a failed redo from a day that was made after all. */
    @Test
    fun aRedoThatFailedIsShownThoughItsOldPackIsThere() {
        val job = JobView(listOf(JobDay("2026-12-24", "failed", why = "Anki"), JobDay("2026-12-25", "failed", why = "Anki")))
        val shown = Prepare.shown(job, listOf("2026-12-24", "2026-12-25"), today, again = setOf("2026-12-24"))!!
        assertEquals(listOf("failed", "done"), shown.days.map { it.state })
        assertEquals("Anki", shown.days[0].why)
    }

    @Test
    fun aDayIsFetchedOnceWhenItGetsReady() {
        val before = JobView(listOf(JobDay("2026-12-24", "voices"), JobDay("2026-12-25", "waiting")))
        val now = JobView(listOf(JobDay("2026-12-24", "done", "p"), JobDay("2026-12-25", "writing")))
        assertEquals(listOf("2026-12-24"), Prepare.gotReady(before, now))
        assertEquals(emptyList<String>(), Prepare.gotReady(now, now))
        assertEquals(emptyList<String>(), Prepare.gotReady(null, now))                // seen for the first time: Sync has it
    }

    @Test
    fun theTimeLeftShrinksAsADayIsMade() {
        assertEquals(15, Days.minutes(3))
        assertEquals(10, Days.minutesLeft(JobView(listOf(JobDay("a", "waiting"), JobDay("b", "waiting")))))
        assertEquals(7, Days.minutesLeft(JobView(listOf(JobDay("a", "voices"), JobDay("b", "waiting")))))
        assertEquals(0, Days.minutesLeft(JobView(listOf(JobDay("a", "done"), JobDay("b", "failed")))))
        assertEquals(0, Days.minutesLeft(null))
    }

    /** "Play it as it is" is only for a day this phone has a pack for. */
    @Test
    fun aDayOnlyOnThePcCannotBePlayedYet() {
        val rows = Days.rows(listOf(here("2026-12-23", "a")), DaysAnswer(true, days = listOf(check("2026-12-23", listOf("b")), check("2026-12-24", listOf("c")))), today)
        assertEquals(listOf(true, false), rows.map { it.here })
    }

    /** The PC refuses more than 14 days at once, so the question never asks for more. */
    @Test
    fun atMostFourteenDaysAreMadeTogether() {
        val dates = (1..20).map { "2027-01-%02d".format(it) }
        val rows = Days.rows(emptyList(), DaysAnswer(true, days = dates.map { check(it, emptyList(), listOf("w$it")) }), today)
        assertEquals(dates.take(14), Days.togetherWith(dates[2], rows))
        assertEquals(dates.take(13) + dates[18], Days.togetherWith(dates[18], rows))
    }

    /** One day picked while others changed too: the question is about all of them, today among them. */
    @Test
    fun theQuestionSaysThatTodayStartsAgainWhenItIsAmongTheDays() {
        val rows = Days.rows(emptyList(), DaysAnswer(true, days = listOf(check(today, emptyList(), listOf("a")),
            check("2026-12-24", emptyList(), listOf("b")), check("2026-12-25", listOf("c")))), today)
        assertEquals(listOf(today, "2026-12-24"), Days.asked(listOf("2026-12-24"), rows))
        assertEquals(listOf("2026-12-25"), Days.asked(listOf("2026-12-25"), rows))
        assertTrue(Days.restartsToday(Days.asked(listOf("2026-12-24"), rows), today, played = 1))
        assertFalse(Days.restartsToday(Days.asked(listOf("2026-12-24"), rows), today, played = 0))
        assertFalse(Days.restartsToday(listOf("2026-12-25"), today, played = 1))
    }

    /** What the learner sees decides: a failed day that has its pack after all, or that has passed, holds nothing up. */
    @Test
    fun aJobIsFinishedWhenNothingItShowsIsLeft() {
        val job = JobView(listOf(JobDay("2026-12-24", "done"), JobDay("2026-12-25", "failed"), JobDay("2026-12-20", "failed")))
        assertTrue(Prepare.finished(Prepare.shown(job, listOf("2026-12-25"), today)))
        assertTrue(Prepare.finished(null))
        assertFalse(Prepare.finished(Prepare.shown(job, listOf("2026-12-25"), today, again = setOf("2026-12-25"))))
        assertFalse(Prepare.finished(JobView(listOf(JobDay("2026-12-24", "voices")))))
    }
}
