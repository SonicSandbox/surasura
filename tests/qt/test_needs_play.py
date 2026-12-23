"""NEEDS-PLAY (Sonic, 2026-12-04, on a *Not timed* card: "i would want to be able to hit 'play' and see it in my video
player to test it"): *Not timed*'s *Play* in the window — ▶'s press and ▶'s one opener (`screens.play_file`).

What this holds: the card offers *Play* after *Check again* (a line about no episode doesn't); the press reacts at
once (its arc before the look, a second press meanwhile asks nothing); the video Connect checked opens in the player
Settings names — or the one Windows opens videos with — with the subtitle Connect checked, at the stretch tsubasa
flagged; a player that can't be told opens it plainly and the bar says what to load and where to look; a video
that's gone says so in ▶'s words and opens nothing; the episode's own ▶ is unchanged.

What a wrong answer would cost a learner: a button that seems dead (pressed twice: two players), the player at the
wrong moment or with another subtitle, or a silent nothing for a gone video. Real subtitles (`tests/Test Resources/
ja/airing/`); a real ledger in the test's folder; the program starts recorded (nothing is launched).
"""
import os
import shutil
import threading

import pytest
from PyQt6.QtCore import QPointF, QRectF, Qt
from PyQt6.QtGui import QColor, QPainterPath, QPalette
from PyQt6.QtWidgets import QStyle, QStylePainter

from app.connect import ledger as book
from app.connect.ledger import Ledger
from app.qt import press as qpress
from app import theme
from app.qt import screens, strings, style
from app.services import play
from tests.qt.conftest import wait_until
from tests.qt.test_needs_you import button, world  # noqa: F401 (the fixture)

RES = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "Test Resources")
JA_SUB = os.path.join(RES, "ja", "airing", "夜明けの旅団 第01話.srt")
SAY = ("夜明けの旅団 第01話: Not timed to its video (refused), so no cards. tsubasa: 71% of reference lines matched "
       "overall, but 2:00-4:00 and 8:00-10:00 wants its timing moved about -11.2 s from where the rest of the episode "
       "agrees -- a broadcast recording with a commercial break the video does not have.")
MPV = r"C:\Program Files\mpv\mpv.exe"
VLC = r"C:\Program Files (x86)\VideoLAN\VLC\vlc.exe"


@pytest.fixture
def checked(tmp_path, monkeypatch):
    """Connect's ledger (the test's own) whose job for item 3 checked a video and the library's copy of a real
    subtitle -> (video, copy); `video_there=False`: the video gone since."""
    db = str(tmp_path / "connect.db")
    monkeypatch.setattr(book, "path", lambda: db)

    def make(video_there=True):
        video = tmp_path / "アニメ & co" / "夜明けの旅団 第01話 [1080p].mkv"
        video.parent.mkdir(parents=True, exist_ok=True)
        if video_there:
            video.write_bytes(b"\x1aE\xdf\xa3")
        copy = tmp_path / "Library" / "夜明けの旅団 第01話.ja.srt"
        copy.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(JA_SUB, copy)
        with Ledger(db) as led:
            jid = led.queue("ja", 3, "press", None)
            led.set_state(jid, "fit-check", picked={"words": [], "file": str(copy), "video": str(video)})
        return str(video), str(copy)
    return make


@pytest.fixture
def opens(monkeypatch):
    """Every open ▶'s opener asks for, recorded — ("program", program, path, args) / ("system", path) — and whether
    it was on a worker."""
    got, main = [], threading.main_thread()
    monkeypatch.setattr(screens, "open_with_program", lambda program, path, args=None: got.append(
        ("program", program, path, args, threading.current_thread() is not main)))
    monkeypatch.setattr(qpress, "open_now", lambda path: got.append(("system", path,
                                                                    threading.current_thread() is not main)))
    monkeypatch.setattr(screens, "system_player", lambda _path: None)       # (this PC's own association: not read)
    return got


def _card(world_, say=SAY, item=3):
    connect = {"jobs": [], "gaps": [], "needs": [{"id": 11, "kind": "not-timed", "say": say, "item": item,
                                                  "seen_at": None, "at": "2026-12-08T09:00:00Z"}]}
    seed, win, writer, ny = world_(connect=connect, connect_calls={"check_again": lambda *a: True,
                                                                    "mine_anyway": lambda *a: True,
                                                                    "dismiss": lambda *a: True})
    entry = next(e for e in ny.entries if (e.data or {}).get("need_id") == 11)
    return win, ny, entry


def _settings(win, **changes):
    win.services.settings.set(changes)
    assert win.services.settings.flush(5)


def test_not_timed_offers_play_after_check_again_with_its_words(world):
    win, ny, entry = _card(world)
    names = [b.property("action") for b in ny.cards.buttons(entry.key)]
    assert names[:2] == ["check_again", "play_timing"]
    b = button(ny, entry.key, "play_timing")
    assert (b.text(), b.toolTip(), b.accessibleName()) == ("▶", strings.NEEDS_ICONS["play_timing"][1], "Play")


