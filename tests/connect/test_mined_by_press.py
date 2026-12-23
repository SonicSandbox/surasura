"""MINED-BY-PRESS: one card pressed for (⇄, *Add now*) never stands for its episode's own mining.

A press is a job of its own (kind `swap`), and once done it read as the whole episode's: `has_work` / `mined` took any
finished job for it. So an episode a card was pressed from entered the top 20 later and got no cards of its own, and its
row said ✓ with no *Mine now* — a learner's words skipped, silently. Held here: every reader asks the one rule
(`ledger.MINED`, `stone_plan.in_anki`), the episodes an older Surasura let pass are asked about once, on one *Needs you*
card (never a pile of cards made by themselves after an update), and no word gets a second card. A real store, inbox, ledger, runner, status, feed and rows; real words; no Anki.
"""
import types

import pytest

from app.connect import actions, feed, inbox, library, runner, status, swap
from app.connect import ledger as book
from app.connect.ledger import DONE, LEVEL, MINE, SWAP, Ledger, stamp
from app.services import needs, stone_plan, view_rows
from tests import connect_helpers as c
from tests.cli_helpers import same_token_store_as_the_children  # noqa: F401  (autouse)
from tests.connect import test_press_power as pp

WORD = {"ja": ("努力", "どりょく"), "zh": ("明天", "míngtiān")}


@pytest.fixture()
def ledger(tmp_path):
    with Ledger(str(tmp_path / "ledger.sqlite")) as led:
        yield led


def _press(led, item, lang="ja", state=DONE, note=501):
    """One card pressed for from `item`, as Swap leaves it: its job ended, its note recorded."""
    job = led.queue_swap(lang, item, *WORD[lang], stamp(), store_id="s1")
    assert job is not None
    led.set_state(job, state)
    if state == DONE:
        led.record_outcomes(job, 1, [{"word": WORD[lang][0], "reading": WORD[lang][1], "outcome": "made", "note_id": note}])
    return job


def _library(lang, line=2):
    c.library(lang)
    with c.store(lang) as s:
        s.bookkeeping({"mine_line": line}, copy_carries=True)
    _look(lang)                                         # Connect on: the watermark
    with c.store(lang) as s:
        return s.ids("now")[-1]


def _look(lang):
    with c.store(lang) as s, Ledger() as led:
        return inbox.consume(s, lang, led)


def _forget_the_look(lang):
    """As an older Surasura leaves it: it never looked for the episodes it held back."""
    with Ledger() as led, led.transaction():
        led.conn.execute("DELETE FROM meta WHERE key = ?", (book.HELD_BACK + lang,))


def _gaps(lang):
    with Ledger() as led:
        return [g["items"] for g in led.gaps(lang)]


def _own(lang, item):
    with Ledger() as led:
        return [(j["kind"], j["state"]) for j in led.jobs(lang) if j["item_id"] == item and j["kind"] != SWAP]


@pytest.mark.parametrize("press", [DONE, "queued", "waiting"])
@pytest.mark.parametrize("lang, source", [("ja", "file"), ("zh", "file"), ("ja", "book"), ("ja", "youtube")])
def test_an_episode_a_card_was_pressed_from_is_mined_when_it_enters_the_top_20(lang, source, press):
    item = _library(lang)
    with c.store(lang) as s, s._writing():
        s.conn.execute("UPDATE items SET source_type = ? WHERE id = ?", (source, item))
    with Ledger() as led:
        _press(led, item, lang, state=press)
    with c.store(lang) as s:
        library.place(s, item, "now", source="user")
    assert _look(lang)["queued"] == [item]
    assert _own(lang, item) == [(MINE, "queued")]
    assert _look(lang)["queued"] == [], "once: never queued again while it waits"


def _let_pass(lang, item):
    """The older look: the item's entry into the top 20 read and thrown away, no job made."""
    with c.store(lang) as s:
        library.place(s, item, "now", source="user")
        s.advance_reader(library.READER, library.log_seq(s))
    _forget_the_look(lang)


