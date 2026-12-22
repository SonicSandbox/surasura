"""*How often it comes up* (J-WORTH): the figure beside a word on the journey — ×N ahead (the default, the page as it
was), per million words, or once every N hours of the library's content — and the page's "worth" blob it is read from.

What a wrong answer would cost a learner: a rare word sold as a common one (or a common one passed over), a word of one
story's jargon that looks worth a card anywhere, an *every N h* here that disagrees with the level's own in Settings,
hours made up for a library whose lengths can't be read, or a page that changes for someone who never chose this."""
import os

import pytest

from app import journey_render as jr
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


def _counted(n, words=100_000):
    return [dict(s, **{"Total Words": words}) for s in _stats(n)]


def _worth(out):
    return _decode(out.blobs["worth"]) if "worth" in out.blobs else None


# --- the render ----------------------------------------------------------------------------------------------------- #

@pytest.mark.parametrize("language", LANGUAGES)
def test_the_blob_holds_each_words_uses_in_the_words_own_order_and_the_librarys_totals(language):
    rows = _rows(language, 2)
    for n, row in enumerate(rows):
        row["Occurrences (Global)"] = 40 * (n + 1)
    out = jr.build(language, rows, _counted(2), pitch=_NoPitch(), hours=38.5)
    worth = _worth(out)
    words = [w[0] for chunk in out.chunks for w in _decode(chunk)["w"]]
    want = {}
    for row in rows:                                    # a word's first row is the page's (its first meeting)
        want.setdefault(row["Word"], row["Occurrences (Global)"])
    assert worth["n"] == [want[w] for w in words]
    assert (worth["tokens"], worth["hours"]) == (200_000, 38.5)
    assert worth["bands"] == [150, 25, 10, 4]           # the level's floors (Common … Rare), its settings' own
    assert "worth" in out.head["blobs"] and out.head["settings"]["worth"] == "ahead"


def test_every_n_hours_is_the_levels_own_figure_for_the_same_count():
    # one rule for one fact: a word used as often as the level's floor word reads the hours Settings' level says
    freqs = {"total_tokens": 4_000_000, "known_tokens": 0, "unknown": [("妥協|ダキョウ", 100)],
             "lengths": {"timed_seconds": 700 * 3600, "untimed_spoken": 10, "chars": 540_000}}
    level = word_selection.band_previews(freqs)["occasional"]       # 25 per million of 4,000,000: 100 uses
    hours = word_selection.library_hours(freqs["lengths"])
    row = dict(_rows("ja", 1)[0], **{"Occurrences (Global)": 100})
    worth = _worth(jr.build("ja", [row], _counted(1, 4_000_000), pitch=_NoPitch(), hours=hours))
    assert worth["hours"] / worth["n"][0] == pytest.approx(level["hours_between"], rel=1e-3)


def test_a_word_of_one_title_is_told_from_one_met_across_the_library():
    # 仕事 in both shows, 台座 many times in one: the count alone would call them alike; two episodes of a show are one title
    eps = [[n, "", "", show] for n, show in enumerate((0, 0, 1))]
    names = ["a/01.srt", "a/02.srt", "b/01.srt"]
    plan = _Plan([["仕事", "シゴト"], ["台座", "ダイザ"]], [(names[0], [0, 1, 1, 9]), (names[1], [1, 9]), (names[2], [0, 2])])
    kw = jr._plan_words(plan, {("仕事", "シゴト"): 0, ("台座", "ダイザ"): 1}, 2)
    assert jr._titles_met(plan, eps, names, kw, jr._plan_files(plan)) == ([2, 1], 2)
    assert jr._titles_met(None, eps, names, None, None) == (None, 0)


@pytest.mark.parametrize("language", LANGUAGES)
def test_no_word_count_no_blob_and_unread_hours_are_none_never_a_guess(language, monkeypatch):
    # a ▶ page of one title (its stats say no word count) keeps ×N; a store that can't be read gives no hours
    assert "worth" not in jr.build(language, _rows(language, 1), _stats(1), pitch=_NoPitch()).blobs or \
        "Total Words" in _stats(1)[0]
    plain = [{k: v for k, v in s.items() if k != "Total Words"} for s in _stats(1)]
    assert "worth" not in jr.build(language, _rows(language, 1), plain, pitch=_NoPitch()).blobs
    assert "worth" not in jr.build(language, [], _counted(1), pitch=_NoPitch()).blobs
    assert _worth(jr.build(language, _rows(language, 1), _counted(1), pitch=_NoPitch()))["hours"] is None
    from app import token_index

    def broken(*_a, **_k):
        raise OSError("locked")
    monkeypatch.setattr(token_index, "open_reader", broken)
    assert jr.library_hours_of(language, None, {}) is None
    monkeypatch.setattr(token_index, "open_reader", lambda *_a, **_k: None)
    assert jr.library_hours_of(language, None, {}) is None


