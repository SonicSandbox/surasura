# SPDX-License-Identifier: GPL-3.0-or-later
"""The downloader window's ⋯ › bilibili.com sign-in (BILIBILI, 3.0.27; Sonic's B2, B3): how yt-dlp signs in to
bilibili.com (not at all, from Firefox, or from a cookies.txt file the learner exported) and bilibili's own tick.

What a wrong answer costs a learner: a sign-in or a tick written by opening the window (a call made as them that they
never chose); a cancelled file pick that drops the sign-in they had; a Download whose bilibili.com links don't carry
the sign-in and tick as they stand at the press. On the window harness's terms (`tests/qt/conftest.py`); yt-dlp faked.
"""
import os

import pytest

pytest.importorskip("PyQt6")

from PyQt6.QtWidgets import QFileDialog  # noqa: E402

from tests.qt.conftest import _per_test_window_state, qapp, wait_until  # noqa: E402,F401  (the window harness)
from modules.youtube_downloader import downloader as core  # noqa: E402
from modules.youtube_downloader import qt_window, ytdlp_manager  # noqa: E402
from modules.youtube_downloader import qt_strings as S  # noqa: E402
from modules.youtube_downloader.tests.test_qt_window import _downloader, main  # noqa: E402,F401

VIDEO = "https://www.bilibili.com/video/BV1GJ411x7h7"


def _sign_ins(w):
    return [a for a in w.bilibili_menu.actions() if not a.isSeparator()]


def test_opening_writes_nothing_and_offers_three_sign_ins_and_its_own_tick(main):
    w = _downloader(main)
    assert [a.text() for a in _sign_ins(w)] == [S.BILIBILI_NONE, S.BILIBILI_FIREFOX, S.BILIBILI_FILE, S.BILIBILI_RISK]
    assert all(a.toolTip() and a.toolTip() != a.text() for a in _sign_ins(w))
    assert w.bilibili_menu.menuAction().toolTip() == S.BILIBILI_MENU_TIP
    assert w.bilibili_none.isChecked() and not w.bilibili_risk.isChecked()
    assert main.sets == []                                           # nothing written by opening it
    assert S.BILIBILI_MENU in [a.text() for a in w.more_menu.actions()]


def test_firefox_and_the_tick_are_saved_at_once_and_shown_again_next_time(main):
    w = _downloader(main)
    w.bilibili_firefox.trigger()
    w.bilibili_risk.trigger()
    assert main.sets == [{"bilibili_cookies": "firefox"}, {"bilibili_risk_acknowledged": True}]
    w.close()
    again = _downloader(main)
    assert again.bilibili_firefox.isChecked() and again.bilibili_risk.isChecked()
    again.bilibili_none.trigger()
    assert main.sets[-1] == {"bilibili_cookies": ""} and again.bilibili_none.isChecked()


def test_a_cookies_file_keeps_its_place_and_a_cancelled_pick_keeps_the_sign_in_there_was(main, monkeypatch, tmp_path):
    w = _downloader(main)
    w.bilibili_firefox.trigger()
    monkeypatch.setattr(QFileDialog, "getOpenFileName", staticmethod(lambda *a, **k: ("", "")))
    w.bilibili_file.trigger()                                        # cancelled: still Firefox, nothing written
    assert w.bilibili_firefox.isChecked() and main.sets == [{"bilibili_cookies": "firefox"}]
    chosen = tmp_path / "書類" / "bilibili_cookies.txt"
    monkeypatch.setattr(QFileDialog, "getOpenFileName", staticmethod(lambda *a, **k: (chosen.as_posix(), "")))
    w.bilibili_file.trigger()
    assert main.sets[-1] == {"bilibili_cookies": os.path.normpath(str(chosen))} and w.bilibili_file.isChecked()


def test_download_hands_a_bilibili_com_link_the_sign_in_and_tick_as_they_stand(main, monkeypatch):
    monkeypatch.setattr(ytdlp_manager, "ensure_available", lambda log: "yt-dlp.exe")
    seen = []
    monkeypatch.setattr(core, "extract", lambda urls, *a, **k: seen.append((urls, k.get("bilibili"))))
    w = _downloader(main, ack=True)
    w.bilibili_firefox.trigger()
    w.bilibili_risk.trigger()
    w.links.setPlainText("【台北夜市一日游】 https://b23.tv/AbCd123\n" + VIDEO)
    w.download.click()
    wait_until(lambda: seen and w.running is None)
    assert seen == [(["【台北夜市一日游】 https://b23.tv/AbCd123", VIDEO], {"cookies": "firefox", "acknowledged": True})]


