"""AWAY-SAYS: after *Suspend* of earlier swaps' older cards, its *Older cards suspended · Undo all* stands, and a swap
told long ago is never told again.

A swap's news is its being made, told once. Its record is written again later — the older card put away (`took`), its
tag, another swap's Undo handing it a card — and each of those once renewed the time the news goes by: the old swaps were
announced anew over *Undo all*, and the *Undo* in its place deleted their new cards.

What a wrong answer would cost a learner: cards deleted by a press that said it would bring cards back, and the older
ones suspended with no way back. The real ledger, the real seen file, the real window and its toast; Anki is the
swap tests' stand-in. Real ja / zh words.
"""
import json
import threading

import pytest

pytest.importorskip("PyQt6")

from app import anki_connect, locks
from app.connect import swap, tidy
from app.connect.ledger import Ledger
from app.qt import strings
from app.qt.needs import NeedsYou
from app.services import needs as service
from tests.connect.test_swap_keep import Anki as KeepAnki
from tests.qt.conftest import wait_until
from tests.qt.test_drag import open_window  # noqa: F401
from tests.qt.test_needs_swaps_card import WORDS, world  # noqa: F401  (fixture)
from tests.qt.test_needs_you import _stones_sheet, button, closed, entry_of, settle  # noqa: F401  (fixtures)

LANGS = pytest.mark.parametrize("language", ["ja", "zh"])
ASKED, MADE, LATER = "2026-12-10T09:00:00Z", "2026-12-10T09:05:00Z", "2026-12-20T08:00:00Z"
N = 3


class Anki(KeepAnki):
    """Each of the N words' old card and new card, both in reviews. `refuse`: raised once by the next unsuspend;
    `hold`: an unsuspend waits for it."""

    def __init__(self):
        super().__init__()
        self.refuse, self.hold = None, None
        for k in range(N):
            for note in (900 + k, 950 + k):
                self.notes_[note] = {"noteId": note, "modelName": "Lapis", "tags": [], "cards": [note * 10], "fields": {}}
                self.cards_[note * 10] = {"cardId": note * 10, "note": note, "queue": 2, "type": 2, "flags": 0, "ord": 0,
                                          "deckName": "Mining"}

    def unsuspend(self, ids):
        if self.hold is not None:
            self.hold.wait(10)
        error, self.refuse = self.refuse, None
        if error is not None:
            raise error
        super().unsuspend(ids)

    def queues(self, first):
        return [self.cards_[(first + k) * 10]["queue"] if (first + k) * 10 in self.cards_ else None for k in range(N)]


def _swaps(ledger, language, n=N):
    """`n` swaps made on 12-10, from before the old card was taken (`took` NULL), and the look that found their pairs."""
    swap.ensure(ledger)
    with ledger.transaction():
        for k in range(n):
            ledger.conn.execute(
                "INSERT INTO swaps (language, word, by, state, kind, old_note, old_card, new_note, tagged, at, updated_at) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, 1, ?, ?)",
                (language, WORDS[language][k], swap.BY_JOURNEY, swap.MADE, swap.NEW_CARD, 900 + k, (900 + k) * 10, 950 + k,
                 ASKED, MADE))
    return [r["id"] for r in swap._rows(ledger, "language = ?", (language,))]


@pytest.fixture
def away(world, tmp_path, monkeypatch):
    """`away(language, told)` -> (win, ny, anki, the swaps' ids): the window on a ledger with N earlier pairs, its swaps
    told under the time `told` (None: never)."""
    from app.connect import ledger as ledger_mod
    from app.connect import undo as undoing
    path, anki = str(tmp_path / "connect" / "ledger.sqlite"), Anki()
    monkeypatch.setattr(ledger_mod, "path", lambda: path)
    monkeypatch.setattr(swap, "AnkiSwap", lambda url: anki)
    monkeypatch.setattr(swap, "kept_folder", lambda: str(tmp_path / "kept"))
    monkeypatch.setattr(undoing, "owe_sync", lambda settings: None)
    monkeypatch.setattr(NeedsYou, "_seen_window", lambda self: True)
    monkeypatch.delenv("SURASURA_NO_ANKI_SYNC", raising=False)

    def make(language, told=MADE):
        with Ledger(path) as ledger:
            ids = _swaps(ledger, language)
            swap._find_pairs(ledger, language, anki)
        win, ny = world(language, {"jobs": [], "gaps": [], "needs": [], "swaps": {}})
        if told:
            service.answer(language, [f"{service.SWAPPED}:{i}:{told}" for i in ids])

        def read(lang):
            with Ledger(path) as ledger:
                return {"jobs": [], "gaps": [], "needs": [], "swaps": swap.status_of(ledger.conn, lang)}
        ny.read_connect = read
        ny.refresh()
        settle(ny)
        return win, ny, anki, ids
    return make


