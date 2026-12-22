package dev.surasura.piyo.ui

/** Where the learner is in the app, outside a round. */
sealed interface Place {
    data object Today : Place
    data object Sky : Place
    data object Settings : Place
    data object Days : Place
    data class Day(val date: String) : Place
    data object AddDays : Place
    data object Making : Place
    data object Live : Place

    /** The tab lit at the foot; null where there are no tabs. */
    val tab: Place? get() = takeIf { it == Today || it == Days || it == Live }

    /** Where Back leads; null leaves the app. */
    val back: Place? get() = when (this) {
        Today -> null
        Days, Live, Sky, Settings -> Today
        is Day, AddDays, Making -> Days
    }

    /** Somewhere the days' states and the PC's job are followed. */
    val aboutDays: Boolean get() = this == Days || back == Days

    /** How deep in: going deeper slides in from the right, out again from the left. */
    val depth: Int get() = if (tab != null) 0 else 1
}
