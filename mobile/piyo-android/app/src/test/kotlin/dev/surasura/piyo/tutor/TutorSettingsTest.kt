package dev.surasura.piyo.tutor

import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Rule
import org.junit.Test
import org.junit.rules.TemporaryFolder
import java.io.File

class TutorSettingsTest {
    @get:Rule val tmp = TemporaryFolder()

    @Test
    fun noFileMeansPcOnly() {
        assertEquals(Tutor(viaPc = true, withKey = false, TutorModel.DEFAULT), TutorSettings(File(tmp.root, "tutor/settings.json")).load())
    }

    @Test
    fun aBrokenFileIsPcOnly() {
        val file = File(tmp.root, "settings.json").apply { writeText("{not json") }
        assertEquals(Tutor(viaPc = true, withKey = false, TutorModel.DEFAULT), TutorSettings(file).load())
    }

    @Test
    fun settingsAreKept() {
        val file = File(tmp.root, "tutor/settings.json")
        TutorSettings(file).save(Tutor(viaPc = false, withKey = true, TutorModel.HAIKU))
        assertEquals(Tutor(viaPc = false, withKey = true, TutorModel.HAIKU), TutorSettings(file).load())
    }

    /** The file Mattias's phone has: the old master switch off, the PC on. */
    @Test
    fun oldFileWithPcOnlyKeepsThePc() {
        val file = saved("""{"on":false,"model":"claude-sonnet-5-5","viaPc":true}""")
        assertEquals(Tutor(viaPc = true, withKey = false, TutorModel.SONNET), TutorSettings(file).load())
    }

    @Test
    fun oldFileOnMeansKey() {
        val file = saved("""{"on":true,"model":"claude-sonnet-5-5"}""")
        assertEquals(Tutor(viaPc = false, withKey = true, TutorModel.SONNET), TutorSettings(file).load())
    }

    /** A choice saved before a newer version of the model came out stays with that kind of model. */
    @Test
    fun anOlderVersionIsTheSameChoice() {
        fun model(id: String) = TutorSettings(saved("""{"viaPc":true,"withKey":false,"model":"$id"}""")).load().model
        assertEquals(TutorModel.OPUS, model("claude-opus-5-5"))
        assertEquals(TutorModel.SONNET, model("claude-sonnet-5-5"))
        assertEquals(TutorModel.HAIKU, model("claude-haiku-5-5"))
        assertEquals(TutorModel.DEFAULT, model("something-else"))
    }

    private fun saved(text: String) = File(tmp.root, "tutor/settings.json").apply { parentFile!!.mkdirs(); writeText(text) }

    @Test
    fun cleanKeyTrimsAndRefusesEmpty() {
        assertEquals("sk-ant-xxxxxxxxxxxxxxxxxxxx", cleanKey(" sk-ant-xxxxxxxx\nxxxxxxxxxxxx\n"))
        assertNull(cleanKey("   "))
        assertNull(cleanKey("short"))
    }
}
