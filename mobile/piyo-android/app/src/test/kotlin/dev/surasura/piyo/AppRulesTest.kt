package dev.surasura.piyo

import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Test
import java.io.File

/** The app's standing rules, read from its own files: offline, colours by token, labels in strings.xml. */
class AppRulesTest {
    private val app = File(System.getProperty("piyo.app.dir") ?: "app")
    private val main = File(app, "src/main")
    private val kotlinSources = File(main, "kotlin").walkTopDown().filter { it.isFile && it.extension == "kt" }.toList()

    @Test
    fun theManifestAsksForNoPermissionAtAll() {
        val manifest = File(main, "AndroidManifest.xml").readText()
        assertTrue("uses-permission found", "uses-permission" !in manifest)
    }

    @Test
    fun colourValuesAreWrittenOnlyInPiyoTokens() {
        val hex = Regex("""Color\(0x""")
        val offenders = kotlinSources.filter { it.name != "PiyoTokens.kt" && hex.containsMatchIn(it.readText()) }
        assertEquals(emptyList<String>(), offenders.map { it.name })
    }

    @Test
    fun theXmlColoursMatchTheirTokens() {
        val tokens = File(main, "kotlin/dev/surasura/piyo/ui/PiyoTokens.kt").readText()
        val inKotlin = Regex("""val (\w+) = Color\(0xFF([0-9A-F]{6})\)""").findAll(tokens)
            .associate { it.groupValues[1].lowercase() to it.groupValues[2] }
        val xml = File(main, "res/values/colors.xml").readText()
        val inXml = Regex("""<color name="(\w+)">#FF([0-9A-F]{6})</color>""").findAll(xml)
            .associate { it.groupValues[1].replace("_", "") to it.groupValues[2] }
        assertTrue(inXml.isNotEmpty())
        for ((name, value) in inXml) {
            assertEquals("colors.xml $name", inKotlin[name], value)
        }
    }

    @Test
    fun noLabelIsWrittenInTheCode() {
        val literal = Regex("""Text\(\s*"[^"?]*\p{L}""")
        val offenders = kotlinSources.filter { literal.containsMatchIn(it.readText()) }
        assertEquals(emptyList<String>(), offenders.map { it.name })
    }
}
