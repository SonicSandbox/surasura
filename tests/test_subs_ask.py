"""SUBS-ASK: nothing asks about a video with no subtitle while a finder (the look inside it, hato, its folder's next look)
still has its turn for it; then one card asks for what is still missing — and never silent for ever: a finder that is
off, not installed, paused, crashed or stuck counts as done.

What a wrong answer would cost: a learner answers for episodes hato finds a minute later, or — silent for ever — never
learns that the rest have no subtitle. The real store, looks and `no_subs.find`; hato's process stood in for. ja + zh.
"""
import json
import os

import pytest

from app import library_store as ls, no_subs, settings_manager
from app.services import library_reader, needs as service, source_looks, view_rows
from tests.test_library_store_support import LANGUAGES, names
from tests.test_no_subs import _Proc, _ep, _hato, _items, _library, _row, _shim, _view
from tests.test_sources_scan import _drive, _empty, _fresh_module_state, _video  # noqa: F401

WAIT_S = 30.0


@pytest.fixture
def looks_of(monkeypatch, tmp_path):
    """`make(language, popen=, yes=, verbs=, fill=)` -> (looks, store, rels()): two waiting videos in a read folder."""
    made = []

    def make(language, popen=None, yes=True, verbs=("find",), fill=None):
        store, data_dir = _empty(language)
        src = _drive("driveA")
        show = names(language)[90]
        for n in (1, 2):
            _video(os.path.join(src, show, f"{show} - {n:02d}.mkv"), body=b"\x1a\x45\xdf\xa3 %d" % n)
        with store:
            store.add_source(src)
        cli = str(tmp_path / "hato-cli.exe")
        open(cli, "wb").close()
        if verbs:
            _hato(list(verbs), cli, version="1.5.3")
        settings_manager.save_keys({no_subs.setting(language): yes})
        monkeypatch.setattr(no_subs, "hato_says_zh", lambda *_a, **_k: True)
        monkeypatch.setattr(source_looks.tracks, "fill", fill or (lambda *a, **k: {}))
        find = getattr(make, "find", None) or no_subs.find
        make.find = find
        monkeypatch.setattr(source_looks.no_subs, "find", lambda *a, **k: find(*a, **dict(k, popen=popen)))
        looks = source_looks.SourceLooks(ls.StoreOpener(language, data_dir, store.user_files_dir), language,
                                         kind=lambda _p: "network")
        made.append(looks)

        def rels():
            with ls.open_store(language, data_dir, store.user_files_dir) as s:
                return [rel for _i, rel, _r in s.waiting_tracks()]
        return looks, rels
    yield make
    for looks in made:
        looks.close()


def _notes(rels):
    return [no_subs.note(r, waiting=True) for r in rels]


def _asks(rels):
    """Does *Needs you* ask about these videos now (its own rule, over what their rows say)?"""
    view = _view(_row(1, "x", [_ep(n, id=i, rel=r) for i, (r, n) in enumerate(zip(rels, _notes(rels)))]))
    return len(service.no_subs_waiting(view)) == len(rels) > 0


def _raises(*_a, **_k):
    raise OSError("not a program")


@pytest.mark.parametrize("language", LANGUAGES)
@pytest.mark.parametrize("how", ["off", "not installed", "too old", "crashed at its start", "no network", "paused",
                                 "the look inside failed"])
def test_a_finder_that_cannot_answer_counts_as_done_and_the_card_asks(looks_of, language, how):
    def fill(*_a, **_k):
        raise RuntimeError("Anki Miner's answer couldn't be read")
    calls = []
    looks, rels = looks_of(language, yes=how != "off",
                           verbs={"not installed": (), "too old": ("pairings",)}.get(how, ("find",)),
                           popen=_raises if how == "crashed at its start" else
                           (lambda c, **_k: _Proc([{"type": "run", "videos": 0}], calls, c)),
                           fill=fill if how == "the look inside failed" else None)
    if how == "paused":
        settings_manager.save_keys({"paused": ["arrivals"]})
    looks.asked(refreshed=True)
    assert looks.idle(WAIT_S) and looks.idle(WAIT_S)
    assert _asks(rels()), (how, _notes(rels()))
    assert no_subs.round_number(language) is None


