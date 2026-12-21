"""Kyou-LR — the review loop's reader (3.0.18; the moves ruled 2026-11-20: ✓ Known = Suspend + Mark · ⇄ Swap =
Suspend + Green flag · ✕ Ignore = Suspend + Red flag; a plain suspend means nothing; red / green never Known).

Pinned here, end to end — the cards in a stand-in Anki → the known-words sync (`anki_sync.sync_all`) → the word lists,
the swap queue and the payoff:
- red → the Ignore list; green → a swap queued; a plain suspend nothing; both read at each sync, ja + zh;
- **the move rule**: a word the plain sync counted known before its card was flagged is moved (no longer known, its
  entry kept as it was under `notKnown`), and a studied, unsuspended red / green card never counts known;
- **Still learning**: a word known from a marked, suspended or deleted card goes back to not known, with Undo, and the
  sync never reads it known again from that card — only a new card, or a fresh Known move;
- **Undo per sync**: the lists back, its swaps dropped, no card touched; twice is nothing more; a word a later sync
  moved is left as it is;
- a card red, then green (and green, then red); a deleted swap card; Anki closed; empty states; the date known.

What a wrong answer would cost: a word the learner meant to ignore or swap stays known (it leaves their list and
journey for good — the sync is append-only), a word they took back to *Still learning* comes back known at the next
sync, or an Undo that touches their cards. Real words (ja + zh, the words of tests/Test Resources' sentences);
settings.json, KnownWord.json and every record in the test's temp root; a stand-in Anki that answers each search card by
card, never a live one (the live read: DevTest, in the register).
"""
import json
import os
import re
import time

import pytest

from app import anki_connect, anki_sync, settings_manager
from app.anki_connect import AnkiError
from app.connect import known_signal, review_loop, swap_queue
from app.path_utils import get_settings_path, get_user_files_path
from app.services import word_lists, word_marks

URL = "http://127.0.0.1:8765"
DECK = "Mining"
RED, GREEN, ORANGE = 1, 3, 2
WORDS = {"ja": ("冒険", "準備", "危険", "価値", "有名", "出かける"),
         "zh": ("冒险", "准备", "危险", "价值", "有名", "出发")}
WRITES = {"suspend", "unsuspend", "setSpecificValueOfCard", "addTags", "removeTags", "deleteNotes", "setFlag",
          "changeDeck", "updateNoteFields"}


def _tag_hit(tags, wanted):
    wanted = wanted.lower()
    return any(t.lower() == wanted or t.lower().startswith(wanted + "::") for t in tags)


class LoopAnki:
    """Cards in memory, each on its own note; every search answered card by card for the terms Surasura sends
    (`is:new` · `is:suspended` · `tag:` · `flag:n` · `-` · `edited:n` = no edits), findCards and findNotes, alone or in a
    `multi`. Every action asked is kept: a write would show in `asked`."""

    def __init__(self, monkeypatch):
        self.cards = {}             # card id -> {"word", "new", "suspended", "tags", "flag", "note"}
        self.asked = []
        self.closed = False
        self.profile = "DevTest"
        monkeypatch.setattr(anki_connect, "find_cards", lambda url, q: self._ask("findCards", self._find(q)))
        monkeypatch.setattr(anki_connect, "find_notes", lambda url, q: self._ask(
            "findNotes", sorted({self.cards[c]["note"] for c in self._find(q)})))
        monkeypatch.setattr(anki_connect, "cards_info", lambda url, ids, chunk=250: self._ask(
            "cardsInfo", [{"cardId": c, "note": self.cards[c]["note"], "queue": -1 if self.cards[c]["suspended"] else 2,
                           "flags": self.cards[c]["flag"]} if c in self.cards else {} for c in ids]))
        monkeypatch.setattr(anki_connect, "notes_info", lambda url, ids, chunk=250: self._ask(
            "notesInfo", [self._note(n) for n in ids]))
        monkeypatch.setattr(anki_connect, "invoke", self._invoke)
        monkeypatch.setattr(anki_connect, "multi", self._multi)

    def _ask(self, action, answer):
        self.asked.append(action)
        if self.closed:
            raise AnkiError("Anki isn't running", kind="offline")
        return answer

    def _invoke(self, action, url, **params):
        self._ask(action, None)
        if action == "getActiveProfile":
            return self.profile
        return None

    def _multi(self, actions, url, timeout=60):
        self._ask("multi", None)
        out = []
        for a in actions:
            ids = self._find(a["params"]["query"])
            if a["action"] == "findNotes":
                ids = sorted({self.cards[c]["note"] for c in ids})
            out.append({"result": ids, "error": None})
        return out

    def add(self, card, word, new=False, suspended=False, tags=(), flag=0, note=None):
        self.cards[card] = {"word": word, "new": new, "suspended": suspended, "tags": list(tags), "flag": flag,
                            "note": note if note is not None else card + 1000}

    def set(self, card, **values):
        self.cards[card].update(values)

    def _note(self, note):
        card = next((c for c in self.cards.values() if c["note"] == note), None)
        if card is None:
            return {}
        return {"noteId": note, "modelName": "Lapis", "tags": [],
                "fields": {"Word": {"value": card["word"], "order": 0}}}

    def _find(self, query):
        assert f'deck:"{DECK}"' in query, query
        if '"tag:' in query or "prop:" in query or "introduced:" in query:
            return []                               # the backlog's and the young cards' reads: none of this test's
        terms = re.findall(r'(?<![\w"])-?[a-z]+:[^\s)"]+', query.replace(f'deck:"{DECK}"', ""))
        out = []
        for cid, card in sorted(self.cards.items()):
            ok = True
            for term in terms:
                neg, (key, value) = term.startswith("-"), term.lstrip("-").split(":", 1)
                if key == "is":
                    hit = card["suspended"] if value == "suspended" else card["new"] if value == "new" else False
                elif key == "tag":
                    hit = _tag_hit(card["tags"], value)
                elif key == "flag":
                    hit = card["flag"] == int(value)
                elif key == "edited":
                    hit = False                     # no card was edited
                elif key == "nid":
                    hit = card["note"] in {int(n) for n in value.split(",")}
                else:
                    raise AssertionError(f"a term this stand-in doesn't know: {term}")
                ok = ok and (hit != neg)
            if ok:
                out.append(cid)
        return out


@pytest.fixture
def anki(monkeypatch):
    return LoopAnki(monkeypatch)


@pytest.fixture(autouse=True)
def connect_on():
    path = get_settings_path()
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump({"connect_enabled": True}, f)


def _settings():
    return settings_manager.load_settings()


