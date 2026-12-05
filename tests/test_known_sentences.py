"""*Known sentences* (COMPREHENSION-1, Sonic 2026-12-04): beside *Known words* (known tokens ÷ counted tokens), the share of
a file's sentences holding at least one counted word and no word left to learn — counted by the Generate's own walk (no
new pass over the text), carried by the plan line's "ks" and the counts table, summed per row as known / counted are,
and painted instead of the words' % while Settings' `known_score` says so. The byte-for-byte check against New
arrivals' `record` is `test_arrivals_record.py` (its "ks"); this file holds the rest.
"""
import json
import os

import pytest

from app import analyzer, plan_engine, token_index
from app.services import view_rows as vr
from tests import plan_file_cases as cases
from tests.test_plan_file import load_plan
from tests.test_view_rows import WORKS, eps, items_of, work


# --- the walk's count: sentences holding a counted word (WalkFile.lines) ------------------------------------------ #
_KNOWN = {("今日", "キョウ"), ("は", "ハ"), ("いい", "イイ"), ("天気", "テンキ"), ("だ", "ダ")}


def _classify(token):
    """A run's classes for these tokens: punctuation and ♪ skipped (no target characters), the known set known, every
    other word unknown — as `analyzer.main`'s `_class_of` gives them."""
    key = (token[0], token[1])
    if not analyzer.has_target_language(token[2], "ja"):
        return token_index.W_SKIP, key
    return (token_index.W_KNOWN if key in _KNOWN else token_index.W_UNKNOWN), key


def _t(lemma, reading, surface=None):
    return (lemma, reading, surface or lemma, surface or lemma)


SENTENCES = [
    ("今日はいい天気だ。", [_t("今日", "キョウ"), _t("は", "ハ"), _t("いい", "イイ"), _t("天気", "テンキ"), _t("だ", "ダ"),
                        _t("。", "", "。")]),
    ("♪～", [_t("♪", "", "♪"), _t("～", "", "～")]),                       # a song mark alone: no word, no sentence
    ("明日は雨が降るらしい。", [_t("明日", "アシタ"), _t("は", "ハ"), _t("雨", "アメ"), _t("が", "ガ"), _t("降る", "フル"),
                          _t("らしい", "ラシイ"), _t("。", "", "。")]),
    ("……", [_t("……", "", "……")]),                                    # an ellipsis line alone: none either
]


def test_lines_counts_only_sentences_holding_a_counted_word():
    """A sentence of only symbols (a song mark, an ellipsis line) holds no word to know: it is no sentence of the score
    — the article's rule, and the coverage's (a token with no target characters never counts)."""
    walk = token_index.Walk(None, _classify)
    walked = walk.read(SENTENCES)
    assert walked.lines() == 2
    assert walk.read([]).lines() == 0                            # an empty file: no sentence at all, never an error
    assert walk.read([SENTENCES[1], SENTENCES[3]]).lines() == 0
    # a sentence with no token at all (an empty cue line) before, between and after: never counted, never shifting the
    # count onto its neighbour
    empty = ("", [])
    assert walk.read([empty, SENTENCES[0], empty, empty, SENTENCES[1], SENTENCES[2], empty]).lines() == 2
    assert walk.read([empty, SENTENCES[1], empty]).lines() == 0


# --- the plan line's and the counts table's "ks" ------------------------------------------------------------------- #
def test_the_reports_column_is_the_clear_sentences_over_the_sentences():
    # file_statistics' Known Sentences (%): two places as Coverage (%); a file with no counted sentence is 0, not an error
    assert analyzer.known_sentences_pct((8, 6, 1)) == 75.0
    assert analyzer.known_sentences_pct([3, 1, 2]) == 33.33
    assert analyzer.known_sentences_pct((0, 0, 0)) == 0 and analyzer.known_sentences_pct(None) == 0


def test_ks_valid_holds_the_clear_and_the_one_away_inside_the_sentences():
    assert plan_engine.ks_valid(None) and plan_engine.ks_valid([10, 6, 3]) and plan_engine.ks_valid([0, 0, 0])
    # (a fourth number is a damaged line too: the counts table keeps exactly three a file)
    for bad in ([10, 8, 3], [3, -1, 0], [2, 1], [10, 6, 3, 0], [2.0, 1, 0], "1,0,0", [5, 1, True + 4.5]):
        assert not plan_engine.ks_valid(bad), bad