@pytest.mark.parametrize("language", LANGUAGES)
def test_a_restart_in_the_middle_goes_on_looking_and_a_quiet_look_later_moves_nothing(looks_of, monkeypatch, language):
    """The window closes while hato looks: the next start says *Looking* before its looks open and after, asks nothing,
    and once its own round ended the card asks. A later look with nothing new says and writes nothing."""
    first, rels = looks_of(language, popen=lambda c, **_k: _Proc([], [], c))
    with ls.open_store(language, first.opener.data_dir, first.opener.user_files_dir) as s:
        no_subs.settle(s, language, [], no_subs.round_number(language))              # (a round ended here once: the file knows rounds)
    first._scan(first._store(), first._store().sources(counts=False)[0], full=True)
    waiting = rels()
    assert _notes(waiting) == [no_subs.CHECKING] * 2 and not _asks(waiting)
    first.close()                                    # quit in the middle
    no_subs._ROUNDS.clear(), no_subs._ROUNDED.clear(), no_subs._NOTES.clear(), no_subs._ASKED.clear()   # another process
    assert _notes(waiting) == [no_subs.CHECKING] * 2, "the start, before the looks open"
    looks = source_looks.SourceLooks(first.opener, language, kind=lambda _p: "network")
    try:
        assert _notes(waiting) == [no_subs.CHECKING] * 2
        looks.asked(refreshed=True)
        assert looks.idle(WAIT_S) and looks.idle(WAIT_S)
        assert _asks(waiting)
        stamp = os.stat(no_subs.state_path(language)).st_mtime_ns
        looks.asked(refreshed=True)
        assert looks.idle(WAIT_S) and looks.idle(WAIT_S)
        assert _asks(waiting) and os.stat(no_subs.state_path(language)).st_mtime_ns == stamp
    finally:
        looks.close()


def test_a_start_whose_looks_never_open_asks_after_a_while(looks_of, monkeypatch):
    looks, _rels = looks_of("ja")
    with ls.open_store("ja", looks.opener.data_dir, looks.opener.user_files_dir) as s:
        no_subs.settle(s, "ja", [], no_subs.round_number("ja"))
    no_subs._ROUNDS.clear(), no_subs._ROUNDED.clear(), no_subs._ASKED.clear()
    # (the wait is each library's own: one opened an hour after the program started waits for its looks as well)
    monkeypatch.setattr(no_subs, "_BORN", no_subs.time.monotonic() - 3600, raising=False)
    assert no_subs.note("Library/a/1.mkv", waiting=True) == no_subs.CHECKING
    monkeypatch.setattr(no_subs, "STARTING_S", -1.0)
    assert no_subs.note("Library/a/1.mkv", waiting=True) is None


def test_a_stuck_finder_is_not_waited_for(looks_of, monkeypatch):
    """The look inside a video hangs: the window's own tick ends the round once nothing gave a sign of life."""
    import threading
    started, go = threading.Event(), threading.Event()
    looks, rels = looks_of("ja", fill=lambda *a, **k: started.set() or go.wait(WAIT_S) and {})
    try:
        looks.asked(refreshed=True)
        assert started.wait(WAIT_S)
        waiting = rels()
        looks.asked()
        assert looks._asks.idle(WAIT_S) and not _asks(waiting), "alive: waited for"
        monkeypatch.setattr(no_subs, "STUCK_S", -1.0)
        looks.asked()
        assert looks._asks.idle(WAIT_S) and _asks(waiting)
    finally:
        go.set()


def test_a_round_never_ends_between_a_scans_start_and_its_fill(looks_of, monkeypatch):
    """Another worker asks *is it over?* the moment a press's scan opens its round: its videos' look is still to come."""
    looks, rels = looks_of("ja")
    real = no_subs.open_round

    def opened(language):
        n = real(language)
        looks._settle()
        return n
    monkeypatch.setattr(source_looks.no_subs, "open_round", opened)
    looks._scan(looks._store(), looks._store().sources(counts=False)[0], full=True)
    assert no_subs.round_number("ja") is not None
    assert _notes(rels()) == [no_subs.CHECKING] * 2 and not _asks(rels())


