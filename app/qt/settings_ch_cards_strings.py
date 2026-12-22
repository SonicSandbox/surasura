"""Words of *How should your card look?* (the Settings revamp, S8 / S9; r7's chapter, DESIGN-LANGUAGE § 2.2).

The chapter's own strings table (BUILD-PLAN § 5.2 #19): the rows' words (`ROWS`, laid over `settings_strings.ROWS`
by the catalog, same shape: label, help, tip, search words), their options, and the picture's. A glyph and a few
words (DESIGN-LANGUAGE § 2.4); the chips' names hold no Japanese, so they read in any language (Sonic, round 6).
"""
# CARD-BUILD: *front*, the switch under the card, has no row of its own: its words find the chapter (on *Surasura
# adds*) — never "anki miner": every Anki query would bring the Card chapter up
FRONT_WORDS = "card type front audio card sentence card isaudiocard issentencecard listen read kiku lapis"
ROWS = {
    # one row of chips: what Surasura adds (Backfill's fills and 順's marks)
    "card_adds": ("Surasura adds", "",
                  "Press one out and it leaves your cards.",
                  "surasura adds patterns examples readings pitch marks 順 junban fill パターン 例文 ふりがな アクセント "
                  "furigana accent example sentences backfill markers star lopsided ✦ tag "
                  # (the five rows it took over: their words still find it)
                  "card order re-order ✦ ⚖ 📖 marks on your cards sentences from your own content reading ruby sentencefurigana "
                  "pitchposition how the word is used " + FRONT_WORDS),
    # PITCH-BUILD: under the Pitch chip, gone with it
    "junban_sentence_pitch": ("⌐  Pitch", "Every word: each word of the sentence in its pitch colour. No sure accent: "
                              "left plain.",
                              "Colours are only ever added: the text and its readings stay.",
                              "pitch accent colour color every word whole sentence sentencefurigana アクセント 高低 ajt "
                              "backfill surasura adds"),
    "junban_backfill_replace": ("into", "",
                                "Every field: you see the cards first; Restore puts them back.",
                                "replace overwrite every field empty fields yours stay into backfill "
                                "replace what's already in the field"),
    "junban_auto_backfill": ("when", "",
                             "By itself: new cards only, and nothing of yours is written over.",
                             "by itself when i press auto backfill automatic fill new cards when "
                             "fill new cards by itself after each reorder unstudied"),
}
# 66 a / CARD-BUILD (CARD-PICK 1 A): *front*, the card Anki Miner makes, a small switch under the card; its ? one line
# (PROVISIONAL words)
TYPE_LABEL = "front"
TYPE_NAME = "Card front"
TYPE_WHY = "What a new card shows first. No sound yet: a sentence card."
CARD_KINDS = {"audio": "Audio card", "sentence": "Sentence card"}       # the toast's names
# The chips: key -> (glyph, name, tip). `marks` is 順's (`junban_tag_markers`), the rest Backfill's fills
CHIPS = {
    "patterns": ("〜", "Patterns", "How the word is used."),
    "sentence": ("❝", "Examples", "Two more sentences from your library."),
    "furigana": ("あ", "Readings", "The reading over the sentence's kanji."),
    "pitch": ("⌐", "Pitch", "The word's pitch colour; a phrase: its first word's; a name: none."),
    "marks": ("✦", "Marks", "High leverage · lopsided · reading, as tags."),
}
LOCKED_TIP = "Never written over: your card keeps its own."
OPTIONS = {
    "card_adds": {key: f"{glyph}  {name}" for key, (glyph, name, _tip) in CHIPS.items()},
    "junban_sentence_pitch": {"word": "the word", "sentence": "every word"},
    "junban_backfill_replace": {False: "Empty fields", True: "Every field"},
    "junban_auto_backfill": {True: "By itself", False: "When I press"},
    "card_type": {"audio": "▶ Audio", "sentence": "Sentence"},
}
OPTION_LINES = {
    "junban_backfill_replace": {False: "yours stay", True: "replaces yours"},
    "junban_auto_backfill": {True: "each new card", False: ""},
}
OPTION_TIPS = {
    "card_adds": {key: tip for key, (_glyph, _name, tip) in CHIPS.items()},
    "junban_sentence_pitch": {"word": "Only the card's own word wears its colour.",
                              "sentence": "Each word of the sentence, where its accent is sure."},
    "junban_backfill_replace": {False: "Empty fields are filled; yours stay.",
                                True: "Shown to you first. Restore puts every card back."},
    "junban_auto_backfill": {True: "New cards only, and nothing of yours is written over.",
                             False: "Nothing is filled until you press Fill."},
    "card_type": {"audio": "The front plays the line's sound; you read it on the back.",
                  "sentence": "The front shows the line."},
}
CARD_TYPE_SET = "New cards: {kind}."                       # the toast once Anki Miner's profile took it
CARD_TYPE_FAILED = "The card type didn't change: {why}"
CARD_TYPE_BUSY = "Anki Miner is busy: try again once it's done."
CARD_TYPE_NO_MINER = "The card type didn't change: Surasura can't find Anki Miner."
NO_WHY = "Anki Miner didn't say why"
AUTO_EMPTY_ONLY = "empty fields only"       # *By itself*'s line while *Every field* is chosen
PRESS_FIRST = "you see it first"            # *When I press*'s line then

# The picture
SAMPLE = "sample"
SAMPLE_TIP = "A sample card. Yours shows once Anki is open."
ONE_OF_YOURS = "one of your cards"
STEP = "{n} of {of}"
PREVIOUS, NEXT = "‹", "›"
PREVIOUS_TIP, NEXT_TIP = "A newer card", "An older card"
IN_ANKI = "🃏  In Anki"
IN_ANKI_TIP = "Open this card in Anki's browser."
IN_ANKI_FAILED = "Anki didn't open the card: {why}"
PATTERNS_LABEL = {"ja": "パターン", "zh": "搭配"}
EXAMPLES_PILL = {"ja": "例文", "zh": "例句"}
TRANSLATION_PILL = {"ja": "翻訳", "zh": "翻译"}
HINT_LABEL = "ヒント"
EMPTY_SLOT_TIP = "Empty on this card: Surasura fills it."
CARD_NAME = "Your card"
