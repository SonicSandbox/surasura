"""VIDEO-FOUND: a journey line whose video isn't found says so (▷), and one press shows Surasura where.

Before, such a line had no ▶ and no word of why: a finished episode whose .mkv stands in a folder Surasura doesn't read
looked the same as a book's line. Here: the render marks its source (`Sources.row`'s 7th value), the door's `line/video`
looks again as the render looks and answers the video and its lines' times, and asks the window for the folder only on
the learner's press, only when that could help. The page's side: `journey_page_selftest.js`'s group "lost"; the
window's: `tests/qt/test_show_video.py`.

What a wrong answer would cost: a mark on every line of an online video or a book (nothing to find); a folder asked
for while the share is only asleep; a ▶ at another line's time. Real Japanese and Chinese subtitles.
"""
import os
import threading
import time
from types import SimpleNamespace
from unittest.mock import patch

import pytest

from app import door
from app import library_store
from app import journey_render as jr
from app import path_utils
from app import static_html_generator as gen
from app.services import play
from tests.test_finished_copies import _copied_before
from tests.test_journey_render_clips import LINE, _sources_and_lines
from tests.test_library_store_support import LANGUAGES, corrupt_table
from tests.test_report_line_player import NIGHT, PLACED
from tests.test_sources_scan import _SHOWS, _drive, _empty, _fresh_module_state, _video  # noqa: F401
from tests.test_video_found import _elsewhere, _looks

REAL = {"ja": PLACED, "zh": NIGHT}


def _finished(store, data_dir, language, name):
    """A finished episode's subtitle (real text) with no record of its video -> (item id, rel path)."""
    item = _copied_before(store, data_dir, language, os.path.join(_drive("old"), _SHOWS[language][0]), [name])[name]
    rel = store.item(item)["rel_path"]
    with open(REAL[language], encoding="utf-8") as f, \
            open(os.path.join(data_dir, *rel.split("/")), "w", encoding="utf-8", newline="\n") as g:
        g.write(f.read())
    return item, rel


def _rendered(tmp_path, language, rels, settings=None, kind="subtitle"):
    results = tmp_path / "results"
    results.mkdir(exist_ok=True)
    data = path_utils.get_data_path(language)
    source_map = {r: {"name": r.rsplit("/", 1)[-1], "type": kind, "abs": os.path.join(data, *r.split("/"))} for r in rels}
    text = LINE[language][0]
    rows = [{"Sequence": n, "Source File": r.rsplit("/", 1)[-1], "Word": text[n:n + 2], "Orth": text[n:n + 2], "Reading": "",
             "Forms": "", "Occurrences (File)": 2.0, "Count (High)": 1.0, "Count (Low)": 0.0, "Context 1": text, "Src 1": r}
            for n, r in enumerate(rels)]
    with patch.object(gen, "RESULTS_DIR", str(results)), patch.object(gen, "_load_source_map", lambda: source_map):
        out = jr.render(language, rows, stats=[{"File": r.rsplit("/", 1)[-1]} for r in rels],
                        settings=settings or {}, stamp="s")
    return {row[5]: row for _t, row, _s, _e in _sources_and_lines(out)}


def _app(asked, language):
    return SimpleNamespace(services=SimpleNamespace(ask_video=asked.append), language=lambda: language)


@pytest.mark.parametrize("language", LANGUAGES)
def test_only_an_episode_whose_video_could_be_found_is_marked(language, tmp_path):
    store, data_dir = _empty(language)
    show = _SHOWS[language][0]
    with store:
        lost, lost_rel = _finished(store, data_dir, language, f"{show} - 18.{language}.srt")
        there, there_rel = _finished(store, data_dir, language, f"{show} - 19.{language}.srt")
        _video(os.path.join(data_dir, *there_rel.split("/")[:-1], f"{show} - 19.mkv"))
        rows = _rendered(tmp_path, language, [lost_rel, there_rel])
        assert rows[lost][3] == "" and rows[lost][6:] == [1]
        assert rows[there][3].endswith(".mkv") and len(rows[there]) == 6
        off = _rendered(tmp_path, language, [lost_rel], settings={"line_player": False})
        assert len(off[lost]) == 6                                                  # ▶ off: no mark either
        for kind in ("text", "epub", "youtube", "bilibili", "netflix"):                 # a book's, an online video's
            assert len(_rendered(tmp_path, language, [lost_rel], kind=kind)[lost]) == 6


