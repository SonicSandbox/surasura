package dev.surasura.piyo.sync

import dev.surasura.piyo.pack.PackProblem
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

    @Test
    fun aFetchThatStopsPartwayKeepsWhatCame() {
        val infos = listOf(PackInfo("a", 10, "s1"), PackInfo("b", 10, "s2"), PackInfo("c", 10, "s3"))
        val lost = SyncProblem("lost")
        val stopped = PackSync.fetchEach(infos) { if (it.id == "b") throw lost else it.id }
        assertEquals(listOf("a"), stopped.got)
        assertEquals(lost, stopped.problem)
        val whole = PackSync.fetchEach(infos) { it.id }
        assertEquals(listOf("a", "b", "c"), whole.got)
        assertEquals(null, whole.problem)
    }

    @Test
    fun ofThePacksWithoutADateOnlyTheNewestIsFetched() {
        // hand-built packs: the newest becomes current on the phone; older ones would only be fetched to be pruned
        val infos = listOf(PackInfo("2026-12-20-2", 10, "s2"), PackInfo("2026-12-20-10", 10, "s10"),
            PackInfo("2026-12-20-1", 10, "s1"), PackInfo("2026-12-22-day", 10, "d", "2026-12-22"))
        assertEquals(listOf("2026-12-20-10", "2026-12-22-day"), PackSync.toFetch(infos, { null }, playing = null).map { it.id })
        assertEquals(listOf("2026-12-22-day"),
            PackSync.toFetch(infos, mapOf("2026-12-20-10" to "s10")::get, playing = null).map { it.id })
    }

    @Test
    fun aPackThatDoesNotReadIsPassedOver() {
        val infos = listOf(PackInfo("a", 10, "s1"), PackInfo("b", 10, "s2"), PackInfo("c", 10, "s3"))
        val odd = PackProblem("odd")
        val all = PackSync.fetchEach(infos) { if (it.id == "a") throw odd else it.id }
        assertEquals(listOf("b", "c"), all.got)
        assertEquals(odd, all.problem)
        val lost = SyncProblem("lost")                  // the network is gone: that is what to say, and nothing more to try
        val stopped = PackSync.fetchEach(infos) { throw if (it.id == "a") odd else lost }
        assertEquals(lost, stopped.problem)
    }

    @Test
    fun roundsThePcDidNotTakeAreSaid() {
        assertEquals(null, Received(listOf("a", "b", "old")).missing(listOf("a", "b")))
        assertEquals("The PC didn't take 1 of the rounds. They stay on the phone.\nb: no such round",
            Received(listOf("a"), listOf("b: no such round")).missing(listOf("a", "b")))
    }
}