def test_a_youtube_only_download_is_asked_nothing_about_bilibili(main, monkeypatch):
    monkeypatch.setattr(ytdlp_manager, "ensure_available", lambda log: "yt-dlp.exe")
    seen = []
    monkeypatch.setattr(core, "extract", lambda urls, *a, **k: seen.append(k))
    w = _downloader(main, ack=True)
    w.links.setPlainText("https://www.youtube.com/watch?v=dQw4w9WgXcQ")
    w.download.click()
    wait_until(lambda: seen and w.running is None)
    assert "bilibili" not in seen[0]


# --- (s3) Download asks only the link's own site's tick (the lead's ruling, 12-08; PROVISIONAL) --------------------- #
def _ticked_bilibili(w):
    w.bilibili_firefox.trigger()
    w.bilibili_risk.trigger()


def test_bilibilis_tick_alone_turns_download_on_without_youtubes(main):
    # A Chinese learner may never touch YouTube: bilibili's own tick is enough for its links.
    w = _downloader(main)
    assert not w.risk.isChecked() and not w.download.isEnabled()
    _ticked_bilibili(w)
    assert w.download.isEnabled()
    w.bilibili_risk.trigger()                                        # taken back: off again
    assert not w.download.isEnabled()


def test_a_bilibili_com_only_paste_never_meets_youtubes_tick(main, monkeypatch):
    monkeypatch.setattr(ytdlp_manager, "ensure_available", lambda log: "yt-dlp.exe")
    seen = []
    monkeypatch.setattr(core, "extract", lambda urls, *a, **k: seen.append((urls, k.get("bilibili"))))
    w = _downloader(main)
    _ticked_bilibili(w)
    w.links.setPlainText("【台北夜市一日游】 https://b23.tv/AbCd123\n" + VIDEO)
    w.download.click()
    wait_until(lambda: seen and w.running is None)
    assert seen == [(["【台北夜市一日游】 https://b23.tv/AbCd123", VIDEO], {"cookies": "firefox", "acknowledged": True})]
    assert {"youtube_risk_acknowledged": True} not in main.sets and not w.risk.isChecked()


def test_without_youtubes_tick_its_links_are_left_out_and_said_and_bilibili_com_goes_on(main, monkeypatch):
    monkeypatch.setattr(ytdlp_manager, "ensure_available", lambda log: "yt-dlp.exe")
    seen = []
    monkeypatch.setattr(core, "extract", lambda urls, *a, **k: seen.append(urls))
    w = _downloader(main)
    _ticked_bilibili(w)
    w.links.setPlainText("https://www.youtube.com/watch?v=dQw4w9WgXcQ\n" + VIDEO +
                         "\nhttps://www.bilibili.tv/en/video/2041863208")
    w.download.click()
    wait_until(lambda: seen and w.running is None)
    assert seen == [[VIDEO]]
    assert w.status.text() == S.YOUTUBE_NOT_TICKED.format(risk=S.RISK) + " " + S.NONE_NEW   # said at the run's end


def test_without_youtubes_tick_a_youtube_only_paste_starts_nothing_and_says_why(main, monkeypatch):
    monkeypatch.setattr(core, "extract", lambda *a, **k: pytest.fail("fetched without YouTube's tick"))
    w = _downloader(main)
    _ticked_bilibili(w)
    w.links.setPlainText("https://www.youtube.com/watch?v=dQw4w9WgXcQ")
    w.download.click()
    assert w.running is None and w.status.text() == S.YOUTUBE_NOT_TICKED.format(risk=S.RISK)


