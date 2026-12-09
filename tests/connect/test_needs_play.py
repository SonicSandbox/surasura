"""NEEDS-PLAY (Sonic, 2026-12-04: on a *Not timed* line he wanted to "hit 'play' and see it in my video player to test
it"): what *Play* opens, Qt-free — the stretch tsubasa flagged (`fit_check.stretch_at`, its own words), the video and
subtitle Connect checked (`ledger.timing_pick`, read only), the command line each player takes (`play.player_args`)
and the answer the window acts on (`play.timing_open`).

What a wrong answer would cost a learner: the player opening at the wrong moment (or the wrong subtitle), so the check
they asked for shows them nothing; a player handed switches it doesn't know, so it doesn't open at all; a video that's
gone opened as "nothing happened". Real subtitles from `tests/Test Resources/ja|zh/`, a real ledger in the test's
folder; tsubasa's reasons as its `verdict.py` writes them.
"""
import os
import shutil

import pytest

from app.connect import fit_check, ledger as book
from app.connect.ledger import Ledger
from app.services import play

RES = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "Test Resources")
JA_SUB = os.path.join(RES, "ja", "airing", "夜明けの旅団 第01話.srt")
ZH_SUB = os.path.join(RES, "zh", "night_market.srt")
# tsubasa's one-stretch refusal (verdict.py), as Connect's line carries it after the title and its own words
REFUSED = ("{title}: Not timed to its video (refused), so no cards. tsubasa: 71% of reference lines matched overall, "
           "but {where} wants its timing moved about -11.2 s from where the rest of the episode agrees -- a broadcast "
           "recording with a commercial break the video does not have. Refused rather than written: the whole-file "
           "number is carried by the rest of the episode, and this stretch would be visibly out. a subtitle from the "
           "STREAMING release of this episode will pair; this one is timed around an advert break.")


# --- the stretch ------------------------------------------------------------------------------------------------- #
@pytest.mark.parametrize("title, where, at", [
    ("夜明けの旅団 第01話", "2:00-4:00 and 8:00-10:00", 120),        # two stretches: the first one's start
    ("夜明けの旅団 第01話", "the first 18:00", 0),                    # from the start
    ("夜市 第3集", "1:02:05-1:04:00", 3725),                          # past an hour (zh title)
    ("夜市 第3集", "21:40-23:10", 1300),
    ("夜市 第3集", "-0:05-0:40 and 6:00-7:30", 0),                    # a stretch tsubasa starts before 0: from 0
])
def test_stretch_at_reads_the_first_flagged_stretch_from_tsubasas_own_words(title, where, at):
    assert fit_check.stretch_at(REFUSED.format(title=title, where=where)) == at


def test_stretch_at_is_none_for_a_reason_that_names_no_stretch():
    # part-way, listened, gave up, no checker, an empty line: open from the start (never a made-up time)
    for why in (fit_check.PART_WAY.format(media="video"), fit_check.SPEECH_REFUSED, fit_check.SPOT_NO_MATCH,
                fit_check.NO_CHECKER, "", None,
                # a title holding a clock and "but" is not tsubasa's stretch
                "But 2:00-3:00 wants: Not timed to its video (error), so no cards.",
                # tsubasa couldn't tell the start ("?"): no time made up
                REFUSED.format(title="x", where="?-10:00")):
        assert fit_check.stretch_at(why) is None


def test_clock_is_what_a_player_shows():
    assert [play.clock(s) for s in (0, 9, 120, 222, 3599, 3725, -4)] == ["0:00", "0:09", "2:00", "3:42", "59:59",
                                                                          "1:02:05", "0:00"]


# --- the command lines ------------------------------------------------------------------------------------------- #
VIDEO = r"D:\アニメ\夜明けの旅団 & co\第01話 [1080p].mkv"       # spaces, & and Japanese: one argument each
SUB = r"C:\Users\x\AppData\Local\Houseki\Surasura\data\ja\Library\夜明けの旅団\第01話.ja.srt"


