"""SUBS-ASK, the learner's whole flow in the real window: Finished › *Add what you finished before…* › *A folder…* with a
series that has no subtitles → its look, then the look inside each video, then hato's run, then the folder's next look
that takes in what hato wrote → and only then ONE *Needs you* card, naming only the episodes still without a subtitle.

What a wrong answer would cost: asked at once about four episodes while hato is still looking, a learner answers (or
starts an hour of listening) for episodes hato finds a minute later; and a card that never comes leaves the rest
without a subtitle, unsaid. ja + zh (a Chinese library's hato run searches assrt.net / OpenSubtitles).

Real store, window, looks and `no_subs.find`; the look inside the videos and hato's process are stood in for, each held
until the test lets it go on, so every stage is looked at while it lasts.
"""
import json
import os
import queue
import threading

import pytest

from app import library_store as ls, no_subs, settings_manager
from app.services import needs as service, view_rows
from tests.qt.conftest import wait_until
from tests.qt.test_drag import real  # noqa: F401 (the fixture, by name)
from tests.qt.test_finished import finished_rows
from tests.qt.test_finished_videos_flow import _finished_folder, _pick_folder
from tests.test_library_store_support import LANGUAGES
from tests.test_no_subs import _hato as hato_entry
from tests.test_sources_scan import _text, _write


class _Hato:
    """hato's process as `popen` hands it back: its lines come when the test says them (`say`), its end with `end`."""

    def __init__(self):
        self.q, self.commands, self.returncode, self.stdout = queue.Queue(), [], 0, self

    def __call__(self, command, **_kw):
        self.commands.append(command)
        return self

    def say(self, **line):
        self.q.put((json.dumps(line, ensure_ascii=False) + "\n").encode("utf-8"))

    def end(self):
        self.q.put(b"")

    def readline(self):
        return self.q.get(timeout=60)

    def poll(self):
        return 0

    def kill(self):
        pass

    def wait(self, timeout=None):
        return 0


@pytest.fixture
def flow(real, monkeypatch, tmp_path):  # noqa: F811
    """`make(language)` -> what the tests drive: the window with the yes to hato given and both finders held."""
    from app.services import source_looks
    hato, go = _Hato(), threading.Event()

    def make(language, yes=True):
        store, win, _writer = real(language)
        cli = str(tmp_path / "hato-cli.exe")
        open(cli, "wb").close()
        hato_entry(["pairings", "find"], cli, version="1.5.3")
        monkeypatch.setattr(no_subs, "hato_says_zh", lambda *_a, **_k: True)
        monkeypatch.setattr(no_subs, "can_make", lambda settings, path=None: ("anki_miner.exe", None))
        monkeypatch.setattr(source_looks.tracks, "fill", lambda *a, **k: go.wait(60) and {})
        find = no_subs.find
        monkeypatch.setattr(source_looks.no_subs, "find", lambda *a, **k: find(*a, **dict(k, popen=hato)))
        if yes:
            settings_manager.save_keys({no_subs.setting(language): True})
        if win.looks is None:
            win._open_looks(win.services.writer)
        shown = []                                          # every card about missing subtitles the page ever showed
        ny = win.needs_you
        ny.changed.connect(lambda *_a: shown.extend(e for e in ny.shown_entries() if e.kind == service.NO_SUBS))
        return store, win, shown
    yield make, hato, go
    go.set()
    hato.end()


def _lines(win):
    return [r.line for _i, r in finished_rows(win)]


def _cards(win):
    return [e for e in win.needs_you.shown_entries() if e.kind == service.NO_SUBS]


def _asked_again(win):
    """The page gathered afresh now (as opening its tab or any other change does)."""
    ny = win.needs_you
    n = ny.gathers
    ny.refresh()
    assert wait_until(lambda: ny.gathers > n and not ny._running, 15)


