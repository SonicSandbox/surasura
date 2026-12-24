package dev.surasura.piyo.pack

import dev.surasura.piyo.play.Answer
import kotlinx.serialization.SerializationException
import kotlinx.serialization.json.Json
import java.io.ByteArrayOutputStream
import java.io.File
import java.io.InputStream
import java.util.zip.ZipInputStream

/** Why a pack can't be opened, said as what's wrong with it. */
class PackProblem(message: String) : Exception(message)

/**
 * Reads a `.piyo` zip (docs/formats.md): `pack.json` and the `audio/…mp3` it names, nothing else, each within its
 * cap. Audio is written into [audioDir]; nothing outside it is ever written, whatever the zip's names say.
 */
object PackReader {
    const val FORMAT = "piyo-pack/0"
    const val JSON_MOST = 2L * 1024 * 1024
    const val AUDIO_MOST = 20L * 1024 * 1024
    const val TOTAL_MOST = 300L * 1024 * 1024
    const val MOST_PARTS = 80
    const val MOST_FORMS = 6
    private val ID = Regex("""[A-Za-z0-9][A-Za-z0-9_\-]{0,79}""")
    private val DATE = Regex("""\d{4}-\d{2}-\d{2}""")
    private val AUDIO = Regex("""audio/[A-Za-z0-9][A-Za-z0-9_\-.]{0,99}\.mp3""")
    private val LANGUAGES = setOf("ja", "zh")
    private val json = Json { ignoreUnknownKeys = true; isLenient = false }

    /** A pack as read, with its pack.json text (the store keeps it beside the audio). */
    class Read(val pack: Pack, val json: String)

    fun read(zip: InputStream, audioDir: File): Read {
        var packJson: ByteArray? = null
        val audio = mutableSetOf<String>()
        var total = 0L
        audioDir.mkdirs()
        ZipInputStream(zip.buffered()).use { entries ->
            while (true) {
                val entry = entries.nextEntry ?: break
                if (entry.isDirectory) continue
                val name = entry.name
                when {
                    name == "pack.json" -> packJson = entries.readCapped(JSON_MOST, "pack.json")
                    AUDIO.matches(name) -> {
                        val bytes = entries.readCapped(AUDIO_MOST, name)
                        total += bytes.size
                        if (total > TOTAL_MOST) throw PackProblem("The pack is bigger than ${TOTAL_MOST / 1024 / 1024} MB.")
                        File(audioDir, name.removePrefix("audio/")).writeBytes(bytes)
                        audio += name
                    }
                    else -> Unit                // anything else in the zip is not read
                }
            }
        }
        val text = packJson ?: throw PackProblem("This file has no pack.json: it isn't a Piyo pack.")
        val decoded = text.decodeToString()
        return Read(parse(decoded, audio), decoded)
    }

    /** pack.json's text, checked, with [audio] the audio paths the zip holds. */
    fun parse(text: String, audio: Set<String>): Pack {
        val raw = try {
            json.decodeFromString(PackJson.serializer(), text)
        } catch (e: SerializationException) {
            throw PackProblem("pack.json can't be read: ${e.message?.lineSequence()?.firstOrNull()}")
        } catch (e: IllegalArgumentException) {
            throw PackProblem("pack.json can't be read: ${e.message?.lineSequence()?.firstOrNull()}")
        }
        if (raw.format != FORMAT) throw PackProblem("This pack's format is ${raw.format ?: "missing"}; this app reads $FORMAT.")
        val id = raw.id?.takeIf { ID.matches(it) } ?: throw PackProblem("The pack's id is missing or not a plain id.")
        val language = raw.language?.takeIf { it in LANGUAGES } ?: throw PackProblem("The pack's language is ${raw.language}; ja or zh.")
        val made = raw.made?.takeIf { it.isNotBlank() } ?: throw PackProblem("The pack doesn't say when it was made.")
        val seen = mutableSetOf<String>()
        val rounds = raw.rounds.mapNotNull { round(it, audio) }.onEach {
            if (!seen.add(it.roundId)) throw PackProblem("Round ${it.roundId} is in the pack twice.")
        }
        if (rounds.isEmpty()) throw PackProblem("The pack has no round this app can play.")
        val learner = raw.learner?.let { Learner(it.explainIn?.takeIf(String::isNotBlank), it.level?.takeIf(String::isNotBlank)) }
            ?.takeIf { it.explainIn != null || it.level != null }
        val date = raw.date?.also {
            if (!DATE.matches(it) || runCatching { java.time.LocalDate.parse(it) }.isFailure)
                throw PackProblem("The pack's date is $it; it must be a day as YYYY-MM-DD.")
        }
        return Pack(id, language, raw.title?.takeIf { it.isNotBlank() }, made, rounds, learner, date)
    }

