package dev.surasura.piyo.play

import dev.surasura.piyo.pack.DayWords
import dev.surasura.piyo.pack.Item
import dev.surasura.piyo.pack.Labels
import dev.surasura.piyo.pack.Pack
import dev.surasura.piyo.pack.Round
import dev.surasura.piyo.record.Extra
import dev.surasura.piyo.record.PhoneRound
import java.time.LocalDate
import kotlin.math.roundToInt
import kotlin.random.Random

/**
 * One item of a round beside the day's own, made from what [pack] holds. With a [kind] it decides: right first time
 * the word has earned it. [step] of [steps] on the way to a word never right yet; [again]: asked once more after a miss.
 */
data class BonusTask(val item: Item, val pack: Pack, val word: String, val kind: String?, val step: Int = 1, val steps: Int = 1,
                     val again: Boolean = false)

/** What a bonus round would hold: how many [words], how many of them never right yet, and about how long. */
data class Offer(val tasks: List<BonusTask>, val words: Int, val dark: Int) {
    val minutes: Int get() = (tasks.size * 0.3f).roundToInt().coerceAtLeast(1)
}

/** Rounds under the sky: each brings its words one more way they were right, until every star has all three. */
object Bonus {
    const val WORDS = 6
    const val RECALL = "recall"
    const val CHOOSE = "choose"

    /** The next bonus round for [stars], the weakest words first; null when every star is full or nothing is left to ask. */
    fun offer(pack: Pack, stars: List<Star>): Offer? {
        val chosen = stars.filter { it.level < Star.FULL }.sortedBy { it.level }
            .mapNotNull { star -> tasks(pack, star).takeIf { it.isNotEmpty() }?.let { star to it } }.take(WORDS)
        if (chosen.isEmpty()) return null
        return Offer(chosen.flatMap { it.second }, chosen.size, chosen.count { !it.first.lit })
    }

    private fun tasks(pack: Pack, star: Star): List<BonusTask> {
        val had = star.kinds + star.extra
        if (!star.lit) return ladder(pack, star.word, decides = true)
        val ways = listOf(cloze(pack, star.word)?.let { "cloze" to it }, dictation(pack, star.word)?.let { "dictation" to it },
            recall(pack, star.word)?.let { RECALL to it }, choose(pack, star.word)?.let { CHOOSE to it })
        val (kind, item) = ways.filterNotNull().firstOrNull { it.first !in had } ?: return emptyList()
        return listOf(BonusTask(item, pack, star.word, kind))
    }

    /** From easy to hard: hear and see the word, choose it, write it. */
    fun ladder(pack: Pack, word: String, decides: Boolean): List<BonusTask> {
        val write = cloze(pack, word)?.let { "cloze" to it } ?: dictation(pack, word)?.let { "dictation" to it } ?: return emptyList()
        val items = listOfNotNull(look(pack, word), choose(pack, word), write.second)
        return items.mapIndexed { i, item ->
            BonusTask(item, pack, word, write.first.takeIf { decides && i == items.lastIndex }, i + 1, items.size)
        }
    }

    fun cloze(pack: Pack, word: String): Item.Cloze? = items(pack).filterIsInstance<Item.Cloze>().firstOrNull { it.word == word }

    fun dictation(pack: Pack, word: String): Item.Dictation? = items(pack).filterIsInstance<Item.Dictation>().firstOrNull { it.word == word }

    private fun items(pack: Pack) = pack.rounds.flatMap { it.items }

    private fun look(pack: Pack, word: String): Item.Look? {
        val cloze = cloze(pack, word)
        val reading = cloze?.takeIf { it.answer == word }?.let(Sky::kana)
        dictation(pack, word)?.let { return Item.Look(word, it.text, it.audio, reading, cloze?.hint ?: it.hint, it.translation, NONE) }
        return cloze?.let { Item.Look(word, it.before + it.answer + it.after, it.audio, reading, it.hint, it.translation, NONE) }
    }

    /** The word from its meaning alone; only where the blank asks for the word as it is learned. */
    private fun recall(pack: Pack, word: String): Item.Cloze? =
        cloze(pack, word)?.takeIf { it.hint != null && it.answer == word }?.let {
            // only the word itself: another that fits the sentence is no answer to what this one means
            it.copy(line = Item.BLANK, accepted = listOfNotNull(word, Sky.kana(it)), translation = null, labels = NONE)
        }

