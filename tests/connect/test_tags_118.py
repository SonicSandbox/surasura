"""TAGS-118 (OPEN-FOR-SONIC 118, Sonic 2026-11-28; the names PROVISIONAL): clearer names for a card's Surasura tags.

A swapped card's `Surasura::from::<show>` read as where its sentence is from (it named where the card was first made),
and *learned* puzzled. Now: `first-met::<show>::sXXeYY` (written at mining, never changes; replaces from + learned),
`sentence::<show>::sXXeYY` (the episode its sentence is from now: rewritten by Swap, put back by its Undo) and Junban's
`up-next::<show>` (replaces for). This file holds the names (`runfile`), the one source of a card's show and episode
(`library.source`), and the one-time rename of the cards made before (`tag_names`: its plan, its record, its Undo, its
place in Connect's run). Swap's rewrite is `test_full_swap.py`'s; mining's tags `test_lf4_show_tags.py`'s.

What a wrong answer costs: a card whose tags name the wrong episode (the confusion this fixes), a learner's own tag
renamed or lost, a card left with no source tag at all after a kill midway, an Undo that doesn't put back what was
there, or a rename that runs again over the learner's later edits. Against a fake Anki and a real ledger; the real
library store for `library.source` (ja + zh); never Anki.
"""
import contextlib
import unicodedata

import pytest

from app.connect import library, runfile, runner, swap, tag_names
from app.connect.ledger import SWAP, Ledger
from tests import connect_helpers as c
from tests.cli_helpers import same_token_store_as_the_children  # noqa: F401  (autouse)

BOCCHI = "ぼっち・ざ・ろっく！"
ZHEN = "甄嬛传"


# --------------------------------------------------------------------------- #
# The names
# --------------------------------------------------------------------------- #
@pytest.mark.parametrize("title, place, first", [
    (BOCCHI, (1, 3), "Surasura::first-met::ぼっち・ざ・ろっく！::s01e03"),
    (ZHEN, (1, 5), "Surasura::first-met::甄嬛传::s01e05"),
    ("Hibike! Euphonium 3", (3, 12.5), "Surasura::first-met::Hibike!_Euphonium_3::s03e12.5"),
    ("三体", None, "Surasura::first-met::三体"),             # a book: no place, the show alone
])
def test_a_cards_two_source_tags_name_the_same_show_and_episode_at_mining(title, place, first):
    got = runfile.card_tags(title, place)
    assert got == (first, first.replace("::first-met::", "::sentence::"))
    assert all(" " not in t for t in got), "one Anki tag each"


def test_no_title_gives_no_tag_never_a_wrong_one():
    assert runfile.card_tags(None) == () and runfile.card_tags("", (1, 2)) == ()
    assert runfile.source_tag(runfile.SENTENCE_PREFIX, None, (1, 2)) == ""


def test_the_show_of_a_cards_tags_is_its_sentences_first():
    # Irodori's narrator is the book the LINE is from: the sentence tag first, then first-met, then the old from
    tags = ["Surasura::first-met::Kokoro::s01e01", "Surasura::Sentence::Runaway::s01e02", "my_own"]
    assert runfile.show_of_tags(tags) == "runaway"
    assert runfile.show_of_tags(["Surasura::first-met::Kokoro"]) == "kokoro"
    assert runfile.show_of_tags(["Surasura::from::Kokoro"]) == "kokoro", "a card the rename hasn't reached yet"
    assert runfile.show_of_tags(["Surasura::from-audio", "Surasura::sentence::"]) is None
    nfd = unicodedata.normalize("NFD", "Surasura::sentence::ざつ旅::s01e01")
    assert runfile.show_of_tags([nfd]) == unicodedata.normalize("NFC", "ざつ旅")


@pytest.mark.parametrize("lang", ["ja", "zh"])
def test_the_source_is_the_items_work_title_and_its_place_on_the_real_store(lang):
    c.library(lang)
    with c.store(lang) as s:
        item_id = library.mine_line(s)[0]
        item = s.item(item_id)
        name, place = library.source(s, item_id)
        assert name == (library.show_title(s, item_id) or
                        item["rel_path"].rsplit("/", 1)[-1].rsplit(".", 1)[0])
        assert place == library.part_of(s, item_id, item["rel_path"])
        assert library.source(s, 999999) is None


