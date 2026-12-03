"""Ready to watch on the journey's stone (READY-WATCH, 3.0.23): an episode is ready only when every word in it that
isn't known — wherever it was first met — is known, ignored or on a card. The page's *N new* counts each word once, at
its first episode, so an episode can show 0 new while it still holds an earlier episode's word not done: such an
episode never gets the mark. A watched episode drops it; pre-studied and ready both show. The render reads the plan's
per-file counts (each file's uses of every listed row, the words not known or ignored at its run) and the page words'
card bit — its flag's 8 (`journey_render._ready`).
"""
import gzip
import json

import pytest

from app import journey_render as jr
from app.plan_engine import Counts

# Real words (the samples' own: placed_episode.srt, night_market.srt) and a line each from those samples
WORDS = {"ja": ["冒険", "文化祭", "準備", "授業"], "zh": ["夜市", "频道", "排队", "牛肉面"]}
LINE = {"ja": "文化祭の準備で大砲を作った", "zh": "我们去夜市排队吃牛肉面"}
READING = {"ja": {"冒険": "ボウケン", "文化祭": "ブンカサイ", "準備": "ジュンビ", "授業": "ジュギョウ"}, "zh": {}}
PATHS = ["Show/ep01.srt", "Show/ep02.srt", "Show/ep03.srt"]


class _NoPitch:
    def of(self, word, reading="", pinyin=""):
        return None


def _setup(language):
    """Three episodes. Each word once, at its first episode: ep01 meets w0 and w1, ep02 meets w2, ep03 meets w3. The
    plan's per-file counts: ep02 also holds w0 (first met in ep01); ep03 holds only its own w3."""
    w = WORDS[language]
    first = [[w[0], w[1]], [w[2]], [w[3]]]
    rows = []
    for e, words in enumerate(first):
        for word in words:
            rows.append({"Source File": PATHS[e].split("/")[1], "Source Path": PATHS[e], "Word": word, "Orth": word,
                         "Forms": word, "Reading": READING[language].get(word, ""), "Kana": "",
                         "Occurrences (Global)": 4.0, "Occurrences (File)": 2.0, "Count (High)": 1.0,
                         "Count (Low)": 0.0, "Modality": "", "Context 1": LINE[language], "Src 1": PATHS[e]})
    keys = [[word, READING[language].get(word, "")] for word in w]
    lines = [[0, 2, 1, 1], [2, 3, 0, 2], [3, 1]]          # [key, uses, …]: ep02's 0 is w0, met first in ep01
    plan = Counts({}, [[p] for p in PATHS], keys, [{"main": m, "ph": (), "prog": (100, 90)} for m in lines])
    return rows, plan, w


def _facts(watched=(), pre=None, missing=()):
    items = {n + 1: {"id": n + 1, "rel_path": p, "tier": "now", "work_id": 1, "parent_folder": "Show",
                     "watched": 1 if n in watched else 0, "availability": "missing" if n in missing else "present",
                     "ord": n + 1, "source_type": "subtitle"} for n, p in enumerate(PATHS)}
    works = {1: {"id": 1, "title": "星屑ステーション", "media_type": "anime"}}
    return jr.StoreFacts(items, works, [1, 2, 3], {}, pre or {}, {}, "e1")


def _ready(out):
    return [bool(e[10] & 8) for e in out.head["eps"]]


@pytest.mark.parametrize("language", ["ja", "zh"])
def test_an_episode_whose_own_words_are_on_cards_but_holds_an_earlier_episodes_word_not_done_is_not_ready(language):
    rows, plan, w = _setup(language)
    # ep02's own word (w2) and ep03's (w3) are on cards; w0 (ep01's, also in ep02) is not
    out = jr.build(language, rows, facts=_facts(), backlog={w[2], w[3]}, plan=plan, pitch=_NoPitch())
    eps = out.head["eps"]
    assert [e[7] for e in eps] == [2, 1, 1]                 # each word once, at its first episode
    # ep02 shows its own new word done, yet still holds w0: never ready (today's look); ep03 holds only w3: ready
    assert _ready(out) == [False, False, True]
    assert [e[10] & 7 for e in eps] == [0, 0, 0]            # the other bits as before


@pytest.mark.parametrize("language", ["ja", "zh"])
def test_every_word_in_it_on_a_card_wherever_first_met_is_ready(language):
    rows, plan, w = _setup(language)
    out = jr.build(language, rows, facts=_facts(), backlog={w[0], w[2], w[3]}, plan=plan, pitch=_NoPitch())
    # ep02 now holds only words on cards (w2 its own, w0 ep01's); ep01 still has w1 to do
    assert _ready(out) == [False, True, True]


@pytest.mark.parametrize("language", ["ja", "zh"])
def test_a_watched_episode_and_a_missing_file_never_carry_the_mark(language):
    rows, plan, w = _setup(language)
    out = jr.build(language, rows, facts=_facts(watched={2}, missing={1}), backlog=set(w), plan=plan, pitch=_NoPitch())
    eps = out.head["eps"]
    assert _ready(out) == [True, False, False]
    assert eps[2][10] & 1 and eps[1][10] & 2                # watched; missing


@pytest.mark.parametrize("language", ["ja", "zh"])
def test_pre_studied_and_ready_both_show(language):
    rows, plan, w = _setup(language)
    out = jr.build(language, rows, facts=_facts(pre={3: ("2026-12-02T09:00:00", "press")}), backlog={w[3]}, plan=plan,
                   pitch=_NoPitch())
    ep = out.head["eps"][2]
    assert ep[10] & 8 and ep[11] == ["2026-12-02", "press"]


@pytest.mark.parametrize("language", ["ja", "zh"])
def test_with_no_plan_or_no_cards_nothing_is_ready_and_the_anki_bit_is_as_before(language):
    rows, plan, w = _setup(language)
    # no plan: the counts aren't known, so no episode is called ready (today's look)
    assert _ready(jr.build(language, rows, facts=_facts(), backlog=set(w), pitch=_NoPitch())) == [False] * 3
    # no backlog: no word on a card, none ready; an empty library: no episodes at all
    assert _ready(jr.build(language, rows, facts=_facts(), plan=plan, pitch=_NoPitch())) == [False] * 3
    assert jr.build(language, [], plan=plan, pitch=_NoPitch()).head["eps"] == []
    # the words' Anki bit (8 in each word's marks) still says which words are on a card
    out = jr.build(language, rows, facts=_facts(), backlog={w[2]}, plan=plan, pitch=_NoPitch())
    words = [x for blob in out.chunks for x in json.loads(gzip.decompress(blob))["w"]]
    assert [bool(x[6] & 8) for x in words] == [False, False, True, False]