def _sync(language, full=False):
    """One known-words sync, as the window runs it (the studied words, the new cards, the young ones, the moves)."""
    result, signal = anki_sync.sync_all(language, URL, [DECK], [], _settings(), include_suspended=False, full=full)
    assert not result.error, result.error
    return result, signal


def _entries(language):
    path = os.path.join(get_user_files_path(language), "KnownWord.json")
    if not os.path.exists(path):
        return []
    with open(path, encoding="utf-8") as f:
        return [w for w in json.load(f).get("words", []) if isinstance(w, dict)]


def _known(language):
    return {w["dictForm"] for w in _entries(language) if anki_sync._is_known(w)}


def _ignored(language):
    return set(word_lists._File(word_lists.list_path("ignore", language), language).words())


def _waiting(language):
    return [(s["word"], s["card"]) for s in swap_queue.waiting(language)]


def _in_place(on):
    path = get_settings_path()
    with open(path, "w", encoding="utf-8") as f:
        json.dump({"connect_enabled": True, "swap_in_place": on, "swap_in_place_chosen": True}, f)


def _baseline(language):
    """The first read: nothing signalled yet (Known's first read only records an offer)."""
    _sync(language)


# --- the reader ---------------------------------------------------------------------------------------------------- #
@pytest.mark.parametrize("language", ["ja", "zh"])
def test_red_ignores_green_queues_a_swap_and_a_plain_suspend_means_nothing(anki, language):
    # why: the three moves are suspends with a reason; a suspend alone often says "a bad sentence" and is no move
    known, ignore, swap, plain, *_ = WORDS[language]
    _baseline(language)
    anki.add(1, known, suspended=True, tags=["marked"])
    anki.add(2, ignore, suspended=True, flag=RED)
    anki.add(3, swap, new=True, suspended=True, flag=GREEN)             # a new card: its sentence, not its word, is bad
    anki.add(4, plain, suspended=True)
    result, signal = _sync(language)
    assert _known(language) == {known}
    assert _ignored(language) == {ignore}
    assert _waiting(language) == [(swap, 3)]
    assert result.loop == {"sync": result.loop["sync"], "known": 1, "swap": 1, "ignored": 1, "unknown": 0}
    assert not WRITES & set(anki.asked), anki.asked                      # the reader only reads Anki


@pytest.mark.parametrize("language", ["ja", "zh"])
def test_cards_already_flagged_at_the_first_read_are_read_and_another_colour_is_the_learners(anki, language):
    # why: testers flagged cards before the loop shipped (PROVISIONAL lean: read them, with Undo); orange is theirs
    ignore, swap, orange, *_ = WORDS[language]
    anki.add(1, ignore, suspended=True, flag=RED)
    anki.add(2, swap, suspended=True, flag=GREEN)
    anki.add(3, orange, suspended=True, flag=ORANGE)
    result, _ = _sync(language)
    assert _ignored(language) == {ignore} and _waiting(language) == [(swap, 2)]
    assert orange not in _known(language) and result.loop["ignored"] == 1 and result.loop["swap"] == 1


def test_a_move_is_read_once_and_nothing_is_written_when_nothing_moved(anki):
    ignore, *_ = WORDS["ja"]
    anki.add(1, ignore, suspended=True, flag=RED)
    _sync("ja")
    record = review_loop.record_path("ja")
    stamp = os.stat(record).st_mtime_ns
    result, _ = _sync("ja")
    assert result.loop is None and _ignored("ja") == {ignore}
    assert os.stat(record).st_mtime_ns == stamp                          # S19: nothing new, nothing written


def test_surasuras_own_suspends_and_leeches_are_never_a_move(anki):
    # why: Junban's later / out, Connect's shelf and Anki's leeches are suspends the learner didn't make
    a, b, c, d, *_ = WORDS["ja"]
    anki.add(1, a, suspended=True, flag=RED, tags=["Surasura::later"])
    anki.add(2, b, suspended=True, flag=GREEN, tags=["surasura::shelf"])
    anki.add(3, c, suspended=True, flag=RED, tags=["leech"])
    anki.add(4, d, suspended=True, flag=GREEN, tags=["Surasura::out"])
    result, _ = _sync("ja")
    assert result.loop is None and _ignored("ja") == set() and _waiting("ja") == []


def test_the_moves_search_reads_suspend_plus_red_and_green_suspended_or_not():
    # SWAP-GREEN a (Sonic 2026-12-02): a green flag alone is Swap; Ignore keeps its suspend
    for move, flag in ((review_loop.IGNORE, "flag:1"), (review_loop.SWAP, "flag:3")):
        parts = review_loop.query(move, [DECK], {}).split()
        assert flag in parts and "-tag:leech" in parts and "-tag:Surasura::later" in parts
        assert ("is:suspended" in parts) == (move == review_loop.IGNORE)
        assert not [p for p in parts if p.startswith("-flag:")], parts
    assert review_loop.query(review_loop.IGNORE, [], {}) is None


# --- the move rule ------------------------------------------------------------------------------------------------- #
@pytest.mark.parametrize("language", ["ja", "zh"])
@pytest.mark.parametrize("flag", [RED, GREEN])
def test_a_word_the_plain_sync_counted_known_is_moved_when_its_card_is_flagged(anki, language, flag):
    # why (Kotoba-WS2's note a): a studied card's word is known from the sync before its flag — Ignore / Swap must
    # move it, and the sync must never read it known again from that card (append-only would bring it straight back)
    word, other, *_ = WORDS[language]
    anki.add(1, word)                                                  # studied, not suspended: known
    anki.add(2, other)
    _sync(language)
    assert _known(language) == {word, other}
    anki.set(1, suspended=True, flag=flag)
    result, _ = _sync(language)
    assert _known(language) == {other}
    assert result.loop["unknown"] == 1 and result.total_known == 1
    entry = next(w for w in _entries(language) if w["dictForm"] == word)
    assert entry[word_marks.NOT_KNOWN]["was"] == {"knownStatus": "KNOWN", "hasCard": 1}   # kept, as it was
    assert (word in _ignored(language)) == (flag == RED)
    assert (_waiting(language) == [(word, 1)]) == (flag == GREEN)
    _sync(language, full=True)                                         # a full read of every studied card
    # red: never known again from that card; green: its swap waits on the studied card, rewritten in place, so the
    # word is known again (the user, 2026-12-21: 離れ — no new word)
    assert _known(language) == ({other} if flag == RED else {word, other})


