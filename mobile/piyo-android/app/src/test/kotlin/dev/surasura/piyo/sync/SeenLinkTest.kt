package dev.surasura.piyo.sync

import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Rule
import org.junit.Test
import org.junit.rules.TemporaryFolder
import java.io.File

/** Android hands an app the link it was first opened with again when it is started afresh: a spent one isn't asked about twice. */
class SeenLinkTest {
    @get:Rule val tmp = TemporaryFolder()

    private val link = LinkInfo("192.168.20.100", 47652, "K7Q2X6MFAB", "QA3CFZD2JE6BT7QW")
    private val other = link.copy(code = "K7Q2X6MFAC")
    private val file get() = File(tmp.root, "seen_link")
    private val minute = 60_000L

    @Test
    fun aLinkIsAskedAboutWhileItsCodeLives() {
        assertFalse(SeenLink(file).spent(link, 0))
        assertFalse(SeenLink(file).spent(link, 9 * minute))                     // refused by mistake, then scanned again
        assertTrue(SeenLink(file).spent(link, 10 * minute))                     // from when it was first seen
    }

    @Test
    fun aLinkThatWasUsedIsSpentAtOnce() {
        SeenLink(file).used(link)
        assertTrue(SeenLink(file).spent(link, 1))
        assertFalse(SeenLink(file).spent(other, 1))                             // a new code is a new link
    }

    @Test
    fun theCodeItselfIsNeverKept() {
        SeenLink(file).used(link)
        assertFalse(file.readText().contains(link.code))
    }

    @Test
    fun aBrokenFileOrAClockSetBackAsks() {
        file.writeText("half")
        assertFalse(SeenLink(file).spent(link, 20 * minute))
        assertFalse(SeenLink(file).spent(link, 0))
    }
}
