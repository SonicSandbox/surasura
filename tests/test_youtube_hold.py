"""Yt-B (Sonic 2026-11-12: "will this hit from my own network and then will I have issues in the future with too many
requests?"): YouTube's bot check, met once, holds every YouTube call for a day, and YouTube is asked one call at a time,
a little apart (`app/youtube_hold.py`).

What a wrong answer costs: a learner's own address asked again and again after YouTube turned it away (the block lasts
longer), a hold that never ends (a broken record, a clock moved), an age-restricted video taken for the bot check, or
two programs asking YouTube at once. yt-dlp's own words, as it prints them; never the network.
"""
import json
import os
import threading
import time

import pytest

from app import locks, youtube_hold

BOT = ("ERROR: [youtube] dQw4w9WgXcQ: Sign in to confirm you’re not a bot. Use --cookies-from-browser or "
       "--cookies for the authentication.")
TOO_MANY = "ERROR: [youtube] dQw4w9WgXcQ: Unable to download webpage: HTTP Error 429: Too Many Requests"
AGE = ("ERROR: [youtube] dQw4w9WgXcQ: Sign in to confirm your age. This video may be inappropriate for some users. "
       "Use --cookies-from-browser or --cookies for the authentication.")
PRIVATE = "ERROR: [youtube] a429bcdefgh: Private video. Sign in if you've been granted access to this video"


@pytest.fixture(autouse=True)
def root(tmp_path, monkeypatch):
    monkeypatch.setenv("SURASURA_TEST_ROOT", str(tmp_path))
    return tmp_path


def _record(root):
    with open(os.path.join(root, "persistent_root", youtube_hold.NAME), encoding="utf-8") as f:
        return json.load(f)


@pytest.mark.parametrize("text, refused", [
    (BOT, True), (BOT.replace("’", "'"), True), (TOO_MANY, False),
    ("Anki Miner: YouTube asked to confirm that you are not a bot (the fetch was refused)", True),
    (AGE, False), (PRIVATE, False), ("", False), (None, False),
], ids=["bot-curly", "bot-straight", "429", "bot-reworded", "age-check", "id-with-429", "empty", "none"])
def test_only_youtube_turning_the_computer_away_is_a_refusal(text, refused):
    # why: an age-restricted video is the video's own; holding every download for it would stop a day for nothing.
    # HOLD-WHY: a 429 is one request turned away (a video's own wait, `busy`), never the bot check
    assert youtube_hold.refused(text) is refused


def test_the_first_refusal_holds_a_quarter_hour_and_a_later_one_never_lengthens_it(root):
    # why (HOLD-WHY, the lead 2026-12-18): a flat day of no YouTube for one bot check was far too long; it starts short
    now = 1_800_000_000.0
    assert youtube_hold.held(now) is None
    until = youtube_hold.hold(now)
    assert until == now + 15 * 60
    assert youtube_hold.hold(now + 600) == until, "a refusal met during the hold keeps its end"
    assert youtube_hold.held(now + 600) == until
    assert youtube_hold.held(until) is None, "it ends at its end"
    assert youtube_hold.hold(until + 1) == until + 1 + 60 * 60, "after it, the bot check again: a longer hold"
    assert _record(root)["since"] == until + 1


def test_a_hold_grows_each_time_the_bot_check_comes_back_up_to_a_day_and_starts_short_after_a_quiet_day(root):
    # why (HOLD-WHY): 15 min -> 1 h -> 4 h -> 24 h (the cap) while YouTube keeps refusing; a day without a refusal since
    # the last hold ended starts again at 15 min
    now, lengths = 1_800_000_000.0, []
    for _ in range(5):
        until = youtube_hold.hold(now)
        lengths.append(until - now)
        now = until + 60                            # (the bot check again a minute after the hold ended)
    assert lengths == [15 * 60, 60 * 60, 4 * 60 * 60, 24 * 60 * 60, 24 * 60 * 60]
    assert youtube_hold.hold(until + youtube_hold.HOLD_S + 1) == until + youtube_hold.HOLD_S + 1 + 15 * 60
    assert _record(root)["strikes"] == 1


@pytest.mark.parametrize("strikes", ['"three"', "true", "-4", "1e9"], ids=["a-string", "a-bool", "negative", "huge"])
def test_a_broken_count_never_breaks_a_hold(root, strikes):
    # why: a hand-edited or broken record still holds, between the shortest and the longest
    folder = root / "persistent_root"
    folder.mkdir(exist_ok=True)
    (folder / youtube_hold.NAME).write_text(f'{{"until": 1799999000, "strikes": {strikes}}}', encoding="utf-8")
    length = youtube_hold.hold(1_800_000_000.0) - 1_800_000_000.0
    assert 15 * 60 <= length <= youtube_hold.HOLD_S