# Sonic (12-08): each player starts half a second before the stretch (2:00 -> 1:59.5); the lead (12-09): only a player
# proven to take a decimal start (mpv) gets the half second — the rest the whole second before (1:59)
@pytest.mark.parametrize("program, want", [
    (r"C:\Program Files\mpv\mpv.exe", ["--sub-file=" + SUB, "--start=119.5", VIDEO]),
    (r"C:\Tools\mpv.net\mpvnet.exe", ["--sub-file=" + SUB, "--start=119.5", VIDEO]),
    (r"C:\Program Files (x86)\VideoLAN\VLC\vlc.exe", ["--sub-file=" + SUB, "--start-time=119", VIDEO]),
    (r"C:\Program Files\MPC-HC\mpc-hc64.exe", [VIDEO, "/sub", SUB, "/start", "119000"]),
    (r"C:\Program Files\MPC-BE x64\MPC-BE64.EXE", [VIDEO, "/sub", SUB, "/start", "119000"]),
    (r"C:\Program Files\DAUM\PotPlayer\PotPlayerMini64.exe", [VIDEO, "/sub=" + SUB, "/seek=00:01:59"]),
])
def test_each_player_gets_its_own_switches_for_the_subtitle_and_the_start(program, want):
    assert play.player_args(program, VIDEO, SUB, 120) == [program] + want


def test_a_player_is_told_only_what_there_is():
    vlc = r"C:\VLC\vlc.exe"
    assert play.player_args(vlc, VIDEO, None, 120) == [vlc, "--start-time=119", VIDEO]       # its subtitle gone
    assert play.player_args(vlc, VIDEO, SUB, None) == [vlc, "--sub-file=" + SUB, VIDEO]       # no stretch named
    assert play.player_args(r"C:\P\PotPlayer64.exe", VIDEO, SUB, 3725)[-1] == "/seek=01:02:04"
    assert play.player_args(r"C:\M\mpc-hc.exe", VIDEO, None, 0) == [r"C:\M\mpc-hc.exe", VIDEO, "/start", "0"]


def test_the_half_second_before_the_stretch_never_goes_before_the_start():
    # Sonic (12-08): 0.5 s before the stretch, never before 0:00 — a stretch at 0:00 or 0:00.3 starts at 0:00; past an
    # hour (1:02:05) and a long recording (34 h) keep every digit
    mpv, mpc, pot = r"C:\mpv\mpv.exe", r"C:\M\mpc-be64.exe", r"C:\P\PotPlayer64.exe"
    for stretch, mpv_at, mpc_at, pot_at in ((0, "0", "0", "00:00:00"), (0.3, "0", "0", "00:00:00"),
                                            (1, "0.5", "0", "00:00:00"), (3725, "3724.5", "3724000", "01:02:04"),
                                            (123456, "123455.5", "123455000", "34:17:35")):
        assert play.player_args(mpv, VIDEO, SUB, stretch)[-2] == f"--start={mpv_at}"
        assert play.player_args(mpc, VIDEO, SUB, stretch)[-1] == mpc_at
        assert play.player_args(pot, VIDEO, SUB, stretch)[-1] == f"/seek={pot_at}"


def test_only_a_player_proven_to_start_mid_second_keeps_the_half_second():
    # the lead (12-09): VLC's decimal --start-time was never seen to work here, so it — and every player not proven
    # (MPC-HC / MPC-BE, PotPlayer) — starts on the whole second before; mpv's manual takes decimals. Each start is still
    # before the stretch (2:00, and 0:07.8 -> 0:07.3 -> 0:07), never after it
    assert play.EXACT_START == {"mpv"}
    for stretch, whole, exact in ((120, 119, "119.5"), (7.8, 7, "7.3"), (61.25, 60, "60.75")):
        assert play.player_args(r"C:\VLC\vlc.exe", VIDEO, SUB, stretch)[-2] == f"--start-time={whole}"
        assert play.player_args(r"C:\M\mpc-hc64.exe", VIDEO, SUB, stretch)[-1] == str(whole * 1000)
        assert play.player_args(r"C:\mpv\mpv.exe", VIDEO, SUB, stretch)[-2] == f"--start={exact}"
        assert whole <= float(exact) < stretch


def test_a_player_that_cant_be_told_gets_no_command_line():
    # Windows' own players, anything unknown, a macOS .app: opened plainly by the caller (None here)
    for program in (r"C:\Program Files\Windows Media Player\wmplayer.exe", r"C:\Tools\SMPlayer\smplayer.exe",
                    "/Applications/VLC.app", "", None):
        assert play.player_args(program, VIDEO, SUB, 120) is None