def test_a_round_never_ends_between_the_look_inside_and_hatos_run(looks_of, monkeypatch):
    calls, seen = [], []
    looks, rels = looks_of("ja", popen=lambda c, **_k: _Proc([{"type": "run", "videos": 0}], calls, c))
    real = looks._ask_hato

    def handed():
        looks._settle()
        seen.append(no_subs.round_number("ja"))
        real()
    monkeypatch.setattr(looks, "_ask_hato", handed)
    looks.asked(refreshed=True)
    assert looks.idle(WAIT_S) and looks.idle(WAIT_S)
    assert seen and None not in seen, "the round ended before hato was asked"
    assert calls and _asks(rels())


def test_a_window_that_closes_settles_nothing_and_an_old_looks_answer_never_ends_the_next_ones_round(looks_of):
    looks, rels = looks_of("ja")
    store = looks._store()
    looks._scan(store, store.sources(counts=False)[0], full=True)
    old = no_subs.round_number("ja")
    no_subs.drop_round("ja")
    assert not no_subs.settle(store, "ja", rels(), old), "closed: nothing ended"
    assert not os.path.exists(no_subs.state_path("ja")) or \
        not json.load(open(no_subs.state_path("ja"), encoding="utf-8")).get("settled")
    for _ in range(old + 1):                         # the library opened again: its rounds never carry the old number
        new = no_subs.open_round("ja")
        assert new != old and not no_subs.settle(store, "ja", rels(), old) and no_subs.round_number("ja") == new


def test_the_rows_count_hatos_answers_and_a_looked_for_video_wins_a_mix():
    st, _m = view_rows.status_of([_shim((no_subs.LOOKING, True, False), id=1), _shim(no_subs.LOOKING, id=2),
                                  _shim((no_subs.NOT_FOUND, "2026-11-03"), id=3)], "video", None)
    assert st.label == "Looking for 2 of 3…" and st.tone == "dim"      # (SUBS-ASK-2: only some of them)
    st, _m = view_rows.status_of([_shim((no_subs.LOOKING, True, False), id=1), _shim(no_subs.LOOKING, id=2)], "video", None)
    assert st.label == "Looking for subtitles… 1/2" and st.tone == "dim"
    st, _m = view_rows.status_of([_shim(no_subs.CHECKING)], "video", None)
    assert st.label == "Looking for subtitles…" and "{" not in st.tip


def _card(view, seen=frozenset(), hidden=frozenset()):
    return next((e for e in service.entries(view, no_subs={"make": True}, seen=seen, hidden=hidden)
                 if e.kind == service.NO_SUBS), None)


def test_a_new_video_looked_for_never_makes_the_card_there_count_again_and_the_rest_joins_it_once():
    old = [_ep(None, id=1), _ep(None, id=2)]
    card = _card(_view(_row(1, "Frieren", old)))
    seen = frozenset(service.own_keys(card))
    held = _card(_view(_row(1, "Frieren", old + [_ep(no_subs.CHECKING, id=3)])), seen)
    assert held.key == card.key and held.data["item_ids"] == (1, 2) and not held.unseen
    again = _card(_view(_row(1, "Frieren", [old[0], _ep((no_subs.LOOKING, False, True), id=2)])), seen)
    assert again.key == card.key and again.data["item_ids"] == (1,) and not again.unseen, "hato asks again: no news"
    more = _card(_view(_row(1, "Frieren", old + [_ep(None, id=3)])), seen)
    assert more.unseen and more.data["item_ids"] == (1, 2, 3)


