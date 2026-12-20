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

    private fun problem(json: String): String = try {
        PackReader.parse(json, Fixtures.AUDIO)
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
    fun theStoreKeepsOnlyTheCurrentPackAndReadsItBack() {
        val store = PackStore(tmp.newFolder("files"))
        val pack = store.install(Fixtures.packZip())
        assertEquals(pack, store.current())
        assertTrue(store.audioFile(pack, "audio/q1.mp3").isFile)
        val second = store.install(Fixtures.packZip(Fixtures.PACK_JSON.replace("2026-12-20-morning", "2026-12-21")))
        assertEquals("2026-12-21", store.current()!!.id)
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
}
