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

    /** The network, for the link to the PC on the local network (docs/sync.md), and nothing else. */
    @Test
    fun theOnlyPermissionIsTheNetwork() {
        val permission = Regex("""<uses-permission[^>]*android:name="([^"]+)"""")
        fun asked(file: File) = permission.findAll(file.readText()).map { it.groupValues[1] }
            // androidx's own guard for the app's receivers: a permission of this app, granted to nobody else.
            .filterNot { it.startsWith("dev.surasura.piyo.") }.toSet()
        assertEquals(setOf("android.permission.INTERNET"), asked(File(main, "AndroidManifest.xml")))
        val merged = File(app, "build/intermediates/merged_manifests/debug/processDebugManifest/AndroidManifest.xml")
        assertTrue("no merged manifest: build first", merged.isFile)
        assertEquals(setOf("android.permission.INTERNET"), asked(merged))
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

    @Test
    fun theTutorIsNotBackedUp() {
        val res = File(app, "src/main/res/xml")
        val manifest = File(app, "src/main/AndroidManifest.xml").readText()
        assertTrue(manifest.contains("android:fullBackupContent=\"@xml/backup_rules\""))
        assertTrue(manifest.contains("android:dataExtractionRules=\"@xml/data_extraction_rules\""))
        for (name in listOf("backup_rules.xml", "data_extraction_rules.xml")) {
            assertTrue(name, File(res, name).readText().contains("<exclude domain=\"file\" path=\"tutor/\""))
        }
    }
}