@pytest.mark.parametrize("write", [service.put_off, service.stop_asking])
def test_an_answered_card_stays_away_when_a_video_gets_its_subtitle_and_asks_only_for_a_new_one(write):
    """UX-FLOW row 11: the answer is each video's own, never the whole set's."""
    three = _view(_row(1, "Frieren", [_ep(None, id=1), _ep(None, id=2), _ep(None, id=3)]))
    card = _card(three)
    write("ja", service.own_keys(card))
    two = _view(_row(1, "Frieren", [_ep(None, id=1), _ep(None, id=2), _ep(None, waiting=False, id=3)]))
    assert _card(two, hidden=service.read_hidden("ja")) is None
    service.prune("ja", two)                         # the found one's answer goes with its trouble, the others stay
    assert service.read_hidden("ja") >= {service.subs_key(1), service.subs_key(2)}
    assert service.subs_key(3) not in service.read_hidden("ja")
    new = _view(_row(1, "Frieren", [_ep(None, id=1), _ep(None, id=2), _ep(None, id=9)]))
    assert _card(new, hidden=service.read_hidden("ja")).data["item_ids"] == (9,)
    service.ask_again("ja", service.own_keys(card))  # the toast's Undo
    assert _card(two, hidden=service.read_hidden("ja")).data["item_ids"] == (1, 2)


@pytest.mark.parametrize("busy", [no_subs.MAKING, (no_subs.LOOKING, False, True)])
def test_an_answer_holds_for_the_cards_videos_a_finder_or_a_make_has_in_hand(busy):
    """*Stop asking* pressed while hato looks again for one of the card's videos (or one is being made): it comes back
    empty-handed, and the card stays away, as the toast said."""
    card = _card(_view(_row(1, "Frieren", [_ep(None, id=1), _ep(busy, id=2)])))
    assert card.data["item_ids"] == (1,)
    service.stop_asking("ja", service.own_keys(card))
    after = _view(_row(1, "Frieren", [_ep(None, id=1), _ep(None, id=2)]))
    assert _card(after, hidden=service.read_hidden("ja")) is None
    service.ask_again("ja", service.own_keys(card))
    assert _card(after, hidden=service.read_hidden("ja")).data["item_ids"] == (1, 2)


def test_a_fresh_librarys_first_card_counts_as_new():
    """Its ids start from 1 again: what was seen or answered of the old library's videos is not theirs."""
    view = _view(_row(1, "Frieren", [_ep(None, id=1), _ep(None, id=2)]))
    service.mark_seen("ja", service.own_keys(_card(view)) + (service.subs_key(3),))
    service.keep_to_library("ja", "old")             # (tied to its library once something is answered)
    assert service.keep_to_library("ja", "new")
    fresh = _view(_row(1, "Mushishi", [_ep(None, id=1), _ep(None, id=2), _ep(None, id=3)]))
    assert _card(fresh, seen=service.read_seen("ja")).unseen


def test_a_finished_titles_missing_video_asks_too():
    """UX-FLOW row 12: Connect's asked-for job of a Finished episode waits on its video: *Needs you* asks where it is."""
    fin = _row(7, "葬送のフリーレン", [_ep(None, id=70, waiting=False, text=False)])
    view = _view()._replace(finished=(view_rows.Month("Earlier", (fin,)),))
    connect = {"jobs": [{"item": 70, "reason": service._no_video_reason(), "state": "waiting"}]}
    (card,) = [e for e in service.entries(view, connect=connect) if e.kind == service.NO_VIDEO]
    assert card.data["item_ids"] == (70,) and "top" not in card.say


