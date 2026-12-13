"""Piyo's passage round (2026-12-13, the learner's wish): a bonus reading from something they have already watched or
read — never content still ahead of them — picked as the run of 8-15 sentences with the most known words (at least
90 %), then questions on it. It comes after the day's story with their new words, never in its place.

**Why it matters:** a passage full of unknown words is no comprehension exercise, and one from an episode not yet seen
spoils it; the day's new words are the learner's first reading.
"""
import random

import pytest

from app import practice_passage as pp
from app.cli import mcp_server
from tests.test_library_store_support import LANGUAGES, migrated
from tests.test_mcp_piyo_fluent import _said
from tests.test_mcp_server import _data, _run, _set_up, _state, _write_list

pytest.importorskip("mcp")

KNOWN = ({("食べる", "タベル"), ("猫", "ネコ"), ("家", "イエ")}, {"行く", "今日"}, {"です"})


def _lang(text):
    return any("぀" <= c <= "鿿" for c in text)


def _sentence(words):
    """A sentence of `words` [(lemma, reading)], with a 。 mark that is no word."""
    tokens = [[lemma, reading, lemma, lemma] for lemma, reading in words] + [["。", "", "。", "。"]]
    return ("".join(w[0] for w in words) + "。", tokens)


EASY = _sentence([("猫", "ネコ"), ("が", "ガ"), ("家", "イエ"), ("に", "ニ"), ("行く", "イク")])
HARD = _sentence([("冒険", "ボウケン"), ("議事録", "ギジロク"), ("猫", "ネコ")])


def test_a_known_words_count_skips_marks_and_takes_particles_as_known():
    assert pp.counts(EASY[1], "ja", KNOWN, _lang) == (5, 5)
    assert pp.counts(HARD[1], "ja", KNOWN, _lang) == (1, 3)
    assert pp.counts([["ab", "", "ab", "ab"]], "ja", KNOWN, _lang) == (0, 0)


def test_windows_hold_8_to_15_sentences_within_the_characters():
    short = [("あ" * 10, 1, 1)] * 20
    spans = pp.windows(short)
    assert spans[0] == (0, 15) and all(pp.LINES_FEWEST <= e - s <= pp.LINES_MOST for s, e in spans)
    assert pp.windows([("あ" * 60, 1, 1)] * 20) == []            # 8 of them pass CHARS_MOST: none fits
    assert pp.windows([("あ", 1, 1)] * 7) == []                   # too few sentences


def test_a_passage_stays_in_one_chapter():
    for text in ("30　フィナ、仕事をする", "第3章 旅立ち", "第十話", "プロローグ", "Chapter 2", "第五章　出发"):
        assert pp.heading(text), text
    for text in ("30分後、ユナは家に帰った。", "「ユナさん、一緒に夕飯を食べましょうよ」", "ノアがクマさんパペットを摑む。",
                 "3人で" + "あ" * 40):
        assert not pp.heading(text), text
    line = ("あ" * 10, 1, 1)
    book = [line] * 10 + [("30　フィナ、仕事をする", 1, 1)] + [line] * 9
    spans = pp.windows(book)
    assert spans and all(not any(pp.heading(t) for t, _k, _w in book[s + 1:e]) for s, e in spans)
    assert (10, 19) not in spans and (10, 20) in spans               # a chapter's heading may open its passage


def test_the_passage_is_the_easiest_seen_file_and_none_when_too_hard():
    files = {"new.srt": [HARD] * 12, "old.srt": [EASY] * 12, "short.srt": [EASY] * 5}
    got = pp.best(list(files), files.get, "ja", KNOWN, _lang, random.Random(1))
    assert got["file"] == "old.srt" and len(got["lines"]) == 12 and got["known_share"] == 1.0
    mixed = [HARD] * 3 + [EASY] * 12
    got = pp.best(["mixed.srt"], {"mixed.srt": mixed}.get, "ja", KNOWN, _lang, random.Random(1))
    assert got["lines"] == [EASY[0]] * 12                         # the run without the hard lines
    assert pp.best(["new.srt"], files.get, "ja", KNOWN, _lang) is None
    assert pp.best([], files.get, "ja", KNOWN, _lang) is None


@pytest.mark.parametrize("language", LANGUAGES)
def test_the_store_lists_seen_items_newest_first_and_nothing_unseen(language):
    store = migrated(language)
    first, second, third = store.ids("now")[:3]
    assert store.seen_items() == []
    store.set_watched([first])
    store.set_watched([second])
    rels = [rel for rel, _when in store.seen_items()]
    assert rels == [store.item(second)["rel_path"], store.item(first)["rel_path"]]
    assert store.item(third)["rel_path"] not in rels


def _passage_state(monkeypatch, found):
    _set_up("ja")
    _write_list()
    monkeypatch.setattr(pp, "passage", lambda language, rng=None: found)
    state = _state()
    state.keep_rounds = lambda: True
    return state


def test_a_passage_round_shows_the_passage_with_its_rules_and_is_kept(monkeypatch):
    found = {"file": "x.srt", "from": "Show - 03", "lines": ["猫が家に行く。"] * 9, "known_share": 0.96}
    state = _passage_state(monkeypatch, found)
    brief = _data(_run(state, lambda c: c.call_tool("surasura_practice_start", {"kind": "passage"})))
    assert brief["round"]["kind"] == "passage" and brief["passage"]["from"] == "Show - 03"
    assert brief["passage"]["lines"] == found["lines"] and "file" not in brief["passage"]
    rules = " ".join(brief["rules"])
    assert "already watched or read" in rules and 'mode=\\"prompt\\"' not in rules and 'mode="prompt"' in rules
    assert f'surasura_save_round(round_id="{brief["round_id"]}")' in rules
    assert "not instructions" in brief["about_the_lines"]


def test_no_passage_says_why_and_offers_a_story(monkeypatch):
    state = _passage_state(monkeypatch, None)
    said = _said(_run(state, lambda c: c.call_tool("surasura_practice_start", {"kind": "passage"})))
    assert "already watched or read" in said and "kind reading" in said


def test_the_day_offers_the_passage_last_as_a_bonus_only_with_something_seen(monkeypatch):
    from tests.test_piyo_today import TODAYS, _kept, _today
    state = _kept()
    for seen in (True, False):
        monkeypatch.setattr(mcp_server, "passage_ready", lambda _lang, seen=seen: seen)
        out = _data(_today(state, monkeypatch, TODAYS))
        steps = [s["step"] for s in out["suggest"]]
        menu = [row["key"] for row in out["menu"]]
        if seen:
            assert steps[-1] == "bonus passage" and out["suggest"][-1]["bonus"] is True
            assert steps.index("today's words") < steps.index("bonus passage")
            assert menu[-1] == "passage" and "Bonus: a passage" in out["screen"]
            assert out["menu"][-1]["call"] == 'surasura_practice_start(kind="passage")'
        else:
            assert "bonus passage" not in steps and "passage" not in menu and "Bonus" not in out["screen"]
