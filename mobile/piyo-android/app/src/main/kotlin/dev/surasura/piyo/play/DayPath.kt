package dev.surasura.piyo.play

import dev.surasura.piyo.pack.Pack
import dev.surasura.piyo.record.PhoneRound

/** A round on the day's path: [part] of [parts] rounds of its kind, and once done how many were [right] first time. */
data class Stone(val roundId: String, val kind: String, val title: String, val part: Int, val parts: Int, val state: State,
                 val right: Int?, val items: Int) {
    enum class State { DONE, NEXT, LATER }
}

/** The day as a path: a stone a round, in the pack's order. Pure; the screen draws it. */
object DayPath {
    fun of(pack: Pack, kept: List<PhoneRound>): List<Stone> {
        val plays = kept.filter { !it.practice && it.packId == pack.id }.associateBy { it.fromRound }
        val next = pack.rounds.firstOrNull { it.roundId !in plays }?.roundId
        val seen = mutableMapOf<String, Int>()
        return pack.rounds.map { round ->
            val part = (seen[round.kind] ?: 0) + 1
            seen[round.kind] = part
            val play = plays[round.roundId]
            Stone(round.roundId, round.kind, round.title, part, pack.rounds.count { it.kind == round.kind },
                if (play != null) Stone.State.DONE else if (round.roundId == next) Stone.State.NEXT else Stone.State.LATER,
                play?.takeIf { it.results.isNotEmpty() }?.results?.count { it.ok && it.attempt == 1 }, round.items.size)
        }
    }
}
