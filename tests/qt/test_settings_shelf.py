"""Settings › Your shelf (the Settings revamp, S11; BUILD-PLAN § 2 S11; r7 shots 11, 12, 12b): Library's folders and
*A new episode*, the Journey page's live word, App's *Updates* as one choice.

What a wrong answer would cost: *A new episode* lighting *Joins its show* while the learner's own rules send hato's
episodes elsewhere (or a pick that wipes a channel's own rule); the tile and the full editor in the fold disagreeing
about one setting; the journey's word showing a look the journey doesn't (its ⚙ and Settings out of step), or growing
as a size is picked (the page slides under the hand); a folder's path cut before it is scrubbed, or another language's
folders shown; *Updates* writing a key it shouldn't (Off must send no request; Reset must never turn updates on).
"""
from types import SimpleNamespace

import pytest

pytest.importorskip("PyQt6")
from PyQt6.QtCore import QObject, pyqtSignal
from PyQt6.QtWidgets import QApplication

from app import settings_manager
from app.qt import settings_catalog as catalog
from app.qt import settings_ch_shelf as shelf
from app.qt import settings_ch_shelf_strings as W
from app.qt import settings_controls as sc
from app.qt import settings_rules
from app.services import journey_settings as J
from app.services.settings import freeze
from tests.qt.test_settings_page import ALL_ON, make_page

# a learner's real-looking library: a show folder, a books folder, a drive away (one not reachable now)
FOLDERS = [{"id": 1, "path": "S:\\Anime\\薬屋のひとりごと", "on": True, "items": 58, "reachable": True},
           {"id": 2, "path": "D:\\Books\\村上春樹", "on": True, "items": 8, "reachable": True},
           {"id": 3, "path": "E:\\字幕\\夜市", "on": True, "items": 1, "reachable": False}]


class _Shell(QObject):
    """What the folder list reads from the shell: its language, the folders as the last look listed them, and the
    looks' summaries as they land (`sources_seen`)."""
    sources_seen = pyqtSignal(object)

    def __init__(self, language, sources):
        super().__init__()
        self.language, self.sources, self.looks = language, list(sources), None


def _shelf(data=None, language="ja", sources=()):
    page, store = make_page(dict(ALL_ON, **(data or {})), language)
    page.shell = _Shell(language, sources)
    chapters = shelf.attach(page)
    QApplication.processEvents()
    return page, store, chapters


# --- A new episode: pure -------------------------------------------------------------------------------------------- #
@pytest.mark.parametrize("held, choice", [
    (None, shelf.JOIN),                                          # the defaults: after its show
    ({"hato": "wait", "source": "wait"}, shelf.WAIT),
    ({"hato": "wait"}, shelf.OWN),                               # hato's waits, your folders' join: neither tile
    ({"source": "top"}, shelf.OWN),
    ({"youtube:UCx": "top"}, shelf.JOIN),                        # another source's own rule: its line in the editor
    ("hand-edited", shelf.JOIN),                                 # no dict: the defaults (`placing_rules`)
])
def test_a_new_episode_reads_the_two_default_sources_rules(held, choice):
    settings = {} if held is None else {"placing_rules": held}
    assert shelf.episode_choice(settings) == choice
    assert shelf.episode_choice(freeze(settings)) == choice      # the service's frozen copy reads the same


def test_a_new_episode_writes_both_default_sources_and_keeps_every_other_rule():
    """Waits writes hato's and your folders' Wait (written: left out, the default would place them); a channel's own
    rule stays as it was; picking what is already so writes nothing; a value no tile holds is refused."""
    held = {"placing_rules": {"youtube:UC1x": "top", "source": "after-show"}}
    out = shelf.episode_changes(held, "ja", shelf.WAIT)
    assert out == {"placing_rules": {"hato": "wait", "source": "wait", "youtube:UC1x": "top"}}
    back = shelf.episode_changes(out, "zh", shelf.JOIN)
    assert back["placing_rules"] == {"hato": "after-show", "source": "after-show", "youtube:UC1x": "top"}
    assert shelf.episode_changes({}, "ja", shelf.JOIN) == {}
    with pytest.raises(ValueError):
        shelf.episode_changes({}, "ja", shelf.OWN)
    assert set(settings_manager.placing_rules()) == {"hato", "source"}     # (the two the choice is over)


