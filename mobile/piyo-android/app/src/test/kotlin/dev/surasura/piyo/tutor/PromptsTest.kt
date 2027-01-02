package dev.surasura.piyo.tutor

import dev.surasura.piyo.pack.Item
import dev.surasura.piyo.pack.Labels
import dev.surasura.piyo.pack.Learner
import dev.surasura.piyo.pack.Pack
import dev.surasura.piyo.pack.Round
import dev.surasura.piyo.pack.Speaker
import dev.surasura.piyo.record.ChatLineJson
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

class PromptsTest {
    private val director = Item.Cloze("院長", "わたしはこの孤児院を管理している{}のボウと申します。", emptyList(),
        listOf(listOf("院長", "いんちょう")), null, "Den som leder ett hem.", "Jag är föreståndaren.", Labels())
    private val orphanage = Item.Cloze("孤児院", "ああ、{}の子供たちだな。", emptyList(),
        listOf(listOf("孤児院", "こじいん")), null, "Ett hem för barn.", null, Labels())
    private val round = Round("r-cloze", "cloze", "Dagens ord", null, null, listOf(director, orphanage))
    private val scene = Round("r-scene", "scene", "Mikas nya spel", Speaker("friend", "Mika"), "Prata om ett spel",
        listOf(Item.Scene("召喚獣", "新しいゲーム始めたんだ。", "audio/s1.mp3", null, emptyList(), null, null, Labels())))
    private val pack = Pack("p1", "ja", null, "2026-12-20T07:00:00", listOf(round, scene), Learner("sv", "N3"))

    private fun Ask.all() = system + "\n" + context + "\n" + user

    @Test
    fun whySendsOnlyTheItemTheAnswerAndTheLearner() {
        val ask = Prompts.why(pack, round, director, "いんちよう").all()
        assertTrue(ask.contains("わたしはこの孤児院を管理している"))
        assertTrue(ask.contains("院長"))
        assertTrue(ask.contains("いんちよう"))
        assertTrue(ask.contains("Swedish"))
        assertTrue(ask.contains("N3"))
        assertFalse(ask.contains("子供たち"))
    }

    @Test
    fun hintNeverSendsTheReading() {
        val ask = Prompts.hint(pack, round, director)
        assertFalse(ask.all().contains("いんちょう"))
        assertTrue(ask.all().contains("Den som leder ett hem."))
    }

    @Test
    fun explainsInEnglishWithoutLearner() {
        val ask = Prompts.why(pack.copy(learner = null), round, director, "x")
        assertTrue(ask.system.contains("English"))
        assertFalse(ask.all().contains("Swedish"))
    }

    @Test
    fun judgeSendsWhatWasTyped() {
        val ask = Prompts.judge(pack, round, director, "えんちょう").all()
        assertTrue(ask.contains("えんちょう"))
        assertTrue(ask.contains("also_right"))
    }

    @Test
    fun chatSendsTheConversationInOrder() {
        val lines = listOf(ChatLineJson("learner", "召喚獣を呼べるの？"), ChatLineJson("character", "うん、呼べるよ！"),
            ChatLineJson("learner", "すごいね"))
        val ask = Prompts.chat(pack, scene, lines, last = false).all()
        val first = ask.indexOf("召喚獣を呼べるの？")
        val second = ask.indexOf("うん、呼べるよ！")
        val third = ask.indexOf("すごいね")
        assertTrue(first in 0 until second && second < third)
        assertTrue(ask.contains("Mika"))
        assertTrue(ask.contains("新しいゲーム始めたんだ。"))
    }

    @Test
    fun theLastChatReplySaysGoodbye() {
        assertTrue(Prompts.chat(pack, scene, emptyList(), last = true).user.contains("goodbye"))
        assertFalse(Prompts.chat(pack, scene, emptyList(), last = false).user.contains("goodbye"))
    }

    @Test
    fun judgeFreeSendsTheTaskTheExampleAndTheAnswer() {
        val free = Item.Free("待つ", "Translate: 駅で友達を待っていた。", "I was waiting for a friend at the station.", null,
            null, null, Labels())
        val reading = Round("r-read", "reading", "At the station", null, null, listOf(free), text = "駅で友達を待っていた。")
        val ask = Prompts.judgeFree(pack, reading, free, "I waited for my friend at the station").all()
        assertTrue(ask.contains("Translate: 駅で友達を待っていた。"))
        assertTrue(ask.contains("I was waiting for a friend at the station."))
        assertTrue(ask.contains("I waited for my friend at the station"))
        assertTrue(ask.contains("also_right"))
        assertTrue(ask.contains("駅で友達を待っていた。"))
    }
}
