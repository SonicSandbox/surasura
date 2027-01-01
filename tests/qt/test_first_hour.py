"""Setup, the first time: what a newcomer chose is what happens, and what a page says is so (FIRST-HOUR).

What a wrong answer would cost a learner:
  * a folder he said to skip read all the same, its files in his library, because *Next* came before its check ended;
  * a page that names a place, a number or an action that isn't there.

The wizard over its stand-in window (test_wizard's `make`), the real store and first look on real Japanese and Chinese
subtitles (tests/Test Resources/) with made-up show names, in both languages.
"""
import os
import threading
from types import SimpleNamespace

import pytest

pytest.importorskip("PyQt6")
from PyQt6.QtCore import Qt
from PyQt6.QtTest import QTest

from app import library_store as ls
from app import path_utils, sources
from app.qt import strings
from app.qt import wizard_strings as S
from app.services import setup_wizard
from tests.qt.conftest import wait_until
from tests.qt.test_wizard import go_to, make  # noqa: F401
from tests.qt.test_wizard_sources import SourcesApi, _fresh_look_state  # noqa: F401
from tests.test_library_store_support import library, write_manifest
from tests.test_audiobook_items import _epub as epub
from tests.test_sources_scan import _drive, _text, _write
from tests.test_sources_skip import _resource

SHOW = {"ja": "月影の旅人", "zh": "月影旅人"}
OTHER = {"ja": "予備", "zh": "备份"}                           # the folder inside it the learner never wants read


@pytest.fixture(params=["ja", "zh"])
def language(request):
    """A 3.0 library with nothing in it yet, in each language."""
    data_dir, user_files_dir, doc = library(request.param, shows=0, loose=0)
    write_manifest(user_files_dir, doc)
    assert ls.maintain(request.param, data_dir, user_files_dir) == ls.EXIT_DONE
    return request.param


class HeldApi(SourcesApi):
    """The real services, page 3's two checks each held while its gate is shut (a slow drive)."""

    def __init__(self, **kw):
        super().__init__(**kw)
        self.pick, self.skip = threading.Event(), threading.Event()
        self.pick.set()
        self.skip.set()

    def folder_refused(self, language, path):
        self.pick.wait(20)
        return super().folder_refused(language, path)

    def skip_refused(self, language, path, chosen=()):
        self.skip.wait(20)
        return setup_wizard.skip_refused(language, path, chosen)


@pytest.fixture
def held():
    api = HeldApi()
    yield api
    api.pick.set()                                              # (a test that failed leaves no worker waiting)
    api.skip.set()


def _shows(language):
    """A folder of one show with a folder inside it that is to be skipped -> (the folder, the one inside it)."""
    root = _drive("anime")
    show, other = SHOW[language], OTHER[language]
    _write(os.path.join(root, show, f"{show} - 01.{language}.srt"), _text(language, 1))
    _write(os.path.join(root, other, f"{show} - 02.{language}.srt"), _text(language, 2))
    return os.path.normpath(root), os.path.normpath(os.path.join(root, other))


def _press(wiz, button, path):
    wiz.pick_dialog = lambda _title, _start: path
    QTest.mouseClick(button, Qt.MouseButton.LeftButton)


def _library(language):
    """(the paths in the library, the folders it never reads), read from the store."""
    store = ls.open_store(language, path_utils.get_data_path(language), path_utils.get_user_files_path(language))
    try:
        return ([rel for (rel,) in store.conn.execute("SELECT rel_path FROM items ORDER BY rel_path")],
                [f["path"] for f in store.skipped_folders()])
    finally:
        store.close()