# --- A new episode: on the page, beside the editor -------------------------------------------------------------- #
@pytest.mark.parametrize("language", ["ja", "zh"])
def test_the_choice_and_the_editor_in_the_fold_show_and_write_one_setting(qapp, language):
    page, store, chapters = _shelf(language=language)
    rules = settings_rules.attach(page)
    control = chapters.episode.control
    assert isinstance(control, sc.Choice) and control.value() == shelf.JOIN
    assert control.values() == [shelf.JOIN, shelf.WAIT]           # *Your own* only while it is the lit one
    assert control.toolTip() and control.accessibleName() == W.ROWS["new_episode"][0]
    assert catalog.ROW["placing_rules"].adv and not catalog.ROW["new_episode"].adv
    control.changed.emit(shelf.WAIT)
    assert store.calls[-1][0] == {"placing_rules": {"hato": "wait", "source": "wait"}}
    store.land()
    QApplication.processEvents()
    assert rules.lines["source"].select.value() == "wait"           # the editor shows what the choice wrote
    rules.pick("source", "top")                                     # a rule of your own, in the editor
    store.land()
    QApplication.processEvents()
    assert control.value() == shelf.OWN and shelf.OWN in control.values()
    n = len(store.calls)
    control.changed.emit(shelf.OWN)                                 # (pressing the lit one writes nothing)
    assert len(store.calls) == n
    control.changed.emit(shelf.JOIN)
    store.land()
    QApplication.processEvents()
    assert control.value() == shelf.JOIN and control.values() == [shelf.JOIN, shelf.WAIT]
    assert rules.lines["source"].select.value() == "after-show"


def test_a_new_episode_pick_says_saved_and_its_undo_puts_the_rules_back(qapp):
    """Review row 5: the pick is saved as every row's — *✓ Saved* with an Undo that writes the placing rules back as
    they were (a channel's own rule too), and the choice follows the Undo."""
    page, store, chapters = _shelf({"placing_rules": {"youtube:UCx": "top"}})
    control = chapters.episode.control
    page.last_toast = None
    control.changed.emit(shelf.WAIT)
    store.land()
    QApplication.processEvents()
    assert page.last_toast is not None and page.last_toast[0] == catalog.S.SAVED
    page.last_toast[1]()                                            # Undo
    store.land()
    QApplication.processEvents()
    held = store.calls[-1][0]["placing_rules"]
    assert held.get("youtube:UCx") == "top" and held.get("hato", "after-show") == "after-show"
    assert control.value() == shelf.JOIN


def test_search_finds_the_new_rows_by_a_learners_words():
    for query, row_id in (("new episode", "new_episode"), ("arrivals", "new_episode"), ("update", "updates"),
                          ("github", "updates")):
        for language in ("ja", "zh"):
            assert row_id in catalog.find(query, catalog.defaults(), language), query


# --- Library: the folders --------------------------------------------------------------------------------------- #
def test_a_picture_whose_only_hit_is_a_hidden_door_row_stays_hidden(qapp, monkeypatch):
    """Review row 15: a chapter's picture comes with a row the page shows — a door row with no door there (its opener
    unavailable) is hidden, so a query whose only hit it is brings no picture. (Know's picture lands with S5: the
    catalog's answer is set here; the page's filter is what is tested.)"""
    page, _store, _chapters = _shelf()
    monkeypatch.setattr(catalog, "find", lambda *_a, **_k: ["know_picture", "known_import"])
    page._query = "Import from"
    settings, ctx = page._settings(), page._ctx()
    monkeypatch.setattr(page, "_visible", lambda row, *_a: row.id != "known_import")   # its doors: none there
    assert page._matches(settings, ctx) == {"known_import"}
    monkeypatch.setattr(page, "_visible", lambda row, *_a: True)                   # a door there: the picture comes
    assert page._matches(settings, ctx) == {"know_picture", "known_import"}