@pytest.mark.parametrize("lang", ["ja", "zh"])
@pytest.mark.parametrize("dropped_before", [False, True])
def test_an_episode_an_older_surasura_let_pass_is_asked_about_once_and_made_on_the_yes(lang, dropped_before):
    # why: its entry was read and thrown away; the log keeps no copy of a read event. Never queued by itself: up to
    # twenty episodes' cards at once, and one high in the study order goes past the cap (`Steps.slides_in`)
    item = _library(lang)
    with Ledger() as led:
        if dropped_before:                              # queued, left the line before its mining, pressed, back again
            led.queue(lang, item, "user", 1, store_id="s1")
            led.drop(lang, item, book.LEFT_TOP)
        press = _press(led, item, lang)
    _let_pass(lang, item)
    got = _look(lang)
    assert (got["queued"], got["missed"], _gaps(lang)) == ([], [item], [[item]])
    entry = [e for e in needs.entries(None, connect=needs.read_connect(lang)) if e.kind == needs.GAP]
    assert [e.title for e in entry] == ["1 episode in the top 20 has only the cards you picked one by one"]
    _look(lang)
    assert _gaps(lang) == [[item]], "asked once"
    with Ledger() as led:
        gap = led.gaps(lang)[0]["id"]
    assert actions.make_cards(lang, gap, store_id="s1") == 1
    assert _own(lang, item)[-1] == (MINE, "queued")
    with Ledger() as led:
        jobs = {j["id"]: (j["kind"], j["state"]) for j in led.jobs(lang)}
        assert jobs[press] == (SWAP, DONE), "the ledger's rows stand as they were"


@pytest.mark.parametrize("ends", [[("failed", "stopped")], [("undone", "you undid this batch")], [(DONE, None)],
                                  [("dropped", "left: ask undone")], [(DONE, None), ("dropped", book.LEFT_TOP)],
                                  [("failed", "stopped"), ("dropped", book.LEFT_TOP)]])
def test_an_episode_with_an_end_of_its_own_is_never_named_by_the_first_look(ends):
    item = _library("ja")
    with Ledger() as led:
        for state, reason in ends:
            job = led.queue("ja", item, "user", 1, store_id="s1") or led.ask("ja", item, stamp(), store_id="s1")[1]
            led.set_state(job, state, reason=reason)
        _press(led, item)
    _let_pass("ja", item)
    assert _look("ja")["queued"] == [] and _gaps("ja") == []


def test_one_whose_best_sentence_waits_is_named_all_the_same():
    # why: that job holds the item's one open job; passed by, the look's mark would lose the episode for good
    item = _library("ja")
    with Ledger() as led:
        led.queue_level("ja", item, [WORD["ja"]], source=book.BEST_SOURCE, store_id="s1")
    _let_pass("ja", item)
    _look("ja")
    assert _gaps("ja") == [[item]]


@pytest.mark.parametrize("lang", ["ja", "zh"])
def test_its_card_never_says_an_episode_has_cards_it_has_none_of(lang):
    # why: a press waiting at the older look, its line moved to another episode since: let pass all the same, with no card
    item = _library(lang)
    with Ledger() as led:
        press = _press(led, item, lang, state="waiting")
    _let_pass(lang, item)
    with Ledger() as led:
        led.set_state(press, "dropped")
    _look(lang)
    assert _gaps(lang) == [[item]], "asked about: nothing else would mine it"
    entry, = [e for e in needs.entries(None, connect=needs.read_connect(lang)) if e.kind == needs.GAP]
    assert entry.title == "1 episode in the top 20 has no cards of its own"


def test_its_card_counts_what_is_left_and_goes_once_none_is(monkeypatch):
    # why: *Mine now* on one of them, and the card went on saying two
    first, second = _library("ja", line=20), None
    with c.store() as s:
        second = s.ids("now")[-2]
    with Ledger() as led:
        _press(led, first)
        _press(led, second, note=502)
    _forget_the_look("ja")
    _look("ja")

    def titles():
        return [e.title for e in needs.entries(None, connect=needs.read_connect("ja")) if e.kind == needs.GAP]
    assert titles() == ["2 episodes in the top 20 have only the cards you picked one by one"]
    with Ledger() as led:
        own = led.ask("ja", first, stamp(), store_id="s1")[1]
    assert titles() == ["1 episode in the top 20 has only the cards you picked one by one"]
    with Ledger() as led:
        led.set_state(own, "undone")
        gap = led.gaps("ja")[0]["id"]
    assert actions.make_cards("ja", gap, store_id="s1") == 1, "the one it names; never the one you undid since"
    assert _own("ja", second) == [(MINE, "queued")]
    assert titles() == [] and [g["id"] for g in needs.read_connect("ja")["gaps"]], "its answer is kept while it stands"


def test_a_card_pressed_after_the_first_look_brings_no_card_in_needs_you():
    # why: an episode in the top 20 since before Connect was on, a card pressed from it today: nothing was held back
    item = _library("ja", line=20)
    _look("ja")
    with Ledger() as led:
        _press(led, item)
    _look("ja")
    assert _gaps("ja") == []