# --- one answer for a view (SUBS-CARD-ONE) ------------------------------------------------------------------------- #
def _two_shows(language, tier):
    """(the store, its reader, each show's waiting ids, the looks): two shows of two videos each, still looked for.
    `tier`: where they are; "now+<tier>": the first in Current, the other there."""
    store, data_dir = _empty(language)
    src, shows = _drive("driveA"), names(language)[90:92]
    for show in shows:
        for n in (1, 2):
            _video(os.path.join(src, show, f"{show} - {n:02d}.mkv"), body=f"{show} {n}".encode())
    looks = source_looks.SourceLooks(ls.StoreOpener(language, data_dir, store.user_files_dir), language,
                                     kind=lambda _p: "network")
    store.add_source(src, **({"placement": ls.FINISHED_PLACEMENT} if tier.endswith("graduated") else {}))
    looks._scan(store, store.sources(counts=False)[0], full=True)         # (its round stays open: no finder ran yet)
    waiting = [r for r in _items(store) if r[2] == "waiting"]
    assert len(waiting) == 4 and no_subs.round_number(language) is not None
    ids = [[i for i, rel, _a in waiting if show in rel.split("/")] for show in shows]
    assert [len(i) for i in ids] == [2, 2]
    if tier.startswith("now"):
        store.move(ids[0] + (ids[1] if tier == "now" else []), "now")
    reader = library_reader.LibraryReader(ls.StoreOpener(language, data_dir, store.user_files_dir), language)
    cards = {0: 1}                                       # (a card of another file: Finished is kept whole between views
    reader._card_counts = lambda _store: cards           # only in a library that has one)
    return store, reader, ids, looks


def _named(reader):
    """The videos the card of the reader's newest view names."""
    reader._look()
    card = _card(reader.view())
    return sorted(card.data["item_ids"]) if card is not None else []


def _end_round(store, language):
    assert no_subs.settle(store, language, [rel for _i, rel, _r in store.waiting_tracks()],
                          no_subs.round_number(language))


@pytest.mark.parametrize("tier", ["now", "arrivals", "graduated", "now+arrivals", "now+graduated"])
@pytest.mark.parametrize("language", LANGUAGES)
def test_a_round_that_ends_while_a_view_is_built_is_open_or_over_for_all_its_rows(monkeypatch, language, tier):
    """Why: hato finishes between two rows of one view: the card named the episodes read after it, then all of them."""
    store, reader, ids, looks = _two_shows(language, tier)
    try:
        assert _named(reader) == []
        store.refeed(ids[0] + ids[1])                    # every row is read again by the next view
        real, asked = view_rows.tracks.note, []

        def note(rel, *a, **k):                          # (asked for each waiting episode, just before its subtitle)
            asked.append(rel)
            if len(asked) == 2:                          # one row's note is read, the next isn't: the round ends here
                _end_round(store, language)
            return real(rel, *a, **k)
        monkeypatch.setattr(view_rows.tracks, "note", note)
        first = _named(reader)
        assert len(asked) == 4 and no_subs.round_number(language) is None
        assert first in ([], sorted(ids[0] + ids[1])), "the card names some of its episodes only"
        assert _named(reader) == sorted(ids[0] + ids[1]), "the next view asks about them all"
    finally:
        looks.close()
        store.close()


@pytest.mark.parametrize("tier", ["now", "arrivals", "graduated", "now+arrivals", "now+graduated"])
@pytest.mark.parametrize("language", LANGUAGES)
def test_a_view_built_before_the_rounds_end_reached_every_row_still_names_them_all(monkeypatch, language, tier):
    """Why: a view keeps the rows nothing moved. One built once the round is over and before its rows are fed again
    (another show just changed) named that show's episodes, then all — and at the yes to hato, the other way round."""
    store, reader, ids, looks = _two_shows(language, tier)
    every, seen, real = sorted(ids[0] + ids[1]), [], no_subs._redraw

    def redraw(st, rels):
        store.refeed(ids[0])                             # one show moves by itself, just then
        seen.append(_named(reader))
        real(st, rels)
    try:
        assert _named(reader) == []
        store.refeed(ids[0])                             # (from its second view on, Finished is kept whole)
        assert _named(reader) == []
        monkeypatch.setattr(no_subs, "_redraw", redraw)
        _end_round(store, language)
        assert seen == [every], "the card names some of its episodes only"
        assert _named(reader) == every
        kept = reader.view()
        store.refeed(ids[0])
        assert _named(reader) == every
        old, new = ([e for _r, e in service._no_subs_all(v) if e.id in ids[1]] for v in (kept, reader.view()))
        assert len(old) == 2 and all(a is b for a, b in zip(old, new)), "nothing ended: the other show's row is kept"
        no_subs.look_again(store, language)
        assert seen == [every, []] and _named(reader) == []
    finally:
        looks.close()
        store.close()
