"""RR-G2HMMV (2): many swaps made are ONE *Needs you* card (Sonic's yes, 2026-12-17, on a Send report: five swaps were
five cards, each its own click).

- Two or more swaps made (Connect's record's `swaps.made`, not answered): one card, *Swapped N words' sentences*; a
  row each — 「word」 · same card / new card / Add now — with its own Undo; *Keep all* and *Undo all* at its foot.
- One swap keeps today's card (its own words, Undo and OK).
- A swap made later joins the card (its key names the swaps: a new one counts again).
- *Keep all* answers each row's own key, so none comes back as a card of its own.

What a wrong answer would cost: a click per swap again; a row whose Undo undoes another swap; a kept swap back later.
Connect's record as `needs.read_connect` returns it; real ja / zh words.
"""
import pytest

from app.connect import swap
from app.services import needs as service

WORDS = {"ja": ("冒険", "約束", "魔法", "旅立ち", "勇者"), "zh": ("冒险", "约定", "魔法", "出发", "勇气")}
KINDS = ((swap.IN_PLACE, swap.BY_SWAP), (swap.NEW_CARD, swap.BY_JOURNEY), (swap.NEW_CARD, swap.BY_ADD_NOW),
         (swap.NEW_CARD, swap.BY_BAD_CARD), (swap.IN_PLACE, swap.BY_JOURNEY))


def _made(language, n, first_id=67):
    return [{"id": first_id + k, "word": WORDS[language][k], "at": f"2026-12-16T11:0{k}:00Z", "kind": KINDS[k][0],
             "kind_why": None, "by": KINDS[k][1]} for k in range(n)]


def _cards(made, answered=frozenset(), seen=frozenset()):
    connect = {"jobs": [], "needs": [], "gaps": [], "swaps": {"made": list(reversed(made)), "waits": [], "asks": []}}
    return [e for e in service.entries(None, connect=connect, seen=seen, answered=answered, cards_on=True)
            if e.kind == service.SWAPPED]


@pytest.mark.parametrize("language", ["ja", "zh"])
def test_one_swap_keeps_its_own_card_as_before(language):
    card, = _cards(_made(language, 1))
    assert card.title == service.STRINGS["swapped_same_title"].format(word=WORDS[language][0])
    assert card.actions == ("undo_swap_same", "leave_swap_same") and card.lines == ()


@pytest.mark.parametrize("language", ["ja", "zh"])
@pytest.mark.parametrize("n", [2, 5])
def test_two_or_more_swaps_are_one_card_with_a_row_and_an_undo_each(language, n):
    card, = _cards(_made(language, n))
    assert card.title == f"Swapped {n} words' sentences"
    assert card.actions == ("undo_swap_all", "leave_swap_all")
    assert len(card.lines) == n
    words = WORDS[language]
    how = {0: "same card", 1: "new card", 2: "Add now", 3: "new card", 4: "same card"}
    got = {ln.label: ln for ln in card.lines}
    for k in range(n):
        ln = got[words[k]]
        assert ln.text == f"「{words[k]}」 · {how[k]}"
        assert ln.actions == ("undo_swap_row",)
        assert ln.number == 67 + k, "the row's Undo acts on its own swap"
    assert sorted(card.data["ids"]) == [67 + k for k in range(n)]


@pytest.mark.parametrize("language", ["ja", "zh"])
def test_a_swap_made_later_joins_the_card_and_counts_again(language):
    two, = _cards(_made(language, 2))
    three, = _cards(_made(language, 3))
    assert len(three.lines) == 3 and three.key != two.key
    seen_two, = _cards(_made(language, 2), seen=frozenset({two.key}))
    assert not seen_two.unseen
    seen_three, = _cards(_made(language, 3), seen=frozenset({two.key}))
    assert seen_three.unseen, "a new swap in the card counts again"


@pytest.mark.parametrize("language", ["ja", "zh"])
def test_keep_all_answers_every_row_so_none_comes_back_alone(language):
    card, = _cards(_made(language, 3))
    keys = service.answer_keys(card)
    assert len(keys) == 3
    assert _cards(_made(language, 3), answered=frozenset(keys)) == []


@pytest.mark.parametrize("language", ["ja", "zh"])
def test_a_row_answered_leaves_the_card_and_the_last_one_left_is_its_own_card_again(language):
    made = _made(language, 3)
    singles = {m["id"]: f"{service.SWAPPED}:{m['id']}:{m['at']}" for m in made}
    card, = _cards(made, answered=frozenset({singles[67]}))
    assert len(card.lines) == 2 and 67 not in card.data["ids"]
    alone, = _cards(made, answered=frozenset({singles[67], singles[68]}))
    assert alone.lines == () and alone.data["id"] == 69, "one left: today's card"


@pytest.mark.parametrize("language", ["ja", "zh"])
def test_a_row_undone_leaves_the_rest_seen_and_a_new_swap_counts_again(language, tmp_path, monkeypatch):
    # review (G2HMMV): the card's key names its rows, so one row's Undo made a new key — counted as news on the tab
    # though the learner had just pressed it. Seen is each row's: the page marks every row, a new row counts again
    made = _made(language, 3)
    card, = _cards(made)
    marked = []
    monkeypatch.setattr(service, "mark_seen", lambda lang, keys: marked.extend(keys) or len(keys))
    service.mark_all_seen(language, [card])
    assert set(card.data["rows"]) | {card.key} == set(marked)
    seen = frozenset(marked)
    singles = {m["id"]: f"{service.SWAPPED}:{m['id']}:{m['at']}" for m in made}
    two, = _cards(made, answered=frozenset({singles[68]}), seen=seen)
    assert len(two.lines) == 2 and not two.unseen, "a row gone is no news"
    more, = _cards(made + _made(language, 4)[3:], seen=seen)
    assert len(more.lines) == 4 and more.unseen, "a new swap is"


# --- FRICTION-SETTINGS C5 / UXC 1 / UXC 7 (PROVISIONAL): what ran by itself is a toast, never asked ------------------ #
@pytest.mark.parametrize("kind,data,how", [
    (service.TIDIED, {"id": 4, "cards": 37}, "gone"),                       # C5: an automatic Tidy — Put back… keeps it
    (service.TIDIED, {"id": 5, "cards": 12, "unsaved": True}, None),        # its backup didn't read back: a card
    (service.AUTO_MOVED, {"band": "rare", "was": "common"}, "gone"),        # UXC 7: news, *Level…* on the toast
    (service.SWAPPED, {"id": 67, "word": "冒険", "why": None}, "gone"),      # UXC 1: asked for, done — its toast's Undo
    (service.SWAPPED, {"ids": [67, 68], "rows": ["a", "b"]}, "gone"),       # many swaps, one card: the same
    (service.SWAPPED, {"id": 68, "word": "约定", "why": "swapped_why_hand"}, None),   # fell back, its reason: a card
    (service.SWAP_WAITS, {"words": ["魔法"]}, None),
    (service.SHELVED, {"runs": ["r"], "cards": 3}, None),
])
def test_news_of_what_ran_by_itself_is_toasted_and_only_that(kind, data, how):
    entry = service.Entry(key=f"{kind}:x", kind=kind, title="t", lines=(), actions=(), unseen=True, say="", data=data)
    assert service.toasted(entry) == how
