"""NOTHING-WHY (3.0.29; OPEN § 58 d ⭐ 2026-11-22, a tester's report #PZW73B): *Mine the new words* finding nothing
to make says why — how many of the episode's words have no card from it because Anki Miner turned them down, how many
because their card is from another episode — and the episode's ⋯ › *Words it won't mine again…* lists each with its
reason. Every press writes one line to the app's log.

Why: the tester's Part 3 showed 14 new words and the journey showed them with no card; the press said only *every word
of it on your list has a card, or had one* — false for the words Anki Miner had no dictionary entry for — and left no
trace, so his report could only infer what it did.

What a wrong answer costs: a count that disagrees with the ⋯'s list (the learner looks for words that aren't there), a
word counted twice (carded elsewhere *and* turned down), the episode's own cards counted as "couldn't be made", a log
line that names his words (it goes out in Send report), or the press queueing what it didn't before.

The suite's real subtitles in a store built from folders (`connect_helpers.library`); real Japanese words from
`Test Resources/ja/phrases_sample.srt` and Chinese from `zh/night_market.srt`. No Anki, no network.
"""
import os

import pytest

from app import path_utils
from app.connect import actions, level
from app.connect import ledger as L
from app.connect.ledger import LEVEL, Ledger
from tests import connect_helpers as c
from tests.cli_helpers import same_token_store_as_the_children  # noqa: F401  (autouse)

# (its own card, carded from another episode, turned down: no definition, turned down: not found, still new)
WORDS = {"ja": [("彼女", "カノジョ"), ("説明", "セツメイ"), ("気が付く", "キガツク"), ("振り返る", "フリカエル"),
                ("夜", "ヨル")],
         "zh": [("频道", "pín dào"), ("夜市", "yè shì"), ("珍珠奶茶", "zhēn zhū nǎi chá"), ("牛肉面", "niú ròu miàn"),
                ("东西", "dōng xi")]}


def _episodes(lang):
    """Two episodes of the suite's library -> [(item id, file name)] (the first is the one pressed)."""
    c.library(lang)
    with c.store(lang) as s:
        ids = s.ids("now")[:2]
        return [(i, os.path.basename(s.item(i)["rel_path"])) for i in ids]


def _made(lang, item_id, *words):
    from app import library_store
    with c.store(lang) as s, s._writing():
        for sql in library_store.ADDED_TABLES_SQL:
            s.conn.execute(sql)
        for n, word in enumerate(words):
            s.conn.execute("INSERT INTO made_words (item_id, word, note_ids, made_at, batch) VALUES (?, ?, ?, ?, ?)",
                           (item_id, word, f"[{1789712000001 + item_id * 10 + n}]", "2026-12-16T23:46:00Z", "job-84"))


def _mined(lang, item_id):
    with c.store(lang) as s:
        s.receipt(item_id, "2026-12-16T23:46:00Z")


def _turned(lang, item_id, *answers):
    """An earlier job of `item_id` in which Anki Miner answered `answers` ([(key, outcome)])."""
    with Ledger() as ledger, ledger.transaction():
        jid = ledger.queue(lang, item_id, "user", None)
        ledger.record_outcomes(jid, 1, [{"word": w, "reading": r, "outcome": o} for (w, r), o in answers])
        ledger.set_state(jid, "done")
        return jid


def _read(listed, files):
    return lambda lang: ("run-9", set(listed), files)


def _log():
    try:
        with open(os.path.join(path_utils.get_local_data_path(), "logs", "app_debug_log.txt"), encoding="utf-8") as f:
            return [line for line in f.read().splitlines() if "Mine the new words" in line]
    except OSError:
        return []


def _setup(lang, still_new=False):
    """The tester's shape: episode a mined with its own card (w0); w1 carded from episode b; w2 / w3 turned down for a
    (no definition / not found); w4 listed and new only when `still_new`."""
    own, elsewhere, no_def, not_found, new = WORDS[lang]
    (a, fa), (b, _fb) = _episodes(lang)
    _mined(lang, a)
    _made(lang, a, own[0])
    _made(lang, b, elsewhere[0])
    _turned(lang, a, (no_def, "no_definition"), (not_found, "not_found"), (own, "made"))
    listed = [own, elsewhere, no_def, not_found] + ([new] if still_new else [])
    files = {fa: [w for w, _r in listed]}
    return a, b, listed, files


@pytest.mark.parametrize("lang", ["ja", "zh"])
def test_nothing_to_make_says_how_many_were_carded_elsewhere_or_turned_down_with_each_answer(lang):
    # why: the tester's press — every listed word of the episode either carded from another episode or turned down:
    # nothing queued (as before), and the press now knows which and why; its own card is neither
    own, elsewhere, no_def, not_found, _new = WORDS[lang]
    a, b, listed, files = _setup(lang)
    why = {}
    assert actions.top_up(lang, [a], read_list=_read(listed, files), why=why) == []
    assert why == {a: ({elsewhere[0]: b}, {no_def: "no_definition", not_found: "not_found"})}
    with Ledger() as ledger:
        assert [j for j in ledger.jobs(lang) if j["kind"] == LEVEL] == [], "still nothing queued"


@pytest.mark.parametrize("lang", ["ja", "zh"])
def test_every_press_logs_one_line_with_counts_and_never_the_words(lang):
    # why: #PZW73B's press left no line, so the report could only infer it; the log goes out in Send report, so the
    # line counts the words and their answers and never names one
    a, _b, listed, files = _setup(lang)
    before = len(_log())
    actions.top_up(lang, [a, 999999], read_list=_read(listed, files))
    (line,) = _log()[before:]
    assert f"Mine the new words ({lang}): 2 asked, 0 queued" in line
    assert "1 never mined" in line
    assert f"1 with nothing new (items {a}): 1 carded from other episodes, 2 turned down (no_definition 1, " \
           f"not_found 1)" in line
    assert not any(w in line for w, _r in WORDS[lang]), "never a word of his"