@pytest.mark.parametrize("language", LANGUAGES)
def test_the_press_finds_a_video_that_turned_up_and_answers_its_lines_times(language):
    store, data_dir = _empty(language)
    show, asked = _SHOWS[language][0], []
    text, start, end = LINE[language]
    with store:
        item, rel = _finished(store, data_dir, language, f"{show} - 18.{language}.srt")
        body = {"lang": language, "item": item, "lines": [text, "この行はどこにもない"]}
        app = _app(asked, language)
        assert play.door_route(dict(body, ahead=True), app) == {"found": None} and not asked    # a quiet look never asks
        assert play.door_route(dict(body, ask=True), app) == {"found": None, "asked": True}
        assert [(a["language"], a["id"], a["rel"]) for a in asked] == [(language, item, rel)] and asked[0]["label"]
        video = _video(os.path.join(data_dir, *rel.split("/")[:-1], f"{show} - 18.mkv"))
        found = play.door_route(dict(body, ask=True), app)["found"]
        assert found[0] == os.path.basename(video) and found[1].startswith("file:///")
        assert found[2][0] == [start, end] and found[2][1] == [None, None] and len(asked) == 1


@pytest.mark.parametrize("language", LANGUAGES)
def test_a_folder_that_is_only_away_is_said_never_asked_for(language, monkeypatch):
    store, data_dir = _empty(language)
    asked = []
    with store:
        item, _rel = _finished(store, data_dir, language, f"{_SHOWS[language][0]} - 18.{language}.srt")
        monkeypatch.setattr(play, "to_open", lambda *a, **k: (None, play.WHY["unreachable"]))
        answer = play.door_route({"lang": language, "item": item, "lines": [], "ask": True}, _app(asked, language))
        assert answer["found"] is None and "can't be reached" in answer["why"] and not asked


def test_the_other_languages_journey_is_told_where_instead_of_a_picker_for_the_wrong_library():
    store, data_dir = _empty("zh")
    asked = []
    with store:
        item, _rel = _finished(store, data_dir, "zh", f"{_SHOWS['zh'][0]} - 18.zh.srt")
        answer = play.door_route({"lang": "zh", "item": item, "lines": [], "ask": True}, _app(asked, "ja"))
        assert "Videos kept elsewhere" in answer["why"] and not asked


@pytest.mark.parametrize("language", LANGUAGES)
@pytest.mark.parametrize("marked", [True, False], ids=["marked", "met by this press"])
def test_a_library_that_needs_a_repair_says_repair_and_where_it_is(language, marked, monkeypatch):
    store, data_dir = _empty(language)
    asked = []
    with store:
        item, _rel = _finished(store, data_dir, language, f"{_SHOWS[language][0]} - 18.{language}.srt")
        db = store.db_path
    corrupt_table(db, "items")
    if marked:
        library_store.mark_damaged(db, "a test")
    look = library_store._look_into                 # a big library's second look: the press waits for its answer
    monkeypatch.setattr(library_store, "_look_into", lambda *a: (time.sleep(0.5), look(*a)))
    with pytest.raises(door.RouteError) as e:
        play.door_route({"lang": language, "item": item, "lines": [], "ask": True}, _app(asked, language))
    assert e.value.message == play.NEEDS_REPAIR and "Repair at the top of Current" in e.value.message and not asked


@pytest.mark.parametrize("language", LANGUAGES)
@pytest.mark.parametrize("marked", [True, False], ids=["marked", "met by this press"])
@pytest.mark.parametrize("table", ["items", "pairings"])        # (its line looked up, then its video)
def test_play_on_a_line_that_is_cut_says_repair_too_when_the_library_needs_one(language, marked, table, monkeypatch):
    # an .mkv's line is cut on the press (`clip/cut`): it looks its file up in the same library as ▷ and ▶ on YouTube
    from app import cues, settings_manager
    from app.connect import door_routes
    store, data_dir = _empty(language)
    with store:
        item, _rel = _finished(store, data_dir, language, f"{_SHOWS[language][0]} - 18.{language}.srt")
        db = store.db_path
    corrupt_table(db, table)
    if marked:
        library_store.mark_damaged(db, "a test")
    start = round(cues.seconds(next(iter(cues.read(REAL[language], language))).start) * 1000)
    monkeypatch.setattr(settings_manager, "load_settings", lambda *a, **k: {"connect_enabled": True})
    with pytest.raises(door.RouteError) as e:
        door_routes.clip_route({"lang": language, "line_id": f"{item}:{start}"}, None)
    assert (e.value.kind, e.value.message) == ("damaged", play.NEEDS_REPAIR)


