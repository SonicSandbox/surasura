"""Setup keeps its size (SETUP-STEADY): a folder with a long path, a show with a long name or a long line never makes the
window wider, so *Next* stays under the hand. Before, one picked or skipped folder of ~90 characters widened it for good.

Measured on the real page in a window at its least size, at 100, 150 and 200 %, in Japanese and Chinese, at every text
size, each scale in its own process. On Windows with its own fonts, laid out and painted but never put on the screen.
What a path has no room for is left out of its middle, and stays whole on the hover.
"""
import json
import os
import subprocess
import sys
from types import SimpleNamespace

import pytest

pytest.importorskip("PyQt6")
from PyQt6.QtCore import QEvent, QPoint, Qt
from PyQt6.QtWidgets import QApplication, QLabel

from app.qt import strings, style
from app.qt import wizard as W
from app.qt import wizard_strings as S
from tests.qt.conftest import wait_until
from tests.qt.test_settings_folders import ANIME, ActingLooks, _open, _src, window  # noqa: F401  (window: a fixture)
from tests.qt.test_wizard import FakeApi, go_to, make  # noqa: F401  (make: the wizard fixture)

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
# ~90 characters each: with spaces, without one, one single name, and a Japanese and a Chinese one
PATHS = (r"D:\Media library\Shows I am watching now\Season 2024 autumn (dual audio)\Moonlit Traveller [1080p]",
         r"D:\Media_library_of_everything\Shows_I_am_watching_right_now\Moonlit_Traveller_2024_1080p_WEB-DL",
         "D:\\Moonlit_Traveller_of_the_far_mountains_2024_complete_series_dual_audio_remastered_archive",
         r"D:\動画\見ているアニメ\月影の旅人 第二期 (2024年秋) [高画質版]\字幕ファイル（日本語）\月影の旅人 特別編 総集編と予告\保存用",
         r"D:\视频\正在看的动画\月影旅人 第二季 (2024年秋季) [高清收藏版]\中文字幕文件（简体）\月影旅人 特别篇 回顾与预告\备份文件夹")


def _states(page):
    """(name, show it, put it back) for everything page 3 shows a path, a name or a long count in."""
    def rows(path):
        page.show_rows([{"name": os.path.basename(path), "count": 12, "folder": path, "kind": "shows"}])

    def skip(path):
        page.add_folder(path)
        page.add_skip(path)

    def no_skip(path):
        page.remove_skip(path)
        page.remove_folder(path)
    yield "a folder", page.add_folder, page.remove_folder
    yield "a skipped folder", skip, no_skip
    yield "a file", lambda p: page.add_file(p + ".srt"), lambda p: page.remove_file(p + ".srt")
    yield "a refused folder", lambda p: page.refuse(S.FOLDER_REFUSED.format(folder=p, why="it holds your library")), \
        lambda _p: page.refuse(None)
    yield "a show in the library", rows, lambda _p: page.show_rows([])
    yield "a line in the footer", page.wiz.say, lambda _p: page.wiz.say("")


