package dev.surasura.piyo.pack

import dev.surasura.piyo.Fixtures
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Assert.fail
import org.junit.Rule
import org.junit.Test
import org.junit.rules.TemporaryFolder
import java.io.File

class PackReaderTest {
    @get:Rule val tmp = TemporaryFolder()

    private fun problem(json: String, audio: Set<String> = Fixtures.AUDIO): String = try {
        PackReader.parse(json, audio)
        fail("expected a PackProblem"); ""
    } catch (e: PackProblem) {
        e.message!!
    }

    @Test
    fun aPackIsReadWithItsRoundsAndItems() {
        val read = PackReader.read(Fixtures.packZip(), tmp.newFolder("audio"))
        val pack = read.pack
        assertEquals("2026-12-20-morning", pack.id)
        assertEquals("ja", pack.language)
        assertEquals(listOf("r-quiz-1", "r-cloze-1", "r-dict-1"), pack.rounds.map { it.roundId })
        val choice = pack.rounds[0].items.single() as Item.Choice
        assertEquals(0, choice.answer)
        assertEquals("casual refusal", choice.labels.pattern)
        assertEquals(Speaker("friend", "Mika"), pack.rounds[0].speaker)
        val cloze = pack.rounds[1].items.single() as Item.Cloze
        assertEquals("毎朝コーヒーを", cloze.before)
        assertEquals("。", cloze.after)
        assertEquals("rule-te-shimau", pack.rounds[2].items.single().labels.review)
        assertEquals(Fixtures.PACK_JSON, read.json)
    }

    @Test
    fun aDateIsReadAndOptional() {
        assertEquals(null, PackReader.parse(Fixtures.PACK_JSON, Fixtures.AUDIO).date)
        val dated = Fixtures.PACK_JSON.replace("\"made\"", "\"date\": \"2026-12-22\", \"made\"")
        assertEquals("2026-12-22", PackReader.parse(dated, Fixtures.AUDIO).date)
        assertTrue(problem(Fixtures.PACK_JSON.replace("\"made\"", "\"date\": \"22 Dec\", \"made\"")).contains("date"))
    }

    @Test
    fun unknownKindsTypesAndFieldsAreSkipped() {
        val pack = PackReader.parse(Fixtures.PACK_JSON, Fixtures.AUDIO)
        assertFalse(pack.rounds.any { it.kind == "chat" })
        assertEquals(1, pack.rounds[0].items.size)
    }

    @Test
    fun theAudioIsWrittenOnlyIntoTheAudioFolder() {
        val root = tmp.newFolder("root")
        val audio = File(root, "audio")
        PackReader.read(Fixtures.packZip(extra = mapOf("../evil.mp3" to byteArrayOf(9), "audio/../../x.mp3" to byteArrayOf(9),
            "other.txt" to byteArrayOf(9))), audio)
        assertEquals(Fixtures.AUDIO.map { it.removePrefix("audio/") }.toSet(), audio.list()!!.toSet())
        assertEquals(setOf("audio"), root.list()!!.toSet())
        assertFalse(File(tmp.root, "evil.mp3").exists())
    }

    @Test
    fun aZipWithoutPackJsonIsNotAPack() {
        try {
            PackReader.read(Fixtures.zip(mapOf("hello.txt" to byteArrayOf(1))), tmp.newFolder("a"))
            fail()
        } catch (e: PackProblem) {
            assertTrue(e.message!!.contains("pack.json"))
        }
    }

    @Test
    fun anotherFormatIsRefused() {
        assertTrue(problem(Fixtures.PACK_JSON.replace("piyo-pack/0", "piyo-pack/1")).contains("piyo-pack/1"))
    }

    @Test
    fun partsAreReadAndCanStandInForAcceptedForms() {
        val withParts = Fixtures.PACK_JSON.replace("\"accepted\": [\"飲む\", \"のむ\"]",
            "\"parts\": [[\"飲む\", \"のむ\"]]")
        val cloze = PackReader.parse(withParts, Fixtures.AUDIO).rounds[1].items[0] as Item.Cloze
        assertEquals(listOf(listOf("飲む", "のむ")), cloze.parts)
        assertEquals(emptyList<String>(), cloze.accepted)
        assertEquals("飲む", cloze.answer)
        assertTrue(problem(Fixtures.PACK_JSON.replace("\"accepted\": [\"飲む\", \"のむ\"]",
            "\"parts\": [[]]")).contains("parts"))
    }

    @Test
    fun brokenItemsSayWhichRoundAndItem() {
        assertTrue(problem(Fixtures.PACK_JSON.replace("\"answer\": 0", "\"answer\": 5")).contains("Round r-quiz-1, item Q1"))
        assertTrue(problem(Fixtures.PACK_JSON.replace("毎朝コーヒーを{}。", "毎朝コーヒーを。")).contains("blank"))
        assertTrue(problem(Fixtures.PACK_JSON.replace("\"audio/c1.mp3\"", "\"audio/zz.mp3\"")).contains("audio/zz.mp3"))
        assertTrue(problem(Fixtures.PACK_JSON.replace("[\"飲む\", \"のむ\"]", "[\" 。\"]")).contains("accepted"))
    }

    @Test
    fun aRoundTwiceAndABadLanguageAreRefused() {
        assertTrue(problem(Fixtures.PACK_JSON.replace("r-cloze-1", "r-quiz-1")).contains("twice"))
        assertTrue(problem(Fixtures.PACK_JSON.replace("\"ja\"", "\"sv\"")).contains("language"))
        assertTrue(problem("{not json").contains("can't be read"))
    }