def test_the_counts_table_keeps_each_files_known_sentences_and_says_none_for_a_file_without(tmp_path):
    """Format 3: three numbers a file beside total and baseline; a file whose line had none reads None (never zeros
    shown as 0 %), and a table of another format reads as no table (the journey reads the plan)."""
    table = plan_engine.CountsTable()
    table.start([["天気", "テンキ", 0, 0, 3]], [0], ["HighPriority/星降る街 - 01.srt", "HighPriority/星降る街 - 02.srt"])
    table.add([0, 2], [], [40, 31], [12, 7, 3])
    table.add([], [], [9, 9], None)
    assert table.write(str(tmp_path), "sig-1")
    got = plan_engine.read_counts(os.path.join(tmp_path, plan_engine.COUNTS_FILE), "sig-1")
    assert got.per_file.ks(0) == (12, 7, 3) and got.per_file.ks(1) is None
    assert got.per_file[0]["ks"] == (12, 7, 3) and got.per_file.prog(0) == (40, 31)
    path = os.path.join(tmp_path, plan_engine.COUNTS_FILE)
    with open(path, "rb") as f:
        head, body = f.readline(), f.read()
    old = json.loads(head)
    old["counts"] = 2                                             # an older Surasura's table: not this format
    with open(path, "wb") as f:
        f.write(json.dumps(old).encode() + b"\n" + body)
    assert plan_engine.read_counts(path, "sig-1") is None
    # a damaged file's figures (its clear and one word away past its sentences) are no table either, as a damaged
    # plan line is (ks_valid): never a % over 100 painted
    bad = plan_engine.CountsTable()
    bad.start([["天気", "テンキ", 0, 0, 3]], [0], ["HighPriority/星降る街 - 01.srt"])
    bad.add([0, 2], [], [40, 31], [12, 9, 4])
    assert bad.write(str(tmp_path), "sig-2")
    assert plan_engine.read_counts(path, "sig-2") is None


# --- the window: the sums, the bands, the shown score and its hover ------------------------------------------------ #
def test_a_row_sums_its_episodes_sentences_and_paints_the_score_the_setting_picks():
    WORKS.clear()
    work(1, "星降る街の小さな工房")
    items = items_of([("now", 1, 10, eps("星降る街の小さな工房", 1, 3), {})])
    numbers = {1: (90, 100, 4, (20, 15, 4)), 2: (45, 50, 2, (10, 5, 3)), 3: (10, 10, None)}    # 3: an older figure
    view = vr.build(items, WORKS, {"mine_line": 20}, numbers=numbers)
    row = view.rows[0]
    assert row.ks == (30, 20, 7)                                  # the third has no sentences counted: left out
    assert [e.ks for e in row.episodes] == [(20, 15, 4), (10, 5, 3), None]
    assert vr.shown(row, "words") == (row.pct, vr.pct_tone(row.pct))
    pct, tone = vr.shown(row, "sentences")
    assert round(pct) == 67 and tone == "plain"                   # 60 ≤ 67 < 80
    assert vr.shown(row.episodes[0], "sentences") == (75.0, "plain")
    assert vr.shown(row.episodes[2], "sentences") == (None, "plain")   # never the words' % under the other name
    assert "% of sentences known" in row.accessible               # spoken: both, whatever paints


def test_the_sentence_bands_are_their_own_constant():
    ok, warn = vr.SENTENCE_BANDS
    assert (ok, warn) == (80, 60)
    assert vr.pct_tone(80, vr.SENTENCE_BANDS) == "ok" and vr.pct_tone(79.4, vr.SENTENCE_BANDS) == "plain"
    assert vr.pct_tone(59.4, vr.SENTENCE_BANDS) == "warn"
    assert vr.pct_tone(80) == "warn"                              # the words' bands are unchanged (97 / 93)


def test_the_hover_says_the_score_shown_first_then_the_other_and_one_word_away():
    ep = vr.Episode(id=1, label="Ep 1", number=1, title="t", watched=False, cards=0, mining=False, missing=False,
                    removed=False, in_top=False, pct=94.2, n_new=3, status=None, mark=None,
                    rel_path="HighPriority/雲の上の郵便屋さん 01.srt", play_tip=None, can_play=False, ks=(100, 61, 22))
    assert vr.score_tip(ep, "words") == "94% of its words known · 61% of its sentences known · 22 one word away"
    assert vr.score_tip(ep, "sentences") == "61% of its sentences known · 22 one word away · 94% of its words known"
    assert vr.score_tip(ep._replace(ks=None), "sentences") == "94% of its words known"
    assert vr.score_tip(ep._replace(pct=None), "words") is None


