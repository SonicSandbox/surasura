package dev.surasura.piyo.record

import dev.surasura.piyo.pack.Pack
import dev.surasura.piyo.play.RoundPlay

/** What a play leaves in the results file (docs/formats.md). */
object Keep {
    /**
     * A finished first play is a round with its results; a replay or an unfinished play is a practice entry with only
     * what the tutor and the learner wrote, or nothing when there is none of that.
     */
    fun round(play: RoundPlay, pack: Pack, started: String, ended: String, practiceOnly: Boolean, finished: Boolean,
              ai: List<AiNoteJson>, chat: List<ChatLineJson>, id: String): PhoneRound? {
        val practice = practiceOnly || !finished
        if (practice && ai.isEmpty() && chat.isEmpty()) return null
        return PhoneRound(
            id = id,
            packId = pack.id,
            fromRound = play.round.roundId,
            language = pack.language,
            kind = play.round.kind,
            started = started,
            ended = ended,
            results = if (practice) emptyList() else play.results.map(ResultJson::of),
            spoken = if (practice) emptyList() else play.spoken.map { SpokenJson(it.word, it.tries) },
            practice = practice,
            ai = ai,
            chat = chat,
        )
    }

    /** What a round that can't go on leaves: what the tutor and the learner wrote, as practice, or nothing. */
    fun left(half: Halfway, ended: String, id: String): PhoneRound? =
        if (half.ai.isEmpty() && half.chat.isEmpty()) null
        else PhoneRound(id, half.packId, half.roundId, half.language, half.kind, half.started, ended, emptyList(), practice = true,
            ai = half.ai, chat = half.chat)
}