def _child():
    """(In its own process, the scale set by the parent.) -> RESULT [problems, how many states were measured]."""
    real = sys.platform == "win32"
    if real:                                              # (tests/qt/test_wizard_text.py's way)
        import ctypes
        os.environ["QT_QPA_PLATFORM"] = "windows"
        ctypes.windll.shcore.SetProcessDpiAwareness(2)
        system = ctypes.windll.user32.GetDpiForSystem() / 96.0
    os.environ["QT_SCALE_FACTOR"] = f"{float(os.environ['SETUP_STEADY_SCALE']) / (system if real else 1.0):.6f}"
    app = QApplication(["setup-steady"])
    from app.qt import sort_screen, windows
    from tests.qt import test_wizard as T
    windows.launch, windows.open_url = lambda *a, **k: None, lambda url: None
    windows.module_present = lambda name: True
    problems, checked = [], 0

    def settle():
        for _ in range(4):
            app.processEvents()
            app.sendPostedEvents(None, QEvent.Type.DeferredDelete)      # (the rows taken away go, as in the app's loop)
    for language in ("ja", "zh"):
        for size in ("S", "M", "L"):
            style.apply(app, "night", size, language)
            shell = T.FakeShell(T.FakeSettings({"target_language": language}))
            wiz = W.SetupWizard(shell, parent=shell.centralWidget(), api=T.FakeApi(rows=[]),
                                miner=T.FakeMiner(T.miner_look("missing")))
            shell.centralWidget().layout().addWidget(wiz)
            shell.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen)
            shell.resize(1000, 620)
            shell.show()
            T.go_to(wiz, "shows")
            settle()
            page = wiz.page
            start = (shell.width(), wiz.btn_next.mapTo(shell, QPoint(0, 0)).x())
            if start[0] != 1000:
                problems.append(f"{language} {size}: the window starts {start[0]} px wide")
            lines = page.covers.line.height() / page.covers.line.fontMetrics().lineSpacing()
            if real and lines > 2.5:
                problems.append(f"{language} {size}: the covers' line takes {lines:.1f} lines")

            def steady(what):
                settle()
                now = (shell.width(), wiz.btn_next.mapTo(shell, QPoint(0, 0)).x())
                if now != start:
                    problems.append(f"{language} {size} {what}: the window and Next went {start} -> {now}")
                    shell.resize(1000, 620)
                view = page.parentWidget()
                for w in page.findChildren(QLabel):
                    if w.isVisibleTo(page) and w.mapTo(view, QPoint(w.width(), 0)).x() > view.width():
                        problems.append(f"{language} {size} {what}: {w.text()[:40]!r} runs past the page")
            for path in PATHS:
                for what, show, back in _states(page):
                    show(path)
                    steady(f"{what} {path[:12]}")
                    checked += 1
                    back(path)
                    settle()
            for what, show in (("a big library's count", lambda: page.show_reading(20000, 900)),
                               ("waiting", lambda: page.show_waiting(True)),
                               ("copying", lambda: page.show_copying(1204, 25000))):
                show()
                steady(what)
                checked += 1
            screen = sort_screen.SortScreen(None)         # the sort screen's top title names its folder
            screen.ensurePolished()
            least = screen.minimumSizeHint().width()
            for path in PATHS:
                screen.set_groups([SimpleNamespace(kind="new", rows=[SimpleNamespace(
                    key=path, title=os.path.basename(path), folder=path, item_ids=(1, 2), cover=None, line=None,
                    media="tv", new=True)])])
                settle()
                if screen.minimumSizeHint().width() > least:
                    problems.append(f"{language} {size} sort screen: {least} -> {screen.minimumSizeHint().width()}")
                checked += 1
            screen.deleteLater()
            shell.close()
            shell.deleteLater()
            settle()
    print("RESULT " + json.dumps([problems, checked, app.primaryScreen().devicePixelRatio()]))


@pytest.mark.parametrize("scale", ["1", "1.5", "2"])
def test_no_path_name_or_count_ever_widens_setup_or_moves_next(scale, tmp_path):
    env = dict(os.environ, SETUP_STEADY_SCALE=scale, SURASURA_FREEZE_MOTION="1", SURASURA_TEST_ROOT=str(tmp_path),
               PYTHONIOENCODING="utf-8")
    done = subprocess.run([sys.executable, "-c", "from tests.qt.test_setup_steady import _child\n_child()\n"], cwd=ROOT,
                          env=env, capture_output=True, text=True, encoding="utf-8", timeout=300)
    line = next((l for l in done.stdout.splitlines() if l.startswith("RESULT ")), None)
    assert line is not None, done.stdout[-2000:] + done.stderr[-4000:]
    problems, checked, dpr = json.loads(line[len("RESULT "):])
    assert abs(dpr - float(scale)) < 0.01 and checked == 2 * 3 * (len(PATHS) * 7 + 3)
    assert problems == [], "\n".join(problems[:40])


