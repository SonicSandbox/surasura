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
 * the word has earned it. A [filler] only stands between two questions about the same word.
 */
data class BonusTask(val item: Item, val pack: Pack, val word: String, val kind: String?, val filler: Boolean = false)

/** What a bonus round would hold: how many [words], how many of them never right yet, and about how long. */
data class Offer(val tasks: List<BonusTask>, val words: Int, val dark: Int) {
    val minutes: Int get() = (tasks.size * 0.3f).roundToInt().coerceAtLeast(1)
}

/** Rounds under the sky: each brings its words one more way they were right, until every star has all three. */
object Bonus {
    const val WORDS = 6
    const val RECALL = "recall"
    const val CHOOSE = "choose"

    /** How many other questions stand between two about the same word: an answer just seen is no answer. */
    const val GAP = 2

    /**
     * The next bonus round for [stars], the weakest words; null when every star is full or nothing is left to ask.
     * Straight after another round: [only] the words it missed, and [before] the words it asked, in order.
     */
    fun offer(pack: Pack, stars: List<Star>, random: Random = Random.Default, only: Set<String>? = null, before: List<String> = emptyList()): Offer? {
        val weak = stars.filter { it.level < Star.FULL && (only == null || it.word in only) }.shuffled(random).sortedBy { it.level }
            .filter { tasks(pack, it, emptySet(), random).isNotEmpty() }.take(WORDS)
        if (weak.isEmpty()) return null
        val asked = weak.map { it.word }.toSet()
        return Offer(mixed(weak.map { tasks(pack, it, asked, random) }, asked, before, random), weak.size, weak.count { !it.lit })
    }

    private fun tasks(pack: Pack, star: Star, asked: Set<String>, random: Random): List<BonusTask> {
        val had = star.kinds + star.extra
        if (!star.lit) return ladder(pack, star.word, asked, random, decides = true)
        val ways = listOf(cloze(pack, star.word)?.let { "cloze" to it }, dictation(pack, star.word)?.let { "dictation" to it },
            recall(pack, star.word)?.let { RECALL to it }, choose(pack, star.word, asked, random)?.let { CHOOSE to it })
        val (kind, item) = ways.filterNotNull().firstOrNull { it.first !in had } ?: return emptyList()
        return listOf(BonusTask(item, pack, star.word, kind))
    }

    /** From easy to hard: tell the word by its line, by its meaning, then write it. Nothing shows it before it is asked for. */
    fun ladder(pack: Pack, word: String, asked: Set<String>, random: Random, decides: Boolean): List<BonusTask> {
        val dictation = dictation(pack, word)
        val write = cloze(pack, word)?.let { "cloze" to it } ?: dictation?.let { "dictation" to it } ?: return emptyList()
        val items = listOfNotNull(line(pack, word, asked, random) ?: dictation.takeIf { it != write.second }, mean(pack, word, asked, random), write.second)
        return items.mapIndexed { i, item -> BonusTask(item, pack, word, write.first.takeIf { decides && i == items.lastIndex }) }
    }

    /**
     * [groups] (each one word's tasks, in their order) mixed at random, never two of a word within [GAP] of each other:
     * where the round's own words don't reach, the day's others fill in. [before]: the words asked just before.
     */
    fun mixed(groups: List<List<BonusTask>>, asked: Set<String>, before: List<String>, random: Random): List<BonusTask> {
        val waiting = groups.filter { it.isNotEmpty() }.map { it.toMutableList() }.toMutableList()
        val names = groups.flatten().map { it.word }.toSet()
        val fillers = groups.flatten().map { it.pack }.distinct().flatMap { p -> DayWords.of(p).map { p to it } }
            .filter { it.second !in names }.shuffled(random).sortedBy { it.second in asked }
            .map { (p, word) -> listOfNotNull(cloze(p, word), dictation(p, word)).shuffled(random).map { BonusTask(it, p, word, null, filler = true) } }
            .let { both -> both.mapNotNull { it.getOrNull(0) } + both.mapNotNull { it.getOrNull(1) } }.toMutableList()
        val mixed = mutableListOf<BonusTask>()
        while (waiting.isNotEmpty()) {
            val near = (before + mixed.map { it.word }).takeLast(GAP)
            val free = waiting.filter { it.first().word !in near }
            val most = free.maxOfOrNull { it.size }
            val filler = fillers.firstOrNull { it.word !in near }
            if (most == null && filler != null) {
                fillers -= filler
                mixed += filler
                continue
            }
            // the longest first, or its tasks would be left alone at the end
            val group = if (most != null) free.filter { it.size == most }.random(random)
                else waiting.maxBy { g -> near.asReversed().indexOf(g.first().word) }
            mixed += group.removeAt(0)
            if (group.isEmpty()) waiting -= group
        }
        return mixed
    }

