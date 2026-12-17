"""S12 (the Settings revamp): the words guard over every Settings string a learner reads — a row's tooltip in 12 words
at most, its ? one line, no code names, no *Adjust*, US spelling (*Practicing*), friendly chapter names (DESIGN-LANGUAGE
§ 1: a glyph and few words). Qt-free: it reads the catalog's rows (the chapters' own words laid over the strings
table, `_chapter_words`) and every string in the Settings strings modules.

What would make it fail: a new row whose tooltip is a paragraph; a help with a line break; a key name
(`connect_backlog_cap`) or a backtick in a learner's words; *Adjust …*; *Practising*; a chapter named by its folder."""
import re
from collections.abc import Mapping

import pytest

from app.qt import settings_catalog as catalog
from app.qt import settings_strings as S

# The Settings strings modules: every string in them is a learner's (search words too: a learner types them)
MODULES = ("settings_strings", "settings_words_strings", "settings_sentences_strings", "settings_ch_cards_strings",
           "settings_ch_flags_strings", "settings_ch_shelf_strings", "settings_tools_strings")
MOST_TIP_WORDS = 12
# Tooltips still over 12 words at S12: each is the row's whole explanation today, and its shorter words are a words
# call (Sonic's): listed for the lead, never added to. A row's tip shortened leaves this list (the test says so).
LONG_TIPS = frozenset({
    "level", "target_coverage", "zh_script", "paren_readings", "names_katakana", "names_kanji", "names_work_terms",
    "names_zh_terms", "max_chars", "card_sound_add", "junban_write_frequency", "connect_enabled",
    "connect_prestudied_only", "connect_backlog_cap", "connect_spot_every_episode", "connect_remake",
    "unmined_words", "known_score", "sentence_dictionary", "put_back"})
# A help on two lines on purpose: Anki Miner's credit line (its maker's own words, kept as written)
TWO_LINES = frozenset({"anki_miner"})
CODE_NAME = re.compile(r"`|\b[a-z]+(?:_[a-z0-9]+)+\b")       # a backtick, or a snake_case key (`junban_order_all`)
INTERNAL = ("HighPriority", "LowPriority", "GoalContent")       # the folders' names: the tiers are NOW / Soon / 6+ Months


def _words(text):
    return len(str(text or "").split())


def _strings(value):
    """Every string inside `value` (a string, or a table of them, nested)."""
    if isinstance(value, str):
        yield value
    elif isinstance(value, Mapping):
        for v in value.values():
            yield from _strings(v)
    elif isinstance(value, (tuple, list, set, frozenset)):
        if isinstance(value, tuple) and len(value) == 4 and all(isinstance(v, str) for v in value):
            value = value[:3]           # a row's words: its search words are typed, never read (*practise* finds Piyo)
        for v in value:
            yield from _strings(v)


def _module_strings():
    import importlib
    for name in MODULES:
        module = importlib.import_module(f"app.qt.{name}")
        for attr, value in vars(module).items():
            if attr.startswith("_") and attr != "_SIZES" or callable(value) or isinstance(value, type(re)):
                continue
            for text in _strings(value):
                yield f"{name}.{attr}", text


def _shown(row):
    """A row's words as a learner reads them: its name, its ? and its tooltip."""
    return (row.label or "", row.help or "", row.tip or "")


def test_every_rows_tooltip_is_twelve_words_at_most():
    over = {row.id: _words(row.tip) for row in catalog.ROWS if _words(row.tip) > MOST_TIP_WORDS}
    assert set(over) <= LONG_TIPS, {k: v for k, v in over.items() if k not in LONG_TIPS}
    # (the list only shrinks: a row shortened, or gone, leaves it)
    assert LONG_TIPS <= set(over), sorted(LONG_TIPS - set(over))


def test_every_rows_question_mark_and_tooltip_is_one_line():
    broken = [row.id for row in catalog.ROWS if row.id not in TWO_LINES
              and any("\n" in text for text in (row.help or "", row.tip or ""))]
    assert broken == []


def test_no_key_name_or_backtick_in_a_learners_words():
    found = [(row.id, CODE_NAME.search(text).group()) for row in catalog.ROWS for text in _shown(row)
             if CODE_NAME.search(text)]
    for table in (S.SECTIONS, S.QUESTIONS, S.ROUTE_NAMES, S.HEADS):
        found += [(k, CODE_NAME.search(t).group()) for k, v in table.items() for t in _strings(v) if CODE_NAME.search(t)]
    assert found == []


@pytest.mark.parametrize("pattern, why", [
    (r"\badjust", "an *Adjust …* says nothing a row's own name doesn't (DESIGN-LANGUAGE § 1)"),
    (r"practis", "US spelling: *Practicing*, *practice* (Sonic 2026-12-16)"),
])
def test_no_settings_string_says(pattern, why):
    hits = [(where, text) for where, text in _module_strings() if re.search(pattern, text, re.IGNORECASE)]
    hits += [(row.id, t) for row in catalog.ROWS for t in _shown(row) if re.search(pattern, t, re.IGNORECASE)]
    assert hits == [], why


def test_the_chapters_have_friendly_names_and_a_question_each():
    """Each chapter: a name of three words at most, capitalised, never a folder's or a key's; a question that ends in
    *?*; its route's short name likewise."""
    for chapter in catalog.CHAPTERS:
        name = S.SECTIONS[chapter]
        assert name[:1].isupper() and _words(name) <= 3 and not CODE_NAME.search(name), name
        assert not any(word in name for word in INTERNAL), name
        if chapter in S.QUESTIONS:
            assert S.QUESTIONS[chapter].endswith("?"), chapter
    for chapter, name in S.ROUTE_NAMES.items():
        assert name[:1].isupper() and _words(name) <= 2, (chapter, name)


def test_the_guard_reads_the_chapters_own_words_too():
    """The guard would miss a chapter file's words if it read the strings table alone: the rows' words come from the
    catalog, where `_chapter_words` lays a chapter's table over it (Practicing's tiles, Flags' names)."""
    assert any(where.startswith("settings_ch_flags_strings.") for where, _t in _module_strings())
    assert catalog.ROW["loop_swap_flag"].label.startswith("⇄")