def _up(win):
    return win.toasts.text if win.toasts.alive else None


def _put_away(win, ny):
    """*Suspend* pressed, its toast up and the page read again after it."""
    button(ny, entry_of(ny, service.SWAP_MEND).key, "swap_mend").click()
    done = strings.NEEDS_SWAP_MEND_DONE.format(n=N)
    assert wait_until(lambda: _up(win) == done, 5), _up(win)
    ny.refresh()
    settle(ny)
    return done


def _undo_all(win):
    b = win.toasts.card.buttons[0]
    assert win.toasts.alive and b.text() == strings.NEEDS_SWAP_MEND_UNDO[0]
    return b


def _made_now(language, k=3):
    """Connect makes one more swap, of a word of its own."""
    from app.connect import ledger as ledger_mod
    with Ledger(ledger_mod.path()) as ledger, ledger.transaction():
        ledger.conn.execute("INSERT INTO swaps (language, word, by, state, kind, old_note, new_note, tagged, took, at, "
                            "updated_at) VALUES (?, ?, ?, ?, ?, 990, 991, 1, '[]', ?, ?)",
                            (language, WORDS[language][k], swap.BY_JOURNEY, swap.MADE, swap.NEW_CARD, LATER, LATER))
    return service.STRINGS["swapped_title"].format(word=WORDS[language][k])


@LANGS
def test_undo_all_stands_after_suspend_and_gives_back_every_older_card(away, monkeypatch, language):
    # before: *Swapped 3 words' sentences · Undo* took its place at once; that Undo deleted the three new cards
    monkeypatch.setattr(tidy, "run", lambda *a, **k: pytest.fail("a new card is being deleted"))
    win, ny, anki, _ids = away(language)
    assert _up(win) is None
    done = _put_away(win, ny)
    assert anki.queues(900) == [-1] * N and anki.queues(950) == [2] * N
    assert _up(win) == done and not [e for e in ny.entries if e.kind == service.SWAPPED]
    _undo_all(win).click()
    assert wait_until(lambda: win.bar_line.full() == strings.NEEDS_SWAP_MEND_BACK.format(n=N), 5), win.bar_line.full()
    settle(ny)
    assert anki.queues(900) == [2] * N and anki.queues(950) == [2] * N
    assert not win.toasts.alive and not [e for e in ny.entries if e.kind == service.SWAPPED]


@LANGS
def test_a_swap_made_meanwhile_waits_for_undo_all_and_its_answer(away, language):
    win, ny, anki, _ids = away(language)
    done = _put_away(win, ny)
    title = _made_now(language)
    ny.refresh()
    settle(ny)
    assert _up(win) == done, "the button under the hand still gives the older cards back"
    anki.hold = threading.Event()
    _undo_all(win).click()
    ny.refresh()
    settle(ny)
    assert _up(win) is None, "its Undo at work: nothing is put under the hand"
    anki.hold.set()
    assert wait_until(lambda: _up(win) == title, 5), _up(win)               # told once the older cards are back
    assert anki.queues(900) == [2] * N


@LANGS
def test_the_swap_that_waited_comes_by_itself_once_undo_all_ran_out(away, monkeypatch, language):
    from app import theme
    win, ny, _anki, _ids = away(language)
    monkeypatch.setattr(theme, "MOTION", {**theme.MOTION, "toast-shown-anki": 900})
    _put_away(win, ny)
    title = _made_now(language)
    ny.refresh()
    settle(ny)
    assert wait_until(lambda: _up(win) == title, 5), _up(win)