@pytest.mark.parametrize("language", ["ja", "zh"])
@pytest.mark.parametrize("flag", [RED, GREEN])
def test_a_studied_unsuspended_red_or_green_card_never_counts_known(anki, language, flag):
    # why (Kotoba-WS2's note b; lean: red never Known, suspended or not): the plain sync used to count it
    word, other, *_ = WORDS[language]
    anki.add(1, word, flag=flag)
    anki.add(2, other, flag=ORANGE)
    _sync(language)
    assert _known(language) == {other}
    assert anki_sync.known_query([DECK]).endswith("-flag:1 -flag:3") and "flag" not in anki_sync.scope_query([DECK])


# --- Still learning ------------------------------------------------------------------------------------------------ #
@pytest.mark.parametrize("language", ["ja", "zh"])
@pytest.mark.parametrize("how", ["studied", "marked", "deleted"])
def test_still_learning_turns_a_known_word_back_and_the_sync_never_reads_it_known_from_that_card(anki, language, how):
    # why (WL ⑦, the way back): marked, suspended or deleted, the word is not known again until a new card or a fresh
    # Known move says so
    word, *_ = WORDS[language]
    _baseline(language)
    if how == "marked":
        anki.add(1, word, suspended=True, tags=["marked"])               # a Known move
    else:
        anki.add(1, word)
    _sync(language)
    assert word in _known(language)
    if how == "deleted":
        del anki.cards[1]
    r = word_marks.apply(language, [(word, "learning")])
    assert r.error is None and r.done == [(word, None, "learning")]
    assert word not in _known(language) and word in word_marks.learning(language)
    _sync(language)
    _sync(language, full=True)
    assert word not in _known(language)
    assert word_marks.undo(language, r.undo_id).done                   # Undo: known again, as it was
    assert word in _known(language) and word not in word_marks.learning(language)


def test_after_still_learning_a_new_card_or_a_fresh_known_move_makes_it_known_again(anki):
    word, other, *_ = WORDS["ja"]
    anki.add(1, word, suspended=True, tags=["marked"])
    anki.add(9, other, suspended=True, tags=["marked"])               # (an empty answer never empties the signal's
    _sync("ja")                                                        # record: one other card keeps it honest)
    known_signal.accept_offer("ja", URL)
    assert word in _known("ja")
    word_marks.apply("ja", [(word, "learning")])
    _sync("ja")
    assert word not in _known("ja")                                    # the same card, still marked: not again
    anki.set(1, suspended=False)
    _sync("ja")
    anki.set(1, suspended=True)                                        # suspended + marked again: a fresh Known move
    _sync("ja")
    assert word in _known("ja")
    word_marks.apply("ja", [(word, "learning")])
    assert word not in _known("ja")
    anki.add(2, word, note=int(time.time() * 1000) + 60_000)          # a new card for it, made after, studied
    _sync("ja", full=True)
    assert word in _known("ja")


def test_still_learning_on_a_word_never_known_writes_nothing(anki):
    word, *_ = WORDS["zh"]
    r = word_marks.apply("zh", [(word, "learning")])
    assert r.done == [] and r.error is None and _entries("zh") == []


def test_a_surasura_known_word_still_learning_drops_its_mark_and_undo_brings_it_back():
    word, *_ = WORDS["ja"]
    word_marks.apply("ja", [(word, "known")])
    r = word_marks.apply("ja", [(word, "learning")])
    assert r.done == [(word, "known", "learning")] and word not in _known("ja")
    word_marks.undo("ja", r.undo_id)
    assert word_marks.marks("ja").get(word) == "known"


# --- Undo per sync ------------------------------------------------------------------------------------------------- #
@pytest.mark.parametrize("language", ["ja", "zh"])
def test_undo_puts_the_lists_back_drops_its_swaps_touches_no_card_and_twice_is_nothing(anki, language):
    known, ignore, swap, studied, *_ = WORDS[language]
    anki.add(4, studied)
    _sync(language)                                                    # studied: known (and Known's first read)
    anki.add(1, known, suspended=True, tags=["marked"])
    anki.add(2, ignore, suspended=True, flag=RED)
    anki.add(3, swap, suspended=True, flag=GREEN)
    anki.set(4, suspended=True, flag=RED)                              # the move rule: a known word ignored
    result, _ = _sync(language)
    assert _known(language) == {known} and _ignored(language) == {ignore, studied}
    anki.asked.clear()
    answer = review_loop.undo(language, result.loop["sync"])
    assert answer["undone"] and set(answer["words"]) == {known, ignore, swap, studied}
    assert _known(language) == {studied}                               # back as it was before the sync
    assert _ignored(language) == set() and _waiting(language) == []
    assert [s["why"] for s in swap_queue.load(language)] == ["undone"]
    assert anki.asked == []                                            # Anki never asked: no card touched
    assert review_loop.undo(language, result.loop["sync"]) == {"undone": False, "words": [], "kept": []}
    again, _ = _sync(language)                                         # the cards keep their moves: not read again
    assert again.loop is None and _ignored(language) == set()


def test_undo_leaves_a_word_a_later_sync_moved(anki):
    word, *_ = WORDS["ja"]
    anki.add(1, word, suspended=True, flag=RED)
    first, _ = _sync("ja")
    anki.set(1, flag=GREEN)                                            # later: green — a swap now
    second, _ = _sync("ja")
    answer = review_loop.undo("ja", first.loop["sync"])
    assert answer["kept"] == [word] and _waiting("ja") == [(word, 1)]  # the later move stands


# --- a card's moves over time -------------------------------------------------------------------------------------- #
@pytest.mark.parametrize("language", ["ja", "zh"])
def test_red_then_green_ends_a_swap_off_the_ignore_list_and_green_then_red_drops_the_swap(anki, language):
    a, b, *_ = WORDS[language]
    anki.add(1, a, suspended=True, flag=RED)
    anki.add(2, b, suspended=True, flag=GREEN)
    _sync(language)
    anki.set(1, flag=GREEN)
    anki.set(2, flag=RED)
    _sync(language)
    assert _ignored(language) == {b}
    assert _waiting(language) == [(a, 1)]
    dropped = [s for s in swap_queue.load(language) if s["state"] == swap_queue.DROPPED]
    assert [(s["word"], s["why"]) for s in dropped] == [(b, "taken back")]


def test_a_known_move_after_an_ignore_takes_the_word_off_the_ignore_list(anki):
    word, *_ = WORDS["ja"]
    _baseline("ja")
    anki.add(1, word, suspended=True, flag=RED)
    _sync("ja")
    anki.set(1, flag=0, tags=["marked"])                               # red off, marked: Known now
    result, _ = _sync("ja")
    assert word in _known("ja") and word not in _ignored("ja") and result.loop["known"] == 1


