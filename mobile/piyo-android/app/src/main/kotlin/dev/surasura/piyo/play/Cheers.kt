package dev.surasura.piyo.play

/** What an answer gets: a sound, a buzz and a badge on the screen. Pure: the screen and the sounds read it. */
sealed interface Cheer {
    data object Right : Cheer
    data object Miss : Cheer
    /** Right on the first try, [count] items in a row: one of [Cheers.MILESTONES]. */
    data class Streak(val count: Int) : Cheer
}

object Cheers {
    val MILESTONES = setOf(3, 5, 8, 12, 20)
    /** From here on a streak's moment is the big one. */
    const val BIG = 5

    /** How long a streak's moment is on the screen; the line read after the answer waits for it. */
    fun wowMs(count: Int): Long = if (count >= BIG) 2100 else 1500

    /** How much higher each right answer in a row sounds, in semitones: up the scale, then it stays. */
    fun note(streak: Int): Int = SCALE[(streak - 1).coerceIn(0, SCALE.lastIndex)]
    private val SCALE = listOf(0, 2, 4, 5, 7, 9, 11, 12)

    /** The cheer for the answer that led to [view]. */
    fun after(view: RoundPlay.View): Cheer = when {
        view.step == RoundPlay.Step.RETRY -> Cheer.Miss
        !view.rightInTheEnd -> Cheer.Miss
        view.streak in MILESTONES -> Cheer.Streak(view.streak)
        else -> Cheer.Right
    }
}

/** What a finished round earns, shown at its end. */
sealed interface Badge {
    /** Every item right on the first try. */
    data object Perfect : Badge
    /** A dictation with every line right on the first try. */
    data object SharpEars : Badge
    /** At least [Badges.STREAK_LEAST] items right on the first try in a row, short of a perfect round. */
    data class Streak(val count: Int) : Badge
    /** Some misses, and every one of them put right on the retry. */
    data object Comeback : Badge
}

object Badges {
    const val STREAK_LEAST = 5

    fun of(play: RoundPlay): List<Badge> {
        val items = play.round.items.size
        if (items == 0 || play.round.kind == "scene") return emptyList()   // a scene is never graded
        if (play.firstTry == items) return listOf(if (play.round.kind == "dictation") Badge.SharpEars else Badge.Perfect)
        return buildList {
            if (play.bestStreak >= STREAK_LEAST) add(Badge.Streak(play.bestStreak))
            if (play.rightAtLast == items) add(Badge.Comeback)
        }
    }
}
