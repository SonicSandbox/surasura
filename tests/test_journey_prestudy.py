"""PRESTUDY-NEW's draw (3.0.27; tracks/window/work/prestudy-new/SPEC.md §5, §6): Generate works out, once, the words of
each pre-studied episode the learner hasn't gone through, and every reader reads that one result.

The page draws a dot on each of them (the head's `pn`: per episode, the offsets of its words waiting) and the store
keeps them (`PrestudyWrite`, written after the page): Connect holds those while *Mine only episodes I've pre-studied*
is on. An episode marked before this shipped has no rows: its list now is kept as gone through (Sonic's answer 7), with
no dot. A word's mark 16 says its key's Reading is empty though the page shows one (Chinese pinyin), so a step sends the
key exactly.

What a wrong answer would cost a learner: a dot on a word he already went through (or none on a new one); every word
of an old pre-studied episode dotted after the update; Connect holding words the page never shows him (a write before
the page); a step sent with the wrong key, so the word waits for ever.

Real words (the samples' own: placed_episode.srt, night_market.srt), ja + zh.
"""
import random

import pytest

from app import journey_render as jr
from tests.test_journey_ready import PATHS, READING, WORDS, _facts, _NoPitch, _setup


def _key(language, word):
    return (word, READING[language].get(word, ""))


def _with(facts, pre, seen):
    return facts._replace(pre=pre, seen=seen)


@pytest.mark.parametrize("language", ["ja", "zh"])
def test_no_mark_no_dots_no_write_and_the_head_as_before(language):
    """A library nobody pre-studied: no `pn` in the head, nothing for the store — the render as before."""
    rows, plan, w = _setup(language)
    out = jr.build(language, rows, facts=_facts(), plan=plan, pitch=_NoPitch())
    assert "pn" not in out.head and out.prestudy is None
    assert out.head["minor"] == 2


@pytest.mark.parametrize("language", ["ja", "zh"])
def test_an_episode_marked_before_the_update_is_seeded_with_its_list_and_shows_no_dot(language):
    """Answer 7: ep01 marked, no rows yet — its list now is the store's seed (gone through), and no dot."""
    rows, plan, w = _setup(language)
    facts = _with(_facts(), {1: ("2026-12-01T10:00:00", "press")}, {})
    out = jr.build(language, rows, facts=facts, plan=plan, pitch=_NoPitch())
    assert "pn" not in out.head
    assert out.prestudy.seed == {1: [_key(language, w[0]), _key(language, w[1])]}
    assert out.prestudy.add == {} and out.prestudy.drop == {}


@pytest.mark.parametrize("language", ["ja", "zh"])
def test_a_word_joining_a_pre_studied_episode_is_dotted_and_written_waiting_once(language):
    """ep01 was gone through with w0 only; w1 joined since: its offset is in `pn` (episode 0), and the store gets it as
    newly waiting. The next draw with it already waiting dots it again and writes nothing."""
    rows, plan, w = _setup(language)
    seen = {1: (frozenset({_key(language, w[0])}), frozenset())}
    out = jr.build(language, rows, facts=_with(_facts(), {1: ("2026-12-01", "end")}, seen), plan=plan,
                   pitch=_NoPitch())
    assert out.head["pn"] == {"0": [1]}
    assert out.prestudy.add == {1: [_key(language, w[1])]} and out.prestudy.seed == {} and out.prestudy.drop == {}
    seen = {1: (frozenset({_key(language, w[0])}), frozenset({_key(language, w[1])}))}
    again = jr.build(language, rows, facts=_with(_facts(), {1: ("2026-12-01", "end")}, seen), plan=plan,
                     pitch=_NoPitch())
    assert again.head["pn"] == {"0": [1]} and again.prestudy is None


@pytest.mark.parametrize("language", ["ja", "zh"])
def test_a_waiting_word_that_left_the_episode_is_dropped_and_stepped_words_stay_clear(language):
    """w1 was waiting in ep01 but has left its list (learned meanwhile: off the list); w0 was stepped onto. No dot,
    and the store drops w1 from waiting."""
    rows, plan, w = _setup(language, learned={1})
    seen = {1: (frozenset({_key(language, w[0])}), frozenset({_key(language, w[1])}))}
    out = jr.build(language, rows, facts=_with(_facts(), {1: ("2026-12-01", "end")}, seen), plan=plan,
                   pitch=_NoPitch())
    assert "pn" not in out.head
    assert out.prestudy.drop == {1: [_key(language, w[1])]} and out.prestudy.add == {}


@pytest.mark.parametrize("language", ["ja", "zh"])
def test_an_unread_store_draws_no_dots_and_never_seeds(language):
    """The rows couldn't be read (`seen` None): no dots and no write — never a seed over rows that exist."""
    rows, plan, w = _setup(language)
    out = jr.build(language, rows, facts=_with(_facts(), {1: ("2026-12-01", "end")}, None), plan=plan,
                   pitch=_NoPitch())
    assert "pn" not in out.head and out.prestudy is None