def test_a_deleted_swap_card_keeps_its_entry_and_an_unflagged_one_is_taken_back(anki):
    a, b, *_ = WORDS["zh"]
    anki.add(1, a, suspended=True, flag=GREEN)
    anki.add(2, b, suspended=True, flag=GREEN)
    _sync("zh")
    del anki.cards[1]                                                  # deleted: the learner still wants the word
    anki.set(2, suspended=False, flag=0)                               # taken back
    _sync("zh")
    assert _waiting("zh") == [(a, 1)]


# --- a swap taken back ends its Still learning (2026-12-19: a studied card's word never known again) -------------- #
@pytest.mark.parametrize("language", ["ja", "zh"])
def test_a_swap_taken_back_before_its_card_is_made_makes_the_word_known_again(anki, language):
    # why: a green flag (Swap) turns the word Still learning while it waits for a better sentence; the learner took the
    # flag off (a mis-tap, or no swap wanted after all) before Swap made a card. The word's own studied card counted it
    # known before the flag: it does again, and the swap is dropped "taken back"
    word, *_ = WORDS[language]
    anki.add(1, word)
    _sync(language)
    assert word in _known(language)
    anki.set(1, suspended=True, flag=GREEN)
    _sync(language)
    assert word not in _known(language) and word in word_marks.learning(language) and _waiting(language) == [(word, 1)]
    anki.set(1, suspended=False, flag=0)                               # taken back
    _sync(language)
    assert word in _known(language) and word not in word_marks.learning(language)
    assert _waiting(language) == []
    assert [(s["word"], s["why"]) for s in swap_queue.load(language)] == [(word, "taken back")]
    _sync(language, full=True)
    assert word in _known(language), "and stays known: the card is no Still-learning card any more"


def test_a_word_left_still_learning_by_an_earlier_taken_back_swap_is_known_again_at_the_next_sync(anki):
    # why: before this, a taken-back swap dropped its entry and left the mark, though the word's studied
    # card counted it known before. The next sync puts such a word back as it was
    word, *_ = WORDS["ja"]
    anki.add(1, word)
    _sync("ja")
    anki.set(1, suspended=True, flag=GREEN)
    _sync("ja")
    anki.set(1, suspended=False, flag=0)
    swap_queue.drop_cards("ja", [1], "taken back")                     # as the reader did then: the entry dropped,
    _sync("ja")                                                        # and that sync's reading of it left behind
    assert word in _known("ja") and word not in word_marks.learning("ja")


def test_a_taken_back_word_flagged_green_again_is_known_while_its_new_swap_waits(anki):
    word, *_ = WORDS["ja"]
    anki.add(1, word)
    _sync("ja")
    anki.set(1, suspended=True, flag=GREEN)
    _sync("ja")
    anki.set(1, suspended=False, flag=0)
    _sync("ja")
    anki.set(1, suspended=True, flag=GREEN)                            # wanted after all
    _sync("ja")
    _sync("ja")                                                        # (2026-12-21: its swap waits on the
    assert word in _known("ja") and _waiting("ja") == [(word, 1)]      # studied card: known, as 離れ)


@pytest.mark.parametrize("language", ["ja", "zh"])
def test_a_still_learning_set_by_hand_after_a_taken_back_swap_stays(anki, language):
    # why: user data is sacred — the take-back clears the swap's own mark once; a Still learning the learner sets by
    # hand afterwards is theirs, and no later sync (delta or full) clears it again
    word, *_ = WORDS[language]
    anki.add(1, word)
    _sync(language)
    anki.set(1, suspended=True, flag=GREEN)
    _sync(language)
    anki.set(1, suspended=False, flag=0)                               # taken back: the swap's mark cleared
    _sync(language)
    assert word in _known(language)
    assert word_marks.apply(language, [(word, "learning")]).done        # the learner's own mark, by hand
    _sync(language)
    _sync(language, full=True)
    assert word not in _known(language) and word in word_marks.learning(language)


def test_a_hand_mark_after_an_earlier_readers_left_mark_is_put_back_stays(anki, monkeypatch):
    # why: a word an older reader left marked is put back once — at a sync that reads nothing new from Anki, so the
    # record is written for the stamp alone; a mark the learner sets after that stays. (*A new card*: in *Same card,
    # new sentence* the waiting swap's studied card counts the word known anyway)
    _in_place(False)
    word, *_ = WORDS["ja"]
    anki.add(1, word)
    _sync("ja")
    anki.set(1, suspended=True, flag=GREEN)
    _sync("ja")
    anki.set(1, suspended=False, flag=0)
    with monkeypatch.context() as m:                                   # the older reader: dropped, the mark left
        m.setattr(review_loop, "_back_words", lambda language, back: [])
        _sync("ja")
    assert word in word_marks.learning("ja") and [s["why"] for s in swap_queue.load("ja")] == ["taken back"]
    _sync("ja")
    assert word in _known("ja")
    word_marks.apply("ja", [(word, "learning")])
    _sync("ja")
    assert word in word_marks.learning("ja")


@pytest.mark.parametrize("mark", ["known", "ignore"])
def test_a_mark_set_by_hand_while_the_swap_waited_stands_when_it_is_taken_back(anki, mark):
    # why: the take-back clears only the swap's Still learning; a Known or Ignore the learner set by hand meanwhile is
    # theirs and stays
    word, *_ = WORDS["ja"]
    anki.add(1, word)
    _sync("ja")
    anki.set(1, suspended=True, flag=GREEN)
    _sync("ja")
    assert word_marks.apply("ja", [(word, mark)]).done
    anki.set(1, suspended=False, flag=0)                               # taken back
    _sync("ja")
    assert word_marks.marks("ja").get(word) == mark


def test_undo_of_a_sync_that_took_a_swap_back_leaves_that_word_known(anki):
    # why: the From-your-phone Undo puts back the phone's moves; a taken-back swap's cleared mark is no move to put
    # back — Undo turning the word Still learning again, with no swap waiting, would be the same stuck word
    back, other, *_ = WORDS["ja"]
    anki.add(1, back)
    _sync("ja")
    anki.set(1, suspended=True, flag=GREEN)
    _sync("ja")
    anki.set(1, suspended=False, flag=0)                               # taken back, and in the same sync
    anki.add(2, other, suspended=True, flag=RED)                       # another card ignored
    result, _ = _sync("ja")
    assert back in _known("ja") and other in _ignored("ja")
    answer = review_loop.undo("ja", result.loop["sync"])
    assert answer["undone"] and back not in answer["words"]
    assert other not in _ignored("ja") and back in _known("ja") and back not in word_marks.learning("ja")
    _sync("ja")
    assert back in _known("ja")


