package dev.surasura.piyo.play

import dev.surasura.piyo.pack.Item
import dev.surasura.piyo.pack.Labels
import dev.surasura.piyo.pack.Round
import kotlinx.serialization.Serializable

/**
 * One attempt, as `surasura_save_round` takes it; [missed] is what the learner answered, on a miss only. [by] says
 * who judged it: `match` (the accepted forms), `tutor` or `self` (the learner, against an example); [answer] is
 * what was typed, for an answer judged by the tutor or the learner; [at] is when it was answered.
 */
@Serializable
data class AttemptResult(val word: String, val ok: Boolean, val attempt: Int, val labels: Labels,
                         val missed: String? = null, val by: String = MATCH, val answer: String? = null,
                         val at: String? = null) {
    companion object {
        const val MATCH = "match"
        const val TUTOR = "tutor"
        const val SELF = "self"
    }
}

/** The tutor's verdicts that count as right: `also_right` (close and wrong count as wrong). */
object Verdicts {
    fun right(verdict: String?): Boolean = verdict == "also_right"
}

/** A scene item said out loud [tries] times. */
data class Spoken(val word: String, val tries: Int)

/**
 * A round being played, one item at a time: two tries an item (a miss shows the hint and asks again), then the
 * answer. Every attempt is kept as a result, with the time [now] gives. Pure: no Android; the screen drives it.
 */
class RoundPlay(round: Round, private val now: () -> String? = { null }) {
    enum class Step { ASKING, RETRY, SHOWN }

    var round = round
        private set

    var index = 0
        private set
    var step = opening()
        private set
    /** Whether the current item ended right (on either try); meaningful when [step] is SHOWN. */
    var rightInTheEnd = false
        private set
    /** The learner's last answer on this item: a choice's index or the typed text. */
    var lastChoice: Int? = null
        private set
    var lastTyped: String? = null
        private set
    /** The choices tried on this item, in order. */
    val chosen: List<Int> get() = _chosen
    private val _chosen = mutableListOf<Int>()
    private val _results = mutableListOf<AttemptResult>()
    val results: List<AttemptResult> get() = _results

    val item: Item get() = round.items[index]
    val attempt: Int get() = if (step == Step.RETRY) 2 else 1
    val isLast: Boolean get() = index == round.items.lastIndex
    var finished = false
        private set
    /** Items right on the first try in a row, up to the last answered one; the longest such run; items right in the end. */
    var streak = 0
        private set
    var bestStreak = 0
        private set
    var rightAtLast = 0
        private set

    /** Scene items: how often each was said, in item order. */
    private var tries = IntArray(round.items.size)
    val spoken: List<Spoken>
        get() = round.items.indices.filter { tries[it] > 0 }.map { Spoken(round.items[it].word, tries[it]) }

    /** A scene's line answered out loud: its example replies are shown. Graded never, counted only. */
    fun said() {
        check(item is Item.Scene) { "only a scene is said" }
        check(step == Step.ASKING && !finished) { "this scene is already answered" }
        tries[index]++
        step = Step.SHOWN
    }

    /** The same scene once more, after hearing the replies. */
    fun tryAgain() {
        check(item is Item.Scene && step == Step.SHOWN && !finished) { "say the scene first" }
        step = Step.ASKING
    }

    fun choose(choice: Int) {
        val current = item as? Item.Choice ?: error("not a choice item")
        lastChoice = choice
        _chosen += choice
        judge(choice == current.answer, current.choices.getOrNull(choice) ?: "")
    }

    fun type(text: String) {
        val ok = when (val current = item) {
            is Item.Cloze -> Answer.matches(text, current.accepted, current.parts)
            is Item.Dictation -> Answer.matches(text, current.accepted, current.parts)
            is Item.Choice -> error("a choice item takes choose()")
            is Item.Scene -> error("a scene is said, not typed")
            is Item.Free -> error("a free answer takes typeFree()")
            is Item.Look -> error("nothing is asked here")
        }
        lastTyped = text
        judge(ok, text)
    }

    private fun judge(ok: Boolean, answered: String) {
        check(step != Step.SHOWN && !finished) { "this item is already answered" }
        val tried = attempt
        _results += AttemptResult(item.word, ok, tried, item.labels, if (ok) null else answered, at = now())
        if (!ok && step == Step.ASKING) {
            step = Step.RETRY
        } else {
            rightInTheEnd = ok
            step = Step.SHOWN
            streak = if (ok && tried == 1) streak + 1 else 0
            bestStreak = maxOf(bestStreak, streak)
            if (ok) rightAtLast++
        }
    }

    /** A free answer typed and waiting to be judged, by the tutor or the learner ([markFree]). */
    var awaitingMark = false
        private set

    fun typeFree(text: String) {
        check(item is Item.Free) { "not a free item" }
        check(step == Step.ASKING && !finished) { "this item is already answered" }
        lastTyped = text
        awaitingMark = true
        step = Step.SHOWN
    }

