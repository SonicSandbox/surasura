"""PRESTUDY-SHOW: what became of an episode's words, on the journey's end card — how many cards were made, when Anki
shows them (its own limit and the order 順 left), and each word with no card and why.

A learner pre-studied rounds, reviewed in Anki and thought words were lost: their cards stood behind the day's limit,
and two had none for a reason said nowhere near. What a wrong answer costs: a card promised sooner than it comes, a
word that silently has none, or a "waiting" word whose card is there. The store, the ledger and 順's record are real
files; Anki is never asked (any request fails the test). Real words of Test Resources' lines, ja and zh.
"""
import json
import os
import time

import pytest

from app import anki_connect, door
from app.connect import door_routes, feed, ledger as L, library
from app.connect.ledger import Ledger
from app.services import journey_door
from modules.junban import undo
from tests import connect_helpers as c

# (made, made, made from the next episode, left out by the pick, nothing said of it)
WORDS = {"ja": ["腰かける", "台座", "胴体", "案の定", "石畳"], "zh": ["频道", "夜市", "牛肉面", "味道", "老板"]}


@pytest.fixture(autouse=True)
def no_anki(monkeypatch):
    def asked(*a, **k):
        raise AssertionError("the page's path asked Anki")
    monkeypatch.setattr(anki_connect, "invoke", asked)
    monkeypatch.setattr(anki_connect, "multi", asked)


def _episode(lang, mined=True):
    """Two episodes: the first mined with two cards (notes 101, 102) and one word left out; the third word's card is
    from the second -> (the first's id, its words)."""
    words = WORDS[lang]
    c.library(lang)
    with c.store(lang) as s:
        a, b = s.ids("now")[:2]
        if mined:
            library.record_batch(s, a, {words[0]: [101], words[1]: [102]}, "2026-12-20T21:56:37Z", batch="t-1")
            library.record_batch(s, b, {words[2]: [201]}, "2026-12-20T21:50:00Z", batch="t-2")
    if mined:
        with Ledger() as ledger, ledger.transaction():
            job = ledger.queue(lang, a, "user", None, store_id="s1")
            ledger.conn.execute("UPDATE jobs SET picked = ? WHERE id = ?", (json.dumps(
                {"words": [], "left": [{"word": words[3], "reading": "", "why": L.LEFT_NOT_I1}]}), job))
            ledger.set_state(job, "done")
    return a, words


def _ask(lang, item, words):
    return door_routes.episode_cards({"lang": lang, "id": item, "words": words}, journey_door.App())


@pytest.mark.parametrize("lang", ["ja", "zh"])
def test_each_word_of_the_episode_is_a_card_with_its_day_or_has_its_reason(lang):
    item, words = _episode(lang)
    # 25 a day: 101 stands 19th (today or tomorrow), 102 51st (within 3 days)
    order = list(range(1000, 1018)) + [101] + list(range(2000, 2031)) + [102, 201]
    undo.save_helpers(lang, {}, "plan", [{"per_day": 25, "notes": order}])
    got = _ask(lang, item, words)
    assert got["cards"] == {words[0]: 1, words[1]: 3}
    assert got["queue"] == {"limit": 25, "ahead": 18}
    assert list(got["other"]) == [words[2]] and got["other"][words[2]].startswith("its card is from ")
    assert got["left"] == {words[3]: L.LEFT_NOT_I1}
    assert got["wait"] == door_routes.CARDS_REST and got["open"] is False      # the last word: mined, nothing said of it
    assert got["coming"] is False and got["off"] is False


@pytest.mark.parametrize("lang", ["ja", "zh"])
def test_a_word_says_it_waits_only_while_its_card_really_comes_by_itself(lang):
    # why: "waiting" on a word that never gets a card leaves the learner as blind as saying nothing
    from app.connect import level
    item, words = _episode(lang)
    whys = [L.LEFT_NOT_I1, L.LEFT_LINE_TAKEN, L.LEFT_CHOSEN, L.LEFT_ELSEWHERE, L.LEFT_WAITS, L.LEFT_WHY["no_definition"]]
    names = [f"{words[4]}{n}" for n in range(len(whys))]
    left = dict(zip(names, whys))
    waits, again = door_routes._still_to_come(left, {"in_learning_order": 1})
    assert set(waits) == set(names[:5]) and set(again) == {names[0], names[1], names[4]}
    gone = {"in_learning_order": 0}                             # out of the order: `level.relook` never looks at it
    assert not level.wants(gone)
    assert door_routes._still_to_come(left, gone) == ([names[4], names[2], names[3]], [names[4]])
    got = _ask(lang, item, words)
    assert got["waits"] == got["again"] == [words[3]]           # the round's own left-out word: looked at again