@pytest.mark.parametrize("language", LANGUAGES)
def test_real_window_nothing_asks_while_the_finders_run_then_one_card_names_only_the_rest(flow, monkeypatch, language):
    make, hato, go = flow
    store, win, shown = make(language)
    src, show, videos = _finished_folder(language, n=4, subtitled=())
    before = set(store.ids("graduated"))
    _pick_folder(win, monkeypatch, src)
    looking = view_rows.STRINGS["subs_looking"]
    # 1. taken in; the look inside each video still runs
    assert wait_until(lambda: len(set(store.ids("graduated")) - before) == 4, 20)
    assert wait_until(lambda: any(looking in line for line in _lines(win)), 15), _lines(win)
    _asked_again(win)
    assert _cards(win) == [] and shown == []
    # 2. hato's run: nothing asks; the row counts the episodes it is done with
    go.set()
    assert wait_until(lambda: hato.commands, 20)
    assert hato.commands[0][-2:] == ["--lang", language]
    hato.say(type="progress", phase="start", folders=1)
    for video, outcome in zip(videos[:3], ("CONFIDENT", "NOT_FOUND", "CONFIDENT")):
        hato.say(type="progress", phase="result", video=video, outcome=outcome)
    done = view_rows.STRINGS["subs_looking_n"].format(done=3, n=4)
    assert wait_until(lambda: any(done in line for line in _lines(win)), 15), _lines(win)
    _asked_again(win)
    assert _cards(win) == [] and shown == []
    # 3. hato ends: what it wrote is taken in by the folder's next look, then ONE card for the rest
    for n in (1, 3):
        _write(os.path.splitext(videos[n - 1])[0] + f".{language}.srt", _text(language, n))
    for video, outcome in zip(videos, ("CONFIDENT", "NOT_FOUND", "CONFIDENT", "NOT_FOUND")):
        hato.say(type="video", video=video, outcome=outcome, retry_after=None)
    hato.end()
    assert wait_until(lambda: _cards(win), 30), "the card for the rest never came"
    rest = {i for i in set(store.ids("graduated")) - before if store.item(i)["availability"] == "waiting"}
    assert len(rest) == 2
    (card,) = _cards(win)
    named = set(card.data["item_ids"])
    if named != rest:                                   # (which: it never comes right, or it was asked early)
        whole = wait_until(lambda: [set(c.data["item_ids"]) for c in _cards(win)] == [rest], 10)
        pytest.fail(f"the card named {sorted(named)} of {sorted(rest)}: " + ("a view read as hato's round ended, right at "
                    "the next one (FLAKES.md)" if whole else f"and it stayed so: {[c.data for c in _cards(win)]}"))
    assert [ln.number for ln in card.lines] == [2]
    assert win.looks.idle(20)
    _asked_again(win)
    assert {e.key for e in shown} == {card.key}, "asked once, together"
    assert not any(looking in line for line in _lines(win)), _lines(win)


@pytest.mark.parametrize("language", LANGUAGES)
def test_real_window_without_the_yes_to_hato_it_asks_once_the_look_inside_the_videos_ended(flow, monkeypatch, language):
    """Why: hato switched off is a finder that is done — the card must still come (it is where the yes is given), but
    not before Surasura looked for a subtitle inside the videos themselves."""
    make, hato, go = flow
    store, win, shown = make(language, yes=False)
    src, _show, _videos = _finished_folder(language, n=2, subtitled=())
    _pick_folder(win, monkeypatch, src)
    assert wait_until(lambda: any(view_rows.STRINGS["subs_looking"] in line for line in _lines(win)), 20), _lines(win)
    _asked_again(win)
    assert shown == []
    go.set()
    assert wait_until(lambda: _cards(win), 20), "hato off: the card never came"
    assert len(_cards(win)[0].data["item_ids"]) == 2 and hato.commands == []


@pytest.mark.parametrize("language", LANGUAGES)
def test_real_window_the_yes_to_hato_starts_it_at_that_press(flow, monkeypatch, language):
    """Why: the yes is saved a moment after the press; a quick look read the file before it, said *hato looks for these
    now* and never started it: the card came back without its hato button, for up to an hour."""
    make, hato, go = flow
    store, win, _shown = make(language, yes=False)
    go.set()                                                   # (the look inside has nothing to do: the quickest look)
    src, _show, _videos = _finished_folder(language, n=2, subtitled=())
    _pick_folder(win, monkeypatch, src)
    assert wait_until(lambda: _cards(win), 20)
    (press,) = [a for a in _cards(win)[0].actions if a.startswith("find_with_hato")]
    win.needs_you.act(press, _cards(win)[0])
    assert wait_until(lambda: hato.commands, 10), "hato was never started"
    assert wait_until(lambda: not _cards(win), 10), "asked while hato looks"