def test_the_first_look_leaves_an_episode_past_the_top_20_and_one_with_its_receipt_alone():
    item = _library("ja")
    with Ledger() as led:
        _press(led, item)
    _forget_the_look("ja")
    _look("ja")
    assert _gaps("ja") == [], "past the line: its entry will queue it"
    with c.store() as s:
        s.receipt(item, "2026-12-20T00:00:00Z")
    _let_pass("ja", item)
    _look("ja")
    assert _gaps("ja") == [], "mined, its ledger lost since: the receipt says so"


def test_a_first_run_still_waiting_for_its_yes_holds_them_and_looks_again(monkeypatch):
    item = _library("ja")
    with Ledger() as led:
        _press(led, item)
    _let_pass("ja", item)
    monkeypatch.setattr(inbox, "first_run_waits", lambda *_a: True)
    _look("ja")
    assert _gaps("ja") == [], "setup's own line asks about them already"
    monkeypatch.setattr(inbox, "first_run_waits", lambda *_a: False)
    _look("ja")
    assert _gaps("ja") == [[item]]


def test_a_gaps_card_that_names_them_is_the_only_one(monkeypatch):
    # why: *Leave them* on that card must hold, whether it came with this look or years before
    monkeypatch.setattr(inbox, "_waits_for_books", lambda *_a: False)       # (the sample's last file is a text)
    item = _library("ja")
    with Ledger() as led:
        _press(led, item)
    with c.store() as s:
        library.place(s, item, "now", source="user")
        with s._writing():
            s.conn.execute("DELETE FROM placement_log")
    _forget_the_look("ja")
    got = _look("ja")
    assert got["reconciled"] and item in got["missed"] and got["queued"] == [] and len(_gaps("ja")) == 1
    title = [e.title for e in needs.entries(None, connect=needs.read_connect("ja")) if e.kind == needs.GAP][0]
    assert title.startswith("Surasura lost track of your moves"), "it did: that card keeps its words"
    _forget_the_look("ja")
    _look("ja")
    assert len(_gaps("ja")) == 1


@pytest.mark.parametrize("lang, own, word", [("ja", 1, "努力"), ("zh", 1, "明天")])
def test_the_episodes_own_mining_makes_every_other_word_and_never_the_pressed_one_again(ledger, tmp_path, monkeypatch, lang,
                                                                                        own, word):
    monkeypatch.setattr(swap, "states", lambda _l: lambda _w, _r="": None)
    monkeypatch.setattr(swap, "old_card_of", lambda *a, **k: None)
    monkeypatch.setattr(swap, "_resolve_line_id", lambda _s, _l, _id, word=None, line=None: pp.LINES[word])
    monkeypatch.setattr(pp.sentences, "swap_key", lambda _l, w, reading, _own: (w, reading))
    pp._press(ledger, word, lang=lang)
    pp._run(ledger, tmp_path, lang)
    assert not ledger.mined(lang, own) and own not in ledger.mined_items(lang)
    steps, _ = pp._run(ledger, tmp_path, lang, queue={lang: [own]})
    words = [n["word"] for n in steps.anki.notes().values()]
    assert len(words) > 1 and len(words) == len(set(words)), words
    assert ledger.mined(lang, own)


@pytest.mark.parametrize("kind", [SWAP, LEVEL])
def test_one_card_is_no_mining_for_any_reader_of_the_ledger(ledger, tmp_path, kind):
    if kind == SWAP:
        _press(ledger, 7)
    else:                                               # a Best sentence's word, cut from an episode never mined
        ledger.set_state(ledger.queue_level("ja", 7, [WORD["ja"]], source=book.BEST_SOURCE), DONE)
    assert not ledger.has_work("ja", 7) and not ledger.mined("ja", 7) and not ledger.ever_had_job("ja", 7)
    assert ledger.mined_since("ja", "2000-01-01T00:00:00Z") == [], "never marked as a new file mined"
    ledger.add_gap("ja", [7])
    path = str(tmp_path / "ledger.sqlite")
    assert actions.make_cards("ja", ledger.gaps("ja")[0]["id"], path=path, store_id="s1") == 1


