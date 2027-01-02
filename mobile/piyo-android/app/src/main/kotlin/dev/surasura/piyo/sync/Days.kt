package dev.surasura.piyo.sync

import kotlinx.serialization.Serializable

/** A day's pack against Anki's queue now (docs/sync.md, `/v0/days`): its words still of that day, those that moved, those come in. */
@Serializable
data class DayCheck(val date: String, val pack: String, val stay: List<String> = emptyList(),
                    val moved: List<String> = emptyList(), val new: List<String> = emptyList())

/** The PC's answer; not [checked] when Anki couldn't be read, with [why]. */
@Serializable
data class DaysAnswer(val checked: Boolean, val why: String? = null, val days: List<DayCheck> = emptyList())

/** A day's pack on this phone. */
data class LocalDay(val date: String, val pack: String, val words: List<String>)

sealed interface DayState {
    data object Matches : DayState
    /** [count] of its [of] words now come on other days. */
    data class Moved(val count: Int, val of: Int) : DayState
    /** Its words are all there, and [count] more have come. */
    data class Added(val count: Int) : DayState
    /** Anki or the PC didn't say. */
    data object NotChecked : DayState
    /** The PC has a pack for the day that isn't here yet. */
    data object OnPc : DayState
}

/** [here]: some pack for the day is on this phone, though perhaps not the PC's newest. */
data class DayRow(val date: String, val pack: String, val words: List<String>, val state: DayState, val check: DayCheck?, val here: Boolean = true)

/** The days that have a pack, and which of them no longer match Anki. Pure. */
object Days {
    /** Days made further ahead than this get a warning: the queue may well be sorted before then. */
    const val NEAR = 3

    /** The PC makes at most this many days in one go. */
    const val MOST = 14

    fun far(days: Int): Boolean = days > NEAR

    /** About how long the PC takes for a day (as its own preview says). */
    private const val MINUTES_A_DAY = 5

    fun minutes(days: Int): Int = days * MINUTES_A_DAY

    /** How much of a day in [state] is made, 0 to 1. */
    fun share(state: String): Float = when (state) { "writing" -> 0.3f; "voices" -> 0.7f; "done" -> 1f; else -> 0f }

    /** About how many minutes a job has left; 0 when nothing is being made. */
    fun minutesLeft(job: JobView?): Int = job?.days.orEmpty().filter { it.state in PrepareReplies.UNDERWAY }
        .sumOf { ((1f - share(it.state)) * MINUTES_A_DAY).toDouble() }.let { kotlin.math.ceil(it).toInt() }

    fun rows(here: List<LocalDay>, answer: DaysAnswer?, today: String): List<DayRow> {
        val mine = here.filter { it.date >= today }.associateBy { it.date }
        val there = answer?.days.orEmpty().filter { it.date >= today }.associateBy { it.date }
        return (mine.keys + there.keys).sorted().map { date ->
            val local = mine[date]
            val check = there[date]
            val words = check?.let { it.stay + it.moved }.orEmpty()
            when {
                check == null || (answer?.checked != true && local != null) ->
                    DayRow(date, local?.pack ?: check!!.pack, local?.words.orEmpty(), DayState.NotChecked, null, local != null)
                local == null || (words.toSet() != local.words.toSet()) -> DayRow(date, check.pack, words, DayState.OnPc, check, local != null)
                check.moved.isNotEmpty() -> DayRow(date, local.pack, local.words, DayState.Moved(check.moved.size, words.size), check)
                check.new.isNotEmpty() -> DayRow(date, local.pack, local.words, DayState.Added(check.new.size), check)
                else -> DayRow(date, local.pack, local.words, DayState.Matches, check)
            }
        }
    }

    private fun differs(row: DayRow): Boolean = row.check?.let { it.moved.isNotEmpty() || it.new.isNotEmpty() } == true

    /** The days whose words are no longer those of their pack. */
    fun changed(rows: List<DayRow>): List<DayRow> = rows.filter(::differs)

    /** The days to make again together with [date]: all that changed when it did too, else words end up on two days. */
    fun togetherWith(date: String, rows: List<DayRow>): List<String> {
        val changed = changed(rows).map { it.date }
        if (date !in changed) return listOf(date)
        return if (changed.indexOf(date) < MOST) changed.take(MOST) else changed.take(MOST - 1) + date
    }

    /** The days the question is about when [dates] were asked for: with one day, those that go with it. */
    fun asked(dates: List<String>, rows: List<DayRow>): List<String> = dates.singleOrNull()?.let { togetherWith(it, rows) } ?: dates

    /** Making [dates] again starts today's path over: the learner is told when rounds of it are [played]. */
    fun restartsToday(dates: List<String>, today: String, played: Int): Boolean = today in dates && played > 0
}
