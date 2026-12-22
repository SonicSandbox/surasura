package dev.surasura.piyo.sync

import kotlinx.coroutines.runBlocking
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Test
import java.time.LocalDate

class PrepareTest {
    @Test
    fun aFailedDayWithAPackIsDone() {
        val job = JobView(listOf(JobDay("2026-12-26", "failed", why = "missing: s1"), JobDay("2026-12-27", "failed", why = "Anki")))
        val shown = Prepare.shown(job, listOf("2026-12-26"), "2026-12-25")!!
        assertEquals(listOf("done", "failed"), shown.days.map { it.state })
        assertEquals(listOf(null, "Anki"), shown.days.map { it.why })
    }

    @Test
    fun aFailedDayThatHasPassedIsNotShown() {
        val job = JobView(listOf(JobDay("2026-12-26", "failed"), JobDay("2026-12-27", "done")))
        assertEquals(listOf("2026-12-27"), Prepare.shown(job, emptyList(), "2026-12-27")!!.days.map { it.date })
        assertNull(Prepare.shown(JobView(listOf(JobDay("2026-12-26", "failed"))), emptyList(), "2026-12-27"))
        assertNull(Prepare.shown(null, emptyList(), "2026-12-27"))
    }

    /** Follows answers in turn (null: the PC forgot the job); -> the views and problems it told. */
    private fun follow(vararg answers: Any?): Pair<List<JobView?>, List<String?>> {
        val left = ArrayDeque(answers.toList())
        val views = mutableListOf<JobView?>()
        val problems = mutableListOf<String?>()
        runBlocking {
            Prepare.follow(pauseMs = 0, open = { left.isNotEmpty() }, ask = {
                when (val a = left.removeFirst()) {
                    is SyncProblem -> throw a
                    else -> a as JobView?
                }
            }, onProblem = { problems += it?.message }) { views += it; it?.running == true }
        }
        return views to problems
    }

    private val underway = JobView(listOf(JobDay("2026-12-28", "writing")))
    private val finished = JobView(listOf(JobDay("2026-12-28", "done")))

    @Test
    fun aMissedPollKeepsTheJob() =
        assertEquals(listOf(underway, finished) to emptyList<String?>(), follow(underway, SyncProblem("away"), finished))

    @Test
    fun aPcThatStaysAwayIsSaidAndStillFollowed() =
        assertEquals(listOf(underway, finished) to listOf("away", null),
            follow(underway, SyncProblem("away"), SyncProblem("away"), SyncProblem("away"), finished))

    @Test
    fun aForgottenJobAndAnUnlinkedPhoneEndIt() {
        assertEquals(listOf(null) to emptyList<String?>(), follow(null, finished))
        assertEquals(emptyList<JobView?>() to listOf("gone"), follow(SyncProblem("gone", unlinked = true), finished))
    }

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

    @Test
    fun aDayWithOnlyReviewsCanBePrepared() {
        assertEquals(true, Preview(listOf(PreviewDay("2026-12-26", 0, 4))).anything)
        assertEquals(false, Preview(listOf(PreviewDay("2026-12-26", 0, 0))).anything)
    }
}
