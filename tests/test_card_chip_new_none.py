"""CARDS-SAY: a ✓'s hover says how many of the episode's new words have no card yet (PROVISIONAL words: *3 new words
have no card yet*) — of the very words its *N new* counts beside it — and the cards it has are said as what they are:
*left to study* once that count is in, *made* until then, on the hover and for a screen reader alike.

What a wrong answer costs: a word called "no card" that has one (made since the last Generate, in Anki's new cards, made
from another episode), the same word said on two lines, or *1 card left to study* said of a card already learned.
Japanese and Chinese: real files in a real token store for the counter, hand-made feed rows for the hover.
"""
import json
import random

import pytest

from app.services import view_rows as vr
from tests.test_card_chip import Lib, _settle, _tokenized
from tests.test_view_rows import WORKS
from tests.test_view_rows_card_chip import CARDS, _three_shows


@pytest.fixture(scope="module")
def _built(tmp_path_factory):
    made = {}

    def get(language):
        if language not in made:
            made[language] = _tokenized(str(tmp_path_factory.mktemp(f"chip-new-{language}")), language)
        return made[language]
    return get


@pytest.fixture(params=["ja", "zh"])
def lib(request, tmp_path, _built):
    return Lib(str(tmp_path), request.param, _built(request.param))


@pytest.fixture(autouse=True)
def _works():
    WORKS.clear()
    yield
    WORKS.clear()


class _New:
    """The window's numbers as the counter asks them: {item: its new words}, a version; each word with its spellings."""

    def __init__(self, lib):
        self.version, self.asked = 1, []
        first, second = (sorted(w for w in lib.words[i] if len(w) > 1) for i in (1, 2))
        pick = random.Random(3)
        one = pick.sample(first, 4)
        self.words = {1: one, 2: pick.sample([w for w in second if w not in one], 3)}

    def __call__(self, item):
        self.asked.append(item)
        got = self.words.get(item)
        return None if got is None else [(w,) for w in got]


def _counter(lib, new, got=None):
    chips = lib.chips(got)
    chips.new_words = new
    return chips


def _ask(chips, lib, new, items=(1, 2), rows=((1, 2),)):
    chips.want(lib.ask(items), rows, new.version)
    _settle(chips)
    return chips.answers()


def test_new_words_with_no_card_are_counted_an_episode_and_a_row_and_a_card_made_since_leaves_the_count(lib):
    """The cards come after the Generate the numbers are of (they still call the word new): a card Connect just made, a
    new card of Anki's, one studied, or one made from another episode takes its word off the line at once."""
    new = _New(lib)
    chips = _counter(lib, new)
    try:
        got = _ask(chips, lib, new)
        assert got[("new", 1)] == (4, 4) and got[("new", 2)] == (3, 3) and got[("new", (1, 2))] == (7, 7)
        lib.made = {1: {new.words[1][0]}}                                   # Connect made one from it
        chips.want({1: (lib.rel[1], 1, 9)}, (), new.version)
        _settle(chips)
        assert chips.answers()[("new", 1)] == (4, 3) and chips.answers()[("new", (1, 2))] == (7, 6)
        lib.made[2] = {new.words[1][1]}                                     # ... and one of its words from episode 2
        chips.want({2: (lib.rel[2], 1, 9)}, (), new.version)
        _settle(chips)
        assert chips.answers()[("new", 1)] == (4, 2)
        lib.backlog, lib.stamp[0] = {new.words[1][2]}, 1                    # a new card of Anki's own
        chips.studied({new.words[1][3]})                                    # one studied
        _settle(chips)
        assert chips.answers()[("new", 1)] == (4, 0) and chips.answers()[("new", 2)] == (3, 3)
        assert chips.answers()[("new", (1, 2))] == (7, 3)
    finally:
        chips.close()


def test_other_numbers_read_the_new_words_again_and_the_same_ones_ask_nothing(lib):
    """A drop moves words between episodes with no count of theirs moving: every new version reads them again; an ask
    with the same version reads none."""
    new = _New(lib)
    chips = _counter(lib, new)
    try:
        lib.made = {1: {new.words[1][0]}}
        assert _ask(chips, lib, new)[("new", 1)] == (4, 3)
        new.asked.clear()
        _ask(chips, lib, new)
        chips.known_moved()
        _settle(chips)
        assert new.asked == []
        swapped = new.words[1][0]                                           # the carded word is episode 2's now
        new.words = {1: new.words[1][1:] + new.words[2][:1], 2: [swapped] + new.words[2][1:]}
        new.version = 2
        chips.want({}, (), 2)
        _settle(chips)
        assert sorted(new.asked) == [1, 2]
        assert chips.answers()[("new", 1)] == (4, 4) and chips.answers()[("new", 2)] == (3, 2)
        new.words, new.version = {}, 3                                      # a plan that can't be followed: no figure
        chips.want({}, (), 3)
        _settle(chips)
        assert not any(type(k) is tuple and k[0] == "new" for k in chips.answers())
    finally:
        chips.close()


