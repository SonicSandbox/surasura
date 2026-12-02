"""M-W2: what a stone (an episode marked watched) does to a learner's Anki cards, through the window's re-order host
and Junban, on real Generates (W-1 scope §4–§5; drill A2's steps 3–5 on fakes; the DevTest half is drill A3's step 5,
`tests/connect/live_order_drill.py`).

On RP-2's Japanese library (tests/plan_file_cases.py: twelve files of real text across NOW, Soon and 6+ Months), 順's
actions on (tag + suspend, as Sonic runs them) and a fake AnkiConnect holding a card for 40 listed words plus the words
one NOW episode holds alone. No new Junban code: a word the stone takes off the list goes to "Cards not on your list"
exactly as a Finished show's does. What these prove, Connect on and off:

  - mark → the episode's own words' cards are tagged `Surasura::later` and suspended at once (Haya-W: the re-plan),
    the rest in list order — and still so after the Generate the mark asks for;
  - un-mark → Generate → those cards are unsuspended, the tag comes off, and every listed card is in list order;
  - *Undo the last reorder* right after the stone's re-order puts every card's due, suspended state and tag back;
  - a word the episode shares with a file still counted keeps its card on the list, unsuspended;
  - a pinned episode's cards (*Study its cards first*) stay, stone or not: the pin is the later click;
  - an empty list (every file watched, or every file Finished) puts no card away and says so (Sonic, M-W2-1).

What a wrong answer would cost a learner: cards suspended for good after a stone and its Undo, or a pinned show's cards
hidden by a watched mark.
"""
import os

import pytest

pytest.importorskip("modules.junban")

from modules.junban import reposition  # noqa: E402
from modules.junban.tests.test_reposition import _patched  # noqa: E402
from tests.test_replan_preview import _generate, _host, _list_words, _settings_file, _word_cards, lib  # noqa: E402,F401
from tests.test_replan_preview_watched import ACTING, _acting, _job, _suspended, _window  # noqa: E402

LATER = "Surasura::later"


def _tags(fake, card_id):
    return set(fake.notes[fake.cards[card_id]["note"]].get("tags") or [])


def _state(fake):
    """Every card's (due, queue) and its note's tags: what Undo must put back. The `Surasura::up-next::<show>` label and
    the journey's ✦ ⚖ 📖 marks (`Surasura::☆ / ::⚖ / ::文`, MARKERS-ON) are left out: they describe the order and the
    words as they stand, and the next re-order sets them (`modules/junban/show_tags.py`, `touchup.plan_markers`: "Not
    an undo matter")."""
    from modules.junban import touchup
    marks = {touchup.marker_tag(touchup.MARKER_PARENT, marker) for marker in touchup.MARKERS}
    return {card_id: (card["due"], card["queue"],
                      tuple(sorted(t for t in _tags(fake, card_id)
                                   if not t.startswith(("Surasura::up-next::", "Surasura::for::")) and t not in marks)))
            for card_id, card in fake.cards.items()}


def _in_list_order(fake, root):
    """True when the listed, unsuspended new cards sorted (due, cardId) follow the list's own order (each word at the
    row where it is first met)."""
    rank = {word: i for i, word in enumerate(_list_words(root))}
    word_of = {cid: next(iter(fake.notes[c["note"]]["fields"].values()))["value"] for cid, c in fake.cards.items()}
    queue = sorted((c for c in fake.cards.values() if c["queue"] == 0 and word_of[c["cardId"]] in rank),
                   key=lambda c: (c["due"], c["cardId"]))
    ranks = [rank[word_of[c["cardId"]]] for c in queue]
    return ranks == sorted(ranks)


def _mark_and_generate(root, store, fake, host, episode, on=True, between=None):
    """A stone re-orders Anki at once (Haya-W: the plan's re-plan), then its Generate's re-order; an un-marking after
    that Generate (the new plan has no line for the episode) writes only after its own Generate. `between()`: checked
    after the at-once job, before the Generate — what a learner sees for those seconds or minutes."""
    store.set_watched([episode], on)
    written = _job(fake, host)
    if on:
        assert written, "a stone re-orders Anki at once"
    else:
        assert written == [], "un-marking after the stone's Generate writes only after its own Generate"
    if between is not None:
        between()
    _generate(root)
    return _job(fake, host, "generate")


# Chinese too (the lead's end-to-end check, 9b), Connect on: a stone on a Chinese episode parks its words' cards
@pytest.mark.parametrize("lib, connect_on", [("ja", True), ("ja", False), ("zh", True)], indirect=["lib"],
                         ids=["connect-on", "connect-off", "zh-connect-on"])