    private fun round(raw: RoundJson, audio: Set<String>): Round? {
        val id = raw.roundId?.takeIf { ID.matches(it) } ?: throw PackProblem("A round's round_id is missing or not a plain id.")
        if (raw.kind !in PLAYABLE_KINDS) return null
        val items = raw.items.mapNotNull { item(it, id, audio) }
        if (items.isEmpty()) return null
        val text = raw.text?.takeIf(String::isNotBlank)
        val textAudio = raw.textAudio?.also { if (it !in audio) throw PackProblem("Round $id: its text audio $it isn't in the pack.") }
        val speaker = raw.speaker?.role?.takeIf { it.isNotBlank() }?.let { Speaker(it, raw.speaker.name?.takeIf(String::isNotBlank)) }
        return Round(id, raw.kind!!, raw.title?.takeIf { it.isNotBlank() } ?: id, speaker, raw.purpose?.takeIf { it.isNotBlank() }, items,
            text, textAudio)
    }

    private fun item(raw: ItemJson, round: String, audio: Set<String>): Item? {
        fun bad(what: String): Nothing = throw PackProblem("Round $round, item ${raw.word ?: "?"}: $what.")
        fun sound(path: String?, required: Boolean = false): String? {
            if (path == null) return if (required) bad("its audio is missing") else null
            if (path !in audio) bad("its audio $path isn't in the pack")
            return path
        }
        val parts = raw.parts.orEmpty().map { forms ->
            forms.filter { Answer.normalise(it).isNotEmpty() }.takeIf { it.size in 1..MOST_FORMS }
                ?: bad("each of its parts needs 1 to $MOST_FORMS forms")
        }
        if (parts.size > MOST_PARTS) bad("it has more than $MOST_PARTS parts")
        val accepted = raw.accepted.orEmpty().filter { Answer.normalise(it).isNotEmpty() }
        fun accepted(): List<String> = accepted.also { if (it.isEmpty() && parts.isEmpty()) bad("it has no accepted answer") }
        val word = raw.word?.trim()?.takeIf { it.isNotEmpty() && it.length <= 80 } ?: bad("its word is missing")
        val labels = Labels(raw.pattern?.takeIf(String::isNotBlank), raw.rule?.takeIf(String::isNotBlank), raw.review?.takeIf(String::isNotBlank))
        val hint = raw.hint?.takeIf(String::isNotBlank)
        val translation = raw.translation?.takeIf(String::isNotBlank)
        return when (raw.type) {
            "choice" -> {
                val choices = raw.choices?.takeIf { it.size in 2..6 && it.all(String::isNotBlank) } ?: bad("it needs 2 to 6 choices")
                val answer = raw.answer?.takeIf { it in choices.indices } ?: bad("its answer isn't one of its choices")
                val prompt = raw.prompt?.takeIf(String::isNotBlank) ?: bad("its prompt is missing")
                Item.Choice(word, prompt, sound(raw.promptAudio), choices, answer, raw.explanation?.takeIf(String::isNotBlank),
                    sound(raw.exampleAudio), hint, translation, labels)
            }
            "cloze" -> {
                val line = raw.line?.takeIf { it.split(Item.BLANK).size == 2 } ?: bad("its line needs one blank, written {}")
                Item.Cloze(word, line, accepted(), parts, sound(raw.audio), hint, translation, labels)
            }
            "dictation" -> {
                val text = raw.text?.takeIf(String::isNotBlank) ?: bad("its text is missing")
                Item.Dictation(word, sound(raw.audio, required = true)!!, text, accepted(), parts, hint, translation, labels)
            }
            "scene" -> {
                val line = raw.line?.takeIf(String::isNotBlank) ?: bad("its line is missing")
                val replies = raw.replies.orEmpty().map { reply ->
                    val text = reply.text?.takeIf(String::isNotBlank)
                    if (text == null || reply.audio == null) bad("each reply needs its text and audio")
                    Item.Reply(text, sound(reply.audio)!!)
                }.takeIf { it.size in 1..3 } ?: bad("it needs 1 to 3 replies")
                Item.Scene(word, line, sound(raw.audio, required = true)!!, raw.prompt?.takeIf(String::isNotBlank), replies,
                    hint, translation, labels)
            }
            "free" -> {
                val prompt = raw.prompt?.takeIf(String::isNotBlank) ?: return null
                val example = raw.example?.takeIf(String::isNotBlank) ?: return null
                Item.Free(word, prompt, example, sound(raw.audio), hint, translation, labels)
            }
            else -> null                        // a type this app doesn't know yet: skipped
        }
    }

    private fun InputStream.readCapped(most: Long, name: String): ByteArray {
        val out = ByteArrayOutputStream()
        val buffer = ByteArray(64 * 1024)
        var size = 0L
        while (true) {
            val n = read(buffer)
            if (n < 0) break
            size += n
            if (size > most) throw PackProblem("$name is bigger than ${most / 1024 / 1024} MB.")
            out.write(buffer, 0, n)
        }
        return out.toByteArray()
    }
}