# --------------------------------------------------------------------------- #
# The rename's plan (pure)
# --------------------------------------------------------------------------- #
def test_a_card_never_swapped_gets_first_met_and_sentence_from_the_ledgers_episode():
    notes = {1: ["surasura::connect::x-1", "Surasura::from::ぼっち・ざ・ろっく！", "my_own"]}
    planned = tag_names.plan(notes, {1: (BOCCHI, (1, 3))}, {})
    assert planned["add"] == {"Surasura::first-met::ぼっち・ざ・ろっく！::s01e03": [1],
                              "Surasura::sentence::ぼっち・ざ・ろっく！::s01e03": [1]}
    assert planned["remove"] == {"Surasura::from::ぼっち・ざ・ろっく！": [1]}, "the learner's own tag and the job's stay"


def test_a_card_swapped_in_place_gets_its_last_swaps_episode_as_its_sentence():
    # the Overlord case: first made from Dungeon Meshi, its sentence now from Overlord
    notes = {2: ["Surasura::from::Dungeon_Meshi", "surasura::learned::dungeon_meshi::s01e04", "surasura::swapped"]}
    planned = tag_names.plan(notes, {2: ("Dungeon Meshi", (1, 4))}, {2: ("Overlord", (2, 7))})
    assert planned["add"] == {"Surasura::first-met::Dungeon_Meshi::s01e04": [2],
                              "Surasura::sentence::Overlord::s02e07": [2]}
    assert planned["remove"] == {"Surasura::from::Dungeon_Meshi": [2],
                                 "surasura::learned::dungeon_meshi::s01e04": [2]}


def test_with_no_ledger_row_the_old_tags_speak_and_an_unknown_sentence_gets_no_tag():
    notes = {3: ["Surasura::from::Dungeon_Meshi", "surasura::learned::dungeon_meshi::s01e04"],   # swapped: unknown now
             4: ["Surasura::from::甄嬛传"]}                                                       # never swapped
    planned = tag_names.plan(notes, {}, {})
    assert planned["add"] == {"Surasura::first-met::dungeon_meshi::s01e04": [3],
                              "Surasura::first-met::甄嬛传": [4], "Surasura::sentence::甄嬛传": [4]}
    assert not any(t.startswith(runfile.SENTENCE_PREFIX) and 3 in ids for t, ids in planned["add"].items())


def test_junbans_old_label_gets_its_new_name_and_a_card_with_the_new_tags_keeps_them():
    notes = {5: ["Surasura::first-met::Frieren::s01e02", "Surasura::sentence::Frieren::s01e09",
                 "Surasura::for::Frieren"],
             6: ["Surasura::for::Yomi_no_Tsugai"],                    # your own card Junban labelled
             7: ["Surasura::star", "Surasura::from-audio"]}           # not the same thing: untouched
    planned = tag_names.plan(notes, {5: ("Frieren", (1, 2))}, {5: ("Frieren", (1, 5))})
    assert planned["add"] == {"Surasura::up-next::Frieren": [5], "Surasura::up-next::Yomi_no_Tsugai": [6]}
    assert planned["remove"] == {"Surasura::for::Frieren": [5], "Surasura::for::Yomi_no_Tsugai": [6]}


def test_a_tag_held_in_another_case_is_never_added_twice():
    notes = {8: ["Surasura::from::Frieren", "surasura::first-met::frieren::s01e02", "SURASURA::SENTENCE::frieren"]}
    planned = tag_names.plan(notes, {8: ("Frieren", (1, 2))}, {})
    assert planned["add"] == {} and planned["remove"] == {"Surasura::from::Frieren": [8]}


# --------------------------------------------------------------------------- #
# The rename in Anki: once, recorded first, new names on first, its Undo
# --------------------------------------------------------------------------- #
class FakeAnki:
    """Anki as the rename sees it: notes' tags, a case-blind prefix search, the writer lock, the review check."""

    def __init__(self, notes):
        self.tags = {n: list(t) for n, t in notes.items()}
        self.calls, self.review, self.fail_after = [], False, None

    def reviewing(self):
        return self.review

    @contextlib.contextmanager
    def writer(self, verb):
        self.calls.append(("writer", verb))
        yield

    def find(self, query):
        self.calls.append(("find", query))
        return [n for n, tags in self.tags.items()
                if any(t.casefold().startswith(p.casefold()) for t in tags for p in tag_names.OLD)]

    def notes(self, ids):
        return [{"noteId": n, "tags": list(self.tags[n])} for n in ids]

    def tag(self, ids, tag, on=True):
        if self.fail_after is not None and len([c for c in self.calls if c[0] == "tag"]) >= self.fail_after:
            raise ConnectionError("Anki closed")
        self.calls.append(("tag", tuple(ids), tag, on))
        for one in tag.split():                         # AnkiConnect's tags: space-separated
            for n in ids:
                have = self.tags[n]
                if on and one.casefold() not in {t.casefold() for t in have}:
                    have.append(one)
                if not on:
                    self.tags[n] = [t for t in have if t.casefold() != one.casefold()]