def test_the_runs_open_store_is_read_and_left_open_and_a_book_counts_at_the_reading_speed():
    class Store:
        closed = False

        def lengths(self):
            return {"timed_seconds": 7200, "untimed_spoken": 0, "chars": 36_000, "missing": 0}

        def close(self):
            self.closed = True
    store = Store()
    assert jr.library_hours_of("ja", store, {}) == pytest.approx(4.0)              # 2 h heard + 36,000 at 300 a minute
    assert jr.library_hours_of("ja", store, {"logic": {"selection": {"chars_per_minute": 600}}}) == pytest.approx(3.0)
    assert not store.closed


def test_reading_speed_redraws_the_page_and_the_figures_choice_never_does():
    from tests.test_journey_cutover import _sig
    plain = _sig()
    assert _sig(logic={"selection": {"chars_per_minute": 600}}) != plain
    assert _sig(logic={"selection": {"chars_per_minute": 300}}) == plain
    assert _sig(journey_word_worth="hours") == plain


# --- the page ------------------------------------------------------------------------------------------------------- #

LOOK = """(async () => {
  const J = window.__J, p = J.page, nap = (ms) => new Promise((r) => setTimeout(r, ms));
  await nap(200);
  let E = 0; for (let i = 0; i < p.count(); i++) if (!p.ep(i).watched && p.ep(i).new >= 6) { E = i; break; }
  J.go(E, 0); await J.loadEp(E); J.drawWord();
  const seen = (k) => { J.go(E, k); const e = document.querySelector('#stage [data-r="worth"]');
    return { text: e.textContent, tip: e.dataset.tip, on: e.querySelectorAll(".wb i.on").length, one: !!e.querySelector(".one"),
      rail: document.querySelector(`.rw[data-k="${k}"] .x`).textContent, id: J.curWordId() }; };
  const all = () => [0, 1, 2, 3, 4, 5].map(seen), out = { first: all() };
  for (const v of ["hours", "ppm", "ahead"]) { J.setSetting("worth", v); await nap(80); out[v] = all(); }
  J.setSetting("worth", "hours"); J.toggleList(); await nap(80);
  out.list = [...document.querySelectorAll('.lc [data-r="worth"]')].slice(0, 6).map((e) => e.textContent);
  return out;
})()"""


def _look(tmp_path, lang, worth, drop=False):
    parts = fx.build(lang, 200, worth=worth)
    if drop:
        parts["head"]["blobs"].remove("worth")
    path = os.path.join(str(tmp_path), "journey.html")
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        f.write(fx.assemble(parts))
    with Edge(1280, 800, 1.0) as e:
        e.open("file:///" + path.replace("\\", "/"))
        return parts, e.evaluate(LOOK)


@needs_edge
@pytest.mark.parametrize("lang", LANGUAGES)
def test_each_choice_shows_at_once_on_the_word_its_rail_row_and_its_list_card(tmp_path, lang):
    parts, got = _look(tmp_path, lang, "ahead")
    uses = {2000: ("every 25 min", "493 per million", 5), 640: ("every 1 h", "158 per million", 5),
            120: ("every 6.5 h", "30 per million", 4), 23: ("every 34 h", "5.7 per million", 2),
            5: ("every 160 h", "1.2 per million", 1), 1: ("every 780 h", "under 1 per million", 1)}
    assert got["first"] == got["ahead"] and all(x["text"].startswith("×") and x["rail"] == x["text"] and not x["on"]
                                                for x in got["ahead"]), "the default: the page as it was, and back to it"
    for k in range(6):
        hours, ppm = got["hours"][k], got["ppm"][k]
        n, titles = parts["worth"]["n"][hours["id"]], parts["worth"]["t"][hours["id"]]
        every, million, bars = uses[n]
        assert hours["text"].replace("one title", "") == every and ppm["text"].replace("one title", "") == million
        assert "every " + hours["rail"] == every and ppm["rail"] == million.split(" per")[0].replace("under ", "<")
        assert hours["on"] == ppm["on"] == bars
        assert hours["one"] == (titles == 1) == ("Only in " in hours["tip"])
        assert million in hours["tip"] and got["ahead"][k]["text"] in hours["tip"], "today's ×N stays in the hover"
    assert got["list"] == [x["text"] for x in got["hours"]]


@needs_edge
def test_a_page_from_before_the_figures_keeps_x_n_whatever_is_chosen(tmp_path):
    _parts, got = _look(tmp_path, "ja", "hours", drop=True)
    assert all(x["text"].startswith("×") for v in ("first", "hours", "ppm") for x in got[v])
