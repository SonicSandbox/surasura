"""VIDEO-FOUND, the window's side of the journey's ▷ (`mine_actions.show_video`): the learner's press on a line whose
video Surasura can't find brings the window up and asks for its folder. The folder goes to *Videos kept elsewhere* and
is read now; not in it by its name, the video itself is asked for and linked as *Link…* links one. And *Videos kept
elsewhere* changed anywhere reaches ▶ whatever Connect's switch says.

What a wrong answer would cost: a folder added to the library (rows for videos he only wanted to hear); a second picker
over the first; a cancelled picker that still writes; the window waiting on a share.
"""
import threading

import pytest

pytest.importorskip("PyQt6")

from app.connect import videos
from app.qt import strings
from app.services import play
from tests.qt.conftest import wait_until
from tests.qt.test_p41_actions import act, lst_of     # noqa: F401  (act: a fixture)


class Looks:
    """The window's folder looks, recorded: asked to look for videos, then `then()` on a worker."""
    def __init__(self):
        self.asked, self.on_videos = [], None

    def look_for_videos(self):
        self.asked.append(threading.current_thread() is threading.main_thread())
        return True

    def when_videos_looked(self, then):
        threading.Thread(target=then).start()
        return True

    def __getattr__(self, name):
        return lambda *a, **k: None


def _asked(win):
    ep = next(e for r in lst_of(win).model().entries if hasattr(r[1], "episodes") for e in r[1].episodes)
    return {"language": win.language, "id": ep.id, "rel": ep.rel_path, "media": "anime", "label": ep.label}


def _wired(win, monkeypatch, folder, found, video=""):
    """The pickers' answers and ▶'s lookup -> what was asked."""
    said = {"folders": [], "files": [], "opened": []}
    monkeypatch.setattr(win, "looks", Looks())
    monkeypatch.setattr(win, "bring_to_front", lambda *a: said.setdefault("front", True))
    monkeypatch.setattr(play, "to_open", lambda *a, **k: said["opened"].append(
        threading.current_thread() is threading.main_thread()) or (found, None if found else "no"))
    win.mine.pick_folder = lambda title, start: said["folders"].append((title, start)) or folder
    win.mine.pick_file = lambda title, start, patterns: said["files"].append((title, start, patterns)) or video
    return said


def _folders(win):
    return videos.configured(win.services.settings.get(), win.language)


def test_the_folder_shown_is_kept_read_at_once_and_said(act, monkeypatch, tmp_path):
    _seed, win, writer = act()
    folder = str(tmp_path / "動画" / "ダンジョン飯")
    said = _wired(win, monkeypatch, folder, found=folder + "/第07話.mkv")
    asked = _asked(win)
    win.services.ask_video(asked)                                      # as the door's thread hands it over
    assert wait_until(lambda: win.bar_line.full() == strings.SHOW_VIDEO_FOUND.format(label=asked["label"]), 10)
    assert said["front"] and said["folders"][0][0] == strings.SHOW_VIDEO_TITLE.format(label=asked["label"])
    assert _folders(win) == [folder] and said["opened"] == [False] and False in win.looks.asked      # on a worker
    assert not said["files"] and not writer.calls, "nothing added to the library, nothing linked"
    win.mine.show_video(asked)                                         # the same folder again: kept once
    assert wait_until(lambda: len(said["opened"]) == 2, 10) and _folders(win) == [folder]


def test_not_in_the_folder_by_its_name_the_video_itself_is_asked_for_and_linked(act, monkeypatch, tmp_path):
    _seed, win, writer = act()
    folder, video = str(tmp_path / "abc"), str(tmp_path / "abc" / "7.mkv")
    said = _wired(win, monkeypatch, folder, found=None, video=video)
    asked = _asked(win)
    win.mine.show_video(asked)
    assert wait_until(lambda: writer.calls, 10)
    assert said["files"][0][:2] == (strings.SHOW_VIDEO_PICK.format(label=asked["label"]), folder)
    assert "*.mkv" in said["files"][0][2]
    assert writer.calls == [("link_video", [asked["id"]], {"path": video})]