def test_a_word_still_new_is_queued_and_the_episode_has_no_why():
    # why: the old behaviour holds — one listed word with no card and no answer is named; `why` is only for an
    # episode it named nothing for
    a, _b, listed, files = _setup("ja", still_new=True)
    why = {}
    assert actions.top_up("ja", [a], read_list=_read(listed, files), why=why) == [a]
    assert why == {}
    with Ledger() as ledger:
        (job,) = [ledger.job_by_id(j["id"]) for j in ledger.jobs("ja") if j["kind"] == LEVEL]
    assert job["words"] == [WORDS["ja"][4]]
    assert "1 queued" in _log()[-1]


def test_empty_states_answer_nothing_and_still_log_why():
    # why: no ledger (Connect never ran), no list of this language, an episode whose only listed word is its own card:
    # [] each time, a log line each time, and no why to count for the first two
    (a, fa), _b = _episodes("ja")
    _mined("ja", a)
    why = {}
    assert actions.top_up("ja", [a], read_list=_read([], {}), why=why) == [] and why == {}
    assert "nothing read: no ledger" in _log()[-1]
    with Ledger():
        pass
    assert actions.top_up("ja", [a], read_list=lambda lang: None, why=why) == [] and why == {}
    assert "nothing read: no list of this language read" in _log()[-1]
    own = WORDS["ja"][0]
    _made("ja", a, own[0])
    assert actions.top_up("ja", [a], read_list=_read([own], {fa: [own[0]]}), why=why) == []
    assert why == {a: ({}, {})}, "its own card: neither carded elsewhere nor turned down"
    assert actions.top_up("ja", [], read_list=_read([own], {fa: [own[0]]})) == []
    assert "0 asked, 0 queued" in _log()[-1]


@pytest.mark.parametrize("lang", ["ja", "zh"])
def test_not_here_counts_each_word_once_and_never_the_episodes_own_or_one_off_the_list(lang):
    # why: one rule for the press and the ⋯'s list — a word made from this episode is its own card; a word carded
    # elsewhere is never also "turned down" (its earlier answer is history); a word no longer listed is not counted
    own, elsewhere, no_def, not_found, new = WORDS[lang]
    item = {"rel_path": f"show/{lang}-1.srt"}
    files = {f"{lang}-1.srt": [own[0], elsewhere[0], no_def[0], not_found[0], new[0]]}
    by_lemma = level._by_lemma({own, elsewhere, no_def, new})           # not_found left the list (learned)
    made = {own[0]: {7, 9}, elsewhere[0]: {12, 9}}
    carded, turned = level.not_here(7, item, files, by_lemma, made, {elsewhere, no_def, not_found})
    assert carded == {elsewhere[0]: 9}, "the lowest other episode: one answer each time"
    assert turned == {no_def}
    assert level.not_here(7, None, files, by_lemma, made) == ({}, set()), "no item: nothing"
    assert level.not_here(7, item, {}, by_lemma, made) == ({}, set()), "no words read for it: nothing"


@pytest.mark.parametrize("lang", ["ja", "zh"])
def test_left_of_names_words_turned_down_in_an_older_job_than_its_newest_pick(lang, tmp_path):
    # why: the press counts every job's turned-down words (`declined_all`); the ⋯'s list read only the newest pick's
    # job, so a word turned down two jobs ago could be counted and not listed. Its newest answer decides: a later try
    # that made it (Anki refused it, *Try again* made it) or found its card (`has-card`) means it has one — never
    # listed, never counted (the ✓'s hover reads the same list, `card_chip`)
    own, _elsewhere, no_def, not_found, _new = WORDS[lang]
    path = str(tmp_path / "ledger.sqlite")
    with Ledger(path) as ledger, ledger.transaction():
        old = ledger.queue(lang, 5, "user", None)
        ledger.record_outcomes(old, 1, [{"word": no_def[0], "reading": no_def[1], "outcome": "no_definition"},
                                        {"word": not_found[0], "reading": not_found[1], "outcome": "not_found"},
                                        {"word": own[0], "reading": own[1], "outcome": "refused"},
                                        {"word": _elsewhere[0], "reading": _elsewhere[1], "outcome": "no_definition"}])
        ledger.set_state(old, "done")
        new = ledger.queue_swap(lang, 5, _new[0], _new[1], None)         # a newer pick of it (a swap's)
        ledger.record_outcomes(new, 1, [{"word": own[0], "reading": own[1], "outcome": "made", "note_id": 77},
                                        {"word": _elsewhere[0], "reading": _elsewhere[1], "outcome": "has-card"},
                                        {"word": not_found[0], "reading": not_found[1], "outcome": "not_attempted"}])
        ledger.set_state(new, "done", picked={"words": [], "left": []})
    found = L.left_of(lang, [5, 6], path)
    assert found[6] == []
    assert {w["word"]: w["why"] for w in found[5]} == {no_def[0]: L.LEFT_WHY["no_definition"],
                                                       not_found[0]: L.LEFT_WHY["not_found"]}, \
        "an untried answer since changes nothing; a later card does"
    with Ledger(path) as ledger:
        assert ledger.refusals(lang, [5, 6, 5]) == {5: {no_def: "no_definition", not_found: "not_found"}}, \
            "the press's rule is the list's"