    /** The free answer judged: right or not, and [by] whom ([AttemptResult.TUTOR] or [AttemptResult.SELF]). */
    fun markFree(ok: Boolean, by: String) {
        check(awaitingMark) { "no free answer is waiting" }
        awaitingMark = false
        _results += AttemptResult(item.word, ok, 1, item.labels, by = by, answer = lastTyped, at = now())
        rightInTheEnd = ok
        streak = if (ok) streak + 1 else 0
        bestStreak = maxOf(bestStreak, streak)
        if (ok) rightAtLast++
    }

    /**
     * The tutor found the typed answer, which the accepted forms missed, also right: it counts as right, and as right
     * the first time when the first try was the same answer (the second was only asked for because of the miss).
     */
    fun judgedRight() {
        check(item is Item.Cloze || item is Item.Dictation) { "only a typed answer is judged" }
        val last = _results.lastOrNull()?.takeIf { it.word == item.word && !it.ok } ?: return
        _results[_results.lastIndex] = last.copy(ok = true, missed = null, by = AttemptResult.TUTOR, answer = last.missed)
        val first = _results.getOrNull(_results.lastIndex - 1)
        if (last.attempt == 2 && first?.attempt == 1 && first.word == last.word && !first.ok &&
            Answer.matches(last.missed.orEmpty(), listOf(first.missed.orEmpty()))) {
            _results.removeAt(_results.lastIndex)
            _results[_results.lastIndex] = first.copy(ok = true, missed = null, by = AttemptResult.TUTOR, answer = first.missed)
        }
        if (step == Step.SHOWN && !rightInTheEnd) {
            rightInTheEnd = true
            rightAtLast++
        }
    }

    /** How an item opens: one only looked at has nothing to answer. */
    private fun opening() = if (round.items.getOrNull(index) is Item.Look) Step.SHOWN else Step.ASKING

    /** One more item at the end of the round. */
    fun append(item: Item) {
        check(!finished) { "the round is over" }
        round = round.copy(items = round.items + item)
        tries = tries.copyOf(round.items.size)
    }

    /** On to the next item, or the round's end. */
    fun next() {
        check(step == Step.SHOWN && !awaitingMark) { "answer the item first" }
        if (isLast) {
            finished = true
            return
        }
        index++
        step = opening()
        rightInTheEnd = false
        lastChoice = null
        lastTyped = null
        _chosen.clear()
    }

    /** Whether anything was answered or said. */
    val begun: Boolean get() = index > 0 || step != Step.ASKING || tries.any { it > 0 }

    /** The play as it stands, to go on from later ([from]). */
    @Serializable
    data class State(val index: Int, val step: Step, val rightInTheEnd: Boolean, val lastChoice: Int?, val lastTyped: String?,
                     val chosen: List<Int>, val results: List<AttemptResult>, val streak: Int, val bestStreak: Int, val rightAtLast: Int,
                     val tries: List<Int>, val awaitingMark: Boolean) {
        /** Items done with. */
        val done: Int get() = index + if (step == Step.SHOWN && !awaitingMark) 1 else 0
    }

    fun state() = State(index, step, rightInTheEnd, lastChoice, lastTyped, chosen.toList(), results.toList(), streak, bestStreak,
        rightAtLast, tries.toList(), awaitingMark)

    companion object {
        /** [round] going on from [state]; null when it doesn't fit the round. */
        fun from(round: Round, state: State, now: () -> String? = { null }): RoundPlay? {
            if (state.index !in round.items.indices || state.tries.size != round.items.size) return null
            return RoundPlay(round, now).apply {
                index = state.index
                step = state.step
                rightInTheEnd = state.rightInTheEnd
                lastChoice = state.lastChoice
                lastTyped = state.lastTyped
                _chosen += state.chosen
                _results += state.results
                streak = state.streak
                bestStreak = state.bestStreak
                rightAtLast = state.rightAtLast
                state.tries.forEachIndexed { i, n -> tries[i] = n }
                awaitingMark = state.awaitingMark
            }
        }
    }

    /** What the screen shows, as one value: a new one after every step. */
    fun view() = View(index, step, rightInTheEnd, chosen.toList(), lastTyped, finished, firstTry, streak, tries[index], spoken.size,
        awaitingMark)

    data class View(
        val index: Int,
        val step: Step,
        val rightInTheEnd: Boolean,
        val chosen: List<Int>,
        val lastTyped: String?,
        val finished: Boolean,
        val firstTry: Int,
        val streak: Int = 0,
        /** Scenes: how often this one was said; how many of the round's were said at all. */
        val tries: Int = 0,
        val said: Int = 0,
        /** A free answer is typed and waits for the tutor's verdict or the learner's own mark. */
        val awaitingMark: Boolean = false,
    )

    /** Items right on the first try. */
    val firstTry: Int get() = _results.count { it.attempt == 1 && it.ok }
}