def test_a_cancelled_picker_changes_nothing_and_the_next_press_asks_again(act, monkeypatch):
    _seed, win, writer = act()
    said = _wired(win, monkeypatch, "", found=None)
    asked = _asked(win)
    for n in (1, 2):
        win.mine.show_video(asked)
        assert wait_until(lambda: len(said["folders"]) == n and not win.mine._showing, 10)
    assert _folders(win) == [] and not writer.calls and not said["files"] and not said["opened"]


def test_one_picker_at_a_time_and_none_for_another_languages_library(act, monkeypatch, tmp_path):
    _seed, win, _writer = act()
    said = _wired(win, monkeypatch, str(tmp_path), found="x.mkv")
    asked = _asked(win)
    first = win.mine.pick_folder
    win.mine.pick_folder = lambda *a: (win.mine.show_video(asked), first(*a))[1]      # pressed again while it is open
    win.mine.show_video(asked)
    win.mine.show_video(dict(asked, language="zh" if win.language == "ja" else "ja"))
    assert wait_until(lambda: said["opened"], 10)
    assert len(said["folders"]) == 1


def test_a_step_that_breaks_never_ends_the_presses(act, monkeypatch, tmp_path):
    _seed, win, _writer = act()
    said = _wired(win, monkeypatch, str(tmp_path), found="x.mkv")
    asked = _asked(win)
    monkeypatch.setattr(play, "to_open", lambda *a, **k: (_ for _ in ()).throw(OSError("the share went away")))
    win.mine.show_video(asked)
    assert wait_until(lambda: "the share went away" in win.bar_line.full(), 10)      # its words, never a traceback
    assert "Traceback" not in win.bar_line.full()
    win.mine.show_video(asked)
    assert wait_until(lambda: len(said["folders"]) == 2, 10)


def test_no_second_folder_is_asked_for_while_the_video_itself_is(act, monkeypatch, tmp_path):
    _seed, win, writer = act()
    said = _wired(win, monkeypatch, str(tmp_path), found=None, video=str(tmp_path / "7.mkv"))
    asked, first = _asked(win), win.mine.pick_file
    win.mine.pick_file = lambda *a: (win.mine.show_video(asked), first(*a))[1]
    win.mine.show_video(asked)
    assert wait_until(lambda: writer.calls, 10) and len(said["folders"]) == 1
    assert win.mine._showing is False


def test_a_folder_still_being_read_is_said_never_a_second_picker(act, monkeypatch, tmp_path):
    _seed, win, _writer = act()
    said = _wired(win, monkeypatch, str(tmp_path), found=None)
    monkeypatch.setattr("app.qt.mine_actions.SHOW_WAIT_S", 0.2)
    win.looks.when_videos_looked = lambda then: True                   # a slow share: never done in time
    win.mine.show_video(_asked(win))
    assert wait_until(lambda: win.bar_line.full() == strings.SHOW_VIDEO_BUSY, 10)
    assert not said["files"]


def test_videos_kept_elsewhere_reaches_play_with_connect_off(act, monkeypatch):
    _seed, win, _writer = act(connect_off="off")
    looks = Looks()
    monkeypatch.setattr(win, "looks", looks)
    win.services.settings.set({"connect_video_folders": {win.language: ["S:/動画"]}})
    assert wait_until(lambda: looks.asked, 10)


def test_a_video_the_look_found_has_the_rows_look_again(act, monkeypatch):
    _seed, win, _writer = act()
    told = []
    monkeypatch.setattr(win.services.library, "play", type("P", (), {"index_moved": lambda self: told.append(1), "close": lambda self: None})(),
                        raising=False)
    looks = Looks()
    monkeypatch.setattr(win.services, "source_looks", looks, raising=False)
    win._open_looks(win.services.writer)
    looks.on_videos()
    assert told == [1]