@LANGS
@pytest.mark.parametrize("error", ["reviewing", "in use", "no answer", "an error"])
def test_undo_all_refused_for_now_is_offered_again(away, monkeypatch, language, error):
    # before: why, in the bar, and no *Undo all* left anywhere, though a second press would have worked
    win, ny, anki, _ids = away(language)
    _put_away(win, ny)
    if error == "reviewing":
        monkeypatch.setattr(anki, "reviewing", lambda: True)
    busy = locks.Busy("anki", {"verb": "junban", "label": "Surasura"})
    anki.refuse = {"in use": busy, "no answer": anki_connect.AnkiError("closed"), "an error": OSError(28, "No space left")}.get(error)
    _undo_all(win).click()
    why = {"reviewing": anki_connect.REVIEWING, "in use": anki_connect.busy_message(busy), "no answer": "Anki didn't answer", "an error": "No space left"}[error]
    assert wait_until(lambda: why in (_up(win) or ""), 5), (_up(win), win.bar_line.full())
    assert anki.queues(900) == [-1] * N
    said = _up(win)
    _made_now(language)
    ny.refresh()
    settle(ny)
    assert _up(win) == said, "offered again, it is not covered either"
    monkeypatch.setattr(anki, "reviewing", lambda: False)
    _undo_all(win).click()
    assert wait_until(lambda: win.bar_line.full() == strings.NEEDS_SWAP_MEND_BACK.format(n=N), 5), win.bar_line.full()
    assert anki.queues(900) == [2] * N


@LANGS
def test_a_swap_made_while_undo_all_fails_comes_once_it_is_no_longer_offered(away, monkeypatch, language):
    from app import theme
    win, ny, anki, _ids = away(language)
    _put_away(win, ny)
    anki.hold, anki.refuse = threading.Event(), OSError(28, "No space left")
    _undo_all(win).click()
    title = _made_now(language)
    ny.refresh()
    settle(ny)
    monkeypatch.setattr(theme, "MOTION", {**theme.MOTION, "toast-shown-anki": 900})
    anki.hold.set()
    assert wait_until(lambda: "No space left" in (_up(win) or ""), 5), _up(win)
    assert wait_until(lambda: _up(win) == title, 5), _up(win)       # nothing pressed, nothing else read the page


@LANGS
def test_undo_all_that_can_never_work_is_a_plain_line(away, language):
    # answered already (pressed on another window): nothing a second press could do
    from app.connect import ledger as ledger_mod
    win, ny, anki, _ids = away(language)
    _put_away(win, ny)
    with Ledger(ledger_mod.path()) as ledger:
        swap.mend_undo(anki, ledger, language)
    _undo_all(win).click()
    assert wait_until(lambda: win.bar_line.full() == swap.MEND_ANSWERED, 5), win.bar_line.full()
    assert not win.toasts.alive


@LANGS
def test_swaps_an_earlier_surasura_renewed_are_no_news_after_the_update(away, language):
    """Put away with an earlier Surasura, closed before the page was read again: the seen file holds the swaps under the
    time they were made, the ledger a later one."""
    from app.connect import ledger as ledger_mod
    with Ledger(ledger_mod.path()) as ledger:
        swap.ensure(ledger)
    win, ny, _anki, ids = away(language)
    with Ledger(ledger_mod.path()) as ledger, ledger.transaction():
        ledger.conn.execute("UPDATE swaps SET updated_at = ?", (LATER,))
    before = service.read_answered(language)
    ny.refresh()
    settle(ny)
    assert _up(win) is None and not [e for e in ny.entries if e.kind == service.SWAPPED]
    assert service.read_answered(language) == before and len(before) >= len(ids)


# --- the record: what is written on a made swap later ------------------------------------------------------------ #
def _at(ledger, language):
    return {m["id"]: m["at"] for m in swap.status_of(ledger.conn, language)["made"]}


@pytest.fixture
def book(tmp_path, monkeypatch):
    with Ledger(str(tmp_path / "connect" / "ledger.sqlite")) as ledger:
        yield ledger


@LANGS
def test_nothing_noted_on_a_made_swap_makes_it_news_again(book, monkeypatch, tmp_path, language):
    anki, ids = Anki(), _swaps(book, language)
    made = dict.fromkeys(ids, MADE)
    assert _at(book, language) == made
    swap._find_pairs(book, language, anki)
    assert swap.mend(anki, book, language, ids, str(tmp_path)) == {"words": N, "cards": N}     # the press: `took`
    assert [json.loads(r["took"]) for r in swap._rows(book, "1 = 1")] == [[9000], [9010], [9020]]
    assert _at(book, language) == made
    assert swap.mend_undo(anki, book, language) == N and _at(book, language) == made           # *Undo all*
    book.conn.execute("UPDATE swaps SET tagged = 0")
    swap._tag_waiting(book, language, anki)             # Anki was closed when they were made: tagged and taken later
    assert anki.queues(900) == [-1] * N and all(r["tagged"] for r in swap._rows(book, "1 = 1"))
    assert _at(book, language) == made


