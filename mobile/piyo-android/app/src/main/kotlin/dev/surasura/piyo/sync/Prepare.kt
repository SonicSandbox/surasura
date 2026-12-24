package dev.surasura.piyo.sync

import kotlinx.coroutines.delay
import kotlinx.serialization.Serializable
import kotlinx.serialization.json.Json
import java.time.LocalDate

/** One day of a preview: how many new words and reviews its pack would hold. */
@Serializable
data class PreviewDay(val date: String, val new: Int, val reviews: Int)

@Serializable
data class Preview(val days: List<PreviewDay>, val minutes: Int = 0) {
    /** Some day has new words or reviews to make a pack of. */
    val anything: Boolean get() = days.any { it.new > 0 || it.reviews > 0 }
}

/** One day of a pack job on the PC: waiting, writing, voices, done (with its pack) or failed (with why). */
@Serializable
data class JobDay(val date: String, val state: String, val pack: String? = null, val why: String? = null)

@Serializable
data class JobView(val days: List<JobDay>) {
    /** Some day is still waiting or being built. */
    val running: Boolean get() = days.any { it.state in PrepareReplies.UNDERWAY }
}

object Prepare {
    /** Polls missed in a row before the learner is told. */
    private const val MISSES = 3

    /**
     * The job as the screen shows it: a failed day that has a pack after all ([done]) is done, and one before [today]
     * is left out. A day asked for [again] has its old pack, which says nothing: it stays failed. Null when nothing is
     * left to show.
     */
    fun shown(job: JobView?, done: Collection<String>, today: String, again: Set<String> = emptySet()): JobView? = job?.days
        ?.map { if (it.state == "failed" && it.date in done && it.date !in again) it.copy(state = "done", why = null) else it }
        ?.filterNot { it.state == "failed" && it.date < today }
        ?.takeIf { it.isNotEmpty() }?.let(::JobView)

    /**
     * Follows a job on the PC while [open], asking every [pauseMs], until [onView] answers false. A poll that fails
     * changes nothing; after [MISSES] in a row [onProblem] hears why (and null once the PC answers again).
     */
    suspend fun follow(pauseMs: Long, open: () -> Boolean, ask: suspend () -> JobView?,
                       onProblem: (SyncProblem?) -> Unit, onView: (JobView?) -> Boolean) {
        var missed = 0
        while (open()) {
            try {
                val view = ask()
                if (missed >= MISSES) onProblem(null)
                missed = 0
                if (!onView(view)) return
            } catch (e: SyncProblem) {
                missed++
                if (e.unlinked || missed == MISSES) onProblem(e)
                if (e.unlinked) return
            }
            delay(pauseMs)
        }
    }

    /** The days that were being made at the last look and are ready now: their packs can be fetched. */
    fun gotReady(before: JobView?, now: JobView?): List<String> = now?.days.orEmpty().filter { day ->
        day.state == "done" && before?.days?.any { it.date == day.date && it.state in PrepareReplies.UNDERWAY } == true
    }.map { it.date }

    /** Nothing in the job as it is [shown] is being made or has failed. */
    fun finished(shown: JobView?): Boolean = shown?.days.orEmpty().all { it.state == "done" }

    /** The job was running and now isn't: its days are made, so the screen reads the days done again. */
    fun justEnded(before: JobView?, now: JobView?): Boolean = before?.running == true && now != null && !now.running

    /**
     * The first day to prepare: the day after the last one that already has a pack ([done], dates as YYYY-MM-DD),
     * never before today (or tomorrow, unless [includeToday]).
     */
    fun nextStart(done: Collection<String>, today: LocalDate, includeToday: Boolean): LocalDate {
        val earliest = if (includeToday) today else today.plusDays(1)
        val last = done.mapNotNull { runCatching { LocalDate.parse(it) }.getOrNull() }.maxOrNull() ?: return earliest
        return maxOf(earliest, last.plusDays(1))
    }
}

/** The PC's answers about preparing packs (docs/sync.md, `/v0/prepare`). */
object PrepareReplies {
    val UNDERWAY = setOf("waiting", "writing", "voices")
    private val STATES = UNDERWAY + setOf("done", "failed")
    private val json = Json { ignoreUnknownKeys = true }

    fun preview(body: String): Preview? = runCatching { json.decodeFromString(Preview.serializer(), body) }.getOrNull()

    fun days(body: String): DaysAnswer? = runCatching { json.decodeFromString(DaysAnswer.serializer(), body) }.getOrNull()

    /** A job's days; a state this app doesn't know counts as failed. */
    fun job(body: String): JobView? = runCatching { json.decodeFromString(JobView.serializer(), body) }.getOrNull()
        ?.let { view -> JobView(view.days.map { if (it.state in STATES) it else it.copy(state = "failed") }) }
}
