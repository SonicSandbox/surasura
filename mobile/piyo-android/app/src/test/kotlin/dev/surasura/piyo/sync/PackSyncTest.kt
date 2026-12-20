package dev.surasura.piyo.sync

import org.junit.Assert.assertEquals
import org.junit.Test

class PackSyncTest {
    @Test
    fun onlyPacksWithANewShaAreFetched() {
        val infos = listOf(PackInfo("a", 10, "s1", "2026-12-22"), PackInfo("b", 10, "s2", "2026-12-23"),
            PackInfo("c", 10, "s3"), PackInfo("d", 10, "s4", "2026-12-24"))
        val kept = mapOf("a" to "s1", "b" to "old", "d" to "x")
        assertEquals(listOf("b", "c"), PackSync.toFetch(infos, kept::get, playing = "d").map { it.id })
    }
}
