"""NEEDS-TRUE 3: a *Needs you* card whose answer the library's writer takes goes at the press.

*It has no book* was saved, the bar said so, and the card went on asking *Which book is it?* with its button alive until
the page was gathered again for some other reason: that answer keeps no change to undo, so no new view of the library
follows it. The same for every answer that settles its whole card through the writer (`NeedsYou._give_card`).

What a wrong answer costs: a card that asks what was just answered (pressed again, or taken for broken), or one that
goes though its answer was never kept and comes back unexplained at the next start.
"""
import pytest

from app.qt import strings
from app.services import needs as service
from tests.qt.conftest import wait_until
from tests.qt.test_audiobook_find_window import BOCCHAN, NEKO
from tests.qt.test_needs_you import NeedsWriter, _stones_sheet, button, world  # noqa: F401  (fixtures)

FILES = {"files": ["D:/Audio/01.mp3", "D:/Audio/12.mp3"], "seconds": 33120}
PAIR = {"item_id": 901, "key": "a|b", "title": NEKO, **FILES}
ASKS = {"no_book": {"kind": service.AUDIOBOOK_FIND, "item_id": 901, "title": NEKO, "said_no": BOCCHAN, **FILES},
        "keep_together": {"kind": service.AUDIOBOOK_LINEUP, "book": NEKO, **PAIR},
        "same_book": {"kind": service.AUDIOBOOK_ASK, "book": {"title": BOCCHAN}, **PAIR}}
ASKS.update(separate_them=ASKS["keep_together"], not_book=ASKS["same_book"], its_new=None, this_one=None)
OPS = {"no_book": "audiobook_no_book", "keep_together": "audiobook_keep", "separate_them": "audiobook_separate",
       "same_book": "audiobook_answer", "not_book": "audiobook_answer", "its_new": "its_new", "this_one": "relink"}
NOTHING_TO_UNDO = {"no_book", "keep_together", "same_book", "not_book", "its_new"}
EVERY = pytest.mark.parametrize("action", sorted(OPS))


class Writer(NeedsWriter):
    def audiobook_no_book(self, item_id, label=None):
        return self._put("audiobook_no_book", [item_id], label)

    def audiobook_keep(self, item_id, key, label=None):
        return self._put("audiobook_keep", [item_id], label, key=key)

    def audiobook_separate(self, item_id, key, label=None):
        return self._put("audiobook_separate", [item_id], label, key=key)

    def answer_audiobook(self, item_id, yes, key=None, label=None):
        return self._put("audiobook_answer", [item_id], label, yes=yes, key=key)

    def its_new(self, path, label=None):
        return self._put("its_new", [], label, path=path)


def _card(world, monkeypatch, action):  # noqa: F811
    """The page with the one question `action` answers, its writer holding every command -> (win, writer, page, key, asks)."""
    monkeypatch.setattr("tests.qt.test_needs_you.NeedsWriter", Writer)
    ask = ASKS[action]
    if ask is None:                                     # the rename ask: a gone episode's file under a new name
        from tests.fixtures import window_seed
        gone = next(r for r in window_seed.build().items if r["tier"] == "now" and r["availability"] == "missing")
        ask = {"rel": gone["rel_path"].rsplit("/", 1)[0] + "/[KumoSubs] 改名 - 03 (1080p).srt",
               "candidates": [{"id": gone["id"], "rel_path": gone["rel_path"], "title": gone["title"]}]}
    asks = [ask]
    _seed, win, writer, ny = world(asks=[])
    ny.read_asks = lambda: list(asks)
    before = {e.key for e in ny.entries}
    ny.refresh()
    assert wait_until(lambda: {e.key for e in ny.entries} - before, 10)
    [key] = {e.key for e in ny.entries} - before
    win.show_tab("needs")                               # (a page nobody sees builds no card)
    writer.stuck, writer.nothing = True, {OPS[a] for a in NOTHING_TO_UNDO}
    return win, writer, ny, key, asks


def _idle(ny):
    assert wait_until(lambda: not ny._running and not ny._again, 10)


@EVERY
def test_the_card_goes_at_the_press_and_stays_gone_once_its_answer_is_kept(world, monkeypatch, action):  # noqa: F811
    win, writer, ny, key, asks = _card(world, monkeypatch, action)
    button(ny, key, action).click()
    assert key not in ny.cards.cards, "off the page in the press's frame, its write still held"
    assert [c[0] for c in writer.calls] == [OPS[action]]
    ny.refresh()                                        # a gather meanwhile still reads the question
    _idle(ny)
    assert key not in ny.cards.cards
    asks.clear()                                        # the store keeps the answer
    n = ny.gathers
    writer.free()
    assert wait_until(lambda: ny.gathers > n, 10), "the page is gathered again, though nothing in the library's view moved"
    _idle(ny)
    assert wait_until(lambda: key not in ny._hidden_now, 5) and key not in ny.cards.cards


