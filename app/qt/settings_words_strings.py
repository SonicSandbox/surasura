"""Words of the *Your words* chapters (the Settings revamp, S5; r7's *Known words*, *Level* and *One word*).

The chapters' own strings table (BUILD-PLAN § 5.2 #19): the rows' words (`ROWS`, laid over `settings_strings.ROWS` by
the catalog, same shape: label, help, tip, search words) and the pictures'. A glyph and a few words (DESIGN-LANGUAGE
§ 2.4); the old names stay search words.
"""
ROWS = {
    # Known words: Anki first; a list is a head start beside it (r7), never instead of it
    "known_import": ("Start from a list", "Asks before it adds or replaces — a backup is kept",
                     "A head start: words you know from Migaku, Jiten or a file",
                     "start from a list import migaku jiten apkg file head start"),
    # One word: r7's three switches, each two words
    "ignore_names": ("Names", "Skip: names leave your list and never count as new.", "Skip: names (田中, 克莱恩) never count as new. Next Generate.",
                     "ignore names learn skip 田中 克莱恩"),
    "phrase_rows": ("Idioms", "Set phrases you meet often get their own rows: 気がする, 腑に落ちる.", "One word: 腑に落ちる is one row. Their parts: 腑 + 落ちる.",
                    "idioms as rows set phrases one word parts 気がする 腑に落ちる"),
    "count_song_lyrics": ("Songs", "Opening and ending songs repeat every episode. Skip: their lyrics don't count.", "Learn: a show's OP / ED lyrics count. Next Generate.",
                          "songs lyrics op ed opening ending karaoke count learn skip"),
}
# The switches as two tablets: row id -> ((value, label), (value, label)), r7's order
PAIRS = {
    "ignore_names": ((False, "Learn"), (True, "Skip")),
    "phrase_rows": ((True, "One word"), (False, "Their parts")),
    "count_song_lyrics": ((True, "Learn"), (False, "Skip")),
}

# --- Known words' picture -------------------------------------------------------------------------------------------- #
KNOWN_FROM = {"anki": "Anki", "import": "A list"}
KNOWN = "known"
KNOWN_ANKI = "your Anki cards"
KNOWN_LIST = "a head start from a list"
KNOWN_LIGHT = {True: "Anki answered at the last sync", False: "Anki didn't answer at the last sync",
               None: "No sync yet"}
KNOWN_READING = "…"
KNOWN_COUNT = "{n:,}"
KNOWN_ANKI_LINE = "<b>{n:,}</b> {words}"          # rich text: {words} comes escaped
KNOWN_LIST_LINE = "{words} <b>{n:,}</b>"

# --- Level's control ------------------------------------------------------------------------------------------------- #
LEVEL_COVERAGE = "of your content"
LEVEL_EVERY_H = "every {hours} h"
LEVEL_EVERY_MIN = "every {minutes} min"
LEVEL_EVERY_LINE = "or sooner, each word comes up"
LEVEL_WORDS = "words to learn"
LEVEL_EMPTY = "Add something to your library: the numbers come from it"
LEVEL_WORD_TIP = "{word}: a word this level adds"
LEVEL_PERCENT = "{percent:.1f} %"

# --- One word's picture ---------------------------------------------------------------------------------------------- #
PASSAGE_COUNT = "words to learn here"
PASSAGE_COUNT_LINE = "<b>{n}</b>&nbsp;&nbsp;{words}"   # rich text: {words} comes escaped
PASSAGE_TIP = "A sample: the marks follow the switches below"