@pytest.mark.parametrize("language", LANGUAGES)
@pytest.mark.parametrize("marked", [True, False], ids=["marked", "met by this press"])
@pytest.mark.parametrize("route", ["swap_route", "card_route", "choose_route"])
@pytest.mark.parametrize("timed", [True, False], ids=["the page's time", "its text alone"])
def test_a_card_asked_from_a_line_says_repair_too_when_the_library_needs_one(language, marked, route, timed, monkeypatch):
    # ⇄, *Mine this line* and a sentence chosen look the line up in the same library: they said it was gone, or busy
    from app import cues, settings_manager
    from app.connect import door_routes, kick
    store, data_dir = _empty(language)
    with store:
        item, _rel = _finished(store, data_dir, language, f"{_SHOWS[language][0]} - 18.{language}.srt")
        db = store.db_path
    corrupt_table(db, "items")
    if marked:
        library_store.mark_damaged(db, "a test")
    cue = next(iter(cues.read(REAL[language], language)))
    monkeypatch.setattr(settings_manager, "load_settings", lambda *a, **k: {"connect_enabled": True})
    monkeypatch.setattr(kick, "kick", lambda *a, **k: pytest.fail("Connect started for a press that asked nothing"))
    body = {"lang": language, "word": {"ja": "準備", "zh": "夜市"}[language], "item": item, "line": cue.text,
            "line_id": f"{item}:{round(cues.seconds(cue.start) * 1000)}" if timed else "2166136261"}         # (the page's own key)
    with pytest.raises(door.RouteError) as e:
        getattr(door_routes, route)(body, None)
    assert (e.value.kind, e.value.message) == ("damaged", play.NEEDS_REPAIR)


def test_a_library_only_busy_never_says_repair(monkeypatch):
    _store, _data_dir = _empty("ja")
    _store.close()
    monkeypatch.setattr(library_store, "open_store_mode", lambda *a, **k: (None, ("read-only", "busy")))
    with pytest.raises(door.RouteError) as e:
        play.door_route({"lang": "ja", "item": 1, "lines": []}, _app([], "ja"))
    assert (e.value.kind, e.value.message) == ("busy", "Your library can't be read just now.")


@pytest.mark.parametrize("body", [{}, {"lang": "ko", "item": 1, "lines": []}, {"lang": "ja", "item": True, "lines": []},
                                  {"lang": "ja", "item": "1", "lines": []}, {"lang": "ja", "item": 1, "lines": [3]},
                                  {"lang": "ja", "item": 1, "lines": ["あ" * 2001]}, {"lang": "ja", "item": 1, "lines": [""] * 2001}])
def test_a_body_that_isnt_an_ask_is_refused(body):
    with pytest.raises(door.RouteError) as e:
        play.door_route(body, _app([], "ja"))
    assert e.value.kind == "refused"


def test_an_episode_that_left_the_library_is_said():
    store, _data = _empty("ja")
    with store, pytest.raises(door.RouteError) as e:
        play.door_route({"lang": "ja", "item": 99999, "lines": []}, _app([], "ja"))
    assert e.value.kind == "gone"


@pytest.mark.parametrize("language", LANGUAGES)
def test_the_folder_shown_turns_the_line_playable_with_no_generate_and_adds_no_row(language, monkeypatch):
    """The whole way: the press asks; the folder shown goes to *Videos kept elsewhere* and is read; the page's next look
    has the video, two folders down. The library holds what it held."""
    store, data_dir = _empty(language)
    show, asked = _SHOWS[language][0], []
    with store:
        item, _rel = _finished(store, data_dir, language, f"{show} - 18.{language}.srt")
        body, app = {"lang": language, "item": item, "lines": [LINE[language][0]]}, _app(asked, language)
        share = _drive("share")
        _video(os.path.join(share, show, "Season 1", f"{show} - 18.mkv"))
        _video(os.path.join(share, show, "Season 1", f"{show} - 19.mkv"))
        assert play.door_route(dict(body, ask=True), app) == {"found": None, "asked": True}
        _elsewhere(monkeypatch, language, share)
        looks, read = _looks(language, store, data_dir), threading.Event()
        try:
            assert looks.look_for_videos() and looks.when_videos_looked(read.set) and read.wait(30)
        finally:
            looks.close()
        found = play.door_route(dict(body, ahead=True), app)["found"]
        assert found[0] == f"{show} - 18.mkv" and found[2] == [list(LINE[language][1:])]
        assert store.conn.execute("SELECT COUNT(*) FROM items").fetchone()[0] == 1


