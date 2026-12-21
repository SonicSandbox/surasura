package dev.surasura.piyo.sync

import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Test
import java.time.LocalDate

class PrepareTest {
    @Test
    fun aJobThatJustEndedRefreshesTheDoneDays() {
        val running = JobView(listOf(JobDay("2026-12-28", "writing")))
        val done = JobView(listOf(JobDay("2026-12-28", "done", pack = "2026-12-28-day")))
        assertEquals(true, Prepare.justEnded(running, done))
        assertEquals(false, Prepare.justEnded(done, done))
        assertEquals(false, Prepare.justEnded(null, done))
        assertEquals(false, Prepare.justEnded(running, running))
    }

    @Test
    fun aPreviewIsReadAsRows() {
        val preview = PrepareReplies.preview("""{"days":[{"date":"2026-12-22","new":12,"reviews":8},
            {"date":"2026-12-23","new":12,"reviews":0}],"minutes":10}""")!!
        assertEquals(listOf(PreviewDay("2026-12-22", 12, 8), PreviewDay("2026-12-23", 12, 0)), preview.days)
        assertEquals(10, preview.minutes)
        assertNull(PrepareReplies.preview("not json"))
    }

    @Test
    fun aJobsDaysAreReadWithTheirStates() {
        val job = PrepareReplies.job("""{"days":[{"date":"2026-12-22","state":"done","pack":"2026-12-22-day"},
            {"date":"2026-12-23","state":"voices"},{"date":"2026-12-24","state":"failed","why":"Anki isn't open."},
            {"date":"2026-12-25","state":"exploded"}]}""")!!
        assertEquals(listOf("done", "voices", "failed", "failed"), job.days.map { it.state })
        assertEquals("Anki isn't open.", job.days[2].why)
        assertEquals(true, job.running)                                  // 12-23 is still getting its voices
        assertEquals(false, PrepareReplies.job("""{"days":[{"date":"2026-12-22","state":"done"},{"date":"2026-12-23","state":"failed"}]}""")!!.running)
        assertEquals(true, PrepareReplies.job("""{"days":[{"date":"2026-12-22","state":"writing"}]}""")!!.running)
    }

    private val today = LocalDate.parse("2026-12-21")

    @Test
    fun startsAfterTheLastDoneDay() {
        assertEquals(LocalDate.parse("2026-12-24"), Prepare.nextStart(listOf("2026-12-22", "2026-12-23"), today, includeToday = false))
    }

    /** Days made long ago don't pull the start into the past. */
    @Test
    fun pastPacksDoNotPullTheStartBack() {
        assertEquals(LocalDate.parse("2026-12-22"), Prepare.nextStart(listOf("2026-12-10"), today, includeToday = false))
        assertEquals(today, Prepare.nextStart(listOf("2026-12-10"), today, includeToday = true))
    }

    @Test
    fun noneDoneStartsTomorrow() {
        assertEquals(LocalDate.parse("2026-12-22"), Prepare.nextStart(emptyList(), today, includeToday = false))
    }

    @Test
    fun aBadDateIsIgnored() {
        assertEquals(LocalDate.parse("2026-12-22"), Prepare.nextStart(listOf("someday"), today, includeToday = false))
    }
}