@pytest.mark.parametrize("language", ["ja", "zh"])
def test_a_rows_path_loses_its_middle_and_keeps_the_whole_on_the_hover(make, language):
    wiz, shell, *_ = make(api=FakeApi(rows=[]), data={"target_language": language})
    shell.resize(1000, 620)
    go_to(wiz, "shows")
    page = wiz.page
    for path in PATHS:
        page.add_folder(path)
        page.add_skip(path)
        for whole in (path, S.SKIPPED_ROW.format(folder=path)):
            label = next(w for w in page.folders_part.findChildren(style.MiddleWords) if w.toolTip() == whole)
            assert label.accessibleName() == whole
            assert wait_until(lambda: "…" in label.text())
            head, tail = label.text().split("…")
            assert head and tail and whole.startswith(head) and whole.endswith(tail)
        page.remove_skip(path)
        page.remove_folder(path)
    page.add_folder(r"D:\Anime")                                  # room for it: whole
    label = next(w for w in page.folders_part.findChildren(style.MiddleWords) if w.toolTip() == r"D:\Anime")
    assert wait_until(lambda: label.text() == r"D:\Anime")


def test_the_folders_window_keeps_undo_in_sight_after_skipping_a_folder_with_a_long_name(window):
    """The sheet that adds folders later: *… won't be read again* named a long folder whole, and pushed its *Undo* out."""
    win, _page, _row, folders = _open(window, ActingLooks([_src(1, ANIME, 412)]))
    words = strings.ITEM_SKIPPED.format(name=os.path.basename(PATHS[2]))
    folders._skip_said(SimpleNamespace(text=words, change=None))
    view = folders.scroll.viewport()
    undo = folders.skip_undo
    assert wait_until(lambda: undo.isVisible() and undo.mapTo(view, QPoint(undo.width(), 0)).x() <= view.width())
    said = folders.skip_said                                       # … and its sentence is there whole, on more lines
    assert wait_until(lambda: said.height() >= said.heightForWidth(said.width()) > said.fontMetrics().lineSpacing() * 1.5)
    assert said.accessibleName() == words and said.text().replace("\u200b", "") == words


# --- the sentences a new learner stops at ---------------------------------------------------------------------------- #
def test_the_covers_switch_names_bilibilis_server_in_chinese_and_in_japanese_only_in_its_hover(make):
    wiz, *_ = make(data={"target_language": "ja"})
    covers = wiz.by_id["shows"].covers
    for language in ("ja", "zh", "ja"):
        if wiz.language != language:
            wiz._language_changed(language)
        line, tip = covers.line.text(), covers.switch.toolTip()
        assert line == S.COVERS_LINE[language] and tip == S.SWITCH_TIP.format(name=S.COVERS, tip=S.COVERS_TIP[language])
        assert ("Bilibili" in line) is (language == "zh") and "Bilibili" in line + tip
        assert ("Nothing else." in line) is (language == "zh"), "only a line that names every server may say so"
        assert "AniList" in tip and "still airs" in tip
    assert covers.switch.accessibleName() == S.COVERS


@pytest.mark.parametrize("language", ["ja", "zh"])
def test_page_2_says_next_needs_no_import_beside_the_import_buttons_only(make, language):
    closed = FakeApi(anki={"open": False, "say": None, "decks": [], "preselected": []})
    wiz, *_ = make(api=closed, data={"target_language": language})
    wiz.next()
    page = wiz.page
    assert wait_until(lambda: not page.import_part.isHidden())       # Anki closed: *Import a list* stands in for it
    assert page.import_line.isVisibleTo(page) and page.import_line.text() == S.IMPORT_OPTIONAL
    assert page.next_offered()                                       # … and what it says is so
    page.channel.choose("fresh", user=True)
    assert not page.import_line.isVisibleTo(page)