@pytest.fixture
def ledger(tmp_path):
    book = Ledger(str(tmp_path / "connect" / "ledger.sqlite"))
    try:
        yield book
    finally:
        book.close()


class _Store:
    """The library store as `library.source` reads it: an item's file, its record (the show's title patched in)."""

    def __init__(self, items):
        self.items = items

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def item(self, item_id):
        got = self.items.get(item_id)
        return {"id": item_id, "rel_path": got[1]} if got else None

    def _show_record(self, item_id):
        return {}


@pytest.fixture
def stores(monkeypatch):
    """ja: Bocchi 01 (item 3) and 04 (item 8); zh: 甄嬛传 05 (item 11)."""
    items = {"ja": {3: (BOCCHI, f"{BOCCHI}/{BOCCHI} 第01話.mkv"), 8: (BOCCHI, f"{BOCCHI}/{BOCCHI} 第04話.mkv")},
             "zh": {11: (ZHEN, f"{ZHEN}/{ZHEN} 第05集.mp4")}}
    monkeypatch.setattr(library, "show_title", lambda store, item_id: store.items[item_id][0])
    opened = []

    def open_store(lang):
        opened.append(lang)
        return _Store(items[lang])
    open_store.opened = opened
    return open_store


def _made(ledger, lang, item, note):
    job = ledger.queue(lang, item, "user", None, store_id="s1")
    ledger.end_batch(job, 1, "done", [{"word": "迷宮", "reading": "", "outcome": "made", "note_id": note,
                                       "sentence": "迷宮の奥へ進む。"}], deck="Mining")
    ledger.set_state(job, "done")
    return job


def _swapped(ledger, lang, note, item, state=swap.MADE):
    swap.ensure(ledger)
    job = ledger.queue(lang, item, "user", None, store_id="s1", kind=SWAP)
    ledger.conn.execute("INSERT INTO swaps (language, word, old_note, by, state, item_id, job_id, at, updated_at, kind) "
                        "VALUES (?, '迷宮', ?, 'swap', ?, ?, ?, 'now', 'now', ?)",
                        (lang, note, state, item, job, swap.IN_PLACE))


def test_the_sources_come_from_the_ledger_and_one_store_read_per_language(ledger, stores):
    _made(ledger, "ja", 3, 100)
    _made(ledger, "zh", 11, 200)
    _swapped(ledger, "ja", 100, 8)
    _swapped(ledger, "ja", 100, 3, state=swap.UNDONE)            # an undone swap isn't where the sentence is from
    firsts, lasts = tag_names.sources(ledger, {100, 200, 300}, stores)
    assert firsts == {100: (BOCCHI, (1, 1)), 200: (ZHEN, (1, 5))}
    assert lasts == {100: (BOCCHI, (1, 4))}
    assert sorted(stores.opened) == ["ja", "zh"], "one open a language, never one a note"


def test_a_busy_store_records_nothing_and_the_next_run_plans_with_it(ledger, stores):
    """TAGS-118 review: a store busy at the rename's one moment must not cost its cards their episode for good — the
    run raises before anything is recorded or written, and the next run (the store free) plans the episodes."""
    _made(ledger, "ja", 3, 100)
    anki = FakeAnki({100: [f"Surasura::from::{runfile.show_slug(BOCCHI)}"]})

    def busy(lang):
        raise runner.Wait(runner.LIBRARY_BUSY)
    with pytest.raises(runner.Wait):
        tag_names.run(anki, ledger, busy)
    assert tag_names.record(ledger) is None and not [c for c in anki.calls if c[0] == "tag"]
    tag_names.run(anki, ledger, stores)
    assert f"Surasura::first-met::{runfile.show_slug(BOCCHI)}::s01e01" in anki.tags[100]


