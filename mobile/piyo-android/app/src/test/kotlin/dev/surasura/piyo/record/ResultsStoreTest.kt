package dev.surasura.piyo.record

import dev.surasura.piyo.pack.Labels
import dev.surasura.piyo.play.AttemptResult
import kotlinx.serialization.json.Json
import kotlinx.serialization.json.jsonArray
import kotlinx.serialization.json.jsonObject
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Assert.fail
import org.junit.Rule
import org.junit.Test
import org.junit.rules.TemporaryFolder
import java.io.File

class ResultsStoreTest {
    @get:Rule val tmp = TemporaryFolder()

    private fun round(id: String, from: String = "r-quiz-1") = PhoneRound(
        id = id, packId = "2026-12-20-morning", fromRound = from, language = "ja", kind = "quiz",
        started = "2026-12-20T08:10:02", ended = "2026-12-20T08:14:40",
        results = listOf(ResultJson("Q1", false, 1, pattern = "casual refusal"), ResultJson("Q1", true, 2, pattern = "casual refusal")),
    )

    @Test
    fun aRoundIsKeptOnceAndAnotherPlayIsPracticeOnly() {
        val file = File(tmp.root, "results/results.piyoresults")
        val store = ResultsStore(file) { "device-1" }
        assertFalse(store.played("2026-12-20-morning", "r-quiz-1"))
        assertTrue(store.add(round("phone-a"), "2026-12-20T08:14:41"))
        assertTrue(store.played("2026-12-20-morning", "r-quiz-1"))
        assertFalse(store.add(round("phone-b"), "2026-12-20T09:00:00"))
        assertTrue(store.add(round("phone-c", from = "r-cloze-1"), "2026-12-20T09:01:00"))
        val kept = store.load()!!
        assertEquals(listOf("phone-a", "phone-c"), kept.rounds.map { it.id })
        assertEquals("device-1", kept.deviceId)
        assertEquals("2026-12-20T09:01:00", kept.written)
        assertFalse(File(file.path + ".tmp").exists())
    }

    @Test
    fun theFileHoldsOnlySaveRoundsFields() {
        val file = File(tmp.root, "r.piyoresults")
        ResultsStore(file) { "device-1" }.add(round("phone-a"), "2026-12-20T08:14:41")
        val root = Json.parseToJsonElement(file.readText()).jsonObject
        assertEquals("\"piyo-results/0\"", root["format"].toString())
        val result = root["rounds"]!!.jsonArray[0].jsonObject["results"]!!.jsonArray[0].jsonObject
        assertEquals(setOf("word", "ok", "attempt", "pattern"), result.keys)
        assertEquals(setOf("id", "pack_id", "from_round", "language", "kind", "started", "ended", "results"),
            root["rounds"]!!.jsonArray[0].jsonObject.keys)
    }

    @Test
    fun aMissKeepsWhatWasAnsweredAsItsNote() {
        val miss = ResultJson.of(AttemptResult("歩いて", false, 1, Labels(), "あるいてく"))
        assertEquals("あるいてく", miss.note)
        assertEquals(null, ResultJson.of(AttemptResult("歩いて", true, 2, Labels())).note)
        val long = ResultJson.of(AttemptResult("w", false, 1, Labels(), "あ".repeat(500)))
        assertEquals(200, long.note!!.length)
    }

    @Test
    fun anUnreadableFileIsNeverOverwritten() {
        val file = File(tmp.root, "r.piyoresults")
        file.writeText("{ half a file")
        try {
            ResultsStore(file) { "device-1" }.add(round("phone-a"), "2026-12-20T08:14:41")
            fail()
        } catch (e: Exception) {
            assertEquals("{ half a file", file.readText())
        }
    }

    @Test
    fun aSceneRoundKeepsItsSpokenTriesAndNoResults() {
        val file = File(tmp.root, "r.piyoresults")
        val scene = round("phone-s").copy(kind = "scene", results = emptyList(), spoken = listOf(SpokenJson("手伝う", 2)))
        ResultsStore(file) { "device-1" }.add(scene, "2026-12-20T13:10:00")
        val kept = Json.parseToJsonElement(file.readText()).jsonObject["rounds"]!!.jsonArray[0].jsonObject
        assertEquals("[]", kept["results"].toString())
        assertEquals("""[{"word":"手伝う","tries":2}]""", kept["spoken"].toString())
        assertEquals(listOf(SpokenJson("手伝う", 2)), ResultsStore(file) { "device-1" }.load()!!.rounds.single().spoken)
    }