def test_the_library_picture_lists_each_folder_with_its_count_then_more(qapp, monkeypatch):
    monkeypatch.setattr(shelf, "MAX_LINES", 2)
    page, _store, chapters = _shelf(sources=FOLDERS)
    folders = chapters.folders
    shown = [(path._full, count.text()) for line, path, count in folders.lines if not line.isHidden()]
    assert shown == [("S:\\Anime\\薬屋のひとりごと", "58 episodes"), ("D:\\Books\\村上春樹", "8 episodes")]
    assert folders.more.isVisibleTo(page) and folders.more.text() == W.FOLDERS_MORE.format(n=1)
    assert folders.more.toolTip()
    opened = []
    monkeypatch.setattr(page, "open_door", opened.append)
    folders.more.click()
    assert opened == ["library-folders"]
    assert folders.empty.isHidden()


def test_the_folder_list_follows_its_own_languages_looks_only(qapp):
    page, _store, chapters = _shelf(sources=FOLDERS[:1])
    folders = chapters.folders
    paints = folders.paints
    page.shell.sources_seen.emit({"language": "zh", "sources": FOLDERS})     # another language's: dropped
    assert folders.paints == paints
    page.shell.sources_seen.emit({"language": "ja", "sources": FOLDERS[:1]})  # the same: nothing repainted
    assert folders.paints == paints
    page.shell.sources_seen.emit({"language": "ja", "sources": FOLDERS})
    shown = [count.text() for line, _p, count in folders.lines if not line.isHidden()]
    assert len(shown) == 3 and "not reachable" in shown[2]
    page.shell.sources_seen.emit({"language": "ja", "sources": []})           # every folder stopped
    assert not any(not line.isHidden() for line, _p, _c in folders.lines)
    assert folders.empty.text() == W.FOLDERS_NONE and not folders.more.isVisibleTo(page)


# --- Journey page: the live word ------------------------------------------------------------------------------- #
def test_the_word_follows_the_five_keys_as_the_journey_reads_them(qapp):
    """The journey's ⚙ and Settings write the same keys (one table): a write from either lands in the picture, read
    through `journey_settings` (an old "full" where-from reads Icon + name; Meanings unchosen reads its default)."""
    page, store, chapters = _shelf({"source_display": "full"})
    word = chapters.word
    assert word.look["source_display"] == "icon_name" and word.look["language"] == "ja"
    for key in shelf.JOURNEY_KEYS:
        assert key in J.KEYS                                     # the journey's own table holds each one
    paints = word.paints
    store.outside({"journey_word_size": "l", "journey_pitch": "hidden"})
    QApplication.processEvents()
    assert word.look["journey_word_size"] == "l" and word.look["journey_pitch"] == "hidden"
    look = dict(word.look)
    store.outside({"connect_enabled": False})                    # another key: the word untouched
    assert word.look == look
    page.set_language("zh")                                      # the page's language: Chinese draws its own word
    QApplication.processEvents()
    assert word.look["language"] == "zh"
    word.grab()                                                  # (painted off-screen too)
    assert word.paints > paints


def test_the_words_height_never_moves_as_a_size_is_picked_so_the_page_holds_still(qapp):
    page, _store, chapters = _shelf()
    word = chapters.word
    heights = set()
    for size in ("s", "m", "l"):
        word.set_look(dict(word.look, journey_word_size=size, journey_sentence_size=size))
        heights.add(word.sizeHint().height())
    assert len(heights) == 1
    # review row 10: the largest look, its source named, fits inside that height (with room under its last line)
    word.set_look(dict(word.look, journey_word_size="l", journey_sentence_size="l", source_display="icon_name"))
    word.resize(word.sizeHint())
    word.grab()
    assert 0 < word.bottom <= word.sizeHint().height() - 10


