"""OPEN-RACE (3.0.19): the window's first list is built once, with its numbers.

What a wrong answer would cost a learner: at a 20,000-file open the numbers' first load (the plan read, the staleness
check, the engine) and the library reader's first look (the whole feed, then a full build) began together and took
turns at Python's lock; which ran first was a race, so the first view with numbers landed at 3.3, 4.2 or 5.7-6.7 s,
and the list was built twice (once without the numbers, once with them). The reader's first look now waits for the
numbers' first answer (`moves.Numbers.wait_first`) — at most `FIRST_NUMBERS_S`, and never past a learner's command.

Runs on a real `library_store` (a small migrated library; Japanese and Chinese show names from tests/Test Resources)
and a plan of real words (`test_window_numbers_gc`'s). The numbers' load is held at a gate the test opens, so the order
is the test's, never a timing.
"""
import sys
import threading
import time
import traceback

import pytest

from app.services import library_reader
from app.services import moves as M
from tests.test_library_store_support import LANGUAGES
from tests.test_window_numbers_gc import _wait, window_library  # noqa: F401  (the fixture)


@pytest.fixture
def gate(monkeypatch):
    """The numbers' load held until the test opens it (`gate.set()`); `gate.fail` makes the held load raise."""
    g = threading.Event()
    g.fail = False
    real = M.Numbers._load_plan

    def held(self):
        assert g.wait(30), "the test never opened the gate"
        if g.fail:
            raise RuntimeError("a read that failed before its answer")
        return real(self)
    monkeypatch.setattr(M.Numbers, "_load_plan", held)
    yield g
    g.set()


def _with_numbers(reader):
    return reader.view() is not None and (reader._numbers_version or 0) >= 1


def _first_view(reader, seconds, why=""):
    """The reader's first view within `seconds`, else a red that says where the time went (seen once, never explained:
    tests/FLAKES.md): the step the reader's thread stood in, the longest this test itself went without a turn (about
    all of it: the whole process stood still, not the reader), and whether the view came after all."""
    began = last = time.perf_counter()
    longest = 0.0

    def shown():
        nonlocal last, longest
        now = time.perf_counter()
        last, longest = now, max(longest, now - last)
        return reader.view() is not None
    if _wait(shown, seconds):
        return
    stood = longest
    thread = reader._thread
    frame = sys._current_frames().get(thread.ident) if thread is not None else None
    step = "".join(traceback.format_stack(frame)) if frame is not None else "  (its thread isn't running)\n"
    came = _wait(shown, 10)
    pytest.fail(f"{why or 'no first view'}: none within {seconds} s; "
                f"{f'it came at {time.perf_counter() - began:.1f} s' if came else 'nor in 10 s more'}. "
                f"This test's longest time without a turn: {stood:.2f} s. The reader stood in:\n{step}", pytrace=False)


@pytest.mark.parametrize("language", LANGUAGES)
def test_the_first_list_waits_for_the_numbers_first_answer_and_is_built_once_with_them(language, window_library,
                                                                                       gate):
    numbers, reader = window_library()
    numbers.load()                                          # (the window asks for it at its first frame, then starts
    reader.start()                                          # the reader: `shell._frame_flushed`)
    assert not _wait(lambda: reader.builds > 0, 0.6), "no list built without its numbers while they load"
    assert reader.view() is None and numbers.wait_first(0) is False
    gate.set()
    assert _wait(lambda: _with_numbers(reader), 30), numbers.why()
    assert numbers.why() is None and numbers.wait_first(0) is True
    assert reader.builds == 1, "one build, with the numbers — never one without them and then another"


@pytest.mark.parametrize("ask", ["urgent", "expect", "republish"])
@pytest.mark.parametrize("language", LANGUAGES)
def test_a_learners_command_ends_the_wait_at_once(language, ask, window_library, gate):
    numbers, reader = window_library()
    numbers.load()
    reader.start()
    assert not _wait(lambda: reader.builds > 0, 0.3)
    {"urgent": reader.urgent, "expect": lambda: reader.expect({}),
     "republish": reader.republish}[ask]()                  # (a drop, a Move to Finished, the settle's ask)
    _first_view(reader, 3, "the learner's command is never held back for the numbers")
    assert numbers.wait_first(0) is False, "(the numbers still on their way)"


@pytest.mark.parametrize("language", LANGUAGES)
def test_past_its_limit_the_list_is_built_without_them_and_again_once_they_land(language, window_library, gate,
                                                                                 monkeypatch):
    monkeypatch.setattr(library_reader, "FIRST_NUMBERS_S", 0.3)
    numbers, reader = window_library()
    numbers.load()
    reader.start()
    _first_view(reader, 5, "a slow load never keeps the list away past the limit")
    assert not _with_numbers(reader)
    gate.set()
    assert _wait(lambda: _with_numbers(reader), 30), numbers.why()


@pytest.mark.parametrize("language", LANGUAGES)
def test_a_load_that_raises_before_its_answer_still_ends_the_wait(language, window_library, gate):
    numbers, reader = window_library()
    gate.fail = True
    numbers.load()
    reader.start()
    gate.set()
    assert _wait(lambda: numbers.wait_first(0), 5)
    _first_view(reader, 2, "built at once, not at the wait's 5 s limit")


@pytest.mark.parametrize("language", LANGUAGES)
def test_the_first_answer_tells_its_listeners_once(language, window_library, gate):
    """The answer marks itself answered before it tells the window (`_set`), so the load's own end adds no second
    change: one first answer, one change for the window and the reader to act on — a second one would ask the window
    for another round of work at every open."""
    numbers, reader = window_library()
    told = []
    real = numbers._on_change
    numbers._on_change = lambda: (told.append(numbers.wait_first(0)), real())
    numbers.load()
    done = threading.Event()
    numbers.worker.put(done.set)                            # (after the load: the worker runs its jobs in turn)
    gate.set()
    assert done.wait(30), numbers.why()
    assert numbers.why() is None
    assert told == [True], "one change, told once the answer is in"


@pytest.mark.parametrize("language", LANGUAGES)
def test_with_no_load_asked_nothing_waits(language, window_library, gate):
    numbers, reader = window_library()                      # (a provider nobody asked: a test's, the command line's)
    assert numbers.wait_first(0) is True
    reader.start()
    _first_view(reader, 3)


@pytest.mark.parametrize("language", LANGUAGES)
def test_a_late_first_view_says_the_step_the_reader_stood_in(language, window_library, gate, monkeypatch):
    """The read of the library held at a gate: the red names that read, and that the view came once it was let go."""
    from app import library_store
    reading, go = threading.Event(), threading.Event()
    real = library_store.Store.read_feed

    def held(self, *args):
        reading.set()
        assert go.wait(30), "the test never let the read go"
        return real(self, *args)
    monkeypatch.setattr(library_store.Store, "read_feed", held)
    real_stack = traceback.format_stack
    monkeypatch.setattr(traceback, "format_stack", lambda frame: (real_stack(frame), go.set())[0])  # (read, then let go)
    _numbers, reader = window_library()
    reader.start()
    try:
        assert reading.wait(30)
        with pytest.raises(pytest.fail.Exception) as red:
            _first_view(reader, 0.1, "the list")
    finally:
        go.set()
    said = str(red.value)
    assert "in held" in said and "in _look" in said, said
    assert "it came at" in said and "longest time without a turn" in said, said