@pytest.mark.parametrize("press", ["queued", "waiting"])
def test_an_open_press_never_takes_its_episodes_new_words_nor_its_waiting_ones(ledger, press):
    ledger.set_state(ledger.queue("ja", 7, "user", 1, store_id="s1"), DONE, picked={"left": [
        {"word": "約束", "reading": "やくそく", "why": book.LEFT_WAITS}]})
    _press(ledger, 7, state=press)
    assert ledger.waiting_words("ja") == {7: [("約束", "やくそく")]}
    assert ledger.queue_level("ja", 7, [("勇気", "ゆうき")]) is not None, "the list is recorded as read: lost otherwise"


def test_a_press_never_hides_what_its_episodes_own_mining_came_to(ledger):
    failed, nothing = ledger.queue("ja", 1, "user", 1), ledger.queue("ja", 2, "user", 2)
    ledger.set_state(failed, "failed", reason="stopped")
    ledger.set_state(nothing, DONE, reason=runner.NO_WORDS)
    for item in (1, 2, 3):
        _press(ledger, item, state="failed")
    rec = status._language(ledger.conn, "ja", False, False)
    assert [f["job"] for f in rec["failed"]] == [failed], "*Try again* is the episode's; a failed press isn't its failure"
    assert rec["nothing"] == [2]


def test_a_press_leaves_the_words_its_episodes_own_pick_left_out_named(ledger, tmp_path):
    left = {"word": "約束", "reading": "やくそく", "why": book.LEFT_WAITS}
    ledger.set_state(ledger.queue("ja", 1, "user", 1), DONE, picked={"left": [left]})
    ledger.set_state(_press(ledger, 1), DONE, picked={"words": [{"word": "努力", "reading": "どりょく"}]})
    got = book.left_of("ja", [1], db_path=str(tmp_path / "ledger.sqlite"))
    assert [w["word"] for w in got[1]] == ["約束"]


def test_skip_this_word_goes_on_beside_an_open_press(tmp_path):
    from tests.connect.test_rm3_skip_refused import _need, _refused_part
    _steps, path = _refused_part(tmp_path)
    with Ledger(path) as led:
        assert led.queue_swap("ja", led.jobs("ja")[0]["item_id"], *WORD["ja"], stamp(), store_id="s1") is not None
    [need] = _need(path)
    assert actions.skip_refused("ja", need["id"], path=path) == actions.SKIPPED_ON


def test_make_cards_after_not_now_brings_a_pressed_episode_back(ledger):
    own = ledger.queue("ja", 1, "user", 1)
    ledger.set_aside_first_run("ja")
    assert ledger.job_by_id(own)["state"] == "skipped"
    _press(ledger, 1, state="waiting")
    assert ledger.back_from_aside("ja") == 1


def test_an_episode_set_aside_for_want_of_anki_miner_goes_on_though_pressed_since(ledger):
    own = ledger.queue("ja", 1, "user", 1)
    ledger.set_state(own, "skipped", reason=runner.MINER_ABSENT)
    _press(ledger, 1)
    with ledger.transaction():
        assert ledger.reopen_skipped("ja", [1], runner.MINER_ABSENT) == 1
    assert ledger.job_by_id(own)["state"] == "queued"


# --- what the learner sees: the row, its button, the stone (the window's and the journey's), the counts ------------- #
def _episode(n, cards, said, in_top=False):
    item = {"id": n, "rel_path": f"Library/薬屋のひとりごと/薬屋のひとりごと {n:02d}.srt", "title": None, "tier": "now",
            "availability": "available", "watched": 0, "mined_at": None, "source_type": "file"}
    return view_rows._episode(item, {}, "anime", {}, {n: cards}, set(), in_top, 20, connect=said)


def _feed(ledger):
    return feed.build({"languages": {"ja": status._language(ledger.conn, "ja", False, False)}}, "ja")


def test_a_row_whose_only_card_was_pressed_for_offers_mine_and_its_stone_is_a_rock(ledger):
    from app.qt import rows
    _press(ledger, 1)
    got = _feed(ledger)
    ep = _episode(1, 1, got.items)
    assert (ep.status.kind, ep.cards, stone_plan.state_of(ep)) == ("mine", 1, "rock")
    assert rows.asked_files("mine", [ep]) == [ep], "*Mine* reaches it"
    assert stone_plan.plan([ep]).in_anki == 0
    more = _episode(1, 4, got.items)                    # cards mined by hand before Connect: they are its mining
    assert (more.status.kind, stone_plan.state_of(more)) == ("in_anki", "raw")
    ledger.set_state(ledger.queue("ja", 1, "user", 1), DONE)
    ep = _episode(1, 1, _feed(ledger).items)
    assert (ep.status.kind, stone_plan.state_of(ep)) == ("in_anki", "raw"), "mined itself: ✓"