def test_nothing_is_said_where_the_cards_cant_be_known(lib):
    """Anki's new cards never read (no sync yet), the words made unreadable, or the new words themselves: the ✓ keeps its
    count, and no number of words without a card is handed on."""
    new = _New(lib)
    for break_it in ("never synced", "made unreadable", "numbers fail"):
        chips = _counter(lib, new)
        if break_it == "never synced":
            chips._backlog_stamp = lambda _l: None
        elif break_it == "made unreadable":
            chips._read_made = lambda _l, _ids: None
        else:
            chips.new_words = lambda _item: 1 // 0
        try:
            got = _ask(chips, lib, new)
            assert not any(type(k) is tuple and k[0] == "new" for k in got), break_it
            assert 1 in got, break_it
        finally:
            chips.close()
            _settle(chips)


def test_a_word_named_as_having_got_no_card_is_not_counted_again_and_neither_is_kept_on_disk(lib):
    new = _New(lib)
    chips = _counter(lib, new)
    chips._read_listed = lambda _l, ids: {i: {} for i in ids}
    chips._read_left = lambda _l, ids: {i: [{"word": new.words[1][0], "why": "…"}] if i == 1 else [] for i in ids}
    try:
        got = _ask(chips, lib, new)
        assert got[("left", 1)] == ((new.words[1][0], "…"),) and got[("new", 1)] == (4, 3)
        assert got[("new", (1, 2))] == (7, 6)
        chips._save(now=True)
        kept = json.load(open(lib.cache, encoding="utf-8"))
        assert sorted(kept["rows"]) == ["1,2"] and kept["levels"] == {}
    finally:
        chips.close()


def test_a_card_under_another_spelling_of_the_word_or_the_other_kana_is_its_card(tmp_path, _built):
    lib = Lib(str(tmp_path), "ja", _built("ja"))
    lib.backlog = {"逃げだす", "スルリ"}
    chips = lib.chips()
    chips.new_words = lambda _item: [("逃げ出す", "逃げだす"), ("するり",), ("手紙",)]
    try:
        chips.want(lib.ask((1,)), (), 1)
        _settle(chips)
        assert chips.answers()[("new", 1)] == (3, 1)
    finally:
        chips.close()


# --- the rows ------------------------------------------------------------------------------------------------------ #
ANSWERS = {1: (1, 10), 2: (5, 4), 3: (0, 2), (1, 2, 3): (6, 16), ("new", 1): (3, 3), ("new", 2): (4, 1),
           ("new", 3): (2, 0), ("new", (1, 2, 3)): (9, 4)}
NUMBERS = {1: (80, 100, 3), 2: (90, 100, 4), 3: (95, 100, 2), 4: (90, 100, 5)}


@pytest.mark.parametrize("language", ["ja", "zh"])
def test_the_hover_says_the_new_words_with_no_card_one_as_one_and_none_not_at_all(language):
    row = vr.build(_three_shows(language), WORKS, {}, numbers=(1, NUMBERS), cards=CARDS, elsewhere=ANSWERS,
                   language=language).rows[0]
    one, two, three = (e.status.tip for e in row.episodes)
    assert one == ("1 card left to study · 11 of its words have cards, 10 known · 9 made from this episode\n"
                   "3 new words have no card yet")
    assert two.endswith("\n1 new word has no card yet")
    assert "no card yet" not in three
    assert row.status.tip.endswith("made from its 3 episodes\n4 new words have no card yet")


@pytest.mark.parametrize("language", ["ja", "zh"])
def test_the_line_waits_while_its_count_is_of_another_number_or_the_last_plans(language):
    """The figure beside it moved (a drop) and the counter hasn't answered for it, or it is the last plan's, kept faded:
    no line, never a number of other words."""
    from app.services.moves import Kept
    items = _three_shows(language)
    moved = vr.build(items, WORKS, {}, numbers=(2, {**NUMBERS, 1: (80, 100, 2)}), cards=CARDS, elsewhere=ANSWERS,
                     language=language).rows[0]
    assert "no card yet" not in moved.episodes[0].status.tip and "no card yet" not in moved.status.tip
    assert "no card yet" in moved.episodes[1].status.tip
    for numbers in (Kept(NUMBERS), {}):
        row = vr.build(items, WORKS, {}, numbers=(3, numbers), cards=CARDS, elsewhere=ANSWERS, language=language).rows[0]
        assert not any("no card yet" in s.tip for s in [row.status, *(e.status for e in row.episodes)])