# --- LINE-SOUND 2: a Netflix or Disney+ title's lines, from what Ukai recorded ---------------------------------------- #
@pytest.mark.parametrize("language,site", [("ja", "netflix"), ("zh", "disneyplus")])
def test_a_recorded_line_is_told_to_the_page_and_a_press_makes_it_the_last_to_go(language, site, tmp_path):
    """The page asks which shown lines have a recording (nothing counts as played by it); the press gets the file and
    the line's place in it. Off in Settings: none."""
    import json

    from app import line_sounds, settings_manager
    store, data_dir = _empty(language)
    said = {"ja": ["昨日の文化祭、楽しかったね。", "また来年も行こう。"], "zh": ["今天我们去夜市。", "明天见。"]}[language]
    rel = f"Processed/第3話 [{site}-80000003].txt"
    path = os.path.join(data_dir, *rel.split("/"))
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        f.write("\n".join(said))
    with open(path[:-4] + path_utils.SIDECAR_SUFFIX, "w", encoding="utf-8") as f:
        json.dump({"cues": [[said[0], 10.5, 13.0], [said[1], 20.0, 22.0]]}, f, ensure_ascii=False)
    clip = tmp_path / "clip.webm"
    clip.write_bytes(b"\x1aE\xdf\xa3")
    with store:
        store.register(path, {"schema": 1, "producer": "browser", "language": language, "title": "第3話",
                              "content_key": f"{site}:80000003", "show": {"title": "番組"}})
        item = store.item_id(rel)
        assert item is not None
        body = {"lang": language, "item": item, "lines": said, "ahead": True}
        assert play.door_route(body, _app([], language)) == {"recorded": [None, None]}
        line_sounds.keep_recordings(language, site, "80000003", [(str(clip), 9.5, 14.0)])
        (kept,) = [os.path.join(line_sounds.root(), n) for n in os.listdir(line_sounds.root())]
        os.utime(kept, (1000, 1000))
        (uri, start, end), other = play.door_route(body, _app([], language))["recorded"]
        assert uri.startswith("file:///") and (start, end) == (0.75, 3.6) and other is None
        assert os.path.getmtime(kept) == 1000, "asked, not played"
        assert play.door_route(dict(body, lines=said[:1], play=True), _app([], language))["recorded"][0] == [uri, start, end]
        assert os.path.getmtime(kept) > 1000
        with patch.object(settings_manager, "load_settings", lambda *a, **k: {line_sounds.SETTING: False}):
            assert play.door_route(body, _app([], language)) == {"recorded": [None, None]}


@pytest.mark.parametrize("language,site", [("ja", "netflix"), ("zh", "disneyplus")])
@pytest.mark.parametrize("marked", [True, False], ids=["marked", "met by this press"])
def test_a_recorded_line_in_a_library_that_needs_a_repair_says_the_same_as_every_other_play(language, site, marked):
    # its recording is a file of its own, but its title is looked up in the library: one sentence, wherever the sound is
    store, data_dir = _empty(language)
    rel = f"Processed/第3話 [{site}-80000003].txt"
    path = os.path.join(data_dir, *rel.split("/"))
    os.makedirs(os.path.dirname(path), exist_ok=True)
    line = {"ja": "昨日の文化祭、楽しかったね。", "zh": "今天我们去夜市。"}[language]
    with open(path, "w", encoding="utf-8") as f:
        f.write(line)
    with store:
        store.register(path, {"schema": 1, "producer": "browser", "language": language, "title": "第3話",
                              "content_key": f"{site}:80000003", "show": {"title": "番組"}})
        item, db = store.item_id(rel), store.db_path
    corrupt_table(db, "items")
    if marked:
        library_store.mark_damaged(db, "a test")
    with pytest.raises(door.RouteError) as e:
        play.door_route({"lang": language, "item": item, "lines": [line], "play": True}, _app([], language))
    assert (e.value.kind, e.value.message) == ("damaged", play.NEEDS_REPAIR)