def test_with_youtubes_tick_alone_a_mixed_paste_still_goes_whole_to_the_download(main, monkeypatch):
    # bilibili.com's own gate stays the download's (`extract` turns its link away, saying which tick is missing).
    monkeypatch.setattr(ytdlp_manager, "ensure_available", lambda log: "yt-dlp.exe")
    seen = []
    monkeypatch.setattr(core, "extract", lambda urls, *a, **k: seen.append((urls, k.get("bilibili"))))
    w = _downloader(main, ack=True)
    w.links.setPlainText("https://www.youtube.com/watch?v=dQw4w9WgXcQ\n" + VIDEO)
    w.download.click()
    wait_until(lambda: seen and w.running is None)
    assert seen == [(["https://www.youtube.com/watch?v=dQw4w9WgXcQ", VIDEO], {"cookies": "", "acknowledged": False})]


def test_the_preview_window_hands_the_sign_in_and_tick_as_they_stand_to_its_run(main, monkeypatch):
    # (s3) Preview reads a bilibili.com link signed in, as Download does: the window's settings at the press.
    from modules.youtube_downloader import preview as pv
    from modules.youtube_downloader import qt_preview
    seen = []

    def fake(url, lang, add_front, ask_playlist, status, should_stop=None, fetch=None, score=None, bilibili=None,
             **_kw):
        seen.append((url, bilibili, getattr(fetch, "__self__", None)))
        return pv.Outcome(error=S.NO_TRANSCRIPT)
    monkeypatch.setattr(pv, "run_preview", fake)
    w = _downloader(main)
    _ticked_bilibili(w)
    p = qt_preview.open(main)
    p.link.setText(VIDEO)
    p.go.click()
    assert wait_until(lambda: seen and not p.running)
    url, bilibili, runs = seen[0]
    assert url == VIDEO and bilibili == {"cookies": "firefox", "acknowledged": True} and runs.bilibili == bilibili


# --- HELP-1213 (a learner's #help report, 12-13): a run that made nothing says why, never only "no new transcripts" #
@pytest.mark.parametrize("language", ["ja", "zh"])
def test_a_bilibili_com_link_without_a_sign_in_ends_saying_where_to_sign_in_never_only_no_new(main, monkeypatch,
                                                                                               language):
    # The learner ticked bilibili's risk but never chose a sign-in: the real downloader turns the link away before any
    # call. The done line is what they read last — it must name ⋯ › bilibili.com sign-in, not "no new transcripts".
    monkeypatch.setattr(ytdlp_manager, "ensure_available", lambda log: "yt-dlp.exe")
    main.services.settings.set({"target_language": language})
    w = _downloader(main)
    wait_until(lambda: w.language == language)
    w.bilibili_risk.trigger()                                        # the tick, no sign-in
    w.links.setPlainText(VIDEO)
    w.download.click()
    wait_until(lambda: w.running is None)
    assert w.status.text() == S.NONE_NEW_WHY.format(why=core.BILIBILI_NO_LOGIN.format(url=VIDEO))
    assert S.BILIBILI_MENU in w.status.text()


def test_several_problems_and_nothing_made_count_them_and_say_the_first(main, monkeypatch):
    # Two bilibili.com links yt-dlp couldn't read (signed in, both private): nothing came in, two things went wrong.
    monkeypatch.setattr(ytdlp_manager, "ensure_available", lambda log: "yt-dlp.exe")

    def extract(urls, folder, log=print, **k):
        for u in urls:
            log(f"  ! could not read {u}: this video is private")
    monkeypatch.setattr(core, "extract", extract)
    w = _downloader(main, ack=True)
    other = "https://www.bilibili.com/video/BV1xx411c7mD"
    w.links.setPlainText(f"{VIDEO}\n{other}")
    w.download.click()
    wait_until(lambda: w.running is None)
    assert w.status.text() == S.NONE_NEW_WHY_N.format(n="2", why=f"could not read {VIDEO}: this video is private")


def test_a_run_that_made_nothing_and_said_nothing_wrong_still_says_no_new_transcripts(main, monkeypatch):
    # Everything asked was in the library already: no problem to name, the plain line stays.
    monkeypatch.setattr(ytdlp_manager, "ensure_available", lambda log: "yt-dlp.exe")
    monkeypatch.setattr(core, "extract", lambda urls, folder, log=print, **k: log("  [skip] already have it"))
    w = _downloader(main, ack=True)
    w.links.setPlainText("https://www.youtube.com/watch?v=dQw4w9WgXcQ")
    w.download.click()
    wait_until(lambda: w.running is None)
    assert w.status.text() == S.NONE_NEW