def test_a_stone_parks_its_own_words_cards_and_un_marking_brings_them_back_in_list_order(lib, monkeypatch,
                                                                                         connect_on):
    root, store = lib
    episode, own, fake = _acting(root, store, monkeypatch)
    _settings_file(root, **dict(ACTING, connect_enabled=connect_on))
    host, _lines = _host(generate=lambda reason: None)
    with _patched(fake):
        host._job("catch-up")
        assert _in_list_order(fake, root)
        _mark_and_generate(root, store, fake, host, episode,
                           between=lambda: _suspended(fake, own) == set(own) or pytest.fail("not parked at once"))
        assert _suspended(fake, own) == set(own)
        assert all(LATER in _tags(fake, card_id) for card_id in own), "not on your list: the later tag on"
        assert _in_list_order(fake, root), "the cards still listed keep the list's order"
        _mark_and_generate(root, store, fake, host, episode, on=False)
    assert not _suspended(fake, own), "un-marked: the cards are back, Connect on or off"
    assert not [card_id for card_id in own if LATER in _tags(fake, card_id)], "and their later tag is off"
    assert _in_list_order(fake, root), "every listed card, the returned ones included, in the list's order"


def test_undo_the_last_reorder_puts_back_every_due_suspend_and_tag_the_stone_changed(lib, monkeypatch):
    # the audit's worry (Area 2 (d)3): an earlier suspend run left only 142 of ~287 cards restorable
    root, store = lib
    episode, own, fake = _acting(root, store, monkeypatch)
    host, _lines = _host(generate=lambda reason: None)
    with _patched(fake):
        host._job("catch-up")
        store.set_watched([episode])
        _job(fake, host)
        _generate(root)
        before = _state(fake)
        _job(fake, host, "generate")
        assert _suspended(fake, own) == set(own)
        restored = reposition.restore(host._settings())
    assert restored["ok"], restored["problems"]
    assert _state(fake) == before, "every card's due, suspended state and tag as before the stone's re-order"


def test_a_word_the_episode_shares_with_a_counted_file_keeps_its_card_on_the_list(lib, monkeypatch):
    root, store = lib
    episode, own, fake = _acting(root, store, monkeypatch)
    host, _lines = _host(generate=lambda reason: None)
    path = store.item(episode)["rel_path"]
    with open(os.path.join(root, "data", "ja", path), encoding="utf-8") as f:
        text = f.read()
    from tests.test_replan_preview_watched import _episode_with_its_own_words
    alone = set(_episode_with_its_own_words(store)[1])
    early = _word_cards(fake, [w for w in _window(root) if w in text and w not in alone])

    def kept():
        assert early and not _suspended(fake, early), "a word still counted elsewhere keeps its card (at once too)"
    with _patched(fake):
        host._job("catch-up")
        _mark_and_generate(root, store, fake, host, episode, between=kept)
    shared = [word for word in _window(root) if word in text]
    assert shared, "RP-2's episode shares listed words with other files"
    cards = _word_cards(fake, shared)
    assert cards and not _suspended(fake, cards), "a word still counted elsewhere keeps its card"
    assert not [card_id for card_id in cards if LATER in _tags(fake, card_id)]
    assert _in_list_order(fake, root)


def test_a_word_below_the_lists_cut_off_in_a_counted_file_is_never_parked_by_a_stone(lib, monkeypatch):
    # A card the library map places (a word the list cut off, Junban's "library" tier — Kyou-MO: Surasura's cards with
    # *Cards for every new word* on) is placed with the list, never "not on your list" (`unlisted.PLACED_WITH_LIST`):
    # a stone on another episode must leave it be.
    from modules.junban import connect
    from app import anki_match
    from tests.test_replan_preview_watched import ParkingCollection, _episode_with_its_own_words
    from tests.test_replan_preview import ACTIONS, DECK
    from modules.junban.tests.test_reposition import _collection
    root, store = lib
    monkeypatch.setattr(connect, "UNATTENDED_SUSPEND", True)
    _settings_file(root, **dict(ACTING, connect_every_word=True))
    episode, own = _episode_with_its_own_words(store)
    with open(os.path.join(root, "data", "ja", store.item(episode)["rel_path"]), encoding="utf-8") as f:
        text = f.read()
    listed = set(_list_words(root))
    library = anki_match.load_library(os.path.join(root, "results", "library_frequency.json"), "ja")
    below = next(k for k in sorted(library) if len(k) > 1 and k not in listed and k not in text)
    words = list(dict.fromkeys(_window(root) + own + [below]))
    cards, notes, _ = _collection(words, dues=list(range(3000 + len(words) - 1, 2999, -1)), deck=DECK)
    for note in notes:                          # `below`'s card is Surasura's (Kyou-MO: the library map places those)
        if note["fields"]["Expression"]["value"] == below:
            note["tags"] = ["surasura::connect::job-20261121-1"]
    fake = ParkingCollection(cards, notes, actions=ACTIONS)
    host, _lines = _host(generate=lambda reason: None)
    with _patched(fake):
        host._job("catch-up")
        assert not _suspended(fake, _word_cards(fake, [below])), "the library map places it"

        # Kyou-MO: the stone's own words are your cards past the list — set aside at the first catch-up already
        # (*Mixed in* for your own cards is gone), so the stone has nothing more to write; the claim left is the
        # library-placed card's: never parked, at once or after the Generate
        store.set_watched([episode], True)
        _job(fake, host)
        assert not _suspended(fake, _word_cards(fake, [below])), f"{below}: parked by the at-once re-plan"
        _generate(root)
        _job(fake, host, "generate")
    assert _suspended(fake, _word_cards(fake, own)) == set(_word_cards(fake, own)), "the stone parked its own words"
    card = _word_cards(fake, [below])
    assert card and not _suspended(fake, card), f"{below}: placed by the library map, never parked"
    assert LATER not in _tags(fake, card[0])