@pytest.mark.parametrize("press", ["next", "enter"])
def test_next_waits_for_a_skipped_folder_still_being_checked_so_it_is_never_read(make, language, held, press):
    """The skip was chosen, its row not there yet: going on then read the folder all the same, and the skip was lost."""
    root, other = _shows(language)
    wiz, *_ = make(api=held, data={"target_language": language})
    go_to(wiz, "shows")
    page = wiz.page
    _press(wiz, page.btn_pick, root)
    assert wait_until(lambda: page.folders == [root])
    held.skip.clear()
    _press(wiz, page.btn_skip, other)
    for _again in range(2):                                     # pressed twice: the same answer
        getattr(wiz, press)()
        assert wiz.page.id == "shows" and wiz.reading is None
        assert not page.refused_line.isHidden() and page.refused_line.text() == S.FOLDER_STILL_CHECKING
    held.skip.set()
    assert wait_until(lambda: page.skips == [other])
    assert page.refused_line.isHidden(), "the wait is over: its line goes"
    getattr(wiz, press)()
    assert wiz.page.id == "order"
    assert wait_until(lambda: wiz.reading is None, 30)
    show = SHOW[language]
    assert _library(language) == ([f"{ls.CONTENT_FOLDER}/{show}/{show} - 01.{language}.srt"], [ls.folder_path(other)])


def test_next_waits_for_a_folder_still_being_checked_and_a_refusal_is_seen_before_going_on(make, language, held):
    """The first folder's check: going on without it read nothing at all. Refused, its reason takes the wait's place."""
    root, _other = _shows(language)
    wiz, *_ = make(api=held, data={"target_language": language})
    go_to(wiz, "shows")
    page = wiz.page
    held.pick.clear()
    _press(wiz, page.btn_pick, path_utils.get_data_path(language))      # Surasura's own folder: refused
    wiz.next()
    assert wiz.page.id == "shows" and page.refused_line.text() == S.FOLDER_STILL_CHECKING
    held.pick.set()
    own = S.FOLDER_REFUSED.split("{why}")[0].format(folder=os.path.normpath(path_utils.get_data_path(language)))
    assert wait_until(lambda: page.refused_line.accessibleName().startswith(own))
    held.pick.clear()
    _press(wiz, page.btn_pick, root)
    wiz.enter()
    assert wiz.page.id == "shows" and page.refused_line.text() == S.FOLDER_STILL_CHECKING
    held.pick.set()
    assert wait_until(lambda: page.folders == [root])
    wiz.next()
    assert wiz.page.id == "order" and wait_until(lambda: wiz.reading is None, 30)
    assert len(_library(language)[0]) == 2


def test_back_and_finish_later_never_wait_for_a_folders_check(make, language, held):
    """Only going on needs the answer: *Back* and *Finish later* stay live while it is looked for."""
    root, _other = _shows(language)
    wiz, *_ = make(api=held, data={"target_language": language})
    go_to(wiz, "shows")
    page = wiz.page
    held.pick.clear()
    _press(wiz, page.btn_pick, root)
    wiz.back()
    assert wiz.page.id == "known"
    held.pick.set()
    assert wait_until(lambda: page.folders == [root])           # the choice lands on its page all the same
    held.skip.clear()
    ended = []
    wiz.finished.connect(ended.append)
    go_to(wiz, "shows")
    _press(wiz, page.btn_skip, _other)
    QTest.mouseClick(wiz.btn_later, Qt.MouseButton.LeftButton)
    assert ended == ["later"]


def test_a_check_that_lands_after_the_language_changed_leaves_no_wait_said(make, language, held):
    """Back to page 1 for the other language while the check runs: its answer is let go, and so is the line."""
    root, _other = _shows(language)
    wiz, *_ = make(api=held, data={"target_language": language})
    go_to(wiz, "shows")
    page = wiz.page
    held.pick.clear()
    _press(wiz, page.btn_pick, root)
    wiz.next()
    assert page.refused_line.text() == S.FOLDER_STILL_CHECKING
    wiz._language_changed({"ja": "zh", "zh": "ja"}[language])
    held.pick.set()
    assert wait_until(page.refused_line.isHidden)
    assert page.folders == []