def test_the_first_screens_cache_keeps_the_sentence_figures():
    """The cached first screen paints the setting's score before the store is read: its rows keep "ks" through JSON."""
    WORKS.clear()
    work(1, "雲の上の郵便屋さん")
    items = items_of([("now", 1, 10, eps("雲の上の郵便屋さん", 1, 2), {})])
    view = vr.build(items, WORKS, {}, numbers={1: (8, 10, 1, (4, 3, 1)), 2: (5, 10, 2, (6, 2, 2))})
    back = vr.from_cache(json.loads(json.dumps(vr.to_cache(view))))
    assert back.rows[0].ks == (10, 5, 3) and back.rows[0].episodes[0].ks == (4, 3, 1)


def test_the_settings_row_says_sonics_words():
    # Sonic's ruling (12-04 ~20:1x): the row's name, its two choices and its ? as he worded them
    from app.qt import settings_strings
    row = settings_strings.ROWS["known_score"]
    assert row[0] == "Each episode's score"
    assert row[1] == ("Known words: the share of its words you know. Known sentences: the share of its sentences where "
                      "you know every word, a more accurate test of comprehension")


# --- New arrivals / Finished's line -------------------------------------------------------------------------------- #
def test_the_what_if_line_shows_sentences_only_when_every_answer_counted_them():
    from app.qt.finished import what_if_numbers
    answers = [{"known": 90, "counted": 100, "ks": [20, 10, 4], "words": [], "n_new_top": 2},
               {"known": 40, "counted": 50, "ks": [10, 8, 1], "words": [], "n_new_top": 1}]
    got = what_if_numbers(answers, "sentences")
    assert (got["pct"], got["score"]) == (60, "sentences")
    assert what_if_numbers(answers)["pct"] == 87 and what_if_numbers(answers)["score"] == "words"
    answers[1]["ks"] = None                                       # one file an older engine read: the words, said so
    assert what_if_numbers(answers, "sentences")["score"] == "words"


# --- the journey ------------------------------------------------------------------------------------------------- #
def test_the_journey_head_carries_the_setting_and_each_episode_its_sentences():
    from app import journey_render
    assert journey_render.page_settings({"known_score": "sentences"})["known_score"] == "sentences"
    assert journey_render.page_settings({"known_score": "lines"})["known_score"] == "words"     # a hand edit: words
    plan = plan_engine.Plan({}, [["HighPriority/a.srt"], ["HighPriority/b.srt"]], [], [], [],
                            [{"ks": [8, 6, 1]}, {"ks": None}])
    got = journey_render._plan_ks(plan, {"HighPriority/a.srt": 0, "HighPriority/b.srt": 1})
    assert got == {"HighPriority/a.srt": [75.0, 1]}


def test_the_door_answers_the_setting_so_an_open_page_repaints():
    from app.services import journey_settings
    app = type("App", (), {"services": type("S", (), {"settings": type("Set", (), {
        "get": staticmethod(lambda: {"known_score": "sentences"})})()})()})()
    assert journey_settings.door_state("ja", None, app)["known_score"] == "sentences"


# --- a real Generate, Japanese and Chinese ------------------------------------------------------------------------- #
@pytest.mark.parametrize("case", ["rp2-ja", "rp2-zh"])
def test_a_generate_counts_each_files_known_sentences_in_its_plan_and_its_statistics(tmp_path, case):
    """The real libraries (subtitles and books, ja + zh): every counted file's "ks" is whole and within its sentences,
    the statistics' Known Sentences (%) is its clear ÷ sentences, the scores differ from the words' somewhere (a
    stricter test), and the counts table carries the same figures."""
    root = str(tmp_path / "root")
    cases.build(root, case)
    cases.generate(root, case)
    results = os.path.join(root, "results")
    plan = load_plan(os.path.join(results, analyzer.PLAN_FILE))
    ks = [line["ks"] for line in plan["per_file"]]
    assert ks and all(plan_engine.ks_valid(k) and k is not None for k in ks)
    assert any(0 < k[1] < k[0] for k in ks) and any(k[2] > 0 for k in ks)
    with open(os.path.join(results, "file_statistics.json"), encoding="utf-8") as f:
        stats = {s["Path"]: s for s in json.load(f)}
    for entry, k in zip(plan["files"], ks):
        # (worked out here from the plan line, never by the function that wrote it)
        assert stats[entry[0]]["Known Sentences (%)"] == (round(100.0 * k[1] / k[0], 2) if k[0] else 0)
    assert any(s["Known Sentences (%)"] < s["Coverage (%)"] for s in stats.values())
    table = plan_engine.read_counts(os.path.join(results, plan_engine.COUNTS_FILE), plan["header"]["run_signature"])
    assert [table.per_file.ks(f) for f in range(len(ks))] == [tuple(k) for k in ks]