def test_a_pinned_episode_keeps_its_cards_when_it_is_marked_watched(lib, monkeypatch):
    # W-1 scope §4: a *Study its cards first* item's cards are never "not on your list" — pin, then watch: the pin wins
    root, store = lib
    episode, own, fake = _acting(root, store, monkeypatch)
    notes = sorted({fake.cards[card_id]["note"] for card_id in own})
    with store._writing():
        store.conn.executemany("INSERT INTO anki_links (item_id, note_id, source, linked_at) VALUES (?, ?, ?, ?)",
                               [(episode, note, "anki_miner", "2026-10-23T20:00:00Z") for note in notes])
    host, _lines = _host(generate=lambda reason: None)
    with _patched(fake):
        host._job("catch-up")
        store.pin([episode])
        _job(fake, host)

        def stays():
            assert not _suspended(fake, own), "the pinned episode's cards stay at the stone's own re-order too"
        _mark_and_generate(root, store, fake, host, episode, between=stays)
    assert not _suspended(fake, own), "the pinned episode's cards stay"
    assert not [card_id for card_id in own if LATER in _tags(fake, card_id)]


@pytest.mark.parametrize("how", ["watched", "finished"])
def test_an_empty_list_puts_no_card_away_and_says_so(lib, monkeypatch, how):
    # Sonic (2026-10-23, M-W2-1): an empty list puts nothing away. Every file watched, or every file Finished, leaves
    # nothing that counts: Junban leaves Anki's cards as they are and says so — one rule for both. (One show watched
    # or Finished still puts its words' cards away: the tests above.)
    root, store = lib
    _episode, _own, fake = _acting(root, store, monkeypatch)
    host, lines = _host(generate=lambda reason: None)
    everything = [i for tier in ("now", "soon", "goal") for i in store.ids(tier)]
    with _patched(fake):
        host._job("catch-up")
        before = _state(fake)
        if how == "watched":
            store.set_watched(everything)
            assert _job(fake, host) == [], "the marks write nothing before their Generate"
            _generate(root)
            written = _job(fake, host, "generate")
        else:
            store.finish(everything)
            assert _job(fake, host) == [], "Finished writes nothing before its Generate (W-1b: set aside too)"
            _generate(root)
            written = _job(fake, host, "generate")
    assert written == [], "an empty list writes nothing to Anki: no position, tag or suspend"
    assert _state(fake) == before
    # The empty list's line is the last word: after a Finish the re-order's "then Generate" line must not cover it.
    assert lines and lines[-1] == reposition.EMPTY_LIST, lines[-3:]


def test_the_junban_verbs_answer_names_an_empty_list(monkeypatch):
    # M-W2-1 review #5: a dry run on an empty list answered `moves 0` with every card "unchanged" — Connect couldn't tell
    # it from an order already in place; the answer now carries `empty_list` (an added key)
    from types import SimpleNamespace

    from app import anki_connect
    from app.cli import verbs
    monkeypatch.setattr(anki_connect, "probe", lambda url: {"ok": True})
    fake = SimpleNamespace(_url=lambda s: "http://127.0.0.1:8765", AnkiError=RuntimeError,
                           dry_run=lambda s, job=None, unattended=False: (
                               [], {"empty_list": True, "total": 5, "unmatched": 0, "decks": ["日本語"]}))
    answer, _stats = verbs._junban_dry_run("ja", {}, fake)
    assert answer["empty_list"] is True and answer["moves"] == 0
    fake.dry_run = lambda s, job=None, unattended=False: ([], {"total": 5, "unmatched": 0, "decks": ["日本語"]})
    assert "empty_list" not in verbs._junban_dry_run("ja", {}, fake)[0], "an order in place says nothing more"


# J-STONES (journey v3 SPEC §2.1): pre-studied is not watched — its words and cards stay in the study order. The
# journey's mark (a status write, `state_version` only) asks no re-order at once and parks no card; its episode's
# own words' cards stay unsuspended and in list order through its Generate, Japanese and Chinese alike.
@pytest.mark.parametrize("lib", ["ja", "zh"], indirect=True)
def test_a_pre_studied_episode_parks_no_card_and_keeps_every_card_in_list_order(lib, monkeypatch):
    root, store = lib
    episode, own, fake = _acting(root, store, monkeypatch)
    host, _lines = _host(generate=lambda reason: None)
    with _patched(fake):
        host._job("catch-up")
        before = _state(fake)
        assert store.set_prestudied([episode], True, "press") is not None
        assert _job(fake, host) == [], "no re-order at once: nothing the order reads moved"
        assert _state(fake) == before
        _generate(root)
        _job(fake, host, "generate")
    assert not _suspended(fake, own), "its words' cards stay in the study order"
    assert not [card_id for card_id in own if LATER in _tags(fake, card_id)]
    assert _in_list_order(fake, root)
    assert store.prestudied_marks([episode]), "and the mark is kept"