# --- 2: the finished read says what came in ------------------------------------------------------------------------ #
def _read(make, language, root, api=None, **data):
    """Setup's read of `root`, pressed and ended -> (the wizard, page 3)."""
    wiz, *_ = make(api=api or HeldApi(), data=dict({"target_language": language}, **data))
    go_to(wiz, "shows")
    page = wiz.page
    _press(wiz, page.btn_pick, root)
    assert wait_until(lambda: page.folders == [os.path.normpath(root)])
    wiz.next()
    assert wait_until(lambda: wiz.reading is None, 30)
    return wiz, page


def test_a_folder_that_brought_nothing_says_so_and_why_never_an_episode_found(make, language):
    """One short text: page 3 said *Found 1 episode in 1 show* and sent him to New arrivals, where nothing was."""
    root = _drive("notes")
    _write(os.path.join(root, "夜.txt"), _resource(language, "context_test.txt"))
    wiz, page = _read(make, language, root)
    said = page.reading_line.text()
    assert said == S.NOTHING_CAME + strings.sources_short(1, language)
    assert {"ja": "Japanese", "zh": "Chinese"}[language] in said
    assert "shows" in wiz.steps.warned, "the step's amber dot: Back says why"
    assert wiz.page.id == "order" and wiz.say_line.accessibleName() == said      # … and it is said where he is now
    wiz.next()
    assert not wiz.say_line.text(), "said once: gone with the page"


def test_a_mixed_folder_counts_only_what_came_in(make, language):
    root = _drive("mixed")
    show = SHOW[language]
    for n in (1, 2):
        _write(os.path.join(root, show, f"{show} - {n:02d}.{language}.srt"), _text(language, n))
    _write(os.path.join(root, "メモ", "memo.txt"), _resource(language, "context_test.txt"))
    wiz, page = _read(make, language, root)
    assert page.reading_line.text() == S.READ_DONE.format(episodes="2 episodes", shows="1 show").rstrip(".") + \
        strings.sources_short(1, language)
    assert "shows" not in wiz.steps.warned
    assert len(_library(language)[0]) == 2


def test_a_folder_of_what_is_in_already_says_that_and_nothing_is_amber(make, language):
    """Exact copies, and setup's second read of the same folder: nothing is wrong, and nothing new came."""
    root, _other = _shows(language)
    wiz, page = _read(make, language, root)
    assert page.reading_line.text().startswith("Found 2 episodes in ")
    copies = _drive("copies")
    show = SHOW[language]
    _write(os.path.join(copies, show, f"{show} - 01.{language}.srt"), _text(language, 1))
    for again in (copies, root):
        wiz, page = _read(make, language, again)
        assert page.reading_line.text() == S.NOTHING_NEW and "shows" not in wiz.steps.warned


def test_an_empty_folder_and_one_that_cant_be_reached_are_told_apart(make, language, monkeypatch):
    wiz, page = _read(make, language, _drive("nothing-yet"))
    assert page.reading_line.text() == S.NOTHING_THERE and page.refused_line.isHidden()
    away = _drive("away")
    real = sources.scan
    monkeypatch.setattr(sources, "scan", lambda *a, **kw: dict(real(*a, **kw), reachable=False))
    wiz, page = _read(make, language, away)
    assert page.reading_line.text() == S.NOTHING_CAME + "."                # the line under it says which folder, why
    assert page.refused_line.accessibleName() == S.READ_UNREACHABLE.format(folder=os.path.normpath(away))


def test_a_file_saved_a_moment_ago_is_said_to_be_still_on_its_way(make, language):
    root = _drive("just-now")
    show = SHOW[language]
    _write(os.path.join(root, show, f"{show} - 01.{language}.srt"), _text(language, 1), age=0)
    wiz, page = _read(make, language, root)
    assert page.reading_line.text() == S.NOTHING_YET and _library(language)[0] == []


def test_a_book_is_counted_once_however_many_parts_it_has(language):
    """`came`: files, as *Found…* counts them — a book's parts are its one file."""
    root = _drive("books")
    _write(os.path.join(root, SHOW[language], f"{SHOW[language]} - 01.{language}.srt"), _text(language, 1))
    epub(os.path.join(root, "本", "本.epub"), "本", language)
    got = setup_wizard.read_folders(language, [root])
    assert got["added"] > 2 and got["came"] == (2, 2)