@EVERY
def test_an_answer_that_was_never_kept_is_asked_again(world, monkeypatch, action):  # noqa: F811
    """The write failed behind the press (its why in the bar): the store still asks, so the card is back."""
    win, writer, ny, key, asks = _card(world, monkeypatch, action)
    writer.nothing = set(OPS.values())
    button(ny, key, action).click()
    assert key not in ny.cards.cards
    writer.free()
    assert wait_until(lambda: key in ny.cards.cards, 10)
    assert button(ny, key, action).isEnabled()


@EVERY
def test_a_library_that_takes_no_write_keeps_its_card_and_says_so(world, monkeypatch, action):  # noqa: F811
    win, writer, ny, key, asks = _card(world, monkeypatch, action)
    said = []
    win.say = said.append
    writer.writable, writer.why = False, "read-only"
    button(ny, key, action).click()
    assert key in ny.cards.cards and writer.calls == []
    assert said == [strings.DRAG_REFUSED.format(reason=strings.store_reason("read-only"))]


def test_a_card_is_back_when_the_writer_refuses_the_command_itself(world, monkeypatch):  # noqa: F811
    win, writer, ny, key, asks = _card(world, monkeypatch, "no_book")
    monkeypatch.setattr(Writer, "audiobook_no_book", lambda self, item_id, label=None: None)
    said = []
    win.say = said.append
    button(ny, key, "no_book").click()
    assert key in ny.cards.cards and strings.NEEDS_NO_BOOK not in said


def test_separate_thems_undo_asks_again(world, monkeypatch):  # noqa: F811
    win, writer, ny, key, asks = _card(world, monkeypatch, "separate_them")
    [ask] = asks
    button(ny, key, "separate_them").click()
    asks.clear()
    writer.free()
    assert wait_until(lambda: writer.saved and key not in ny._hidden_now, 10)
    _idle(ny)
    asks.append(ask)
    win.toasts.card.buttons[0].click()
    assert wait_until(lambda: key in ny.cards.cards, 10)


# --- *Try again* on a ⇄ that failed ----------------------------------------------------------------------------------- #
@pytest.mark.parametrize("swap", [True, False])
def test_try_again_sends_a_failed_swap_again_and_a_failed_episode_as_before(world, swap):  # noqa: F811
    # why: a ⇄'s *Try again* asked for its whole episode's cards
    got, hooked, said = [], [], []
    connect = {"jobs": [], "gaps": [], "needs": [{"id": 12, "kind": "mine-failed", "item": 4, "seen_at": None, "swap": swap,
                                                  "say": "夜市 第3集: ⇄ 「味」's new sentence couldn't be made, tried twice.",
                                                  "at": "2026-12-28T09:00:00Z"}]}
    _seed, win, _writer, ny = world(connect=connect, connect_calls={
        "swap_again": lambda *a: got.append(a) or len(got) < 3, "kick": lambda settings: got.append("kick")})
    ny.hooks["try_again"] = hooked.append
    ny.rewire()
    entry = next(e for e in ny.entries if (e.data or {}).get("need_id") == 12)
    win.say, win.mine.off = said.append, None
    button(ny, entry.key, "try_again").click()
    if not swap:
        assert hooked == [entry] and got == []
        return
    assert wait_until(lambda: said == [strings.NEEDS_SWAP_AGAIN], 5)
    assert got == [(ny.language, 12), "kick"] and hooked == [] and entry.key in ny.cards.cards, "its line stays till it ends"
    button(ny, entry.key, "try_again").click()          # nothing left to ask for: said, Connect not woken for it
    assert wait_until(lambda: len(said) == 2, 5) and said[1] == strings.MINE_NOTHING and got[2:] == [(ny.language, 12)]


@pytest.mark.parametrize("why", ["off", "paused"])
def test_try_again_on_a_failed_swap_says_when_connect_cant_go_on(world, why):  # noqa: F811
    connect = {"jobs": [], "gaps": [], "needs": [{"id": 12, "kind": "mine-failed", "item": 4, "seen_at": None, "swap": True,
                                                  "say": "x", "at": "2026-12-28T09:00:00Z"}]}
    got, said = [], []
    _seed, win, _writer, ny = world(connect=connect, connect_calls={
        "swap_again": lambda *a: got.append(a) or True, "kick": lambda settings: None})
    win.say = said.append
    entry = next(e for e in ny.entries if (e.data or {}).get("need_id") == 12)
    if why == "off":
        win.mine.off = "Connect is off"
        ny._swap_again(entry)
        assert said == ["Connect is off"] and got == []
        return
    win.mine.off, win.services.paused = None, frozenset({"miner"})
    ny._swap_again(entry)
    assert wait_until(lambda: said, 5)
    assert said == [strings.PAUSED_WAITS.format(what=strings.MINE_WAITS, circle="Anki Miner")] and len(got) == 1