@pytest.mark.parametrize("content", ["not json{", "[1, 2]", '{"until": "tomorrow"}', '{"until": true}'],
                         ids=["broken", "a-list", "a-string", "a-bool"])
def test_a_broken_record_is_no_hold(root, content):
    # why: a broken file must never stop YouTube for good
    folder = root / "persistent_root"
    folder.mkdir(exist_ok=True)
    (folder / youtube_hold.NAME).write_text(content, encoding="utf-8")
    assert youtube_hold.held() is None


def test_an_end_further_than_a_day_away_is_no_hold_but_a_clock_set_back_a_little_still_holds(root):
    # why: the clock moved back far (or a record from a copied profile) would otherwise hold for weeks; a small
    # correction (review 3: a time sync stepping back a second) must not lift a hold just begun
    now = time.time()
    folder = root / "persistent_root"
    folder.mkdir(exist_ok=True)
    (folder / youtube_hold.NAME).write_text(json.dumps({"until": now + youtube_hold.HOLD_S}), encoding="utf-8")
    until = now + youtube_hold.HOLD_S               # (the longest hold: its cap)
    assert youtube_hold.held(now - 5) == until
    assert youtube_hold.held(now - youtube_hold.SLACK_S - 5) is None
    os.remove(os.path.join(root, "persistent_root", youtube_hold.NAME))
    youtube_hold.hold(now + 10 * youtube_hold.HOLD_S)
    assert youtube_hold.held(now) is None


def test_the_words_say_when_it_tries_again_the_same_all_through_the_hold():
    # why (review 8): "tomorrow" turning "today" at midnight would make Connect's Needs you count it again
    now = time.mktime((2026, 11, 12, 21, 42, 0, 0, 0, -1))           # a Thursday
    said = youtube_hold.words(now + youtube_hold.HOLD_S)
    assert said.startswith(youtube_hold.HEAD) and "until Friday at 21:42" in said and youtube_hold.is_words(said)
    assert not youtube_hold.is_words("YouTube couldn't be reached: check your internet connection")


