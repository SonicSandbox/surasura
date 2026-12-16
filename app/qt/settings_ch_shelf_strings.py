"""The shelf's chapters' words (S11 of the Settings revamp: Library · Journey page · App; BUILD-PLAN § 5.2 call 19 —
each chapter file has its own strings table, like a module's `qt_strings.py`). The catalog lays `ROWS` / `OPTIONS` /
`OPTION_TIPS` over `settings_strings`' tables (`settings_catalog._chapter_words`), so every reader of a row's words — the
page, search, the answers — reads these for the rows they name.

Every string is plain text; a painted one goes through `scrub.shown` (the picture-mode audit). Tooltips ≤ 12 words.
"""

# --- the new rows: (label, help, tip, the words search also finds) ------------------------------------------------- #
ROWS = {
    "new_episode": ("A new episode", "Where a show's next episode goes once Surasura finds it.",
                    "Where the next episode of a show goes",
                    "new episode arrivals next joins show waits new arrivals"),
    "updates": ("Updates", "Asks GitHub for new versions at start. Off: no request at all.",
                "Whether Surasura looks for a new version of itself and Anki Miner",
                "updates update check github new version automatically install"),
}
OPTIONS = {
    "new_episode": {"after-show": "Joins its show", "wait": "Waits in New arrivals", "own": "Your own"},
    "updates": {"off": "Off", "tell": "Tell me", "auto": "One click"},     # (lead, provisional: Sonic may reword)
}
OPTION_TIPS = {
    "new_episode": {"after-show": "It goes straight after its show in your library",
                    "wait": "It waits in New arrivals until you place it",
                    "own": "Each source has its own place: see Where new arrivals go"},
    "updates": {"off": "Never asks GitHub; you update by hand",
                "tell": "Asks at start and tells you when one is out",
                "auto": "Small updates install with one click · big ones from the site"},
}

# --- Library's picture: your folders --------------------------------------------------------------------------------- #
FOLDERS_NAME = "Your library's folders"
FOLDERS_LOOKING = "Looking at your folders…"
FOLDERS_NONE = "No folder yet: add the one your shows or books are in."
FOLDERS_MORE = "+ {n} more"
FOLDERS_MORE_TIP = "Opens all your folders"

# --- Journey page's picture: one word as your page shows it ------------------------------------------------------- #
WORD_NAME = "How a word looks on your journey page"
WORD_TIP = "A sample word: it changes as you choose"
SAMPLE = {
    # r7's word and line, from tests/Test Resources/ja/airing/夜明けの旅団 第01話.srt: 支度 is heiban (0)
    "ja": {"word": "支度", "reading": "したく", "en": "preparations", "yours": "用意。準備。",
           "sentence": "急いで支度をしてくれ。", "source": "夜明けの旅団 · 第01話"},
    # a line of tests/Test Resources/zh/night_market.srt (cue 4)
    "zh": {"word": "牛肉面", "reading": "niúròumiàn", "en": "beef noodles", "yours": "用牛肉做的面条。",
           "sentence": "我们先点一碗牛肉面，", "source": "night_market · 4"},
}