def test_a_language_with_no_library_leaves_its_cards_to_their_old_tags(ledger):
    _made(ledger, "ja", 3, 100)
    assert tag_names.sources(ledger, {100}, lambda lang: None) == ({}, {})


@pytest.mark.parametrize("lang, item, note, show", [("ja", 3, 100, BOCCHI), ("zh", 11, 200, ZHEN)])
def test_the_rename_runs_once_and_its_undo_puts_every_tag_back(ledger, stores, lang, item, note, show):
    _made(ledger, lang, item, note)
    slug = runfile.show_slug(show)
    before = {note: ["surasura::connect::x-1", f"Surasura::from::{slug}", f"Surasura::for::{slug}", "my_own"],
              900: ["my_own"]}
    anki = FakeAnki(before)
    got = tag_names.run(anki, ledger, stores)
    place = "s01e01" if lang == "ja" else "s01e05"
    assert set(anki.tags[note]) == {"surasura::connect::x-1", "my_own", f"Surasura::first-met::{slug}::{place}",
                                    f"Surasura::sentence::{slug}::{place}", f"Surasura::up-next::{slug}"}
    assert anki.tags[900] == ["my_own"]
    assert got == {"notes": 1, "added": 3, "removed": 2}
    adds = [i for i, c in enumerate(anki.calls) if c[0] == "tag" and c[3]]
    removes = [i for i, c in enumerate(anki.calls) if c[0] == "tag" and not c[3]]
    assert max(adds) < min(removes), "the new names on before the old come off: never a card with none"
    anki.calls.clear()
    assert tag_names.run(anki, ledger, stores) is None and anki.calls == [], "once: done, Anki isn't asked again"
    assert tag_names.done(ledger)
    anki.calls.clear()
    assert tag_names.undo(anki, ledger) is True
    assert sorted(anki.tags[note]) == sorted(before[note]) and anki.tags[900] == ["my_own"]
    back = [i for i, c in enumerate(anki.calls) if c[0] == "tag" and c[3]]
    off = [i for i, c in enumerate(anki.calls) if c[0] == "tag" and not c[3]]
    assert max(back) < min(off), "the Undo puts the old names back before the new come off: never a card with none"
    assert tag_names.undo(anki, ledger) is False, "twice: nothing more"
    assert tag_names.done(ledger), "undone counts as done: Connect's run never asks Anki about it again"
    assert tag_names.run(anki, ledger, stores) is None, "undone: never renamed again by itself"


def test_a_kill_midway_leaves_both_names_and_the_next_run_finishes_the_recorded_plan(ledger, stores):
    _made(ledger, "ja", 3, 100)
    anki = FakeAnki({100: ["Surasura::from::Bocchi"], 101: ["Surasura::from::Bocchi"]})
    anki.fail_after = 1                                  # one write, then Anki goes away
    with pytest.raises(ConnectionError):
        tag_names.run(anki, ledger, stores)
    assert tag_names.record(ledger)["state"] == tag_names.WRITING and not tag_names.done(ledger)
    assert all(any(t.startswith("Surasura::from::") for t in tags) for tags in anki.tags.values())
    anki.fail_after = None
    anki.tags[102] = ["Surasura::from::Later"]           # a card made meanwhile isn't in the recorded plan
    tag_names.run(anki, ledger, stores)
    assert tag_names.done(ledger)
    assert not any(t.startswith("Surasura::from::") for n in (100, 101) for t in anki.tags[n])
    assert anki.tags[102] == ["Surasura::from::Later"], "the plan recorded first is the one finished"


def test_a_swap_between_a_kill_and_the_resume_keeps_its_sentence_tag_and_never_gets_a_second(ledger, stores):
    """TAGS-118 review (state, refuted REAL): killed before its writes, then an in-place swap puts episode 4's sentence
    tag on note 100 (first made from episode 1); the resumed plan leaves its planned sentence tag off that note (the
    swap's names where the sentence is from now) and still finishes the rest — first-met on, from off; note 101 (made
    from episode 4) gets its planned one."""
    _made(ledger, "ja", 3, 100)
    _made(ledger, "ja", 8, 101)
    slug = runfile.show_slug(BOCCHI)
    anki = FakeAnki({100: [f"Surasura::from::{slug}"], 101: [f"Surasura::from::{slug}"]})
    anki.fail_after = 0
    with pytest.raises(ConnectionError):
        tag_names.run(anki, ledger, stores)
    swapped = f"Surasura::sentence::{slug}::s01e04"
    anki.tags[100].append(swapped)
    anki.fail_after = None
    tag_names.run(anki, ledger, stores)
    sentences = {n: [t for t in anki.tags[n] if t.startswith(runfile.SENTENCE_PREFIX)] for n in (100, 101)}
    assert sentences == {100: [swapped], 101: [swapped]}, "101 is episode 4's too: its planned tag goes on"
    assert f"Surasura::first-met::{slug}::s01e01" in anki.tags[100] and tag_names.done(ledger)
    assert not any(t.startswith("Surasura::from::") for n in (100, 101) for t in anki.tags[n])
    assert tag_names.undo(anki, ledger) and swapped in anki.tags[100], "the Undo never takes off the swap's tag"