def test_a_made_swap_keeps_its_word_still_learning_until_its_new_card(anki):
    # a swap whose new card exists is not taken back by a flag coming off the old card: the word waits for the new one
    word, *_ = WORDS["ja"]
    anki.add(1, word)
    _sync("ja")
    anki.set(1, suspended=True, flag=GREEN)
    _sync("ja")
    entry, = swap_queue.waiting("ja")
    swap_queue.made("ja", entry["id"], 2001)
    anki.add(2, word, new=True, note=2001)                             # the new card, not studied yet
    anki.set(1, suspended=False, flag=0)
    _sync("ja")
    assert word not in _known("ja") and word in word_marks.learning("ja")


def _swapped_beside(anki, language, word):
    """`word`'s card (card 1, note 1001) known, flagged green, and Swap's new card made beside it (note 2001), then
    deleted in Anki, the old card back in the deck with no flag (the learner kept the old one)."""
    anki.add(1, word)
    _sync(language)
    anki.set(1, suspended=True, flag=GREEN)
    _sync(language)
    entry, = swap_queue.waiting(language)
    swap_queue.made(language, entry["id"], 2001)
    anki.add(2, word, new=True, note=2001)
    _sync(language)
    del anki.cards[2]                                                  # the new card deleted
    anki.set(1, suspended=False, flag=0)


@pytest.mark.parametrize("language", ["ja", "zh"])
def test_a_word_whose_new_swap_card_was_deleted_is_known_again_from_its_old_card(anki, language):
    # why (the user, 2026-12-21: 振る舞う, ミスる): the new card is gone and the old one, studied, is what they review;
    # held Still learning, the word waited for a card that never comes
    word, *_ = WORDS[language]
    _swapped_beside(anki, language, word)
    assert word not in _known(language)
    _sync(language)
    assert word in _known(language) and word not in word_marks.learning(language)


def test_a_word_whose_new_and_old_swap_cards_are_both_gone_stays_still_learning(anki):
    word, *_ = WORDS["ja"]
    _swapped_beside(anki, "ja", word)
    del anki.cards[1]
    _sync("ja")
    assert word not in _known("ja") and word in word_marks.learning("ja")


def test_replace_reads_a_word_whose_new_swap_card_was_deleted_known(anki):
    word, *_ = WORDS["ja"]
    _swapped_beside(anki, "ja", word)
    _replace("ja")
    assert word in _known("ja") and word not in word_marks.learning("ja")


def _swapped_in_place(anki, language, word):
    """`word`'s card (card 1, note 1001) known, flagged green, and Swap's new sentence written on that same card (the
    in-place Swap: its note keeps its id), the card back in the deck with no flag."""
    anki.add(1, word)
    _sync(language)
    anki.set(1, suspended=True, flag=GREEN)
    _sync(language)
    assert word not in _known(language)
    entry, = swap_queue.waiting(language)
    swap_queue.made(language, entry["id"], 1001)                       # the same note: rewritten in place
    anki.set(1, suspended=False, flag=0)


@pytest.mark.parametrize("language", ["ja", "zh"])
def test_a_word_swapped_in_place_is_known_again_at_the_next_sync(anki, language):
    # why (the user, 2026-12-21: 拍子): an in-place swap keeps the studied card and its schedule (its next review may be
    # months away), so it is no new card; held Still learning, the word kept its episode from ever being ready
    word, *_ = WORDS[language]
    _swapped_in_place(anki, language, word)
    _sync(language)                                                    # a delta: the card wasn't edited since
    assert word in _known(language) and word not in word_marks.learning(language)
    _sync(language, full=True)
    assert word in _known(language)


def test_still_learning_set_by_hand_after_an_in_place_swap_holds(anki):
    # why: the swap's own mark ends when the swap is made; one the learner set later is theirs
    word, *_ = WORDS["ja"]
    _swapped_in_place(anki, "ja", word)
    _sync("ja")
    assert word in _known("ja")
    time.sleep(1.1)                                                    # (the swap's time is kept to the second)
    assert word_marks.apply("ja", [(word, "learning")]).done
    _sync("ja")
    _sync("ja", full=True)
    assert word not in _known("ja") and word in word_marks.learning("ja")


def test_an_unreadable_swap_queue_keeps_an_in_place_swapped_word_still_learning(anki):
    word, *_ = WORDS["ja"]
    _swapped_in_place(anki, "ja", word)
    with open(swap_queue.path("ja"), "w", encoding="utf-8") as f:
        f.write("{not json")
    _sync("ja")
    assert word not in _known("ja")


# --- a swap waiting on its studied card: the word stays known (the user, 2026-12-21: 離れ, 石像) ------------------- #
def _waits_on_studied(anki, language, word, suspended=True):
    """`word`'s studied card (card 1, note 1001) known, then flagged green — a swap queued, waiting for Swap."""
    anki.add(1, word)
    _sync(language)
    assert word in _known(language)
    anki.set(1, suspended=suspended, flag=GREEN)
    _sync(language)
    assert _waiting(language) == [(word, 1)]


@pytest.mark.parametrize("language", ["ja", "zh"])
@pytest.mark.parametrize("suspended", [True, False])
def test_a_studied_card_waiting_for_its_swap_keeps_its_word_known(anki, language, suspended):
    # why (the user, 2026-12-21: 離れ): in *Same card, new sentence* the swap rewrites the studied card in place, its
    # schedule kept (its next review may be months away), so the word is no new word while the swap waits — held Still
    # learning, its episode is never ready, and with no other line in the library the swap may wait for good
    word, other, *_ = WORDS[language]
    anki.add(2, other)
    _waits_on_studied(anki, language, word, suspended)
    _sync(language)
    assert word in _known(language) and word not in word_marks.learning(language)
    assert _waiting(language) == [(word, 1)]                           # the swap still waits
    _sync(language, full=True)
    assert _known(language) == {word, other}
    assert [anki_sync._is_known(w) for w in _entries(language) if w["dictForm"] == word].count(True) == 1


def test_a_new_card_waiting_for_its_swap_stays_unknown(anki):
    word, *_ = WORDS["ja"]
    anki.add(1, word, new=True)
    _sync("ja")
    anki.set(1, suspended=True, flag=GREEN)
    _sync("ja")
    _sync("ja", full=True)
    assert word not in _known("ja") and _waiting("ja") == [(word, 1)]


def test_still_learning_set_by_hand_while_the_swap_waits_stands(anki):
    word, *_ = WORDS["ja"]
    _waits_on_studied(anki, "ja", word)
    _sync("ja")
    assert word in _known("ja")
    time.sleep(0.01)
    assert word_marks.apply("ja", [(word, "learning")]).done
    _sync("ja")
    _sync("ja", full=True)
    assert word not in _known("ja") and word in word_marks.learning("ja")