def test_check_again_play_and_dismiss_are_icons_named_by_their_words_and_the_rest_stay_words(world):
    # Sonic (12-08): Play = ▶, Check again = ⟳ (the Anki window's re-check), Dismiss = ✕ — each its words as its
    # accessible name and the first words of its tip (the Qt guide: an icon names itself first); text answers stay
    # words. A screen reader or a Tab still meets "Check again", "Play", "Dismiss"
    win, ny, entry = _card(world)
    want = {"check_again": ("⟳", "Check again"), "play_timing": ("▶", "Play"), "dismiss": ("✕", "Dismiss")}
    assert strings.NEEDS_ICONS["check_again"][0] == strings.ANKI_RECHECK          # the prior art, never a new glyph
    for name, (icon, words) in want.items():
        b = button(ny, entry.key, name)
        assert (b.text(), b.accessibleName()) == (icon, words) and b.toolTip().startswith(words + ": ")
        assert b.focusPolicy() == Qt.FocusPolicy.TabFocus                         # Tab reaches it, as the others
    for name in ("change_video", "mine_anyway"):
        b = button(ny, entry.key, name)
        assert b.text() == b.accessibleName() == strings.NEEDS_ACTIONS[name][0]


def test_check_again_play_and_dismiss_draw_one_size_on_one_middle(world):
    # the lead (12-09, on the s2 shot): ⟳ drew smaller and lower than ▶ and ✕ — it comes from a fallback symbol font.
    # One helper (`style.GlyphButton`) draws each glyph's ink `icon-glyph` px tall on the button's middle, and the three
    # buttons are one width, whatever each glyph's own font and advance
    win, ny, entry = _card(world)
    three = [button(ny, entry.key, n) for n in ("check_again", "play_timing", "dismiss")]
    tall = theme.size("icon-glyph", style.current()[1])
    for b in three:
        assert isinstance(b, style.GlyphButton)
        ink = b.ink().boundingRect()
        assert ink.height() == pytest.approx(tall, abs=0.01)
        assert (ink.center().x(), ink.center().y()) == pytest.approx((b.width() / 2, b.height() / 2), abs=0.01)
    assert len({b.sizeHint().width() for b in three}) == 1 and len({b.height() for b in three}) == 1
    assert all(type(b) is not style.GlyphButton for b in ny.cards.buttons(entry.key)       # words stay words
               if b.property("action") in ("mine_anyway", "change_video"))


def test_a_pressed_glyphs_arc_sits_beside_its_ink_never_on_it(world):
    # the press arc is placed from the glyph's advance (`press.arc_box`, unchanged); the fitted ink is drawn on the
    # middle — the arc's room (`press-room`, both sides) keeps them apart on all three
    win, ny, entry = _card(world)
    for n in ("check_again", "play_timing", "dismiss"):
        b = button(ny, entry.key, n)
        arc, ink = qpress.arc_box(b), b.ink().boundingRect()
        assert arc.left() >= ink.right() and arc.right() <= b.width(), n


def test_a_glyph_is_painted_where_its_ink_is_fitted_in_the_buttons_text_colour(world):
    # the paint, not only the sums: the button's own pixels in its text colour sit in the fitted box, on its middle
    win, ny, entry = _card(world)
    b = button(ny, entry.key, "check_again")
    img = b.grab().toImage()
    want = b.palette().color(QPalette.ColorGroup.Active, QPalette.ColorRole.ButtonText)
    assert want == style.qcolor(style.colours()["ink"])           # the stylesheet's button `color`, the theme's ink
    near = [(x, y) for y in range(3, img.height() - 3) for x in range(3, img.width() - 3)
            if _close(QColor(img.pixel(x, y)), want)]
    assert near, "the glyph is painted"
    dpr = img.devicePixelRatio() or 1.0
    xs, ys = [x / dpr for x, _y in near], [y / dpr for _x, y in near]
    box = b.ink().boundingRect()
    assert box.left() - 1.5 <= min(xs) and max(xs) <= box.right() + 1.5
    assert box.top() - 1.5 <= min(ys) and max(ys) <= box.bottom() + 1.5


def test_the_style_paints_the_frame_only_never_a_second_glyph(world, monkeypatch):
    # one glyph, not two: the style is asked for the button's frame with its label blanked, so it never draws the
    # glyph a second time (at the font's own size and place) under the fitted one. Asked of the style itself: the test
    # platform has no fonts, so a label the style drew would leave no pixel to find (probed, s4)
    asked = []

    class Spy(QStylePainter):
        def drawControl(self, element, opt):
            asked.append((element, opt.text))
            super().drawControl(element, opt)
    monkeypatch.setattr(style, "QStylePainter", Spy)
    win, ny, entry = _card(world)
    for n in ("check_again", "play_timing", "dismiss"):
        asked.clear()
        button(ny, entry.key, n).grab()
        assert asked == [(QStyle.ControlElement.CE_PushButton, "")], n