    /** The word among two others of its day, in the dictation's line when it stands there as it is, else in the fill-in's. */
    private fun choose(pack: Pack, word: String): Item.Choice? {
        val cloze = cloze(pack, word)
        val heard = dictation(pack, word)?.takeIf { word in it.text }
        val answer = if (heard != null) word else cloze?.answer ?: return null
        val prompt = heard?.text?.replaceFirst(word, GAP) ?: cloze?.line?.replace(Item.BLANK, GAP) ?: return null
        val fits = cloze?.accepted.orEmpty().map(Answer::normalise) + Answer.normalise(answer)
        val others = DayWords.of(pack).filter { it != word }
            .mapNotNull { if (heard != null) it else cloze(pack, it)?.answer }
            .distinct().filter { Answer.normalise(it) !in fits }
        val random = Random(word.hashCode())
        val wrong = others.shuffled(random).take(2)
        if (wrong.isEmpty()) return null
        val choices = (wrong + answer).shuffled(random)
        return Item.Choice(word, prompt, null, choices, choices.indexOf(answer), null, heard?.audio ?: cloze?.audio, cloze?.hint,
            heard?.translation ?: cloze?.translation, NONE)
    }

    private const val GAP = "＿＿＿"
    private val NONE = Labels()
}

/** The words that come back: missed on an earlier day, [left] to ask today and [done] already asked today. */
data class Carry(val left: List<Pair<Pack, String>>, val done: Int, val yesterday: Boolean) {
    val words: Int get() = left.size + done
    val tasks: List<BonusTask> get() = left.map { (pack, word) ->
        val cloze = Bonus.cloze(pack, word)
        BonusTask(cloze ?: Bonus.dictation(pack, word)!!, pack, word, if (cloze != null) "cloze" else "dictation")
    }

    companion object {
        /** How many days a word comes back, and the most words in one. */
        const val DAYS = 3L
        const val MOST = 10

        /** The words of [pack] answered in its rounds and never right first time there: the ones that come back. */
        fun missed(pack: Pack, kept: List<PhoneRound>): List<String> {
            val answered = kept.filter { !it.practice && it.packId == pack.id }.flatMap { p -> p.results.map { it.word } }.toSet()
            return Sky.kinds(pack, kept).filter { (word, kinds) ->
                kinds.isEmpty() && word in answered && (Bonus.cloze(pack, word) ?: Bonus.dictation(pack, word)) != null
            }.keys.toList()
        }

        /**
         * Words answered on one of the last days and never right first time in its rounds (a bonus round the same
         * evening doesn't count: the night between is the point). Right first time here a word is done with. A word
         * that is new today isn't asked: the day's own rounds have it.
         */
        fun of(packs: List<Pack>, kept: List<PhoneRound>, extra: Extra, today: Pack?, day: LocalDate): Carry? {
            val new = today?.let { DayWords.of(it) }.orEmpty()
            val asked = extra.back.filter { it.day == day.toString() }
            val earlier = packs.filter { p -> p.date != null && p.date < day.toString() && p.date >= day.minusDays(DAYS).toString() }
                .sortedByDescending { it.date }
            val left = earlier.flatMap { pack ->
                missed(pack, kept).filter { word -> extra.back.none { it.of == pack.id && it.word == word && it.ok } }.map { pack to it }
            }.distinctBy { it.second }.filter { (_, word) -> word !in new && asked.none { it.word == word } }
                .take((MOST - asked.size).coerceAtLeast(0))
            if (left.isEmpty() && asked.isEmpty()) return null
            val keys = left.map { it.first.date } + earlier.filter { p -> asked.any { it.of == p.id } }.map { it.date }
            return Carry(left, asked.size, keys.all { it == day.minusDays(1).toString() })
        }
    }
}

/**
 * A round of [BonusTask]s being played: a [RoundPlay] that grows. In a bonus round a word missed is asked once more at
 * the end; with [carry] a word missed is gone through step by step there, and waits for the next day.
 */
class BonusPlay(title: String, tasks: List<BonusTask>, val carry: Boolean, now: () -> String? = { null }) {
    /** A word decided: whether it was right first time. */
    data class Outcome(val task: BonusTask, val right: Boolean)

    private val _tasks = tasks.toMutableList()
    private val decided = mutableListOf<Outcome>()
    private var settled = -1
    val play = RoundPlay(Round("bonus", "bonus", title, null, null, tasks.map { it.item }), now)
    val task: BonusTask get() = _tasks[play.index]
    val words: Int = tasks.map { it.word }.distinct().size
    /** Words right first time so far. */
    val won: Int get() = decided.filter { it.right }.map { it.task.word }.distinct().size

    /** Once an item is answered: what it decided, if anything. */
    fun settle(): Outcome? {
        if (play.step != RoundPlay.Step.SHOWN || settled == play.index) return null
        settled = play.index
        val done = task
        if (done.kind == null) return null
        val last = play.results.last()
        val first = if (last.attempt == 1) last else play.results[play.results.size - 2]
        val item = done.item
        // a dictation is about its word here too, as for its star
        val right = first.ok || item is Item.Dictation && Answer.holds(first.missed.orEmpty(), item.word, item.parts)
        if (!right) (if (carry) Bonus.ladder(done.pack, done.word, decides = false)
            else if (done.again) emptyList() else listOf(done.copy(again = true, step = 1, steps = 1))).forEach {
            _tasks += it
            play.append(it.item)
        }
        return Outcome(done, right).also { decided += it }
    }
}
