"""*How often it comes up* (J-WORTH): ×N beside a word on the journey (this episode and the next two, the default), or
beside it *every X hours* of the library, with the orbit and the title's own stone — and the page's "worth" blob it reads.

What a wrong answer would cost a learner: a rare word sold as a common one, a figure for a word met once, an *every 34 h*
here that disagrees with the level's own in Settings, hours made up for a library whose lengths can't be read, a symbol
with nothing beside it, or a page (or its left list) that changes for someone who never chose this."""
import os

import pytest

from app import journey_render as jr
from app import static_html_generator as gen
from app import word_selection
from tests import journey_page_fixture as fx
from tests.journey_page_edge import Edge, find_edge
from tests.test_journey_render_shape import WORDS, _decode, _rows, _stats

LANGUAGES = ("ja", "zh")
needs_edge = pytest.mark.skipif(find_edge() is None, reason="no Edge here")


class _NoPitch:
    def of(self, word, reading="", pinyin=""):
        return None


class _Plan:
    """The counts the render reads: each file's path and its words' uses ([k, uses, …]), as `plan_engine.counts` gives."""

    def __init__(self, keys, files):
        self.keys = keys
        self.files = [[name] for name, _uses in files]
        self.per_file = [{"main": uses, "ph": (), "prog": (100, 50)} for _name, uses in files]


def _worth(out):
    return _decode(out.blobs["worth"]) if "worth" in out.blobs else None


# --- the render ----------------------------------------------------------------------------------------------------- #

@pytest.mark.parametrize("language", LANGUAGES)
def test_the_blob_holds_each_words_hours_in_the_words_own_order_and_none_for_a_word_met_once(language):
    rows = _rows(language, 2)
    for n, row in enumerate(rows):
        row["Occurrences (Global)"] = (1, 2, 3, 40, 900)[n % 5]
    out = jr.build(language, rows, _stats(2), pitch=_NoPitch(), hours=38.5)
    words = [w[0] for chunk in out.chunks for w in _decode(chunk)["w"]]
    uses = {}
    for row in rows:                                    # a word's first row is the page's (its first meeting)
        uses.setdefault(row["Word"], row["Occurrences (Global)"])
    hours = {1: 0, 2: 19, 3: 13, 40: 0.9667, 900: 0.05}     # 38.5 h over its uses, rounded as the level's: 58 min, 3 min
    assert _worth(out)["every"] == [hours[uses[w]] for w in words]
    assert {uses[w] for w in words} >= {1, 2}, "a word met once and one met twice are both on the page"
    assert "worth" in out.head["blobs"] and out.head["settings"]["worth"] == "ahead"


def test_the_learners_own_least_count_says_which_words_are_too_rare_for_a_figure():
    words = [(0, {"Occurrences": n}) for n in (1, 2, 4, 5)]
    assert jr.worth_table(words, 100, None, {})["every"] == [0, 50, 25, 20]
    assert jr.worth_table(words, 100, None, {"logic": {"selection": {"min_count": 5}}})["every"] == [0, 0, 0, 20]
    for bad in ({"logic": None}, {"logic": {"selection": {"min_count": "two"}}}, {"logic": {"selection": []}}):
        assert jr.worth_table(words, 100, None, bad)["every"] == [0, 50, 25, 20], bad
    # a list with an unreadable count: no figure, never a division by nothing
    assert jr.worth_table([(0, {"Occurrences": ""}), (0, {"Occurrences": "0"})], 100, None, {})["every"] == [0, 0]


def _level_says(level):
    """The level's *every …* in Settings (`settings_ch_words`' figure: the same words, the same rounding)."""
    from app.qt import settings_live
    from app.qt import settings_words_strings as W
    hours = level["hours_between"]
    return (W.LEVEL_EVERY_MIN.format(minutes=max(1, round(hours * 60))) if hours < 1 else
            W.LEVEL_EVERY_H.format(hours=settings_live._hours(hours)))


