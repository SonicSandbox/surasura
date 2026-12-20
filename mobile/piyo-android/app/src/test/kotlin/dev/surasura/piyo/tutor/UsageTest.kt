package dev.surasura.piyo.tutor

import org.junit.Assert.assertEquals
import org.junit.Rule
import org.junit.Test
import org.junit.rules.TemporaryFolder
import java.io.File
import java.time.YearMonth

class UsageTest {
    @get:Rule val tmp = TemporaryFolder()
    private var month = YearMonth.of(2026, 12)
    private fun usage() = Usage(File(tmp.root, "tutor/usage.json")) { month }

    @Test
    fun oneMillionOpusOutputTokensIsTwentyDollars() {
        usage().add(TutorModel.OPUS, Spend(0, 1_000_000, 0, 0))
        assertEquals(20.0, usage().thisMonthDollars(), 1e-9)
    }

    @Test
    fun cacheWritesCostOneAndAQuarterInput() {
        usage().add(TutorModel.SONNET, Spend(0, 0, 0, 1_000_000))
        assertEquals(2.5, usage().thisMonthDollars(), 1e-9)
    }

    @Test
    fun cacheReadsAndInputAddUp() {
        usage().add(TutorModel.HAIKU, Spend(1_000_000, 0, 1_000_000, 0))
        usage().add(TutorModel.HAIKU, Spend(0, 2_000_000, 0, 0))
        assertEquals(0.10 + 0.01 + 1.0, usage().thisMonthDollars(), 1e-9)
    }

    @Test
    fun aNewMonthStartsAtZero() {
        usage().add(TutorModel.OPUS, Spend(0, 1_000_000, 0, 0))
        month = YearMonth.of(2027, 1)
        assertEquals(0.0, usage().thisMonthDollars(), 1e-9)
    }
}
