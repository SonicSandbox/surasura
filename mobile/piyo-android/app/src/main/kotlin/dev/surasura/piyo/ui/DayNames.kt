package dev.surasura.piyo.ui

import java.time.LocalDate
import java.time.format.DateTimeFormatter
import java.util.Locale

/** A pack's date (YYYY-MM-DD) in words; the date as written when it can't be read. */
object DayNames {
    /** "Tue 22 Dec" */
    fun short(date: String?): String = say(date, "EEE d MMM")
    /** "Tuesday 22 December" */
    fun long(date: String?): String = say(date, "EEEE d MMMM")
    fun weekday(date: String?): String = say(date, "EEEE")
    fun weekdayShort(date: String?): String = say(date, "EEE")
    fun number(date: String?): String = say(date, "d")

    private fun say(date: String?, form: String): String = runCatching {
        LocalDate.parse(date).format(DateTimeFormatter.ofPattern(form, Locale.ENGLISH))
    }.getOrDefault(date ?: "")
}