def _known(lang, *words):
    """The known words as the last Generate or indexer run left them in the token store: what the ✓ chip counts by."""
    from app import token_index
    with token_index.open_store(lang) as s:
        s.set_cached_known("sig", [], words)
        s.conn.commit()


@pytest.mark.parametrize("lang", ["ja", "zh"])
def test_a_card_whose_word_is_learned_is_no_card_still_to_come(lang):
    # why: 11 cards, ten learned, read "11 cards made · in about 3 days": only the one left comes then
    item, words = _episode(lang)
    undo.save_helpers(lang, {}, "plan", [{"per_day": 25, "notes": [101] + list(range(2000, 2050)) + [102]}])
    assert _ask(lang, item, words)["learned"] is None               # never read yet: not "none learned"
    _known(lang)
    got = _ask(lang, item, words)
    assert got["learned"] == [] and got["queue"] == {"limit": 25, "ahead": 0}
    _known(lang, words[0], words[2])                                # (words[2]: its card is another episode's)
    got = _ask(lang, item, words)
    assert got["learned"] == [words[0]] and got["cards"] == {words[0]: None, words[1]: 3}
    assert got["queue"] == {"limit": 25, "ahead": 51}, "counted to the first card left, never to a learned one's"
    _known(lang, *words)
    got = _ask(lang, item, words)
    assert sorted(got["learned"]) == sorted(words[:2]) and got["queue"] is None
    assert got["cards"] == dict.fromkeys(words[:2])                 # a day with no queue breaks a page drawn before


def test_known_words_that_wont_read_are_not_known_never_none_learned(monkeypatch):
    from app import token_index
    item, words = _episode("ja")
    _known("ja", words[0])

    class Broken:
        def get_meta(self, key):
            raise OSError("locked")

        def close(self):
            closed.append(1)
    closed = []
    monkeypatch.setattr(token_index, "open_reader", lambda lang: Broken())
    got = _ask("ja", item, words)
    assert got["learned"] is None and set(got["cards"]) == set(words[:2]) and closed == [1]


def test_the_days_are_the_limits_own_and_a_limit_of_none_promises_nothing():
    made = {"腰かける": [101], "台座": [102]}

    def days(limit, notes):
        undo.save_helpers("ja", {}, "plan", [{"per_day": limit, "notes": notes}])
        return door_routes._new_days("ja", made)
    # the boundary: the 10th of 10 a day is of the first day's cards, the 11th isn't
    assert days(10, list(range(1, 10)) + [101, 102]) == ({"腰かける": 1, "台座": 2}, {"limit": 10, "ahead": 9})
    assert days(0, [101, 102]) == ({"腰かける": None, "台座": None}, {"limit": 0, "ahead": 0})
    assert days(10, [5, 102]) == ({"腰かける": None, "台座": 1}, {"limit": 10, "ahead": 1})      # 101: no longer new
    assert days(10, [5, 6]) == ({"腰かける": None, "台座": None}, None)


def test_yesterdays_order_or_none_says_no_day(monkeypatch):
    item, words = _episode("ja")
    assert _ask("ja", item, words)["queue"] is None                            # 順 never ran: the count alone
    undo.save_helpers("ja", {}, "plan", [{"per_day": 25, "notes": [101, 102]}])
    assert undo.load_queue("ja") == [(25, [101, 102])]
    assert undo.load_queue("ja", now=time.time() + 86400) is None              # a day's reviews since: not true any more
    for text in ("{half", '{"queue": []}', '{"queue": {"at": "x", "decks": []}}', '{"queue": {"at": 1e30, "decks": []}}'):
        with open(undo.helpers_path("ja"), "w", encoding="utf-8") as f:
            f.write(text)
        assert undo.load_queue("ja") is None, text
    got = _ask("ja", item, words)
    assert got["cards"] == {words[0]: None, words[1]: None} and got["queue"] is None


