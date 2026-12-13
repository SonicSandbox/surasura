"""The journey's ▶ and ⇄ on a book whose audiobook carries its own timed subtitle (AUDIOBOOK-PLAY, 3.0.23).

A learner keeps a book as its EPUB, its audiobook as one `.m4b`, and a timed `.srt` of the book read against that audio,
side by side under one name. Connect cuts the book's cards from that subtitle (Kura-AB3 / AB5: the audiobook's own
timing, checked by the spot-check or trusted) — but builds that line-up afresh at each job and never writes it down.
The journey's ▶ (BOOK-PLAY, 3.0.22) read only the line-ups written (`lineup.lined`), so every line of such a book showed
no ▶ at all, while its cards came with the narrator's sound. Now the ▶ and ⇄ ask Connect's own rule first
(`runner.own_lineup`), as Connect's pick does.

What a wrong answer would cost a learner: no ▶ on a book they made the read-along for (the report); a ▶ from a subtitle
Connect itself would never cut from (heard out of time, never checked, timed to a longer recording, *Keep them
together*) — the wrong words in their ear; a 17,000-cue subtitle read again on every render (the journey's speed).

Real data: a real EPUB of the suite's Japanese and Chinese sentences (`context_test.txt`), a real M4B (its length and
tags) and an `.srt` of those sentences, paired and checked by a real look into a real store (Hon's helpers).
"""
import os
import pathlib
from unittest.mock import patch

import pytest

from app import audiobooks
from app.connect import add_audio, library, lineup, runner, swap
from tests import cli_helpers as h
from tests import connect_helpers as c
from tests.test_audiobook_items import _audio_items, _epub, _fit, _lines, _record, _settle
from tests.test_audiobook_transcripts import _srt
from tests.test_audiobooks import _m4b
from tests.test_journey_render_book_play import _lines_of, _render
from tests.test_sources_scan import _drive, _empty, _look

TITLE = {"ja": "星屑の剣士になりたくて！", "zh": "星尘剑士物语"}


def _own(language, together=True):
    """The EPUB, its one M4B and an `.srt` of the book's sentences, paired by a real look. `together`: the
    three side by side under one name (the report's shape: the `.srt` is the book's own and the audio's); else the
    audio and its `.srt` in a folder of their own beside the EPUB (the audiobook's transcript). The subtitle says every
    sentence but the book's longest (`unsaid`). -> {rel, said, unsaid, m4b, srt, rec, item (the audiobook's)}"""
    store, _data_dir = _empty(language)
    src = _drive("driveA")
    title = TITLE[language]
    epub = _epub(os.path.join(src, "Books", f"{title}.epub"), title, language)
    folder = os.path.join(src, "Books") if together else os.path.join(src, "Books", title)
    m4b = _m4b(os.path.join(folder, f"{title}.m4b"), _fit(language), tags={"album": title})
    _settle(m4b)
    lines = _lines(language)
    unsaid = max(lines, key=lambda line: len(lineup.clean(line)))      # (a sentence the book has alone)
    said = [line for line in lines if line != unsaid]
    srt = _srt(os.path.join(folder, f"{title}.srt"), said)
    with store:
        _look(store, language, store.add_source(src), first=True)
        [item] = _audio_items(store)
        rec = _record(store, item["id"])
        parts = add_audio.book_items(store, epub)
        rel = store.item(parts[0])["rel_path"]
        assert parts[0] in library.paired_parts(store), "a part of the paired book"
    assert rec["book"]["epub"] == os.path.abspath(epub), "paired by the look"
    return {"rel": rel, "said": said, "unsaid": unsaid, "m4b": os.path.abspath(m4b), "srt": srt, "rec": rec,
            "item": item["id"]}


def _heard(book, language, verdict=lineup.MATCHED):
    """The spot-check's kept verdict for the subtitle Connect reads (`runner.own_subtitle`)."""
    ab = library.paired_audiobook(book["item"], book["rec"], book["rec"]["book"]["epub"])
    audio, srt = runner.own_subtitle(language, ab)
    lineup._keep_spot(lineup.spot_key(audio, srt), verdict, [1.0] * lineup.SAMPLES)


def _cue_of(srt, line):
    [(start, end)] = [(s, e) for s, e, t in lineup.srt_cues(srt) if t == line]
    return start, end


def _used_srt(book, language):
    ab = library.paired_audiobook(book["item"], book["rec"], book["rec"]["book"]["epub"])
    return runner.own_subtitle(language, ab)[1]