def test_a_swap_waiting_in_a_new_card_mode_keeps_its_word_still_learning(anki):
    # why: *A new card* makes the word a new card, and Swap drops a known word's ask there (`swap.swaps_known`)
    _in_place(False)
    word, *_ = WORDS["ja"]
    _waits_on_studied(anki, "ja", word)
    _sync("ja")
    _sync("ja", full=True)
    assert word not in _known("ja") and word in word_marks.learning("ja") and _waiting("ja") == [(word, 1)]


def test_a_waiting_swaps_card_deleted_leaves_its_word_still_learning(anki):
    word, *_ = WORDS["ja"]
    _waits_on_studied(anki, "ja", word)
    del anki.cards[1]
    _sync("ja")
    _sync("ja", full=True)
    assert word not in _known("ja") and _waiting("ja") == [(word, 1)]


@pytest.mark.parametrize("language", ["ja", "zh"])
def test_a_new_swap_card_copied_onto_the_old_one_and_deleted_is_known_with_the_old_card_still_flagged(anki, language):
    # why (the user, 2026-12-21): Still learning only while the word's card is a new card — the learner may copy the
    # new card's sentence onto the old card (to keep its reviews) and delete the new one, leaving the old card
    # suspended and green; it is studied, so the word is known
    word, *_ = WORDS[language]
    anki.add(1, word)
    _sync(language)
    anki.set(1, suspended=True, flag=GREEN)
    _sync(language)
    entry, = swap_queue.waiting(language)
    swap_queue.made(language, entry["id"], 2001)
    anki.add(2, word, new=True, note=2001)
    _sync(language)
    assert word not in _known(language)                                # a new card: Still learning
    del anki.cards[2]                                                  # copied onto the old card, then deleted
    _sync(language)
    assert word in _known(language) and word not in word_marks.learning(language)
    _sync(language, full=True)
    assert word in _known(language)


def test_a_made_swaps_new_card_still_there_keeps_its_word_still_learning_with_the_old_card_flagged(anki):
    word, *_ = WORDS["ja"]
    anki.add(1, word)
    _sync("ja")
    anki.set(1, suspended=True, flag=GREEN)
    _sync("ja")
    entry, = swap_queue.waiting("ja")
    swap_queue.made("ja", entry["id"], 2001)
    anki.add(2, word, new=True, note=2001)
    _sync("ja")
    _sync("ja", full=True)
    assert word not in _known("ja") and word in word_marks.learning("ja")


def test_replace_reads_a_word_waiting_for_its_swap_known(anki):
    word, *_ = WORDS["ja"]
    _waits_on_studied(anki, "ja", word)
    dry = _replace("ja", dry_run=True)
    assert dry.total_after == 1
    _replace("ja")
    assert word in _known("ja") and word not in word_marks.learning("ja")
    _sync("ja")
    assert word in _known("ja")


# --- Anki closed, empty states, the record ----------------------------------------------------------------------- #
def test_a_sync_with_anki_closed_reads_nothing_and_changes_nothing(anki):
    word, *_ = WORDS["ja"]
    anki.add(1, word, suspended=True, flag=RED)
    anki.closed = True
    result, signal = anki_sync.sync_all("ja", URL, [DECK], [], _settings())
    assert result.error and signal is None
    assert not os.path.exists(review_loop.record_path("ja")) and _ignored("ja") == set()


def test_anki_closing_between_the_known_read_and_the_moves_keeps_the_known_words(anki, monkeypatch):
    word, *_ = WORDS["ja"]
    anki.add(1, word, suspended=True, flag=RED)
    monkeypatch.setattr(anki_connect, "multi", lambda *a, **k: (_ for _ in ()).throw(AnkiError("gone", kind="offline")))
    out = review_loop.read("ja", URL, [DECK], [], _settings())
    assert out["loop"] is None and "gone" in out["loop_error"] and _ignored("ja") == set()


def test_empty_states_no_decks_no_cards_no_files(anki):
    assert review_loop.read("ja", URL, [], [], _settings())["loop"] is None
    result, _ = _sync("ja")
    assert result.loop is None and _entries("ja") == [] and swap_queue.waiting("ja") == []


def test_an_unreadable_record_is_never_written_over(anki):
    path = review_loop.record_path("ja")
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        f.write("{not json")
    anki.add(1, WORDS["ja"][0], suspended=True, flag=RED)
    out = review_loop.read("ja", URL, [DECK], [], _settings())
    assert out["loop_error"] and out["loop"] is None and _ignored("ja") == set()     # why: the Known reading's
    with open(path, encoding="utf-8") as f:                                         # answer stands, the moves wait
        assert f.read() == "{not json"


def test_another_profiles_cards_are_their_own(anki):
    # why: card ids are a profile's own; switching DevTest -> User 1 and back must not queue a swap twice
    word, *_ = WORDS["ja"]
    anki.add(1, word, suspended=True, flag=GREEN)
    _sync("ja")
    anki.profile = "User 1"
    _sync("ja")
    anki.profile = "DevTest"
    result, _ = _sync("ja")
    assert result.loop is None and len(swap_queue.load("ja")) == 1


# --- the swap queue's contract ------------------------------------------------------------------------------------- #
def test_the_swap_queue_made_and_drop_and_nothing_ever_deletes_an_entry(anki):
    a, b, *_ = WORDS["ja"]
    anki.add(1, a, suspended=True, flag=GREEN)
    anki.add(2, b, suspended=True, flag=GREEN)
    _sync("ja")
    first, second = swap_queue.waiting("ja")
    assert set(first) == {"id", "word", "card", "note", "queued", "sync", "state", "made", "why"}
    assert swap_queue.made("ja", first["id"], 99)["made"]["note"] == 99
    assert swap_queue.drop("ja", second["id"], "ignored")["why"] == "ignored"
    assert swap_queue.waiting("ja") == [] and len(swap_queue.load("ja")) == 2
    with pytest.raises(ValueError):
        swap_queue.drop("ja", first["id"], "because")


def test_a_made_swap_undone_keeps_its_record_and_a_new_green_flag_queues_again(anki):
    # why: the queue is the one record of a swap — Swap's Undo turns a made entry undone (its new note kept for the
    # record), never a waiting or dropped one, never deletes it; the card flagged green again waits anew
    word, other, *_ = WORDS["zh"]
    anki.add(1, word, suspended=True, flag=GREEN)
    anki.add(2, other, suspended=True, flag=GREEN)
    _sync("zh")
    first, second = swap_queue.waiting("zh")
    assert swap_queue.undone("zh", first["id"]) is None                 # waiting: not made, nothing to undo
    swap_queue.made("zh", first["id"], 99)
    out = swap_queue.undone("zh", first["id"])
    assert out["state"] == "undone" and out["made"]["note"] == 99 and out["undone"]
    assert swap_queue.undone("zh", first["id"]) is None                 # twice is nothing more
    swap_queue.drop("zh", second["id"], "ignored")
    assert swap_queue.undone("zh", second["id"]) is None                # dropped: stays dropped
    assert swap_queue.waiting("zh") == [] and len(swap_queue.load("zh")) == 2
    anki.set(1, flag=0)
    _sync("zh")
    anki.set(1, flag=GREEN)                                             # flagged green again: a new entry
    _sync("zh")
    assert [s["card"] for s in swap_queue.waiting("zh")] == [1] and len(swap_queue.load("zh")) == 3