def test_an_episode_still_to_be_made_says_what_it_waits_for(monkeypatch):
    from app.connect import runner
    item, words = _episode("ja", mined=False)
    got = _ask("ja", item, words)
    assert got["wait"] == door_routes.CARDS_NOT_IN_LINE and got["coming"] is True and got["open"] is True
    with Ledger() as ledger, ledger.transaction():
        job = ledger.queue("ja", item, "user", None, store_id="s1")
        ledger.conn.execute("UPDATE jobs SET reason = ? WHERE id = ?", (runner.NOT_PRESTUDIED, job))
    got = _ask("ja", item, words)
    assert got["cards"] == {} and got["wait"] == runner.NOT_PRESTUDIED and got["open"] is True
    with c.store() as s:                    # marked just now, Connect not looked yet: never "until you pre-study it"
        s.set_prestudied([item], True, "end")
    assert _ask("ja", item, words)["wait"] == feed.NEXT_LOOK


@pytest.mark.parametrize("lang", ["ja", "zh"])
def test_while_its_cards_are_to_come_the_page_is_told_to_ask_again(monkeypatch, lang):
    # why: he reaches the end card, which marks it; Connect queues it seconds later. The page asked once, was told not to
    # ask again, and "0 cards made · 3 waiting" stood there while its cards were in Anki
    item, words = _episode(lang, mined=False)
    assert _ask(lang, item, words)["open"] is True, "no job of it yet"
    with monkeypatch.context() as m:
        from app.connect import status
        m.setattr(status, "read", lambda *a, **k: 1 / 0)
        m.setattr(status, "stamp", lambda *a, **k: 1 / 0)
        got = _ask(lang, item, words)
        assert got["wait"] == feed.UNREADABLE and got["coming"] is True and got["open"] is True, "a moment's trouble"
    with Ledger() as ledger, ledger.transaction():
        job = ledger.queue(lang, item, "user", None, store_id="s1")
    assert _ask(lang, item, words)["open"] is True
    with c.store(lang) as s:
        library.record_batch(s, item, {words[0]: [101]}, "2026-12-20T21:56:37Z", batch="t-1")
        s.receipt(item, "2026-12-20T21:56:37Z")
    with Ledger() as ledger:
        ledger.set_state(job, "done")
    got = _ask(lang, item, words)
    assert list(got["cards"]) == [words[0]] and got["open"] is got["coming"] is False, "made: nothing asks for more"


@pytest.mark.parametrize("lang", ["ja", "zh"])
def test_an_episode_whose_own_mining_is_owed_still_waits_for_its_cards(lang):
    # one moved word's job on it ended, its own mining is queued at Connect's next look: asked just between the two, its
    # cards are still to come
    from app.connect import level
    item, words = _episode(lang, mined=False)
    with Ledger() as ledger, ledger.transaction():
        job = ledger.queue_level(lang, item, [(words[3], "")], source=level.BEST, store_id="s1")
        assert ledger.queue(lang, item, "user", None, store_id="s1") is None, "precondition: refused, so owed"
        ledger.set_state(job, "done")
    with Ledger() as ledger:
        assert item in ledger.owed(lang)
    got = _ask(lang, item, words)
    assert (got["wait"], got["coming"], got["open"]) == (door_routes.CARDS_NOT_IN_LINE, True, True)


@pytest.mark.parametrize("lang", ["ja", "zh"])
def test_a_mined_episode_marked_now_waits_for_its_new_words_cards_until_connect_has_looked(monkeypatch, lang):
    # why: mined before, its list has new words and he marks it (MINE-STUDIED): their cards come, and until Connect's
    # look the end card said "no card was made from it", for good
    from app import settings_manager
    item, words = _episode(lang)
    with c.store(lang) as s:
        s.receipt(item, "2026-12-20T21:56:37Z")
    with Ledger() as ledger, ledger.transaction():
        ledger.record_marks(lang, {})
    now = dict(settings_manager.load_settings())
    monkeypatch.setattr(settings_manager, "load_settings", lambda *a, **k: dict(now))

    def said():
        got = _ask(lang, item, words)
        return got["wait"], got["coming"], got["open"]
    rest = (door_routes.CARDS_REST, False, False)
    now["connect_prestudied_only"] = True
    assert said() == rest, "not marked"
    with c.store(lang) as s:
        s.set_prestudied([item], True, "end")
        at = s.prestudied_marks([item])[item]
    assert said() == (feed.NEXT_LOOK, True, True)
    now["connect_prestudied_only"] = False
    assert said() == rest, "off: a mark asks for no cards"
    now["connect_prestudied_only"] = True
    for column, value, back in (("watched", 1, 0), ("in_learning_order", 0, 1), ("availability", "missing", "available"),
                                ("tier", "graduated", "now")):
        with c.store(lang) as s, s._writing():      # (watched, out of the order, gone from the disk, Finished: none asked)
            s.conn.execute(f"UPDATE items SET {column} = ? WHERE id = ?", (value, item))
        assert said() == rest, column
        with c.store(lang) as s, s._writing():
            s.conn.execute(f"UPDATE items SET {column} = ? WHERE id = ?", (back, item))
    assert said() == (feed.NEXT_LOOK, True, True)
    with Ledger() as ledger, ledger.transaction():
        ledger.record_marks(lang, {item: at})
    assert said() == rest, "Connect has looked and nothing of it is in line"