def _close(a, b, by=40):
    return abs(a.red() - b.red()) + abs(a.green() - b.green()) + abs(a.blue() - b.blue()) <= by


def test_fit_ink_gives_a_small_low_glyph_and_a_tall_one_one_size_and_one_middle():
    # the shapes ⟳ and ▶ had in the card's font (Segoe UI's fallback, measured: ⟳ 9 px tall sitting low, ▶ 13.6 px
    # tall), fitted to 12 px on (40, 18): one height, one middle; the width follows each glyph's own shape
    low, tall = QPainterPath(), QPainterPath()
    low.addEllipse(QRectF(1.7, -9.0, 10.9, 9.0))
    tall.moveTo(2.0, -12.5)
    tall.lineTo(13.8, -5.7)
    tall.lineTo(2.0, 1.1)
    tall.closeSubpath()
    for path, wide in ((low, 10.9 / 9.0), (tall, 11.8 / 13.6)):
        got = style.fit_ink(path, 12, QPointF(40, 18)).boundingRect()
        assert (got.height(), got.center().x(), got.center().y()) == pytest.approx((12, 40, 18), abs=0.01)
        assert got.width() == pytest.approx(12 * wide, abs=0.01)
    assert style.fit_ink(QPainterPath(), 12, QPointF(40, 18)).isEmpty()      # no ink: nothing drawn, no error


def test_every_needs_you_card_with_dismiss_shows_the_same_cross(world):
    # the cards match (the lead's reading of Sonic's ✕): a Connect card of another kind — 第3集 (zh) failed to mine —
    # has the same ✕, named Dismiss, and its own words stay words
    connect = {"jobs": [], "gaps": [], "needs": [{"id": 12, "kind": "mine-failed", "item": 4, "seen_at": None,
                                                  "say": "夜市 第3集: Anki Miner stopped twice on its part 2",
                                                  "at": "2026-12-08T09:00:00Z"}]}
    seed, win, writer, ny = world(connect=connect, connect_calls={"dismiss": lambda *a: True,
                                                                  "try_again": lambda *a: True,
                                                                  "open_logs": lambda *a: True})
    entry = next(e for e in ny.entries if (e.data or {}).get("need_id") == 12)
    b = button(ny, entry.key, "dismiss")
    assert (b.text(), b.accessibleName(), b.toolTip()) == ("✕", "Dismiss", strings.NEEDS_ICONS["dismiss"][1])
    others = [b for b in ny.cards.buttons(entry.key) if b.property("action") != "dismiss"]
    assert others and all(b.text() == strings.NEEDS_ACTIONS[b.property("action")][0] for b in others)


def test_a_not_timed_line_about_no_episode_has_no_play(world):
    win, ny, entry = _card(world, item=None)
    assert button(ny, entry.key, "play_timing") is None and button(ny, entry.key, "dismiss") is not None


def test_play_reacts_at_once_then_opens_the_checked_video_in_settings_player_with_its_subtitle_at_the_stretch(
        world, checked, opens, monkeypatch):
    video, copy = checked()
    win, ny, entry = _card(world)
    _settings(win, open_video="program", open_video_program=MPV)
    gate, looks, real = threading.Event(), [], play.timing_open

    def slow(*a, **k):
        looks.append(a)
        assert gate.wait(5)
        return real(*a, **k)
    monkeypatch.setattr(play, "timing_open", slow)
    b = button(ny, entry.key, "play_timing")
    key = ny._press_key("play_timing", entry)
    b.click()
    assert qpress.live(win, key)                       # the arc is on before the look answers (every press at once)
    b.click()                                          # pressed again while it goes: nothing asked twice
    gate.set()
    assert wait_until(lambda: opens, 5)
    assert opens == [("program", MPV, video, [MPV, "--sub-file=" + copy, "--start=119.5", video], True)]
    assert len(looks) == 1 and looks[0][:2] == ("ja", 3)
    assert wait_until(lambda: not qpress.live(win, key), 5)
    assert entry.key in {e.key for e in ny.entries}    # the card stays: look, then decide


def test_no_program_chosen_the_player_windows_opens_videos_with_is_told(world, checked, opens, monkeypatch):
    video, copy = checked()
    win, ny, entry = _card(world)
    monkeypatch.setattr(screens, "system_player", lambda path: VLC if path == video else None)
    button(ny, entry.key, "play_timing").click()
    assert wait_until(lambda: opens, 5)
    assert opens == [("program", VLC, video, [VLC, "--sub-file=" + copy, "--start-time=119", video], True)]


