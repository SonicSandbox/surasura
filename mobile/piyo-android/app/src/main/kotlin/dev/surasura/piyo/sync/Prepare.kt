package dev.surasura.piyo.sync

import kotlinx.serialization.Serializable
import kotlinx.serialization.json.Json
import java.time.LocalDate

/** One day of a preview: how many new words and reviews its pack would hold. */
@Serializable
data class PreviewDay(val date: String, val new: Int, val reviews: Int)

@Serializable
data class Preview(val days: List<PreviewDay>, val minutes: Int = 0)

/** One day of a pack job on the PC: waiting, writing, voices, done (with its pack) or failed (with why). */
@Serializable
data class JobDay(val date: String, val state: String, val pack: String? = null, val why: String? = null)

@Serializable
data class JobView(val days: List<JobDay>) {
    /** Some day is still waiting or being built. */
    val running: Boolean get() = days.any { it.state in PrepareReplies.UNDERWAY }
}

object Prepare {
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

    /** A job's days; a state this app doesn't know counts as failed. */
    fun job(body: String): JobView? = runCatching { json.decodeFromString(JobView.serializer(), body) }.getOrNull()
        ?.let { view -> JobView(view.days.map { if (it.state in STATES) it else it.copy(state = "failed") }) }
}
