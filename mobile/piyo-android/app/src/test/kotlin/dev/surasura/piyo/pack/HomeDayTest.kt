package dev.surasura.piyo.pack

import org.junit.Assert.assertEquals
import org.junit.Test
import java.time.LocalDate
import java.time.LocalDateTime

class HomeDayTest {
    @Test
    fun homeLooksAgainOnceAnkisDayHasTurned() {
        val shown = LocalDate.parse("2026-12-21")
        assertEquals(false, HomeDay.turned(shown, LocalDateTime.parse("2026-12-22T03:59")))
        assertEquals(true, HomeDay.turned(shown, LocalDateTime.parse("2026-12-22T08:00")))
        assertEquals(true, HomeDay.turned(null, LocalDateTime.parse("2026-12-22T08:00")))
    }

    @Test
    fun noRoundStartsWhileASyncCanReplaceItsPack() {
        assertEquals(true, HomeDay.mayStart(syncing = false, busy = false))
        assertEquals(false, HomeDay.mayStart(syncing = true, busy = false))
        assertEquals(false, HomeDay.mayStart(syncing = false, busy = true))
    }

    @Test
    fun comingPackIsAwayFromToday() {
        assertEquals(true, HomeDay.awayFromToday("2026-12-22-day", "2026-12-21-day"))
    }

    @Test
    fun todayIsNotAway() {
        assertEquals(false, HomeDay.awayFromToday("2026-12-21-day", "2026-12-21-day"))
        assertEquals(false, HomeDay.awayFromToday("2026-12-22-day", null))
        assertEquals(false, HomeDay.awayFromToday(null, "2026-12-21-day"))
    }
}
