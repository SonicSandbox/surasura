package dev.surasura.piyo.pack

import dev.surasura.piyo.Fixtures
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Rule
import org.junit.Test
import org.junit.rules.TemporaryFolder
import java.time.LocalDate
import java.time.LocalDateTime

class PackStoreTest {
    @get:Rule val tmp = TemporaryFolder()

    private fun json(id: String, date: String?): String = Fixtures.PACK_JSON
        .replace("\"2026-12-20-morning\"", "\"$id\"")
        .replace("\"made\"", if (date != null) "\"date\": \"$date\", \"made\"" else "\"made\"")

    private fun store(vararg packs: Pair<String, String?>, current: Boolean = false): PackStore {
        val store = PackStore(tmp.root)
        packs.forEach { (id, date) -> store.install(Fixtures.packZip(json(id, date)), makeCurrent = current) }
        return store
    }

    private val day = LocalDate.of(2026, 12, 22)

    @Test
    fun todayIsThePackOfTheDay() {
        val store = store("2026-12-21-day" to "2026-12-21", "2026-12-22-day" to "2026-12-22", "2026-12-23-day" to "2026-12-23")
        assertEquals("2026-12-22-day", store.today(day)?.id)
        assertEquals("2026-12-23-day", store.today(LocalDate.of(2026, 12, 25))?.id)    // the newest before, past the last
        assertNull(store.today(LocalDate.of(2026, 12, 20)))
    }

    @Test
    fun anUndatedCurrentPackStaysCurrent() {
        val store = store("2026-12-23-day" to "2026-12-23")
        store.install(Fixtures.packZip(json("2026-12-20-2", null)))                      // opened by hand: current
        assertEquals("2026-12-20-2", store.today(day)?.id)
        store.install(Fixtures.packZip(json("2026-12-22-day", "2026-12-22")), makeCurrent = false)
        assertEquals("2026-12-22-day", store.today(day)?.id)                              // the day's own pack wins
    }

    @Test
    fun comingIsLaterPacksByDate() {
        val store = store("2026-12-24-day" to "2026-12-24", "2026-12-22-day" to "2026-12-22", "2026-12-23-day" to "2026-12-23")
        assertEquals(listOf("2026-12-23-day", "2026-12-24-day"), store.coming(day).map { it.id })
    }

    @Test
    fun pruneKeepsUnplayedAndRecentPacks() {
        val store = store("2026-12-10-day" to "2026-12-10", "2026-12-11-day" to "2026-12-11", "2026-12-20-day" to "2026-12-20",
            "old-undated" to null)
        store.install(Fixtures.packZip(json("2026-12-19-2", null)))                      // the current pack, undated
        store.prune(day) { it.id != "2026-12-11-day" }                                   // 12-11 isn't played yet
        assertEquals(setOf("2026-12-11-day", "2026-12-20-day", "2026-12-19-2"), store.all().map { it.id }.toSet())
    }

    @Test
    fun ankiDayTurnsAtFour() {
        assertEquals(LocalDate.of(2026, 12, 21), ankiDay(LocalDateTime.of(2026, 12, 22, 1, 0)))
        assertEquals(LocalDate.of(2026, 12, 22), ankiDay(LocalDateTime.of(2026, 12, 22, 4, 0)))
    }

    @Test
    fun aPacksShaIsKeptWithIt() {
        val store = store("2026-12-22-day" to "2026-12-22")
        assertNull(store.sha256("2026-12-22-day"))
        store.install(Fixtures.packZip(json("2026-12-22-day", "2026-12-22")), makeCurrent = false, sha256 = "ab12")
        assertEquals("ab12", store.sha256("2026-12-22-day"))
    }
}
