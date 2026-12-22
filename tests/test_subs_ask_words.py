"""SUBS-ASK-2, what a waiting video's row says (PROVISIONAL words): hato's run failed as a whole → said, until it is asked
again; only some of a row's videos looked for → how many; subtitles drawn as pictures → one word for one state in
Current, New arrivals and Finished, and never while a search still runs. ja + zh.

Why: a search that failed left *No subtitles yet* with no word of hato, for an hour; *Looking…* over four videos while
the card asked about two of them.
"""
import time

import pytest

from app import no_subs
from app.services import view_rows
from tests.test_library_store_support import LANGUAGES
from tests.test_no_subs import _ep, _hato, _items, _library, _Proc

WORDS = view_rows.STRINGS


@pytest.mark.parametrize("language", LANGUAGES)
def test_a_hato_run_that_fails_is_said_on_every_row_it_left_until_it_is_asked_again(tmp_path, monkeypatch, language):
    store, _data, _src, _root, _videos = _library(language, names=("05", "06", "07"))
    cli = str(tmp_path / "hato-cli.exe")
    open(cli, "wb").close()
    _hato(["find"], cli, version="1.5.3")
    monkeypatch.setattr(no_subs, "hato_says_zh", lambda *_a, **_k: True)
    monkeypatch.setattr(no_subs, "BATCH", 1)                   # three runs: the first fails, the others never start
    yes = {no_subs.setting(language): True}
    try:
        out = no_subs.find(store, language, yes, popen=lambda c, **k: _Proc([], [], c))
        rels = [rel for _i, rel, _a in _items(store)]
        assert out["failed"] == 1 and len(rels) == 3
        assert [no_subs.note(rel, language) for rel in rels] == [no_subs.FAILED] * 3
        (only,) = {no_subs.note(rel, waiting=True) for rel in rels}
        assert only == no_subs.FAILED, "the finders' round is over: nothing looks"
        no_subs.tidy(store, language)
        assert no_subs.note(rels[0], language) == no_subs.FAILED, "a look meanwhile keeps the word"
        off = dict(yes, **{no_subs.setting(language): False})
        kept = no_subs._load(language, store.meta().get("store_id"))
        assert no_subs.find(store, language, off) == {"off": True}
        assert [no_subs.note(rel, language) for rel in rels] == [None] * 3, "turned off: nothing tries again"
        no_subs._save(language, kept)
        no_subs._NOTES.clear()
        later = time.time() + no_subs.OFFLINE_S + 5
        monkeypatch.setattr(no_subs.time, "time", lambda: later)
        assert [no_subs.note(rel, language) for rel in rels] == [None] * 3, "an hour on, it isn't true any more"
        assert len(no_subs.due(store, language)) == 3
    finally:
        store.__exit__(None, None, None)


def test_a_video_answered_before_the_run_failed_keeps_its_answer(tmp_path, monkeypatch):
    """Why: *Not on jimaku yet · looks again 3 Nov* is true; *hato couldn't look* over it isn't."""
    store, _data, _src, _root, _videos = _library("ja", names=("05", "06"))
    cli = str(tmp_path / "hato-cli.exe")
    open(cli, "wb").close()
    _hato(["find"], cli, version="1.5.3")
    monkeypatch.setattr(no_subs, "BATCH", 1)
    runs = []

    def run(_store, _language, _cli, _folder, batch, _dir, _stop, _now, out, _popen):
        runs.append([v.rel for v in batch])
        if len(runs) == 1:
            no_subs._change(store, "ja", notes={batch[0].rel: (no_subs.NOT_FOUND, "2026-11-03")})
        return len(runs) == 1
    monkeypatch.setattr(no_subs, "_hato_run", run)
    try:
        no_subs.find(store, "ja", {no_subs.SETTING: True})
        ((first,), (second,)) = runs
        assert no_subs.note(first, "ja") == (no_subs.NOT_FOUND, "2026-11-03")
        assert no_subs.note(second, "ja") == no_subs.FAILED
    finally:
        store.__exit__(None, None, None)


def test_the_words_of_a_failed_run_and_of_a_row_only_partly_looked_for():
    failed = [_ep(no_subs.FAILED), _ep(no_subs.FAILED)]
    assert view_rows.subs_words(failed) == WORDS["subs_failed"]
    assert view_rows.subs_words(failed, arrival=True) == WORDS["arr_subs_failed"]
    some = [_ep(no_subs.LOOKING), _ep((no_subs.CHECKING, False, True)), _ep(None), _ep(no_subs.FAILED)]
    assert view_rows.subs_words(some) == "Looking for 2 of 4…"
    assert view_rows.subs_words(some, arrival=True) == "looking for 2 of 4…"
    every = [_ep((no_subs.LOOKING, True, False)), _ep(no_subs.LOOKING)]
    assert view_rows.subs_words(every) == WORDS["subs_looking_n"].format(done=1, n=2)


def test_pictures_are_one_word_everywhere_and_never_over_a_search_that_runs():
    pictures = [_ep(None, tracks="pictures"), _ep(None, tracks="pictures")]
    looking = [_ep(no_subs.LOOKING, tracks="pictures"), _ep(no_subs.LOOKING, tracks="pictures")]
    row = view_rows.Row(**dict.fromkeys(view_rows.Row._fields))
    fin = lambda eps: view_rows._fin_waiting(row._replace(line="Ep 1–2", episodes=eps)).line      # noqa: E731
    current = lambda eps: view_rows.status_of([view_rows._Shim(e, False) for e in eps], "video", 20)[0].label      # noqa: E731
    said = WORDS["pictures_n"].format(n=2)
    assert fin(pictures) == "Ep 1–2 · " + said and current(pictures) == said
    assert fin(looking) == "Ep 1–2 · " + WORDS["subs_looking"] and current(looking) == WORDS["subs_looking"]
    assert fin([pictures[0], _ep(None)]) == "Ep 1–2 · " + WORDS["no_subs_n"].format(n=2), "a mix is the plain word"


def test_new_arrivals_says_pictures_only_once_nothing_searches(monkeypatch):
    """The tray's line, read from the store's own words for the item (`_arrival`): the same order as Current's."""
    item = {"id": 1, "tier": "arrivals", "ord": 1.0, "rel_path": "Library/x/x - 01.mkv", "title": "x", "piece_id": 1,
            "source_type": None, "availability": "waiting", "work_id": None}
    said = {}
    monkeypatch.setattr(view_rows.tracks, "note", lambda *_a, **_k: view_rows.tracks.PICTURES)
    monkeypatch.setattr(view_rows.no_subs, "note", lambda *_a, **_k: said.get("note"))
    line = lambda: " ".join(p[0] for p in view_rows._arrival([item], {}, {}, {}, set()).parts)      # noqa: E731
    assert WORDS["arr_pictures"] in line()
    for note, words in ((no_subs.LOOKING, "arr_subs_looking"), (no_subs.FAILED, "arr_subs_failed")):
        said["note"] = note
        assert WORDS[words] in line() and WORDS["arr_pictures"] not in line()