def _page_says(every):
    """`page.html`'s everyText, in Python: minutes under 1 (JavaScript rounds a half up), else the figure (7.0 is *7*)."""
    return f"every {max(1, int(every * 60 + 0.5))} min" if every < 1 else "every " + f"{every:,.1f}".removesuffix(".0") + " h"


@pytest.mark.parametrize("uses", [3, 23, 84, 100, 640, 4000, 50_000])
@pytest.mark.parametrize("timed", [700, 36.5, 97.5])
def test_every_x_hours_is_the_levels_own_figure_for_the_same_count(uses, timed):
    # one rule for one fact: a word used as often as a level's floor word reads the hours Settings' level says, to the
    # minute (38.5 h over 84 uses is 27.5 min: 28 in both), and 59.7 min is *60 min* in both, never *1 h*
    freqs = {"total_tokens": 4_000_000, "known_tokens": 0, "unknown": [("妥協|ダキョウ", uses)],
             "lengths": {"timed_seconds": timed * 3600, "untimed_spoken": 0, "chars": 36_000}}
    level = word_selection.preview(freqs, "native", {"native": uses / 4}, library_hours=word_selection.library_hours(freqs["lengths"]))
    every = jr.worth_table([(0, {"Occurrences": uses})], word_selection.library_hours(freqs["lengths"]), None, {})["every"][0]
    assert every > 0 and _page_says(every) == _level_says(level)      # (0 is the page's *no figure*)


def test_a_word_of_one_title_is_told_from_one_met_across_the_library():
    # 仕事 in both shows, 台座 many times in one: the count alone would call them alike; two episodes of a show are one title
    eps = [[n, "", "", show] for n, show in enumerate((0, 0, 1))]
    names = ["a/01.srt", "a/02.srt", "b/01.srt"]
    plan = _Plan([["仕事", "シゴト"], ["台座", "ダイザ"]], [(names[0], [0, 1, 1, 9]), (names[1], [1, 9]), (names[2], [0, 2])])
    kw = jr._plan_words(plan, {("仕事", "シゴト"): 0, ("台座", "ダイザ"): 1}, 3)       # the third word: not in the plan
    assert jr._one_title(plan, eps, names, kw, jr._plan_files(plan)) == [0, 1, 0]
    assert jr._one_title(None, eps, names, None, None) is None


@pytest.mark.parametrize("language", LANGUAGES)
def test_no_hours_no_blob_never_a_guess(language, monkeypatch):
    # a ▶ page of one title never has the library's hours; a store that can't be read gives none
    for hours in (None, 0, float("inf"), float("nan")):        # (a hand-edited episode length: "Infinity")
        assert "worth" not in jr.build(language, _rows(language, 1), _stats(1), pitch=_NoPitch(), hours=hours).blobs
    assert "worth" not in jr.build(language, [], _stats(1), pitch=_NoPitch(), hours=38.5).blobs
    from app import token_index

    def broken(*_a, **_k):
        raise OSError("locked")
    monkeypatch.setattr(token_index, "open_reader", broken)
    assert jr.library_hours_of(language, None, {}) is None
    monkeypatch.setattr(token_index, "open_reader", lambda *_a, **_k: None)
    assert jr.library_hours_of(language, None, {}) is None


@pytest.mark.parametrize("language", LANGUAGES)
def test_a_generates_render_hands_the_page_the_librarys_hours(tmp_path, monkeypatch, language):
    # the whole render, not `build` alone: without this hand-over every page would be one with no hours
    asked = []
    monkeypatch.setattr(jr, "library_hours_of", lambda lang, store, settings: asked.append((lang, settings)) or 38.5)
    monkeypatch.setattr(gen, "RESULTS_DIR", str(tmp_path))
    monkeypatch.setattr(gen, "PRIORITY_CSV", str(tmp_path / "none.csv"))
    rows, settings = _rows(language, 2), {"anki_backlog_on_generate": False}
    for row in rows:
        row["Occurrences (Global)"] = 2
    out = jr.render(language, rows=rows, priority=[], stats=_stats(2), settings=settings)
    assert set(_worth(out)["every"]) == {19} and asked == [(language, settings)]