def test_cards_off_says_so_and_bad_asks_are_refused():
    c.library("ja", connect=False)
    with c.store() as s:
        item = s.ids("now")[0]
    got = _ask("ja", item, WORDS["ja"])
    assert got["wait"] == feed.OFF_CONNECT and got["open"] is False and got["off"] is True
    for body in ({"id": True}, {"id": item, "words": "台座"}, {"id": item, "words": [1]}, {"id": 0, "words": []}):
        with pytest.raises(door.RouteError):
            door_routes.episode_cards({"lang": "ja", **body}, None)
    with pytest.raises(door.RouteError) as gone:
        _ask("ja", 999999, [])
    assert gone.value.kind == "gone"
    assert "episode/cards" in journey_door.hello({"lang": "ja"}, journey_door.App())["routes"]


@pytest.mark.parametrize("lang", ["ja", "zh"])
@pytest.mark.parametrize("table", ["jobs", "outcomes", "swaps"])
def test_connects_records_started_anew_never_say_a_made_card_is_missing(monkeypatch, lang, table):
    # why: Connect sets a damaged ledger aside and starts a new one (LEDGER-ASIDE); the cards are in Anki all the same
    from app.connect import ledger_aside, level, swap
    from tests.connect.test_ledger_aside import _smash
    item, words = _episode(lang)
    with Ledger() as ledger:                # ... and a word left to the sentence chosen for it, its ask still open
        swap.ensure(ledger)
        with ledger.transaction():
            ledger.conn.execute("UPDATE jobs SET picked = ? WHERE item_id = ?", (json.dumps({"words": [], "left": [
                {"word": words[4], "reading": "", "why": L.LEFT_CHOSEN, "needs": [L.NEEDS_NO_ASK]}]}), item))
            ledger.conn.execute(
                "INSERT INTO swaps (language, word, by, state, line_id, at, updated_at) VALUES (?, ?, ?, 'asked', ?, "
                "'2026-12-20T10:00:00Z', '2026-12-20T10:00:00Z')", (lang, words[4], swap.BY_JOURNEY, f"{item}:1000"))
        assert swap.asked_words(ledger, lang) >= {words[4]}
    before = _ask(lang, item, words)
    assert list(before["left"]) == before["waits"] == [words[4]]
    _smash(table)
    assert table in ledger_aside.heal([lang])["lost"]
    got = _ask(lang, item, words)
    assert set(got["cards"]) == {words[0], words[1]} and list(got["other"]) == [words[2]]
    assert not set(got["left"]) & {words[0], words[1], words[2]}
    if table == "jobs":                     # the reasons went with them: mined, nothing said of the others, no promise
        assert got["left"] == {} and got["wait"] == door_routes.CARDS_REST and got["coming"] is False
        return
    assert got["left"] == before["left"] and got["waits"] == [words[4]]
    with Ledger() as ledger, c.store(lang) as s:
        assert bool(swap.asked_words(ledger, lang)) is (table == "outcomes")
        monkeypatch.setattr(s, "journey_pending", lambda: False)     # (the last Generate read the order as it is)
        queued = level.relook(s, lang, ledger, {(words[4], ""): 0}, "a new look",
                              lambda: ((lambda key: False), (lambda key: False), False))
    assert queued == ([item] if table == "swaps" else []), "its ask lost: the episode's own job makes its card, as said"