def _gem_pixels(word):
    """How many pixels of the picture are the sample mark's gem colour (the journey's tv mark, in sapphire)."""
    from app import theme
    from app.qt import style
    gem = style.qcolor(theme.GEM[shelf.SAMPLE_GEM][1])
    image = word.grab().toImage()
    return sum(1 for y in range(image.height()) for x in range(image.width())
               if max(abs(image.pixelColor(x, y).red() - gem.red()), abs(image.pixelColor(x, y).green() - gem.green()),
                      abs(image.pixelColor(x, y).blue() - gem.blue())) <= 24)


def test_the_samples_where_from_is_the_journeys_own_source_mark_in_its_gem(qapp):
    """S12 (Sonic's answer 2): the line's where-from is the journey's real mark for a show (its tv, in sapphire), with
    its name only on *Icon + name*; on hover nothing is drawn until the pointer is there — so no gem pixel at all."""
    _page, _store, chapters = _shelf()
    word = chapters.word
    word.resize(word.sizeHint())
    word.set_look(dict(word.look, source_display="hover"))
    assert _gem_pixels(word) == 0
    word.set_look(dict(word.look, source_display="icon"))
    icon = _gem_pixels(word)
    assert icon >= 4                                             # the mark's outline (antialiased: a few full pixels)
    word.set_look(dict(word.look, source_display="icon_name"))
    assert _gem_pixels(word) >= icon                             # the same mark, its name beside it in ink


@pytest.mark.parametrize("language, words", [("ja", "支度"), ("zh", "牛肉面")])
def test_each_language_draws_its_own_real_line(qapp, language, words):
    page, _store, chapters = _shelf(language=language)
    assert chapters.word.look["language"] == language
    sample = W.SAMPLE[language]
    assert sample["word"] == words and words in sample["sentence"]
    paints = chapters.word.paints
    chapters.word.grab()                                         # paints without a crash (both scripts)
    assert chapters.word.paints > paints


@pytest.mark.parametrize("language, name", [("ja", "airing/夜明けの旅団 第01話.srt"), ("zh", "night_market.srt")])
def test_the_samples_are_real_lines_of_the_test_resources(language, name):
    """The word's line is a real subtitle line (r7's for Japanese), never made up."""
    import os
    path = os.path.join(os.path.dirname(__file__), "..", "Test Resources", language, *name.split("/"))
    with open(path, encoding="utf-8-sig") as f:
        assert W.SAMPLE[language]["sentence"] in f.read()


# --- App: Updates ---------------------------------------------------------------------------------------------- #
def test_updates_on_the_page_writes_its_two_keys_and_reset_leaves_them(qapp):
    page, store, _chapters = _shelf({"update_check_enabled": False})
    view = page.rows["updates"]
    control = view.controls[0]
    assert control.value() == "off" and control.values() == ["off", "tell", "auto"]
    control.changed.emit("tell")
    assert store.calls[-1][0] == {"update_check_enabled": True, "auto_update_enabled": False}
    store.land()
    store.outside({"update_check_enabled": False, "app_motion": "reduced", "telemetry_enabled": False})
    store.calls.clear()
    page.fold("app")
    page.slabs["app"].reset.click()
    assert store.calls, "Motion is off its default: the reset writes it"
    for changes, _update in store.calls:
        assert "app_motion" in changes
        assert not set(changes) & {"update_check_enabled", "auto_update_enabled", "telemetry_enabled"}
    store.land()
    assert catalog.control_value(catalog.ROW["updates"], store.get(), "ja") == "off"     # never turned back on


def test_app_has_no_picture_and_its_five_rows_in_sight():
    assert catalog.ROW["app_picture"].when is not None             # hidden: App's rows are its chapter (r7)
    assert "app_picture" in shelf.NO_PICTURE
    assert [r.id for r in catalog.rows("app") if not r.adv and r.id not in catalog.PICTURES] == \
        ["text_size", "updates", "update_test_versions", "app_motion", "telemetry_enabled"]   # (🧪: while checking)