def test_one_call_at_a_time_and_a_little_apart(monkeypatch):
    # why: the window, Preview and Connect never ask YouTube together, and never back to back
    monkeypatch.setattr(youtube_hold, "GAP_S", 0.4)
    spans, lock = [], threading.Lock()

    def call():
        with youtube_hold.turn():
            start = time.time()
            time.sleep(0.2)
            with lock:
                spans.append((start, time.time()))
    threads = [threading.Thread(target=call) for _ in range(3)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(10)
    spans.sort()
    assert len(spans) == 3
    for (_s1, end), (start, _e2) in zip(spans, spans[1:]):
        assert start >= end + 0.35, f"the next call began {start - end:.2f} s after the last ended"


def test_a_turn_waited_for_is_given_up_at_a_stop():
    # why: a Stop (Connect's, the window's Cancel) never waits behind another program's half-hour playlist
    other = locks.take(youtube_hold.LOCK, "someone else's playlist", owner=object())   # (another program)
    try:
        asked = []

        def stop():
            asked.append(1)
            return len(asked) > 2
        started = time.monotonic()
        with pytest.raises(youtube_hold.Stopped):
            with youtube_hold.turn(stop):
                pytest.fail("no call while another holds the turn")
        assert time.monotonic() - started < 3
    finally:
        other.release()


def test_a_turn_records_its_end_even_when_the_call_fails(root):
    with pytest.raises(RuntimeError):
        with youtube_hold.turn():
            raise RuntimeError("yt-dlp crashed")
    assert abs(_record(root)["last"] - time.time()) < 5
    with youtube_hold.turn():                  # and the lock was let go
        pass


def test_a_record_that_cant_be_read_just_now_is_never_written_over(root, monkeypatch):
    # why (review 2): a scanner holding the file as a turn ends would have written {"last": …} over the hold
    until = youtube_hold.hold()
    before = _record(root)
    with monkeypatch.context() as m:
        m.setattr(youtube_hold, "_read", lambda tries=5: None)
        with youtube_hold.turn():
            pass
    assert _record(root) == before and youtube_hold.held() == until


def test_the_turn_is_one_for_every_install_of_this_user():
    # why (review 2): an installed copy and an alpha ask YouTube from one address
    assert youtube_hold.LOCK in locks.SHARED


def _held_open(monkeypatch, times):
    """The record's file refused `times` times (a scanner holding it), then read as usual."""
    real, left = open, [times]

    def held_open(path, *a, **k):
        if str(path).endswith(youtube_hold.NAME) and left[0] > 0:
            left[0] -= 1
            raise PermissionError(13, "The process cannot access the file", str(path))
        return real(path, *a, **k)
    monkeypatch.setattr(youtube_hold, "open", held_open, raising=False)
    return left


def test_a_record_held_for_a_moment_is_read_again_and_a_hold_in_it_still_holds(root, monkeypatch):
    # why (mutant H6): a scanner's moment must not lift a running hold
    until = youtube_hold.hold()
    _held_open(monkeypatch, 2)
    assert youtube_hold.held() == until


def test_a_record_that_stays_unreadable_is_never_written_over_at_a_turns_end(root, monkeypatch):
    # why (mutant H6): {"last": …} written over it would lose the hold for good
    youtube_hold.hold()
    before = _record(root)
    with monkeypatch.context() as m:
        _held_open(m, 10 ** 6)
        with youtube_hold.turn():
            pass
    assert _record(root) == before


def test_the_gap_is_waited_before_the_lock_is_taken(root, monkeypatch):
    # why (mutant H9): a program that just let go must not take the turn straight back from one already waiting
    monkeypatch.setattr(youtube_hold, "GAP_S", 0.6)
    with youtube_hold.turn():
        pass                                    # (its end recorded now: the next waits GAP_S)
    takes, real = [], locks.take

    def take(*a, **k):
        takes.append(time.monotonic())
        return real(*a, **k)
    monkeypatch.setattr(locks, "take", take)
    started = time.monotonic()
    with youtube_hold.turn():
        pass
    assert takes and takes[0] - started >= 0.45, "the lock was taken before the gap was over"


def test_a_call_that_ended_while_the_lock_was_taken_gets_its_gap_first(monkeypatch):
    # why (mutant H10): another program's call ending between the wait and the take still earns its gap
    gaps = iter([0.0, 0.3, 0.0, 0.0])                 # free; taken — but a call just ended; its gap; free
    monkeypatch.setattr(youtube_hold, "_gap", lambda: next(gaps, 0.0))
    takes, real = [], locks.take

    def take(*a, **k):
        takes.append(1)
        return real(*a, **k)
    monkeypatch.setattr(locks, "take", take)
    with youtube_hold.turn():
        pass
    assert len(takes) == 2, "let go, waited the gap, taken again"


# --- HOLD-WHY (2026-12-18): a hold keeps the refusal's own lines, so it can always be checked later ----------------- #
# A laptop's hold began at 03:11:45, 1.3 s after Ukai's automatic add went on, and the yt-dlp output that set it was
# written over by the next run's log: no one could tell YouTube's refusal from a misread. yt-dlp's own words, as it
# prints them (its stderr: `--no-warnings` leaves only its ERROR lines on a YouTube call).
# yt-dlp's words when YouTube limits the whole session (its address, or the signed-in account) for up to an hour: YouTube's
# own reason, then yt-dlp's explanation (`extractor/youtube`); an older yt-dlp printed YouTube's reason alone
RATE_LIMITED = ("ERROR: [youtube] dQw4w9WgXcQ: This content isn't available, try again later. The current session has "
                "been rate-limited by YouTube for up to an hour. It is recommended to use `-t sleep` to add a delay "
                "between video requests to avoid exceeding the rate limit. For more information, refer to  "
                "https://github.com/yt-dlp/yt-dlp/wiki/Extractors#this-content-isnt-available-try-again-later")
LIMITED = {"session": RATE_LIMITED, "account": RATE_LIMITED.replace("The current session", "Your account"),
           "older-yt-dlp": "ERROR: [youtube] dQw4w9WgXcQ: This content isn’t available, try again later."}
SUBTITLES_429 = "ERROR: Unable to download video subtitles for 'ja': HTTP Error 429: Too Many Requests"
# a video's own trouble, the network, or yt-dlp's own warnings: never YouTube turning the computer away
NOT_A_REFUSAL = {
    "members-only": ("ERROR: [youtube] dQw4w9WgXcQ: Join this channel to get access to members-only content like this "
                     "video, and other exclusive perks."),
    "private": PRIVATE,
    "age": AGE,
    "region": ("ERROR: [youtube] dQw4w9WgXcQ: Video unavailable. The uploader has not made this video available in "
               "your country"),
    "live": "ERROR: [youtube] dQw4w9WgXcQ: This live event will begin in a few moments.",
    "premiere": "ERROR: [youtube] dQw4w9WgXcQ: Premieres in 2 hours",
    "removed": "ERROR: [youtube] dQw4w9WgXcQ: Video unavailable. This video has been removed by the uploader",
    "unavailable": "ERROR: [youtube] dQw4w9WgXcQ: Video unavailable. This content isn’t available.",
    "no-captions-ja": "[info] dQw4w9WgXcQ: There are no subtitles for the requested languages",
    "no-captions-zh": ("WARNING: [youtube] dQw4w9WgXcQ: Requested subtitles zh-Hans, zh-Hant are not available for "
                       "this video"),
    "offline": ("ERROR: [youtube] dQw4w9WgXcQ: Unable to download webpage: <urlopen error [Errno 11001] getaddrinfo "
                "failed> (caused by TransportError(\"<urlopen error [Errno 11001] getaddrinfo failed>\"))"),
    "timed-out": ("ERROR: [youtube] dQw4w9WgXcQ: Unable to download API page: The read operation timed out (caused by "
                  "TransportError('The read operation timed out'))"),
    "403": "ERROR: unable to download video data: HTTP Error 403: Forbidden",
    "po-token": ("WARNING: [youtube] dQw4w9WgXcQ: Some tv client https formats require a GVS PO Token which was not "
                 "provided. They will be skipped as they may yield HTTP Error 403."),
    "js-runtime": ("WARNING: [youtube] No supported JavaScript runtime could be found. YouTube extraction without a "
                   "JS runtime has been deprecated, and some formats may be missing."),
    "n-challenge": ("WARNING: [youtube] dQw4w9WgXcQ: n challenge solving failed: Some formats may be missing. Ensure "
                    "you have a supported JavaScript runtime and challenge solver script distribution installed."),
    "empty-result": "null",
}


@pytest.mark.parametrize("text", NOT_A_REFUSAL.values(), ids=NOT_A_REFUSAL.keys())
def test_a_videos_own_trouble_the_network_or_a_yt_dlp_warning_never_holds_every_download(text):
    # why: a day of no YouTube for one video's trouble (or yt-dlp's own notice) is the misread HOLD-WHY looked for
    assert youtube_hold.refused(text) is False and youtube_hold.busy(text) is False
    assert youtube_hold.refusal_lines(text) == []


def test_only_the_bot_check_on_an_error_line_holds_every_download():
    assert youtube_hold.refused(BOT) is True and youtube_hold.busy(BOT) is False
    assert youtube_hold.refusal_lines(BOT) == [BOT]


# yt-dlp's words for one request turned away: a caption file's download (an ERROR line even under --ignore-errors,
# naming no video), a video's page — the laptop's 12-18 hold was one of these
DOWNLOAD_429 = "ERROR: [download] Got error: HTTP Error 429: Too Many Requests"
TURNED_AWAY = {"429": TOO_MANY, "subtitles-429": SUBTITLES_429, "download-429": DOWNLOAD_429,
               "a-rate-limit": "ERROR: [youtube] dQw4w9WgXcQ: Unable to download webpage: rate-limit exceeded"}


@pytest.mark.parametrize("text", TURNED_AWAY.values(), ids=TURNED_AWAY.keys())
def test_one_request_turned_away_is_that_videos_own_wait_never_every_downloads_hold(text):
    # why (HOLD-WHY, the lead 2026-12-18): one caption track's 429 held all of YouTube for 24 h
    assert youtube_hold.refused(text) is False and youtube_hold.busy(text) is True
    assert youtube_hold.refusal_lines(text, words=youtube_hold.BUSY) == [text[:youtube_hold.SAID_CHARS]]


@pytest.mark.parametrize("text", [
    "WARNING: [youtube] dQw4w9WgXcQ: Sign in to confirm you’re not a bot. This helps protect our community.",
    "WARNING: Unable to download video subtitles for 'ja': HTTP Error 429: Too Many Requests",
    "  WARNING: [youtube] dQw4w9WgXcQ: HTTP Error 429: Too Many Requests. Retrying (1/3)...",
], ids=["one-clients-bot-check", "one-caption-track", "a-retry"])
def test_a_warning_is_never_a_refusal(text):
    # why (the lead's ruling): a warning is yt-dlp going on (another client answered, a retry, one track skipped)
    assert youtube_hold.refused(text) is False and youtube_hold.busy(text) is False
    assert youtube_hold.refused(text + "\n" + BOT) is True, "an error line beside it still counts"


def test_a_hold_keeps_the_refusals_own_lines_and_no_others(root):
    # why: the record is what tells a real bot check from a misread later; a warning or a path line beside it is noise
    stderr = "\n".join([NOT_A_REFUSAL["js-runtime"], NOT_A_REFUSAL["po-token"], BOT, DOWNLOAD_429, ""])
    youtube_hold.hold(1_800_000_000.0, said=stderr)
    assert _record(root)["said"] == [BOT]


def test_the_kept_lines_are_bounded(root):
    # why: a playlist's call can print a refusal per video; the record stays a few hundred bytes
    lines = [f"ERROR: [youtube] lect{i:07d}: Sign in to confirm you’re not a bot. " + "x" * 400 for i in range(9)]
    youtube_hold.hold(1_800_000_000.0, said="\r\n".join(lines))
    said = _record(root)["said"]
    assert len(said) == youtube_hold.SAID_LINES and all(len(line) == youtube_hold.SAID_CHARS for line in said)
    assert said[0].startswith("ERROR: [youtube] lect0000000:"), "the first refusal first"


def test_a_long_line_is_cut_around_the_refusals_words(root):
    # why: Connect's line is Anki Miner's code + its message in one; words past the cut would keep a line saying nothing
    line = "FETCH_FAILED " + "yt-dlp said: " + "の" * 500 + " Sign in to confirm you’re not a bot."
    youtube_hold.hold(1_800_000_000.0, said=line)
    kept = _record(root)["said"][0]
    assert len(kept) == youtube_hold.SAID_CHARS and "Sign in to confirm you’re not a bot." in kept


def test_the_home_folder_is_never_kept(root, monkeypatch):
    # why: the record stays on the computer, but a path holds the learner's name; the log line goes into Send report
    home = os.path.expanduser("~")
    line = f"ERROR: [youtube] {home}{os.sep}Surasura{os.sep}a.part: Sign in to confirm you’re not a bot."
    youtube_hold.hold(1_800_000_000.0, said=line)
    kept = _record(root)["said"][0]
    assert home not in kept and kept.startswith("ERROR: [youtube] ~") and "not a bot" in kept
    other_form = line.replace(home, home.upper().replace("\\", "/"))
    youtube_hold.hold(1_800_000_000.0 + 2 * youtube_hold.HOLD_S, said=other_form)
    kept = _record(root)["said"][0]
    assert kept.startswith("ERROR: [youtube] ~"), "another case or slash is the same folder"


def test_a_refusal_during_the_hold_keeps_the_first_ones_lines_and_a_new_hold_its_own(root):
    # why: the first refusal is the one that began the hold; a later hold must never show an old day's line
    now = 1_800_000_000.0
    other = BOT.replace("dQw4w9WgXcQ", "lecture0002")
    until = youtube_hold.hold(now, said=BOT)
    youtube_hold.hold(now + 60, said=other)
    assert _record(root)["said"] == [BOT]
    until = youtube_hold.hold(until + 1, said=other)
    assert _record(root)["said"] == [other]
    youtube_hold.hold(until + 1)
    assert _record(root)["said"] == [], "a hold with no line given keeps none, never the last one's"


def test_a_turn_keeps_the_holds_lines(root):
    # why: every call's end rewrites the record (`last`): the lines must survive it
    youtube_hold.hold(said=BOT)
    with youtube_hold.turn():
        pass
    assert _record(root)["said"] == [BOT]


def test_a_new_hold_is_written_in_the_apps_log_with_its_lines_and_one_met_during_it_is_not(root, monkeypatch):
    # why: the app's log travels in Send report (scrubbed): #PKMRZK had the hold's words but not what began it
    lines = []
    monkeypatch.setattr(youtube_hold.path_utils, "write_app_log", lines.append)
    youtube_hold.hold(said=BOT)
    youtube_hold.hold(said=BOT.replace("dQw4w9WgXcQ", "lecture0002"))
    assert len(lines) == 1 and BOT in lines[0] and "youtube" in lines[0].lower()
    youtube_hold.hold(site=youtube_hold.BILIBILI, said="ERROR: [BiliBili] 1x: HTTP Error 412: Precondition Failed")
    assert len(lines) == 2 and "HTTP Error 412" in lines[1] and "bilibili.com" in lines[1]


# --- HOLD-WHY: one video turned away waits on its own -------------------------------------------------------------- #
def test_a_video_turned_away_waits_alone_and_briefly_with_its_line_kept(root, monkeypatch):
    # why (the lead's ruling): one 429 backs off that video only — every other video, and every other call, goes on
    logged = []
    monkeypatch.setattr(youtube_hold.path_utils, "write_app_log", logged.append)
    now = 1_800_000_000.0
    until = youtube_hold.back_off("dQw4w9WgXcQ", now, said=DOWNLOAD_429)
    assert until == now + youtube_hold.VIDEO_S == now + 15 * 60
    assert youtube_hold.backed_off("dQw4w9WgXcQ", now + 60) == until
    assert youtube_hold.backed_off("lecture0002", now + 60) is None, "another video goes on"
    assert youtube_hold.held(now + 60) is None, "nothing else is held"
    assert youtube_hold.backed_off("dQw4w9WgXcQ", until) is None, "briefly: it ends"
    assert youtube_hold.back_off("dQw4w9WgXcQ", now + 60, said=TOO_MANY) == until, "asked again: its end kept"
    assert _record(root)["videos"]["dQw4w9WgXcQ"]["said"] == [DOWNLOAD_429]
    assert len(logged) == 1 and DOWNLOAD_429 in logged[0] and "dQw4w9WgXcQ" in logged[0]


def test_the_waiting_videos_are_bounded_and_the_ended_ones_dropped(root):
    # why: a long playlist turned away video after video must not grow the record without end
    now = 1_800_000_000.0
    youtube_hold.back_off("ended000001", now - youtube_hold.VIDEO_S - 1, said=TOO_MANY)
    for i in range(youtube_hold.VIDEOS_KEPT + 5):
        youtube_hold.back_off(f"lect{i:07d}", now + i, said=TOO_MANY)
    videos = _record(root)["videos"]
    assert len(videos) == youtube_hold.VIDEOS_KEPT and "ended000001" not in videos
    assert f"lect{youtube_hold.VIDEOS_KEPT + 4:07d}" in videos, "the newest kept"


def test_a_videos_wait_keeps_a_running_hold_and_a_hold_keeps_the_waiting_videos(root):
    # why: one record holds both; neither write may lose the other
    now = 1_800_000_000.0
    youtube_hold.back_off("dQw4w9WgXcQ", now, said=TOO_MANY)
    until = youtube_hold.hold(now + 1, said=BOT)
    assert youtube_hold.backed_off("dQw4w9WgXcQ", now + 2) == now + youtube_hold.VIDEO_S, "a hold keeps the videos"
    youtube_hold.back_off("lecture0002", now + 3, said=TOO_MANY)
    assert youtube_hold.held(now + 4) == until and _record(root)["said"] == [BOT], "a video's wait keeps the hold"


def test_a_video_words_say_when_it_is_asked_again():
    now = time.mktime((2026, 12, 18, 3, 11, 45, 0, 0, -1))           # a Friday
    said = youtube_hold.video_words(now + youtube_hold.VIDEO_S)
    assert said.startswith(youtube_hold.VIDEO_HEAD) and "again at" in said and "03:26" in said  # (s3: short)
    assert not youtube_hold.is_words(said), "never said as every download's hold"


# --- HOLD-WHY s2 (the lead 2026-12-18): YouTube's "rate-limited … for up to an hour" is the whole session's ---------- #
@pytest.mark.parametrize("text", LIMITED.values(), ids=LIMITED.keys())
def test_youtubes_session_limit_holds_every_download_for_one_hour(root, text):
    # why (the lead's ruling): YouTube says the session (the address, or the account) is limited for up to an hour,
    # never one video: asking another video meanwhile only meets it again
    assert youtube_hold.refused(text) is True
    now = 1_800_000_000.0
    until = youtube_hold.hold(now, said=text)
    assert until == now + youtube_hold.LIMITED_S == now + 60 * 60
    assert youtube_hold.held(now + 1) == until and youtube_hold.backed_off("dQw4w9WgXcQ", now + 1) is None
    assert _record(root)["said"] == youtube_hold.refusal_lines(text) != []


def test_the_session_limit_is_said_as_itself_never_as_the_bot_check(root):
    now = time.mktime((2026, 12, 18, 3, 11, 45, 0, 0, -1))           # a Friday
    until = youtube_hold.hold(now, said=RATE_LIMITED)
    said = youtube_hold.words(until)
    assert said.startswith(youtube_hold.LIMITED_HEAD) and "until" in said and "04:11" in said  # (s3: short)
    assert youtube_hold.HEAD not in said and youtube_hold.is_words(said), "every download's hold, said once"
    assert youtube_hold.words(youtube_hold.hold(until + 1, said=BOT)).startswith(youtube_hold.HEAD), \
        "the bot check after it is said as the bot check"


def test_the_session_limit_stays_outside_the_bot_checks_steps(root):
    # why (the lead's ruling): a fixed hour, outside 15 min -> 24 h: it neither grows nor is grown by the bot check
    now = 1_800_000_000.0
    first = youtube_hold.hold(now, said=RATE_LIMITED)
    assert youtube_hold.hold(first + 1, said=BOT) == first + 1 + 15 * 60, "a limit before it: the bot check starts short"
    bot = first + 1 + 15 * 60
    limit = youtube_hold.hold(bot + 60, said=RATE_LIMITED)
    assert limit == bot + 60 + 60 * 60, "after a bot check: still one hour"
    assert youtube_hold.hold(limit + 60, said=BOT) == limit + 60 + 60 * 60, "the bot check's next step, not past it"
    assert _record(root)["strikes"] == 2
    again = youtube_hold.hold(limit + 60 + 60 * 60 + 1, said=RATE_LIMITED)
    assert again - (limit + 60 + 60 * 60 + 1) == 60 * 60, "a limit after a longer hold: still one hour"


def test_a_session_limit_met_during_a_hold_never_changes_it(root):
    now = 1_800_000_000.0
    until = youtube_hold.hold(now, said=BOT)
    assert youtube_hold.hold(now + 1, said=RATE_LIMITED) == until and _record(root)["said"] == [BOT]
    assert youtube_hold.words(until).startswith(youtube_hold.HEAD)


def test_the_bot_check_beside_a_session_limit_is_the_bot_checks_hold(root):
    now = 1_800_000_000.0
    assert youtube_hold.hold(now, said=RATE_LIMITED + "\n" + BOT) == now + 15 * 60
    assert _record(root)["strikes"] == 1


def test_a_session_limit_on_a_warning_line_holds_nothing():
    assert youtube_hold.refused("WARNING: " + RATE_LIMITED.split("ERROR: ", 1)[1]) is False


def test_a_line_shorter_than_the_cut_is_kept_whole_wherever_its_words_sit():
    # why (HOLD-WHY s2 review, bounds): a line under SAID_CHARS with its words past the middle was cut from a negative
    # start — Python's from-the-end — and kept only its tail, the refusal's words lost
    line = ("ERROR: [youtube] dQw4w9WgXcQ: Unable to extract initial player response; " + "動画の字幕を読み込めません。" * 6 +
            " Sign in to confirm you’re not a bot. Use --cookies-from-browser")
    assert len(line) < youtube_hold.SAID_CHARS and line.find("not a bot") > youtube_hold.SAID_CHARS // 2
    assert youtube_hold.refusal_lines(line) == [line]
    zh = "ERROR: [youtube] dQw4w9WgXcQ: " + "无法下载此视频的字幕，请稍后再试。" * 8 + " HTTP Error 429: Too Many Requests"
    assert youtube_hold.refusal_lines(zh, words=youtube_hold.BUSY) == [zh]


def test_a_home_folder_holding_the_words_never_breaks_the_kept_lines(monkeypatch):
    # why (review, bounds): the words found before `~` took the home folder's place, then looked for again
    monkeypatch.setattr(os.path, "expanduser", lambda path: "C:\\Users\\ratelimit")
    line = "ERROR: [download] C:\\Users\\ratelimit\\Videos\\a.ja.vtt: HTTP Error 400: Bad Request"
    assert youtube_hold.refusal_lines(line, words=youtube_hold.BUSY) == ["ERROR: [download] ~\\Videos\\a.ja.vtt: "
                                                                         "HTTP Error 400: Bad Request"]


def test_a_session_limit_held_open_for_a_moment_is_still_said_as_itself(root, monkeypatch):
    # why (HOLD-WHY s2 review, state): read once, a scanner's moment said the bot check instead, and Connect's Needs
    # you counted the one hold twice
    until = youtube_hold.hold(said=RATE_LIMITED)
    _held_open(monkeypatch, 2)
    assert youtube_hold.words(until).startswith(youtube_hold.LIMITED_HEAD)


@pytest.mark.parametrize("strikes", [-1, -3], ids=["minus-one", "minus-three"])
def test_a_negative_count_is_no_count_the_shortest_hold(root, strikes):
    # why (mutant N8): read as an index from the end, -1 would hold a day for the first refusal
    folder = root / "persistent_root"
    folder.mkdir(exist_ok=True)
    (folder / youtube_hold.NAME).write_text(f'{{"until": 1799999000, "strikes": {strikes}}}', encoding="utf-8")
    assert youtube_hold.hold(1_800_000_000.0) - 1_800_000_000.0 == youtube_hold.STEPS_S[0]


def test_the_steps_clock_is_the_last_bot_checks_hold_never_a_session_limits(root):
    # why (mutants N10, N11): a session limit after a quiet day must not carry the bot check's steps on — the steps
    # grow only while the bot check itself comes back within a day
    now = 1_800_000_000.0
    bot = youtube_hold.hold(now, said=BOT)
    limit = youtube_hold.hold(bot + youtube_hold.HOLD_S - 600, said=RATE_LIMITED)
    later = limit + 60                              # (within a day of the limit, past a day since the bot check's hold)
    assert later - bot > youtube_hold.HOLD_S and youtube_hold.hold(later, said=BOT) == later + 15 * 60


def test_a_videos_wait_set_far_ahead_is_no_wait(root):
    # why (mutant N20): a clock moved back must never leave one video waiting for days
    folder = root / "persistent_root"
    folder.mkdir(exist_ok=True)
    now = 1_800_000_000.0
    record = {"videos": {"dQw4w9WgXcQ": {"until": now + 2 * youtube_hold.HOLD_S, "said": []}}}
    (folder / youtube_hold.NAME).write_text(json.dumps(record), encoding="utf-8")
    assert youtube_hold.backed_off("dQw4w9WgXcQ", now) is None


def test_a_video_turned_away_again_after_its_wait_waits_anew(root):
    # why (mutant N21): an ended wait kept in the record would be "already waiting" and the new turn-away lost
    now = 1_800_000_000.0
    first = youtube_hold.back_off("dQw4w9WgXcQ", now, said=TOO_MANY)
    again = first + 60
    assert youtube_hold.back_off("dQw4w9WgXcQ", again, said=TOO_MANY) == again + youtube_hold.VIDEO_S
    assert youtube_hold.backed_off("dQw4w9WgXcQ", again + 1) == again + youtube_hold.VIDEO_S



# --- HOLD-WHY s3 (Sonic 2026-12-18: "they should have the ability to try again soon anyway. what we don't want is
# clutter in the UI and too many options to pick"): short words, and what waited is asked again by itself ---------- #
def _short_words():
    from app.connect import online
    from modules.youtube_downloader import downloader
    now = time.time()
    return {"video": youtube_hold.video_words(now + 900), "limited": youtube_hold.LIMITED_WORDS.format(when="21:42"),
            "busy": downloader.VIDEO_BUSY, "turned-away": online.TURNED_AWAY, "connect-limited": online.LIMITED}


@pytest.mark.parametrize("key", ["video", "limited", "busy", "turned-away", "connect-limited"])
def test_s3_each_waits_words_are_a_glyph_and_a_few_words_never_later_or_the_next_start(key):
    # why: Sonic wants no clutter; the wait ends by itself and is asked again then, so "try it again later" or "at the
    # next start" would be untrue as well as long
    words = _short_words()[key]
    assert words.startswith("⏳") and len(words) <= 60, words
    assert "later" not in words and "next start" not in words and "Connect" not in words
    assert youtube_hold.soon(words), "each is read back as a wait that ends by itself"


def test_s3_a_short_waits_end_is_its_clock_today_and_its_day_on_another():
    # why: "again at Thursday at 21:42" for a quarter hour's wait is clutter; a wait past midnight still names its day
    now = time.mktime((2026, 12, 18, 21, 0, 0, 0, 0, -1))
    assert youtube_hold._at(now + 42 * 60, now) == "21:42"
    assert youtube_hold._at(now + 4 * 3600, now) == "Saturday 01:00"


def test_s3_the_bot_checks_words_are_never_a_short_wait():
    # why: the bot check's hold grows when asked sooner: it is never asked again by itself
    assert not youtube_hold.soon(youtube_hold.words(time.time() + 900))
    assert not youtube_hold.soon(None) and not youtube_hold.soon("")


def test_s3_again_at_is_the_end_of_the_waits_begun_since_the_run_began(root):
    # why: a run asks again once, at the end of the waits it met; an older wait (another run's) is not this run's
    now = 1_800_000_000.0
    youtube_hold.back_off("oldVideo001", now=now - 60)
    assert youtube_hold.again_at(now, now) is None, "begun before the run: not its"
    youtube_hold.back_off("dQw4w9WgXcQ", now=now + 5)
    youtube_hold.back_off("a429bcdefgh", now=now + 9)
    assert youtube_hold.again_at(now, now + 10) == now + 9 + youtube_hold.VIDEO_S, "the last one's end: one try"


def test_s3_again_at_takes_a_session_limit_begun_since_but_never_the_bot_checks_hold(root):
    # why: the session limit ends by itself in an hour; the bot check's steps lengthen when asked sooner
    now = 1_800_000_000.0
    youtube_hold.back_off("dQw4w9WgXcQ", now=now + 1)
    until = youtube_hold.hold(now + 2, said=LIMITED["session"])
    assert youtube_hold.again_at(now, now + 3) == until == now + 2 + youtube_hold.LIMITED_S
    assert youtube_hold.again_at(now + 10, now + 11) is None, "a session limit begun before the run: not its"
    youtube_hold.hold(until + 1, said=BOT)
    assert youtube_hold.again_at(until, until + 2) is None, "the bot check's hold: nothing asked again by itself"


def test_s3_a_wait_that_ended_before_the_run_did_is_asked_at_once_never_a_quarter_hour_late(root):
    # why (review s3 S3): a long playlist run outlives its own video's wait; its end is past, so the try comes at once
    now = 1_800_000_000.0
    youtube_hold.back_off("dQw4w9WgXcQ", now=now + 1)
    assert youtube_hold.again_at(now, now + 2 * youtube_hold.VIDEO_S) == now + 1 + youtube_hold.VIDEO_S
