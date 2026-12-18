"""The 文 reading mark and its filter state on the journey page, and the analyzer's verdict reaching the page (its
word's marks).

There is no JS engine in this suite, so the page is a string contract: the tests assert the literal identifiers
survive, which is what stops a rename from silently removing a feature from the shipped page.

The old page's badge (`templates/web_app.html`, the YouTube preview's page; Zen's copy retired with J-RETIRE) retired
with that page (WEBAPP-RETIRE, 3.0.29).
"""

import os

import pytest


@pytest.fixture
def page(project_root):
    with open(os.path.join(project_root, "templates", "journey", "page.html"), encoding="utf-8") as f:
        return f.read()


# --- the mark -------------------------------------------------------------------------------- #

def test_the_mark_is_its_own_term_beside_the_others(page):
    """✦ and ⚖ never meet; a reading word can also be high-leverage, so 文 is its own term after them — if it became a
    branch of theirs, every reading word would silently lose its ✦."""
    fn = page[page.index("function marksHtml(m) {"):]
    fn = fn[:fn.index("\n}")]
    assert '(m & 4 ? `<span class="mk r" data-tip="文 A reading word: more in books than in speech">文</span>` : "")' in fn
    assert fn.index("m & 1 ?") < fn.index("m & 2 ?") < fn.index("m & 4 ?")
    assert fn.count(") +\n") == 2, "three terms added, never nested"


def test_both_themes_give_the_mark_a_readable_colour(page):
    """Pale purple on the night page; the light page darkens it (pale purple vanishes on near-white)."""
    assert ".mk.r { color:var(--m-r); }" in page
    assert "--m-r:#d0a5ff;" in page and "--m-r:#7c4dff;" in page


def test_reading_is_a_filter_option_and_the_filter_key_reaches_it(page):
    """`文 only` is the filter's last state, and the filter key cycles every state (a state missing from the cycle would
    be menu-only)."""
    assert 'const FILTERS = [["All words", 0], ["✦ only", 1], ["⚖ only", 2], ["文 only", 4]];' in page
    assert 'setFilter((S.filter + 1) % FILTERS.length)' in page
    assert "if (bit) { const w = wordNow(id); if (!w) return null; if (!(w[6] & bit)) continue; }" in page, \
        "the filter keeps only the words whose marks carry its bit"


# --- end to end ------------------------------------------------------------------------------- #

def test_modality_column_survives_into_the_journey_page():
    """The analyzer's verdict reaches the journey page: a reading word's record carries the reading mark (bit 4 of
    its marks, `journey_render.marks_of`), an everyday word's does not (the old page's payload before J-RETIRE)."""
    import gzip
    import json
    from app import journey_render as jr
    rows = [  # 覗き込む is a genuine reading word; 会社 is everyday speech.
        {"Sequence": 1, "Source File": "book.txt", "Word": "覗き込む", "Reading": "ノゾキコム", "Modality": "reading",
         "Occurrences (Global)": 12.0, "Occurrences (File)": 12.0, "Count (High)": 12.0, "Count (Low)": 0.0,
         "Context 1": "窓を覗き込む。", "Src 1": "HighPriority/book.txt"},
        {"Sequence": 1, "Source File": "book.txt", "Word": "会社", "Reading": "カイシャ", "Modality": "",
         "Occurrences (Global)": 9.0, "Occurrences (File)": 9.0, "Count (High)": 9.0, "Count (Low)": 0.0,
         "Context 1": "会社に行く。", "Src 1": "HighPriority/book.txt"},
    ]
    out = jr.build("ja", rows, [{"File": "book.txt", "Total Words": 20, "Known Count": 10, "Coverage (%)": 50.0}],
                   stamp=1)
    marks = {w[0]: w[6] for blob in out.chunks for w in json.loads(gzip.decompress(blob).decode("utf-8"))["w"]}
    assert marks["覗き込む"] & 4 and not marks["会社"] & 4