@pytest.mark.parametrize("language", ["ja", "zh"])
def test_an_episode_marked_with_no_word_of_its_own_is_seeded_so_words_that_join_later_wait(language):
    """The s2 review's F2: ep 1 is marked while every word in it is first met in an earlier episode (none of its own in
    the list). Its first draw seeds the empty key, so it has rows; at a later draw two words joined it: both wait
    (dotted, written waiting) — never seeded as gone through, which would let Connect mine them unlooked at."""
    pool = [_key(language, w) for w in WORDS[language]][:2]
    facts = jr.StoreFacts({}, {}, [], {}, {1: ("2026-12-01", "press")}, {}, "e1", None, None, {})
    pn, write = jr.prestudy([[1] + [None] * 6 + [0, 0] + [None] * 5], [], facts)
    assert pn == {} and write.seed == {1: [jr.PRESTUDY_EMPTY]} and write.add == {}
    seen = {1: (frozenset({jr.PRESTUDY_EMPTY}), frozenset())}          # the store's rows after that write
    words = [(0, {"Word": k[0], "Reading": k[1]}) for k in pool]
    pn, write = jr.prestudy([[1] + [None] * 6 + [2, 0] + [None] * 5], words, facts._replace(seen=seen))
    assert pn == {0: [0, 1]} and write.add == {1: pool} and write.seed == {} and write.drop == {}


def test_a_chinese_word_with_an_empty_reading_carries_mark_16_and_a_japanese_one_never(monkeypatch):
    """The page shows pinyin for a Chinese word whose list Reading is empty; mark 16 tells it to send "" (the key).
    Japanese readings are the list's own: no mark 16."""
    class Pinyin:
        def __init__(self, language, memo=None):
            self.language = language

        def prepare(self, *a, **k):
            return None

        def pinyin(self, word):
            return "ye4 shi4" if self.language == "zh" else ""

        def of(self, *a, **k):
            return None

        def of_json(self, *a, **k):
            return ""
    monkeypatch.setattr(jr, "Meanings", Pinyin)
    for language, want in (("ja", False), ("zh", True)):
        rows, plan, w = _setup(language)
        out = jr.build(language, rows, facts=_facts(), plan=plan, pitch=_NoPitch())
        records = [r for chunk in out.chunks for r in _word_records(chunk)]
        assert len(records) == 4 and all(bool(r[6] & 16) == want for r in records), (language, records)
        if want:
            assert {r[2] for r in records} == {"ye4 shi4"}, "the page shows the pinyin; the key's Reading is empty"


def _word_records(chunk):
    import gzip
    import json
    return json.loads(gzip.decompress(chunk))["w"]


@pytest.mark.parametrize("seed", range(40))
def test_the_draws_waiting_set_is_the_plain_rule_on_random_lists(seed):
    """S2's diff: `prestudy` against the plain rule — for each marked episode, [n for n, w in its list if w not in
    seen] — over random lists of real words: empty episodes, one word, a word that leaves and re-joins, un-marked
    episodes (no rows read), episodes with no rows (the seed)."""
    rnd = random.Random(seed)
    pool = [(w, READING["ja"].get(w, "")) for w in WORDS["ja"]] + [(w, "") for w in WORDS["zh"]]
    eps, words, start = [], [], 0
    for e in range(rnd.randint(0, 6)):
        n = rnd.randint(0, 3)
        mine = rnd.sample(pool, n)
        words += [(e, {"Word": k[0], "Reading": k[1]}) for k in mine]
        eps.append([e + 1 if rnd.random() > 0.15 else None] + [None] * 6 + [n, start] + [None] * 5)
        start += n
    pre, seen = {}, {}
    for ep in eps:
        if ep[0] is not None and rnd.random() < 0.6:
            pre[ep[0]] = ("2026-12-01", "press")
            if rnd.random() < 0.8:
                seen[ep[0]] = (frozenset(rnd.sample(pool, rnd.randint(0, len(pool)))),
                               frozenset(rnd.sample(pool, rnd.randint(0, 2))))
    facts = jr.StoreFacts({}, {}, [], {}, pre, {}, "e1", None, None, seen)
    pn, write = jr.prestudy(eps, words, facts)
    want_pn, want_seed = {}, {}
    for e, ep in enumerate(eps):
        if ep[0] not in pre:
            continue
        keys = [(r["Word"], r["Reading"]) for _e, r in words[ep[8]:ep[8] + ep[7]]]
        if ep[0] not in seen:
            want_seed[ep[0]] = keys or [jr.PRESTUDY_EMPTY]      # none of its own: the empty key (F2)
            continue
        offs = [n for n, k in enumerate(keys) if k not in seen[ep[0]][0]]
        if offs:
            want_pn[e] = offs
    assert pn == want_pn
    assert (write.seed if write else {}) == want_seed
    for item, keys in ((write.add if write else {}) or {}).items():
        assert all(k not in seen[item][0] and k not in seen[item][1] for k in keys)


def test_the_journey_writes_the_store_after_the_page_and_a_failed_write_is_only_a_warning(monkeypatch, tmp_path):
    """Fail-open (SPEC §7): the page first, the rows second — Connect never holds a word an old page doesn't show. A
    write that fails is a warning; the page stands."""
    from app import static_html_generator as shg
    order = []

    class Library:
        def record_prestudy(self, seed, add, drop):
            order.append(("write", seed, add, drop))
            raise RuntimeError("the library is busy")

        def close(self):
            order.append(("close",))
    out = jr.Render({"counts": {"eps": 1, "words": 1}}, [], [], None, jr.PrestudyWrite({1: [("冒険", "ボウケン")]}, {}, {}))
    monkeypatch.setattr(jr, "open_library_look", lambda language: (Library(), None))
    monkeypatch.setattr(jr, "store_facts", lambda language, library=None: None)
    monkeypatch.setattr(jr, "render", lambda *a, **k: out)
    monkeypatch.setattr(jr, "write_page", lambda *a, **k: order.append(("page",)))
    monkeypatch.setattr(shg, "OUTPUT_FILE", str(tmp_path / "journey.html"))
    shg._write_journey("ja", open_browser=False)
    assert [o[0] for o in order] == ["page", "write", "close"]
    assert order[1][1] == {1: [("冒険", "ボウケン")]}