@LANGS
def test_another_swaps_undo_that_hands_a_card_over_is_no_news(book, monkeypatch, language):
    """Two swaps of one old card: the loop's undone, the journey's keeps the old card out and takes its record over."""
    anki, (first, second, _third) = Anki(), _swaps(book, language)
    monkeypatch.setattr(tidy, "run", lambda *a, **k: {"id": 1})
    swap._set(book, first, by=swap.BY_SWAP, took="[9000]")
    swap._set(book, second, old_note=900, old_card=9000, took="[]")
    anki.cards_[9000]["queue"] = -1
    assert swap.undo(anki, book, language, first)["undone"]
    row = swap._rows(book, "id = ?", (second,))[0]
    assert (json.loads(row["took"]), row["updated_at"]) == ([9000], MADE)
    assert swap._rows(book, "id = ?", (first,))[0]["updated_at"] > LATER, "undone: a state of its own"


@LANGS
def test_a_swap_is_news_from_when_it_was_made_not_asked(book, language):
    _swaps(book, language, 1)
    with book.transaction():
        book.conn.execute("UPDATE swaps SET state = ?, updated_at = at", (swap.QUEUED,))
    [row] = swap._rows(book, "1 = 1")
    swap._set(book, row["id"], state=swap.MADE)
    [made] = swap.status_of(book.conn, language)["made"]
    assert made["at"] > LATER and made["asked"] == ASKED


# --- the seen file ------------------------------------------------------------------------------------------------ #
def _cards(language, keys=(), seen=(), at=LATER, asked=ASKED, n=1):
    made = [{"id": 7 + k, "word": WORDS[language][k], "at": at, "asked": asked, "kind": swap.NEW_CARD, "kind_why": None,
             "by": swap.BY_JOURNEY} for k in range(n)]
    return service._swap_entries({"swaps": {"made": made}}, frozenset(seen), frozenset(keys))


@LANGS
def test_a_swap_told_under_an_earlier_time_is_told(language):
    assert _cards(language, [f"swapped:7:{MADE}"]) == []
    assert _cards(language, [f"swapped:7:{ASKED}"]) == [], "made in the second it was asked"
    [card] = _cards(language, seen=[f"swapped:7:{MADE}"])
    assert not card.unseen and card.key == f"swapped:7:{LATER}"         # seen, never answered: its card, no news
    [card] = _cards(language, [f"swapped:7:{MADE}", f"swapped:9:{MADE}"], n=3)
    assert card.data["id"] == 8


@LANGS
def test_of_the_times_a_swap_was_told_under_the_newest_counts(language):
    """Numbers of a ledger before this one beside its own, in any order."""
    made = [("k", {"id": 7, "asked": ASKED})]
    old, now = "swapped:7:2026-11-01T00:00:00Z", f"swapped:7:{MADE}"
    assert all("k" in service._with_told(made, keys) for keys in ([old, now], [now, old]))


@LANGS
@pytest.mark.parametrize("keys", [[], ["swapped:7:2026-11-01T00:00:00Z"], [f"swapped:77:{MADE}"], [f"swapped:8:{MADE}"],
                                  [f"swap_mend:7:{MADE}"], [f"swapped:many:swapped:7:{MADE}"]],
                         ids=["none", "a ledger before this one", "another id", "another swap", "another kind", "the many"])
def test_a_swap_never_told_is_news(language, keys):
    """A damaged ledger set aside, the next one counts its swaps from 1: an old key of that number is another swap's."""
    [card] = _cards(language, keys)
    assert card.unseen and card.data["id"] == 7


def test_a_record_with_no_time_asked_goes_by_its_own_key():
    assert _cards("ja", [f"swapped:7:{LATER}"], asked=None) == []
    [card] = _cards("ja", [f"swapped:7:{MADE}"], asked=None)
    assert card.unseen
