package dev.surasura.piyo.tutor

import dev.surasura.piyo.pack.Item
import dev.surasura.piyo.play.RoundPlay.Step

/** Which of the tutor's helpers an item shows, and the hint rule. */
object Helpers {
    const val WHY = "why"
    const val JUDGE = "judge"
    const val HINT = "hint"

    /**
     * New hint beside the hint on the retry; Why? after a miss; Was mine right too? after a typed miss. Scenes get
     * none (Keep talking is theirs), and nothing shows unless the tutor is [ready].
     */
    /** Whether the helpers show: the tutor is on, with a key kept or the learner's own PC chosen and linked. */
    fun ready(viaPc: Boolean, linked: Boolean, withKey: Boolean, hasKey: Boolean): Boolean =
        Route.ways(viaPc, linked, withKey, hasKey).isNotEmpty()

    /** What the learner answered, for Why?: the typed text, or the text of the choice picked last. */
    fun learnerAnswer(item: Item, typed: String?, chosen: List<Int>): String? = when (item) {
        is Item.Choice -> chosen.lastOrNull()?.let { item.choices.getOrNull(it) }
        else -> typed
    }

    fun shown(item: Item, step: Step, rightInTheEnd: Boolean, typed: String?, ready: Boolean,
              awaitingMark: Boolean = false): Set<String> {
        // a free answer still waiting for its mark: asking Why? would stop the tutor that is judging it
        if (!ready || awaitingMark || item is Item.Scene || item is Item.Look) return emptySet()
        return when (step) {
            Step.ASKING -> emptySet()
            Step.RETRY -> if (item.hint != null) setOf(HINT) else emptySet()
            Step.SHOWN -> when {
                rightInTheEnd -> emptySet()
                item is Item.Choice || item is Item.Free -> setOf(WHY)
                typed != null -> setOf(WHY, JUDGE)
                else -> setOf(WHY)
            }
        }
    }

    /** A new hint the guard allows: asked once more when refused, then none. */
    suspend fun newHint(item: Item, ask: suspend () -> String): String? {
        repeat(2) {
            val hint = ask()
            if (HintGuard.allowed(hint, item)) return hint
        }
        return null
    }
}
