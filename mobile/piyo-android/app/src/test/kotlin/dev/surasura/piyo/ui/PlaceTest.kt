package dev.surasura.piyo.ui

import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

class PlaceTest {
    private val all = listOf(Place.Today, Place.Sky, Place.Settings, Place.Days, Place.Day("2026-12-24"), Place.AddDays, Place.Making, Place.Live)

    @Test
    fun backAlwaysLeadsHomeInTheEnd() {
        for (place in all) {
            val way = generateSequence(place) { it.back }.take(10).toList()
            assertEquals(Place.Today, way.last())
        }
        assertNull(Place.Today.back)
    }

    /** The PC's job is followed on every screen about days, so going between them never loses it. */
    @Test
    fun everyScreenAboutDaysFollowsThem() =
        assertEquals(listOf(Place.Days, Place.Day("2026-12-24"), Place.AddDays, Place.Making), all.filter { it.aboutDays })

    @Test
    fun aHundredWordsStillFitTheirPathOnTheScreen() {
        val spots = PathShape.spots(11, 390f, 108f)
        assertEquals(11, spots.size)
        assertTrue(spots.all { it.x in 60f..330f } && spots.zipWithNext().all { (a, b) -> b.y - a.y == 108f && a.x != b.x })
    }

    @Test
    fun datesAreSaidInWords() {
        assertEquals("Tue 22 Dec", DayNames.short("2026-12-22"))
        assertEquals("Tuesday 22 December", DayNames.long("2026-12-22"))
        assertEquals("someday", DayNames.long("someday"))
        assertEquals("Thursday", DayNames.weekday("2026-12-24"))
        assertEquals("24", DayNames.number("2026-12-24"))
    }
}
