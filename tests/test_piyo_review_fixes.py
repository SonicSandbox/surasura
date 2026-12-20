"""Fixes from the Haiku lens review of the Piyo-Fluent branch (2026-12-13): screens that named the past mistake before
the item, the vocabulary menu line's call, a target date without leading zeros, the precompact backup with one
language not set up, a transcript with a bad byte, a round's minutes when it was saved again a day later, and a
handler's KeyError.

**Why it matters:** each one either handed over an answer, broke a menu choice, hid the learner's pace, skipped a
backup or let the leak guard go quiet.
"""
import os
from datetime import datetime, timedelta

from app import piyo_hooks as hooks
from app import piyo_screens, practice_insights, practice_rounds as pr
from tests.test_mcp_server import _set_up


def test_review_and_mix_screens_never_name_the_mistake_before_the_item():
    review = piyo_screens.REVIEW["item"].split("{exercise}")[0]
    mix = piyo_screens.MIX["item"].split("{exercise}")[0]
    for head in (review, mix):
        assert "error_pattern" not in head and "grammar_rule" not in head and "pattern" not in head


def test_every_menu_call_is_one_call_and_vocabulary_rotates_by_day():
    calls = set()
    for day in range(3):
        rows = piyo_screens.menu({"reviews_due": 2}, {}, datetime(2026, 12, 13) + timedelta(days=day))
        for row in rows:
            assert row["call"].count("surasura_practice_start(") == 1 and "|" not in row["call"]
            assert row["call"].endswith(")")
        calls.add({r["key"]: r["call"] for r in rows}["vocabulary"])
    assert calls == {f'surasura_practice_start(kind="{k}")' for k in ("recognize", "cloze", "produce")}


def test_a_target_date_without_leading_zeros_is_kept_as_iso_and_paces():
    _set_up("ja")
    year = datetime.now().year + 1                      # a day ahead, written without its leading zeros
    pr.set_profile("ja", level="N3", target_level="N2", target_date=f"{year}-3-1", daily_minutes=30)
    assert pr.profile("ja")["target_date"] == f"{year}-03-01"
    got = practice_insights.pace("ja")
    assert got and "weeks_left" in got


def test_precompact_backs_up_the_next_language_when_one_has_no_backups_folder(monkeypatch, tmp_path):
    _set_up("ja")
    pr.save("ja", pr.new_id(), start={"round": {"kind": "chat"}, "words": []})
    empty = tmp_path / "zh-practice"
    empty.mkdir()
    folders = [("zh", str(empty))] + list(hooks.practice_folders())
    monkeypatch.setattr(hooks, "practice_folders", lambda: folders)
    text, code = hooks.handle("pre-compact", {"cwd": pr.folder("ja")})
    assert code == 0 and "backed up" in text
    assert any(n.startswith("precompact-") for n in os.listdir(os.path.join(pr.folder("ja"), "backups")))


def test_a_bad_byte_in_the_transcript_does_not_silence_the_leak_guard(tmp_path):
    from tests.test_piyo_hooks import BRIEF, _transcript
    path = _transcript(tmp_path, ("start", BRIEF))
    with open(path, "ab") as f:
        f.write(b'{"type": "user", "message": {"content": "\xff\xfe broken"}}\n')
    assert hooks.open_answers(path) == ["冒険", "議事録"]


def test_a_round_saved_again_the_next_day_counts_only_that_days_work():
    start = datetime(2026, 12, 1, 10, 0)
    data = {"started": start.isoformat(), "saved": (start + timedelta(hours=23)).isoformat(),
            "lines": [{"text": "…", "at": (start + timedelta(minutes=12)).isoformat()}],
            "results": [{"word": "x", "ok": True, "at": (start + timedelta(hours=23)).isoformat()}]}
    assert pr.minutes_of(data) == 12
    assert pr.minutes_of({"started": start.isoformat(), "saved": (start + timedelta(hours=23)).isoformat()}) == 1


def test_a_keyerror_inside_a_handler_is_logged_not_taken_for_an_unknown_event(monkeypatch, caplog):
    def boom(_payload):
        raise KeyError("days_in_a_row")
    monkeypatch.setitem(hooks.HANDLERS, "session-start", boom)
    assert hooks.handle("session-start", {}) == ("", 0)
    assert "session-start failed" in caplog.text
