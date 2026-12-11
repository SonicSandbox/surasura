"""The headless Edge's with-lock guard (tests/journey_page_edge.py, `lock_refusal`): in a development copy made by the
copy tools, an Edge starts only inside a with-lock.sh ticket, so a page self-check or a shot run by hand can't run
beside a timed booking and spoil its numbers (2026-12-11). Every other checkout — GitHub's runs, a contributor's —
starts Edge as before."""
import os
import subprocess
import sys

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import journey_page_edge as jpe  # noqa: E402


def _lane_copy(tmp_path):
    """A checkout the copy tools made: its .git holds the lane-copy mark."""
    (tmp_path / ".git").mkdir()
    (tmp_path / ".git" / jpe.LANE_COPY_MARK).write_text("", encoding="utf-8")
    return str(tmp_path)


def test_a_lane_copy_without_a_ticket_is_refused_with_a_one_line_hint(tmp_path):
    msg = jpe.lock_refusal({}, _lane_copy(tmp_path))
    assert msg and msg.startswith("REFUSED") and "with-lock.sh" in msg and "\n" not in msg


def test_a_lane_copy_inside_a_ticket_starts_edge(tmp_path):
    # with-lock.sh sets the ticket variable for every ticket's command (all-tests, mutants, timed)
    assert jpe.lock_refusal({jpe.TICKET_ENV: "all-tests · TOOLS-BROWSER · 4242"}, _lane_copy(tmp_path)) is None


def test_an_empty_ticket_variable_counts_as_no_ticket(tmp_path):
    assert jpe.lock_refusal({jpe.TICKET_ENV: ""}, _lane_copy(tmp_path))


def test_a_checkout_without_the_mark_is_never_refused(tmp_path):
    # GitHub's runner and a contributor's clone: no mark, whether a ticket is there or not (a .git without it too)
    assert jpe.lock_refusal({}, str(tmp_path)) is None
    (tmp_path / ".git").mkdir()
    assert jpe.lock_refusal({}, str(tmp_path)) is None
    assert jpe.lock_refusal({jpe.TICKET_ENV: "x"}, str(tmp_path)) is None


def test_edge_refuses_before_it_starts_anything(tmp_path, monkeypatch):
    # The refusal comes first: no Edge process and no throwaway profile, so nothing is left to clean up
    monkeypatch.setattr(jpe, "_ROOT", _lane_copy(tmp_path))
    monkeypatch.delenv(jpe.TICKET_ENV, raising=False)
    started = []
    monkeypatch.setattr(subprocess, "Popen", lambda *a, **k: started.append(a))
    monkeypatch.setattr(jpe.tempfile, "mkdtemp", lambda *a, **k: started.append("profile"))
    with pytest.raises(RuntimeError, match="^REFUSED: headless Edge outside a with-lock ticket"):
        jpe.Edge()
    assert started == []


def test_the_mark_is_the_one_the_app_reads():
    # the copy tools write one mark; app/path_utils.py reads the same name for its own lane-copy refusal
    sys.path.insert(0, os.path.dirname(HERE))
    from app import path_utils
    assert jpe.LANE_COPY_MARK == path_utils.LANE_COPY_MARK