def test_the_runs_open_store_is_read_and_left_open_and_a_book_counts_at_the_reading_speed():
    class Store:
        closed = False
        found = {"timed_seconds": 7200, "untimed_spoken": 0, "chars": 36_000, "missing": 0}

        def lengths(self):
            return self.found

        def close(self):
            self.closed = True
    store = Store()
    fast = {"logic": {"selection": {"chars_per_minute": 600}}}
    assert jr.library_hours_of("ja", store, {}) == pytest.approx(4.0)              # 2 h heard + 36,000 at 300 a minute
    assert jr.library_hours_of("ja", store, fast) == pytest.approx(3.0)
    store.found = {"timed_seconds": 0, "untimed_spoken": 0, "chars": 36_000, "missing": 0}     # books alone: reading hours
    assert jr.library_hours_of("zh", store, {}) == pytest.approx(2.0)
    assert not store.closed


def test_reading_speed_redraws_the_page_and_the_figures_choice_never_does():
    from tests.test_journey_cutover import _sig
    plain = _sig()
    assert _sig(logic={"selection": {"chars_per_minute": 600}}) != plain
    assert _sig(logic={"selection": {"chars_per_minute": 300}}) == plain
    assert _sig(journey_word_worth="hours") == plain
    # settings edited by hand: the page's other parts are still told apart
    assert _sig(logic={"selection": 5}, journey_meanings="yours_en") != _sig(logic={"selection": 5})


# --- the page ------------------------------------------------------------------------------------------------------- #

LOOK = """(async () => {
  const J = window.__J, p = J.page, nap = (ms) => new Promise((r) => setTimeout(r, ms));
  await nap(200);
  let E = 0; for (let i = 0; i < p.count(); i++) if (!p.ep(i).watched && p.ep(i).new >= 6) { E = i; break; }
  J.go(E, 0); await J.loadEp(E); J.drawWord();
  const wx = (box) => { const e = box.querySelector('[data-r="worth"]');
    return { text: e.textContent, tip: e.dataset.tip || "", svg: e.querySelectorAll("svg").length, shown: e.getClientRects().length > 0,
      ahead: box.querySelector(".ah").textContent, next: e.previousElementSibling.className }; };
  const seen = (k) => { J.go(E, k);
    return { ...wx(document.querySelector("#stage")), rail: document.querySelector(`.rw[data-k="${k}"] .x`).textContent, id: J.curWordId() }; };
  const all = () => [0, 1, 2, 3, 4, 5].map(seen), out = { first: all() };
  J.go(E, 0);
  // the switch alone: which nodes of the whole page change (the ⚙ sheet is shut), once the page's own idle work (its
  // meanings, its kanji, the next episode) is in: on a busy PC that lands late and would be read as the switch's
  const watch = async (value) => {
    await Promise.all([J.blob("meanings"), J.blob("kanji")]);
    const touched = [], mo = new MutationObserver((ms) => { for (const m of ms) touched.push((m.target.className || m.target.id) + (m.type === "childList" ? "" : ":" + m.attributeName)); });
    mo.observe(document.body, { subtree: true, childList: true, characterData: true, attributes: true });
    for (let still = 0, seen = 0, n = 0; still < 4 && n < 100; n++) { await nap(100); still = touched.length === seen ? still + 1 : 0; seen = touched.length; }
    touched.length = 0;
    J.setSetting("worth", value); await nap(120);
    mo.disconnect(); return [...new Set(touched)];
  };
  out.touched = await watch("hours"); out.said = document.getElementById("toast").textContent;
  out.help = J.SETTINGS.find((s) => s.k === "worth").help[2];
  out.hours = all();
  const by = {}; out.gems = by;
  for (let i = 0; i < p.count() && Object.keys(by).length < 3; i++) {
    const kind = p.ep(i).kind; if (by[kind] || p.ep(i).new < 6) continue;
    await J.loadEp(i); for (let k = 0; k < 6; k++) { J.go(i, k); const s = document.querySelector('#stage [data-r="worth"] polygon'); if (s) { by[kind] = s.getAttribute("fill"); break; } } }
  J.go(E, 0); J.toggleList(); await nap(80);
  out.list = [...document.querySelectorAll(".lc")].slice(0, 6).map(wx); J.toggleList(); await nap(40);
  J.go(E, 0); out.back = await watch("ahead"); out.ahead = all();
  return out;
})()"""