@pytest.mark.parametrize("together", [True, False])
@pytest.mark.parametrize("language", ["ja", "zh"])
def test_a_book_line_its_audiobooks_own_trusted_subtitle_says_plays_from_the_m4b_at_that_cue(tmp_path, language,
                                                                                             together):
    """The report's case: *Trust my subtitles' timing* on, nothing ever written for the pair's line-up (Connect builds
    the own one at each job) — a line the subtitle says plays from the M4B at its cue; a line it never says (the book's
    last sentence) gets no ▶."""
    book = _own(language, together)
    assert lineup.read(book["rec"]["book"]["key"]) == {}, "Connect never writes the own line-up down"
    said, unsaid = book["said"][4], book["unsaid"]
    out = _render(tmp_path, language, book, [said, unsaid], settings={"connect_trust_timing": True})
    got = _lines_of(out)
    srt = _used_srt(book, language)
    name = os.path.basename(book["m4b"])
    assert got[said] == (f"0/{name}",) + _cue_of(srt, said) + ("epub",)
    assert got[unsaid] == ("", None, None, "epub")
    assert out.head["dirs"] == [pathlib.Path(os.path.dirname(book["m4b"])).as_uri().rstrip("/")]


@pytest.mark.parametrize("language", ["ja", "zh"])
def test_a_subtitle_the_spot_check_heard_in_time_plays_without_your_trust(tmp_path, language):
    """Not trusted, but heard in time by the spot-check (its verdict kept): Connect cuts from it, so the ▶ plays."""
    book = _own(language)
    _heard(book, language)
    line = book["said"][2]
    got = _lines_of(_render(tmp_path, language, book, [line], settings={"connect_trust_timing": False}))
    assert got[line][1:3] == _cue_of(_used_srt(book, language), line)


@pytest.mark.parametrize("language", ["ja", "zh"])
def test_a_subtitle_never_checked_and_not_trusted_gives_no_play_as_connect_cuts_none(tmp_path, language):
    """Never heard and not trusted: Connect doesn't cut from it (it asks the speech model first), so no ▶ — the line as
    before, and no line memo kept for the pair."""
    book = _own(language)
    line = book["said"][2]
    got = _lines_of(_render(tmp_path, language, book, [line], settings={}))
    assert got[line][:3] == ("", None, None)


@pytest.mark.parametrize("language", ["ja", "zh"])
def test_a_subtitle_heard_out_of_time_is_never_played_even_trusted(tmp_path, language):
    """Review r2 S1's rule, the ▶ too: a kept *not in time* wins over the trust — never the wrong words."""
    book = _own(language)
    _heard(book, language, lineup.NOT_MATCHED)
    line = book["said"][2]
    got = _lines_of(_render(tmp_path, language, book, [line], settings={"connect_trust_timing": True}))
    assert got[line][:3] == ("", None, None)


def test_a_subtitle_running_past_the_audios_end_is_another_recordings_and_never_plays(tmp_path):
    """S1: the subtitle's last cue ends past the M4B's length and the slack (a longer cut's timing): no ▶ — also
    when it changed so after a render that played (neither the render's memo nor the process keeps the old check)."""
    book = _own("ja")
    srt = _used_srt(book, "ja")
    line = book["said"][2]
    settings = {"connect_trust_timing": True}
    assert _lines_of(_render(tmp_path, "ja", book, [line], settings=settings))[line][0], "in time: it plays"
    late = book["rec"]["seconds"] + runner.OWN_SLACK_S + 60
    with open(srt, "a", encoding="utf-8") as f:     # (Connect's own rule reads the same file: its last cue moved on)
        f.write("\n\n" + "\n".join(["999", f"{_clock(late)} --> {_clock(late + 2)}", book["unsaid"]]) + "\n")
    os.utime(srt, ns=(os.stat(srt).st_atime_ns, os.stat(srt).st_mtime_ns + 5_000_000_000))
    got = _lines_of(_render(tmp_path, "ja", book, [line], settings=settings))
    assert got[line][:3] == ("", None, None)


def _clock(seconds):
    whole = int(seconds)
    return f"{whole // 3600:02d}:{whole // 60 % 60:02d}:{whole % 60:02d},000"


def test_keep_them_together_gives_no_play_even_with_a_trusted_subtitle(tmp_path):
    """*Keep them together* (the store's mark `kept`): no sentence audio, as the learner said — no ▶ either."""
    book = _own("ja")
    with c.store("ja") as store:
        store.mark_audiobook_lineup(book["item"], book["rec"]["book"]["key"], "kept", by="you")
    line = book["said"][2]
    got = _lines_of(_render(tmp_path, "ja", book, [line], settings={"connect_trust_timing": True}))
    assert got[line][:3] == ("", None, None)