def test_while_you_review_nothing_is_read_or_written(ledger, stores):
    anki = FakeAnki({100: ["Surasura::from::Bocchi"]})
    anki.review = True
    assert tag_names.run(anki, ledger, stores) is None
    assert anki.calls == [] and tag_names.record(ledger) is None
    assert anki.tags[100] == ["Surasura::from::Bocchi"]


def test_a_new_name_the_card_already_held_is_neither_added_nor_taken_off_by_the_undo(ledger, stores):
    """A card Junban already labelled `up-next` that still carries its old `for` (an older re-order's): the rename
    takes `for` off but never records `up-next` as its own add — so its Undo leaves the label the card had."""
    label = "Surasura::up-next::Frieren"
    anki = FakeAnki({40: ["Surasura::for::Frieren", label, "Surasura::first-met::Frieren::s01e01"]})
    tag_names.run(anki, ledger, stores)
    assert tag_names.record(ledger)["add"] == {"Surasura::sentence::Frieren::s01e01": [40]}
    assert tag_names.undo(anki, ledger) is True
    assert label in anki.tags[40] and "Surasura::for::Frieren" in anki.tags[40]


def test_with_no_old_tag_anywhere_the_rename_is_recorded_done_and_writes_nothing(ledger, stores):
    anki = FakeAnki({1: ["my_own"]})
    assert tag_names.run(anki, ledger, stores) == {"notes": 0, "added": 0, "removed": 0}
    assert not [c for c in anki.calls if c[0] == "tag"] and tag_names.done(ledger)


def test_a_big_collection_is_written_one_request_per_tag_in_chunks(ledger, stores, monkeypatch):
    monkeypatch.setattr(tag_names, "CHUNK", 2)
    anki = FakeAnki({n: ["Surasura::from::Bocchi"] for n in range(1, 6)})
    tag_names.run(anki, ledger, stores)
    tags = [c for c in anki.calls if c[0] == "tag"]
    assert [(len(c[1]), len(c[2].split()), c[3]) for c in tags] == [(2, 2, True), (2, 2, True), (1, 2, True),
                                                                     (2, 1, False), (2, 1, False), (1, 1, False)],         "first-met and sentence go on the same notes: one request a chunk for both; from off: one a chunk"


# --------------------------------------------------------------------------- #
# Its place in Connect's run
# --------------------------------------------------------------------------- #
class _Steps:
    def __init__(self, blocked=None, fail=False):
        self.renamed, self._blocked, self.fail = [], blocked, fail

    def blocked(self, lang, asked=False):
        return self._blocked

    def rename_tags(self, ledger):
        self.renamed.append(ledger)
        if self.fail:
            raise ConnectionError("Anki closed")


def test_the_run_renames_before_its_first_look_unless_anki_is_blocked_or_it_is_done(ledger, monkeypatch):
    monkeypatch.setattr(runner, "_blocked", lambda steps, lang, resume, asked=False: steps._blocked)
    steps = _Steps()
    runner._finish_undos(steps, ledger, "ja")
    assert steps.renamed == [ledger]
    blocked = _Steps(blocked="Anki isn't open")
    runner._finish_undos(blocked, ledger, "ja")
    assert blocked.renamed == []
    failing = _Steps(fail=True)
    runner._finish_undos(failing, ledger, "ja")          # logged, never a reason to stop the run
    assert failing.renamed == [ledger]
    ledger.conn.execute("INSERT INTO meta (key, value) VALUES (?, ?)", (tag_names.RECORD_KEY, '{"state": "done"}'))
    done = _Steps()
    runner._finish_undos(done, ledger, "ja")
    assert done.renamed == [], "done: one ledger read, Anki never asked"
