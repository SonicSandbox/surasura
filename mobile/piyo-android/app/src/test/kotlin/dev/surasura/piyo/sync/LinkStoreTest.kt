package dev.surasura.piyo.sync

import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Rule
import org.junit.Test
import org.junit.rules.TemporaryFolder
import java.io.File

class LinkStoreTest {
    @get:Rule val tmp = TemporaryFolder()

    @Test
    fun aLinkIsKeptAndForgotten() {
        val store = LinkStore(File(tmp.root, "link.json"))
        assertNull(store.load())
        val link = Linked("192.168.20.100", 47652, "QA3CFZD2JE6BT7QW", "token", "PC")
        store.save(link)
        assertEquals(link, LinkStore(File(tmp.root, "link.json")).load())
        store.forget()
        assertNull(store.load())
    }

    @Test
    fun aKeptLinkToAnAddressOffTheLocalNetworkIsIgnored() {
        val file = File(tmp.root, "link.json")
        file.writeText("""{"host":"8.8.8.8","port":443,"pin":"QA3CFZD2JE6BT7QW","token":"t","pc":"x"}""")
        assertNull(LinkStore(file).load())
        file.writeText("{ half")
        assertNull(LinkStore(file).load())
    }
}