def test_a_warm_render_reads_no_cue_and_the_timing_check_is_kept_until_the_subtitle_changes(tmp_path):
    """The speed: the first render reads the subtitle (its timing check + the lines it places); the next reads none —
    the memo answers both — until the subtitle's file changes."""
    book = _own("ja")
    shown = [book["said"][2], book["said"][5]]
    settings = {"connect_trust_timing": True}
    runner._IN_TIME.clear()
    first = _lines_of(_render(tmp_path, "ja", book, shown, settings=settings))
    runner._IN_TIME.clear()                     # (a new Generate child: nothing kept in the process)
    with patch.object(lineup, "srt_cues", side_effect=AssertionError("a cue read on a warm render")):
        again = _lines_of(_render(tmp_path, "ja", book, shown, settings=settings))
    assert again == first and first[shown[0]][0]
    srt = _used_srt(book, "ja")
    os.utime(srt, ns=(os.stat(srt).st_atime_ns, os.stat(srt).st_mtime_ns + 5_000_000_000))
    reads = []
    real = lineup.srt_cues
    with patch.object(lineup, "srt_cues", side_effect=lambda p, *rows: reads.append(p) or real(p, *rows)):
        _render(tmp_path, "ja", book, shown, settings=settings)
    assert reads, "a changed subtitle is read again"


def test_the_setting_is_read_from_settings_json_when_the_caller_hands_none(tmp_path):
    """`play.book_lines` asked with no trust handed (another reader): settings.json's *Trust my subtitles' timing*."""
    from app.services import play
    book = _own("ja")
    line = book["said"][2]
    h.write_settings(target_language="ja", connect_trust_timing=True)
    got = play.book_lines("ja", {book["rel"]: [line]})
    assert got[(book["rel"], line)] == (book["m4b"],) + _cue_of(_used_srt(book, "ja"), line)
    h.write_settings(target_language="ja", connect_trust_timing=False)
    assert play.book_lines("ja", {book["rel"]: [line]}) == {}


@pytest.mark.parametrize("language", ["ja", "zh"])
def test_swap_on_such_a_book_line_finds_it_and_refuses_a_line_never_said(language):
    """⇄ / *Add now*: the same rule — the line the own subtitle says is the book's line (Connect's job cuts its card
    from it); one it never says is BOOK_UNSAID (was BOOK_UNLINED for every line: *not lined up*)."""
    book = _own(language)
    h.write_settings(target_language=language, connect_enabled=True, connect_trust_timing=True)
    steps = runner.Steps({})
    with c.store(language) as store:
        part = next(i for i in library.paired_parts(store) if store.item(i)["rel_path"] == book["rel"])
    assert audiobooks.transcript_use(book["rec"]) in (audiobooks.TIMING, None)
    said, unsaid = book["said"][4], book["unsaid"]
    assert swap.book_line(steps, language, part, said) == (part, said)
    assert swap.book_line(steps, language, part, unsaid) == swap.BOOK_UNSAID
    h.write_settings(target_language=language, connect_enabled=True, connect_trust_timing=False)
    assert swap.book_line(steps, language, part, said) == swap.BOOK_UNLINED


def test_its_own_subtitle_is_played_before_a_finished_sync_as_connect_cuts_from_it_first(tmp_path):
    """Connect's pick asks the own subtitle first (`Steps.line_up`), so a book with both — its own subtitle trusted
    and a finished sync of grade A at other times — plays the own subtitle's cue, the one its cards are cut from."""
    book = _own("ja")
    key = book["rec"]["book"]["key"]
    shifted = _srt(str(tmp_path / "sync" / "01.srt"), book["said"])
    with open(shifted, encoding="utf-8") as f:
        text = f.read()
    with open(shifted, "w", encoding="utf-8") as f:   # (the sync's own times: an hour later each)
        f.write(text.replace("00:00:", "01:00:"))
    lineup.write(key, {"status": lineup.DONE, "key": key, "grade": "A",
                       "files": [{"audio_file": book["m4b"], "subtitle_file": shifted, "status": "synced",
                                  "units": {}}]})
    line = book["said"][4]
    got = _lines_of(_render(tmp_path, "ja", book, [line], settings={"connect_trust_timing": True}))
    assert got[line][1:3] == _cue_of(_used_srt(book, "ja"), line) != _cue_of(shifted, line)
    got = _lines_of(_render(tmp_path / "b", "ja", book, [line], settings={}))
    assert got[line][1:3] == _cue_of(shifted, line), "not trusted, never heard: the finished sync, as Connect"
