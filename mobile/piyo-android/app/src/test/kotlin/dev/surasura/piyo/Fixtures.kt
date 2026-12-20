package dev.surasura.piyo

import java.io.ByteArrayInputStream
import java.io.ByteArrayOutputStream
import java.util.zip.ZipEntry
import java.util.zip.ZipOutputStream

object Fixtures {
    val PACK_JSON = """
        {
          "format": "piyo-pack/0",
          "id": "2026-12-20-morning",
          "language": "ja",
          "title": "Sunday morning",
          "made": "2026-12-20T07:30:00",
          "future_field": {"ignored": true},
          "rounds": [
            {
              "round_id": "r-quiz-1",
              "kind": "quiz",
              "title": "Plans for the weekend",
              "speaker": {"role": "friend", "name": "Mika"},
              "purpose": "Turn down a friend's invitation",
              "items": [
                {"type": "choice", "word": "Q1", "prompt": "土曜日、暇？", "prompt_audio": "audio/q1.mp3",
                 "choices": ["ごめん、ちょっと用事があって。", "はい、暇でございます。", "土曜日です。"], "answer": 0,
                 "hint": "A friend: keep it casual.", "explanation": "Casual and soft.", "example_audio": "audio/q1x.mp3",
                 "pattern": "casual refusal"},
                {"type": "a-type-from-the-future", "word": "Q2"}
              ]
            },
            {
              "round_id": "r-cloze-1",
              "kind": "cloze",
              "title": "Morning",
              "items": [
                {"type": "cloze", "word": "飲む", "line": "毎朝コーヒーを{}。", "accepted": ["飲む", "のむ"],
                 "hint": "Something you do with coffee.", "audio": "audio/c1.mp3", "translation": "I drink coffee every morning."}
              ]
            },
            {
              "round_id": "r-dict-1",
              "kind": "dictation",
              "title": "Listen and write",
              "items": [
                {"type": "dictation", "word": "食べる", "audio": "audio/d1.mp3", "text": "パンを食べる。", "accepted": ["パンを食べる", "ぱんをたべる"],
                 "review": "rule-te-shimau"}
              ]
            },
            {"round_id": "r-chat-1", "kind": "chat", "title": "A chat", "items": [{"type": "choice"}]}
          ]
        }
    """.trimIndent()

    val AUDIO = setOf("audio/q1.mp3", "audio/q1x.mp3", "audio/c1.mp3", "audio/d1.mp3")

    /** A scene round: a character's line to answer out loud, with example replies. */
    val SCENE_JSON = """
        {
          "format": "piyo-pack/0", "id": "scene-test", "language": "ja", "made": "2026-12-20T13:00:00",
          "rounds": [
            {
              "round_id": "r-scene-1", "kind": "scene", "title": "Moving day",
              "speaker": {"role": "friend", "name": "Mika"}, "purpose": "Offer to help a friend move",
              "items": [
                {"type": "scene", "word": "手伝う", "line": "ねえ、引っ越しが大変なんだ。", "audio": "audio/s1.mp3",
                 "prompt": "Offer to help.", "hint": "手伝おうか？",
                 "replies": [{"text": "手伝おうか？", "audio": "audio/s1a.mp3"}, {"text": "何か手伝えることある？", "audio": "audio/s1b.mp3"}],
                 "translation": "Hey, moving is such a pain."},
                {"type": "scene", "word": "運ぶ", "line": "じゃあ、この箱お願い。", "audio": "audio/s2.mp3",
                 "replies": [{"text": "うん、運ぶね。", "audio": "audio/s2a.mp3"}]}
              ]
            }
          ]
        }
    """.trimIndent()

    val SCENE_AUDIO = setOf("audio/s1.mp3", "audio/s1a.mp3", "audio/s1b.mp3", "audio/s2.mp3", "audio/s2a.mp3")

    fun zip(entries: Map<String, ByteArray>): ByteArrayInputStream {
        val out = ByteArrayOutputStream()
        ZipOutputStream(out).use { zip ->
            for ((name, bytes) in entries) {
                zip.putNextEntry(ZipEntry(name))
                zip.write(bytes)
                zip.closeEntry()
            }
        }
        return ByteArrayInputStream(out.toByteArray())
    }

    fun packZip(json: String = PACK_JSON, extra: Map<String, ByteArray> = emptyMap()): ByteArrayInputStream =
        zip(mapOf("pack.json" to json.toByteArray()) + AUDIO.associateWith { byteArrayOf(1, 2, 3) } + extra)
}