def test_ignore_wins_when_one_word_has_both_in_one_sync(anki):
    word, *_ = WORDS["ja"]
    anki.add(1, word, suspended=True, flag=RED)
    anki.add(2, word, suspended=True, flag=GREEN, note=2002)
    result, _ = _sync("ja")
    assert _ignored("ja") == {word} and _waiting("ja") == [] and result.loop["swap"] == 0


# --- the date known ------------------------------------------------------------------------------------------------ #
@pytest.mark.parametrize("language", ["ja", "zh"])
def test_every_entry_surasura_appends_keeps_the_date_it_became_known(anki, language):
    synced, marked, signal, *_ = WORDS[language]
    _baseline(language)
    anki.add(1, synced)
    anki.add(2, signal, suspended=True, tags=["marked"])
    _sync(language)
    word_marks.apply(language, [(marked, "known")])
    for entry in _entries(language):                                   # `created`: the date known, no copy of it
        assert entry["created"] and "knownAt" not in entry, entry


def test_a_swap_asked_with_a_line_keeps_its_line_id_through_undo():
    # why (journey v3 SPEC §6 / §3.3): the journey page queues a swap with the sentence the learner picked; a green
    # flag from Anki has none (Swap picks the line); Undo keeps the record whole
    word, *_ = WORDS["zh"]
    entry = swap_queue.add("zh", word, 7, 1007, "s1", line_id="ep03:0412")
    plain = swap_queue.add("zh", WORDS["zh"][1], 8, 1008, "s1")
    assert entry["line_id"] == "ep03:0412" and "line_id" not in plain
    swap_queue.drop_sync("zh", "s1")
    kept = {s["card"]: s for s in swap_queue.load("zh")}
    assert kept[7]["line_id"] == "ep03:0412" and kept[7]["why"] == "undone"


# --- the review's findings (register R-rows) ---------------------------------------------------------------------- #
def test_a_known_move_never_clears_an_ignore_made_by_hand_after_a_loop_swap(anki):
    # why (R2): the loop swapped the word, then the learner ignored it by hand; a later Known move on another card of it
    # must not take their own Ignore line away
    word, *_ = WORDS["ja"]
    _baseline("ja")
    anki.add(1, word, suspended=True, flag=GREEN)
    _sync("ja")
    word_marks.apply("ja", [(word, "ignore")])                         # by hand, in the window
    anki.add(2, word, suspended=True, tags=["marked"], note=2002)
    _sync("ja")
    assert word in _ignored("ja")


def test_a_swap_card_that_only_left_the_search_keeps_its_entry(anki):
    # why (R4): a leech tag (or Surasura's own tag, another deck) takes the card out of the search while it is still
    # Suspended + Green: the learner never took the swap back
    word, *_ = WORDS["zh"]
    anki.add(1, word, suspended=True, flag=GREEN)
    _sync("zh")
    anki.set(1, tags=["leech"])
    _sync("zh")
    assert _waiting("zh") == [(word, 1)]


@pytest.mark.parametrize("language", ["ja", "zh"])
def test_undo_of_a_swap_on_a_word_known_only_by_hand_brings_the_known_mark_back(anki, language):
    # why (R7): Still learning on a word known only in Surasura turns nothing (its mark just goes): Undo still finds it
    # as that sync left it and puts the Known back
    word, *_ = WORDS[language]
    word_marks.apply(language, [(word, "known")])
    anki.add(1, word, new=True, suspended=True, flag=GREEN)
    result, _ = _sync(language)
    assert word not in _known(language)
    review_loop.undo(language, result.loop["sync"])
    assert word_marks.marks(language).get(word) == "known"


def test_undo_of_an_ignore_over_a_word_known_both_ways_keeps_its_own_known_mark(anki):
    # why (R6): known by hand and by a studied card (an older file holds both entries); the red move turns the card's
    # entry and drops the hand mark — Undo puts both back (the hand mark is what a Replace keeps)
    word, *_ = WORDS["ja"]
    word_marks.apply("ja", [(word, "known")])
    path = os.path.join(get_user_files_path("ja"), "KnownWord.json")
    with open(path, encoding="utf-8") as f:
        data = json.load(f)
    data["words"].append(anki_sync._entry(word, 1001, "ja", anki_sync._now_iso()))
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False)
    anki.add(1, word, suspended=True, flag=RED)
    result, _ = _sync("ja")
    assert word not in _known("ja") and word in _ignored("ja")
    review_loop.undo("ja", result.loop["sync"])
    assert word_marks.marks("ja").get(word) == "known" and word in _known("ja") and word not in _ignored("ja")
    assert all(anki_sync._is_known(e) for e in _entries("ja"))


def test_a_swap_queue_that_cant_be_read_leaves_the_lists_recorded_and_queues_at_the_next_read(anki):
    # why (R1): the Ignore list written, the queue damaged: the sync keeps its record (its Undo) and the swap waits
    ignore, swap, *_ = WORDS["ja"]
    path = swap_queue.path("ja")
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        f.write("[broken")
    anki.add(1, ignore, suspended=True, flag=RED)
    anki.add(2, swap, suspended=True, flag=GREEN)
    out = review_loop.read("ja", URL, [DECK], [], _settings())
    assert out["loop_error"] and _ignored("ja") == {ignore} and out["loop"]["ignored"] == 1
    os.remove(path)
    _sync("ja")
    assert _waiting("ja") == [(swap, 2)]


# --- Still learning through Replace and the Graduated merge -------------------------------------------------------- #
def _replace(language, dry_run=False):
    result = anki_sync.replace(language, URL, [DECK], [], include_suspended=False, dry_run=dry_run)
    assert not result.error, result.error
    return result


def test_replace_reads_a_word_swapped_in_place_known(anki):
    # why: the start-over holds Still learning as the sync does, so it lets an in-place swap's word go the same way
    word, *_ = WORDS["ja"]
    _swapped_in_place(anki, "ja", word)
    _replace("ja")
    assert word in _known("ja") and word not in word_marks.learning("ja")
    _sync("ja")
    assert word in _known("ja")


