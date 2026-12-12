"""The wait on Anki's writer (`app/connect/undo.py`): the gaps the P3.1 mutant pass found in the Connect window
(2026-10-11) that belong to the wait itself — the window is retired (lean 1), the wait is Connect's put-back's. A wait
on the wrong lock (an undo that waits while Connect merely runs), or one that hangs on a phantom update."""

from app import updater
from app.connect import undo


def test_the_writer_is_busy_only_while_ankis_write_lock_is_held(monkeypatch):
    # Connect running (its own lock) is not Anki being written to: only the anki-writer lock makes the undo wait
    from app import locks
    held = set()
    monkeypatch.setattr(locks, "in_use", lambda name, **k: name in held)
    monkeypatch.setattr(locks, "unopenable", lambda name: None)
    held.add("connect")
    assert undo.writer_busy() is False
    held.add("anki-writer")
    assert undo.writer_busy() is True


def test_update_waits_follows_the_updater_when_an_update_is_held(monkeypatch):
    """An update that is holding its children makes the window wait: True is returned, not a truthy stand-in.
    The same call flips back to False as soon as the updater lets go, so the answer is live, not cached."""
    monkeypatch.setattr(updater, "children_held", lambda: True)
    assert undo.update_waits() is True

    monkeypatch.setattr(updater, "children_held", lambda: False)
    assert undo.update_waits() is False


def test_update_waits_is_false_when_the_updater_cannot_be_asked(monkeypatch):
    """If asking the updater raises, the window must not hang on a phantom update: False, never an exception."""
    def broken():
        raise RuntimeError("the updater's hold flag is unreadable")

    monkeypatch.setattr(updater, "children_held", broken)
    assert undo.update_waits() is False