    @Test
    fun practiceEntriesAreAlwaysAdded() {
        val store = ResultsStore(File(tmp.root, "r.piyoresults")) { "device-1" }
        val note = AiNoteJson("Q1", "why", "claude-sonnet-5-5", "why?", "because")
        val practice = round("phone-p1").copy(results = emptyList(), practice = true, ai = listOf(note))
        assertTrue(store.add(practice, "2026-12-20T10:00:00"))
        assertTrue(store.add(practice.copy(id = "phone-p2"), "2026-12-20T10:01:00"))
        assertEquals(listOf("phone-p1", "phone-p2"), store.load()!!.rounds.map { it.id })
        assertFalse(store.played("2026-12-20-morning", "r-quiz-1"))
        assertTrue(store.add(round("phone-a"), "2026-12-20T10:02:00"))
    }

    @Test
    fun aPracticeEntryDoesNotMarkItsRoundPlayed() {
        val store = ResultsStore(File(tmp.root, "results/results.piyoresults")) { "device-1" }
        store.add(round("phone-p1").copy(results = emptyList(), practice = true), "2026-12-20T10:00:00")
        store.add(round("phone-a", from = "r-cloze-1"), "2026-12-20T10:01:00")
        assertEquals(setOf("r-cloze-1"), store.playedRounds("2026-12-20-morning"))
        assertEquals(emptySet<String>(), store.playedRounds("another-pack"))
    }

    @Test
    fun viaIsKeptAndLeftOutWhenAbsent() {
        val file = File(tmp.root, "v.piyoresults")
        val store = ResultsStore(file) { "device-1" }
        val pc = AiNoteJson("Q1", "why", "claude-sonnet-5-5", "why?", "because", via = "pc")
        val line = ChatLineJson("character", "いいね", via = "pc")
        store.add(round("phone-a").copy(ai = listOf(pc, pc.copy(via = null)), chat = listOf(line)), "2026-12-20T10:00:00")
        val kept = store.load()!!.rounds.single()
        assertEquals("pc", kept.ai[0].via)
        assertEquals("pc", kept.chat[0].via)
        assertEquals(2, Regex("\"via\"").findAll(file.readText()).count())   // the PC note and line; none on the key's note
    }

    @Test
    fun aRoundsAiNotesAndChatAreKept() {
        val file = File(tmp.root, "r.piyoresults")
        val store = ResultsStore(file) { "device-1" }
        val note = AiNoteJson("Q1", "judge", "claude-opus-5-5", "mine?", "close", verdict = "close")
        val chat = listOf(ChatLineJson("character", "いいね"), ChatLineJson("learner", "好ましいだよ", correction = "好ましいよ"))
        store.add(round("phone-a").copy(ai = listOf(note), chat = chat), "2026-12-20T10:00:00")
        val kept = store.load()!!.rounds.single()
        assertEquals(listOf(note), kept.ai)
        assertEquals(chat, kept.chat)
        val plain = File(tmp.root, "plain.piyoresults")
        ResultsStore(plain) { "device-1" }.add(round("phone-b"), "2026-12-20T10:00:00")
        val keys = Json.parseToJsonElement(plain.readText()).jsonObject["rounds"]!!.jsonArray[0].jsonObject.keys
        assertFalse(keys.any { it in setOf("ai", "chat", "practice") })
    }

    @Test
    fun resultsCarryByAndAnswer() {
        val free = ResultJson.of(AttemptResult("待つ", true, 1, Labels(), by = "self", answer = "  ここで待つね。 "))
        assertEquals("self", free.by)
        assertEquals("ここで待つね。", free.answer)
        val matched = ResultJson.of(AttemptResult("Q1", true, 1, Labels()))
        assertEquals(null, matched.by)
        assertEquals(null, matched.answer)
    }
}
