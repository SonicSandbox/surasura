"""SPOILER-SAFE's switch-on offer (*Swap N sentences*, `connect/spoiler_offer.py`): a card studied between the offer and
the press is never swapped (CONNECT-SWEEP item 1).

Why: the offer is worked out once, at Connect's look after *Spoilers* is turned on, from the cards never studied then
(`_never_studied`: `reps` 0) — "Studied cards are never in it". It stays on *Needs you* until answered, minutes or
days; a card studied meanwhile was still asked for a new sentence at *Swap them*, since nothing on the way checks
study (`swap.make_card` and the swap look are meant for studied cards too: the loop's ⇄ lives in reviews). So the
press asks Anki again: a card studied since is left as it is and the press says so; one gone from Anki is left too;
Anki closed at the press asks nothing (the card stays on *Needs you*, the press says why).

What a wrong answer costs: a card the learner has been reviewing gets its sentence rewritten (or a second card made
beside it) by an offer that promised to touch only cards never studied. Real lines (tests/Test Resources' words, the
spoiler-safe suite's own), a real ledger; AnkiConnect's two reads faked (`test_spoiler_safe._Anki`).
"""
import pytest

from tests.test_spoiler_safe import WAITERS, _made, _offer_world

URL = "http://127.0.0.1:8765"
ON = {"logic": {"spoilers": "none"}}


@pytest.mark.parametrize("language", ["ja", "zh"])
def test_a_card_studied_since_the_offer_is_left_as_it_is_and_the_rest_are_swapped(monkeypatch, tmp_path, language):
    # why: the offer counted 101 and 104 never studied; the learner reviews 101 before pressing *Swap them*
    (fw, fr), (ow, orr) = WAITERS[language]
    offer_mod, ledger, anki, asked = _offer_world(monkeypatch, tmp_path, language, frozenset(), {fw, ow})
    with ledger:
        _made(ledger, language, 2, [(101, fw, fr, "a")])
        _made(ledger, language, 3, [(104, ow, orr, "d")])
        offer_mod.check(ledger, language, ON, URL)
        assert offer_mod.offer(language, ledger.conn)["cards"] == 2
        anki.reps[101] = 3                                  # studied on the phone since the offer
        studied = []
        assert offer_mod.accept(language, ledger, url=URL, studied=studied) == 1
        assert [k["old_note"] for _a, k in asked] == [104], "only the card still never studied is swapped"
        assert studied == [fw], "the press says which card it left"
        cards = {c["note"]: c for c in offer_mod._load(ledger.conn, language)["cards"]}
        assert cards[101].get("studied") is True and not cards[101].get("asked")
        assert offer_mod.offer(language, ledger.conn) is None, "answered: the offer is gone from Needs you"


@pytest.mark.parametrize("language", ["ja", "zh"])
def test_the_press_without_an_address_reads_anki_at_the_learners_own(monkeypatch, tmp_path, language):
    # why: the window's worker hands no address; the press still asks Anki (Settings' address), never swaps unread
    from app import anki_connect
    (fw, fr), _other = WAITERS[language]
    offer_mod, ledger, anki, asked = _offer_world(monkeypatch, tmp_path, language, frozenset(), {fw})
    own = "http://127.0.0.1:8766"                           # the learner's own AnkiConnect port, not the default
    monkeypatch.setattr(anki_connect, "address", lambda _settings=None: own)
    urls = []
    find = anki.find_cards
    monkeypatch.setattr(anki_connect, "find_cards", lambda url, query: urls.append(url) or find(url, query))
    with ledger:
        _made(ledger, language, 2, [(101, fw, fr, "a")])
        offer_mod.check(ledger, language, ON, URL)
        anki.reps[101] = 1
        anki.asked.clear()
        urls.clear()
        assert offer_mod.accept(language, ledger) == 0 and asked == []
        assert anki.asked, "Anki was asked at the press"
        assert urls and set(urls) == {own}, "the press reads Anki at the address Settings names"


def test_anki_closed_at_the_press_asks_nothing_and_the_offer_waits(monkeypatch, tmp_path):
    # why: a card that can't be checked is never swapped: the press fails with Anki's words, the card stays
    from app import anki_connect
    (fw, fr), _other = WAITERS["ja"]
    offer_mod, ledger, _anki, asked = _offer_world(monkeypatch, tmp_path, "ja", frozenset(), {fw})
    with ledger:
        _made(ledger, "ja", 2, [(101, fw, fr, "a")])
        offer_mod.check(ledger, "ja", ON, URL)

        def closed(*_a, **_k):
            raise anki_connect.AnkiError("Anki isn't open")
        monkeypatch.setattr(anki_connect, "find_cards", closed)
        with pytest.raises(anki_connect.AnkiError):
            offer_mod.accept("ja", ledger, url=URL)
        assert asked == [] and offer_mod.offer("ja", ledger.conn)["cards"] == 1


def test_a_card_deleted_since_the_offer_is_left_too_and_never_called_studied(monkeypatch, tmp_path):
    # why: a card the learner deleted has no sentence to give a better one to: never a new card for it here
    (fw, fr), (ow, orr) = WAITERS["ja"]
    offer_mod, ledger, anki, asked = _offer_world(monkeypatch, tmp_path, "ja", frozenset(), {fw, ow})
    with ledger:
        _made(ledger, "ja", 2, [(101, fw, fr, "a"), (102, ow, orr, "b")])
        offer_mod.check(ledger, "ja", ON, URL)
        del anki.reps[102]                                  # deleted in Anki since
        studied = []
        assert offer_mod.accept("ja", ledger, url=URL, studied=studied) == 1
        assert [k["old_note"] for _a, k in asked] == [101] and studied == []
