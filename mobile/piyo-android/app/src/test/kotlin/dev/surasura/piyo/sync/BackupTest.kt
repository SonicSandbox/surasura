package dev.surasura.piyo.sync

import org.junit.Assert.assertEquals
import org.junit.Test
import java.io.File

class BackupTest {
    /** The link's token opens the learner's PC: like the tutor's key, it never leaves the phone. */
    @Test
    fun theLinkAndTheKeyAreInNoBackupOrTransfer() {
        for ((file, blocks) in mapOf("backup_rules" to 1, "data_extraction_rules" to 2)) {
            val rules = File("src/main/res/xml/$file.xml").readText()
            for (path in listOf("tutor/", "link.json", "seen_link"))
                assertEquals("$file $path", blocks, Regex("<exclude domain=\"file\" path=\"$path\" />").findAll(rules).count())
        }
    }
}