# --- 3: *Finish later* says where setup goes on -------------------------------------------------------------------- #
def test_finish_laters_hint_says_where_setup_goes_on_and_it_does(make, language):
    """It sent him to Settings' own walk (eight chapters), while setup waited for the next start all along."""
    settings = {"target_language": language}
    wiz, _shell, _api, saved, _m = make(api=HeldApi(), data=settings)
    go_to(wiz, "shows")
    assert wiz.btn_later.toolTip() == S.FINISH_LATER_TIP
    assert "next time you open Surasura" in S.FINISH_LATER_TIP and "Settings" not in S.FINISH_LATER_TIP
    wiz.finish_later()
    assert setup_wizard.should_open(saved.get()), "what the hint says: it opens again at the next start"


@pytest.mark.parametrize("data", [{"onboarding_completed": True, "setup_seen": "3.0"},
                                  {"onboarding_completed": True}])
def test_a_setup_that_wont_come_back_never_says_it_does(make, data):
    """Set up again, and a profile brought over from Surasura 2 (its pages are shown once)."""
    wiz, *_ = make(api=HeldApi(), data=data)
    assert wiz.btn_later.toolTip() == S.CLOSE_SETUP_TIP


def test_once_the_list_is_asked_for_the_hint_no_longer_promises_a_return(make, language):
    wiz, _shell, _api, saved, _m = make(api=HeldApi(), data={"target_language": language})
    go_to(wiz, "level")
    assert wiz.btn_later.toolTip() == S.FINISH_LATER_TIP
    wiz._finish()
    wiz.paint_footer()
    assert wiz.btn_later.toolTip() == S.CLOSE_SETUP_TIP and saved.get()["onboarding_completed"] is True


# --- 5: the covers switch names every picture server --------------------------------------------------------------- #
def test_the_covers_switch_names_each_server_a_picture_comes_from():
    """*Nothing else* is only true with every one named: AniList, YouTube, and Bilibili's picture server."""
    from app.qt import settings_strings
    from app.services import covers_online
    assert covers_online.BILIBILI_IMAGES, "a bilibili.com video's picture is asked from there"
    for line in (S.COVERS_LINE["zh"], settings_strings.ROWS["covers_download"][1]):    # (ja: test_setup_steady)
        assert all(name in line for name in ("AniList", "YouTube", "Bilibili")) and "Nothing else." in line


# --- 10: *Import a list* names what this language has --------------------------------------------------------------- #
def test_import_a_list_names_only_the_doors_this_language_has(make):
    """Chinese has no Jiten import, and the choice named it. Both ways of changing the language."""
    from PyQt6.QtWidgets import QPushButton
    wiz, *_ = make(api=HeldApi(), data={"target_language": "zh"})
    page = wiz.by_id["known"]
    choice = next(c for c in page.channel.findChildren(type(page.anki)) if c.key == "import")
    for language, jiten in (("zh", False), ("ja", True), ("zh", False)):
        if wiz.language != language:
            wiz._language_changed(language)
        assert (wiz.door("jiten") is not None) is jiten
        assert ("Jiten" in choice.line) is jiten and ("Jiten" in choice.toolTip()) is jiten
        assert "Migaku" in choice.line and "a file" in choice.line


# --- 9: *Loanwords…* waits for a library ------------------------------------------------------------------------------ #
def _view(language, files):
    from app.services.view_rows import Counts
    return SimpleNamespace(language=language, counts=Counts(files, files, 0, 0, 0, 0, 0))