    @Test
    fun aPackWithNothingToPlayIsRefused() {
        val onlyChat = """{"format":"piyo-pack/0","id":"p","language":"zh","made":"2026-12-20T07:30:00",
            "rounds":[{"round_id":"r1","kind":"chat","items":[]}]}"""
        assertTrue(problem(onlyChat).contains("no round"))
    }

    @Test
    fun anUndatedPackReplacedByHandGoesWhenTheStoreIsPruned() {
        val store = PackStore(tmp.newFolder("files"))
        val pack = store.install(Fixtures.packZip())
        assertEquals(pack, store.current())
        assertTrue(store.audioFile(pack, "audio/q1.mp3").isFile)
        val second = store.install(Fixtures.packZip(Fixtures.PACK_JSON.replace("2026-12-20-morning", "2026-12-21")))
        assertEquals("2026-12-21", store.current()!!.id)
        store.prune(java.time.LocalDate.of(2026, 12, 21)) { true }
        assertFalse(store.audioFile(pack, "audio/q1.mp3").exists())
        assertTrue(store.audioFile(second, "audio/q1.mp3").isFile)
    }

    @Test
    fun aBadPackLeavesTheCurrentOneInPlace() {
        val store = PackStore(tmp.newFolder("files"))
        val pack = store.install(Fixtures.packZip())
        try {
            store.install(Fixtures.packZip(Fixtures.PACK_JSON.replace("\"ja\"", "\"sv\"")))
            fail()
        } catch (e: PackProblem) {
            assertEquals(pack, store.current())
        }
    }

    @Test
    fun aSceneIsReadWithItsLineAndReplies() {
        val pack = PackReader.parse(Fixtures.SCENE_JSON, Fixtures.SCENE_AUDIO)
        val round = pack.rounds.single()
        assertEquals("scene", round.kind)
        val scene = round.items[0] as Item.Scene
        assertEquals("ねえ、引っ越しが大変なんだ。", scene.line)
        assertEquals("audio/s1.mp3", scene.audio)
        assertEquals("Offer to help.", scene.prompt)
        assertEquals(listOf(Item.Reply("手伝おうか？", "audio/s1a.mp3"), Item.Reply("何か手伝えることある？", "audio/s1b.mp3")), scene.replies)
        assertEquals(null, (round.items[1] as Item.Scene).prompt)
    }

    @Test
    fun aSceneNeedsItsLineAudioAndOneToThreeVoicedReplies() {
        fun broken(from: String, to: String) = problem(Fixtures.SCENE_JSON.replaceFirst(from, to), Fixtures.SCENE_AUDIO)
        assertTrue(broken("\"audio\": \"audio/s1.mp3\",", "").contains("its audio is missing"))
        assertTrue(broken("\"line\": \"ねえ、引っ越しが大変なんだ。\",", "").contains("its line is missing"))
        assertTrue(broken("{\"text\": \"うん、運ぶね。\", \"audio\": \"audio/s2a.mp3\"}", "").contains("1 to 3 replies"))
        assertTrue(broken("\"audio\": \"audio/s1b.mp3\"", "\"audio\": \"audio/nope.mp3\"").contains("isn't in the pack"))
        assertTrue(broken("{\"text\": \"うん、運ぶね。\", ", "{").contains("each reply needs its text and audio"))
    }

    @Test
    fun aPacksLearnerIsRead() {
        val json = Fixtures.PACK_JSON.replace("\"made\":", "\"learner\": {\"explain_in\": \"sv\", \"level\": \"N3\"},\n          \"made\":")
        val pack = PackReader.read(Fixtures.packZip(json), tmp.newFolder("audio")).pack
        assertEquals(Learner("sv", "N3"), pack.learner)
    }

    @Test
    fun aPackWithoutLearnerStillReads() {
        assertEquals(null, PackReader.read(Fixtures.packZip(), tmp.newFolder("audio")).pack.learner)
    }

    @Test
    fun readingRoundKeepsItsText() {
        val round = PackReader.parse(Fixtures.READING_JSON, Fixtures.READING_AUDIO).rounds[0]
        assertEquals("駅で友達を待っていた。", round.text)
        assertEquals("audio/t1.mp3", round.textAudio)
    }

    @Test
    fun freeItemIsRead() {
        val free = PackReader.parse(Fixtures.READING_JSON, Fixtures.READING_AUDIO).rounds[0].items[1] as Item.Free
        assertEquals("Translate: 駅で友達を待っていた。", free.prompt)
        assertEquals("I was waiting for a friend at the station.", free.example)
        assertEquals("Someone is late.", free.hint)
    }

    @Test
    fun freeWithoutExampleIsSkipped() {
        val json = Fixtures.READING_JSON.replace("\"example\": \"I was waiting for a friend at the station.\", ", "")
        assertEquals(1, PackReader.parse(json, Fixtures.READING_AUDIO).rounds[0].items.size)
    }

    @Test
    fun textAudioMustBeInTheZip() {
        assertTrue(problem(Fixtures.READING_JSON, emptySet()).contains("audio/t1.mp3"))
    }

    @Test
    fun produceAndWriteArePlayable() {
        assertEquals(listOf("reading", "produce", "write"),
            PackReader.parse(Fixtures.READING_JSON, Fixtures.READING_AUDIO).rounds.map { it.kind })
    }
}