    fun cloze(pack: Pack, word: String): Item.Cloze? = items(pack).filterIsInstance<Item.Cloze>().firstOrNull { it.word == word }

    fun dictation(pack: Pack, word: String): Item.Dictation? = items(pack).filterIsInstance<Item.Dictation>().firstOrNull { it.word == word }

    private fun items(pack: Pack) = pack.rounds.flatMap { it.items }

    /** The word from its meaning alone; only where the blank asks for the word as it is learned. */
    private fun recall(pack: Pack, word: String): Item.Cloze? =
        cloze(pack, word)?.takeIf { it.hint != null && it.answer == word }?.let {
            // only the word itself: another that fits the sentence is no answer to what this one means
            it.copy(line = Item.BLANK, accepted = listOfNotNull(word, Sky.kana(it)), translation = null, labels = NONE)
        }

    /** Its line with the word left out, to be read aloud once it is answered: read before, it would say the word. */
    private fun line(pack: Pack, word: String, asked: Set<String>, random: Random): Item.Choice? {
        val line = dictation(pack, word)?.takeIf { word in it.text } ?: return null
        val wrong = others(pack, word, asked, random) { it } ?: return null
        return choice(word, line.text.replace(word, BLANK), null, word, wrong, line.audio, null, line.translation, random)
    }

    /** Which word means this? */
    private fun mean(pack: Pack, word: String, asked: Set<String>, random: Random): Item.Choice? {
        val cloze = cloze(pack, word)
        val hint = cloze?.hint ?: return choose(pack, word, asked, random)
        val wrong = others(pack, word, asked, random) { it } ?: return null
        return choice(word, hint, null, word, wrong, null, null, null, random)
    }

    /** The word among two others of its day, in the dictation's line when it stands there as it is, else in the fill-in's. */
    private fun choose(pack: Pack, word: String, asked: Set<String>, random: Random): Item.Choice? {
        val cloze = cloze(pack, word)
        val heard = dictation(pack, word)?.takeIf { word in it.text }
        val answer = if (heard != null) word else cloze?.answer ?: return null
        val prompt = heard?.text?.replace(word, BLANK) ?: cloze?.line?.replace(Item.BLANK, BLANK) ?: return null
        val wrong = others(pack, word, asked, random) { if (heard != null) it else cloze(pack, it)?.answer } ?: return null
        return choice(word, prompt, null, answer, wrong, heard?.audio ?: cloze?.audio, cloze?.hint, heard?.translation ?: cloze?.translation, random)
    }

    private fun choice(word: String, prompt: String, promptAudio: String?, answer: String, wrong: List<String>, audio: String?, hint: String?,
                       translation: String?, random: Random): Item.Choice {
        val choices = (wrong + answer).shuffled(random)
        return Item.Choice(word, prompt, promptAudio, choices, choices.indexOf(answer), null, audio, hint, translation, NONE)
    }

    /** Two wrong choices for [word], [form]ed alike: first words the round doesn't ask for, which a choice would give away. */
    private fun others(pack: Pack, word: String, asked: Set<String>, random: Random, form: (String) -> String?): List<String>? {
        val fits = (cloze(pack, word)?.accepted.orEmpty() + listOfNotNull(word, cloze(pack, word)?.answer)).map(Answer::normalise)
        return DayWords.of(pack).filter { it != word }.shuffled(random).sortedBy { it in asked }.mapNotNull(form).distinct()
            .filter { Answer.normalise(it) !in fits }.take(2).ifEmpty { null }
    }