# --- what Connect checked ---------------------------------------------------------------------------------------- #
@pytest.fixture
def checked(tmp_path):
    """A ledger whose job for item 7 (ja) and item 8 (zh) picked a video and a library copy of a real subtitle."""
    def make(lang, item, sub_src, picked_extra=None, video_there=True, sub_there=True):
        folder = tmp_path / "videos" / lang
        folder.mkdir(parents=True, exist_ok=True)
        video = folder / f"{os.path.splitext(os.path.basename(sub_src))[0]}.mkv"
        if video_there:
            video.write_bytes(b"\x1aE\xdf\xa3")          # (an MKV's first bytes: nothing reads them)
        copy = tmp_path / "data" / lang / "Library" / os.path.basename(sub_src)
        copy.parent.mkdir(parents=True, exist_ok=True)
        if sub_there:
            shutil.copyfile(sub_src, copy)
        with Ledger(str(tmp_path / "connect.db")) as led:
            jid = led.queue(lang, item, "press", None)
            led.set_state(jid, "fit-check", picked={"words": [], "file": str(copy), "video": str(video),
                                                     **(picked_extra or {})})
        return str(video), str(copy)
    make.path = str(tmp_path / "connect.db")
    return make


def test_timing_open_is_the_video_and_subtitle_connect_checked_at_the_flagged_stretch(checked):
    ja_video, ja_copy = checked("ja", 7, JA_SUB)
    zh_video, zh_copy = checked("zh", 8, ZH_SUB)
    got = play.timing_open("ja", 7, REFUSED.format(title="夜明けの旅団 第01話", where="2:00-4:00"), checked.path)
    assert got == play.Timing(ja_video, ja_copy, 120, None)
    got = play.timing_open("zh", 8, REFUSED.format(title="夜市", where="the first 5:00"), checked.path)
    assert got == play.Timing(zh_video, zh_copy, 0, None)
    # the other language's item of that number is not this one
    assert play.timing_open("zh", 7, "", checked.path).video is None


def test_timing_open_after_the_copy_beside_the_video_was_tried_is_the_librarys_copy(checked, tmp_path):
    # Michi-NT: `file` became the re-timed copy beside the video; `copy` holds the library's — the one the line is about
    beside = tmp_path / "videos" / "ja" / "beside.srt"
    beside.parent.mkdir(parents=True, exist_ok=True)
    beside.write_text("1\r\n00:00:01,000 --> 00:00:02,000\r\nはい\r\n", encoding="utf-8")
    video, copy = checked("ja", 7, JA_SUB)
    with Ledger(checked.path) as led:
        job = led.job("ja", 7)
        led.set_state(job["id"], "fit-check", picked={"file": str(beside), "copy": copy, "video": video})
    assert play.timing_open("ja", 7, "", checked.path) == play.Timing(video, copy, None, None)


def test_a_missing_video_says_so_in_plays_own_words_and_a_gone_subtitle_opens_the_video_alone(checked):
    checked("ja", 7, JA_SUB, video_there=False)
    got = play.timing_open("ja", 7, REFUSED.format(title="x", where="2:00-4:00"), checked.path)
    assert got.video is None and got.why == play.WHY["not-on-disk"]
    video, _copy = checked("zh", 8, ZH_SUB, sub_there=False)
    assert play.timing_open("zh", 8, "", checked.path) == play.Timing(video, None, None, None)


def test_no_ledger_no_job_or_an_unreadable_pick_is_nothing_to_open(checked, tmp_path):
    assert book.timing_pick(str(tmp_path / "none.db"), "ja", 7) == (None, None)
    checked("ja", 7, JA_SUB)
    assert book.timing_pick(checked.path, "ja", 99) == (None, None)
    assert book.timing_pick(checked.path, "ja", None) == (None, None)
    with Ledger(checked.path) as led:
        led.conn.execute("UPDATE jobs SET picked = '{not json' WHERE item_id = 7")
    assert book.timing_pick(checked.path, "ja", 7) == (None, None)
    assert play.timing_open("ja", 7, "", checked.path).why == play.WHY["not-on-disk"]


def test_timing_pick_never_writes_the_ledger(checked):
    checked("ja", 7, JA_SUB)
    before = os.stat(checked.path).st_mtime_ns, open(checked.path, "rb").read()
    book.timing_pick(checked.path, "ja", 7)
    assert (os.stat(checked.path).st_mtime_ns, open(checked.path, "rb").read()) == before


def test_a_ledger_that_cant_be_read_now_says_so_never_that_the_video_is_gone(tmp_path):
    # review: a busy or damaged record read as "it isn't on disk" would send the learner looking for a video that's there
    damaged = tmp_path / "connect.db"
    damaged.write_bytes(b"not a database, " * 64)
    assert book.timing_pick(str(damaged), "ja", 7) is None
    got = play.timing_open("ja", 7, REFUSED.format(title="夜市", where="2:00-4:00"), str(damaged))
    assert (got.video, got.why, got.start) == (None, play.WHY["ledger-busy"], 120)