def test_a_player_that_cant_be_told_opens_it_plainly_and_the_bar_says_what_to_load_and_where(world, checked, opens):
    video, copy = checked()
    win, ny, entry = _card(world)                       # no program chosen, Windows' own player (no association read)
    button(ny, entry.key, "play_timing").click()
    want = strings.NEEDS_PLAY_PLAIN_AT.format(subtitle=os.path.basename(copy), at="2:00")
    assert wait_until(lambda: win.bar_line.full() == want, 5)
    assert opens == [("system", video, True)]
    smplayer = r"C:\Program Files\SMPlayer\smplayer.exe"     # a program Settings names that takes no such switches
    _settings(win, open_video="program", open_video_program=smplayer)
    opens.clear()
    button(ny, entry.key, "play_timing").click()
    assert wait_until(lambda: opens, 5)
    assert opens == [("program", smplayer, video, None, True)]


def test_a_reason_naming_no_stretch_opens_from_the_start_and_the_plain_line_names_no_time(world, checked, opens):
    video, copy = checked()
    win, ny, entry = _card(world, say="夜明けの旅団 第01話: Its timing changes part-way through the video, so no cards.")
    button(ny, entry.key, "play_timing").click()
    want = strings.NEEDS_PLAY_PLAIN.format(subtitle=os.path.basename(copy))
    assert wait_until(lambda: win.bar_line.full() == want, 5)


def test_a_gone_subtitle_opens_the_video_without_it_and_a_plain_open_still_says_where_to_look(world, checked, opens):
    video, copy = checked()
    os.remove(copy)
    win, ny, entry = _card(world)                       # Windows' own player: opened plainly
    button(ny, entry.key, "play_timing").click()
    assert wait_until(lambda: win.bar_line.full() == strings.NEEDS_PLAY_NO_SUBTITLE_AT.format(at="2:00"), 5)
    assert opens == [("system", video, True)]
    _settings(win, open_video="program", open_video_program=MPV)       # told the start: nothing to add
    opens.clear()
    button(ny, entry.key, "play_timing").click()
    assert wait_until(lambda: opens, 5)
    assert opens == [("program", MPV, video, [MPV, "--start=119.5", video], True)]
    assert wait_until(lambda: win.bar_line.full() == strings.NEEDS_PLAY_NO_SUBTITLE, 5)


def test_a_gone_video_says_so_in_plays_words_and_opens_nothing(world, checked, opens):
    checked(video_there=False)
    win, ny, entry = _card(world)
    button(ny, entry.key, "play_timing").click()
    label = entry.data.get("label") or entry.title
    want = strings.PLAY_FAILED.format(name=label, why=play.WHY["not-on-disk"])
    assert wait_until(lambda: win.bar_line.full() == want, 5)
    assert opens == []


# --- ▶'s one opener -------------------------------------------------------------------------------------------- #
def test_play_file_with_nothing_asked_is_the_episodes_own_play_unchanged(opens):
    v = r"D:\アニメ\第01話.mkv"
    assert screens.play_file({"open_video": "program", "open_video_program": MPV}, v, "anime") is True
    assert screens.play_file({}, v, "anime") is True
    assert opens == [("program", MPV, v, None, False), ("system", v, False)]


class _Shlwapi:
    """Windows' AssocQueryStringW, answered: the association's program written into the caller's buffer."""

    def __init__(self, exe, hr=0):
        self.exe, self.hr, self.asked = exe, hr, []

    def AssocQueryStringW(self, flags, what, ext, extra, out, size):    # noqa: N802 (Windows' name)
        self.asked.append((what, ext))
        if self.hr == 0:
            out.value = self.exe
        return self.hr


def test_system_player_reads_the_videos_association(monkeypatch, tmp_path):
    exe = tmp_path / "vlc.exe"
    exe.write_bytes(b"MZ")
    fake = _Shlwapi(str(exe))
    monkeypatch.setattr(screens, "_shlwapi", lambda: fake)
    monkeypatch.setattr(screens.sys, "platform", "win32")
    assert screens.system_player(r"D:\アニメ\第01話.mkv") == str(exe)
    assert fake.asked == [(screens.ASSOCSTR_EXECUTABLE, ".mkv")]
    assert screens.system_player(r"D:\アニメ\no extension") is None            # nothing to ask by
    monkeypatch.setattr(screens, "_shlwapi", lambda: _Shlwapi(str(exe), hr=-2147023741))   # no association
    assert screens.system_player(r"D:\x.mkv") is None
    monkeypatch.setattr(screens, "_shlwapi", lambda: _Shlwapi(str(tmp_path / "gone.exe")))   # not there any more
    assert screens.system_player(r"D:\x.mkv") is None
    monkeypatch.setattr(screens.sys, "platform", "linux")
    assert screens.system_player(r"/v/x.mkv") is None