    private const val BLANK = "＿＿＿"
    private val NONE = Labels()
}

/** The words that come back: missed on an earlier day, [left] to ask today and [done] already asked today. */
data class Carry(val left: List<Pair<Pack, String>>, val done: Int, val yesterday: Boolean) {
    val words: Int get() = left.size + done
    val tasks: List<BonusTask> get() = left.map { (pack, word) ->
        val cloze = Bonus.cloze(pack, word)
        BonusTask(cloze ?: Bonus.dictation(pack, word)!!, pack, word, if (cloze != null) "cloze" else "dictation")
    }.shuffled()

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

/** How a word went in a round beside the day's own: right first time, to try again, back tomorrow, or asked for the last time. */
enum class Fate { STAYED, AGAIN, TOMORROW, OVER }

/**
 * A round of [BonusTask]s being played: a [RoundPlay] that grows. What was missed is asked again after the rest, mixed
 * anew and never right after its answer was shown: once more in a bonus round; with [carry] step by step, to wait for
 * the next day.
 */
class BonusPlay(title: String, tasks: List<BonusTask>, val carry: Boolean, private val random: Random = Random.Default,
                /** The day it is played on. */ private val day: LocalDate? = null, now: () -> String? = { null }) {
    /** A word decided: whether it was right first time. */
    data class Outcome(val task: BonusTask, val right: Boolean)

    private val _tasks = tasks.toMutableList()
    private val decided = mutableListOf<Outcome>()
    private val missed = mutableListOf<BonusTask>()
    private var again = false
    private var settled = -1
    val play = RoundPlay(Round("bonus", "bonus", title, null, null, tasks.map { it.item }), now)
    val task: BonusTask get() = _tasks[play.index]
    val words: Int = tasks.filter { it.kind != null }.map { it.word }.distinct().size
    /** The words asked so far, in order, and those decided but never right first time. */
    val asked: List<String> get() = _tasks.take(play.index + 1).map { it.word }
    val missedWords: Set<String> get() = decided.map { it.task.word }.toSet() - decided.filter { it.right }.map { it.task.word }.toSet()
    /** Words right first time so far. */
    val won: Int get() = decided.filter { it.right }.map { it.task.word }.distinct().size

    /** How each word asked for went; those that only filled in aren't in it. */
    val fates: Map<String, Fate> get() = decided.associate { (task, _) ->
        task.word to when {
            task.word !in missedWords -> Fate.STAYED
            !carry -> Fate.AGAIN
            day != null && task.pack.date != null && LocalDate.parse(task.pack.date).plusDays(Carry.DAYS) <= day -> Fate.OVER
            else -> Fate.TOMORROW
        }
    }

    /** Once an item is answered: what it decided, if anything. */
    fun settle(): Outcome? {
        if (play.step != RoundPlay.Step.SHOWN || settled == play.index) return null
        settled = play.index
        val done = task
        val last = play.results.last()
        val first = if (last.attempt == 1) last else play.results[play.results.size - 2]
        val item = done.item
        // a dictation is about its word here too, as for its star
        val right = first.ok || item is Item.Dictation && Answer.holds(first.missed.orEmpty(), item.word, item.parts)
        if (!right && !done.filler && !again) missed += done
        if (play.isLast && !again && missed.isNotEmpty()) askAgain()
        return if (done.kind == null) null else Outcome(done, right).also { decided += it }
    }

    private fun askAgain() {
        again = true
        val asked = _tasks.map { it.word }.toSet()
        val groups = if (carry) missed.map { Bonus.ladder(it.pack, it.word, asked, random, decides = false) }
            else missed.groupBy { it.word }.values.toList()
        for (next in Bonus.mixed(groups, asked, _tasks.map { it.word }, random)) {
            _tasks += next
            play.append(next.item)
        }
    }
}
