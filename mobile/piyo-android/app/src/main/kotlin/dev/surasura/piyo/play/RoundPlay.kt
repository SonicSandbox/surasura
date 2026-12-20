package dev.surasura.piyo.play

import dev.surasura.piyo.pack.Item
import dev.surasura.piyo.pack.Labels
import dev.surasura.piyo.pack.Round

/** One attempt, as `surasura_save_round` takes it; [missed] is what the learner answered, on a miss only. */
data class AttemptResult(val word: String, val ok: Boolean, val attempt: Int, val labels: Labels,
                         val missed: String? = null)

/** A scene item said out loud [tries] times. */
data class Spoken(val word: String, val tries: Int)

/**
 * A round being played, one item at a time: two tries an item (a miss shows the hint and asks again), then the
 * answer. Every attempt is kept as a result. Pure: no Android, no clock; the screen drives it.
 */
class RoundPlay(val round: Round) {
    enum class Step { ASKING, RETRY, SHOWN }

    var index = 0
        private set
    var step = Step.ASKING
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
    private val tries = IntArray(round.items.size)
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
        }
        lastTyped = text
        judge(ok, text)
    }

    private fun judge(ok: Boolean, answered: String) {
        check(step != Step.SHOWN && !finished) { "this item is already answered" }
        val tried = attempt
        _results += AttemptResult(item.word, ok, tried, item.labels, if (ok) null else answered)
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

    /** On to the next item, or the round's end. */
    fun next() {
        check(step == Step.SHOWN) { "answer the item first" }
        if (isLast) {
            finished = true
            return
        }
        index++
        step = Step.ASKING
        rightInTheEnd = false
        lastChoice = null
        lastTyped = null
        _chosen.clear()
    }

    /** What the screen shows, as one value: a new one after every step. */
    fun view() = View(index, step, rightInTheEnd, chosen.toList(), lastTyped, finished, firstTry, streak, tries[index], spoken.size)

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
    )

    /** Items right on the first try. */
    val firstTry: Int get() = _results.count { it.attempt == 1 && it.ok }
}
