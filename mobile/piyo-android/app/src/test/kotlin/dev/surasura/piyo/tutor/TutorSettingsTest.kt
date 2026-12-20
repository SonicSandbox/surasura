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
    fun offByDefault() {
        assertEquals(Tutor(false, TutorModel.DEFAULT), TutorSettings(File(tmp.root, "tutor/settings.json")).load())
    }

    @Test
    fun aBrokenFileIsOff() {
        val file = File(tmp.root, "settings.json").apply { writeText("{not json") }
        assertEquals(Tutor(false, TutorModel.DEFAULT), TutorSettings(file).load())
    }

    @Test
    fun settingsAreKept() {
        val file = File(tmp.root, "tutor/settings.json")
        TutorSettings(file).save(Tutor(true, TutorModel.HAIKU))
        assertEquals(Tutor(true, TutorModel.HAIKU), TutorSettings(file).load())
    }

    @Test
    fun viaPcIsKeptAndOffByDefault() {
        val file = File(tmp.root, "tutor/settings.json").apply { parentFile!!.mkdirs(); writeText("""{"on":true,"model":"claude-sonnet-5-5"}""") }
        assertEquals(false, TutorSettings(file).load().viaPc)
        TutorSettings(file).save(Tutor(true, TutorModel.SONNET, viaPc = true))
        assertEquals(true, TutorSettings(file).load().viaPc)
    }

    @Test
    fun cleanKeyTrimsAndRefusesEmpty() {
        assertEquals("sk-ant-xxxxxxxxxxxxxxxxxxxx", cleanKey(" sk-ant-xxxxxxxx\nxxxxxxxxxxxx\n"))
        assertNull(cleanKey("   "))
        assertNull(cleanKey("short"))
    }
}
