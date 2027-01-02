package dev.surasura.piyo.pack

/** The new words a day's pack was made for. */
object DayWords {
    /**
     * In the pack's order, each once: every one is in its Fill in and in its Dictation rounds, so a word only one of
     * the two has isn't the day's. None for a pack without a day (a round made now, a pack built by hand).
     */
    fun of(pack: Pack): List<String> {
        if (pack.date == null) return emptyList()
        fun named(kind: String) = pack.rounds.filter { it.kind == kind }.flatMap { r -> r.items.map { it.word } }.distinct()
        val cloze = named("cloze")
        val dictation = named("dictation")
        return if (cloze.isEmpty()) dictation else if (dictation.isEmpty()) cloze else cloze.filter { it in dictation }
    }
}