def test_loanwords_is_offered_once_the_library_holds_something(make):
    """Before the first show its sheet could only say *Generate first*. Read from the view the window holds already."""
    wiz, shell, *_ = make(api=HeldApi(), data={"target_language": "ja"})
    held = {"view": _view("ja", 0)}
    shell.services.library = SimpleNamespace(view=lambda: held["view"])
    go_to(wiz, "known")
    page = wiz.page
    assert page.loans.isHidden()
    held["view"] = _view("ja", 3)
    wiz._library_moved()                                            # a library brought in, or back on this page later
    assert not page.loans.isHidden()
    held["view"] = _view("zh", 0)                                   # another language's view says nothing of this one
    wiz._library_moved()
    assert not page.loans.isHidden()
    held["view"] = _view("zh", 3)
    wiz._language_changed("zh")
    assert page.loans.isHidden(), "Japanese only, as before"


# --- 6: an empty library's last page leads to *Your shows* ----------------------------------------------------------- #
@pytest.mark.parametrize("press", ["next", "enter"])
def test_with_nothing_in_the_library_the_last_page_adds_a_title_and_skip_still_ends_setup(make, language, press):
    api = HeldApi(numbers={"empty": "library"})
    wiz, _shell, _api, saved, _m = make(api=api, data={"target_language": language})
    go_to(wiz, "level")
    assert wait_until(lambda: wiz.btn_next.text() == S.ADD_TITLE)
    assert wiz.btn_next.toolTip() == S.ADD_TITLE_TIP and wiz.btn_next.accessibleName() == S.ADD_TITLE
    getattr(wiz, press)()
    assert wiz.page.id == "shows" and wiz.btn_next.text() == S.NEXT
    assert ("generate",) not in api.calls and not saved.get().get("onboarding_completed")
    go_to(wiz, "level")
    assert wait_until(lambda: wiz.btn_next.text() == S.ADD_TITLE)
    wiz.skip()
    assert saved.get()["onboarding_completed"] is True and ("generate",) not in api.calls


@pytest.mark.parametrize("numbers", [None, {"empty": "arrivals"}])
def test_a_library_that_isnt_surely_empty_keeps_generate(make, language, numbers):
    """Still counting, or shows waiting in New arrivals (to be sorted, not added)."""
    wiz, *_ = make(api=HeldApi(numbers=numbers), data={"target_language": language})
    go_to(wiz, "level")
    assert wait_until(lambda: ("level_numbers", language) in wiz.api.calls)
    wait_until(lambda: wiz.page.numbers == numbers and numbers is not None, 0.5)
    assert wiz.btn_next.text() == S.GENERATE


@pytest.mark.parametrize("way", ["youtube", "writer", "book", "samples", "file"])
def test_something_on_its_way_in_keeps_generate(make, language, way):
    wiz, shell, *_ = make(api=HeldApi(numbers={"empty": "library"}), data={"target_language": language})
    if way == "youtube":
        wiz.fetching = {"links": 1}
    elif way == "writer":
        shell.services.writer = SimpleNamespace(pending=lambda: 1)
    elif way == "book":
        shell.services.registry = SimpleNamespace(live=lambda: (SimpleNamespace(kind="extract"),))
    elif way == "file":
        wiz.looking = 1
    else:
        from app.qt import press as qpress
        qpress.begin(wiz.pages[2].btn_samples, "wizard:samples", win=wiz)
    wiz._go(wiz.shown().index("level"))
    assert wait_until(lambda: wiz.page.numbers == {"empty": "library"})
    assert wiz.btn_next.text() == S.GENERATE


def test_back_on_the_last_page_after_adding_the_old_answer_is_not_shown(make, language):
    """The count is asked again on every visit: *Add a title* never stands on the answer from before the adding."""
    api = HeldApi(numbers={"empty": "library"})
    wiz, *_ = make(api=api, data={"target_language": language})
    go_to(wiz, "level")
    assert wait_until(lambda: wiz.btn_next.text() == S.ADD_TITLE)
    wiz.next()
    api.numbers = None                                              # a show came in: being counted
    go_to(wiz, "level")
    assert wiz.btn_next.text() == S.GENERATE and wiz.page.counting.text() == S.COUNTING
