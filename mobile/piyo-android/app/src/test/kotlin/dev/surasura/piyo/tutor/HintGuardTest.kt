package dev.surasura.piyo.tutor

import dev.surasura.piyo.pack.Item
import dev.surasura.piyo.pack.Labels
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

class HintGuardTest {
    private val director = Item.Cloze("院長", "この{}です。", listOf("院長さん"), listOf(listOf("院長", "いんちょう")),
        null, null, null, Labels())

    @Test
    fun refusesTheAnswer() = assertFalse(HintGuard.allowed("Det är 院長 förstås.", director))

    @Test
    fun refusesTheReadingInKatakana() = assertFalse(HintGuard.allowed("Det låter som インチョウ.", director))

    @Test
    fun refusesAnAcceptedForm() =
        assertFalse(HintGuard.allowed("Hint: 院 長 さ ん", director.copy(parts = emptyList())))

    @Test
    fun allowsAPlainHint() = assertTrue(HintGuard.allowed("Den som har ansvaret för ett barnhem.", director))
}