def test_a_show_counts_its_mined_episodes_only_and_the_top_20_says_waiting(ledger):
    _press(ledger, 2)
    ledger.set_state(ledger.queue("ja", 1, "user", 1), DONE)
    ledger.queue("ja", 2, "user", 2)
    items = _feed(ledger).items
    eps = [_episode(1, 3, items), _episode(2, 1, items, in_top=True)]
    st, _mark = view_rows._row_status(eps, "video", 20, items)
    assert (st.kind, st.label) == ("waiting", view_rows.STRINGS["waiting_kn"].format(k=1, n=2)), "1 of 2 mined"


def test_a_press_in_the_top_20_with_no_job_coming_reads_mine_and_an_ask_shows_at_once(ledger):
    _press(ledger, 1)
    got = _feed(ledger)
    own = view_rows._by_you(got.items, [1], {1: {"mined_at": None}}, frozenset(), None)
    assert _episode(1, 1, own, in_top=True).status.kind == "mine", "never *Waiting*: nothing will mine it by itself"
    asked = feed.with_asks(got, [1]).items
    assert _episode(1, 1, asked, in_top=True).status.kind == "asked"


def test_an_undone_press_counts_for_nothing(ledger, tmp_path):
    # why: a card made by hand is then the episode's only one: its mining
    ledger.set_state(_press(ledger, 1), "undone")
    got = _feed(ledger)
    assert 1 not in got.items and _episode(1, 1, got.items).status.kind == "in_anki"


def test_a_pressed_episodes_own_job_keeps_its_own_news(ledger):
    _press(ledger, 2)
    ledger.set_state(ledger.queue("ja", 2, "user", 2), "mining")
    rec = {"running": True, "languages": {"ja": status._language(ledger.conn, "ja", True, False)}}
    items = feed.build(rec, "ja").items
    assert (items[2].kind, items[2].pressed) == (feed.MINING, 1)
    eps = [_episode(1, 0, items), _episode(2, 1, items, in_top=True)]
    assert view_rows._row_status(eps, "video", 20, items)[0].kind == "mining", "the show's row says what its part does"


def test_the_chips_and_the_first_cards_question_read_a_pressed_episode_as_not_mined(ledger):
    _press(ledger, 1)
    items = _feed(ledger).items
    eps = [_episode(1, 1, items, in_top=True), _episode(2, 3, items, in_top=True)]
    assert [chip.mined for chip in view_rows._chips(eps, 0, None)[0]] == [False, True]
    row = types.SimpleNamespace(episodes=eps[:1])
    assert not needs._line_has_cards([row], 20)
    assert needs._line_has_cards([types.SimpleNamespace(episodes=eps)], 20)


def test_the_journeys_stone_is_the_windows(ledger, tmp_path, monkeypatch):
    from app import journey_render as jr
    _press(ledger, 1)
    path = str(tmp_path / "ledger.sqlite")
    assert jr.connect_stones("ja", path) == (set(), {1: 1}) and jr.connect_stones("zh", path) == (set(), {})
    assert jr.connect_stones("ja", str(tmp_path / "none.sqlite")) == (set(), {})

    def stones(cards, pressed, mined_at=None):
        items = {i: {"id": i, "rel_path": f"薬屋のひとりごと/薬屋のひとりごと {i:02d}.srt", "tier": "now", "work_id": 3,
                     "parent_folder": "薬屋のひとりごと", "watched": 0, "availability": "available", "ord": i,
                     "source_type": "file", "mined_at": mined_at} for i in (1, 2)}
        facts = jr.StoreFacts(items, {3: {"id": 3, "title": "薬屋のひとりごと", "media_type": "anime"}}, [1, 2], cards, {},
                              {}, "e1")
        head = jr.build("ja", [], [], facts=facts, pitch=types.SimpleNamespace(of=lambda *_a, **_k: None), pressed=pressed).head
        return [(e[9], bool(e[10] & 4)) for e in head["eps"]]
    assert stones({1: 1, 2: 3}, {1: 1}) == [("rock", True), ("raw", True)], "no mined stone; its one card still counts"
    assert stones({1: 2, 2: 3}, {1: 1})[0][0] == "raw", "a card of its own beside the pressed one"
    assert stones({1: 1}, {1: 1}, mined_at="2026-12-20T00:00:00Z")[0][0] == "raw", "the store's receipt: mined"
    assert stones({1: 1}, None)[0][0] == "raw", "no word from Connect: as before"