def _look(tmp_path, lang, worth, drop=False, scope=None):
    parts = fx.build(lang, 200, worth=worth)
    if drop:
        parts["head"]["blobs"].remove("worth")
    if scope:
        parts["head"]["scope"] = scope
    path = os.path.join(str(tmp_path), "journey.html")
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        f.write(fx.assemble(parts))
    with Edge(1280, 800, 1.0) as e:
        e.open("file:///" + path.replace("\\", "/"))
        return parts, e.evaluate(LOOK)


@needs_edge
@pytest.mark.parametrize("lang", LANGUAGES)
def test_the_hours_show_at_once_beside_x_n_on_the_word_and_its_list_card_and_never_in_the_left_list(tmp_path, lang):
    parts, got = _look(tmp_path, lang, "ahead")
    says = {0.3886: "every 23 min", 1.2: "every 1.2 h", 6.5: "every 6.5 h", 34: "every 34 h", 1155: "every 1,155 h", 0: ""}
    assert got["first"] == got["ahead"], "back to the page as it was"
    for x in got["ahead"]:
        assert x["ahead"].startswith("×") and x["rail"] == x["ahead"]
        assert not x["shown"] and not x["svg"] and not x["text"], "the default: ×N alone"
    assert {parts["worth"]["every"][x["id"]] for x in got["hours"]} == set(says), "every kind of figure was looked at"
    for before, x in zip(got["ahead"], got["hours"]):
        want = says[parts["worth"]["every"][x["id"]]]
        assert x["text"] == want and x["svg"] == (1 if want else 0) and x["shown"] == bool(want), "no figure, no symbol"
        assert (x["ahead"], x["rail"], x["next"]) == (before["ahead"], before["rail"], "ah"), "×N stays, the hours after it"
        assert ("Only in " in x["tip"]) == bool(want and parts["worth"]["one"][x["id"]])
        assert bool(x["tip"]) == bool(want)
    assert [x["text"] for x in got["list"]] == [x["text"] for x in got["hours"]]


@needs_edge
def test_the_switch_draws_the_words_line_alone_and_the_stone_is_the_titles_kind(tmp_path):
    _parts, got = _look(tmp_path, "ja", "ahead")
    assert got["touched"] == got["back"] == ["wrow"], "nothing but the word's own line is drawn again"
    assert got["said"] == "" and "too rarely" in got["help"]
    assert set(got["gems"].values()) <= {"var(--sapphire)", "var(--emerald)", "var(--ruby)"} and len(set(got["gems"].values())) > 1
    for kind, gem in got["gems"].items():
        assert gem == {"book": "var(--emerald)", "youtube": "var(--ruby)"}.get(kind, "var(--sapphire)"), kind


@needs_edge
def test_a_page_with_no_hours_keeps_x_n_and_says_when_they_come(tmp_path):
    _parts, got = _look(tmp_path, "ja", "hours", drop=True)
    assert all(x["ahead"].startswith("×") and not x["shown"] and not x["svg"] for v in ("first", "hours") for x in got[v])
    assert "next Generate" in got["said"] and got["help"] == got["said"], "never *too rarely*: no word has a figure here"


@needs_edge
def test_one_titles_page_says_the_hours_are_on_the_journey_never_that_a_generate_brings_them(tmp_path):
    study = {"kind": "study", "site": "youtube", "site_name": "YouTube", "in_library": True}
    _parts, got = _look(tmp_path, "ja", "ahead", drop=True, scope=study)
    assert not any(x["shown"] or x["svg"] for x in got["hours"])
    assert got["said"] == got["help"] == "This page is one title's: the hours are on your journey."