@pytest.mark.parametrize("language", ["ja", "zh"])
def test_the_line_moves_its_row_alone_and_stays_through_a_drop_and_the_first_screens_cache(language):
    items, cache = _three_shows(language), vr.RowCache()
    build = lambda answers: vr.build(items, WORKS, {"mine_line": 20}, numbers=(1, NUMBERS), cards=CARDS,    # noqa: E731
                                     elsewhere=answers, cache=cache, language=language)
    before = build(ANSWERS)
    after = build({**ANSWERS, ("new", 1): (3, 2)})
    assert after.rows[0].episodes[0].status.tip.endswith("\n2 new words have no card yet")
    assert after.rows[1] is before.rows[1] and after.rows[2] is before.rows[2]
    rows, changed = vr.topped(after.rows, 2)
    assert changed and rows[0].episodes[0].status == after.rows[0].episodes[0].status
    assert rows[0].status.tip == after.rows[0].status.tip
    back = vr.from_cache(json.loads(json.dumps(vr.to_cache(after))))
    assert back.rows[0].episodes[0].status.tip == after.rows[0].episodes[0].status.tip
    old = json.loads(json.dumps(vr.to_cache(after)))                   # a cache from before: a field less, each
    at, ep_at = vr.Row._fields.index("new_none"), vr.Episode._fields.index("new_none")
    for r in old["rows"]:
        for e in r[vr.Row._fields.index("episodes")]:
            del e[ep_at:]
        del r[at]
    assert [r.title for r in vr.from_cache(old).rows] == [r.title for r in after.rows]


@pytest.mark.parametrize("language", ["ja", "zh"])
def test_cards_are_left_to_study_once_counted_and_made_until_then_on_the_hover_and_for_a_screen_reader(language):
    """Before, a screen reader said *1 in Anki* of an episode with eleven cards, one of them left to study."""
    items = _three_shows(language, finished=True)
    fin = {7: (1, 4), 8: (0, 2), (7, 8): (1, 6)}
    cards = {**CARDS, 7: 5, 8: 2}
    view = vr.build(items, WORKS, {}, numbers=(1, NUMBERS), cards=cards, elsewhere={**ANSWERS, **fin}, language=language)
    row = view.rows[0]
    said = [vr.spoken(e.status, e.elsewhere) for e in row.episodes]
    assert said == ["1 card left to study", "5 cards left to study", "In Anki, no cards left to study"]
    assert "6 cards left to study" in row.accessible
    assert view.finished[0].rows[0].accessible.endswith(" · 1 card left to study")
    made = vr.build(items, WORKS, {}, numbers=(1, NUMBERS), cards=cards, language=language)
    row = made.rows[0]
    assert [e.status.label for e in row.episodes] == ["9", "4", "2"]
    assert row.episodes[0].status.tip == "9 cards made from this episode"
    assert row.status.tip == "15 cards made from its 3 episodes" and "15 cards made" in row.accessible
    assert made.rows[1].episodes[1].status.tip == "1 card made from this episode"
    assert vr.spoken(made.rows[1].episodes[1].status) == "1 card made"
    assert made.finished[0].rows[0].accessible.endswith(" · 7 cards made")
    for r in made.rows + made.finished[0].rows:
        assert "left to study" not in r.accessible + r.status.tip


# --- the window's numbers and its reader ----------------------------------------------------------------------------- #
def test_the_numbers_hand_the_new_words_only_of_a_plan_they_follow():
    """The plan out of date, its figures kept faded (or none read): no words, so no line over another order's figure."""
    import threading
    import types

    from app.services import moves
    engine = types.SimpleNamespace(new_words=lambda item: [("手紙",)] if item == 5 else None)
    numbers = moves.Numbers.__new__(moves.Numbers)
    numbers._lock, numbers._engine, numbers._shown = threading.Lock(), engine, (engine, (1, 1))
    assert numbers.new_words(5) == [("手紙",)] and numbers.new_words(6) is None
    numbers._engine = None
    assert numbers.new_words(5) is None
    numbers._shown = None
    assert numbers.new_words(5) is None


@pytest.mark.parametrize("language", ["ja", "zh"])
def test_the_reader_tells_the_counter_of_new_numbers_even_where_no_mined_row_moved(language):
    """A drop can trade a new word for another with every *N new* the same: no row is built again, and the counter must
    still read its words again; with nothing moved it is asked nothing."""
    from tests.test_view_rows_card_chip import _Counter, _reader, _wait
    counter, told = _Counter(language), []
    real = counter.want
    counter.want = lambda asks, rows=(), numbers=None: (told.append(numbers), real(asks, rows))
    _seed, reader, views = _reader(language, counter, {})
    table, version = reader.numbers()[1], [1]

    class _Numbers:                                          # (its `changed`: no row's figures moved)
        def __call__(self):
            return version[0], table

        def changed(self, _since):
            return set()
    reader.numbers = _Numbers()
    reader.start()
    try:
        assert _wait(lambda: views and views[-1].state == "full" and told and told[-1] == 1)
        asks = len(told)
        reader.refresh()
        version[0] = 2
        reader.refresh()
        assert _wait(lambda: told[-1] == 2)
        assert len(told) == asks + 1, "once for the new version"
    finally:
        reader.stop()