@pytest.mark.parametrize("language", ["ja", "zh"])
def test_replace_keeps_a_still_learning_word_still_learning_until_a_new_card(anki, language):
    # why (WL ⑦): Replace starts the known words over from Anki — the same card a word was taken back from must not
    # make it known again there, and the mark must survive the start-over (a later sync holds it back too)
    word, other, *_ = WORDS[language]
    anki.add(1, word)
    anki.add(2, other)
    _sync(language)
    assert word_marks.apply(language, [(word, "learning")]).done
    dry = _replace(language, dry_run=True)
    assert dry.added == 1 and dry.total_after == 1                      # the numbers its confirmation states
    _replace(language)
    assert _known(language) == {other} and word in word_marks.learning(language)
    _sync(language, full=True)
    assert word not in _known(language)
    anki.add(3, word, note=int(time.time() * 1000) + 60_000)          # a new card for it, made after
    _replace(language)
    assert word in _known(language) and word not in word_marks.learning(language)
    assert not any(anki_sync._turned(e) for e in _entries(language))   # known again: nothing turned carried over


@pytest.mark.parametrize("language", ["ja", "zh"])
def test_a_new_card_makes_a_still_learning_word_known_while_its_old_studied_card_stays(anki, language):
    # why: the sync reads each word from the first note naming it — the old card, held back; the new card beside it
    # (made after the mark) must still make the word known, and its entry names that new card
    word, *_ = WORDS[language]
    anki.add(1, word)
    _sync(language)
    assert word_marks.apply(language, [(word, "learning")]).done
    new_note = int(time.time() * 1000) + 60_000
    anki.add(3, word, note=new_note)
    _sync(language, full=True)
    assert word in _known(language)
    assert [e.get("ankiNoteId") for e in _entries(language) if anki_sync._is_known(e)] == [new_note]


def test_replace_keeps_a_past_graduates_word_still_learning(anki):
    # why (R11): a past Graduate's word is kept by every replacer — but one the learner took back to Still learning
    # stays not known: kept, never raised or added back known
    word, other, *_ = WORDS["ja"]
    anki.add(2, other)
    _write_graduated("ja", [word])
    from app import graduated_merge
    assert graduated_merge.merge("ja")["added"] == 1
    assert word_marks.apply("ja", [(word, "learning")]).done
    _replace("ja")
    assert word not in _known("ja") and word in word_marks.learning("ja")
    assert any(e.get("source") == anki_sync.GRADUATED_SOURCE for e in _entries("ja"))    # kept, as it was turned
    path = os.path.join(get_user_files_path("ja"), "KnownWord.json")    # Migaku's and Jiten's replace: the same rule
    final, _kept, _dropped = anki_sync.replaced_words(path, "ja", [anki_sync._entry(other, None, "ja", "now")])
    assert {w["dictForm"] for w in final if anki_sync._is_known(w)} == {other}
    word_marks.apply("ja", [(word, None)])                              # the mark cleared: known again, as it was
    assert word in _known("ja")


@pytest.mark.parametrize("language", ["ja", "zh"])
def test_the_graduated_merge_never_raises_a_still_learning_word(anki, language):
    # why (WL ⑦): the one-time merge raises a listed word's not-known entries to known — never one the learner took
    # back to Still learning (it is marked a Graduate's word, its status kept); the list's other words are added known
    word, other, *_ = WORDS[language]
    anki.add(1, word)
    _sync(language)
    assert word_marks.apply(language, [(word, "learning")]).done
    _write_graduated(language, [word, other])
    from app import graduated_merge
    out = graduated_merge.merge(language)
    assert out["error"] is None and out["raised"] == 0 and out["added"] == 1
    assert _known(language) == {other} and word in word_marks.learning(language)
    _sync(language, full=True)
    assert word not in _known(language)
    word_marks.apply(language, [(word, None)])
    assert word in _known(language)


def _write_graduated(language, words):
    path = os.path.join(get_user_files_path(language), "GraduatedList.txt")
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        f.write("\n".join(words) + "\n")


# --- the second review's findings ---------------------------------------------------------------------------------- #
def test_clearing_a_window_ignore_keeps_a_still_learning_word_not_known(anki):
    # why: a swapped word (its card's entry turned) ignored in the window, then un-ignored, is Still learning again —
    # never known again from the card it was taken back from
    word, *_ = WORDS["ja"]
    anki.add(5, word)
    _sync("ja")
    anki.add(1, word, suspended=True, flag=GREEN)
    _sync("ja")
    assert word not in _known("ja")
    word_marks.apply("ja", [(word, "ignore")])
    word_marks.apply("ja", [(word, None)])
    assert word not in _known("ja") and word in word_marks.learning("ja")


def test_undo_of_an_older_sync_leaves_a_word_a_later_sync_moved_the_same_way(anki):
    # why: a swap, cleared in the window, then swapped again from another card: undoing the first sync must not
    # undo the second sync's move (both leave the word "learning")
    word, *_ = WORDS["ja"]
    anki.add(5, word)
    _sync("ja")
    anki.add(1, word, suspended=True, flag=GREEN)
    first, _ = _sync("ja")
    word_marks.apply("ja", [(word, None)])
    assert word in _known("ja")
    anki.add(2, word, suspended=True, flag=GREEN)
    second, _ = _sync("ja")
    assert word not in _known("ja")
    answer = review_loop.undo("ja", first.loop["sync"])
    assert answer["kept"] == [word] and word not in _known("ja") and (word, 2) in _waiting("ja")


def test_undo_of_an_older_known_move_leaves_the_word_a_later_sync_read_known_again(anki):
    # why: Known read, taken back to Still learning, then a fresh Known move read by a later sync — undoing the first
    # sync must not take away the known word the later sync wrote
    word, other, *_ = WORDS["ja"]
    anki.add(9, other, suspended=True, tags=["marked"])
    _sync("ja")
    known_signal.accept_offer("ja", URL)                              # the first read's offer: only `other`
    anki.add(1, word, suspended=True, tags=["marked"])
    _sync("ja")
    first = [s["id"] for s in review_loop.syncs("ja")]
    assert first and word in _known("ja")
    word_marks.apply("ja", [(word, "learning")])
    anki.set(1, suspended=False)
    _sync("ja")
    anki.set(1, suspended=True)                                        # a fresh Known move
    _sync("ja")
    assert word in _known("ja")
    later = [s["id"] for s in review_loop.syncs("ja") if s["id"] not in first]
    assert later, "the fresh Known move recorded its sync"
    for sync_id in first:
        review_loop.undo("ja", sync_id)
    assert word in _known("ja")
