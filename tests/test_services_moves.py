"""The window's writer and the numbers at the drop (W3.1a row F): `app/services/moves.py`.

What a wrong answer would cost a learner:
  * a drag lost — the row back where it was after a busy store, a crash or a quit (charter G1: a move can't be lost);
  * a drag landing out of order, or somewhere the learner never put it (a busy store's queue reordered, a crash's moves
    replayed over a change made since);
  * Undo erasing later work (E21), or an Undo that says it worked and wrote nothing;
  * a drag accepted on a store that can't be written (E4), then silently thrown away;
  * the window freezing while a sync holds the store, or the numbers on a row lagging the drop (RP-6: 50 ms).

The write paths run on a real `library_store` (a small migrated library under the test's own root, Japanese and Chinese
show names from tests/Test Resources); another handle holding the store's write lock — a thread of this process
(another window's save) or a child process (another program's) — makes it busy, with the lock's 5 s wait cut to 0.2 s.
The branches a real store reaches only by accident (read-only in the middle of a write, a raw database error, an undo
from another epoch) run on a stand-in store recording each call. The numbers run on the window's 20,000-file seed with
a plan file shaped like a Generate's.
"""
import gzip
import io
import json
import os
import random
import subprocess
import sys
import threading
import time

import pytest

from app import library_store as ls
from app import plan_engine
from app.qt.strings import MOVE_WORDS as WORDS
from app.services import moves as M
from tests import services_helpers as h
from tests.fixtures import window_seed
from tests.test_library_store_support import migrated, names, roots, subprocess_env


# --- helpers ------------------------------------------------------------------------------------------------------ #
@pytest.fixture
def short_lock_wait(monkeypatch):
    """The store's write lock waited 0.2 s instead of 5 s: a busy store answers StoreBusy quickly (the same path)."""
    real = ls._WriteLock.acquire

    def acquire(self, timeout=ls.LOCK_TIMEOUT):
        return real(self, min(timeout, 0.2))
    monkeypatch.setattr(ls._WriteLock, "acquire", acquire)


class Heard:
    """Every callback the writer makes, in order."""

    def __init__(self):
        self.lock = threading.Lock()
        self.saved, self.saving, self.notes, self.undone = [], [], [], []
        self.rereads = 0
        self.events = []

    def _add(self, kind, value):
        with self.lock:
            self.events.append((kind, value))

    def kw(self):
        def saved(change, label):
            self.saved.append((change, label))
            self._add("saved", label)

        def saving(on):
            self.saving.append(on)
            self._add("saving", on)

        def note(text):
            self.notes.append(text)
            self._add("note", text)

        def reread():
            self.rereads += 1
            self._add("reread", None)

        def undone(change, label):
            self.undone.append((change, label))
            self._add("undone", label)
        return dict(on_saved=saved, on_saving=saving, on_note=note, on_reread=reread, on_undone=undone)


class Library:
    """A migrated library (NOW, Soon, 6+ Months: three shows of four episodes and a loose file each) and a handle on the
    test's thread — the outside writer (another program, a hato drop)."""

    def __init__(self, language):
        self.language = language
        self.store = migrated(language)
        self.data_dir, self.user_files_dir = roots(language)
        self.db = self.store.db_path

    def opener(self):
        return ls.StoreOpener(self.language, self.data_dir, self.user_files_dir, role="window")

    def current(self):
        return self.store.ids("now") + self.store.ids("soon")

    def ids(self, tier):
        return self.store.ids(tier)

    def close(self):
        self.store.close()


@pytest.fixture(params=["ja", "zh"])
def lib(request):
    library = Library(request.param)
    yield library
    library.close()


@pytest.fixture
def make_writer(lib):
    made = []

    def make(heard=None, **kw):
        heard = heard or Heard()
        kw.setdefault("retry", 0.05)
        kw.setdefault("words", WORDS)
        w = M.Writer(lib.opener(), lib.language, journal_file=M.journal_path(lib.language), **heard.kw(), **kw)
        w.start()
        made.append(w)
        return w, heard
    yield make
    for w in made:
        if not w._abandoned:                            # a crashed writer is gone: nothing to finish
            w.finish(time.monotonic() + 5)


class LockHolder:
    """Another window's save in this process: a thread holding the store's write lock until `release()`."""

    def __init__(self, db):
        self.lock = ls._write_lock_for(db)
        self._go, self._held = threading.Event(), threading.Event()
        self.thread = threading.Thread(target=self._run, daemon=True)
        self.thread.start()
        assert self._held.wait(5)

    def _run(self):
        self.lock.acquire(5)
        self._held.set()
        self._go.wait(30)
        self.lock.release()

    def release(self):
        self._go.set()
        self.thread.join(5)


_PROGRAM = r"""
import sys
from app import library_store as ls
lock = ls._FileLock(sys.argv[1] + ".wlock", byte_range=True)
assert lock.try_acquire()
print("held", flush=True)
sys.stdin.read()
lock.close()
"""


class ProgramHolder:
    """Another program (a child Python) holding the store's OS write lock until `release()`."""

    def __init__(self, db):
        self.proc = subprocess.Popen([sys.executable, "-c", _PROGRAM, db], cwd=h.PROJECT_ROOT, env=subprocess_env(),
                                     stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        line = self.proc.stdout.readline().strip()
        assert line == "held", self.proc.stderr.read()

    def release(self):
        if self.proc.poll() is None:
            self.proc.stdin.close()
            self.proc.wait(timeout=10)


def journal(language):
    return read_journal(M.journal_path(language))


def open_journal(path):
    """How a test opens the journal to read it: on Windows with FILE_SHARE_DELETE, so the writer may replace or remove
    the file while a test reads it — a test's look is never the reason the writer's write is refused (the writer gives
    a refused write up after ~0.1 s: `test_S2_a_tests_look_at_the_journal_never_refuses_the_writers_own_write`)."""
    if os.name != "nt":
        return open(path, encoding="utf-8")
    import ctypes
    import msvcrt
    from ctypes import wintypes
    create = ctypes.WinDLL("kernel32", use_last_error=True).CreateFileW
    create.argtypes = (wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, wintypes.LPVOID, wintypes.DWORD,
                       wintypes.DWORD, wintypes.HANDLE)
    create.restype = wintypes.HANDLE
    # GENERIC_READ; share read | write | delete; OPEN_EXISTING; FILE_ATTRIBUTE_NORMAL
    status = ctypes.WinDLL("ntdll").RtlGetLastNtStatus
    status.restype = ctypes.c_ulong
    handle = create(os.fspath(path), 0x80000000, 0x7, None, 3, 0x80, None)
    if handle in (None, wintypes.HANDLE(-1).value):
        pending = status() == 0xC0000056                # STATUS_DELETE_PENDING (read first: this call's own answer)
        code = ctypes.get_last_error()
        if code in (2, 3) or pending:                   # not found (the file, its folder) — or removed already and
            # only still listed while another program (a virus scanner) holds it a moment: gone, as the writer left
            # it (Kura-JR, a --stress-changed red 2026-11-19: such a hold outlasted `read_journal`'s 0.5 s)
            raise FileNotFoundError(2, "the journal is not there", path)
        raise PermissionError(13, f"the journal can't be opened (Windows error {code})", path)   # (delete pending)
    return io.open(msvcrt.open_osfhandle(handle, os.O_RDONLY), encoding="utf-8")


def read_journal(path):
    for _ in range(50):
        try:
            with open_journal(path) as f:
                return json.load(f)
        except FileNotFoundError:                       # (none, or removed between a look and the read)
            return None
        except PermissionError:                         # Windows: the writer's replace holds it this instant
            time.sleep(0.01)
    raise AssertionError(f"the journal stayed locked: {path}")


def left_beside(journal_file):
    """The journal's files still beside it (itself, its note, a .tmp) — not one that is only still listed because
    another program holds it a moment after its removal (`open_journal`: delete pending, as good as gone)."""
    folder, name = os.path.split(journal_file)
    stem = os.path.splitext(name)[0]
    out = []
    for n in os.listdir(folder):
        if n.startswith(stem):
            try:
                open_journal(os.path.join(folder, n)).close()
                out.append(n)
            except FileNotFoundError:
                pass
            except PermissionError:
                out.append(n)
    return out


def journalled(language):
    data = journal(language)
    return [] if data is None else [(e["op"], e["ids"]) for e in data["pending"]]


# --- saved, Undo -------------------------------------------------------------------------------------------------- #
def test_a_drop_saves_in_the_store_and_its_change_goes_on_the_undo_stack(lib, make_writer):
    w, heard = make_writer()
    goal = lib.ids("goal")
    target = goal[5]
    w.move([target], "goal", before_id=goal[0], label="moved up")
    assert h.until(lambda: heard.saved)
    assert lib.ids("goal")[0] == target
    change, label = heard.saved[0]
    assert isinstance(change, ls.Change) and label == "moved up"
    assert w.can_undo() and heard.notes == [] and heard.rereads == 0
    assert journal(lib.language) is None                # a move that lands at once is never journalled


def test_undo_takes_the_newest_change_back_and_says_so(lib, make_writer):
    w, heard = make_writer()
    before = lib.ids("goal")
    w.move([before[7]], "goal", before_id=before[1], label="m")
    w.undo(label="u")                                   # queued behind the move: it undoes the move once it lands
    assert h.until(lambda: heard.undone)
    assert lib.ids("goal") == before
    assert heard.undone[0][1] == "u" and heard.undone[0][0] is heard.saved[0][0]
    assert not w.can_undo()


def test_a_toasts_undo_takes_back_its_own_change_not_the_newest(lib, make_writer):
    w, heard = make_writer()
    goal = lib.ids("goal")
    w.move([goal[4]], "goal", before_id=goal[0])
    w.move([goal[9]], "goal", after_id=goal[11])
    assert h.until(lambda: len(heard.saved) == 2)
    first = heard.saved[0][0]
    w.undo(first)
    assert h.until(lambda: heard.undone)
    order = lib.ids("goal")
    assert order.index(goal[4]) == 4                    # back in its place
    assert order[-1] == goal[9] or order.index(goal[9]) > order.index(goal[11])   # the later move stays
    assert w.can_undo() and len(w._undo) == 1 and w._undo[0] is heard.saved[1][0]


def test_undo_reaches_forty_changes_back_and_lets_the_oldest_go(lib, make_writer):
    w, heard = make_writer()
    goal = lib.ids("goal")
    a, b = goal[3], goal[6]
    for n in range(45):                                 # alternate two items to the top: every move is a change
        w.move([a if n % 2 == 0 else b], "goal", before_id=lib.ids("goal")[0] if n == 0 else None)
    assert h.until(lambda: len(heard.saved) == 45, seconds=60)
    assert len(w._undo) == M.UNDO_DEPTH == 40
    kept = list(w._undo)
    assert kept == [c for c, _l in heard.saved[5:]]     # the newest forty, oldest first; the first five let go


def test_set_watched_and_finished_save_and_undo(lib, make_writer):
    w, heard = make_writer()
    now = lib.ids("now")
    w.set_watched([now[0], now[1]], True)
    w.set_tier([now[2]], "graduated", label="finished")
    assert h.until(lambda: len(heard.saved) == 2)
    assert lib.store.item(now[0])["watched"] == 1
    assert lib.store.place_of(now[2])[0] == "graduated"
    w.undo()                                            # Finished undone first (the newest)
    w.undo()                                            # then the watched marks
    assert h.until(lambda: len(heard.undone) == 2)
    assert lib.store.place_of(now[2])[0] in ("now", "soon")
    assert lib.store.item(now[0])["watched"] == 0 and lib.store.item(now[1])["watched"] == 0


def test_newest_is_what_ctrl_z_takes_behind_writes_that_never_touch_the_undo_stack(lib, make_writer):
    """3.0.1 item 12: Ctrl+Z on a saved Done waited behind other saves, its stone painted only with nothing queued.
    `newest` is what Ctrl+Z's undo takes as the queue reaches it: the saved Done behind background writes that never
    touch the Undo stack (forgotten covers, Settings' lines); unknown (None) once a write that may (another mark, an
    Undo) waits before it. The undo named with it takes that Done back, whatever lands first."""
    w, heard = make_writer()
    now = lib.ids("now")
    w.set_watched([now[0]], True)
    assert h.until(lambda: heard.saved)
    done = heard.saved[0][0]
    assert w.newest() is done
    w.hold()                                            # (a drag: nothing lands until it lets go)
    w.forget_covers()
    w.set_options(keep_watched=False)
    assert w.pending() == 2 and w.newest() is done
    w.undo(w.newest())
    assert w.newest() is None, "an Undo queued may take one off the stack"
    w.release()
    assert h.until(lambda: heard.undone)
    assert heard.undone[0][0] is done and lib.store.item(now[0])["watched"] == 0
    w.hold()
    w.set_watched([now[1]], True)
    assert w.newest() is None, "a mark queued goes on the stack: not known before it lands"
    w.release()
    assert h.until(lambda: len(heard.saved) == 2) and h.until(lambda: not w.pending())
    assert w.newest() is heard.saved[1][0]


def test_newest_never_names_the_change_before_one_that_is_landing(lib, make_writer):
    """Review ITEM12 #3: a change goes on the Undo stack before its command leaves the queue — asked in the moment
    between (`_landed`), `newest` says "not known" or names the new change, never the one saved before it (Ctrl+Z
    would undo that one, and leave the new one)."""
    w, heard = make_writer()
    now = lib.ids("now")
    w.set_watched([now[0]], True)
    assert h.until(lambda: heard.saved)
    first = heard.saved[0][0]
    seen, real = [], w._landed

    def landed(cmd):
        out = real(cmd)
        seen.append(w.newest())                         # (the command has left the queue: its change is known)
        return out
    w._landed = landed
    w.set_watched([now[1]], True)
    assert h.until(lambda: len(heard.saved) == 2)
    assert seen and all(c is not first for c in seen)
    assert w.newest() is heard.saved[1][0]


def test_newest_behind_a_download_registered_is_the_saved_change_and_unknown_while_a_copy_runs(lib, make_writer):
    """A download's registration queued before Ctrl+Z never goes on the Undo stack (`_register`): what Ctrl+Z takes is
    the saved change behind it. While the copier still works (an Explorer drop's copy, a registration's records) what
    it hands the queue isn't known: None."""
    lib.store.set_library_options(arrivals_on=True)
    w, heard = make_writer()
    now = lib.ids("now")
    w.set_watched([now[0]], True)
    assert h.until(lambda: heard.saved)
    done = heard.saved[0][0]
    words = names(lib.language)
    w.hold()
    told = []
    w.register([_download(lib, words[40], words[41], "ccccccccccc")], _keyed(_yt(words[41])), rules={},
               done=lambda *n: told.append(n))
    assert h.until(lambda: w.pending() and not w._copying)
    assert w.newest() is done
    with w._cond:
        w._copying += 1                                 # (a copy under way: its command not queued yet)
    try:
        assert w.newest() is None
    finally:
        with w._cond:
            w._copying -= 1
    w.release()
    assert h.until(lambda: told) and w.newest() is done


def test_undo_with_nothing_saved_does_nothing(lib, make_writer):
    w, heard = make_writer()
    w.undo()
    w.move([lib.ids("goal")[2]], "goal")                # the queue goes on behind it
    assert h.until(lambda: heard.saved)
    assert heard.undone == [] and heard.notes == []


# --- None, ValueError --------------------------------------------------------------------------------------------- #
def test_a_move_to_where_it_already_is_writes_nothing_and_rereads(lib, make_writer):
    w, heard = make_writer()
    goal = lib.ids("goal")
    w.move([goal[0]], "goal")                           # already the top
    assert h.until(lambda: heard.rereads == 1)
    assert heard.saved == [] and not w.can_undo() and lib.ids("goal") == goal


def test_an_anchor_gone_meanwhile_places_beside_the_nearest_neighbour_the_window_named(lib, make_writer):
    w, heard = make_writer()
    goal = lib.ids("goal")
    w.hold()                                            # the drop is queued; meanwhile another program moves the anchor
    w.move([goal[10]], "goal", before_id=goal[3], near=[(goal[3], "before"), (goal[4], "before"), (goal[2], "after")])
    lib.store.move([goal[3], goal[4]], "now")           # the anchor and its first neighbour leave Goal
    w.release()
    assert h.until(lambda: heard.saved)
    order = lib.ids("goal")
    assert order.index(goal[10]) == order.index(goal[2]) + 1      # after the nearest one still there
    assert heard.notes == [WORDS["nearest"]] and heard.rereads >= 1
    assert w.can_undo()


@pytest.mark.parametrize("fallback", ["nearest", "top"])
def test_an_exact_move_whose_anchor_went_meanwhile_is_exact_where_it_falls_back_too(lib, make_writer, fallback):
    """(Kura-EO 3.0.16, mutants) An exact move (Current's ⋯ *Up next*, a step across the Soon line: `exact`) whose
    anchor left Current while it was queued lands at the window's next neighbour — or, none left, the top — exactly
    there too, never in its show's episode order: episode 9 before its show's 8, where it was put."""
    from tests.test_library_store_episode_order import _episode
    show = names(lib.language)[178]
    ep8, ep9 = (_episode(lib.store, lib.language, show, n) for n in (8, 9))
    lib.store.place([ep8], "top")
    now = lib.ids("now")
    anchor = now[3]
    near = [(anchor, "before")] + ([(ep8, "before")] if fallback == "nearest" else [])
    w, heard = make_writer()
    w.hold()
    w.move([ep9], "now", before_id=anchor, near=near, exact=True)
    lib.store.move([anchor], "goal")                    # meanwhile the anchor leaves Current
    w.release()
    assert h.until(lambda: heard.saved)
    assert lib.ids("now")[:2] == [ep9, ep8], "exactly before 8 (the neighbour) / at the top: never after its show"
    assert heard.notes == [WORDS[fallback]]


def test_an_anchor_gone_with_no_neighbour_left_goes_to_the_top_of_the_tier(lib, make_writer):
    w, heard = make_writer()
    goal = lib.ids("goal")
    w.hold()
    w.move([goal[10]], "goal", after_id=goal[3], near=[(goal[3], "after"), (goal[10], "before")])
    lib.store.move([goal[3]], "now")
    w.release()
    assert h.until(lambda: heard.saved)
    assert lib.ids("goal")[0] == goal[10]
    assert heard.notes == [WORDS["top"]]


# --- E4: read-only ------------------------------------------------------------------------------------------------ #
def test_E4_a_read_only_store_refuses_the_drag_before_it_is_painted_and_says_why(lib, make_writer):
    w, heard = make_writer()
    assert w.can_write() and w.reason() is None
    lib.close()
    ls.mark_damaged(lib.db, "test: a damaged store")
    assert h.until(lambda: not w.can_write(), seconds=M.MODE_RECHECK_S * 3)   # the thread asks the mode again
    assert w.reason() == "damaged"
    assert w.move([1], "goal") is None and w.pending() == 0
    assert w.set_watched([1]) is None and w.nudge([1], "up") is None


def test_E4_a_command_that_meets_read_only_anyway_says_the_reason_and_writes_nothing(lib, make_writer):
    w, heard = make_writer()
    goal = lib.ids("goal")
    w.hold()
    assert w.move([goal[5]], "goal") is not None        # accepted while the store could be written
    ls.mark_damaged(lib.db, "test: damaged mid-drag")
    w.release()
    assert h.until(lambda: heard.notes)
    assert heard.notes == [WORDS["read_only"].format(reason="damaged")]
    assert heard.saved == [] and heard.rereads == 1 and w.pending() == 0
    os.remove(ls.damaged_marker(lib.db))
    assert lib.ids("goal") == goal


# --- E5: busy ----------------------------------------------------------------------------------------------------- #
def test_E5_a_busy_store_queues_the_moves_journals_them_and_lands_them_in_order_when_freed(lib, make_writer,
                                                                                         short_lock_wait):
    w, heard = make_writer()
    goal = lib.ids("goal")
    holder = LockHolder(lib.db)
    try:
        w.move([goal[8]], "goal", before_id=goal[0], label="first")
        w.move([goal[9]], "goal", before_id=goal[8], label="second")
        w.set_watched([goal[1]], True, label="third")
        assert h.until(lambda: heard.saving == [True])                    # saving… after 300 ms
        assert h.until(lambda: len(journalled(lib.language)) == 3)
        assert journalled(lib.language) == [("move", [goal[8]]), ("move", [goal[9]]), ("set_watched", [goal[1]])]
        time.sleep(0.3)
        assert lib.ids("goal") == goal and heard.saved == []              # nothing written, nothing dropped
        assert w.pending() == 3 and w.attempts >= 2                       # asked again and again
    finally:
        holder.release()
    assert h.until(lambda: len(heard.saved) == 3)
    assert [label for _c, label in heard.saved] == ["first", "second", "third"]
    assert lib.ids("goal")[:2] == [goal[9], goal[8]]
    assert lib.store.item(goal[1])["watched"] == 1
    assert heard.saving == [True, False]
    assert journal(lib.language) is None                                   # emptied entry by entry, then gone


def test_E5_another_programs_save_holding_the_store_queues_the_move_until_it_lets_go(lib, make_writer, short_lock_wait):
    w, heard = make_writer()
    goal = lib.ids("goal")
    holder = ProgramHolder(lib.db)
    try:
        w.move([goal[6]], "goal", before_id=goal[0])
        assert h.until(lambda: journalled(lib.language) == [("move", [goal[6]])])
        assert lib.ids("goal") == goal
    finally:
        holder.release()
    assert h.until(lambda: heard.saved)
    assert lib.ids("goal")[0] == goal[6] and journal(lib.language) is None


def test_E5_a_move_given_while_stuck_joins_the_journal_at_once(lib, make_writer, short_lock_wait):
    w, heard = make_writer()
    goal = lib.ids("goal")
    holder = LockHolder(lib.db)
    try:
        w.move([goal[8]], "goal")
        assert h.until(lambda: len(journalled(lib.language)) == 1)
        w.move([goal[9]], "goal")
        assert h.until(lambda: len(journalled(lib.language)) == 2)
    finally:
        holder.release()
    assert h.until(lambda: len(heard.saved) == 2)
    assert journal(lib.language) is None


def test_E5_a_crash_with_the_queue_full_is_replayed_by_id_at_the_next_start_and_changed_items_are_listed_once(
        lib, make_writer, short_lock_wait):
    w, heard = make_writer()
    goal = lib.ids("goal")
    x, y, z = goal[8], goal[9], goal[10]
    holder = LockHolder(lib.db)
    w.move([x], "goal", before_id=goal[0])
    w.move([y], "goal", before_id=x)
    w.move([z], "goal", before_id=goal[0])
    w.move([x], "goal", after_id=goal[11])             # the same item moved again: the learner's own, never "changed"
    assert h.until(lambda: len(journalled(lib.language)) == 4)
    w._abandon()                                        # the crash
    holder.release()
    lib.store.move([z], "now")                          # meanwhile another program moves z
    assert lib.ids("goal") != [] and journal(lib.language) is not None

    w2, heard2 = make_writer()
    assert w2.replay()
    assert h.until(lambda: heard2.notes)
    assert heard2.notes == [WORDS["crash_one"]]
    order = lib.ids("goal")
    assert order[0] == y and order.index(x) == order.index(goal[11]) + 1
    assert lib.store.place_of(z)[0] in ("now", "soon")  # where the other program put it
    assert heard2.saved == [] and heard2.rereads >= 1   # replayed moves aren't this session's Undo
    assert journal(lib.language) is None


def test_E5_replay_with_no_journal_does_nothing_and_a_damaged_journal_is_set_aside(lib, make_writer):
    w, heard = make_writer()
    assert w.replay()
    w.move([lib.ids("goal")[3]], "goal")
    assert h.until(lambda: heard.saved)
    path = M.journal_path(lib.language)
    with open(path, "w", encoding="utf-8") as f:
        f.write("{not json")
    w2, heard2 = make_writer()
    assert w2.replay()
    assert h.until(lambda: os.path.exists(path + ".bad"))
    assert not os.path.exists(path) and heard2.notes == []


def test_E5_replay_waits_while_the_store_cant_be_written(lib, make_writer, short_lock_wait):
    w, heard = make_writer()
    goal = lib.ids("goal")
    holder = LockHolder(lib.db)
    w.move([goal[7]], "goal")
    assert h.until(lambda: journalled(lib.language))
    w._abandon()
    holder.release()
    ls.mark_damaged(lib.db, "test")
    w2, heard2 = make_writer()
    assert not w2.replay()                              # asked again once it can be written
    assert journalled(lib.language) == [("move", [goal[7]])]
    os.remove(ls.damaged_marker(lib.db))
    assert w2.replay()
    assert h.until(lambda: journal(lib.language) is None)
    assert lib.ids("goal")[0] == goal[7] and heard2.notes == []


def test_E5_a_replay_whose_mode_check_raises_waits_and_keeps_the_journal(lib, make_writer, short_lock_wait):
    # M4.1 D: a store that can't be written is asked its mode again at the replay; a check that raises there (a probe
    # that failed) is no answer — the replay waits (the window's `_replay_owed` stays set: it is `not replay()`), the
    # crash's moves stay in the journal, and the next replay, once the store answers and can be written, lands them.
    w, heard = make_writer()
    goal = lib.ids("goal")
    holder = LockHolder(lib.db)
    w.move([goal[7]], "goal")
    assert h.until(lambda: journalled(lib.language))
    w._abandon()
    holder.release()
    ls.mark_damaged(lib.db, "test")
    w2, heard2 = make_writer()
    real, asked = w2.opener.check, []

    def check():
        asked.append(threading.current_thread())
        raise OSError("the probe failed")
    w2.opener.check = check
    assert not w2.replay()
    assert threading.current_thread() in asked          # the replay asked, and its error was no answer
    assert journalled(lib.language) == [("move", [goal[7]])]
    assert lib.ids("goal") == goal and heard2.notes == []
    w2.opener.check = real
    os.remove(ls.damaged_marker(lib.db))
    assert w2.replay()
    assert h.until(lambda: journal(lib.language) is None)
    assert lib.ids("goal")[0] == goal[7] and heard2.notes == []


# --- E6: a drag holds the writer ----------------------------------------------------------------------------------- #
def test_E6_a_move_given_during_a_drag_waits_and_lands_after_release(lib, make_writer):
    # A held move's wait never reads *saving…*: that word counts from the save's own first try, never from the drag's
    # start. Held longer than `saving_after`; then the first save takes a moment and meets a busy store once, so a
    # count begun at the drag would be over in it. A save that really takes that long may say it (a loaded machine:
    # tests/FLAKES.md), so what is asked is how old the save was when it was said, never that nothing was.
    w, heard = make_writer(saving_after=1.0)
    tried, said = {}, []                            # a command's first try, and its age each time *saving…* was due
    attempt, stuck, apply = w._attempt, w._stuck, w._apply

    def first_try(cmd):
        tried.setdefault(cmd["seq"], time.monotonic())
        attempt(cmd)

    def due(cmd):
        said.append(time.monotonic() - tried.get(cmd["seq"], time.monotonic()))
        stuck(cmd)

    def slow_and_busy_once(store, cmd):
        if w.attempts == 1:
            time.sleep(0.3)
            raise ls.StoreBusy("the library is busy")
        apply(store, cmd)
    w._attempt, w._stuck, w._apply = first_try, due, slow_and_busy_once
    goal = lib.ids("goal")
    w.hold()
    w.move([goal[5]], "goal")
    w.move([goal[6]], "goal")
    assert h.until(lambda: len(journalled(lib.language)) == 2)        # held moves survive a crash too
    time.sleep(1.2)
    assert w.attempts == 0 and lib.ids("goal") == goal and heard.saved == []
    assert said == [] and heard.saving == []                          # held past `saving_after`: not a word
    w.release()
    assert h.until(lambda: len(heard.saved) == 2)
    assert lib.ids("goal")[:2] == [goal[6], goal[5]]
    assert journal(lib.language) is None
    assert all(age >= w.saving_after - 0.05 for age in said), said     # (0.05: the clock's own tick)
    assert said or heard.saving == []


# --- E21: Undo after an outside change ------------------------------------------------------------------------------ #
def test_E21_undo_after_an_outside_change_says_cant_undo_and_writes_nothing(lib, make_writer):
    w, heard = make_writer()
    goal = lib.ids("goal")
    w.move([goal[5]], "goal", before_id=goal[0])
    assert h.until(lambda: heard.saved)
    lib.store.move([goal[5]], "goal", after_id=goal[11])          # another program moves it again
    after_outside = lib.ids("goal")
    version = lib.store.versions()["state_version"]
    w.undo()
    assert h.until(lambda: heard.notes)
    assert heard.notes == [WORDS["cant_undo"]] and heard.undone == []
    assert lib.ids("goal") == after_outside and lib.store.versions()["state_version"] == version
    assert not w.can_undo()                                         # the change is let go


def test_E21_undoing_a_watched_mark_someone_changed_back_says_cant_undo(lib, make_writer):
    w, heard = make_writer()
    now = lib.ids("now")
    w.set_watched([now[0]], True)
    assert h.until(lambda: heard.saved)
    lib.store.set_watched([now[0]], False)
    w.undo()
    assert h.until(lambda: heard.notes)
    assert heard.notes == [WORDS["cant_undo"]] and heard.undone == []
    assert lib.store.item(now[0])["watched"] == 0


# --- closing ------------------------------------------------------------------------------------------------------- #
def test_finish_waits_for_the_queue_and_says_so(lib, make_writer, short_lock_wait):
    w, heard = make_writer()
    goal = lib.ids("goal")
    holder = LockHolder(lib.db)
    w.move([goal[4]], "goal")
    assert h.until(lambda: w.attempts >= 1)
    threading.Timer(0.6, holder.release).start()
    assert w.finish(time.monotonic() + 10)
    assert WORDS["saving"] in heard.notes
    assert lib.ids("goal")[0] == goal[4] and journal(lib.language) is None
    assert w.move([goal[5]], "goal") is None            # closed: nothing more


def test_finish_with_nothing_queued_returns_at_once(lib, make_writer):
    w, heard = make_writer()
    start = time.monotonic()
    assert w.finish(time.monotonic() + 5)
    assert time.monotonic() - start < 1 and heard.notes == []


def test_finish_leaves_what_it_couldnt_save_in_the_journal_for_the_next_start(lib, make_writer, short_lock_wait):
    w, heard = make_writer()
    goal = lib.ids("goal")
    holder = LockHolder(lib.db)
    try:
        w.move([goal[4]], "goal")
        w.move([goal[5]], "goal")
        assert not w.finish(time.monotonic() + 0.5)
        assert journalled(lib.language) == [("move", [goal[4]]), ("move", [goal[5]])]
        w._thread.join(5)                               # the quit's process ends: its writer with it
        assert not w._thread.is_alive()
        assert journalled(lib.language) == [("move", [goal[4]]), ("move", [goal[5]])]
    finally:
        holder.release()
    w2, heard2 = make_writer()
    assert w2.replay()
    assert h.until(lambda: journal(lib.language) is None)
    assert lib.ids("goal")[:2] == [goal[5], goal[4]] and heard2.notes == []


def test_finish_journals_what_was_queued_moments_before_the_deadline(lib, make_writer, short_lock_wait):
    w, heard = make_writer()
    goal = lib.ids("goal")
    holder = LockHolder(lib.db)
    try:
        w.move([goal[4]], "goal")
        assert h.until(lambda: w.attempts >= 1)
        assert journal(lib.language) is None            # not stuck long enough yet to be journalled
        assert not w.finish(time.monotonic() + 0.05)
        assert journalled(lib.language) == [("move", [goal[4]])]
    finally:
        holder.release()


def test_a_journal_entry_that_isnt_a_move_sets_the_journal_aside(lib, make_writer):
    path = M.journal_path(lib.language)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump({"version": M.JOURNAL_VERSION, "language": lib.language,
                   "pending": [{"op": "move", "ids": [1], "tier": "goal"}, {"op": "undo", "ids": []}]}, f)
    w, heard = make_writer()
    assert w.replay()
    assert h.until(lambda: os.path.exists(path + ".bad"))
    assert heard.saved == [] and heard.notes == []


def test_a_journal_from_another_version_is_dropped(lib, make_writer):
    path = M.journal_path(lib.language)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump({"version": 99, "pending": [{"op": "move", "ids": [1], "tier": "goal"}]}, f)
    w, heard = make_writer()
    goal = lib.ids("goal")
    assert w.replay()
    assert h.until(lambda: not os.path.exists(path))
    assert lib.ids("goal") == goal


def test_the_journal_lives_in_the_local_data_folder_per_language():
    from app import path_utils
    assert M.journal_path("ja") == os.path.join(path_utils.get_local_data_path(), "window_pending_ja.json")
    assert M.journal_path("zh").endswith("window_pending_zh.json")


def test_the_plan_files_name_is_the_analyzers():
    from app import analyzer
    assert M.PLAN_FILE == analyzer.PLAN_FILE


# --- the stand-in store: branches a real store reaches only by accident --------------------------------------------- #
class StubStore:
    """Records each call; `fail[op]` raises once (or every time with `always`)."""

    def __init__(self):
        self.calls, self.fail, self.always = [], {}, set()
        self.changed_in = {}
        self.gate = None
        self.in_order = []

    def _maybe_fail(self, op):
        exc = self.fail.get(op)
        if exc is not None:
            if op not in self.always:
                del self.fail[op]
            raise exc

    def move(self, ids, tier, before_id=None, after_id=None, in_order=True):
        self.in_order.append(in_order)                  # (Kura-EO: the window's `exact` → `in_order=False`)
        if self.gate is not None:
            self.gate.wait(10)                          # a slow write (the test opens the gate)
        self.calls.append(("move", list(ids), tier, before_id, after_id))
        self._maybe_fail("move")
        return ls.Change("move", 1, len(self.calls))

    def nudge(self, ids, direction):
        self.calls.append(("nudge", list(ids), direction))
        self._maybe_fail("nudge")
        return ls.Change("move", 1, len(self.calls))

    def set_tier(self, ids, tier):
        self.calls.append(("set_tier", list(ids), tier))
        self._maybe_fail("set_tier")
        return ls.Change("set_tier", 1, len(self.calls))

    def set_watched(self, ids, on):
        self.calls.append(("set_watched", list(ids), on))
        self._maybe_fail("set_watched")
        c = ls.Change("set_watched", 1, len(self.calls))
        c.status = [(i, "watched", 0, 1) for i in ids]
        return c

    def undo_check(self, change):
        self._maybe_fail("undo_check")
        return [], []

    def undo(self, change):
        self.calls.append(("undo", change))
        self._maybe_fail("undo")
        out = ls.Change("undo", 1, len(self.calls))
        out.status = list(change.status)
        return out

    def check(self, ids):
        return ls.Check({i: self.changed_in.get(i, 1) for i in ids}, {}, None)

    def versions(self):                                 # W-1: a status write here never moves the order
        return {"order_version": 1}


class StubOpener:
    def __init__(self, store, mode="store", reason=None):
        self.store, self.mode, self.reason = store, mode, reason
        self.closed = 0

    def check(self):
        return self.mode

    def handle(self):
        return self.store if self.mode == "store" else None

    @property
    def data_dir(self):                                 # `StoreOpener.data_dir`: the copier's folder
        return getattr(self.store, "data_dir", None)

    def close(self):
        self.closed += 1


@pytest.fixture
def stub_writer(tmp_path):
    made = []

    def make(mode="store", reason=None, numbers=None, **kw):
        store = StubStore()
        opener = StubOpener(store, mode, reason)
        heard = Heard()
        kw.setdefault("retry", 0.02)
        w = M.Writer(opener, "ja", journal_file=str(tmp_path / "window_pending_ja.json"), numbers=numbers,
                     words=WORDS, **heard.kw(), **kw)
        w.start()
        made.append(w)
        return w, heard, store, opener
    yield make
    for w in made:
        if not w._abandoned:                            # a crashed writer is gone: nothing to finish
            w.finish(time.monotonic() + 5)


def test_a_store_that_turns_read_only_during_a_write_says_its_reason_and_lets_go_of_its_handle(stub_writer):
    w, heard, store, opener = stub_writer()
    store.fail["move"] = ls.StoreReadOnly("the library store is damaged and needs Repair")
    w.move([1], "goal")
    w.move([2], "goal")                                 # the queue goes on
    assert h.until(lambda: len(store.calls) == 2 and heard.saved)
    assert heard.notes[0] == WORDS["read_only"].format(reason="the library store is damaged and needs Repair")
    assert opener.closed >= 1 and len(heard.saved) == 1 and heard.rereads == 1


def test_a_raw_error_is_a_logged_note_and_the_queue_goes_on(stub_writer, capsys):
    w, heard, store, _opener = stub_writer()
    store.fail["nudge"] = RuntimeError("disk I/O error")
    w.nudge([1], "up")
    w.move([2], "goal", label="next")
    assert h.until(lambda: heard.saved)
    assert heard.notes == [WORDS["failed"].format(error="disk I/O error")]
    assert heard.saved[0][1] == "next" and w.pending() == 0
    assert "disk I/O error" in capsys.readouterr().out


def test_a_deferred_press_is_written_only_after_the_windows_go(stub_writer):
    """(Up next at 20,000 files.) The window defers its press's command until it has painted the press: the writer's
    thread takes Python's lock in turns with the window's, so a write worked out during the paint doubled the press's
    stretch. Nothing is tried before `go()`; after it, the command lands as ever."""
    w, heard, store, _opener = stub_writer()
    w.defer()
    w.move([1], "goal", label="press")
    time.sleep(0.1)                                    # (under DEFER_MAX_S: still waiting)
    assert store.calls == [] and w.attempts == 0 and w.pending() == 1
    w.go()
    assert h.until(lambda: heard.saved)
    assert heard.saved[0][1] == "press" and len(store.calls) == 1


def test_a_deferred_press_whose_go_never_comes_is_written_after_DEFER_MAX_S(stub_writer):
    """The window's go lost (it closed, an error before it): the write still happens, `DEFER_MAX_S` late at most."""
    w, heard, store, _opener = stub_writer()
    t0 = time.monotonic()
    w.defer()
    w.move([1], "goal")
    assert h.until(lambda: heard.saved)
    assert time.monotonic() - t0 >= M.DEFER_MAX_S * 0.9 and len(store.calls) == 1


def test_a_write_starts_only_while_the_window_rests(stub_writer):
    """(Up next 2) The writer's step waits while the window's thread is busy (`window_idle`), so its work never takes
    turns at Python's lock with the window's stretch; the window resting lets it go at once."""
    from app.services import window_idle
    w, heard, store, _opener = stub_writer()
    window_idle.busy()
    try:
        w.move([1], "goal", label="press")
        time.sleep(0.03)                                   # (under window_idle.CAP_S)
        assert store.calls == []
        window_idle.rest()
        assert h.until(lambda: heard.saved)
    finally:
        window_idle.rest()


class MovingOpener(StubOpener):
    """A store whose mode moves under the writer once (LM11b): its look says "store", then the handle it asks for is
    gone — another thread's look settling on the shared opener. The next look is a store again."""

    def __init__(self, store):
        super().__init__(store)
        self.moved = 1

    def handle(self):
        if self.moved:
            self.moved -= 1
            return None
        return super().handle()


def test_LM11b_a_store_whose_mode_moves_under_the_writer_keeps_the_move_and_writes_it_next(tmp_path):
    """(LM11b, Up next 4: a language switch with a busy store lost the queued nudge 1 time in ~100.) The writer looked,
    the store said "store", and the handle it asked for next was gone — the shared opener's mode moved under it, a look
    on another thread settling. That was a refusal: the move neither written nor journalled. Now it is busy: kept,
    asked again, written."""
    store = StubStore()
    opener = MovingOpener(store)
    heard = Heard()
    w = M.Writer(opener, "ja", journal_file=str(tmp_path / "window_pending_ja.json"), words=WORDS, retry=0.02,
                 **heard.kw())
    w.start()
    try:
        w.nudge([1], "up", label="nudge")
        assert h.until(lambda: heard.saved or heard.notes)
        assert heard.notes == [] and [c[0] for c in store.calls] == ["nudge"] and heard.saved[0][1] == "nudge"
        assert opener.moved == 0
    finally:
        w.finish(time.monotonic() + 5)


def test_LM11b_the_openers_mode_and_reason_are_read_as_one_answer_while_a_look_settles_on_another_thread(
        monkeypatch, tmp_path):
    """The opener's (mode, reason) is replaced whole: a reader on another thread (the writer) never sees a new mode
    with an old reason — "json" with None, neither a store nor busy, the pair that made the writer refuse its move."""
    answers = [("store", None), ("json", "busy")]
    turn = [0]

    def check_mode(language, data_dir, busy_wait=0.0):
        turn[0] += 1
        return answers[turn[0] % 2]
    monkeypatch.setattr(ls, "check_mode", check_mode)
    opener = ls.StoreOpener("ja", str(tmp_path), str(tmp_path))
    stop = threading.Event()

    def settle():
        while not stop.is_set():
            opener._settle()
    t = threading.Thread(target=settle, daemon=True)
    t.start()
    seen = set()
    try:
        deadline = time.monotonic() + 1.0
        while time.monotonic() < deadline:
            seen.add(opener.state())
            seen.add(M._state_of(opener))
    finally:
        stop.set()
        t.join(5)
    assert seen <= set(answers) | {("json", "not checked")}, seen
    assert seen & set(answers)


def test_a_value_error_outside_a_move_is_a_raw_error(stub_writer):
    w, heard, store, _opener = stub_writer()
    store.fail["set_tier"] = ValueError("unknown tier 'x'")
    w.set_tier([1], "x")
    assert h.until(lambda: heard.notes)
    assert heard.notes == [WORDS["failed"].format(error="unknown tier 'x'")]
    assert [c[0] for c in store.calls] == ["set_tier"]  # never re-placed as a move


def test_an_undo_from_another_epoch_or_a_conflict_says_cant_undo(stub_writer):
    w, heard, store, _opener = stub_writer()
    w.set_watched([1], True)
    w.set_watched([2], True)
    assert h.until(lambda: len(heard.saved) == 2)
    store.fail["undo"] = ls.UndoRefused("the library was rebuilt since")
    w.undo()
    assert h.until(lambda: len(heard.notes) == 1)
    store.fail["undo_check"] = ls.StoreConflict("changed meanwhile")
    w.undo()
    assert h.until(lambda: len(heard.notes) == 2)
    assert heard.notes == [WORDS["cant_undo"]] * 2 and heard.undone == [] and not w.can_undo()


def test_an_undo_that_wrote_nothing_says_cant_undo(stub_writer, monkeypatch):
    w, heard, store, _opener = stub_writer()
    w.move([1], "goal")
    assert h.until(lambda: heard.saved)
    monkeypatch.setattr(store, "undo", lambda change: None)
    w.undo()
    assert h.until(lambda: heard.notes)
    assert heard.notes == [WORDS["cant_undo"]]


def test_an_undo_that_wrote_answers_with_the_change_and_rereads(stub_writer):
    w, heard, store, _opener = stub_writer()
    w.move([1], "goal")
    assert h.until(lambda: heard.saved)
    w.undo(label="u")
    assert h.until(lambda: heard.undone)
    assert heard.undone == [(heard.saved[0][0], "u")] and heard.rereads == 1 and heard.notes == []


def test_a_store_only_busy_at_open_queues_and_marks_saving_after_300_ms(stub_writer, tmp_path):
    w, heard, store, opener = stub_writer(mode="read-only", reason="busy")
    assert w.can_write() and w.reason() is None         # busy takes moves: they queue
    w.move([1], "goal")
    start = time.monotonic()
    assert h.until(lambda: heard.saving == [True])
    assert time.monotonic() - start >= M.SAVING_AFTER_S - 0.05
    assert store.calls == [] and os.path.exists(tmp_path / "window_pending_ja.json")
    opener.mode, opener.reason = "store", None
    assert h.until(lambda: heard.saved)
    assert heard.saving == [True, False] and not os.path.exists(tmp_path / "window_pending_ja.json")


def test_a_quick_busy_answer_is_journalled_before_the_saving_mark(stub_writer, tmp_path):
    w, heard, store, opener = stub_writer(saving_after=5.0)
    store.fail["move"] = ls.StoreBusy("busy")
    store.always.add("move")
    w.move([1], "goal")
    assert h.until(lambda: os.path.exists(tmp_path / "window_pending_ja.json"))
    store.always.discard("move")
    store.fail.pop("move", None)
    assert h.until(lambda: heard.saved)
    assert heard.saving == [] and not os.path.exists(tmp_path / "window_pending_ja.json")


def test_a_json_mode_store_is_not_writable_and_says_not_ready(stub_writer):
    w, heard, store, opener = stub_writer(mode="json", reason="not ready")
    assert not w.can_write() and w.reason() == "not ready"
    assert w.move([1], "goal") is None
    assert w.undo() is not None                          # an undo is never refused at the press (it may have nothing)


def test_R3_L4_a_refused_press_never_asks_the_store_on_the_callers_thread(stub_writer):
    # The window's thread holds no handle: asking the mode there opens a connection and probes the store on every
    # refused press and twice per ⋯ menu. The writer's thread is told to ask instead.
    w, heard, store, opener = stub_writer(mode="read-only", reason="damaged")
    asked, real = [], opener.check

    def check():
        asked.append(threading.current_thread())
        return real()
    opener.check = check
    for _ in range(3):
        assert not w.can_write() and w.reason() == "damaged"
    assert h.until(lambda: asked, seconds=5)            # the writer's thread asked
    assert threading.current_thread() not in asked


def test_R3_L4_a_store_writable_again_takes_the_next_press_after_one_writer_check(stub_writer, monkeypatch):
    # The idle recheck pushed far out: only the press's poke can make the thread ask again. The first press after the
    # store is writable is refused once (the kept mode); the next, a moment later, is taken.
    monkeypatch.setattr(M, "MODE_RECHECK_S", 60.0)
    w, heard, store, opener = stub_writer(mode="read-only", reason="damaged")
    truth = {"mode": "read-only", "reason": "damaged"}  # the opener's mode moves only at a check() (`StoreOpener`)

    def check():
        opener.mode, opener.reason = truth["mode"], truth["reason"]
        return opener.mode
    opener.check = check
    assert h.until(lambda: w._mode_at > 0, seconds=5)   # the thread's own first look is over
    time.sleep(0.05)
    truth.update(mode="store", reason=None)             # the store repaired
    assert not w.can_write()
    assert h.until(w.can_write, seconds=2)
    assert w.move([1], "goal") is not None
    assert h.until(lambda: heard.saved)


def test_a_listener_that_raises_never_stops_the_writer(stub_writer):
    calls = []

    def bad(change, label):
        calls.append(label)
        raise RuntimeError("listener")
    w, heard, store, _opener = stub_writer()
    w.on_saved = bad
    w.move([1], "goal", label="a")
    w.move([2], "goal", label="b")
    assert h.until(lambda: calls == ["a", "b"])


class Recorder:
    def __init__(self):
        self.moves, self.resyncs, self.landings = [], 0, 0

    def landed(self):
        self.landings += 1

    def after_move(self, ids, tier, before_id=None, after_id=None, order=None, aside=None, landing=None):
        self.moves.append((list(ids), tier, before_id, after_id))
        if landing is not None:
            landing["numbers_ahead"] = True             # (as `Numbers.after_move` marks a move it followed)
        return {}

    def resync(self):
        self.resyncs += 1


def test_an_exact_move_reaches_the_store_without_the_episode_order_even_after_a_busy_store(stub_writer):
    """(Kura-EO 3.0.16) `Writer.move(exact=True)` (↑ ↓ across the NOW / Soon edge, Current's ⋯ *Up next*) is
    `Store.move(in_order=False)` — also when it first met a busy store and was queued; a plain move keeps the order."""
    w, heard, store, _opener = stub_writer()
    store.fail["move"] = ls.StoreBusy("busy")
    w.move([5], "now", before_id=3, exact=True)
    w.move([6], "now", before_id=3)
    assert h.until(lambda: len(heard.saved) == 2)
    assert store.in_order[-2:] == [False, True]


def test_an_exact_move_left_in_the_journal_replays_exact_never_the_episode_order():
    """(Kura-EO 3.0.16, review round 2) A move queued while the store was stuck is journalled; at the next start its
    replay is rebuilt from the entry (`_entry` → `_from_entry`). An exact move (Current's ⋯ *Up next*, a step across
    the Soon line) must come back exact — else the replay puts the episode in its show's order, not where it was put."""
    cmd = {"op": "move", "ids": [5], "tier": "now", "before_id": 3, "after_id": None, "near": [], "label": "x",
           "exact": True}
    assert M._from_entry(M._entry(cmd)).get("exact") is True
    plain = dict(cmd)
    del plain["exact"]
    assert "exact" not in M._from_entry(M._entry(plain)), "a plain move replays as a plain move"


def test_a_look_for_a_cover_again_left_in_the_journal_replays_as_the_lock_let_go():
    """(Mado-CV 3.0.17) *Look for a cover again* (`set_cover(..., unlock=True)`) queued while the store was stuck is
    journalled; its replay must still let the lock go — else the store refuses it (a locked cover takes no unlocked
    write) and the learner's press is lost after a restart."""
    cmd = {"op": "set_cover", "ids": [], "work_id": 7, "source": "generated", "ref": None, "path": None,
           "locked": False, "label": "x", "unlock": True}
    assert M._from_entry(M._entry(cmd)).get("unlock") is True
    plain = dict(cmd)
    del plain["unlock"]
    assert not M._from_entry(M._entry(plain)).get("unlock"), "an ordinary cover write replays as one"


def test_the_numbers_follow_a_drop_once_before_its_write_even_when_the_store_is_busy(stub_writer):
    numbers = Recorder()
    w, heard, store, opener = stub_writer(numbers=numbers)
    store.fail["move"] = ls.StoreBusy("busy")
    w.move([5], "now", before_id=3)
    assert h.until(lambda: heard.saved)
    assert numbers.moves == [([5], "now", 3, None)] and numbers.resyncs == 0
    w.nudge([5], "up")
    w.set_tier([5], "graduated")
    w.set_watched([5], True)
    assert h.until(lambda: len(heard.saved) == 4)
    assert numbers.resyncs == 2                          # the nudge and Finished; a watched mark moves no number
    w.undo()                                             # ... nor its undo (W-1: a status write; the order didn't move)
    assert h.until(lambda: heard.undone)
    w.undo()                                             # Finished's undo does
    assert h.until(lambda: len(heard.undone) == 2)
    assert numbers.resyncs == 3


def test_the_numbers_are_asked_again_when_a_drop_lands_elsewhere(stub_writer):
    numbers = Recorder()
    w, heard, store, opener = stub_writer(numbers=numbers)
    store.fail["move"] = ValueError("the anchor is not in that tier")
    w.move([5], "goal", before_id=9, near=[(8, "after")])
    assert h.until(lambda: heard.saved)
    assert store.calls[-1] == ("move", [5], "goal", None, 8)
    assert numbers.resyncs == 1 and heard.notes == [WORDS["nearest"]]


# --- the numbers at the drop ---------------------------------------------------------------------------------------- #
def write_plan(path, rel_paths, tiers, language="ja", seed=3, n_words=3000, header=None):
    """A plan file shaped like a Generate's (`analyzer.plan_lines`, format 1): Zipf-like word uses over the files, each
    file's known tokens before any file (`prog[1]`) and its counted tokens (`prog[0]`)."""
    rnd = random.Random(seed)
    keys = [[f"語{k}", f"ゴ{k}", False, False, 0] for k in range(n_words)]
    weights = [1.0 / (k + 1) ** 0.9 for k in range(n_words)]
    files, per_file = [], []
    for f, (rel, tier) in enumerate(zip(rel_paths, tiers)):
        files.append([rel, tier, f"d{f}"])
        met = list(dict.fromkeys(rnd.choices(range(n_words), weights=weights, k=40)))
        main, tokens = [], []
        for k in met:
            u = rnd.randint(1, 20)
            main += (k, u)
            keys[k][4] += u
            tokens += (k, u)
        total = sum(tokens[1::2]) + rnd.randint(200, 1500)
        per_file.append({"f": f, "main": main, "ph": [], "sp": [],
                         "prog": [total, rnd.randint(total // 3, total - 50), tokens, [], [], [], []]})
    for k, key in enumerate(keys):
        if key[4] == 0:
            per_file[-1]["main"] += (k, 1)
            key[4] = 1
    rows = [[f"JPDB:{k}", None, "", "test", key[0], "", ["一文。", "ep.srt"]] for k, key in enumerate(keys)]
    head = {"format": 1, "language": language, "engine": "test", "run_signature": "r", "order_free_signature": "o",
            "store": {"epoch": None}, "weights": {"now": 10, "soon": 5, "goal": 2}, "floor": 1, "total_tokens": 0,
            "phrase_rows": False, "target_coverage": 0, "only_i_plus_one": False, "max_contexts": 1,
            "files": len(files), "keys": len(keys), "shared_phrases": []}
    head.update(header or {})
    lines = [head, {"files": files}, {"keys": keys}, {"rows": rows}, {"ties": []}] + per_file
    with open(path, "wb") as f:
        f.write(gzip.compress("\n".join(json.dumps(x, ensure_ascii=False) for x in lines).encode("utf-8") + b"\n"))
    return per_file


def _in_order(items, keep_watched=False):
    """The items that count as a Generate reads them (NOW, Soon, 6+ Months, each in order): the plan's files' order —
    W-1: never a watched one while `keep_watched` is off (the seed's hero has two watched episodes in NOW)."""
    return sorted((r for r in items if ls.counts(r["tier"], r["watched"], keep_watched)),
                  key=lambda r: (M.ANALYSED.index(r["tier"]), r["ord"], r["id"]))


@pytest.fixture(scope="module")
def big(tmp_path_factory):
    """The window's 20,000-file seed and a plan for every file it analyses (NOW, Soon, 6+ Months)."""
    root = tmp_path_factory.mktemp("moves-big")
    seed = window_seed.build(files=20000, root=str(root))
    analysed = _in_order(seed.items)
    plan_file = os.path.join(str(root), "plan.json.gz")
    per_file = write_plan(plan_file, [r["rel_path"] for r in analysed], [r["tier"] for r in analysed])
    return seed, analysed, plan_file, per_file


def _engine_from_scratch(plan_file, seed):
    """The referee: a fresh engine over the stand-in's order now."""
    plan = plan_engine.load(plan_file)
    by_path = {ls.path_key(r["rel_path"]): r["id"] for r in seed.library.items()}
    ids = [by_path.get(ls.path_key(e[0])) for e in plan.files]
    eng = plan_engine.Engine(plan, ids)
    eng._numbers([(r["id"], r["tier"]) for r in _in_order(seed.library.items())])
    return eng


def test_the_numbers_at_the_drop_come_within_50_ms_on_20000_files_and_equal_a_replan(big):
    seed, analysed, plan_file, per_file = big
    changes = []
    numbers = M.Numbers(seed.opener, "ja", plan_file=plan_file, on_change=lambda: changes.append(1))
    numbers.load()
    assert numbers.idle(120)
    assert numbers.why() is None, numbers.why()
    version, table = numbers()
    first = analysed[0]
    assert table[first["id"]][:2] == (per_file[0]["prog"][1], per_file[0]["prog"][0])   # % known: the plan's own
    assert all(v[2] is not None for i, v in table.items() if seed.library._items[i]["tier"] in M.ANALYSED)

    rnd = random.Random(11)
    times = []
    for _ in range(7):
        rows = {t: sorted((r for r in seed.library.items() if r["tier"] == t), key=lambda r: (r["ord"], r["id"]))
                for t in M.ANALYSED}
        mover = rnd.choice(rows["goal"])
        at = rnd.randrange(len(rows["now"]))
        anchor = rows["now"][at]
        prev = rows["now"][at - 1]["ord"] if at else anchor["ord"] - 1024
        before = numbers.version
        start = time.perf_counter()
        touched = numbers.after_move([mover["id"]], "now", before_id=anchor["id"])
        times.append((time.perf_counter() - start) * 1000)
        assert touched and mover["id"] in touched and numbers.version == before + 1
        assert numbers.changed(before) == set(touched)
        # the store follows (as the writer's write would): between the anchor and the row above it
        seed.library.commit(items=[{"id": mover["id"], "tier": "now", "ord": (prev + anchor["ord"]) / 2}], order=True)
    times.sort()
    print(f"after_move at 20,000 files: median {times[len(times) // 2]:.1f} ms, max {times[-1]:.1f} ms")
    assert times[len(times) // 2] <= 50, times
    referee = _engine_from_scratch(plan_file, seed)
    _v, table = numbers()
    for item, (_k, _c, n_new, *_) in table.items():
        f = referee._f_of.get(item)
        if f is not None and referee._pos[f] is not None:
            assert n_new == referee._n_new[f], item
    numbers.close()


def test_the_numbers_follow_an_outside_move_on_resync_and_say_nothing_when_nothing_moved(big):
    seed, analysed, plan_file, _per_file = big
    numbers = M.Numbers(seed.opener, "ja", plan_file=plan_file)
    numbers.load()
    assert numbers.idle(120) and numbers.why() is None
    v = numbers.version
    numbers.resync()
    assert numbers.idle(60) and numbers.version == v                  # the same order: nothing new
    rows = sorted((r for r in seed.library.items() if r["tier"] == "goal"), key=lambda r: (r["ord"], r["id"]))
    top = min(r["ord"] for r in seed.library.items() if r["tier"] == "now")
    seed.library.commit(items=[{"id": rows[-1]["id"], "tier": "now", "ord": top - 1}], order=True)  # a hato-like move
    numbers.resync()
    assert numbers.idle(60) and numbers.version == v + 1
    assert rows[-1]["id"] in numbers.changed(v)
    referee = _engine_from_scratch(plan_file, seed)
    f = referee._f_of[rows[-1]["id"]]
    assert numbers()[1][rows[-1]["id"]][2] == referee._n_new[f]
    assert numbers.changed(None) is None and numbers.changed(numbers.version) == set()
    numbers.close()


def test_with_no_plan_the_numbers_answer_nothing_and_say_why(tmp_path):
    seed = window_seed.build(root=str(tmp_path))
    numbers = M.Numbers(seed.opener, "ja", plan_file=str(tmp_path / "plan.json.gz"))
    assert numbers.why() == "not read yet" and numbers.after_move([1], "now") == {}
    numbers.load()
    assert numbers.idle(30)
    assert numbers.why().startswith("no plan") and numbers() == (1, {})
    assert numbers.after_move([seed.items[0]["id"]], "now") == {}
    numbers.close()


def test_a_damaged_plan_answers_nothing_and_says_why(tmp_path):
    seed = window_seed.build(root=str(tmp_path))
    path = tmp_path / "plan.json.gz"
    path.write_bytes(b"not gzip")
    numbers = M.Numbers(seed.opener, "ja", plan_file=str(path))
    numbers.load()
    assert numbers.idle(30) and numbers.why().startswith("plan:") and numbers()[1] == {}
    numbers.close()


def test_the_plan_stamp_on_disk_is_the_key_the_numbers_keep_once_they_read_the_plan(tmp_path):
    """The first screen's cache is written under `plan_key` (the plan the numbers read) and matched at the next start
    against `plan_stamp` (the file on disk, before the numbers have read it): the two must be the same value for the
    same file, or the cache is never shown again — and differ as soon as a Generate writes another plan."""
    seed, _analysed, path = _small(tmp_path)
    numbers = M.Numbers(seed.opener, "ja", plan_file=path)
    assert numbers.plan_key() is None and numbers.plan_stamp() is not None     # not read yet: the disk has it
    # ... and says so in the words the reader waits on before it lets the cached rows' figures go
    from app.services import library_reader
    assert numbers.why() == library_reader.NOT_READ
    numbers.load()
    assert numbers.idle(30) and numbers.why() is None
    assert numbers.plan_key() == numbers.plan_stamp()
    read = numbers.plan_key()
    numbers.close()
    with open(path, "ab") as f:                                                 # another plan (a Generate since)
        f.write(b"\0")
    assert M.Numbers(seed.opener, "ja", plan_file=path).plan_stamp() != read
    assert M.Numbers(seed.opener, "ja", plan_file=str(tmp_path / "none.json.gz")).plan_stamp() is None


def test_a_restart_whose_plan_is_out_of_date_keeps_the_cached_figures_faded_never_gone(tmp_path):
    """After an update, a setting change or an edited file, the start's cache still matches (the same plan file) and
    shows last session's *N new*; the numbers' first load then finds the plan out of date (a Generate first). The
    figures stay, faded — as a plan that can't be followed keeps the last ones (`Kept`) — never shown and then gone (the
    start's blink, reversed: the intent keeper, train 42)."""
    from app.services import library_reader
    from tests.test_library_reader import _collect, _wait
    for language in ("ja", "zh"):
        seed, _analysed, path = _small(tmp_path / language, language=language)
        cache = str(tmp_path / f"window_cache_{language}.json")
        numbers = M.Numbers(seed.opener, language, plan_file=path)
        numbers.load()
        assert numbers.idle(30) and numbers.why() is None, language
        first = library_reader.LibraryReader(seed.opener, language=language, mining=seed.mining, poll=0.02,
                                             cache_file=cache, numbers=numbers)
        first.start()
        assert _wait(lambda: os.path.exists(cache)), language
        first.stop()
        numbers.close()
        held = []
        stale = M.Numbers(seed.opener, language, plan_file=path, check=lambda plan, store: "another app version",
                          on_change=lambda: held[0].refresh())
        again = library_reader.LibraryReader(seed.opener, language=language, mining=seed.mining, poll=0.02,
                                             cache_file=cache, numbers=stale)
        held.append(again)
        views, _ = _collect(again)
        again.start()
        try:
            assert _wait(lambda: any(not v.cached for _, v in views)), language
            assert views[0][1].cached, language
            cached = {e.id: e.n_new for r in views[0][1].rows for e in r.episodes if e.n_new is not None}
            assert cached, language
            stale.load()                                    # the window's first frame asks for it
            assert stale.idle(30) and stale.why() == "stale: another app version", language

            def faded():                                    # the load's view (published after the reader takes its
                last = {e.id: e.new_faded for r in views[-1][1].rows for e in r.episodes if e.id in cached}
                return bool(last) and all(last.values())    # version): faded, the plan can't be followed
            assert _wait(faded), language
            for _tid, view in list(views):                  # every view: the cached figures, never a blank
                shown = {e.id: e.n_new for r in view.rows for e in r.episodes if e.id in cached}
                assert shown == {i: cached[i] for i in shown}, (language, view.cached)
        finally:
            again.stop()
            stale.close()


class _Away:
    """The store's opener while the store can't be opened yet (`away`): another mode, then the real one."""

    def __init__(self, opener):
        self._opener, self.away = opener, True

    @property
    def mode(self):
        return "busy" if self.away else self._opener.mode

    def __getattr__(self, name):
        return getattr(self._opener, name)


def test_a_first_load_with_no_store_keeps_the_start_figures_faded_for_the_load_after_it(tmp_path):
    """The start's cached figures handed over (`seed`), and the first load finds no store to read (asked again at the
    next resync): they stay, faded — and the load after it, finding the plan out of date, still keeps them; never a
    blank between the two."""
    for language in ("ja", "zh"):
        seed, analysed, path = _small(tmp_path / language, language=language)
        opener = _Away(seed.opener)
        numbers = M.Numbers(opener, language, plan_file=path, check=lambda plan, store: "another app version")
        shown = {r["id"]: (1, 2, 30 + k) for k, r in enumerate(analysed[:5])}
        numbers.seed(shown)
        numbers.load()
        assert numbers.idle(30) and numbers.why().startswith("no store"), language
        table = numbers()[1]
        assert isinstance(table, M.Kept) and {i: table[i] for i in shown} == shown, language
        opener.away = False
        numbers.resync()
        assert numbers.idle(30) and numbers.why() == "stale: another app version", language
        table = numbers()[1]
        assert isinstance(table, M.Kept) and {i: table[i][2] for i in shown} == {i: v[2] for i, v in shown.items()}
        numbers.close()


def test_figures_handed_over_after_the_first_load_answered_are_never_kept(tmp_path):
    """`seed` is the start's, for the first load only: once a load answered, the table it published is the last shown —
    a later plan read out of date keeps that one's *N new*, never the start's figures, nor figures handed over late."""
    seed, analysed, path = _small(tmp_path)
    verdict = [None]
    numbers = M.Numbers(seed.opener, "ja", plan_file=path, check=lambda plan, store: verdict[0])
    numbers.seed({r["id"]: (1, 2, 998) for r in analysed})              # the start's: the first load answers them
    numbers.load()
    assert numbers.idle(30) and numbers.why() is None
    before = {i: n for i, (_k, _c, n, *_) in numbers()[1].items()}
    assert 998 not in before.values()
    numbers.seed({r["id"]: (1, 2, 999) for r in analysed})              # too late: ignored
    verdict[0] = "known words changed"
    write_plan(path, [r["rel_path"] for r in analysed], [r["tier"] for r in analysed], n_words=300, seed=9)
    os.utime(path, ns=(time.time_ns() + 10 ** 9, time.time_ns() + 10 ** 9))
    numbers.resync()
    assert numbers.idle(30) and numbers.why() == "stale: known words changed"
    assert {i: n for i, (_k, _c, n, *_) in numbers()[1].items()} == before and isinstance(numbers()[1], M.Kept)
    numbers.close()


def _small(tmp_path, header=None, drop=0, language="ja"):
    tmp_path.mkdir(parents=True, exist_ok=True)
    seed = window_seed.build(root=str(tmp_path), language=language)
    analysed = _in_order(seed.items)
    kept = analysed[drop:]
    path = str(tmp_path / "plan.json.gz")
    write_plan(path, [r["rel_path"] for r in kept], [r["tier"] for r in kept], n_words=400, header=header,
               language=language)
    return seed, analysed, path


def test_a_plan_that_stands_aside_keeps_percent_known_and_gives_no_new_count(tmp_path):
    seed, analysed, path = _small(tmp_path, header={"target_coverage": 90})
    numbers = M.Numbers(seed.opener, "ja", plan_file=path)
    numbers.load()
    assert numbers.idle(30)
    assert numbers.why() == "stands aside: coverage"
    table = numbers()[1]
    assert all(table[r["id"]][2] is None and table[r["id"]][1] > 0 for r in analysed)
    assert numbers.after_move([analysed[-1]["id"]], "now") == {}
    numbers.close()


def test_an_i_plus_one_plan_gives_new_counts_that_follow_every_move(tmp_path):
    """Laptop row 36: Sonic's settings carry *Only i+1 sentences* (`only_i_plus_one`), so every plan stood aside and
    every row read "— new" for good. The engine follows an i+1 plan's numbers exactly (`Engine(numbers_only=True)`,
    proven in test_plan_engine), so *N new* shows, follows a drop and an outside move like any plan's, and the app's
    log says once that it follows the order."""
    seed, analysed, path = _small(tmp_path, header={"only_i_plus_one": True})
    said = []
    numbers = M.Numbers(seed.opener, "ja", plan_file=path, log=said.append)
    numbers.load()
    assert numbers.idle(30) and numbers.why() is None, numbers.why()
    assert all(numbers()[1][r["id"]][2] is not None for r in analysed)
    mover = analysed[-1]
    assert mover["tier"] != "now"
    top = min(r["ord"] for r in seed.library.items() if r["tier"] == "now")
    v = numbers.version
    touched = numbers.after_move([mover["id"]], "now")                 # the window's drop: followed at once
    assert mover["id"] in touched and numbers.version == v + 1
    seed.library.commit(items=[{"id": mover["id"], "tier": "now", "ord": top - 1}], order=True)
    numbers.resync()
    assert numbers.idle(30) and numbers.why() is None
    referee = plan_engine.Engine(plan_engine.load(path), [r["id"] for r in analysed], numbers_only=True)
    referee._numbers([(r["id"], r["tier"]) for r in _in_order(seed.library.items())])
    table = numbers()[1]
    assert all(table[r["id"]][2] == referee._n_new[referee._f_of[r["id"]]] for r in analysed)
    assert said == ["N new (ja): follows the order"]
    numbers.close()


def test_a_video_waiting_for_its_subtitle_never_makes_the_numbers_stale(tmp_path):
    """Round 7 review A-3: a video waiting for its subtitle (K5, `availability` "waiting") sits in an analysed tier but
    in no Generate (`Store.schedule`), so it is out of the order the numbers follow — before, one such video made
    *N new* "stale: files came in" for the whole library."""
    seed, analysed, path = _small(tmp_path, drop=1)
    seed.library.commit(items=[{"id": analysed[0]["id"], "availability": "waiting"}], availability=True)
    numbers = M.Numbers(seed.opener, "ja", plan_file=path)
    numbers.load()
    assert numbers.idle(30) and numbers.why() is None, numbers.why()
    assert all(numbers()[1][r["id"]][2] is not None for r in analysed[1:])
    numbers.resync()
    assert numbers.idle(30) and numbers.why() is None
    numbers.close()


def test_the_numbers_log_why_after_their_lock_when_a_move_cant_be_followed(tmp_path):
    """Review A-4: an item the plan doesn't hold comes in: the numbers go (stale), the log says why — written after the
    numbers' lock is let go (a read of the numbers never waits on a file write)."""
    seed, analysed, path = _small(tmp_path)
    held = []
    numbers = M.Numbers(seed.opener, "ja", plan_file=path, log=lambda line: held.append(numbers._lock.locked()))
    numbers.load()
    assert numbers.idle(30) and numbers.why() is None
    seed.library.commit(items=[dict(analysed[0], id=10 ** 6, rel_path="ja/HighPriority/新しい回.srt",
                                    ord=analysed[0]["ord"] - 1)], order=True)
    numbers.resync()
    assert numbers.idle(30) and numbers.why().startswith("stale:")
    assert held == [False, False]
    numbers.close()


def test_an_arrival_dropped_into_now_resyncs_quietly_and_every_row_keeps_its_new_count(tmp_path, capsys):
    """RC captures (Minato, 2026-10-31): a drop from New arrivals into Current printed "the move couldn't be followed:
    item N isn't in the order" — the numbers knew before the move that the plan never counted the arrival, yet asked the
    engine to move it and printed its refusal — and every row lost its *N new* until the Generate after it (the resync
    published None for each). Now: no move asked, no such line, a resync; the plan is stale (said once in the log) and
    every row keeps the last plan's figure until a plan that can be followed is read — in a `Kept` table (U-1: painted
    faded), one version naming only the rows that show a figure."""
    seed, analysed, path = _small(tmp_path)
    said = []
    numbers = M.Numbers(seed.opener, "ja", plan_file=path, log=said.append)
    numbers.load()
    assert numbers.idle(30) and numbers.why() is None
    before = dict(numbers()[1])
    assert all(before[r["id"]][2] is not None for r in analysed)
    arrival = dict(analysed[0], id=10 ** 6, rel_path="ja/HighPriority/新しい回.srt", tier="now",
                   ord=analysed[0]["ord"] - 1)
    seed.library.commit(items=[arrival], order=True)                  # the drop, as the store has it
    v = numbers.version
    assert numbers.after_move([arrival["id"]], "now", before_id=analysed[0]["id"]) == {}
    assert numbers.idle(30) and numbers.why().startswith("stale:")
    assert "isn't in the order" not in capsys.readouterr().out
    assert numbers()[1] == before and isinstance(numbers()[1], M.Kept) and numbers.version == v + 1   # nothing blanked
    assert numbers.changed(v) == {i for i, (_k, _c, n, *_) in before.items() if n is not None}
    assert said == ["N new (ja): follows the order", f"N new (ja): {numbers.why()}"]
    write_plan(path, [arrival["rel_path"]] + [r["rel_path"] for r in analysed], ["now"] + [r["tier"] for r in analysed],
               n_words=400, language="ja")                           # the Generate after the drop
    os.utime(path, ns=(time.time_ns() + 10 ** 9, time.time_ns() + 10 ** 9))
    v = numbers.version
    numbers.resync()
    assert numbers.idle(30) and numbers.why() is None and not isinstance(numbers()[1], M.Kept)      # the fade goes
    assert numbers.changed(v) is not None                     # U-A1: what changed, named — never every row again
    assert all(numbers()[1][i][2] is not None for i in [arrival["id"]] + [r["id"] for r in analysed])
    numbers.close()


def test_a_new_plan_read_stale_keeps_the_last_new_counts_until_one_can_be_followed(tmp_path):
    """The other road to the blink (after Mine): a Generate ends while the library moved on (cards landed, known
    words changed: the caller's check says stale), so its plan can't be followed; the rows keep the last figures —
    never blank between that Generate and the next. A first plan read stale still has none to keep."""
    seed, analysed, path = _small(tmp_path)
    verdict = [None]
    numbers = M.Numbers(seed.opener, "ja", plan_file=path, check=lambda plan, store: verdict[0])
    numbers.load()
    assert numbers.idle(30) and numbers.why() is None
    before = {i: n for i, (_k, _c, n, *_) in numbers()[1].items()}
    verdict[0] = "known words changed"
    write_plan(path, [r["rel_path"] for r in analysed], [r["tier"] for r in analysed], n_words=300, seed=9)
    os.utime(path, ns=(time.time_ns() + 10 ** 9, time.time_ns() + 10 ** 9))
    numbers.resync()
    assert numbers.idle(30) and numbers.why() == "stale: known words changed"
    assert {i: n for i, (_k, _c, n, *_) in numbers()[1].items()} == before and isinstance(numbers()[1], M.Kept)
    numbers.close()
    fresh = M.Numbers(seed.opener, "ja", plan_file=path, check=lambda plan, store: "known words changed")
    fresh.load()
    assert fresh.idle(30) and all(n is None for _k, _c, n, *_ in fresh()[1].values())
    fresh.close()


def test_hover_w_a_titles_words_are_its_rows_new_and_a_stale_plan_keeps_the_last_words_while_its_figures_fade(
        tmp_path):
    """Hover-W: `words(ids)` counts what the row's *N new* counts (the engine the figures come from). A plan that can't
    be followed (the next Generate's, read stale) keeps the last engine's words, marked kept, as the rows keep its
    faded figures; a first plan read stale, or none, has no words (the row shows no figure)."""
    seed, analysed, path = _small(tmp_path)
    verdict = [None]
    numbers = M.Numbers(seed.opener, "ja", plan_file=path, check=lambda plan, store: verdict[0])
    assert numbers.words([r["id"] for r in analysed[:3]]) is None          # not read yet
    numbers.load()
    assert numbers.idle(30) and numbers.why() is None
    table = numbers()[1]
    ids = [r["id"] for r in analysed[:3]]
    got = numbers.words(ids)
    assert len(got.new) == sum(table[i][2] for i in ids) and not got.kept
    assert got.plan == path                    # (data_dir: the store's — the seed's stand-in has none)
    assert sorted(got.rel.values()) == sorted(r["rel_path"] for r in analysed[:3])
    verdict[0] = "known words changed"
    write_plan(path, [r["rel_path"] for r in analysed], [r["tier"] for r in analysed], n_words=300, seed=9)
    os.utime(path, ns=(time.time_ns() + 10 ** 9, time.time_ns() + 10 ** 9))
    numbers.resync()
    assert numbers.idle(30) and numbers.why() == "stale: known words changed"
    kept = numbers.words(ids)
    assert kept.kept and [w.k for w in kept.new] == [w.k for w in got.new] and kept.key == got.key
    numbers.close()
    fresh = M.Numbers(seed.opener, "ja", plan_file=path, check=lambda plan, store: "known words changed")
    fresh.load()
    assert fresh.idle(30) and fresh.words(ids) is None
    fresh.close()
    gone = M.Numbers(seed.opener, "ja", plan_file=str(tmp_path / "none.json.gz"))
    gone.load()
    assert gone.idle(30) and gone.words(ids) is None
    gone.close()


def test_kotoba_k_a_marked_word_leaves_n_new_at_once_and_every_plan_read_after_leaves_it_out(tmp_path):
    """Kotoba-K: `leave_out(words)` takes the marked words out of the rows' *N new* on the numbers' worker — a new
    version naming only the rows that moved, the word card's words with them — and a plan read again (a restart before
    the Generate) leaves out the words marked then (`marked`)."""
    seed, analysed, path = _small(tmp_path)
    marked = set()
    numbers = M.Numbers(seed.opener, "ja", plan_file=path, marked=lambda language: set(marked))
    numbers.load()
    assert numbers.idle(30) and numbers.why() is None
    v0, table0 = numbers()
    eng = numbers._engine
    k = next(k for k in range(eng._n) if eng._first[k] is not None)
    word, item = eng.plan.keys[k][0], eng._ids[eng._first[k]]
    firsts = {}
    for j in range(eng._n):
        if eng.plan.keys[j][0] == word and eng._first[j] is not None:
            firsts[eng._ids[eng._first[j]]] = firsts.get(eng._ids[eng._first[j]], 0) + 1
    ids = [r["id"] for r in analysed]
    assert word in {w.word for w in numbers.words(ids).new}
    numbers.leave_out({word})
    assert numbers.idle(30)
    v1, table1 = numbers()
    assert v1 == v0 + 1 and numbers.changed(v0) == set(firsts)
    assert all(table1[i][2] == table0[i][2] - firsts.get(i, 0) for i in ids)
    assert table1[item][:2] == table0[item][:2]                        # % known stays the plan's until the Generate
    assert word not in {w.word for w in numbers.words(ids).new}
    numbers.leave_out({word})                                         # the same set again: nothing new
    assert numbers.idle(30) and numbers()[0] == v1
    numbers.close()
    marked.add(word)
    again = M.Numbers(seed.opener, "ja", plan_file=path, marked=lambda language: set(marked))
    again.load()
    assert again.idle(30) and again()[1] == table1
    again.leave_out(())                                               # cleared: back to the plan's figures
    assert again.idle(30) and again()[1] == table0
    again.close()


def test_a_plan_missing_a_file_the_library_counts_is_stale(tmp_path):
    seed, analysed, path = _small(tmp_path, drop=1)
    numbers = M.Numbers(seed.opener, "ja", plan_file=path)
    numbers.load()
    assert numbers.idle(30)
    assert numbers.why() == "stale: files came in since the last Generate"
    assert analysed[0]["id"] not in numbers()[1] and numbers()[1][analysed[1]["id"]][2] is None
    numbers.close()


def test_a_plan_from_another_epoch_or_language_or_the_callers_check_is_stale(tmp_path):
    seed, analysed, path = _small(tmp_path, header={"store": {"epoch": 99}})
    numbers = M.Numbers(seed.opener, "ja", plan_file=path)
    numbers.load()
    assert numbers.idle(30) and numbers.why() == "stale: the library was rebuilt since the last Generate"
    numbers.close()
    seed, analysed, path = _small(tmp_path / "zh", language="zh")
    numbers = M.Numbers(seed.opener, "ja", plan_file=path)
    numbers.load()
    assert numbers.idle(30) and numbers.why() == "plan: another language"
    numbers.close()
    seed, analysed, path = _small(tmp_path / "check")
    numbers = M.Numbers(seed.opener, "ja", plan_file=path, check=lambda plan, store: "settings")
    numbers.load()
    assert numbers.idle(30) and numbers.why() == "stale: settings"
    numbers.close()


def test_a_move_to_finished_is_worked_out_again_on_the_worker(tmp_path):
    seed, analysed, path = _small(tmp_path)
    numbers = M.Numbers(seed.opener, "ja", plan_file=path)
    numbers.load()
    assert numbers.idle(30) and numbers.why() is None
    item = analysed[0]["id"]
    v = numbers.version
    seed.library.commit(items=[{"id": item, "tier": "graduated"}], order=True)
    assert numbers.after_move([item], "graduated") == {}
    assert numbers.idle(30)
    assert numbers.version == v + 1 and numbers()[1][item][2] is None
    numbers.close()


def test_a_new_plan_file_is_read_again_on_resync(tmp_path):
    seed, analysed, path = _small(tmp_path)
    numbers = M.Numbers(seed.opener, "ja", plan_file=path)
    numbers.load()
    assert numbers.idle(30)
    loads = numbers.renumbered
    write_plan(path, [r["rel_path"] for r in analysed], [r["tier"] for r in analysed], n_words=300, seed=9)
    os.utime(path, ns=(time.time_ns() + 10 ** 9, time.time_ns() + 10 ** 9))
    numbers.resync()
    assert numbers.idle(30) and numbers.renumbered == loads + 1 and numbers.why() is None
    numbers.close()


def test_the_same_stale_plan_is_not_read_again_on_every_resync(tmp_path, monkeypatch, capsys):
    seed, analysed, path = _small(tmp_path, drop=1)
    loads = []
    real = plan_engine.load
    monkeypatch.setattr(plan_engine, "load", lambda p, **kw: loads.append(p) or real(p, **kw))
    numbers = M.Numbers(seed.opener, "ja", plan_file=path)
    numbers.load()
    numbers.resync()
    numbers.resync()
    assert numbers.idle(30) and numbers.why().startswith("stale") and len(loads) == 1
    numbers.close()
    assert "window-numbers-ja:" not in capsys.readouterr().out      # nothing failed on the worker either


def test_with_no_store_the_numbers_say_so_and_ask_again(tmp_path):
    tmp_path.mkdir(parents=True, exist_ok=True)
    seed = window_seed.build(root=str(tmp_path), mode="json", reason="not ready")
    analysed = _in_order(seed.items)
    path = str(tmp_path / "plan.json.gz")
    write_plan(path, [r["rel_path"] for r in analysed], [r["tier"] for r in analysed], n_words=400)
    numbers = M.Numbers(seed.opener, "ja", plan_file=path)
    numbers.load()
    assert numbers.idle(30) and numbers.why() == "no store: not ready" and numbers()[1] == {}
    seed.library.set_mode("store")
    numbers.resync()
    assert numbers.idle(30) and numbers.why() is None and len(numbers()[1]) == len(analysed)
    numbers.close()



# --- the survivors of the first mutant run, each pinned ------------------------------------------------------------- #
@pytest.fixture
def long_lock_wait(monkeypatch):
    """The store's write lock gives a writer no answer while the event is clear (`asked`: one waits for it): an attempt
    still blocked when its 300 ms pass, however late a loaded machine's timer is."""
    real, answer = ls._WriteLock.acquire, threading.Event()
    answer.set()
    answer.asked = threading.Event()

    def acquire(self, timeout=ls.LOCK_TIMEOUT):
        if not answer.is_set():
            answer.asked.set()
        answer.wait(30)
        return real(self, min(timeout, 1.5))
    monkeypatch.setattr(ls._WriteLock, "acquire", acquire)
    yield answer
    answer.set()


def _second_seen(language):
    data = journal(language)
    return bool(data and len(data["pending"]) == 2 and data["pending"][1].get("seen"))


def test_a_write_still_waiting_at_300_ms_journals_the_queue_then_and_its_items_once_read(lib, make_writer,
                                                                                         long_lock_wait):
    """(M10, M46) The first answer from a busy store comes only after the lock's wait: the queue is journalled at
    300 ms by the attempt's timer, and a command queued during the wait is written again once its items are read."""
    w, heard = make_writer(retry=0.3)
    goal = lib.ids("goal")
    stuck, second = w._stuck, threading.Event()
    w._stuck = lambda cmd: second.wait(30) and stuck(cmd)       # (its timer's call, never before the second is queued)
    holder = LockHolder(lib.db)
    long_lock_wait.clear()
    try:
        w.move([goal[6]], "goal")
        assert long_lock_wait.asked.wait(30)            # (its items are read by then: the next one's aren't)
        w.move([goal[7]], "goal")
        second.set()
        assert h.until(lambda: len(journalled(lib.language)) == 2)      # by the timer: the store hasn't answered yet
        assert journal(lib.language)["pending"][1].get("seen") is None
        long_lock_wait.set()
        assert h.until(lambda: _second_seen(lib.language), seconds=8)
    finally:
        second.set()
        long_lock_wait.set()
        holder.release()
    assert h.until(lambda: len(heard.saved) == 2)


def test_a_busy_store_is_asked_again_every_retry_not_in_a_spin(stub_writer):
    """(M07) The retry's pause holds between two asks: each ask comes at least `retry` after the one before, told by
    the asks' own times, not by how many fit in one second (Flake-F45: a loaded run's first ask and its journal write
    took most of that second, and one ask was counted)."""
    w, heard, store, opener = stub_writer(mode="read-only", reason="busy", retry=0.3, saving_after=5.0)
    asks = []
    attempt = w._attempt
    w._attempt = lambda cmd: asks.append(time.monotonic()) or attempt(cmd)      # (the writer's own clock)
    w.move([1], "goal")
    assert h.until(lambda: len(asks) >= 4)                                      # asked again, again and again
    gaps = [b - a for a, b in zip(asks, asks[1:4])]
    assert min(gaps) >= 0.3 - 0.001, gaps                                       # never sooner than its pause


def test_a_busy_store_asked_again_doesnt_write_the_same_journal_again(stub_writer, monkeypatch):
    """(M45) The journal is written when what it holds changes, not at every retry."""
    writes = []
    real = M._write_json
    monkeypatch.setattr(M, "_write_json", lambda path, data: writes.append(1) or real(path, data))
    w, heard, store, opener = stub_writer(mode="read-only", reason="busy", retry=0.02, saving_after=5.0)
    w.move([1], "goal")
    time.sleep(0.6)
    assert w.attempts >= 5 and len(writes) == 1


def test_a_move_given_while_stuck_is_journalled_before_the_next_retry(stub_writer, tmp_path):
    """(M13) Stuck already: a new command joins the journal at once, not at the next ask. Told by the order of the two
    events — the journal holds the second command while the writer has asked the store once — not by a 1 s bound (it
    failed under a loaded run); the waits' 30 s ceilings only end a stuck test, and the next ask is a minute away until
    the test lets it come."""
    w, heard, store, opener = stub_writer(retry=60.0, saving_after=120.0)
    store.fail["move"] = ls.StoreBusy("busy")
    store.always.add("move")
    path = tmp_path / "window_pending_ja.json"
    w.move([1], "goal")
    # Stuck already as the writer knows it: the journal written AND recorded as holding the first command
    # (`_sync_journal` writes the file, then records it). The file alone left a gap a loaded run's second command
    # landed in: not journalled until the next ask, a minute away
    assert h.until(lambda: path.exists() and w._journalled)
    w.move([2], "goal")
    assert h.until(lambda: len(read_journal(path)["pending"]) == 2)
    assert w.attempts == 1                              # before the next ask, not at it
    store.always.discard("move")
    store.fail.pop("move")
    with w._cond:                                       # the next ask now: both land
        w._retry_at = 0.0
        w._cond.notify_all()
    assert h.until(lambda: len(heard.saved) == 2 and not path.exists())


def test_P2_a_move_given_while_the_first_journal_is_being_written_joins_it_at_once(stub_writer, tmp_path,
                                                                                    monkeypatch):
    """(M13, P-2) The writer writes its first journal, then records what the file holds; a command given in between
    (the file there, the writer not yet stuck as it knows it) joins the journal at once — never at the next ask, here a
    minute away. The command is given on its own thread inside the first write: that moment, every time."""
    real = M._write_json
    given = []

    def write(path, data):
        real(path, data)
        if not given:
            given.append(1)
            t = threading.Thread(target=w.move, args=([2], "goal"))
            t.start()
            t.join()
    monkeypatch.setattr(M, "_write_json", write)
    w, heard, store, opener = stub_writer(retry=60.0, saving_after=120.0)
    store.fail["move"] = ls.StoreBusy("busy")
    store.always.add("move")
    path = tmp_path / "window_pending_ja.json"
    w.move([1], "goal")
    assert h.until(lambda: path.exists() and len((read_journal(path) or {}).get("pending", ())) == 2, seconds=10)
    assert given and w.attempts == 1                    # before the next ask, not at it
    store.always.discard("move")
    store.fail.pop("move")
    with w._cond:                                       # the next ask now: both land
        w._retry_at = 0.0
        w._cond.notify_all()
    assert h.until(lambda: len(heard.saved) == 2 and not path.exists())


def test_a_drag_starting_over_queued_commands_journals_them(stub_writer, tmp_path):
    """(M14) Commands queued behind a slow write when a drag starts wait for the drop: journalled meanwhile."""
    w, heard, store, opener = stub_writer(saving_after=5.0)
    store.gate = threading.Event()
    path = tmp_path / "window_pending_ja.json"
    w.move([1], "goal")
    assert h.until(lambda: w.attempts == 1)
    w.move([2], "goal")
    w.hold()
    store.gate.set()
    assert h.until(lambda: heard.saved)
    assert h.until(lambda: path.exists())
    assert [e["ids"] for e in read_journal(path)["pending"]] == [[2]]
    w.release()
    assert h.until(lambda: len(heard.saved) == 2 and not path.exists())


def test_ctrl_z_undoes_the_newest_change(lib, make_writer):
    """(M27) Two drops, one Ctrl+Z: the second is taken back, the first stays."""
    w, heard = make_writer()
    goal = lib.ids("goal")
    a, b = goal[5], goal[8]
    w.move([a], "goal", before_id=goal[0])
    w.move([b], "goal", before_id=a)
    w.undo()
    assert h.until(lambda: heard.undone)
    assert lib.ids("goal")[0] == a and heard.undone[0][0] is heard.saved[1][0]


def test_a_saving_timer_that_fires_after_its_command_landed_marks_nothing(stub_writer):
    """(M33) The 300 ms timer races the write: a command already landed never turns *saving…* on."""
    w, heard, store, opener = stub_writer()
    w._stuck({"seq": 999, "op": "move", "ids": [1]})
    assert heard.saving == [] and w._saving is False


def test_resync_after_the_windows_own_move_works_nothing_out_again(tmp_path):
    """(M42) The store caught up with a drop the engine already followed: no full pass."""
    seed, analysed, path = _small(tmp_path)
    numbers = M.Numbers(seed.opener, "ja", plan_file=path)
    numbers.load()
    assert numbers.idle(30) and numbers.why() is None
    passes = numbers.renumbered
    goal = [r for r in analysed if r["tier"] == "goal"]
    now = sorted((r for r in seed.library.items() if r["tier"] == "now"), key=lambda r: (r["ord"], r["id"]))
    assert numbers.after_move([goal[-1]["id"]], "now")
    seed.library.commit(items=[{"id": goal[-1]["id"], "tier": "now", "ord": now[0]["ord"] - 1}], order=True)
    numbers.resync()
    assert numbers.idle(30) and numbers.renumbered == passes
    numbers.close()


def _goal_to_now_top(seed, analysed):
    """(item, the store's write that puts it at NOW's top): a Goal item moved to Up next."""
    goal = [r for r in analysed if r["tier"] == "goal"]
    now = sorted((r for r in seed.library.items() if r["tier"] == "now"), key=lambda r: (r["ord"], r["id"]))
    item = goal[-1]["id"]
    return item, lambda: seed.library.commit(items=[{"id": item, "tier": "now", "ord": now[0]["ord"] - 1}], order=True)


def test_a_resync_asked_while_a_followed_move_is_on_its_way_waits_for_it_and_works_nothing_out_again(tmp_path):
    """(Up next at 20,000 files, the probes' rare full re-plan.) The reader asks the numbers again after every write,
    so a resync from the last move can run after the writer's `after_move` for the next one and before that write
    lands: it found the store a move behind, worked the old order out again (12 ms of the worker's time at 20k, the
    window's thread waiting for Python's lock), then the new one once more after the write. A move on its way is waited
    for: no full pass at all, and the figures stay the move's."""
    seed, analysed, path = _small(tmp_path)
    numbers = M.Numbers(seed.opener, "ja", plan_file=path)
    numbers.load()
    assert numbers.idle(30) and numbers.why() is None
    passes = numbers.renumbered
    item, write = _goal_to_now_top(seed, analysed)
    landing = {}
    assert numbers.after_move([item], "now", landing=landing) and landing.get("numbers_ahead")
    moved = dict(numbers()[1])
    numbers.resync()                                   # the last write's resync: the store a move behind
    assert numbers.idle(30) and numbers.renumbered == passes
    write()
    numbers.landed()
    numbers.resync()                                   # this write's
    assert numbers.idle(30) and numbers.renumbered == passes and numbers()[1] == moved and numbers.why() is None
    numbers.close()


def test_a_resync_put_off_for_a_move_on_its_way_still_follows_another_programs_write(tmp_path):
    """A resync waited for the window's move: once that lands, it runs — another program's write that came meanwhile
    is worked out (never lost by the wait), and a resync with nothing written since reads no order at all."""
    seed, analysed, path = _small(tmp_path)
    numbers = M.Numbers(seed.opener, "ja", plan_file=path)
    numbers.load()
    assert numbers.idle(30)
    passes = numbers.renumbered
    item, write = _goal_to_now_top(seed, analysed)
    landing = {}
    numbers.after_move([item], "now", landing=landing)
    soon = sorted((r for r in seed.library.items() if r["tier"] == "soon"), key=lambda r: (r["ord"], r["id"]))
    other = soon[-1]["id"]                             # another program: Soon's last to Goal's top
    goal_top = min(r["ord"] for r in seed.library.items() if r["tier"] == "goal")
    seed.library.commit(items=[{"id": other, "tier": "goal", "ord": goal_top - 1}], order=True)
    numbers.resync()
    assert numbers.idle(30) and numbers.renumbered == passes          # put off: the window's move is on its way
    write()
    numbers.landed()                                   # (the reader's resync for it not even asked: the put-off one runs)
    assert numbers.idle(30) and numbers.renumbered == passes + 1
    reads = []
    real = numbers._order
    numbers._order = lambda store: reads.append(1) or real(store)
    numbers.resync()
    assert numbers.idle(30) and reads == [] and numbers.renumbered == passes + 1
    numbers.close()


def test_a_move_followed_while_a_resync_reads_the_order_is_never_worked_back(tmp_path):
    """The writer follows a move while the worker is reading the store's order (the read a move behind): that read is
    thrown away and the order read again once the move lands — never the engine worked back to the old order."""
    seed, analysed, path = _small(tmp_path)
    numbers = M.Numbers(seed.opener, "ja", plan_file=path)
    numbers.load()
    assert numbers.idle(30)
    passes = numbers.renumbered
    item, write = _goal_to_now_top(seed, analysed)
    real = numbers._order
    landing = {}

    def order(store):
        out = real(store)
        if not landing:
            numbers.after_move([item], "now", landing=landing)     # (the writer's thread, mid-read)
        return out
    numbers._order = order
    seed.library.commit(items=[], order=True)          # something written: the read isn't skipped
    numbers.resync()
    assert numbers.idle(30) and numbers.renumbered == passes and landing.get("numbers_ahead")
    moved = dict(numbers()[1])
    write()
    numbers.landed()
    numbers.resync()
    assert numbers.idle(30) and numbers.renumbered == passes and numbers()[1] == moved
    numbers.close()


def test_a_nudge_written_while_a_resync_reads_the_order_is_never_worked_out_whole(tmp_path):
    """(Up next 2) A nudge's write lands while the worker reads the store's order (its read sees the nudge, the engine
    not yet: the writer follows it from the store's result after the write): the resync puts itself off for the move on
    its way (`expect`), and the follow and its landing leave nothing to work out — no full pass."""
    seed, analysed, path = _small(tmp_path)
    numbers = M.Numbers(seed.opener, "ja", plan_file=path)
    numbers.load()
    assert numbers.idle(30)
    passes = numbers.renumbered
    item, write = _goal_to_now_top(seed, analysed)
    real = numbers._order
    landing = {}

    def order(store):
        if not landing:
            numbers.expect(landing)                    # (the writer's thread: told before its write ...)
            write()                                    # (... and the write landing mid-read)
        return real(store)
    numbers._order = order
    seed.library.commit(items=[], order=True)          # something written: the read isn't skipped
    numbers.resync()
    assert numbers.idle(30) and numbers.renumbered == passes and landing.get("numbers_ahead")
    numbers._order = real
    numbers.after_move([item], "now")                  # the writer's follow, from where the store put it
    numbers.landed()
    numbers.resync()
    assert numbers.idle(30) and numbers.renumbered == passes
    numbers.close()


def test_changed_across_a_whole_new_table_is_unknown(tmp_path):
    """(M47) A version that replaced every figure (a load) can't be read as a set of ids."""
    seed, analysed, path = _small(tmp_path)
    numbers = M.Numbers(seed.opener, "ja", plan_file=path)
    numbers.load()
    assert numbers.idle(30) and numbers.version == 1
    goal = [r for r in analysed if r["tier"] == "goal"]
    touched = numbers.after_move([goal[-1]["id"]], "now")
    assert numbers.changed(1) == set(touched) and numbers.changed(0) is None
    numbers.close()


def test_nothing_is_journalled_over_a_crashs_journal_before_it_is_read(stub_writer, tmp_path):
    """(M38's ground) A replay asked for: the old journal is read before any write could replace it."""
    w, heard, store, opener = stub_writer()
    path = tmp_path / "window_pending_ja.json"
    path.write_text(json.dumps({"version": M.JOURNAL_VERSION, "pending": [{"op": "move", "ids": [7], "tier": "goal"}]}),
                    "utf-8")
    w._replay_due = True
    w._sync_journal(everything=True)                    # e.g. the quit, or a timer, before the thread read it
    assert read_journal(path)["pending"][0]["ids"] == [7]
    with w._cond:
        w._cond.notify_all()
    assert h.until(lambda: store.calls and store.calls[0][1] == [7])


# --- W3.1a: the words, Goal's end, Finished's cards, an Explorer drop, the verdict, one opener ------------------- #
def test_the_writer_takes_its_words_from_the_window_and_holds_none_itself():
    """moves.py keeps no user string (the window's `strings.MOVE_WORDS`): a writer without every word refuses to start,
    so no note can ever show a bare key."""
    opener = StubOpener(StubStore())
    with pytest.raises(ValueError):
        M.Writer(opener, "ja")
    with pytest.raises(ValueError):
        M.Writer(opener, "ja", words={k: v for k, v in WORDS.items() if k != "cant_undo"})
    assert set(M.WORDS) <= set(WORDS) and not hasattr(M, "STRINGS")
    import ast
    with open(M.__file__, encoding="utf-8") as f:
        tree = ast.parse(f.read())
    docs = {id(n.body[0].value) for n in ast.walk(tree) if isinstance(n, (ast.Module, ast.FunctionDef, ast.ClassDef))
            and n.body and isinstance(n.body[0], ast.Expr) and isinstance(n.body[0].value, ast.Constant)}
    literals = [n.value for n in ast.walk(tree) if isinstance(n, ast.Constant) and isinstance(n.value, str)
                and id(n) not in docs]
    pieces = [p.strip() for text in WORDS.values() for p in text.replace("}", "{").split("{")[::2] if len(p) > 8]
    assert pieces and not [s for s in literals for p in pieces if p in s]      # none in its code (its docs may cite one)


def _empty_goal(lib, keep=()):
    """Goal holding only `keep`: every other Goal item moved to Soon by another program."""
    rest = [i for i in lib.ids("goal") if i not in keep]
    if rest:
        lib.store.move(rest, "soon")


def test_a_drop_on_the_goal_well_goes_to_the_end_of_goal_and_undoes(lib, make_writer):
    w, heard = make_writer()
    goal, now = lib.ids("goal"), lib.ids("now")
    w.move([now[0]], "goal", end=True, label="to Goal")
    assert h.until(lambda: heard.saved)
    assert lib.ids("goal") == goal + [now[0]] and heard.notes == [] and heard.saved[0][1] == "to Goal"
    w.undo()
    assert h.until(lambda: heard.undone)
    assert lib.ids("goal") == goal and lib.ids("now")[0] == now[0]


def test_a_drop_on_an_empty_goal_well_lands_as_its_only_item(lib, make_writer):
    _empty_goal(lib)
    w, heard = make_writer()
    now = lib.ids("now")
    w.move([now[1]], "goal", end=True)
    assert h.until(lambda: heard.saved)
    assert lib.ids("goal") == [now[1]] and heard.notes == []


def test_a_goal_drop_with_goals_last_item_among_the_dragged_lands_them_together_at_the_end(lib, make_writer):
    """Goal's end is its last item the drop doesn't move: never one of the dragged themselves (the store refuses an
    anchor inside the block, and the drop would be lost)."""
    w, heard = make_writer()
    goal, now = lib.ids("goal"), lib.ids("now")
    w.move([now[0], goal[-1]], "goal", end=True)
    assert h.until(lambda: heard.saved)
    assert lib.ids("goal")[-3:] == [goal[-2], now[0], goal[-1]] and heard.notes == []


def test_a_goal_drop_of_what_goal_already_holds_alone_changes_nothing(lib, make_writer):
    """Goal holding only the moved items: their end is where they are — nothing written, the window reads again."""
    goal = lib.ids("goal")
    _empty_goal(lib, keep=goal[:2])
    w, heard = make_writer()
    w.move(goal[:2], "goal", end=True)
    assert h.until(lambda: heard.rereads == 1)
    assert heard.saved == [] and lib.ids("goal") == goal[:2] and heard.notes == []


def test_a_queued_goal_drop_lands_after_what_another_program_added_to_goal_meanwhile(lib, make_writer):
    """The end is read when the write lands, never when the drop was given (E5: a queued write outlives the window's
    copy) — so the item lands after the one another program appended while it waited."""
    w, heard = make_writer()
    goal, now = lib.ids("goal"), lib.ids("now")
    w.hold()
    w.move([now[0]], "goal", end=True)
    lib.store.move([now[2]], "goal", after_id=goal[-1])     # another program appends to Goal meanwhile
    w.release()
    assert h.until(lambda: heard.saved)
    assert lib.ids("goal")[-2:] == [now[2], now[0]] and heard.notes == []


def test_a_goal_drop_replayed_after_a_crash_goes_to_goals_end_as_it_is_then(lib, make_writer, short_lock_wait):
    w, heard = make_writer()
    goal, now = lib.ids("goal"), lib.ids("now")
    holder = LockHolder(lib.db)
    w.move([now[0]], "goal", end=True)
    assert h.until(lambda: journalled(lib.language) == [("move", [now[0]])])
    assert journal(lib.language)["pending"][0]["end"] is True
    w._abandon()                                        # the crash
    holder.release()
    lib.store.move([now[3]], "goal", after_id=goal[-1])     # Goal's end moved before the next start
    w2, heard2 = make_writer()
    assert w2.replay()
    assert h.until(lambda: journal(lib.language) is None)
    assert h.until(lambda: lib.ids("goal")[-2:] == [now[3], now[0]])
    assert heard2.notes == []


def test_a_goal_end_that_moves_between_the_read_and_the_write_is_read_again(stub_writer):
    """(The store's ValueError) The end left Goal between the writer reading it and writing: Goal's end as it is then,
    with no "spot changed" note."""
    w, heard, store, _opener = stub_writer()
    ends = [[1, 2, 3], [1, 2]]
    store.ids = lambda tier: ends.pop(0) if ends else [1, 2]
    store.fail["move"] = ValueError("the anchor is not in that tier")
    w.move([9], "goal", end=True)
    assert h.until(lambda: heard.saved)
    assert [c[4] for c in store.calls] == [3, 2] and heard.notes == []


def test_the_numbers_follow_a_goal_drop_to_goals_end_and_again_if_the_end_moved(stub_writer):
    numbers = Recorder()
    w, heard, store, _opener = stub_writer(numbers=numbers)
    store.ids = lambda tier: [4, 6]
    w.move([9], "goal", end=True)
    assert h.until(lambda: heard.saved)
    assert numbers.moves == [([9], "goal", None, 6)] and numbers.resyncs == 0
    ends = [[4, 6], [4]]
    store.ids = lambda tier: ends.pop(0) if ends else [4]
    store.fail["move"] = ValueError("the anchor is not in that tier")
    w.move([8], "goal", end=True)
    assert h.until(lambda: len(heard.saved) == 2)
    assert numbers.moves[-1] == ([8], "goal", None, 6) and numbers.resyncs == 1   # the end it landed after: 4


def _learning(lib, item_id):
    row = lib.store.item(item_id)
    return row["in_learning_order"], row["pinned"]


def test_finished_with_its_cards_kept_moves_it_to_finished_and_leaves_its_cards(lib, make_writer):
    w, heard = make_writer()
    now = lib.ids("now")
    lib.store.pin([now[0]])
    w.set_finished([now[0]], keep_cards=True, label="finished")
    assert h.until(lambda: heard.saved)
    assert lib.store.place_of(now[0])[0] == "graduated"
    assert _learning(lib, now[0])[0] == 1 and _learning(lib, now[0])[1] is not None
    assert heard.saved[0][0].kind == "finish" and heard.saved[0][1] == "finished"


def test_taking_a_finished_items_new_cards_out_ends_its_place_in_the_learning_order_and_undoes(lib, make_writer):
    """The Finished toast's *Take its new cards out*, after the drop already finished it: only its cards' choice is
    written — and its Undo puts them back and says so (never *Can't undo*)."""
    w, heard = make_writer()
    now = lib.ids("now")
    lib.store.pin([now[1]])
    w.set_tier([now[1]], "graduated")                    # the drop on the Finished well
    w.set_finished([now[1]], keep_cards=False)           # then the toast's choice
    assert h.until(lambda: len(heard.saved) == 2)
    assert lib.store.place_of(now[1])[0] == "graduated" and _learning(lib, now[1]) == (0, None)
    w.undo(heard.saved[1][0], label="cards back")
    assert h.until(lambda: heard.undone)
    assert heard.notes == [] and heard.undone[0][1] == "cards back"
    assert _learning(lib, now[1])[0] == 1 and _learning(lib, now[1])[1] is not None
    assert lib.store.place_of(now[1])[0] == "graduated"


def test_finished_with_its_cards_taken_out_in_one_command_undoes_whole(lib, make_writer):
    w, heard = make_writer()
    now = lib.ids("now")
    w.set_finished([now[2]], keep_cards=False)
    assert h.until(lambda: heard.saved)
    assert lib.store.place_of(now[2])[0] == "graduated" and _learning(lib, now[2])[0] == 0
    w.undo()
    assert h.until(lambda: heard.undone)
    assert heard.notes == [] and lib.store.place_of(now[2])[0] in ("now", "soon") and _learning(lib, now[2])[0] == 1


def test_undoing_cards_taken_out_that_were_put_back_meanwhile_says_cant_undo(lib, make_writer):
    w, heard = make_writer()
    now = lib.ids("now")
    lib.store.pin([now[1]])
    w.set_tier([now[1]], "graduated")
    w.set_finished([now[1]], keep_cards=False)
    assert h.until(lambda: len(heard.saved) == 2)
    lib.store.undo(heard.saved[1][0])                   # another window put its cards back already
    version = lib.store.versions()["state_version"]
    w.undo(heard.saved[1][0])
    assert h.until(lambda: heard.notes)
    assert heard.notes == [WORDS["cant_undo"]] and heard.undone == []
    assert lib.store.versions()["state_version"] == version          # nothing written


def test_undoing_cards_taken_out_with_one_of_its_values_changed_since_puts_the_rest_back(lib, make_writer):
    """The value check: the pin someone set again stays; the learning order comes back — an undo, never *Can't undo*."""
    w, heard = make_writer()
    now = lib.ids("now")
    lib.store.pin([now[1]])
    w.set_tier([now[1]], "graduated")
    w.set_finished([now[1]], keep_cards=False)
    assert h.until(lambda: len(heard.saved) == 2)
    lib.store.pin([now[1]])                             # pinned again meanwhile
    pinned = _learning(lib, now[1])[1]
    w.undo(heard.saved[1][0])
    assert h.until(lambda: heard.undone)
    assert heard.notes == [] and _learning(lib, now[1]) == (1, pinned)


def test_a_finish_given_while_the_store_is_busy_is_journalled_with_its_cards_choice(lib, make_writer,
                                                                                   short_lock_wait):
    w, heard = make_writer()
    now = lib.ids("now")
    holder = LockHolder(lib.db)
    try:
        w.set_finished([now[0]], keep_cards=False)
        assert h.until(lambda: journalled(lib.language) == [("finish", [now[0]])])
        assert journal(lib.language)["pending"][0]["keep_cards"] is False
    finally:
        holder.release()
    assert h.until(lambda: heard.saved)
    assert _learning(lib, now[0])[0] == 0 and journal(lib.language) is None


def test_a_finish_replayed_after_a_crash_keeps_its_cards_choice(lib, make_writer, short_lock_wait):
    w, heard = make_writer()
    now = lib.ids("now")
    holder = LockHolder(lib.db)
    w.set_finished([now[0]], keep_cards=False)
    assert h.until(lambda: journalled(lib.language) == [("finish", [now[0]])])
    w._abandon()
    holder.release()
    w2, heard2 = make_writer()
    assert w2.replay()
    assert h.until(lambda: journal(lib.language) is None)
    assert h.until(lambda: lib.store.place_of(now[0])[0] == "graduated")
    assert _learning(lib, now[0])[0] == 0 and heard2.notes == []


# an Explorer drop ----------------------------------------------------------------------------------------------- #
_DROPPED = {"ja": "ドロップ_第1話.txt", "zh": "拖放_第1集.txt"}


def _outside_file(folder, language, extra=""):
    """A real text file from tests/Test Resources, outside the library (as Windows Explorer drags it in)."""
    with open(os.path.join(h.RESOURCES, language, h.LIBRARY[language][0]), encoding="utf-8") as f:
        text = f.read()
    os.makedirs(folder, exist_ok=True)
    path = os.path.join(folder, _DROPPED[language])
    with open(path, "w", encoding="utf-8") as f:
        f.write(text + extra)
    return path


def _in_folder(lib, folder):
    base = os.path.splitext(_DROPPED[lib.language])[0]
    where = os.path.join(lib.data_dir, folder)
    return sorted(n for n in os.listdir(where) if n.startswith(base)) if os.path.isdir(where) else []


def test_an_explorer_drop_copies_the_file_into_the_content_folder_and_places_it_at_the_drop(lib, make_writer,
                                                                                            tmp_path):
    w, heard = make_writer()
    now = lib.ids("now")
    src = _outside_file(tmp_path / "Explorer", lib.language)
    w.insert_at([src], "now", before_id=now[1], label="added")
    assert h.until(lambda: heard.saved)
    change, label = heard.saved[0]
    assert label == "added" and len(change.added) == 1 and heard.notes == []
    new = change.added[0]
    assert lib.ids("now")[:3] == [now[0], new, now[1]]
    assert lib.store.item(new)["rel_path"] == f"{_library_show(lib.language)}/{_DROPPED[lib.language]}"
    assert _in_folder(lib, _library_show(lib.language)) == [_DROPPED[lib.language]] and os.path.isfile(src)
    assert journal(lib.language) is None                # never journalled


def test_an_explorer_drop_after_a_soon_row_lands_after_it_in_the_content_folder(lib, make_writer, tmp_path):
    w, heard = make_writer()
    soon = lib.ids("soon")
    w.insert_at([_outside_file(tmp_path / "Explorer", lib.language)], "soon", after_id=soon[2])
    assert h.until(lambda: heard.saved)
    new = heard.saved[0][0].added[0]
    assert lib.ids("soon")[3] == new and lib.store.item(new)["rel_path"].startswith(_library_show(lib.language) + "/")


def test_an_explorer_drop_at_no_row_goes_to_the_top_of_its_tier_without_a_note(lib, make_writer, tmp_path):
    w, heard = make_writer()
    w.insert_at([_outside_file(tmp_path / "Explorer", lib.language)], "now")
    assert h.until(lambda: heard.saved)
    assert lib.ids("now")[0] == heard.saved[0][0].added[0] and heard.notes == []


def test_an_explorer_drop_never_copies_over_a_file(lib, make_writer, tmp_path):
    """An identical file already there is that file (left where it is, reported); another of the same name comes in
    as `name (2)` — never over the one the learner has."""
    w, heard = make_writer()
    now = lib.ids("now")
    same = _outside_file(tmp_path / "Explorer", lib.language)
    w.insert_at([same], "now", before_id=now[0])
    assert h.until(lambda: heard.saved)
    first = heard.saved[0][0].added[0]
    rereads = heard.rereads
    w.insert_at([same], "now", before_id=now[0])         # the same file again: already in the library (AD-9)
    assert h.until(lambda: heard.rereads > rereads)      # the window drops its ghost row …
    assert len(heard.saved) == 1 and list(w._undo) == [heard.saved[0][0]]  # … and nothing joins the Undo stack
    assert lib.ids("now").count(first) == 1 and _in_folder(lib, _library_show(lib.language)) == [_DROPPED[lib.language]]
    differing = _outside_file(tmp_path / "Explorer2", lib.language, extra="\n")
    w.insert_at([differing], "now", before_id=now[0])
    assert h.until(lambda: len(heard.saved) == 2)
    base, ext = os.path.splitext(_DROPPED[lib.language])
    assert _in_folder(lib, _library_show(lib.language)) == sorted([_DROPPED[lib.language], f"{base} (2){ext}"])
    assert lib.store.item(heard.saved[1][0].added[0])["rel_path"] == f"{_library_show(lib.language)}/{base} (2){ext}"


def test_an_explorer_drop_of_a_file_in_the_library_folder_places_it_without_a_copy(lib, make_writer):
    w, heard = make_writer()
    inside = os.path.join(lib.data_dir, "LowPriority", _DROPPED[lib.language])
    with open(os.path.join(h.RESOURCES, lib.language, h.LIBRARY[lib.language][0]), encoding="utf-8") as f:
        text = f.read()
    with open(inside, "w", encoding="utf-8") as f:
        f.write(text)
    soon = lib.ids("soon")
    w.insert_at([inside], "soon", before_id=soon[0])
    assert h.until(lambda: lib.ids("soon")[0] not in soon)
    new = lib.ids("soon")[0]
    assert lib.store.item(new)["rel_path"] == f"LowPriority/{_DROPPED[lib.language]}"
    assert _in_folder(lib, "LowPriority") == [_DROPPED[lib.language]]
    # (AD-9 / AD-10) nothing it copied, so nothing its Undo could take back for good: removing the row of a file
    # in a tier's folder would come undone at the next disk sync — the drop never joins the Undo stack
    assert h.until(lambda: heard.rereads) and heard.saved == [] and not w.can_undo()


# --- SRC K3: never a duplicate; new copies in the content folder ------------------------------------------------ #
def _library_show(language):
    """The folder a loose drop of `_DROPPED` is copied into: its show, read from its name (K4's `show_of_name`)."""
    return f"{ls.CONTENT_FOLDER}/{ls.show_of_name(_DROPPED[language])}"


def test_K3_a_drop_of_a_file_already_in_the_library_adds_nothing_and_names_the_item(lib, make_writer, tmp_path):
    """The same bytes as an item's file (dragged in again from elsewhere, under another name): not copied, not added,
    and the note names the item — never a silent nothing, never a second item for one episode (SRC-7)."""
    w, heard = make_writer()
    now = lib.ids("now")
    item = lib.store.item(now[0])
    outside = tmp_path / "Explorer" / "renamed copy.srt"
    os.makedirs(outside.parent)
    with open(os.path.join(lib.data_dir, *item["rel_path"].split("/")), "rb") as f, open(outside, "wb") as g:
        g.write(f.read())
    count = sum(len(lib.ids(t)) for t in ("now", "soon", "goal", "arrivals"))
    title = lib.store.conn.execute("SELECT w.title FROM items i JOIN works w ON w.id = i.work_id WHERE i.id = ?",
                                   (now[0],)).fetchone()[0]
    w.insert_at([str(outside)], "now", before_id=now[1])
    assert h.until(lambda: heard.notes)
    assert heard.notes == [WORDS["already_in"].format(titles=title)] and heard.saved == [] and not w.can_undo()
    assert sum(len(lib.ids(t)) for t in ("now", "soon", "goal", "arrivals")) == count and lib.ids("now") == now
    assert not os.path.exists(os.path.join(lib.data_dir, ls.CONTENT_FOLDER))          # nothing copied
    # one of two: the new file comes in, the one already in is named
    new = _outside_file(tmp_path / "Explorer2", lib.language)
    w.insert_at([str(outside), new], "now", before_id=now[1])
    assert h.until(lambda: heard.saved)
    assert len(heard.saved[0][0].added) == 1 and heard.notes[-1] == WORDS["already_in"].format(titles=title)


def test_K3_a_new_drop_is_copied_into_the_content_folder_at_the_same_place(lib, make_writer, tmp_path):
    """A library with no sources: a new file's place is the drop's (the store's command), as before; only its folder
    is `Library/<show>/` instead of the tier's."""
    w, heard = make_writer()
    soon = lib.ids("soon")
    w.insert_at([_outside_file(tmp_path / "Explorer", lib.language)], "soon", after_id=soon[2])
    assert h.until(lambda: heard.saved)
    new = heard.saved[0][0].added[0]
    assert lib.ids("soon")[3] == new and heard.notes == []
    assert lib.store.item(new)["rel_path"] == f"{_library_show(lib.language)}/{_DROPPED[lib.language]}"
    assert _in_folder(lib, "LowPriority") == [] and _in_folder(lib, "HighPriority") == []
    assert lib.store.sync_disk() is None                                              # the sync knows it


def test_K3_a_drop_of_a_file_already_in_the_content_folder_places_it_without_a_copy(lib, make_writer):
    """A file that sits in `Library` already (a copy no item holds yet) is left where it is, as a tier folder's is."""
    w, heard = make_writer()
    inside = os.path.join(lib.data_dir, ls.CONTENT_FOLDER, "別の棚", _DROPPED[lib.language])
    os.makedirs(os.path.dirname(inside))
    with open(os.path.join(h.RESOURCES, lib.language, h.LIBRARY[lib.language][0]), encoding="utf-8") as f:
        text = f.read()
    with open(inside, "w", encoding="utf-8") as f:
        f.write(text + " 別の棚")
    now = lib.ids("now")
    w.insert_at([inside], "now", before_id=now[0])
    assert h.until(lambda: lib.ids("now")[0] not in now)
    assert lib.store.item(lib.ids("now")[0])["rel_path"] == f"{ls.CONTENT_FOLDER}/別の棚/{_DROPPED[lib.language]}"
    assert not os.path.exists(os.path.join(lib.data_dir, _library_show(lib.language)))


def test_K3_plus_adds_show_folder_in_a_tier_becomes_the_same_shows_folder_in_the_content_folder(lib, make_writer,
                                                                                                 tmp_path):
    """+ Add names a 2.x show's folder (`HighPriority/<show>`): the copy goes to `Library/<show>/`, one title with it
    (the store groups the two folders as one show), at the drop's place."""
    w, heard = make_writer()
    now = lib.ids("now")
    show_rel = lib.store.item(now[0])["rel_path"].rsplit("/", 1)[0]
    work = lib.store.item(now[0])["work_id"]
    w.insert_at([_outside_file(tmp_path / "Explorer", lib.language)], "now", after_id=now[0], into=show_rel)
    assert h.until(lambda: heard.saved)
    new = heard.saved[0][0].added[0]
    show = show_rel.split("/", 1)[1]
    assert lib.store.item(new)["rel_path"] == f"{ls.CONTENT_FOLDER}/{show}/{_DROPPED[lib.language]}"
    assert lib.ids("now")[1] == new and lib.store.item(new)["work_id"] == work


def _episode_only(folder, name, language, extra):
    """A file dragged from a shell folder whose name gives no show (`01.srt`, `第1話.srt`): real text, its own ending."""
    os.makedirs(folder, exist_ok=True)
    path = os.path.join(folder, name)
    with open(os.path.join(h.RESOURCES, language, h.LIBRARY[language][0]), encoding="utf-8") as f:
        text = f.read()
    with open(path, "w", encoding="utf-8") as g:
        g.write(text + extra)
    return path


@pytest.mark.parametrize("name", ("01.srt", "第1話.srt"))
def test_K3_R5_a_loose_drop_whose_name_gives_no_show_is_never_filed_under_its_folders_name(lib, make_writer, tmp_path,
                                                                                         name):
    """R5: `01.srt` dragged from Downloads goes loose into `Library/` itself, never `Library/Downloads/`; a second
    `01.srt` from another folder is `01 (2).srt` there, and each is a title of its own (K4) — never one title named
    after the folder they came from."""
    w, heard = make_writer()
    now = lib.ids("now")
    a = _episode_only(tmp_path / "Downloads", name, lib.language, " 一つ目")
    b = _episode_only(tmp_path / "Desktop", name, lib.language, " 二つ目")
    w.insert_at([a], "now", before_id=now[0])
    assert h.until(lambda: len(heard.saved) == 1)
    w.insert_at([b], "now", before_id=now[0])
    assert h.until(lambda: len(heard.saved) == 2)
    first, second = heard.saved[0][0].added[0], heard.saved[1][0].added[0]
    stem, ext = os.path.splitext(name)
    assert lib.store.item(first)["rel_path"] == f"{ls.CONTENT_FOLDER}/{name}"
    assert lib.store.item(second)["rel_path"] == f"{ls.CONTENT_FOLDER}/{stem} (2){ext}"
    assert not os.path.exists(os.path.join(lib.data_dir, ls.CONTENT_FOLDER, "Downloads"))
    assert lib.store.item(first)["work_id"] != lib.store.item(second)["work_id"]
    assert lib.store.sync_disk() is None


def test_K3_N3_a_drop_of_an_untracked_file_in_a_walked_folder_with_an_items_bytes_adds_nothing(lib, make_writer,
                                                                                              tmp_path):
    """N3: a file under a folder the sync walks that is no item's (hato's kept-out file, an unused copy) but holds an
    item's bytes is that item: not added, named in the note. An item's own file dragged from Explorer is never its own
    twin: no note for it (the store leaves it where it is, as before)."""
    w, heard = make_writer()
    now = lib.ids("now")
    item = lib.store.item(now[0])
    kept_out = os.path.join(lib.data_dir, "LowPriority", "kept out copy.srt")
    with open(os.path.join(lib.data_dir, *item["rel_path"].split("/")), "rb") as f, open(kept_out, "wb") as g:
        g.write(f.read())
    title = lib.store.conn.execute("SELECT w.title FROM items i JOIN works w ON w.id = i.work_id WHERE i.id = ?",
                                   (now[0],)).fetchone()[0]
    w.insert_at([kept_out], "now", before_id=now[1])
    assert h.until(lambda: heard.notes)
    assert heard.notes == [WORDS["already_in"].format(titles=title)] and heard.saved == []
    assert lib.store.item_id(ls.library_rel(lib.data_dir, kept_out)) is None and os.path.isfile(kept_out)
    own = os.path.join(lib.data_dir, *lib.store.item(now[2])["rel_path"].split("/"))       # never its own twin
    w.insert_at([own, _outside_file(tmp_path / "Explorer", lib.language)], "now", before_id=now[0])
    assert h.until(lambda: heard.saved)
    assert len(heard.saved[0][0].added) == 1 and heard.notes == [WORDS["already_in"].format(titles=title)]
    assert lib.store.item(now[2]) is not None


def test_K3_N4_two_files_with_the_same_bytes_in_one_drop_come_in_once(lib, make_writer, tmp_path):
    """N4: the same file twice in one drop (from two folders): one copy, one item; the other named as already in."""
    w, heard = make_writer()
    a = _outside_file(tmp_path / "Explorer", lib.language)
    b = os.path.join(str(tmp_path / "Explorer2"), "同じ中身.txt")
    os.makedirs(os.path.dirname(b))
    with open(a, "rb") as f, open(b, "wb") as g:
        g.write(f.read())
    w.insert_at([a, b], "now", before_id=lib.ids("now")[0])
    assert h.until(lambda: heard.saved)
    assert len(heard.saved[0][0].added) == 1
    assert heard.notes == [WORDS["already_in"].format(titles=_DROPPED[lib.language])]
    assert _in_folder(lib, _library_show(lib.language)) == [_DROPPED[lib.language]]


def test_AD10_undoing_a_drop_takes_out_only_the_rows_of_the_files_it_copied(lib, make_writer, tmp_path):
    """A drop of an outside file and a file already in a tier's folder: its Undo trashes the copy and takes its row
    out; the learner's own file keeps its file and its row (a sync would only add it back)."""
    w, heard = make_writer()
    inside = os.path.join(lib.data_dir, "LowPriority", "既に_" + _DROPPED[lib.language])
    with open(os.path.join(h.RESOURCES, lib.language, h.LIBRARY[lib.language][0]), encoding="utf-8") as f:
        text = f.read()
    with open(inside, "w", encoding="utf-8") as f:
        f.write(text)
    now = lib.ids("now")
    w.insert_at([_outside_file(tmp_path / "Explorer", lib.language), inside], "now", before_id=now[0])
    assert h.until(lambda: heard.saved)
    added = heard.saved[0][0].added
    assert len(added) == 2
    copied = [i for i in added if lib.store.item(i)["rel_path"].startswith(_library_show(lib.language) + "/")]
    kept = [i for i in added if i not in copied]
    w.undo()
    assert h.until(lambda: heard.undone)
    assert lib.store.item(copied[0]) is None and _in_folder(lib, _library_show(lib.language)) == []
    assert lib.store.item(kept[0]) is not None and os.path.isfile(inside) and heard.notes == []


def test_an_explorer_drop_whose_anchor_went_meanwhile_lands_beside_the_nearest_neighbour(lib, make_writer, tmp_path):
    w, heard = make_writer()
    soon = lib.ids("soon")
    w.hold()
    w.insert_at([_outside_file(tmp_path / "Explorer", lib.language)], "soon", before_id=soon[3],
                near=[(soon[3], "before"), (soon[4], "before"), (soon[2], "after")])
    lib.store.move([soon[3], soon[4]], "goal")          # the anchor and its first neighbour leave Soon meanwhile
    w.release()
    assert h.until(lambda: heard.saved)
    new = heard.saved[0][0].added[0]
    order = lib.ids("soon")
    assert order.index(new) == order.index(soon[2]) + 1 and heard.notes == [WORDS["nearest"]]


def test_an_explorer_drop_with_no_neighbour_left_goes_to_the_top_of_the_tier(lib, make_writer, tmp_path):
    w, heard = make_writer()
    soon = lib.ids("soon")
    w.hold()
    w.insert_at([_outside_file(tmp_path / "Explorer", lib.language)], "soon", after_id=soon[3],
                near=[(soon[3], "after")])
    lib.store.move([soon[3]], "goal")
    w.release()
    assert h.until(lambda: heard.saved)
    assert lib.ids("soon")[0] == heard.saved[0][0].added[0] and heard.notes == [WORDS["top"]]


def test_an_explorer_drop_whose_anchor_vanishes_at_the_write_tries_the_next_neighbour(stub_writer, tmp_path,
                                                                                      monkeypatch):
    """(StoreConflict) The anchor was there at the look and gone at the write: the next neighbour, with the note."""
    w, heard, store, _opener = stub_writer()
    store.data_dir = str(tmp_path / "data")
    store.item = lambda i: {"tier": "now"}
    tried = []

    def insert_at(files, anchor, before=True, started_at=None, origins=None):
        tried.append((anchor, before))
        if anchor == 5:
            raise ls.StoreConflict("the anchor item is gone")
        return ls.Change("insert_at", 1, 1)
    store.insert_at = insert_at
    w.insert_at([_outside_file(tmp_path / "Explorer", "ja")], "now", before_id=5, near=[(5, "before"), (6, "after")])
    assert h.until(lambda: heard.saved)
    assert tried == [(5, True), (6, False)] and heard.notes == [WORDS["nearest"]]


def test_an_explorer_drops_undo_sends_its_copy_to_the_trash_and_takes_its_row_out(lib, make_writer, tmp_path):
    w, heard = make_writer()
    now = lib.ids("now")
    w.insert_at([_outside_file(tmp_path / "Explorer", lib.language)], "now", before_id=now[0])
    assert h.until(lambda: heard.saved)
    new = heard.saved[0][0].added[0]
    w.undo()
    assert h.until(lambda: heard.undone)
    assert lib.ids("now") == now and lib.store.item(new) is None and heard.notes == []
    assert _in_folder(lib, _library_show(lib.language)) == []
    assert any(n.startswith(os.path.splitext(_DROPPED[lib.language])[0])
               for n in os.listdir(os.path.join(lib.data_dir, ".trash")))


def test_an_explorer_drops_undo_the_store_refuses_puts_its_file_back(lib, make_writer, tmp_path, monkeypatch):
    w, heard = make_writer()
    now = lib.ids("now")
    w.insert_at([_outside_file(tmp_path / "Explorer", lib.language)], "now", before_id=now[0])
    assert h.until(lambda: heard.saved)

    def refuse(self, change, trashed_paths=None, rel_paths=None):
        raise ls.StoreConflict("an item changed since its file was moved; nothing was undone")
    monkeypatch.setattr(ls.Store, "undo", refuse)
    w.undo()
    assert h.until(lambda: heard.notes)
    assert heard.notes == [WORDS["cant_undo"]]
    assert _in_folder(lib, _library_show(lib.language)) == [_DROPPED[lib.language]]


def test_an_explorer_drop_the_store_refuses_sends_its_copy_to_the_trash(lib, make_writer, tmp_path, monkeypatch):
    """A drop let go (a raw error at the write) leaves no stray copy for a disk sync to place somewhere else."""
    def refuse(self, *a, **kw):
        raise RuntimeError("disk I/O error")
    monkeypatch.setattr(ls.Store, "insert_at", refuse)
    w, heard = make_writer()
    w.insert_at([_outside_file(tmp_path / "Explorer", lib.language)], "now", before_id=lib.ids("now")[0])
    assert h.until(lambda: heard.notes)
    assert heard.notes == [WORDS["failed"].format(error="disk I/O error")] and heard.saved == []
    assert _in_folder(lib, _library_show(lib.language)) == [] and _in_folder(lib, "HighPriority") == []   # N7


def test_an_explorer_drop_on_a_busy_store_is_copied_once_and_lands_when_freed(lib, make_writer, tmp_path,
                                                                              short_lock_wait):
    w, heard = make_writer()
    now = lib.ids("now")
    holder = LockHolder(lib.db)
    try:
        w.insert_at([_outside_file(tmp_path / "Explorer", lib.language)], "now", before_id=now[0])
        assert h.until(lambda: w.attempts >= 2)
        assert journal(lib.language) is None            # never journalled
    finally:
        holder.release()
    assert h.until(lambda: heard.saved)
    assert _in_folder(lib, _library_show(lib.language)) == [_DROPPED[lib.language]]
    w.undo()                                            # (X06) the copy made at the first try is still its own
    assert h.until(lambda: heard.undone)
    assert _in_folder(lib, _library_show(lib.language)) == []


def test_an_explorer_drop_cant_go_to_finished(stub_writer):
    w, heard, store, _opener = stub_writer()
    store.data_dir = "unused"
    w.insert_at(["x.srt"], "graduated")
    assert h.until(lambda: heard.notes)
    assert heard.notes == [WORDS["failed"].format(error="files can't be dropped into 'graduated'")]


def _slow_copy(monkeypatch):
    """Each drop's copy waits for the test's gate (a big file, a slow USB stick or share). -> (started, gate)."""
    real = M._copy_whole
    started, gate = threading.Event(), threading.Event()

    def slow(src, dest):
        started.set()
        assert gate.wait(10)
        return real(src, dest)
    monkeypatch.setattr(M, "_copy_whole", slow)
    return started, gate


def test_R2B1_a_move_given_behind_a_slow_copy_is_saved_before_the_copy_ends(lib, make_writer, tmp_path, monkeypatch):
    """G1: a move is saved within moments, whatever an Explorer drop is copying; the drop lands once its file is in."""
    started, gate = _slow_copy(monkeypatch)
    w, heard = make_writer()
    goal, now = lib.ids("goal"), lib.ids("now")
    try:
        w.insert_at([_outside_file(tmp_path / "Explorer", lib.language)], "now", before_id=now[0], label="drop")
        assert started.wait(5)
        w.move([goal[5]], "goal", before_id=goal[0], label="move")
        assert h.until(lambda: heard.saved)                       # saved while the copy still runs
        assert [label for _c, label in heard.saved] == ["move"] and lib.ids("goal")[0] == goal[5]
        assert w.pending() == 1                                   # the drop: still copying, counted for the quit
    finally:
        gate.set()
    assert h.until(lambda: len(heard.saved) == 2)
    assert heard.saved[1][1] == "drop" and lib.ids("now")[0] == heard.saved[1][0].added[0]


def test_R2B1_a_move_behind_a_slow_copy_on_a_busy_store_is_journalled_before_the_copy_ends(
        lib, make_writer, tmp_path, monkeypatch, short_lock_wait):
    started, gate = _slow_copy(monkeypatch)
    w, heard = make_writer()
    goal = lib.ids("goal")
    holder = LockHolder(lib.db)
    try:
        w.insert_at([_outside_file(tmp_path / "Explorer", lib.language)], "now")
        assert started.wait(5)
        w.move([goal[5]], "goal")
        assert h.until(lambda: journalled(lib.language) == [("move", [goal[5]])])
    finally:
        gate.set()
        holder.release()
    assert h.until(lambda: len(heard.saved) == 2)


def test_AD2_a_drop_on_a_busy_store_at_quit_leaves_its_copy_whole_for_the_same_drop_again(lib, make_writer, tmp_path,
                                                                                          short_lock_wait):
    """The quit runs out of time while the store is busy: the drop's file is already whole in the content folder —
    never half a file, no stray `.part`. The disk sync never adds a copy there (SRC B2), so the same drop again takes
    that copy as its file (never `name (2)`): one item, one file. ACCEPTED for 3.0 (K3 fix R6; on the 3.1 list:
    journal the drop once copied): when the quit's last try didn't land it, the copy waits unplaced in `Library` until
    that same drop again — the `if not landed` branch below — where 2.x's next sync placed it from the tier folder."""
    w, heard = make_writer()
    goal = lib.ids("goal")
    holder = LockHolder(lib.db)
    try:
        w.move([goal[4]], "goal")                       # a move waiting ahead of it
        w.insert_at([_outside_file(tmp_path / "Explorer", lib.language)], "now")
        assert h.until(lambda: _in_folder(lib, _library_show(lib.language)) == [_DROPPED[lib.language]])
        assert not w.finish(time.monotonic() + 0.5)     # the quit: the store never freed
        assert journalled(lib.language) == [("move", [goal[4]])]
    finally:
        holder.release()
    folder = os.path.join(lib.data_dir, _library_show(lib.language))
    assert _in_folder(lib, _library_show(lib.language)) == [_DROPPED[lib.language]]
    assert not [n for n in os.listdir(folder) if n.endswith(M.PART)]
    with open(os.path.join(folder, _DROPPED[lib.language]), encoding="utf-8") as f, \
            open(os.path.join(tmp_path, "Explorer", _DROPPED[lib.language]), encoding="utf-8") as g:
        assert f.read() == g.read()
    if w._thread is not None:                           # the quit's process ends: its worker's last try (it may take
        w._thread.join(5)                               # the lock the holder just freed) is over before the next start
    lib.store.sync_disk()                               # the next start
    rel = f"{_library_show(lib.language)}/{_DROPPED[lib.language]}"

    def holding():
        return [i for t in ("now", "soon", "goal", "arrivals") for i in lib.ids(t)
                if lib.store.item(i)["rel_path"] == rel]
    landed = holding()                                  # the quit's last try may have landed it after all
    w2, heard2 = make_writer()
    assert w2.replay()
    assert h.until(lambda: journal(lib.language) is None)
    assert lib.ids("goal")[0] == goal[4]
    if not landed:
        w2.insert_at([os.path.join(tmp_path, "Explorer", _DROPPED[lib.language])], "now")
        assert h.until(lambda: holding())
    assert len(holding()) == 1 and _in_folder(lib, _library_show(lib.language)) == [_DROPPED[lib.language]]


def test_AD2_a_drop_given_during_a_drag_is_copied_at_once_and_lands_after_the_release(lib, make_writer, tmp_path):
    w, heard = make_writer()
    w.hold()
    w.insert_at([_outside_file(tmp_path / "Explorer", lib.language)], "now")
    assert h.until(lambda: _in_folder(lib, _library_show(lib.language)) == [_DROPPED[lib.language]])
    time.sleep(0.1)
    assert heard.saved == [] and w.pending() == 1
    w.release()
    assert h.until(lambda: heard.saved)


def test_AD3_a_copy_that_fails_part_way_leaves_no_file_and_no_part(lib, make_writer, tmp_path, monkeypatch):
    import shutil

    def broken(src, dst, *a, **kw):
        dst.write(src.read(64))                         # half a file …
        raise OSError(28, "No space left on device")    # … then the disk is full
    monkeypatch.setattr(shutil, "copyfileobj", broken)
    w, heard = make_writer()
    now = lib.ids("now")
    w.insert_at([_outside_file(tmp_path / "Explorer", lib.language)], "now", before_id=now[0])
    assert h.until(lambda: heard.notes)
    assert heard.notes[0].startswith(WORDS["failed"].split("{")[0]) and heard.saved == []
    assert _in_folder(lib, _library_show(lib.language)) == []        # neither the half file nor its part
    assert _in_folder(lib, "HighPriority") == []                     # N7: nor in the old tier folder
    assert lib.ids("now") == now


def test_a_drop_whose_second_copy_fails_sends_its_first_copy_to_the_trash(lib, make_writer, tmp_path, monkeypatch):
    """(Mutant Q17) Two files dropped; the second can't be copied: the drop is let go whole — the first file's copy goes
    to the trash, never left in the tier's folder for a sync to place where nobody dropped it."""
    real = M._copy_whole
    made = []

    def second_fails(src, dest):
        if made:
            raise OSError(28, "No space left on device")
        made.append(real(src, dest))
        return made[-1]
    monkeypatch.setattr(M, "_copy_whole", second_fails)
    w, heard = make_writer()
    first = _outside_file(tmp_path / "Explorer", lib.language)
    second = os.path.join(str(tmp_path / "Explorer2"), "第2話.txt")
    os.makedirs(os.path.dirname(second))
    with open(second, "w", encoding="utf-8") as f:
        f.write("二つ目のファイル。\n")
    now = lib.ids("now")
    w.insert_at([first, second], "now", before_id=now[0])
    assert h.until(lambda: heard.notes)
    assert heard.saved == [] and len(made) == 1 and not os.path.exists(made[0])
    assert _in_folder(lib, _library_show(lib.language)) == [] and lib.ids("now") == now
    assert _in_folder(lib, "HighPriority") == []                     # N7


def test_AD3_a_whole_copy_carries_the_files_bytes_and_leaves_no_part(lib, make_writer, tmp_path):
    w, heard = make_writer()
    src = _outside_file(tmp_path / "Explorer", lib.language)
    w.insert_at([src], "now")
    assert h.until(lambda: heard.saved)
    folder = os.path.join(lib.data_dir, _library_show(lib.language))
    with open(src, "rb") as a, open(os.path.join(folder, _DROPPED[lib.language]), "rb") as b:
        assert a.read() == b.read()
    assert not [n for n in os.listdir(folder) if n.endswith(M.PART)]


def test_AD12_a_file_another_program_writes_under_the_same_name_meanwhile_is_never_written_over(
        lib, make_writer, tmp_path, monkeypatch):
    """The name was free when looked at; another program (an importer, the YouTube module) writes it before the copy
    is renamed: the copy steps to `name (2)`, the other file is left as it was."""
    real = ls._rename_no_overwrite
    folder = os.path.join(lib.data_dir, _library_show(lib.language))
    theirs = os.path.join(folder, _DROPPED[lib.language])

    def racing(src, dst):
        if os.path.normcase(os.path.abspath(dst)) == os.path.normcase(os.path.abspath(theirs)) \
                and not os.path.exists(theirs):
            with open(theirs, "w", encoding="utf-8") as f:
                f.write("別のプログラムのファイル")
        return real(src, dst)
    monkeypatch.setattr(ls, "_rename_no_overwrite", racing)
    w, heard = make_writer()
    w.insert_at([_outside_file(tmp_path / "Explorer", lib.language)], "now")
    assert h.until(lambda: heard.saved)
    base, ext = os.path.splitext(_DROPPED[lib.language])
    with open(theirs, encoding="utf-8") as f:
        assert f.read() == "別のプログラムのファイル"
    assert lib.store.item(heard.saved[0][0].added[0])["rel_path"] == f"{_library_show(lib.language)}/{base} (2){ext}"
    assert not [n for n in os.listdir(folder) if n.endswith(M.PART)]


@pytest.mark.parametrize("named", [True, False])
def test_AD4_only_content_files_are_taken_and_the_rest_are_named_in_a_note(lib, make_writer, tmp_path, named):
    """Explorer hands over whatever was dragged: a shortcut, a video, a picture, a Word file, a folder. Only what the
    disk sync and Add Files take (text and subtitles) comes in; the rest is named, never silently dropped."""
    # the window's own word (strings.MOVE_WORDS has it), and a writer given words without it (the key is optional)
    words = dict(WORDS) if named else {k: v for k, v in WORDS.items() if k != "not_content"}
    w, heard = make_writer(words=words)
    src = tmp_path / "Explorer"
    keep = _outside_file(src, lib.language)
    others = []
    for name in ("番組.lnk", "第1話.mkv", "表紙.jpg", "メモ.docx"):
        (src / name).write_bytes(b"\x00\x01binary")
        others.append(str(src / name))
    (src / "フォルダ").mkdir()
    others.append(str(src / "フォルダ"))
    w.insert_at(others[:2] + [keep] + others[2:], "now")
    assert h.until(lambda: heard.saved and heard.notes)
    names = "番組.lnk, 第1話.mkv, 表紙.jpg, メモ.docx, フォルダ"
    expected = words["not_content"].format(names=names) if named else WORDS["failed"].format(error=names)
    assert heard.notes == [expected]
    assert len(heard.saved[0][0].added) == 1
    assert _in_folder(lib, _library_show(lib.language)) == [_DROPPED[lib.language]]
    copies = os.listdir(os.path.join(lib.data_dir, _library_show(lib.language)))
    assert not set(copies) & {os.path.basename(p) for p in others}


def test_AD4_a_drop_of_nothing_but_other_files_places_nothing_and_says_so(lib, make_writer, tmp_path):
    w, heard = make_writer()
    os.makedirs(tmp_path / "Explorer")
    (tmp_path / "Explorer" / "第1話.mkv").write_bytes(b"\x00video")
    now = lib.ids("now")
    w.insert_at([str(tmp_path / "Explorer" / "第1話.mkv")], "now")
    assert h.until(lambda: heard.notes and heard.rereads)
    assert heard.notes == [WORDS["not_content"].format(names="第1話.mkv")] and heard.saved == []
    assert lib.ids("now") == now
    assert not os.path.exists(os.path.join(lib.data_dir, _library_show(lib.language), "第1話.mkv"))


def test_AD11_a_file_dragged_out_of_the_trash_is_copied_in_never_placed_where_the_purge_deletes_it(
        lib, make_writer, tmp_path):
    w, heard = make_writer()
    trash = os.path.join(lib.data_dir, ".trash")
    os.makedirs(trash, exist_ok=True)
    gone = os.path.join(trash, _DROPPED[lib.language])
    with open(_outside_file(tmp_path / "Explorer", lib.language), encoding="utf-8") as f:
        text = f.read()
    with open(gone, "w", encoding="utf-8") as f:
        f.write(text)
    w.insert_at([gone], "now")
    assert h.until(lambda: heard.saved)
    new = heard.saved[0][0].added[0]
    assert lib.store.item(new)["rel_path"] == f"{_library_show(lib.language)}/{_DROPPED[lib.language]}"
    assert os.path.isfile(gone)                         # the trash's copy is left as it is
    w.undo()                                            # a copy it made: its Undo takes it back
    assert h.until(lambda: heard.undone)
    assert lib.store.item(new) is None and _in_folder(lib, _library_show(lib.language)) == []


# AD-6: the Finished toast's Undo takes its cards' choice back too ----------------------------------------------- #
def test_AD6_the_drops_undo_puts_it_back_with_the_cards_its_follow_up_took_out(lib, make_writer):
    w, heard = make_writer()
    now = lib.ids("now")
    lib.store.pin([now[1]])
    pinned = _learning(lib, now[1])[1]
    w.set_tier([now[1]], "graduated", label="finished")             # the drop on the Finished well
    assert h.until(lambda: heard.saved)
    drop = heard.saved[0][0]
    w.set_finished([now[1]], keep_cards=False, follows=drop)        # the toast's *Take its new cards out*
    assert h.until(lambda: len(heard.saved) == 2)
    assert _learning(lib, now[1]) == (0, None)
    w.undo(drop, label="back")                                      # the toast's Undo
    assert h.until(lambda: heard.undone)
    assert heard.notes == [] and heard.undone == [(drop, "back")]
    assert lib.store.place_of(now[1])[0] in ("now", "soon") and _learning(lib, now[1]) == (1, pinned)
    assert not w.can_undo()                                         # both changes left the Undo stack


def test_AD6_ctrl_z_still_takes_the_cards_choice_back_first_then_the_drop(lib, make_writer):
    w, heard = make_writer()
    now = lib.ids("now")
    lib.store.pin([now[1]])
    pinned = _learning(lib, now[1])[1]
    w.set_tier([now[1]], "graduated")
    assert h.until(lambda: heard.saved)
    w.set_finished([now[1]], keep_cards=False, follows=heard.saved[0][0])
    assert h.until(lambda: len(heard.saved) == 2)
    w.undo()                                                        # Ctrl+Z: the newest, the cards' choice
    assert h.until(lambda: len(heard.undone) == 1)
    assert lib.store.place_of(now[1])[0] == "graduated" and _learning(lib, now[1]) == (1, pinned)
    w.undo()                                                        # Ctrl+Z again: the drop
    assert h.until(lambda: len(heard.undone) == 2)
    assert lib.store.place_of(now[1])[0] in ("now", "soon") and _learning(lib, now[1]) == (1, pinned)
    assert heard.notes == []


def test_AD6_the_drops_undo_after_the_cards_were_put_back_meanwhile_still_undoes_the_drop(lib, make_writer):
    w, heard = make_writer()
    now = lib.ids("now")
    w.set_tier([now[1]], "graduated")
    assert h.until(lambda: heard.saved)
    drop = heard.saved[0][0]
    w.set_finished([now[1]], keep_cards=False, follows=drop)
    assert h.until(lambda: len(heard.saved) == 2)
    lib.store.undo(heard.saved[1][0])                               # another window put its cards back
    w.undo(drop)
    assert h.until(lambda: heard.undone)
    assert heard.notes == [] and lib.store.place_of(now[1])[0] in ("now", "soon")
    assert _learning(lib, now[1])[0] == 1


def test_AD6_a_drop_whose_undo_is_refused_leaves_its_cards_choice_on_the_undo_stack(lib, make_writer):
    """Round 2 (the Haiku lenses): the drop moved on in another program, so its Undo is refused — the cards' choice made
    after it was never undone, so it stays on the stack and Ctrl+Z can still put the cards back."""
    w, heard = make_writer()
    now = lib.ids("now")
    lib.store.pin([now[1]])
    pinned = _learning(lib, now[1])[1]
    w.set_tier([now[1]], "graduated")
    assert h.until(lambda: heard.saved)
    drop = heard.saved[0][0]
    w.set_finished([now[1]], keep_cards=False, follows=drop)
    assert h.until(lambda: len(heard.saved) == 2)
    lib.store.set_tier([now[1]], "goal")                            # another program moves it on
    w.undo(drop)                                                    # the toast's Undo: refused
    assert h.until(lambda: heard.notes)
    assert heard.notes == [WORDS["cant_undo"]] and heard.undone == []
    # P4.1 L2 (TF fix 8): the other program's move out of Finished brings its cards back (G1.6-10); the pin stays ended
    assert _learning(lib, now[1]) == (1, None)                      # the choice itself was never undone
    assert w.can_undo()                                             # and is still there to take back
    w.undo()
    assert h.until(lambda: heard.undone)
    assert _learning(lib, now[1]) == (1, pinned)


# AD-15: a finish undo that restored nothing says so ------------------------------------------------------------- #
def test_AD15_a_finish_undo_whose_rows_all_changed_after_the_check_says_cant_undo(lib, make_writer, monkeypatch):
    """The rows changed between `undo_check` and the undo (another program's write in between): the store skips them
    all — the toast says *Can't undo*, never *undone*."""
    w, heard = make_writer()
    now = lib.ids("now")
    w.set_finished([now[2]], keep_cards=True)
    assert h.until(lambda: heard.saved)
    real = ls.Store.undo_check
    monkeypatch.setattr(ls.Store, "undo_check", lambda self, change: (real(self, change)[0] or
                                                                       [it["id"] for it in change.items], []))
    lib.store.move([now[2]], "goal")                                # another program, after the look
    w.undo()
    assert h.until(lambda: heard.notes)
    assert heard.notes == [WORDS["cant_undo"]] and heard.undone == []
    assert lib.store.place_of(now[2])[0] == "goal"


def test_AD15_the_store_skip_count_is_read_from_its_notes():
    out = ls.Change("undo", 1, 2)
    out.notes = ["2 items changed since and were left as they are"]
    finish = ls.Change("finish", 1, 1)
    finish.items = [{"id": 1}]
    finish.status = [(1, "pinned", "x", None)]
    assert M._skips(out) == 2 and M._refused(finish, out)
    out.notes = ["1 item changed since and was left as it is"]
    assert M._skips(out) == 1 and not M._refused(finish, out)       # its value came back
    out.items = [{"id": 1}]
    out.notes = ["1 item changed since and was left as it is"]
    assert not M._refused(finish, out)                              # its row came back


# the verdict, one opener ---------------------------------------------------------------------------------------- #
def test_plan_check_names_the_reason_only_when_a_generate_must_come_first(lib, tmp_path, monkeypatch):
    from app import analyzer, settings_manager
    path = str(tmp_path / "plan.json.gz")
    rels = [e["physical_path"] for t in ("now", "soon", "goal") for _i, e, _a in lib.store.ordered(t)]
    write_plan(path, rels, ["now"] * len(rels), language="zh" if lib.language == "ja" else "ja", n_words=50)
    plan = plan_engine.load(path)
    check = M.plan_check(lib.language, settings_manager.load_settings())
    assert check(plan, lib.store) == "language"         # the real verdict, on the library's own parts
    seen, answer = {}, []

    def verdict(plan_, language, engine, stamp, parts, epoch):
        seen.update(language=language, engine=engine, parts=parts, epoch=epoch)
        return answer[-1]
    monkeypatch.setattr(plan_engine, "check", verdict)
    for given, expected in ((("generate-first", "files"), "files"), (("replan-now", ("known",)), None),
                            (("stand-aside", "coverage"), None), (None, None)):
        answer.append(given)
        assert check(plan, lib.store) == expected, given
    assert seen["language"] == lib.language and seen["engine"] == analyzer.engine_id()
    assert seen["epoch"] == lib.store.versions()["epoch"] and seen["parts"] is not None


def test_plan_check_reads_the_settings_at_each_check(lib, monkeypatch):
    from app import run_args
    calls = []
    real = run_args.analyzer_args

    def spy(values, language=None, headless=False):
        calls.append(dict(values))
        return real(values, language, headless)
    monkeypatch.setattr(run_args, "analyzer_args", spy)
    monkeypatch.setattr(plan_engine, "check", lambda *a: None)
    from app import settings_manager
    base = settings_manager.load_settings()
    values = [dict(base, target_language=lib.language, marker=1), dict(base, target_language=lib.language, marker=2)]
    check = M.plan_check(lib.language, lambda: values.pop(0))
    assert check(None, lib.store) is None and check(None, lib.store) is None
    assert [c.get("marker") for c in calls] == [1, 2]


def test_open_library_shares_one_opener_and_resyncs_the_numbers_on_every_move(lib):
    opener, numbers, reader = M.open_library(lib.language, cache_file=None)
    resyncs = []
    numbers.resync = lambda: resyncs.append(1)
    try:
        assert reader.opener is opener and numbers.opener is opener and reader.numbers is numbers
        reader.start()
        assert h.until(lambda: reader.view() is not None and reader.view().rows)
        goal = lib.ids("goal")
        lib.store.move([goal[4]], "goal", before_id=goal[0])    # another program's move
        assert h.until(lambda: resyncs)
        refreshed = []
        reader.refresh = lambda: refreshed.append(1)
        numbers._call_change()                          # a new figure: the reader looks again
        assert refreshed == [1]
    finally:
        reader.stop()
        numbers.close()


# --- W3.2 S2: the writer's new commands --------------------------------------------------------------------------- #
# What a wrong answer would cost: an arrival placed somewhere the learner never chose (or nowhere, silently); a show
# put back without its cards; a removed file gone for good, or an Undo that brings back a row without its file; a
# finished show's pin lost though its cards were kept (E23); a video linked by repointing the episode's subtitle.
def _arrival(lib, item_id):
    """`item_id` waiting in New arrivals (as hato's register leaves a 3.0 store's drops)."""
    lib.store.set_tier([item_id], "arrivals")
    assert lib.store.place_of(item_id)[0] == "arrivals"
    return item_id


def _file(lib, item_id):
    return os.path.join(lib.data_dir, *lib.store.item(item_id)["rel_path"].split("/"))


def test_S2_each_arrival_lands_where_its_icon_or_menu_says_and_its_undo_puts_it_back_in_new_arrivals(lib, make_writer):
    w, heard = make_writer()
    now = lib.ids("now")
    a, b, c, d = (_arrival(lib, i) for i in (lib.ids("goal")[2], lib.ids("goal")[3], lib.ids("soon")[1], now[3]))
    w.place([a], "top", label="top")
    w.place([b], "goal")
    w.place([c], "finished")
    w.place([d], "after-show")                          # its show (now[0..2]) is in Current: after its last episode
    assert h.until(lambda: len(heard.saved) == 4)
    assert lib.ids("now")[0] == a and lib.store.place_of(b)[0] == "goal"
    assert lib.store.place_of(c)[0] == "graduated" and lib.store.item(c)["graduated_at"]
    order = lib.ids("now")
    assert order.index(d) == order.index(now[2]) + 1
    assert heard.saved[0][1] == "top" and [ch.kind for ch, _l in heard.saved][2] == "finish"
    for _ in range(4):
        w.undo()
    assert h.until(lambda: len(heard.undone) == 4)
    assert set(lib.ids("arrivals")) == {a, b, c, d}
    with pytest.raises(ValueError):
        w.place([a], "the top")                          # a window's slip: refused at the call, never queued


def test_choice_1_a_title_placed_after_the_last_one_sent_lands_there_and_the_numbers_follow_the_store(lib,
                                                                                                       make_writer):
    """Choice 1: the sort screen sends each title to Current after the last one it sent (`place top`, `after`). The
    writer hands the anchor to the store; the numbers are told a move is coming and follow from where the store put
    it (the anchor gone from Current sends it to the top) — never as a move to the top before the write. *Start
    sorting over* still puts them back (the change says Current)."""
    numbers, expected = Recorder(), []
    numbers.expect = lambda cmd: expected.append(list(cmd["ids"]))
    w, heard = make_writer(numbers=numbers)
    a, b, c = (_arrival(lib, i) for i in (lib.ids("goal")[2], lib.ids("goal")[3], lib.ids("soon")[1]))
    w.place([a], "top")
    w.place([b], "top", after=a)
    w.place([c], "top", after=b)
    assert h.until(lambda: len(heard.saved) == 3)
    assert lib.ids("now")[:3] == [a, b, c]
    assert numbers.moves == [([a], "now", None, None), ([b], "now", None, a), ([c], "now", None, b)]
    assert expected == [[b], [c]]                       # the two placed after an anchor: told before, followed after
    placed = [ch for ch, _l in heard.saved]
    w.start_over(placed, label="over")
    assert h.until(lambda: len(heard.saved) == 4)
    assert set(lib.ids("arrivals")) >= {a, b, c}


def test_choice_1_a_place_after_an_anchor_queued_at_a_crash_replays_after_it(lib, make_writer, short_lock_wait):
    """Review S2: the journal kept a place's `where` but not its `after`, so a place still queued at a crash (or a
    timed-out quit) replayed as a plain `top`: the title at Current's top, not after the last one sent."""
    w, heard = make_writer()
    a, b = (_arrival(lib, i) for i in (lib.ids("goal")[2], lib.ids("soon")[1]))
    w.place([a], "top")
    assert h.until(lambda: len(heard.saved) == 1)
    holder = LockHolder(lib.db)
    w.place([b], "top", after=a)
    assert h.until(lambda: journalled(lib.language) == [("place", [b])])
    assert journal(lib.language)["pending"][0]["after"] == a
    w._abandon()                                        # the crash
    holder.release()
    w2, _heard2 = make_writer()
    assert w2.replay()
    assert h.until(lambda: journal(lib.language) is None)
    assert lib.ids("now")[:2] == [a, b]


def _tiers_and_values(lib, placed=()):
    """Every item's tier, place and values — and `changed_in` for the `placed` (a neighbour the Soon line moved across
    gets the line's own version, as any move's Undo gives it)."""
    return [r[:-1] + ((r[-1],) if r[0] in placed else ()) for r in lib.store.conn.execute(
        "SELECT id, tier, ord, graduated_at, watched, changed_in FROM items ORDER BY id")]


def test_mado_o_start_over_is_one_saved_change_and_its_undo_puts_the_sort_back(lib, make_writer):
    """The sort screen's *Start sorting over* (alpha 8): the placements it made, given back as one `start_over` — every
    title in New arrivals, one change on the Undo stack; Ctrl+Z takes the reset back exactly, and the next Ctrl+Z the
    newest placement (the stack under it intact)."""
    w, heard = make_writer()
    a, b, c = (_arrival(lib, i) for i in (lib.ids("goal")[2], lib.ids("goal")[3], lib.ids("soon")[1]))
    w.place([a], "top")
    w.place([b], "goal")
    w.place([c], "finished")
    assert h.until(lambda: len(heard.saved) == 3)
    placed = [ch for ch, _l in heard.saved]
    sorted_ = _tiers_and_values(lib, (a, b, c))
    w.start_over(placed, label="over")
    assert h.until(lambda: len(heard.saved) == 4)
    change, label = heard.saved[-1]
    assert label == "over" and change.kind == "move" and {it["id"] for it in change.items} == {a, b, c}
    assert set(lib.ids("arrivals")) >= {a, b, c} and not lib.store.item(c)["graduated_at"]
    assert journal(lib.language) is None, "landed: out of the journal"
    w.undo()
    assert h.until(lambda: len(heard.undone) == 1)
    assert _tiers_and_values(lib, (a, b, c)) == sorted_
    w.undo()
    assert h.until(lambda: len(heard.undone) == 2)
    assert lib.store.place_of(c)[0] == "arrivals" and lib.store.place_of(b)[0] == "goal"


def test_mado_o_a_start_over_queued_at_a_crash_is_replayed_and_one_that_landed_is_let_go_quietly(
        lib, make_writer, short_lock_wait):
    """Journalled like any move: the placements' records replay it at the next start; a journal still naming one that
    landed before the crash puts back nothing and lists nothing."""
    w, heard = make_writer()
    a, b = (_arrival(lib, i) for i in (lib.ids("goal")[2], lib.ids("soon")[1]))
    w.place([a], "top")
    w.place([b], "finished")
    assert h.until(lambda: len(heard.saved) == 2)
    placed = [ch for ch, _l in heard.saved]
    holder = LockHolder(lib.db)
    w.start_over(placed)
    assert h.until(lambda: journalled(lib.language) == [("start_over", [a, b])])
    kept = journal(lib.language)
    w._abandon()                                        # the crash
    holder.release()
    w2, heard2 = make_writer()
    assert w2.replay()
    assert h.until(lambda: journal(lib.language) is None)
    assert lib.store.place_of(a)[0] == "arrivals" and lib.store.place_of(b)[0] == "arrivals"
    assert heard2.notes == [] and heard2.saved == []
    with open(M.journal_path(lib.language), "w", encoding="utf-8") as f:
        json.dump(kept, f)                              # a journal left by a crash just after it landed
    w3, heard3 = make_writer()
    assert w3.replay()
    assert h.until(lambda: journal(lib.language) is None)
    assert heard3.notes == [] and lib.store.place_of(a)[0] == "arrivals"


def test_so1_start_over_brings_an_ignored_titles_file_back_and_its_undo_ignores_it_again(lib, make_writer):
    """SO-1 (Sonic 2026-10-31): an Ignore on the sort screen (a Remove: its file to the trash) is put back by Start
    over — the file back where it was, the title in New arrivals — in the same one command as the placements; the
    reset's Undo removes it again (file to the trash) and puts the placement back; the Ignore's own Undo then takes
    back that new removal (the title and its file back once more)."""
    w, heard = make_writer()
    a, b = (_arrival(lib, i) for i in (lib.ids("goal")[2], lib.ids("soon")[1]))
    path = _file(lib, b)
    w.place([a], "top")
    w.remove([b])
    assert h.until(lambda: len(heard.saved) == 2)
    placed, ignore = heard.saved[0][0], heard.saved[1][0]
    assert not os.path.exists(path) and lib.store.item(b) is None
    w.start_over([placed, ignore], label="over")
    assert h.until(lambda: len(heard.saved) == 3)
    reset = heard.saved[-1][0]
    assert os.path.exists(path) and lib.store.place_of(b)[0] == "arrivals" and lib.store.place_of(a)[0] == "arrivals"
    assert [i["ids"] for i in reset.ignored] == [[b]]
    w.undo(reset)
    assert h.until(lambda: len(heard.undone) == 1)
    assert not os.path.exists(path) and lib.store.item(b) is None, "ignored again: its file in the trash"
    assert lib.store.place_of(a)[0] == "now"
    w.undo(ignore)                                       # the screen's Undo of its Ignore: the new removal
    assert h.until(lambda: len(heard.undone) == 2)
    assert os.path.exists(path) and lib.store.place_of(b)[0] == "arrivals" and heard.notes == []


def test_so1_a_start_over_of_an_ignore_queued_at_a_crash_brings_it_back_at_the_next_start(lib, make_writer,
                                                                                            short_lock_wait):
    """A reset holding only an Ignore, journalled, the app gone before it landed: its title is still in the trash, so
    the replay brings it back (file and row) — never taken for one that landed."""
    w, heard = make_writer()
    b = _arrival(lib, lib.ids("soon")[1])
    path = _file(lib, b)
    w.remove([b])
    assert h.until(lambda: len(heard.saved) == 1)
    holder = LockHolder(lib.db)
    w.start_over([heard.saved[0][0]])
    assert h.until(lambda: [op for op, _i in journalled(lib.language)] == ["start_over"])
    w._abandon()
    holder.release()
    w2, heard2 = make_writer()
    assert w2.replay()
    assert h.until(lambda: journal(lib.language) is None)
    assert os.path.exists(path) and lib.store.place_of(b)[0] == "arrivals" and heard2.notes == []


def _so1_sorted(lib, w, heard):
    """A placed on top, B ignored (removed: its file to the trash), both saved. -> (a, b, b's path, place, ignore)."""
    a, b = (_arrival(lib, i) for i in (lib.ids("goal")[2], lib.ids("soon")[1]))
    path = _file(lib, b)
    w.place([a], "top")
    w.remove([b])
    assert h.until(lambda: len(heard.saved) == 2)
    return a, b, path, heard.saved[0][0], heard.saved[1][0]


def _so1_over(w, heard, changes):
    n = len(heard.saved)
    w.start_over(changes)
    assert h.until(lambda: len(heard.saved) == n + 1)
    return heard.saved[-1][0]


def test_so1_after_the_ignores_own_undo_ctrl_z_goes_on_to_the_choice_before_it(lib, make_writer):
    """Adversary SO-1 #1: Start over, its Undo, then the Ignore's own Undo — the next Ctrl+Z takes back the placement
    before it, never stuck on the Ignore's old change."""
    w, heard = make_writer()
    a, b, path, place, ignore = _so1_sorted(lib, w, heard)
    reset = _so1_over(w, heard, [place, ignore])
    w.undo(reset)
    assert h.until(lambda: len(heard.undone) == 1)
    w.undo(ignore)
    assert h.until(lambda: len(heard.undone) == 2)
    assert os.path.exists(path)
    w.undo()                                             # Ctrl+Z
    assert h.until(lambda: len(heard.undone) == 3)
    assert lib.store.place_of(a)[0] == "arrivals" and heard.notes == []


def test_so1_a_second_start_over_after_the_firsts_undo_brings_the_ignored_title_back_again(lib, make_writer):
    """Adversary SO-1 #2: Start over, Undo it, Start over again (the screen hands the Ignore's old change): the title
    comes back again — the writer takes the change that stands for it now."""
    w, heard = make_writer()
    _a, b, path, place, ignore = _so1_sorted(lib, w, heard)
    reset = _so1_over(w, heard, [place, ignore])
    w.undo(reset)
    assert h.until(lambda: len(heard.undone) == 1) and not os.path.exists(path)
    again = _so1_over(w, heard, [place, ignore])
    assert [i["ids"] for i in again.ignored] == [[b]] and os.path.exists(path)
    assert lib.store.place_of(b)[0] == "arrivals"


def test_so1_the_resets_undo_leaves_a_brought_back_title_placed_since(lib, make_writer):
    """Adversary SO-1 #3: a title Start over brought back and the learner placed since: the reset's Undo leaves it
    where it was put (its file where it is), and still puts the rest back."""
    w, heard = make_writer()
    a, b, path, place, ignore = _so1_sorted(lib, w, heard)
    reset = _so1_over(w, heard, [place, ignore])
    w.place([b], "goal")
    assert h.until(lambda: len(heard.saved) == 4)
    w.undo(reset)
    assert h.until(lambda: len(heard.undone) == 1)
    assert lib.store.place_of(b)[0] == "goal" and os.path.exists(path)
    assert lib.store.place_of(a)[0] == "now"


def test_so1_an_ignore_whose_title_cant_come_back_keeps_its_file_in_the_trash(lib, make_writer, monkeypatch):
    """A file brought out of the trash whose row then doesn't come back (its folder read again meanwhile, here the
    store's Undo answering nothing): the file goes back to the trash in the same write — never a file in the
    library with no title, nor a note naming it."""
    w, heard = make_writer()
    a, b, path, place, ignore = _so1_sorted(lib, w, heard)
    trashed = [r["trashed_path"] for r in lib.store.trash_rows(ignore.trash_ids)]
    real = ls.Store.undo

    def undo(self, change, *args, **kw):
        if change.kind == "remove":
            return None                                  # (as an Ignore read again meanwhile: nothing put back)
        return real(self, change, *args, **kw)
    monkeypatch.setattr(ls.Store, "undo", undo)
    with open(path, "w", encoding="utf-8") as f:       # (its name taken too: it would have come back renamed)
        f.write("別のファイル\n")
    _so1_over(w, heard, [place, ignore])
    assert w.idle(5)
    assert lib.store.place_of(a)[0] == "arrivals" and lib.store.item(b) is None
    assert all(os.path.exists(os.path.join(lib.data_dir, *t.split("/"))) for t in trashed)
    stem, ext = os.path.splitext(path)
    assert not os.path.exists(f"{stem}_1{ext}") and not heard.notes, "no file left out, no note naming one"


def test_so1_an_ignored_titles_file_whose_name_was_taken_comes_back_under_a_new_one(lib, make_writer):
    """Its name taken meanwhile (a new file there): the Ignore's file comes back as name_1.ext — the title's row reads
    that file, the other one untouched — and the note names it."""
    w, heard = make_writer()
    _a, b, path, place, ignore = _so1_sorted(lib, w, heard)
    with open(path, "w", encoding="utf-8") as f:
        f.write("別のファイル\n")
    _so1_over(w, heard, [place, ignore])
    rel = lib.store.item(b)["rel_path"]
    stem, ext = os.path.splitext(os.path.basename(path))
    assert rel.endswith(f"{stem}_1{ext}") and os.path.exists(os.path.join(lib.data_dir, *rel.split("/")))
    with open(path, encoding="utf-8") as f:
        assert f.read() == "別のファイル\n"
    assert h.until(lambda: heard.notes) and f"{stem}_1{ext}" in heard.notes[-1]


def test_S2_after_show_with_no_show_to_follow_writes_nothing_and_rereads(lib, make_writer):
    w, heard = make_writer()
    loose = [i for i in lib.ids("goal") if lib.store.item(i)["rel_path"].count("/") == 1][0]   # a loose file
    with lib.store._writing():                          # no title: nothing to follow
        lib.store.conn.execute("UPDATE items SET work_id = NULL WHERE id = ?", (loose,))
    _arrival(lib, loose)
    w.place([loose], "after-show")
    assert h.until(lambda: heard.rereads == 1)
    assert heard.saved == [] and lib.store.place_of(loose)[0] == "arrivals" and not w.can_undo()


def test_S2_put_back_brings_a_finished_show_to_the_top_of_current_with_its_cards_and_one_undo_takes_both(
        lib, make_writer):
    """IK-1 (G1.6-10): anything taken out comes back — its place at the top and its cards in the order."""
    w, heard = make_writer()
    show = lib.ids("soon")[:4]
    lib.store.finish(show, keep_cards=False)
    w.put_back(show, label="put back")
    assert h.until(lambda: heard.saved)
    assert lib.ids("now")[:4] == show and all(_learning(lib, i)[0] == 1 for i in show)
    assert heard.saved[0][0].kind == "put_back_finished"
    w.undo()
    assert h.until(lambda: heard.undone)
    assert all(lib.store.place_of(i)[0] == "graduated" and _learning(lib, i)[0] == 0 for i in show)
    assert heard.notes == []


def test_S2_E23_a_pinned_item_finished_keeps_its_pin_until_its_cards_are_taken_out(lib, make_writer):
    w, heard = make_writer()
    x = lib.ids("now")[1]
    w.pin([x], label="study first")
    w.set_finished([x], keep_cards=True)
    assert h.until(lambda: len(heard.saved) == 2)
    pinned = _learning(lib, x)[1]
    assert pinned is not None and lib.store.place_of(x)[0] == "graduated", "Finish with its cards kept: still pinned"
    w.keep_cards([x], False, label="take out")          # Finished's ⋯ *Take its new cards out*
    assert h.until(lambda: len(heard.saved) == 3)
    assert _learning(lib, x) == (0, None), "taking its cards out ends the pin, as Finish's own choice does"
    w.keep_cards([x], True, label="put them back")      # *Put them back in the order*: never pins again
    assert h.until(lambda: len(heard.saved) == 4)
    assert _learning(lib, x) == (1, None)
    w.undo()
    w.undo()
    assert h.until(lambda: len(heard.undone) == 2)
    assert _learning(lib, x) == (1, pinned), "both undone: its cards and its pin back"
    w.pin([x], on=False, label="done with its cards")
    assert h.until(lambda: len(heard.saved) == 5)
    assert _learning(lib, x)[1] is None
    w.undo()
    assert h.until(lambda: len(heard.undone) == 3)
    assert _learning(lib, x)[1] == pinned and heard.notes == []


def test_S2_mine_it_too_is_asked_and_undone(lib, make_writer):
    w, heard = make_writer()
    x = lib.ids("now")[0]
    w.ask_mining([x])
    assert h.until(lambda: heard.saved)
    assert lib.store.item(x)["mine_asked"]
    w.undo()
    assert h.until(lambda: heard.undone)
    assert lib.store.item(x)["mine_asked"] is None


def test_S2_remove_sends_the_file_to_the_trash_with_its_clock_restarted_and_undo_brings_file_and_place_back(
        lib, make_writer):
    w, heard = make_writer()
    soon = lib.ids("soon")
    x = soon[2]
    rel, path = lib.store.item(x)["rel_path"], _file(lib, x)
    with open(path, "rb") as f:
        body = f.read()
    old = time.time() - 40 * 86400                      # last edited 40 days ago: purged at once without the restart
    os.utime(path, (old, old))
    w.remove([x], label="removed")
    assert h.until(lambda: heard.saved)
    assert not os.path.exists(path) and lib.store.item(x) is None
    row = lib.store.trash_rows(heard.saved[0][0].trash_ids)[0]
    trashed = os.path.join(lib.data_dir, *row["trashed_path"].split("/"))
    assert row["trashed_path"].startswith(".trash/") and os.path.getmtime(trashed) > time.time() - 600
    w.undo()
    assert h.until(lambda: heard.undone)
    assert lib.ids("soon") == soon and lib.store.item(x)["rel_path"] == rel
    with open(path, "rb") as f:
        assert f.read() == body
    assert not os.path.exists(trashed) and heard.notes == []


def test_H7_a_remove_replayed_after_a_crash_between_its_trash_move_and_its_commit_keeps_its_file_reachable(
        lib, make_writer, short_lock_wait):
    # why: Remove moves each file to the trash, then the store commits. Killed between the two, the journal replays
    # the command and finds no file: its trash row must still name the copy, or no Put back reaches it and it waits
    # there unreferenced for the 30-day purge (Skip: `test_sources_skip.py`'s H7 test)
    w, heard = make_writer()
    x = lib.ids("soon")[2]
    rel, path = lib.store.item(x)["rel_path"], _file(lib, x)
    with open(path, "rb") as f:
        body = f.read()
    holder = LockHolder(lib.db)
    w.remove([x], label="removed")
    assert h.until(lambda: len(journalled(lib.language)) == 1)
    w._abandon()                                        # the crash: after the file's move, before the commit
    holder.release()
    own = ls.trash_file(lib.data_dir, rel)
    old = time.time() - 40 * 86400                      # killed before its clock was restarted: purged at once
    os.utime(os.path.join(lib.data_dir, *own.split("/")), (old, old))
    base, ext = os.path.splitext(os.path.basename(rel))
    older = os.path.join(lib.data_dir, ".trash", f"{base}_20000101000000{ext}")
    with open(older, "wb") as f:                        # trashed before this Remove (an Undo-Add's): its name and
        f.write(bytes(b ^ 1 for b in body))             # size, other bytes, no row; no record to tell them apart
    w2, heard2 = make_writer()
    assert w2.replay()
    assert h.until(lambda: journal(lib.language) is None and not w2.pending())
    assert lib.store.item(x) is None
    row = [r for r in lib.store.trash_rows() if r["item_id"] == x][-1]
    assert row["trashed_path"] == own, "its trash row names its own copy, never an older file of its name"
    assert os.path.getmtime(os.path.join(lib.data_dir, *own.split("/"))) > time.time() - 600, "its clock restarted"
    w2.restore([row["id"]])
    back = []

    def reads():
        # until it reads, not until it is there: on Windows a file the store's `os.rename` just named can still refuse
        # an open (PermissionError) while the rename's own handle closes (FLAKES.md, Flake-F3)
        try:
            with open(path, "rb") as f:
                back.append(f.read())
            return True
        except OSError:
            return False
    assert h.until(reads), "Put back brings the file back"
    assert back[-1] == body


def test_H7_the_copy_a_replay_takes_has_the_items_size_and_no_row_of_its_own(lib):
    # why: the trash may hold files of the item's name that are not its copy — another size, or another row's copy
    # (held): the replay's pick passes both over and takes the item's own
    x, y = lib.ids("soon")[2], lib.ids("soon")[3]
    row = lib.store.item(x)
    with open(_file(lib, x), "rb") as f:
        body = f.read()
    own = ls.trash_file(lib.data_dir, row["rel_path"])
    base, ext = os.path.splitext(os.path.basename(row["rel_path"]))
    trash = os.path.join(lib.data_dir, ".trash")
    with open(os.path.join(trash, f"{base}_20000101000000{ext}"), "wb") as f:
        f.write(body + body)                            # first in line: another size
    held = f".trash/{base}_20000101000001{ext}"         # second: its size and bytes, another row's copy
    with open(os.path.join(trash, held.split("/")[1]), "wb") as f:
        f.write(body)
    lib.store.remove([y], {y: held})
    assert M._trashed_before(lib.store, row, set()) == own


def test_H7_a_live_remove_of_a_file_deleted_by_hand_never_takes_a_trashed_file_of_its_name(lib, make_writer):
    # why: only a replay can have moved its files already; a file the learner deleted outside Surasura is no file of
    # the trash's, so a trashed one of the same name and size (left by an earlier Remove's Undo-Add) stays unclaimed
    w, heard = make_writer()
    x = lib.ids("soon")[2]
    rel, path = lib.store.item(x)["rel_path"], _file(lib, x)
    orphan = ls.trash_file(lib.data_dir, rel)            # the same bytes in the trash, no row naming them
    assert orphan and not os.path.exists(path)          # and the file gone from its place, as if deleted by hand
    w.remove([x], label="removed")
    assert h.until(lambda: heard.saved)
    row = lib.store.trash_rows(heard.saved[0][0].trash_ids)[0]
    assert row["trashed_path"] is None, "a live Remove claims no trashed file"


def test_S2_undoing_a_remove_whose_name_was_taken_meanwhile_puts_it_back_under_a_new_name_and_says_so(
        lib, make_writer):
    w, heard = make_writer()
    x = lib.ids("goal")[1]
    path = _file(lib, x)
    w.remove([x])
    assert h.until(lambda: heard.saved)
    with open(path, "w", encoding="utf-8") as f:        # another file under its name meanwhile: never written over
        f.write(names(lib.language)[40] + "\n")
    w.undo()
    assert h.until(lambda: heard.undone)
    with open(path, encoding="utf-8") as f:
        assert f.read() == names(lib.language)[40] + "\n"
    back = lib.store.item(x)["rel_path"]
    assert back != os.path.relpath(path, lib.data_dir).replace("\\", "/") and back.endswith("_1.srt")
    assert heard.notes == [WORDS["put_back_as"].format(names=back.rsplit("/", 1)[-1])]


def test_S2_E21_undoing_a_remove_someone_put_back_meanwhile_says_cant_undo_and_moves_no_file(lib, make_writer):
    w, heard = make_writer()
    x = lib.ids("now")[2]
    w.remove([x])
    assert h.until(lambda: heard.saved)
    change = heard.saved[0][0]
    lib.store.restore(change.trash_ids)                 # another window's Put back (its file still in the trash)
    trash = sorted(os.listdir(os.path.join(lib.data_dir, ".trash")))
    w.undo()
    assert h.until(lambda: heard.notes)
    assert heard.notes == [WORDS["cant_undo"]] and heard.undone == []
    assert sorted(os.listdir(os.path.join(lib.data_dir, ".trash"))) == trash


def test_S2_remove_on_a_busy_store_leaves_the_file_in_place_while_it_waits_then_lands(lib, make_writer,
                                                                                    short_lock_wait):
    w, heard = make_writer()
    x = lib.ids("now")[1]
    path = _file(lib, x)
    holder = LockHolder(lib.db)
    try:
        w.remove([x])
        assert h.until(lambda: journalled(lib.language) == [("remove", [x])])
        assert h.until(lambda: w.attempts >= 2)
        assert os.path.exists(path) and lib.store.item(x) is not None, "each busy try puts the file back"
    finally:
        holder.release()
    assert h.until(lambda: heard.saved)
    assert not os.path.exists(path) and lib.store.item(x) is None and journal(lib.language) is None


def test_S2_E21_undoing_a_remove_of_two_one_put_back_meanwhile_brings_back_the_other_and_leaves_the_first_alone(
        lib, make_writer):
    """A row someone put back meanwhile is skipped whole: its file isn't taken out of the trash a second time (a stray
    copy beside its own, its words counted twice)."""
    w, heard = make_writer()
    x, y = lib.ids("goal")[1], lib.ids("goal")[2]
    path_x, path_y = _file(lib, x), _file(lib, y)
    w.remove([x, y])
    assert h.until(lambda: heard.saved)
    rows = {r["item_id"]: r for r in lib.store.trash_rows(heard.saved[0][0].trash_ids)}
    lib.store.restore([rows[x]["id"]])                  # another window's Put back of x (its file still in the trash)
    trashed_x = os.path.join(lib.data_dir, *rows[x]["trashed_path"].split("/"))
    w.undo()
    assert h.until(lambda: heard.undone or heard.notes)
    assert heard.notes == [] and os.path.exists(path_y) and lib.store.item(y) is not None
    assert os.path.exists(trashed_x) and not os.path.exists(path_x),         "x's row was put back already: its file is never moved again"


def test_S2_a_remove_the_store_refuses_after_its_file_went_to_the_trash_puts_the_file_back(lib, make_writer,
                                                                                         monkeypatch):
    """A raw error at the store's write, after the file was moved: the file back where it was, the row kept (never a
    row pointing at a file that sits in the trash)."""
    x = lib.ids("soon")[1]
    path = _file(lib, x)
    with open(path, "rb") as f:
        body = f.read()

    def refuse(self, *a, **kw):
        raise RuntimeError("disk I/O error")
    monkeypatch.setattr(ls.Store, "remove", refuse)
    w, heard = make_writer()
    w.remove([x])
    assert h.until(lambda: heard.notes)
    assert heard.notes == [WORDS["failed"].format(error="disk I/O error")] and heard.saved == []
    with open(path, "rb") as f:
        assert f.read() == body
    assert lib.store.item(x) is not None


def test_S2_undoing_a_remove_the_store_refuses_sends_its_file_back_to_the_trash(lib, make_writer, monkeypatch):
    """The file comes out of the trash first; a refused undo puts it back there (no file in the folder with no row:
    a sync would add it a second time, its words counted again)."""
    w, heard = make_writer()
    x = lib.ids("goal")[2]
    path = _file(lib, x)
    w.remove([x])
    assert h.until(lambda: heard.saved)
    row = lib.store.trash_rows(heard.saved[0][0].trash_ids)[0]
    trashed = os.path.join(lib.data_dir, *row["trashed_path"].split("/"))

    def refuse(self, change, trashed_paths=None, rel_paths=None):
        raise ls.StoreConflict("an item changed since its file was moved; nothing was undone")
    monkeypatch.setattr(ls.Store, "undo", refuse)
    w.undo()
    assert h.until(lambda: heard.notes)
    assert heard.notes == [WORDS["cant_undo"]] and heard.undone == []
    assert os.path.exists(trashed) and not os.path.exists(path)


def test_S2_undoing_a_remove_on_a_busy_store_takes_no_file_out_of_the_trash_until_it_lands(lib, make_writer,
                                                                                         short_lock_wait,
                                                                                         monkeypatch):
    """Under the store's write lock first: a busy store answers before any file moves (the trash is never touched
    while another window writes)."""
    w, heard = make_writer()
    x = lib.ids("now")[2]
    path = _file(lib, x)
    w.remove([x])
    assert h.until(lambda: heard.saved)
    real, holding, early = ls.put_back, [True], []

    def put_back(*a, **kw):
        if holding[0]:
            early.append(a)
        return real(*a, **kw)
    monkeypatch.setattr(ls, "put_back", put_back)
    holder = LockHolder(lib.db)
    try:
        attempts = w.attempts
        w.undo()
        assert h.until(lambda: w.attempts >= attempts + 2)
        holding[0] = False
    finally:
        holder.release()
    assert h.until(lambda: heard.undone)
    assert early == [], "a file came out of the trash while the store was busy"
    assert os.path.exists(path) and lib.store.item(x) is not None


def test_S2_put_back_from_the_trash_and_its_undo_sends_it_back(lib, make_writer):
    w, heard = make_writer()
    x = lib.ids("goal")[4]
    path = _file(lib, x)
    to = ls.trash_file(lib.data_dir, lib.store.item(x)["rel_path"])
    gone = lib.store.remove([x], {x: to})               # the Content Manager's Remove, before this session
    w.restore(gone.trash_ids, label="put back")
    assert h.until(lambda: heard.saved)
    assert os.path.exists(path) and lib.store.item(x) is not None
    w.undo()
    assert h.until(lambda: heard.undone)
    assert not os.path.exists(path) and lib.store.item(x) is None
    assert lib.store.trash_rows()[-1]["trashed_path"].startswith(".trash/")
    w.restore(gone.trash_ids)                           # that row was put back once: refused, nothing moved
    assert h.until(lambda: heard.notes)
    assert heard.notes[0].startswith(WORDS["failed"].split("{")[0]) and not os.path.exists(path)


def test_S2_a_put_back_from_the_trash_whose_name_was_taken_comes_back_under_a_new_name_and_says_so(lib, make_writer):
    w, heard = make_writer()
    x = lib.ids("soon")[3]
    path = _file(lib, x)
    gone = lib.store.remove([x], {x: ls.trash_file(lib.data_dir, lib.store.item(x)["rel_path"])})
    with open(path, "w", encoding="utf-8") as f:        # another file under its name since: never written over
        f.write(names(lib.language)[41] + "\n")
    w.restore(gone.trash_ids, label="put back")
    assert h.until(lambda: heard.saved and heard.notes)
    back = lib.store.item(x)["rel_path"]
    assert back.endswith("_1.srt") and heard.notes == [WORDS["put_back_as"].format(names=back.rsplit("/", 1)[-1])]
    with open(path, encoding="utf-8") as f:
        assert f.read() == names(lib.language)[41] + "\n"


def test_S2_import_finished_lands_as_earlier_and_undo_trashes_only_the_jobs_copies(lib, make_writer, tmp_path):
    w, heard = make_writer()
    src = _outside_file(str(tmp_path / "Downloads"), lib.language)
    copied = ls.copy_into_finished(lib.data_dir, [src])             # the importer's job (S5's), done first
    there = os.path.join(lib.data_dir, ls.GRADUATED_FOLDER, names(lib.language)[60] + ".txt")
    with open(there, "w", encoding="utf-8") as f:       # already in the data folder: listed as is, never copied
        f.write(names(lib.language)[60] + "\n")
    listed = f"{ls.GRADUATED_FOLDER}/{os.path.basename(there)}"
    w.import_finished(copied + [listed], copied=copied, label="imported")
    assert h.until(lambda: heard.saved)
    for rel in copied + [listed]:
        item = lib.store.item(lib.store.item_id(rel))
        assert item["tier"] == "graduated" and item["graduated_at"] is None, "dated Earlier"
    w.undo()
    assert h.until(lambda: heard.undone)
    assert lib.store.item_id(copied[0]) is None and lib.store.item_id(listed) is not None   # C2: its row stays
    assert not os.path.exists(os.path.join(lib.data_dir, *copied[0].split("/"))), "its copy went to the trash"
    assert os.path.exists(there) and os.path.exists(src), "a file it didn't copy stays; the user's own untouched"


def test_S2_E21_undoing_an_import_whose_only_row_was_moved_since_says_cant_undo(lib, make_writer):
    """An import that listed a file already in the library (its row moved to Finished, nothing copied), that row
    moved again since: the undo skips it, so it wrote nothing — said so, never heard as undone."""
    w, heard = make_writer()
    x = lib.ids("now")[1]
    w.import_finished([_file(lib, x)], label="imported")
    assert h.until(lambda: heard.saved)
    assert lib.store.place_of(x)[0] == "graduated" and heard.saved[0][0].added == []
    lib.store.move([x], "soon")                         # another window's drag since
    w.undo()
    assert h.until(lambda: heard.notes)
    assert heard.notes == [WORDS["cant_undo"]] and heard.undone == []
    assert lib.store.place_of(x)[0] == "soon"


def test_S2_relink_points_a_missing_episode_at_its_file_and_undo_points_it_back(lib, make_writer):
    w, heard = make_writer()
    x = lib.ids("now")[2]
    old = _file(lib, x)
    new = os.path.join(os.path.dirname(old), "[Group] " + os.path.basename(old))
    os.rename(old, new)                                 # renamed in Explorer: the item is missing
    w.relink(x, new, label="linked")
    assert h.until(lambda: heard.saved)
    assert _file(lib, x) == new and lib.store.place_of(x)[0] == "now"
    w.undo()
    assert h.until(lambda: heard.undone)
    assert _file(lib, x) == old and lib.store.item(x)["availability"] == "missing"


def test_S2_E21_undoing_a_relink_after_another_relink_says_cant_undo(lib, make_writer):
    w, heard = make_writer()
    x = lib.ids("now")[1]
    old = _file(lib, x)
    second, third = old + ".srt", old.replace(".srt", "_v2.srt")
    os.rename(old, second)
    w.relink(x, second)
    assert h.until(lambda: heard.saved)
    os.rename(second, third)
    lib.store.relink(x, third)                          # another window linked it again
    w.undo()
    assert h.until(lambda: heard.notes)
    assert heard.notes == [WORDS["cant_undo"]] and _file(lib, x) == third


def test_S2_its_new_adds_the_file_and_leaves_nothing_to_undo(lib, make_writer):
    w, heard = make_writer()
    first = _file(lib, lib.ids("now")[0])
    path = os.path.join(os.path.dirname(first), names(lib.language)[70] + "_第05話.srt")
    with open(path, "w", encoding="utf-8") as f:
        f.write(names(lib.language)[70] + "\n")
    w.its_new(path)
    assert h.until(lambda: heard.rereads)
    assert lib.store.item_id(os.path.relpath(path, lib.data_dir).replace("\\", "/")) is not None
    assert heard.saved == [] and not w.can_undo()


def test_S2_IK2_a_video_is_linked_as_a_pairing_never_through_relink(lib, make_writer, tmp_path, monkeypatch):
    """IK-2: *Link…* writes the pairing Connect reads, beside the episode — never `relink`, which repoints the
    episode's subtitle and refuses a path outside the data folder."""
    def never(*_a, **_k):
        raise AssertionError("a video went through relink")
    monkeypatch.setattr(ls.Store, "relink", never)
    w, heard = make_writer()
    x = lib.ids("now")[0]
    rel = lib.store.item(x)["rel_path"]
    video = tmp_path / "Videos" / f"[Group] {names(lib.language)[3]} - 01 (1080p).mkv"
    video.parent.mkdir()
    video.write_bytes(os.urandom(4096))
    w.link_video(x, str(video), label="linked")
    assert h.until(lambda: heard.saved or heard.notes)
    assert heard.notes == [] and heard.saved[0][0].kind == "register"
    pairing = json.loads(lib.store.conn.execute("SELECT pairing FROM pairings WHERE item_id = ?", (x,)).fetchone()[0])
    assert pairing["video_path"] == str(video) and pairing["producer"] == "surasura"
    assert lib.store.item(x)["rel_path"] == rel, "the episode's own file is where it was"
    w.undo()
    assert h.until(lambda: heard.undone)
    assert lib.store.conn.execute("SELECT 1 FROM pairings WHERE item_id = ?", (x,)).fetchone() is None
    w.link_video(x, str(tmp_path / "notes.txt"))        # not a video: refused in its own words, nothing written
    assert h.until(lambda: heard.notes)
    assert heard.notes[0].startswith(WORDS["failed"].split("{")[0])


def test_S2_split_and_join_a_shows_piece_each_undo(lib, make_writer):
    w, heard = make_writer()
    show = lib.ids("now")[:4]
    piece = lib.store.item(show[0])["piece_id"]
    assert piece is not None and all(lib.store.item(i)["piece_id"] == piece for i in show)
    w.split(piece, show[2])
    assert h.until(lambda: heard.saved)
    second = lib.store.item(show[2])["piece_id"]
    assert second != piece and lib.store.item(show[3])["piece_id"] == second
    w.join([piece, second])
    assert h.until(lambda: len(heard.saved) == 2)
    assert {lib.store.item(i)["piece_id"] for i in show} == {piece}
    w.undo()
    assert h.until(lambda: heard.undone)
    assert lib.store.item(show[2])["piece_id"] == second
    w.undo()
    assert h.until(lambda: len(heard.undone) == 2)
    assert {lib.store.item(i)["piece_id"] for i in show} == {piece} and heard.notes == []


def test_S2_a_titles_media_type_and_cover_are_set_and_undone_and_a_fetch_never_writes_over_the_users_cover(
        lib, make_writer):
    w, heard = make_writer()
    work = lib.store.item(lib.ids("now")[0])["work_id"]
    w.set_media_type([work], "anime")
    w.set_cover(work, "file", path="cache:poster.jpg")
    w.set_cover(work, "user", path="user:mine.jpg", locked=True)
    assert h.until(lambda: len(heard.saved) == 3)
    w.set_cover(work, "anilist", ref="21", path="cache:anilist_21.jpg")    # a fetch after the user's choice
    assert h.until(lambda: heard.rereads == 1)
    row = lib.store._work_row(work)
    assert (row["cover_source"], row["cover_path"], row["cover_locked"]) == ("user", "user:mine.jpg", 1)
    assert lib.store.media_type(work) == ("anime", "user") and len(heard.saved) == 3
    w.undo()
    w.undo()
    w.undo()
    assert h.until(lambda: len(heard.undone) == 3)
    assert lib.store._work_row(work)["cover_path"] is None and lib.store.media_type(work)[1] is None


def test_S2_E21_a_cover_chosen_again_elsewhere_isnt_undone_by_half(lib, make_writer):
    w, heard = make_writer()
    work = lib.store.item(lib.ids("soon")[0])["work_id"]
    w.set_cover(work, "user", path="user:mine.jpg", locked=True)
    assert h.until(lambda: heard.saved)
    lib.store.set_cover(work, "user", path="user:other.jpg", locked=True)   # another window: same source, new image
    w.undo()
    assert h.until(lambda: heard.notes)
    row = lib.store._work_row(work)
    assert heard.notes == [WORDS["cant_undo"]]
    assert (row["cover_source"], row["cover_path"], row["cover_locked"]) == ("user", "user:other.jpg", 1)


def test_S2_E4_a_read_only_store_refuses_every_new_command_before_it_is_painted(lib, make_writer):
    w, heard = make_writer()
    lib.close()
    ls.mark_damaged(lib.db, "test: a damaged store")
    assert h.until(lambda: not w.can_write(), seconds=M.MODE_RECHECK_S * 3)
    calls = [lambda: w.place([1], "top"), lambda: w.put_back([1]), lambda: w.import_finished(["Graduated/a.txt"]),
             lambda: w.relink(1, "a.srt"), lambda: w.its_new("a.srt"), lambda: w.link_video(1, "a.mkv"),
             lambda: w.remove([1]), lambda: w.restore([1]), lambda: w.pin([1]), lambda: w.keep_cards([1], False),
             lambda: w.ask_mining([1]), lambda: w.split(1, 2), lambda: w.join([1, 2]),
             lambda: w.set_media_type([1], "anime"), lambda: w.set_cover(1, "file", path="cache:a.jpg")]
    assert [c() for c in calls] == [None] * len(calls)
    assert w.pending() == 0 and heard.notes == []


def test_S2_a_crash_with_new_commands_queued_replays_each_from_the_journal(lib, make_writer, short_lock_wait):
    w, heard = make_writer()
    now, goal = lib.ids("now"), lib.ids("goal")
    a = _arrival(lib, goal[5])
    fin = goal[6]
    lib.store.finish([fin])
    work = lib.store.item(now[0])["work_id"]
    gone = _file(lib, goal[7])
    holder = LockHolder(lib.db)
    w.place([a], "top")
    w.pin([now[1]])
    w.keep_cards([fin], False)
    w.set_cover(work, "file", path="cache:poster.jpg")
    w.remove([goal[7]])
    ops = ["place", "pin", "keep_cards", "set_cover", "remove"]
    assert h.until(lambda: [op for op, _i in journalled(lib.language)] == ops)
    w._abandon()                                        # the crash
    holder.release()
    assert os.path.exists(gone), "a busy remove left its file in place"
    w2, heard2 = make_writer()
    assert w2.replay()
    assert h.until(lambda: journal(lib.language) is None and lib.store.item(goal[7]) is None)
    assert lib.ids("now")[0] == a and lib.store.item(now[1])["pinned"] is not None
    assert _learning(lib, fin)[0] == 0 and lib.store._work_row(work)["cover_path"] == "cache:poster.jpg"
    assert not os.path.exists(gone) and heard2.notes == [] and heard2.saved == []


def test_S2_a_tests_look_at_the_journal_never_refuses_the_writers_own_write(lib, make_writer, short_lock_wait):
    # why (Kura-EO, a --stress-changed red, 2026-11-18): the waits above read the journal again and again while the
    # writer rewrites and at last removes it; the writer tries a refused write for ~0.1 s, then gives up for good when
    # nothing is left queued — so a test's look held a moment too long under load (here: 0.5 s) left the journal in
    # place and the wait for it to go failed. A test's look must never be the reason the writer's write is refused.
    w, heard = make_writer()
    a = _arrival(lib, lib.ids("goal")[5])
    holder = LockHolder(lib.db)
    w.place([a], "top")
    assert h.until(lambda: [op for op, _i in journalled(lib.language)] == ["place"])
    w._abandon()                                        # the crash
    holder.release()
    w2, heard2 = make_writer()
    looking = open_journal(M.journal_path(lib.language))     # a test's look, held across the replay's writes
    threading.Timer(0.5, looking.close).start()
    assert w2.replay()
    assert h.until(lambda: not w2.pending() and lib.ids("now")[0] == a)
    assert h.until(lambda: looking.closed)              # (the look let go: the writer had no write left to make)
    assert journal(lib.language) is None, "the replay's last write (the file removed) was refused"


def test_S2_a_replayed_put_back_from_the_trash_that_someone_did_meanwhile_is_let_go_quietly(lib, make_writer,
                                                                                          short_lock_wait):
    # W3.2 H (C3): what it asked for holds (its file is back), as a GUARDED command's `_done` reads it — the store
    # can't tell this command's Put back from another window's, and *couldn't be applied* was false for its own
    w, heard = make_writer()
    x = lib.ids("soon")[3]
    gone = lib.store.remove([x], {x: ls.trash_file(lib.data_dir, lib.store.item(x)["rel_path"])})
    holder = LockHolder(lib.db)
    w.restore(gone.trash_ids)
    assert h.until(lambda: journalled(lib.language) == [("restore", [])])
    w._abandon()
    holder.release()
    lib.store.restore(gone.trash_ids)                   # meanwhile another window put it back
    w2, heard2 = make_writer()
    assert w2.replay()
    assert h.until(lambda: journal(lib.language) is None and not w2.pending())
    assert heard2.notes == [] and lib.store.item(x) is not None


def test_S2_after_commit_hears_every_committed_write_and_undo_on_the_writers_thread(lib, make_writer):
    """P4.1's hook (`window_link.Link.after_change`): after each commit, off the window's thread."""
    heard_after = []
    w, heard = make_writer(after_commit=lambda change, op: heard_after.append((op, threading.current_thread().name)))
    x = lib.ids("now")[0]
    w.pin([x])
    w.pin([x])                                          # nothing new: nothing committed, nothing heard
    w.undo()
    assert h.until(lambda: heard.undone)
    assert heard_after == [("pin", f"window-writer-{lib.language}"), ("undo", f"window-writer-{lib.language}")]


def test_S2_a_crash_replays_an_import_a_relink_a_split_a_media_type_and_a_put_back_by_their_own_values(
        lib, make_writer, tmp_path, short_lock_wait):
    """Each command's own values (paths, a path, a piece, titles, ids) survive the journal: none is replayed as another."""
    w, heard = make_writer()
    now, soon = lib.ids("now"), lib.ids("soon")
    copied = ls.copy_into_finished(lib.data_dir, [_outside_file(str(tmp_path / "Downloads"), lib.language)])
    x = now[3]
    old = _file(lib, x)
    new = os.path.join(os.path.dirname(old), "[Group] " + os.path.basename(old))
    os.rename(old, new)
    piece = lib.store.item(now[0])["piece_id"]
    work = lib.store.item(soon[0])["work_id"]
    back = soon[4:8]
    lib.store.finish(back, keep_cards=False)
    holder = LockHolder(lib.db)
    w.import_finished(copied, copied=copied)
    w.relink(x, new)
    w.split(piece, now[1])
    w.set_media_type([work], "drama")
    w.put_back(back)
    ops = ["import_finished", "relink", "split", "set_media_type", "put_back"]
    assert h.until(lambda: [op for op, _i in journalled(lib.language)] == ops)
    w._abandon()
    holder.release()
    w2, heard2 = make_writer()
    assert w2.replay()
    assert h.until(lambda: journal(lib.language) is None and lib.store.media_type(work)[0] == "drama")
    assert lib.store.place_of(lib.store.item_id(copied[0]))[0] == "graduated"
    assert _file(lib, x) == new and lib.store.item(now[1])["piece_id"] != piece
    assert lib.ids("now")[:4] == back and all(_learning(lib, i)[0] == 1 for i in back)
    assert heard2.notes == []


# --- W3.2 B: register — a producer's files into New arrivals (the YouTube module's downloads) ------------------ #
# What a wrong answer would cost: a download that never reaches the library (left in Processed, which no sync walks),
# an arrival placed where the learner set no rule (D30: an arrival never places itself), a channel's rule ignored, a
# download Ctrl+Z could take back out of the library, or a register written to a store that can't be saved.
def _download(lib, name, channel=None, video="dQw4w9WgXcQ", folder="Processed"):
    """A transcript as the YouTube downloader writes it into data/<lang>/Processed: its header, then real text."""
    words = names(lib.language)
    rel = f"{folder}/{name} [{video}].txt"
    header = f"{name}\n{channel or 'Unknown'} | 2026-10-14 | 12:34\nCaptions: {lib.language} (manual)\n\n"
    path = os.path.join(lib.data_dir, *rel.split("/"))
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        f.write(header + " ".join(words[:12]) + "\n")
    return path


def _yt(channel=None, producer="youtube"):
    rec = {"schema": 1, "producer": producer, "content_key": None, "media_type": "youtube"}
    if channel:
        rec["channel_id"] = channel
    return rec


def _keyed(rec):
    def pairing(path):
        return dict(rec, content_key=f"{rec['producer']}:{os.path.basename(path)}")
    return pairing


def _tier_of(lib, path):
    item = lib.store.item_id(ls.library_rel(lib.data_dir, path))
    return None if item is None else lib.store.place_of(item)[0]


def _records(lib):
    from app.connect import library
    return [r for rs in library.pairings(lib.store).values() for r in rs]


def test_B_a_register_without_a_rule_waits_in_new_arrivals_and_never_goes_on_the_undo_stack(lib, make_writer):
    lib.store.set_library_options(arrivals_on=True)
    w, heard = make_writer()
    told = []
    words = names(lib.language)
    a, b = _download(lib, words[20], words[21], "aaaaaaaaaaa"), _download(lib, words[22], words[21], "bbbbbbbbbbb")
    assert w.register([a, b], _keyed(_yt(words[21])), rules={}, done=lambda *n: told.append(n)) is not None
    assert h.until(lambda: told)
    assert told == [(2, 0, 0)]
    assert _tier_of(lib, a) == _tier_of(lib, b) == "arrivals"
    assert heard.saved == [] and not w.can_undo()       # Ctrl+Z never takes a download back out of the library
    assert {(r["producer"], r["channel_id"]) for r in _records(lib)} == {("youtube", words[21])}


def test_B_placing_rules_youtube_to_finished_hato_to_top_and_a_channels_rule_beats_youtubes(lib, make_writer):
    """The user's own rules (D30), read from settings as the caller hands them: `youtube` → Finished, `hato` → the top
    of Current, `youtube:<channel>` over `youtube`; a producer with no rule waits."""
    lib.store.set_library_options(arrivals_on=True)
    w, heard = make_writer()
    words = names(lib.language)
    rules = {"youtube": "finished", "hato": "top", f"youtube:{words[31]}": "soon"}
    plain = _download(lib, words[30], words[30], "ccccccccccc")
    chan = _download(lib, words[32], words[31], "ddddddddddd")
    drop = _download(lib, words[33], None, "eeeeeeeeeee", folder="HighPriority/Hato")
    other = _download(lib, words[34], None, "fffffffffff")
    told = []
    w.register([plain], _keyed(_yt(words[30])), rules=rules, done=lambda *n: told.append(n))
    w.register([chan], _keyed(_yt(words[31])), rules=rules, done=lambda *n: told.append(n))
    w.register([drop], _keyed(_yt(producer="hato")), rules=rules, done=lambda *n: told.append(n))
    w.register([other], _keyed(_yt(producer="kotoba-tool")), rules=rules, done=lambda *n: told.append(n))
    assert h.until(lambda: len(told) == 4)
    assert told == [(0, 1, 0), (0, 1, 0), (0, 1, 0), (1, 0, 0)]
    assert _tier_of(lib, plain) == "graduated"
    assert _tier_of(lib, chan) == "soon"
    assert lib.ids("now")[0] == lib.store.item_id(ls.library_rel(lib.data_dir, drop))
    assert _tier_of(lib, other) == "arrivals"           # no rule names it: it waits


def test_B_a_folder_the_downloader_made_registers_its_transcripts_only(lib, make_writer):
    """A playlist's folder: its .txt transcripts register, its cue sidecars (not content) never do."""
    lib.store.set_library_options(arrivals_on=True)
    w, heard = make_writer()
    words = names(lib.language)
    folder = f"Processed/{words[40]} - {words[41]} (playlist)"
    one = _download(lib, words[42], words[40], "ggggggggggg", folder=folder)
    two = _download(lib, words[43], words[40], "hhhhhhhhhhh", folder=folder)
    with open(os.path.splitext(one)[0] + ".surasura.json", "w", encoding="utf-8") as f:
        json.dump({"video_id": "ggggggggggg", "cues": []}, f)
    told = []
    w.register([os.path.join(lib.data_dir, *folder.split("/"))], _keyed(_yt(words[40])),
               done=lambda *n: told.append(n))
    assert h.until(lambda: told)
    assert told == [(2, 0, 0)] and _tier_of(lib, one) == _tier_of(lib, two) == "arrivals"
    assert len(_records(lib)) == 2


def test_B_a_file_outside_the_library_is_left_out_and_the_rest_register(lib, make_writer, tmp_path):
    lib.store.set_library_options(arrivals_on=True)
    w, heard = make_writer()
    words = names(lib.language)
    inside = _download(lib, words[50], words[50], "iiiiiiiiiii")
    outside = str(tmp_path / f"{words[51]}.txt")
    with open(outside, "w", encoding="utf-8") as f:
        f.write(words[51] + "\n")
    told = []
    w.register([outside, inside], _keyed(_yt(words[50])), done=lambda *n: told.append(n))
    assert h.until(lambda: told)
    assert told == [(1, 0, 1)] and _tier_of(lib, inside) == "arrivals" and heard.notes == []   # one not added (L1 S3)


def test_B_E4_a_read_only_store_refuses_register_before_anything_is_read(lib, make_writer):
    w, heard = make_writer()
    lib.close()
    ls.mark_damaged(lib.db, "test: a damaged store")
    assert h.until(lambda: not w.can_write(), seconds=M.MODE_RECHECK_S * 3)
    read = []
    assert w.register([os.path.join(lib.data_dir, "Processed", "x.txt")], lambda p: read.append(p) or {}) is None
    assert w.pending() == 0 and read == []


def test_B_a_crash_while_the_store_is_busy_replays_the_register_at_the_next_start(lib, make_writer, short_lock_wait):
    """Queued behind a busy store, the register is journalled with its records and rules; after a crash the next
    start registers it (the files sit in Processed, which no sync walks: a lost register is a lost download)."""
    lib.store.set_library_options(arrivals_on=True)
    w, heard = make_writer()
    words = names(lib.language)
    a = _download(lib, words[60], words[61], "jjjjjjjjjjj")
    b = _download(lib, words[62], words[61], "kkkkkkkkkkk")
    holder = LockHolder(lib.db)
    w.register([a, b], _keyed(_yt(words[61])), rules={f"youtube:{words[61]}": "goal"})
    assert h.until(lambda: [op for op, _i in journalled(lib.language)] == ["register"])
    entry = journal(lib.language)["pending"][0]
    assert [os.path.basename(p) for p, _r in entry["records"]] == [os.path.basename(a), os.path.basename(b)]
    assert entry["rules"] == {f"youtube:{words[61]}": "goal"} and "done" not in entry
    w._abandon()
    holder.release()
    assert _tier_of(lib, a) is None
    w2, heard2 = make_writer()
    assert w2.replay()
    assert h.until(lambda: journal(lib.language) is None and _tier_of(lib, b) is not None)
    assert _tier_of(lib, a) == _tier_of(lib, b) == "goal"
    assert heard2.notes == [] and not w2.can_undo()
    assert len(_records(lib)) == 2


def test_B_a_quit_that_comes_while_the_records_are_read_journals_the_register(lib, make_writer, monkeypatch):
    """The quit lands between the call and the queue (the records still being read): the register goes to the journal,
    never dropped — its files sit where no sync would ever find them."""
    lib.store.set_library_options(arrivals_on=True)
    w, heard = make_writer()
    words = names(lib.language)
    a = _download(lib, words[70], words[71], "lllllllllll")
    go, reading = threading.Event(), threading.Event()

    def slow(path):
        reading.set()
        go.wait(10)
        return _keyed(_yt(words[71]))(path)
    w.register([a], slow)
    assert reading.wait(5)
    quit_ = threading.Thread(target=w.finish, args=(time.monotonic() + 0.3,))
    quit_.start()
    quit_.join(5)
    go.set()
    assert h.until(lambda: [op for op, _i in journalled(lib.language)] == ["register"])
    w2, heard2 = make_writer()
    assert w2.replay()
    assert h.until(lambda: _tier_of(lib, a) == "arrivals")
# --- W3.2 L1 fix round: a register's files gone, failing on their own, queued while held ------------------------- #
def test_L1_S2_a_download_deleted_before_its_register_lands_makes_no_row_and_is_counted_not_added(lib, make_writer):
    """S2: `Store.register` makes a row for a file that isn't there (a missing fingerprint), which rules may then place:
    a zombie *file gone* card in Needs you. A file deleted from Processed before the command lands is left out."""
    lib.store.set_library_options(arrivals_on=True)
    w, heard = make_writer()
    words = names(lib.language)
    gone = _download(lib, words[80], words[81], "mmmmmmmmmmm")
    kept = _download(lib, words[82], words[81], "nnnnnnnnnnn")
    told = []
    w.hold()                                            # a drag: the register waits in the queue
    w.register([gone, kept], _keyed(_yt(words[81])), rules={"youtube": "top"}, done=lambda *n: told.append(n))
    assert h.until(lambda: w.pending() == 1)
    os.remove(gone)
    w.release()
    assert h.until(lambda: told)
    assert told == [(0, 1, 1)]
    assert _tier_of(lib, gone) is None and _tier_of(lib, kept) == "now"
    assert len(_records(lib)) == 1


def test_L1_S3_a_record_that_fails_on_its_own_is_counted_and_the_records_after_it_still_register(lib, make_writer,
                                                                                                monkeypatch):
    """S3: one record's error escaped `_register`, so `_run` let the whole command go: the records after it were lost
    and `done` never said so. Now it is counted and the rest go on; a busy store still retries the command."""
    lib.store.set_library_options(arrivals_on=True)
    w, heard = make_writer()
    words = names(lib.language)
    bad = _download(lib, words[83], words[84], "ooooooooooo")
    good = _download(lib, words[85], words[84], "ppppppppppp")
    real = ls.Store.register

    def register(self, path, record, rules=None):
        if path == bad:
            raise ValueError(f"{os.path.basename(path)}: a record the store can't take")
        return real(self, path, record, rules=rules)
    monkeypatch.setattr(ls.Store, "register", register)
    told = []
    w.register([bad, good], _keyed(_yt(words[84])), done=lambda *n: told.append(n))
    assert h.until(lambda: told)
    assert told == [(1, 0, 1)] and _tier_of(lib, bad) is None and _tier_of(lib, good) == "arrivals"


def test_L1_S4_a_register_queued_during_a_drag_is_journalled_and_a_crash_then_still_registers_it(lib, make_writer):
    """S4: a register queued while the writer is held (a long drag) never set the journal dirty, as a move does: a
    crash then lost it, and nothing (no sync walks Processed) would ever find the download again."""
    lib.store.set_library_options(arrivals_on=True)
    w, heard = make_writer()
    words = names(lib.language)
    a = _download(lib, words[86], words[87], "qqqqqqqqqqq")
    w.hold()
    w.register([a], _keyed(_yt(words[87])))
    assert h.until(lambda: [op for op, _i in journalled(lib.language)] == ["register"])
    w._abandon()                                        # the crash, mid-drag
    assert _tier_of(lib, a) is None
    w2, heard2 = make_writer()
    assert w2.replay()
    assert h.until(lambda: _tier_of(lib, a) == "arrivals")


# --- S fix round: the journal's race, stale entries, background covers, an import let go ------------------------- #
def test_S1_a_command_landing_while_the_timer_writes_the_journal_leaves_no_entry_behind(lib, make_writer, monkeypatch):
    """S1 (a): the 0.3 s timer journals what waits, and only then says what the file holds. A command that landed in
    between was never taken out of the file — it stayed there, through a quit, to be replayed over a later choice."""
    work = lib.store.item(lib.ids("now")[0])["work_id"]
    writing, wrote = threading.Event(), threading.Event()
    real_cover, real_write = ls.Store.set_cover, M._write_json

    def slow_cover(self, *a, **k):
        writing.wait(5)                                 # the store answers once the timer's journal write has begun
        return real_cover(self, *a, **k)

    def slow_write(path, data):
        if threading.current_thread().name != f"window-writer-{lib.language}" and not writing.is_set():
            writing.set()
            time.sleep(0.5)                             # the command lands meanwhile
            try:
                return real_write(path, data)
            finally:
                wrote.set()
        return real_write(path, data)
    monkeypatch.setattr(ls.Store, "set_cover", slow_cover)
    monkeypatch.setattr(M, "_write_json", slow_write)
    w, heard = make_writer(saving_after=0.05)
    w.set_cover(work, "user", path="user:選んだ表紙.jpg", locked=True)
    assert h.until(lambda: heard.saved)
    assert writing.is_set() and wrote.wait(5), "the timer's journal write ran while the command waited"
    assert h.until(lambda: journal(lib.language) is None and not w.pending(), seconds=3),         "the landed command's entry stayed in the file"
    time.sleep(0.2)
    assert journal(lib.language) is None, "the landed command's entry stayed in the file"


def _stale(lib, w, holder, queue):
    """A command journalled while the store is busy, the entry as the file held it, then landed: -> the entry (what a
    journal left behind by the race looks like)."""
    queue()
    assert h.until(lambda: journalled(lib.language))
    entry = journal(lib.language)
    holder.release()
    assert h.until(lambda: not w.pending() and journal(lib.language) is None)
    return entry


def test_S1_a_cover_left_in_the_journal_never_writes_over_the_cover_chosen_after_it(lib, make_writer, short_lock_wait):
    """The review's case: cover A journalled (busy), landed, its entry left behind; B chosen later (nothing busy,
    nothing journalled); quit, restart: A must not be written over B. A replay checks a title's fields as queued."""
    w, heard = make_writer()
    work = lib.store.item(lib.ids("soon")[0])["work_id"]
    stale = _stale(lib, w, LockHolder(lib.db),
                   lambda: w.set_cover(work, "user", path="user:表紙A.jpg", locked=True))
    assert stale["pending"][0]["before"], "journalled with what it touches as queued"
    w.set_cover(work, "user", path="user:表紙B.jpg", locked=True)
    assert h.until(lambda: len(heard.saved) == 2)
    w._abandon()
    M._write_json(M.journal_path(lib.language), stale)
    w2, heard2 = make_writer()
    assert w2.replay()
    assert h.until(lambda: journal(lib.language) is None and heard2.notes)
    assert lib.store._work_row(work)["cover_path"] == "user:表紙B.jpg"
    assert heard2.notes == [WORDS["crash_one"]] and heard2.saved == []


def test_S1_a_pin_left_in_the_journal_is_let_go_quietly_and_never_pins_again_what_was_unpinned(lib, make_writer,
                                                                                            short_lock_wait):
    """A status write moves no `changed_in`: the pin's entry replayed unchecked. Landed and nothing since → let go, no
    note; unpinned since (*Done with its cards*, or its Undo) → listed, never pinned again."""
    w, heard = make_writer()
    x = lib.ids("now")[1]
    stale = _stale(lib, w, LockHolder(lib.db), lambda: w.pin([x]))
    pinned = lib.store.item(x)["pinned"]
    assert pinned is not None
    w._abandon()
    M._write_json(M.journal_path(lib.language), stale)
    w2, heard2 = make_writer()
    assert w2.replay()
    assert h.until(lambda: journal(lib.language) is None and not w2.pending())
    assert lib.store.item(x)["pinned"] == pinned and heard2.notes == [], "done before the crash: let go quietly"
    w2.pin([x], on=False)
    assert h.until(lambda: heard2.saved)
    w2._abandon()
    M._write_json(M.journal_path(lib.language), stale)
    w3, heard3 = make_writer()
    assert w3.replay()
    assert h.until(lambda: journal(lib.language) is None and heard3.notes)
    assert lib.store.item(x)["pinned"] is None and heard3.notes == [WORDS["crash_one"]]


def test_S1_a_join_and_an_import_left_in_the_journal_are_let_go_and_a_media_type_changed_since_is_kept(
        lib, make_writer, tmp_path, short_lock_wait):
    """No ids to check: a join's pieces, an import's paths, the titles' types are what a replay compares."""
    w, heard = make_writer()
    now, soon = lib.ids("now"), lib.ids("soon")
    piece = lib.store.item(now[0])["piece_id"]
    lib.store.split(piece, now[2])
    second = lib.store.item(now[2])["piece_id"]
    copied = ls.copy_into_finished(lib.data_dir, [_outside_file(str(tmp_path / "Downloads"), lib.language)])
    work = lib.store.item(soon[0])["work_id"]
    holder = LockHolder(lib.db)
    w.import_finished(copied, copied=copied)          # first: its new piece never takes the joined one's id
    w.join([piece, second])
    w.set_media_type([work], "drama")
    assert h.until(lambda: [op for op, _i in journalled(lib.language)] == ["import_finished", "join",
                                                                           "set_media_type"])
    stale = journal(lib.language)
    holder.release()
    assert h.until(lambda: not w.pending() and journal(lib.language) is None)
    row = lib.store.item_id(copied[0])
    lib.store.set_tier([row], "now")                    # the imported file taken out of Finished since
    lib.store.set_media_type([work], "anime")           # another window's answer to *What is it?*
    w._abandon()
    M._write_json(M.journal_path(lib.language), stale)
    w2, heard2 = make_writer()
    assert w2.replay()
    assert h.until(lambda: journal(lib.language) is None and heard2.notes)
    assert lib.store.place_of(row)[0] == "now", "the import never puts it back in Finished"
    assert os.path.exists(os.path.join(lib.data_dir, *copied[0].split("/"))), "a listed file's copy stays"
    assert lib.store.media_type(work)[0] == "anime" and {lib.store.item(i)["piece_id"] for i in now[:4]} == {piece}
    assert heard2.notes == [WORDS["crash_many"].format(n=2)], "the join was done: quiet; the other two listed"


def test_S1_a_pin_unpinned_elsewhere_while_another_rows_tick_landed_is_still_listed_after_a_crash(lib, make_writer,
                                                                                                 monkeypatch):
    """A landed command refreshes the *as queued* only of the commands touching its rows, titles or pieces: another
    row's watched tick never hides that the pinned row was unpinned elsewhere meanwhile — replayed, it is listed, never
    pinned again."""
    w, _heard = make_writer()
    now = lib.ids("now")
    w.hold()                                            # a drag: both journalled at once, with what they touch as queued
    w.set_watched([now[0]], True)
    w.pin([now[1]])
    assert h.until(lambda: journalled(lib.language) == [("set_watched", [now[0]]), ("pin", [now[1]])]
                   and "before" in journal(lib.language)["pending"][1])
    lib.store.pin([now[1]])                             # another window: pinned, then *Done with its cards*
    lib.store.unpin([now[1]])
    real_pin = ls.Store.pin

    def busy(self, ids):
        raise ls.StoreBusy("the library is busy")
    monkeypatch.setattr(ls.Store, "pin", busy)          # the pin can't land before the crash
    w.release()
    assert h.until(lambda: journalled(lib.language) == [("pin", [now[1]])])
    w._abandon()                                        # the crash
    monkeypatch.setattr(ls.Store, "pin", real_pin)
    w2, heard2 = make_writer()
    assert w2.replay()
    # the replay's note comes after its command leaves the queue and the journal (`_landed` → `_replay_finished`):
    # waited for itself, never read the moment the queue is empty (FLAKES.md)
    assert h.until(lambda: journal(lib.language) is None and not w2.pending() and heard2.notes)
    assert lib.store.item(now[1])["pinned"] is None and heard2.notes == [WORDS["crash_one"]]


# --- W3.2 fix round (landing 2) ------------------------------------------------------------------------------------- #
def test_an_arrival_dropped_on_finished_is_watched_and_one_undo_puts_it_back_without_cant_undo(lib, make_writer):
    """A2 #28 through the writer (the well's `set_tier`): watched in the drop's own change, and its Undo — a set_tier
    carrying a status now — is answered as undone, never *Can't undo*."""
    w, heard = make_writer()
    x = lib.ids("now")[0]
    lib.store.set_tier([x], "arrivals")
    w.set_tier([x], "graduated", label="finished")
    assert h.until(lambda: heard.saved)
    assert lib.store.item(x)["watched"] == 1
    w.undo()
    assert h.until(lambda: heard.undone)
    assert lib.store.place_of(x)[0] == "arrivals" and lib.store.item(x)["watched"] != 1
    assert heard.notes == []


def test_a_followed_move_lands_once_for_the_numbers_and_a_join_ahead_never(lib, make_writer):
    """(Up next, the adversary's S1.) A move the numbers followed is landed for them exactly once, when its write is
    done; a join placed `ahead` (its own word, journalled) is no move of theirs and never lands one — a stray landing
    would let a resync read the store a move behind."""
    numbers = Recorder()
    w, heard = make_writer(numbers=numbers)
    show = lib.ids("now")[:4]
    w.move([show[3]], "now", before_id=show[0], label="moved")
    assert h.until(lambda: heard.saved)
    assert len(numbers.moves) == 1 and numbers.landings == 1
    piece = lib.store.item(show[0])["piece_id"]
    lib.store.split(piece, show[2])
    later = lib.store.item(show[2])["piece_id"]
    w.join([later, piece], label="joined", ahead=True)
    assert h.until(lambda: len(heard.saved) == 2)
    assert numbers.landings == 1


def test_a_move_the_store_puts_in_its_shows_episode_order_is_followed_where_the_store_put_it(lib, make_writer):
    """(Kura-EO.) A 6+ Months episode's *Up next* (a move to NOW, no anchor): the numbers follow the drop before the
    write (the top of NOW), but the store puts it after its show's episode 8 (`Store._into_show`). The writer sees it
    (`Change.show_order`): the numbers follow the store's place once more — never left at the top, never a full
    re-plan — and the window is told to let its own order go (`on_reread`), so the row shows where it really is."""
    from tests.test_library_store_episode_order import _episode
    w_ = names(lib.language)
    show = w_[154]
    ep8 = _episode(lib.store, lib.language, show, 8)
    lib.store.place([ep8], "top")
    ep9 = _episode(lib.store, lib.language, show, 9)
    lib.store.move([ep9], "goal")
    numbers = Recorder()
    w, heard = make_writer(numbers=numbers)
    w.move([ep9], "now", label="up next")
    assert h.until(lambda: heard.saved)
    assert lib.ids("now")[:2] == [ep8, ep9]
    assert numbers.moves == [([ep9], "now", None, None), ([ep9], "now", None, ep8)]
    assert h.until(lambda: heard.rereads == 1)          # (told after `on_saved`, on the writer's thread)
    assert numbers.resyncs == 0 and numbers.landings == 1
    a = lib.ids("now")[3]                               # a move the store leaves where it was asked: no second follow
    w.move([lib.ids("goal")[0]], "now", after_id=a, label="moved")
    assert h.until(lambda: len(heard.saved) == 2)
    assert len(numbers.moves) == 3 and heard.rereads == 1


def test_a_shows_row_the_store_sorts_by_episode_is_followed_item_by_item(lib, make_writer):
    """(Kura-EO 3.0.16.) A drag of a show's row reading 10, 8, 9 below another title: the store lands it 8, 9, 10
    (`Store._into_show`'s block sort). The numbers, which followed the drop as 10, 8, 9 (the engine keeps a block's own
    order), follow the store's order one item at a time — 8 after the target, 9 after 8, 10 after 9 — never a re-plan;
    the window lets its drop order go."""
    from tests.test_library_store_episode_order import _ten_eight_nine
    ep8, ep9, ep10 = _ten_eight_nine(lib.store, lib.language, names(lib.language)[168])
    target = lib.ids("now")[4]
    numbers = Recorder()
    w, heard = make_writer(numbers=numbers)
    w.move([ep10, ep8, ep9], "now", after_id=target, label="row")
    assert h.until(lambda: heard.saved)
    now = lib.ids("now")
    assert now[now.index(target) + 1:now.index(target) + 4] == [ep8, ep9, ep10]
    assert numbers.moves[1:] == [([ep8], "now", None, target), ([ep9], "now", None, ep8), ([ep10], "now", None, ep9)]
    assert h.until(lambda: heard.rereads == 1)
    assert numbers.resyncs == 0


def test_a_long_block_the_store_sorts_is_compared_once_never_followed_item_by_item(lib, make_writer):
    """Past `FOLLOW_EACH_MOST` items (each engine move copies the window's table and publishes) a sorted block isn't
    followed one item at a time: the numbers compare once after the write (one resync), the drop's own follow
    aside."""
    from tests.test_library_store_episode_order import _episode
    show = names(lib.language)[174]
    n = M.FOLLOW_EACH_MOST + 2
    eps = [_episode(lib.store, lib.language, show, e) for e in range(1, n + 1)]
    for ep in eps:
        lib.store.move([ep], "soon", in_order=False)    # each to Soon's top: the show reads n … 1 there
    soon = lib.ids("soon")
    at = soon.index(eps[-1])
    assert soon[at:at + n] == eps[::-1], "the setup"
    target = soon[at + n + 1]
    numbers = Recorder()
    w, heard = make_writer(numbers=numbers)
    w.move(eps[::-1], "soon", after_id=target, label="row")
    assert h.until(lambda: heard.saved)
    soon = lib.ids("soon")
    assert soon[soon.index(target) + 1:soon.index(target) + 1 + n] == eps
    assert len(numbers.moves) == 1 and h.until(lambda: numbers.resyncs >= 1)


def test_a_block_the_stores_rule_places_and_sorts_is_followed_item_by_item_too(lib, make_writer):
    """*Soon* of a show's episodes standing 10, 8, 9 in 6+ Months: the place is the store's rule (followed after the
    write, `numbered` "after") and the store sorts the block — the numbers follow it one item at a time: 8 at Soon's
    top, 9 after 8, 10 after 9."""
    from tests.test_library_store_episode_order import _episode
    show = names(lib.language)[171]
    ep10, ep8, ep9 = (_episode(lib.store, lib.language, show, n) for n in (10, 8, 9))
    lib.store.move([ep10, ep8, ep9], "goal")
    assert [i for i in lib.ids("goal") if i in (ep8, ep9, ep10)] == [ep10, ep8, ep9], "the setup"

    class Expecting(Recorder):                          # told before the write, as the window's `Numbers.expect`
        def expect(self, cmd):
            self.expected = cmd["op"]
    numbers = Expecting()
    w, heard = make_writer(numbers=numbers)
    w.place([ep10, ep8, ep9], "soon", label="soon")
    assert h.until(lambda: heard.saved)
    assert numbers.expected == "place", "the setup: the store's rule, followed after the write"
    assert lib.ids("soon")[:3] == [ep8, ep9, ep10]
    assert numbers.moves == [([ep8], "soon", None, None), ([ep9], "soon", None, ep8), ([ep10], "soon", None, ep9)]


def test_up_next_and_goal_by_the_rule_are_followed_by_the_numbers_before_their_write(lib, make_writer):
    """(Up next at 20,000 files.) ⋯ › Up next is the writer's `place(…, "top")` — `Store.place` moves the block to the
    tier's top — so the numbers follow it before the write, as a move (each was a full re-plan after the write, the
    reader's view of the save waiting on the numbers meanwhile); Goal's top too. *Soon* (the slot below the Soon line,
    the store's to find) and *after-show* are not: the numbers compare after their write, as before."""
    numbers = Recorder()
    w, heard = make_writer(numbers=numbers)
    now, goal = lib.ids("now"), lib.ids("goal")
    w.place([now[5]], "top", label="up next")
    assert h.until(lambda: heard.saved)
    assert lib.ids("now")[0] == now[5] and numbers.moves == [([now[5]], "now", None, None)] and numbers.landings == 1
    w.place([now[6]], "goal", label="goal")
    assert h.until(lambda: len(heard.saved) == 2)
    assert lib.ids("goal")[0] == now[6] and numbers.moves[-1] == ([now[6]], "goal", None, None)
    resyncs = numbers.resyncs
    w.place([now[7]], "soon", label="soon")
    assert h.until(lambda: len(heard.saved) == 3)
    assert len(numbers.moves) == 2 and numbers.landings == 2 and numbers.resyncs == resyncs + 1


class Expecting(Recorder):
    """`Recorder` with `Numbers.expect`: the moves whose result only the store knows are followed after the write."""

    def __init__(self):
        super().__init__()
        self.expects = 0

    def expect(self, landing):
        self.expects += 1
        landing["numbers_ahead"] = True


def test_a_nudge_and_a_soon_place_are_followed_once_from_where_the_store_put_them(lib, make_writer):
    """(Up next 2: one rule for every command that moves the order.) A nudge (`Store.nudge`'s group jumps) and *Soon* by
    its rule (the slot below the Soon line) are placed by the store alone: the numbers are told before the write that
    the order is about to move (`expect`: on its way), then follow the block to where the store put it — after the item
    just before it in its tier — and the write lands for them once; no compare after it (a nudge was a full re-plan of
    the whole order at each Alt+↑ / ↓ at 20,000 files)."""
    numbers = Expecting()
    w, heard = make_writer(numbers=numbers)
    now = lib.ids("now")
    w.nudge([now[4]], "up", label="up")
    assert h.until(lambda: heard.saved)
    after = lib.ids("now")
    at = after.index(now[4])
    assert at < 4 and numbers.moves == [([now[4]], "now", None, after[at - 1] if at else None)], numbers.moves
    assert numbers.expects == 1 and numbers.landings == 1 and numbers.resyncs == 0
    w.place([now[6]], "soon", label="soon")
    assert h.until(lambda: len(heard.saved) == 2)
    soon = lib.ids("soon")
    i = soon.index(now[6])
    assert numbers.moves[-1] == ([now[6]], "soon", None, soon[i - 1] if i else None), numbers.moves
    assert numbers.expects == 2 and numbers.landings == 2 and numbers.resyncs == 0


def test_where_the_store_put_a_block_is_read_in_its_own_tier_never_by_ords_across_tiers(lib):
    """(The adversary's hardening.) Each tier's `ord` is its own: a block read back after its write is the tier most of
    it is in, in that tier's order, with the item just before it there — never the lowest `ord` across tiers."""
    now, soon = lib.ids("now"), lib.ids("soon")
    tier, block, prev = M._placed(lib.store, [soon[3], now[2], soon[2]])
    assert tier == "soon" and block == [soon[2], soon[3]] and prev == soon[1]
    tier, block, prev = M._placed(lib.store, [now[0]])
    assert (tier, block, prev) == ("now", [now[0]], None)


def test_a_nudge_at_the_tiers_top_moves_nothing_and_lands_once(lib, make_writer):
    """A nudge up of the tier's first row writes nothing: the numbers were told, follow nothing, and the command lands
    for them once (never left on its way, which would hold every resync off)."""
    numbers = Expecting()
    w, heard = make_writer(numbers=numbers)
    w.nudge([lib.ids("now")[0]], "up", label="top")
    assert h.until(lambda: w.pending() == 0 and (heard.saved or heard.rereads))
    assert numbers.moves == [] and numbers.expects == numbers.landings == 1


def test_a_join_ahead_is_one_journalled_command_and_a_no_op_hands_its_label_back(lib, make_writer):
    """S5: the earlier part joins the later one in one command (`ahead` kept in the journal entry); a command that
    lands as nothing hands its label to `landed_empty`, so the window settles its ticket while others still wait."""
    w, heard = make_writer()
    show = lib.ids("now")[:4]
    piece = lib.store.item(show[0])["piece_id"]
    lib.store.split(piece, show[2])
    later = lib.store.item(show[2])["piece_id"]
    assert M._entry({"op": "join", "ids": [], "piece_ids": [later, piece], "ahead": True})["ahead"] is True
    w.join([later, piece], label="joined", ahead=True)
    assert h.until(lambda: heard.saved)
    assert {lib.store.item(i)["piece_id"] for i in show} == {later} and lib.ids("now")[:4] == show
    w.move([show[0]], "now", before_id=show[1], label="no-op")
    assert h.until(lambda: heard.rereads)
    assert w.landed_empty() == ["no-op"] and w.landed_empty() == []
def test_a_reader_let_go_is_freed_by_its_count_alone_and_its_numbers_then_refresh_nothing(lib):
    """W3.2 P0 (AD0-2): the numbers held the reader (`on_change` → the reader's refresh) and the reader held the
    numbers: a cycle only Python's collector frees — and the window process once froze the collector after every view,
    so a library a language switch let go (its whole copy, hundreds of thousands of objects at 20,000 files) was
    never freed. The numbers now hold the reader weakly: let go, it is freed at once, collector or not, and a late
    figure from its numbers refreshes nothing."""
    import gc
    import weakref
    opener, numbers, reader = M.open_library(lib.language, cache_file=None)
    reader.start()
    assert h.until(lambda: reader.view() is not None and reader.view().rows)
    reader.stop()
    assert reader._items == {} and reader._works == {}          # the copy let go at the stop, whoever holds it
    assert reader.view() is not None                            # (the last view stays: the window shows it meanwhile)
    gone = weakref.ref(reader)
    was = gc.isenabled()
    gc.disable()                                                # no collector: only a cycle-free reader goes
    try:
        del reader
        assert gone() is None
    finally:
        if was:
            gc.enable()
    numbers._call_change()                                      # nothing left to refresh: no error
    numbers.close()
    opener.close()


def test_a_stopped_reader_never_starts_again(lib):
    """W3.2 P0 (AD0-4): a reader a second language switch stopped before the window got to it is never started — no
    cache read, no store handle, no view published for a library that is no longer open."""
    _opener, numbers, reader = M.open_library(lib.language, cache_file=None)
    reader.stop()
    reader.start()
    assert reader._thread is None and reader.view() is None
    numbers.close()


# --- W3.3 P6: Settings' two store lines through the writer ---------------------------------------------------------- #
def _meta(lib, key):
    return lib.store.meta().get(key)


def test_settings_store_lines_are_written_by_the_writer_and_never_go_on_the_undo_stack(lib, make_writer):
    # *Soon starts after N files* moves the rows that cross it (the store's own rule); *Mine automatically: the top N*
    # sets the mine line. A Ctrl+Z in Current must never take a Settings value back: the row is where it changes.
    w, heard = make_writer()
    now = lib.ids("now")
    assert len(now) >= 2
    assert w.set_options(soon_line=len(now) - 1) is not None
    assert h.until(lambda: _meta(lib, "soon_line") == len(now) - 1)
    assert h.until(lambda: lib.ids("now") == now[:-1])                    # the last NOW file is Soon's first now
    assert lib.ids("soon")[0] == now[-1]
    assert w.set_options(mine_line=7) is not None
    assert h.until(lambda: _meta(lib, "mine_line") == 7)
    assert heard.saved == [] and not w.can_undo()
    assert h.until(lambda: heard.rereads >= 2)                           # the reader looks again after each
    assert w.pending() == 0 and journal(lib.language) is None


def test_settings_store_lines_with_nothing_to_set_or_a_negative_line_write_nothing(lib, make_writer):
    w, heard = make_writer()
    before = (_meta(lib, "soon_line"), _meta(lib, "mine_line"))
    assert w.set_options() is None
    with pytest.raises(ValueError):
        w.set_options(soon_line=-1)
    with pytest.raises(ValueError):
        w.set_options(mine_line=-3)
    assert w.pending() == 0
    assert (_meta(lib, "soon_line"), _meta(lib, "mine_line")) == before
    w.set_options(mine_line=_meta(lib, "mine_line") or 20)                # (written or the same: the reader looks again)
    assert h.until(lambda: heard.rereads >= 1)
    assert heard.notes == []


def test_a_store_line_set_while_the_store_is_busy_is_journalled_and_replayed_after_a_crash(lib, make_writer,
                                                                                          short_lock_wait):
    # A busy store (a sync holding it) queues the Settings change with the moves; a crash before it lands leaves it in
    # the journal and the next start writes it.
    w, heard = make_writer()
    holder = LockHolder(lib.db)
    w.set_options(mine_line=5)
    assert h.until(lambda: journalled(lib.language) == [("set_options", [])])
    assert journal(lib.language)["pending"][0]["mine_line"] == 5
    w._abandon()
    holder.release()
    assert _meta(lib, "mine_line") != 5
    w2, heard2 = make_writer()
    assert w2.replay()
    assert h.until(lambda: _meta(lib, "mine_line") == 5)
    assert h.until(lambda: journal(lib.language) is None)
    assert heard2.notes == [] and heard2.saved == []


def test_a_store_line_on_a_read_only_store_is_refused_before_it_is_queued(lib, make_writer):
    w, heard = make_writer()
    lib.close()
    ls.mark_damaged(lib.db, "test: a damaged store")
    assert h.until(lambda: not w.can_write(), seconds=M.MODE_RECHECK_S * 3)
    assert w.set_options(soon_line=1) is None and w.pending() == 0


def test_a_move_queued_behind_a_soon_line_that_moved_its_row_survives_a_crash(lib, make_writer):
    # The line moves NOW's last file into Soon; a drag of that file queued behind the line, then a crash
    # right after the line lands: the replay must apply the learner's move, never list it as "changed since".
    heard = Heard()
    kw = heard.kw()
    w = None

    def crash_after_the_line():
        with w._cond:
            w._abandoned = True                         # the crash: the thread stops at its next look
            w._cond.notify_all()
    kw["on_reread"] = crash_after_the_line
    w = M.Writer(lib.opener(), lib.language, journal_file=M.journal_path(lib.language), retry=0.05, words=WORDS, **kw)
    w.start()
    now, goal = lib.ids("now"), lib.ids("goal")
    w.hold()
    w.set_options(soon_line=len(now) - 1)
    w.move([now[-1]], "goal", before_id=goal[0])
    assert h.until(lambda: len(journalled(lib.language)) == 2)
    w.release()
    assert h.until(lambda: _meta(lib, "soon_line") == len(now) - 1)
    assert h.until(lambda: not w._thread.is_alive())
    assert journalled(lib.language) == [("move", [now[-1]])]
    w2, heard2 = make_writer()
    assert w2.replay()
    assert h.until(lambda: lib.ids("goal")[:1] == [now[-1]])
    assert heard2.notes == []


# --- W3.2 H: the last fix round before landings 1 + 2's --all ------------------------------------------------------ #
def test_H_F1_a_record_that_cant_be_read_is_counted_and_the_other_downloads_still_register(lib, make_writer):
    """One file's pairing record raising dropped the whole register — the other downloads never reached the
    library (Processed is walked by no sync) and `done` never came. Now that one is counted, the rest register."""
    lib.store.set_library_options(arrivals_on=True)
    w, heard = make_writer()
    words = names(lib.language)
    bad = _download(lib, words[90], words[91], "qqqqqqqqqqq")
    good = _download(lib, words[92], words[91], "rrrrrrrrrrr")
    keyed = _keyed(_yt(words[91]))

    def pairing(path):
        if path == bad:
            raise RuntimeError("its sidecar can't be read")
        return keyed(path)
    told = []
    w.register([bad, good], pairing, done=lambda *n: told.append(n))
    assert h.until(lambda: told)
    assert told == [(1, 0, 1)] and _tier_of(lib, bad) is None and _tier_of(lib, good) == "arrivals"


def test_H_F1_a_register_with_no_record_queues_nothing_and_still_says_done(lib, make_writer):
    """No records (every one unreadable, or no content file) left `done` uncalled — the caller's line waited
    for ever. Now nothing is queued or journalled and `done(0, 0, missed)` comes once."""
    lib.store.set_library_options(arrivals_on=True)
    w, heard = make_writer()
    words = names(lib.language)
    only = _download(lib, words[93], words[94], "sssssssssss")

    def pairing(path):
        raise RuntimeError("its sidecar can't be read")
    told = []
    w.register([only], pairing, done=lambda *n: told.append(n))
    assert h.until(lambda: told)
    assert told == [(0, 0, 1)] and w.pending() == 0 and journal(lib.language) is None
    assert _tier_of(lib, only) is None


def test_H_C2_an_imports_undo_keeps_the_row_of_a_file_it_listed_where_it_was(lib, make_writer, tmp_path):
    """C2: a file already in Finished's folder with no row (lesson.mp3 put there by hand) is listed where it is, never
    copied; the import's Undo took its new row out too — and Finished's folder is never walked, so it was never listed
    again. Now only the copies' rows go; an import of such files alone has nothing to undo."""
    w, heard = make_writer()
    copied = ls.copy_into_finished(lib.data_dir, [_outside_file(str(tmp_path / "Downloads"), lib.language)])
    words = names(lib.language)
    there = os.path.join(lib.data_dir, ls.GRADUATED_FOLDER, words[64] + ".txt")
    with open(there, "w", encoding="utf-8") as f:
        f.write(words[64] + "\n")
    listed = f"{ls.GRADUATED_FOLDER}/{os.path.basename(there)}"
    w.import_finished(copied + [listed], copied=copied, label="imported")
    assert h.until(lambda: heard.saved)
    w.undo()
    assert h.until(lambda: heard.undone)
    assert lib.store.item_id(copied[0]) is None, "the copy's row went with its file"
    row = lib.store.item_id(listed)
    assert row is not None and lib.store.place_of(row)[0] == "graduated" and os.path.exists(there)
    alone = os.path.join(lib.data_dir, ls.GRADUATED_FOLDER, words[65] + ".txt")
    with open(alone, "w", encoding="utf-8") as f:
        f.write(words[65] + "\n")
    rel = f"{ls.GRADUATED_FOLDER}/{os.path.basename(alone)}"
    w.import_finished([rel], label="alone")
    assert h.until(lambda: len(heard.saved) == 2)
    w.undo()
    assert h.until(lambda: WORDS["cant_undo"] in heard.notes)
    assert lib.store.item_id(rel) is not None and os.path.exists(alone)


def _left_behind(lib, w, holder, queue):
    """A command that landed before the crash with its journal entry left behind: queued behind another program's
    save (journalled), the entry kept, landed once the save let go, then the crash and the entry written back."""
    queue()
    assert h.until(lambda: len(journalled(lib.language)) == 1)
    stale = journal(lib.language)
    holder.release()
    assert h.until(lambda: not w.pending() and journal(lib.language) is None)
    w._abandon()
    M._write_json(M.journal_path(lib.language), stale)


def test_H_C3_a_remove_that_landed_before_the_crash_replays_as_done_never_couldnt_be_applied(lib, make_writer,
                                                                                           short_lock_wait):
    """C3: a Remove whose entry outlived its landing replayed as *couldn't be applied* (its rows gone read as changed):
    a false line the learner would act on. Its rows in the trash as it left them: done, quietly."""
    w, heard = make_writer()
    x, y = lib.ids("soon")[2], lib.ids("soon")[3]
    files = [_file(lib, i) for i in (x, y)]
    _left_behind(lib, w, LockHolder(lib.db), lambda: w.remove([x, y]))
    assert lib.store.item(x) is None and not any(os.path.exists(f) for f in files)
    w2, heard2 = make_writer()
    assert w2.replay()
    assert h.until(lambda: journal(lib.language) is None and not w2.pending())
    assert heard2.notes == [] and lib.store.item(x) is None and lib.store.item(y) is None
    assert len([r for r in lib.store.trash_rows() if r["item_id"] in (x, y) and not r["restored_at"]]) == 2


def test_H_C3_a_put_back_that_landed_before_the_crash_replays_as_done(lib, make_writer, short_lock_wait):
    w, heard = make_writer()
    x = lib.ids("soon")[3]
    gone = lib.store.remove([x], {x: ls.trash_file(lib.data_dir, lib.store.item(x)["rel_path"])})
    _left_behind(lib, w, LockHolder(lib.db), lambda: w.restore(gone.trash_ids))
    assert lib.store.item(x) is not None
    w2, heard2 = make_writer()
    assert w2.replay()
    assert h.until(lambda: journal(lib.language) is None and not w2.pending())
    assert heard2.notes == [] and lib.store.item(x) is not None and os.path.exists(_file(lib, x))


def test_H_F2_a_replayed_import_the_store_refuses_trashes_its_copies_never_leaves_them_unlisted(lib, make_writer,
                                                                                               tmp_path):
    """A replayed import that never landed (the store read-only at the next start) kept its copies — in Finished's
    folder, which no sync walks: there for ever, listed nowhere. Its copies with no row now go to the trash."""
    w, heard = make_writer()
    copied = ls.copy_into_finished(lib.data_dir, [_outside_file(str(tmp_path / "Downloads"), lib.language)])
    path = os.path.join(lib.data_dir, *copied[0].split("/"))
    w.hold()                                            # a drag: the import waits in the queue, journalled
    w.import_finished(copied, copied=copied)
    assert h.until(lambda: [op for op, _i in journalled(lib.language)] == ["import_finished"])
    w._abandon()                                        # the crash
    w2, heard2 = make_writer()
    w2.hold()
    assert w2.replay()
    assert h.until(lambda: w2.pending() == 1)
    lib.close()
    ls.mark_damaged(lib.db, "test: a damaged store")
    assert h.until(lambda: not w2.can_write(), seconds=M.MODE_RECHECK_S * 3)
    w2.release()
    assert h.until(lambda: w2.pending() == 0)
    # (the command leaves the queue first, then its copies go: on a loaded machine that can be a moment later)
    assert h.until(lambda: not os.path.exists(path)), "its copy went to the trash"
    assert any(n.startswith(os.path.splitext(os.path.basename(path))[0]) for n in
               os.listdir(os.path.join(lib.data_dir, ".trash")))


def test_H_F2_a_replayed_import_that_failed_keeps_a_copy_the_store_lists_and_trashes_one_it_doesnt(
        lib, make_writer, tmp_path, monkeypatch):
    """The other half: a copy whose row the store holds (it landed once, changed since) is the learner's listed
    file — never trashed by the replay; only the copy with no row goes."""
    w, heard = make_writer()
    downloads = str(tmp_path / "Downloads")
    first = ls.copy_into_finished(lib.data_dir, [_outside_file(downloads, lib.language)])
    second = ls.copy_into_finished(lib.data_dir, [_outside_file(os.path.join(downloads, "b"), lib.language, "b")])
    lib.store.import_finished([os.path.join(lib.data_dir, *first[0].split("/"))])   # the first landed once
    w.hold()
    w.import_finished(first + second, copied=first + second)
    assert h.until(lambda: [op for op, _i in journalled(lib.language)] == ["import_finished"])
    w._abandon()

    def fails(self, paths):
        raise ls.NotInLibrary("not in the library: a folder moved meanwhile")
    monkeypatch.setattr(ls.Store, "import_finished", fails)
    w2, heard2 = make_writer()
    assert w2.replay()
    assert h.until(lambda: journal(lib.language) is None and w2.pending() == 0)
    assert os.path.exists(os.path.join(lib.data_dir, *first[0].split("/"))), "a listed file stays"
    assert not os.path.exists(os.path.join(lib.data_dir, *second[0].split("/"))), "an unlisted copy goes"


def test_H_T2_the_writer_says_when_it_stopped(lib, make_writer):
    w, heard = make_writer()
    assert not w.stopped()
    w.finish(time.monotonic() + 1)
    assert w.stopped()


# --- P-LF-4: a title dropped on another (`Writer.join(..., titles=True)`: how="titles") ---------------------------- #
def _two_titles(lib):
    """Two titles' parts in 6+ Months: (target piece, its items, the other title's piece, its items)."""
    store = lib.store
    shows = [i for i in lib.ids("goal") if store.item(i)["parent_folder"]]
    a = shows[0]
    b = next(i for i in shows if store.item(i)["work_id"] != store.item(a)["work_id"])
    pa, pb = store.item(a)["piece_id"], store.item(b)["piece_id"]
    members = lambda p: [r[0] for r in store.conn.execute(               # noqa: E731
        "SELECT id FROM items WHERE piece_id = ? ORDER BY ord, id", (p,))]
    return pa, members(pa), pb, members(pb)


def _works_of(lib, ids):
    return [lib.store.item(i)["work_id"] for i in ids]


def test_P_LF_4_a_title_join_given_while_the_store_is_busy_is_journalled_lands_as_one_title_and_undoes(
        lib, make_writer, short_lock_wait):
    """A busy store queues the join of two titles (journalled with its `titles`, never dropped); freed, it lands as one
    title and one part, and its one Undo makes them two titles in two parts again, every row back in its place."""
    w, heard = make_writer()
    pa, ma, pb, mb = _two_titles(lib)
    wa, wb = _works_of(lib, ma[:1] + mb[:1])
    order = lib.ids("goal")
    holder = LockHolder(lib.db)
    try:
        assert w.join([pa, pb], label="joined", titles=True) is not None
        assert h.until(lambda: journalled(lib.language) == [("join", [])])
        entry = journal(lib.language)["pending"][0]
        assert entry["how"] == "titles" and entry["piece_ids"] == [pa, pb]     # LM11: `titles=True` is how="titles"
        assert _works_of(lib, mb) == [wb] * len(mb)                       # nothing written while busy
    finally:
        holder.release()
    assert h.until(lambda: heard.saved)
    assert heard.saved[0][1] == "joined" and journal(lib.language) is None
    assert _works_of(lib, ma + mb) == [wa] * (len(ma) + len(mb))
    assert {lib.store.item(i)["piece_id"] for i in ma + mb} == {pa}
    w.undo(label="undo")
    assert h.until(lambda: heard.undone)
    assert _works_of(lib, ma) == [wa] * len(ma) and _works_of(lib, mb) == [wb] * len(mb)
    assert {lib.store.item(i)["piece_id"] for i in mb} == {pb} and lib.ids("goal") == order


def test_P_LF_4_a_title_join_replayed_after_a_crash_still_joins_the_titles(lib, make_writer, short_lock_wait):
    """The journal keeps `titles`: a join of two titles queued before a crash is replayed as one (without it the
    store would refuse two titles' parts and the drop would be lost)."""
    w, heard = make_writer()
    pa, ma, pb, mb = _two_titles(lib)
    wa = _works_of(lib, ma[:1])[0]
    holder = LockHolder(lib.db)
    w.join([pa, pb], titles=True)
    assert h.until(lambda: journalled(lib.language) == [("join", [])])
    w._abandon()
    holder.release()
    w2, heard2 = make_writer()
    assert w2.replay()
    assert h.until(lambda: journal(lib.language) is None)
    assert h.until(lambda: _works_of(lib, mb) == [wa] * len(mb))
    assert {lib.store.item(i)["piece_id"] for i in ma + mb} == {pa} and heard2.notes == []


def test_P_LF_4_a_title_join_refused_on_a_read_only_store_and_one_that_meets_it_says_why_and_writes_nothing(
        lib, make_writer):
    w, heard = make_writer()
    pa, ma, pb, mb = _two_titles(lib)
    wb = _works_of(lib, mb[:1])[0]
    w.hold()
    assert w.join([pa, pb], titles=True) is not None                 # accepted while the store could be written
    ls.mark_damaged(lib.db, "test: damaged mid-drag")
    w.release()
    assert h.until(lambda: heard.notes)
    assert heard.notes == [WORDS["read_only"].format(reason="damaged")]
    assert heard.saved == [] and w.pending() == 0
    assert h.until(lambda: not w.can_write(), seconds=M.MODE_RECHECK_S * 3)
    assert w.join([pa, pb], titles=True) is None and w.pending() == 0  # refused before anything is painted
    os.remove(ls.damaged_marker(lib.db))
    assert _works_of(lib, mb) == [wb] * len(mb) and {lib.store.item(i)["piece_id"] for i in mb} == {pb}


# --- LM11: user-made groups through the writer (`group`, `add_to_group`, `ungroup`, `rename_piece`, `join(how=)`) --- #
def _group_state(lib):
    """Each tier's order, each item's piece and work, each piece's title and kind: what an Undo puts back."""
    store = lib.store
    return ({t: store.ids(t) for t in ls.TIERS}, dict(store.conn.execute("SELECT id, piece_id FROM items")),
            dict(store.conn.execute("SELECT id, work_id FROM items")),
            sorted(store.conn.execute("SELECT id, title, kind FROM pieces")),
            sorted(store.conn.execute("SELECT id, title, titles FROM works")))     # LM11b: a merge's titles back


def _kind_of(lib, piece):
    row = lib.store.conn.execute("SELECT kind, title FROM pieces WHERE id = ?", (piece,)).fetchone()
    return tuple(row) if row else None


def _third(lib):
    """A third title's piece (Soon) and its items."""
    store = lib.store
    c = next(i for i in lib.ids("soon") if store.item(i)["parent_folder"])
    pc = store.item(c)["piece_id"]
    return pc, [r[0] for r in store.conn.execute("SELECT id FROM items WHERE piece_id = ? ORDER BY ord, id", (pc,))]


def _group_op(lib, w, op, titles):
    """Queue `op` on the writer over `titles` (`_grouped_first`'s); -> a check of what it leaves once it landed."""
    pa, ma, pb, mb = titles
    store = lib.store
    word = names(lib.language)[44]
    if op == "join":
        w.join([pa, pb], how="group", label=op)
        return lambda: _kind_of(lib, pa) == ("group", None) and {store.item(i)["piece_id"] for i in ma + mb} == {pa}
    if op == "group":
        w.group(item_ids=[ma[1], mb[2]], label=op)
        return lambda: store.item(ma[1])["piece_id"] == store.item(mb[2])["piece_id"] and \
           _kind_of(lib, store.item(ma[1])["piece_id"])[0] == "group"
    if op == "add_to_group":
        pc, mc = _third(lib)
        w.add_to_group(pa, piece_ids=[pc], label=op)
        return lambda: {store.item(i)["piece_id"] for i in mc} == {pa}
    if op == "merge_works":                     # LM11b fix round: the titles alone, every row where it was
        wa, wb = _works_of(lib, ma[:1] + mb[:1])
        where = {i: (store.item(i)["tier"], store.item(i)["ord"], store.item(i)["piece_id"]) for i in ma + mb}
        w.merge_works(wa, [wb], label=op)
        return lambda: _works_of(lib, ma + mb) == [wa] * (len(ma) + len(mb)) and store._work_row(wb) is None and \
            {i: (store.item(i)["tier"], store.item(i)["ord"], store.item(i)["piece_id"]) for i in ma + mb} == where
    if op == "ungroup":
        w.ungroup(pa, label=op)
        return lambda: store.item(ma[0])["piece_id"] != store.item(mb[0])["piece_id"] and \
           _kind_of(lib, store.item(mb[0])["piece_id"])[0] == "run"
    w.rename_piece(pa, word, label=op)
    return lambda: _kind_of(lib, pa) == ("group", word)


def _grouped_first(lib, op):
    """Two titles' parts (read before any group); for the commands that act on a group, grouped on the store first."""
    titles = _two_titles(lib)
    if op not in ("join", "group", "merge_works"):
        lib.store.join([titles[0], titles[2]], how="group")
    return titles


GROUP_OPS = ["join", "group", "add_to_group", "ungroup", "rename_piece", "merge_works"]


@pytest.mark.parametrize("op", GROUP_OPS)
def test_LM11_each_group_command_lands_as_one_change_and_its_undo_puts_the_exact_state_back(lib, make_writer, op):
    """Every group command is one change on the Undo stack; Undo puts back each row, piece, kind and name."""
    w, heard = make_writer()
    titles = _grouped_first(lib, op)
    before = _group_state(lib)
    landed = _group_op(lib, w, op, titles)
    assert h.until(lambda: heard.saved)
    assert heard.saved[0][1] == op and landed()
    w.undo(label="undo")
    assert h.until(lambda: heard.undone)
    assert _group_state(lib) == before


@pytest.mark.parametrize("op", GROUP_OPS)
def test_LM11_a_group_command_queued_before_a_crash_is_replayed_once_and_lands(lib, make_writer, short_lock_wait, op):
    """A busy store queues the command (journalled with everything it needs); after a crash the next writer replays it
    and it lands as given — never lost, never twice."""
    w, heard = make_writer()
    titles = _grouped_first(lib, op)
    holder = LockHolder(lib.db)
    try:
        landed = _group_op(lib, w, op, titles)
        assert h.until(lambda: [e[0] for e in journalled(lib.language)] == [op])
        assert not landed(), "nothing written while busy"
        w._abandon()
    finally:
        holder.release()
    w2, heard2 = make_writer()
    assert w2.replay()
    assert h.until(lambda: journal(lib.language) is None)
    assert h.until(landed) and heard2.notes == []


def test_LM11_a_journal_entry_of_mados_titles_join_replays_as_how_titles(lib, make_writer):
    """A journal written by the window's first build (`"titles": true` on a join) replays as `how="titles"`: one title,
    one part."""
    pa, ma, pb, mb = _two_titles(lib)
    wa = _works_of(lib, ma[:1])[0]
    path = M.journal_path(lib.language)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump({"version": M.JOURNAL_VERSION, "language": lib.language,
                   "pending": [{"op": "join", "ids": [], "piece_ids": [pa, pb], "titles": True}]}, f)
    w, heard = make_writer()
    assert w.replay()
    assert h.until(lambda: journal(lib.language) is None)
    assert h.until(lambda: _works_of(lib, mb) == [wa] * len(mb))
    assert {lib.store.item(i)["piece_id"] for i in ma + mb} == {pa}


def test_LM11_a_titles_join_the_ids_refuse_says_why_and_writes_nothing(lib, make_writer):
    """*Same show as…* on two titles AniList says are different: the store's reason reaches the window as a note."""
    w, heard = make_writer()
    pa, ma, pb, mb = _two_titles(lib)
    wa, wb = _works_of(lib, ma[:1] + mb[:1])
    with lib.store._writing():
        lib.store.conn.execute("UPDATE works SET anilist_id = 7 WHERE id = ?", (wa,))
        lib.store.conn.execute("UPDATE works SET anilist_id = 8 WHERE id = ?", (wb,))
    w.join([pa, pb], how="titles")
    assert h.until(lambda: heard.notes)
    assert heard.notes == [WORDS["failed"].format(error=ls.TITLES_APART["anilist_id"])]
    assert _works_of(lib, mb) == [wb] * len(mb) and heard.saved == []


@pytest.mark.parametrize("op", GROUP_OPS)
def test_LM11_a_group_command_that_landed_but_left_its_entry_is_let_go_quietly(lib, make_writer, short_lock_wait, op):
    """The race the journal can lose (W3.2 H C3): the command landed, its entry left behind; at the restart its
    replay finds what it writes already there and lets it go — no "couldn't be done" note, nothing written twice."""
    w, heard = make_writer()
    titles = _grouped_first(lib, op)
    holder = LockHolder(lib.db)
    landed = []
    stale = _stale(lib, w, holder, lambda: landed.append(_group_op(lib, w, op, titles)))
    assert h.until(landed[0])
    after = _group_state(lib)
    w._abandon()
    M._write_json(M.journal_path(lib.language), stale)
    w2, heard2 = make_writer()
    assert w2.replay()
    assert h.until(lambda: journal(lib.language) is None)
    time.sleep(0.3)
    assert heard2.notes == [] and _group_state(lib) == after


# --- LM11b fix round: *Same show as…* through the writer — the titles alone, nothing moves (no file changes section) #
def test_LM11b_same_show_as_is_one_journalled_merge_of_the_titles_and_moves_no_file(lib, make_writer,
                                                                                    short_lock_wait):
    """A busy store queues the merge (journalled with both titles and what they are as queued); freed, it lands as one
    title — the kept one's name — and every file keeps its tier, place and part (the learner asked "make B part of A",
    never "move B")."""
    w, heard = make_writer()
    pa, ma, pb, mb = _two_titles(lib)
    store = lib.store
    wa, wb = _works_of(lib, ma[:1] + mb[:1])
    name = store._work_row(wa)["title"]
    where = {t: store.ids(t) for t in ls.TIERS}
    pieces = {i: store.item(i)["piece_id"] for i in ma + mb}
    holder = LockHolder(lib.db)
    try:
        assert w.merge_works(wa, [wb], label="merged") is not None
        assert h.until(lambda: journalled(lib.language) == [("merge_works", [])])
        entry = journal(lib.language)["pending"][0]
        assert entry["work_id"] == wa and entry["work_ids"] == [wb] and entry["before"], "kept with its titles"
        assert _works_of(lib, mb) == [wb] * len(mb)                       # nothing written while busy
    finally:
        holder.release()
    assert h.until(lambda: heard.saved)
    assert heard.saved[0][1] == "merged" and journal(lib.language) is None
    assert _works_of(lib, ma + mb) == [wa] * (len(ma) + len(mb)) and store._work_row(wa)["title"] == name
    assert {t: store.ids(t) for t in ls.TIERS} == where
    assert {i: store.item(i)["piece_id"] for i in ma + mb} == pieces


def test_LM11b_a_merge_the_ids_refuse_says_why_and_writes_nothing(lib, make_writer):
    w, heard = make_writer()
    pa, ma, pb, mb = _two_titles(lib)
    wa, wb = _works_of(lib, ma[:1] + mb[:1])
    with lib.store._writing():
        lib.store.conn.execute("UPDATE works SET tmdb_id = 7 WHERE id = ?", (wa,))
        lib.store.conn.execute("UPDATE works SET tmdb_id = 8 WHERE id = ?", (wb,))
    w.merge_works(wa, [wb])
    assert h.until(lambda: heard.notes)
    assert heard.notes == [WORDS["failed"].format(error=ls.TITLES_APART["tmdb_id"])]
    assert _works_of(lib, mb) == [wb] * len(mb) and heard.saved == [] and lib.store._work_row(wb) is not None


def test_LM11b_a_merge_is_refused_on_a_read_only_store_and_one_that_meets_it_says_why_and_writes_nothing(
        lib, make_writer):
    w, heard = make_writer()
    pa, ma, pb, mb = _two_titles(lib)
    wa, wb = _works_of(lib, ma[:1] + mb[:1])
    w.hold()
    assert w.merge_works(wa, [wb]) is not None                       # accepted while the store could be written
    ls.mark_damaged(lib.db, "test: damaged mid-drag")
    w.release()
    assert h.until(lambda: heard.notes)
    assert heard.notes == [WORDS["read_only"].format(reason="damaged")]
    assert heard.saved == [] and w.pending() == 0
    assert h.until(lambda: not w.can_write(), seconds=M.MODE_RECHECK_S * 3)
    assert w.merge_works(wa, [wb]) is None and w.pending() == 0      # refused before anything is painted
    os.remove(ls.damaged_marker(lib.db))
    assert _works_of(lib, mb) == [wb] * len(mb)


def test_LM11b_a_queued_merge_whose_title_changed_meanwhile_is_listed_and_never_written(lib, make_writer,
                                                                                        short_lock_wait):
    """Queued before a crash; meanwhile another window renamed the title it was to merge: the replay says it couldn't
    be done and merges nothing (the learner may no longer mean it)."""
    w, heard = make_writer()
    pa, ma, pb, mb = _two_titles(lib)
    wa, wb = _works_of(lib, ma[:1] + mb[:1])
    holder = LockHolder(lib.db)
    try:
        w.merge_works(wa, [wb])
        assert h.until(lambda: [e[0] for e in journalled(lib.language)] == ["merge_works"])
        w._abandon()
    finally:
        holder.release()
    lib.store.rename_work(wb, names(lib.language)[45])
    w2, heard2 = make_writer()
    assert w2.replay()
    assert h.until(lambda: journal(lib.language) is None and heard2.notes)
    assert heard2.notes == [WORDS["crash_one"]]
    assert _works_of(lib, mb) == [wb] * len(mb)


def test_LM11b_a_queued_merge_whose_kept_title_changed_meanwhile_is_listed_and_never_written(lib, make_writer,
                                                                                             short_lock_wait):
    """The title the merge keeps counts as queued too: renamed meanwhile by another window, the learner's "make B part
    of A" may no longer mean that A — the replay says it couldn't be done and merges nothing."""
    w, heard = make_writer()
    pa, ma, pb, mb = _two_titles(lib)
    wa, wb = _works_of(lib, ma[:1] + mb[:1])
    holder = LockHolder(lib.db)
    try:
        w.merge_works(wa, [wb])
        assert h.until(lambda: [e[0] for e in journalled(lib.language)] == ["merge_works"])
        w._abandon()
    finally:
        holder.release()
    lib.store.rename_work(wa, names(lib.language)[45])
    w2, heard2 = make_writer()
    assert w2.replay()
    assert h.until(lambda: journal(lib.language) is None and heard2.notes)
    assert heard2.notes == [WORDS["crash_one"]]
    assert _works_of(lib, mb) == [wb] * len(mb)


def test_LM11b_a_merge_moves_no_file_so_the_numbers_are_never_asked_again(lib, make_writer):
    """A merge changes no order (S19: only what changed): once it lands, the drop numbers stand — never worked out
    again, as after a rename or an ungroup."""
    numbers = Recorder()
    w, heard = make_writer(numbers=numbers)
    pa, ma, pb, mb = _two_titles(lib)
    wa, wb = _works_of(lib, ma[:1] + mb[:1])
    w.merge_works(wa, [wb], label="merged")
    assert h.until(lambda: heard.saved)
    assert _works_of(lib, mb) == [wa] * len(mb)
    time.sleep(0.2)
    assert numbers.resyncs == 0 and numbers.moves == []


def test_LM11b_a_merge_queued_behind_the_users_own_write_of_its_title_still_lands(lib, make_writer, short_lock_wait):
    """His own two clicks are never a change "meanwhile": a merge queued behind a write of the same title takes what
    that write left as its *as queued* (`_keys` names both titles)."""
    w, heard = make_writer()
    pa, ma, pb, mb = _two_titles(lib)
    wa, wb = _works_of(lib, ma[:1] + mb[:1])
    holder = LockHolder(lib.db)
    try:
        w.set_media_type([wb], "anime")
        w.merge_works(wa, [wb])
        assert h.until(lambda: [e[0] for e in journalled(lib.language)] == ["set_media_type", "merge_works"])
        w._abandon()
    finally:
        holder.release()
    w2, heard2 = make_writer()
    assert w2.replay()
    assert h.until(lambda: journal(lib.language) is None)
    time.sleep(0.3)
    assert heard2.notes == [] and _works_of(lib, mb) == [wa] * len(mb)


def test_LM11b_a_merge_naming_no_other_title_is_never_taken_as_done():
    """`_done` on a merge naming only the kept title (or none): never "landed before the crash"."""
    import contextlib

    class Store:
        def _reading(self):
            return contextlib.nullcontext()
    assert M._done(Store(), {"op": "merge_works", "work_id": 5, "work_ids": [5]}) is False
    assert M._done(Store(), {"op": "merge_works", "work_id": 5, "work_ids": []}) is False


def test_LM11_a_queued_group_whose_episode_changed_part_meanwhile_is_listed_and_never_written(lib, make_writer,
                                                                                               short_lock_wait):
    """A group of selected episodes queued before a crash: one of them was put in another part meanwhile (another
    window's *Split here*) — the replay says it couldn't be done and groups nothing."""
    w, heard = make_writer()
    pa, ma, pb, mb = _two_titles(lib)
    holder = LockHolder(lib.db)
    try:
        w.group(item_ids=[ma[1], mb[2]])
        assert h.until(lambda: [e[0] for e in journalled(lib.language)] == ["group"])
        assert journal(lib.language)["pending"][0]["before"], "journalled with each episode's part as queued"
        w._abandon()
    finally:
        holder.release()
    lib.store.split(pa, ma[1])
    w2, heard2 = make_writer()
    assert w2.replay()
    assert h.until(lambda: journal(lib.language) is None and heard2.notes)
    assert heard2.notes == [WORDS["crash_one"]]
    assert lib.store.item(ma[1])["piece_id"] != lib.store.item(mb[2])["piece_id"]


@pytest.mark.parametrize("op", ["rename_piece", "ungroup", "add_to_group"])
def test_LM11_G6_the_users_own_move_then_a_group_command_both_queued_before_a_crash_both_replay(lib, make_writer,
                                                                                                short_lock_wait, op):
    """Two clicks of his own before a crash — an episode taken out of a group, then Rename group / Ungroup / a drop onto
    it: the replay lands the move, then checks the group command against what the move left (never "couldn't be
    done": the user's own clicks are no change "meanwhile")."""
    store = lib.store
    pa, ma, pb, mb = _two_titles(lib)
    store.join([pa, pb], how="group")
    loose = next(i for i in lib.ids("now") if not store.item(i)["parent_folder"])
    w, heard = make_writer()
    holder = LockHolder(lib.db)
    try:
        w.move([mb[-1]], "now", before_id=lib.ids("now")[0])     # an episode taken out of the group
        if op == "rename_piece":
            w.rename_piece(pa, names(lib.language)[51])
        elif op == "ungroup":
            w.ungroup(pa)
        else:
            w.add_to_group(pa, item_ids=[loose])
        assert h.until(lambda: [e[0] for e in journalled(lib.language)] == ["move", op])
        w._abandon()
    finally:
        holder.release()
    w2, heard2 = make_writer()
    assert w2.replay()
    assert h.until(lambda: journal(lib.language) is None)
    time.sleep(0.3)
    assert heard2.notes == []
    row = store.conn.execute("SELECT kind, title FROM pieces WHERE id = ?", (pa,)).fetchone()
    if op == "rename_piece":
        assert row == ("group", names(lib.language)[51])
    elif op == "ungroup":
        assert row is None or row[0] == "run"
    else:
        assert store.item(loose)["piece_id"] == pa
    assert store.item(mb[-1])["tier"] == "now"


def test_LM11_G7_a_queued_group_of_one_parts_episodes_apart_is_replayed_never_taken_as_done(lib, make_writer,
                                                                                           short_lock_wait):
    """*Group…* of two episodes of one part with another between them, queued before a crash: as queued they are in
    one piece already, which is not what the command makes — the replay runs it (the two side by side, a part of their
    own), quietly."""
    store = lib.store
    pa, ma, pb, mb = _two_titles(lib)
    w, heard = make_writer()
    holder = LockHolder(lib.db)
    try:
        w.group(item_ids=[ma[0], ma[2]])
        assert h.until(lambda: [e[0] for e in journalled(lib.language)] == ["group"])
        w._abandon()
    finally:
        holder.release()
    w2, heard2 = make_writer()
    assert w2.replay()
    assert h.until(lambda: journal(lib.language) is None)
    time.sleep(0.3)
    assert heard2.notes == []
    piece = store.item(ma[0])["piece_id"]
    assert store.item(ma[2])["piece_id"] == piece
    assert [r[0] for r in store.conn.execute("SELECT id FROM items WHERE piece_id = ? ORDER BY ord, id",
                                             (piece,))] == [ma[0], ma[2]]


def test_LM11_G7_a_queued_group_another_window_made_in_the_other_order_meanwhile_is_listed(lib, make_writer,
                                                                                          short_lock_wait):
    """*Group…* of A then B queued before a crash; another window grouped B then A meanwhile: everything is in one
    piece, but not as this command asks (A's episodes first) — it isn't taken as landed: listed, nothing written."""
    store = lib.store
    pa, ma, pb, mb = _two_titles(lib)
    w, heard = make_writer()
    holder = LockHolder(lib.db)
    try:
        w.group(piece_ids=[pa, pb])
        assert h.until(lambda: [e[0] for e in journalled(lib.language)] == ["group"])
        w._abandon()
    finally:
        holder.release()
    store.join([pb, pa], how="group")                           # another window: B's episodes first
    after = [r[0] for r in store.conn.execute("SELECT id FROM items WHERE piece_id = ? ORDER BY ord, id", (pb,))]
    assert after == mb + ma
    w2, heard2 = make_writer()
    assert w2.replay()
    assert h.until(lambda: journal(lib.language) is None and heard2.notes)
    assert heard2.notes == [WORDS["crash_one"]]
    assert [r[0] for r in store.conn.execute("SELECT id FROM items WHERE piece_id = ? ORDER BY ord, id",
                                             (pb,))] == after


def test_a_wake_starts_a_live_writer_and_never_restarts_a_stopped_one(tmp_path):
    # why: a refused press wakes the writer; a live one must have its thread running so the wake is heard, but a
    # writer the window has finished for good must never get a thread back (it would write after the window let go)
    # the writers are built without start(), so the first refused press is the wake that must start the live one;
    # the finally blocks let go of both writers if an assertion fails, so no polling thread outlives the test
    heard = Heard()
    opener = StubOpener(StubStore(), "json", "not ready")
    w = M.Writer(opener, "ja", journal_file=str(tmp_path / "window_pending_ja.json"), numbers=None, words=WORDS,
                 **heard.kw(), retry=0.02)
    store2, heard2 = StubStore(), Heard()
    w2 = M.Writer(StubOpener(store2, "json", "not ready"), "ja",
                  journal_file=str(tmp_path / "window_pending_ja2.json"), numbers=None, words=WORDS,
                  **heard2.kw(), retry=0.02)
    try:
        assert w._thread is None
        assert not w.can_write()                        # the wake on a live writer starts its thread
        assert w._thread is not None and w._thread.is_alive()
        thread = w._thread
        assert w.finish(time.monotonic() + 5)
        thread.join(5)
        assert not thread.is_alive()
        assert not w.can_write()                        # the wake on a stopped writer restarts nothing
        assert w._thread is thread and not thread.is_alive()
        # a writer the window finished before it ever had a thread: a wake must not start one (it would write after
        # the window let go), and nothing asked of it reaches the store
        assert w2.finish(time.monotonic() + 5)
        assert not w2.can_write()
        assert w2._thread is None
    finally:
        w.finish(time.monotonic() + 5)
        w2.finish(time.monotonic() + 5)


def test_the_trash_helper_passes_over_the_copies_it_is_told_are_taken(lib):
    # why: the helper's `taken` contract only. Each command's loop (Remove's `_remove`, Skip's `_skip_folder`) passes the
    # copies it has already taken, and this test mirrors that loop's call shape by hand; it does not drive a Skip. Two
    # items of one name each find an unnamed copy of their own. The second must take the next copy, never the first's,
    # or the two rows name one file and a Put back of either brings back the other's copy
    x = lib.ids("soon")[2]
    row = lib.store.item(x)
    rel = row["rel_path"]
    with open(_file(lib, x), "rb") as f:
        body = f.read()
    ls.trash_file(lib.data_dir, rel)                    # the file's move before the crash: none in its place now
    base, ext = os.path.splitext(os.path.basename(rel))
    trash = os.path.join(lib.data_dir, ".trash")
    for n in (0, 1):                                    # two unnamed copies of its name and size, oldest first
        with open(os.path.join(trash, f"{base}_2000010100000{n}{ext}"), "wb") as f:
            f.write(body)
    trashed = {}
    trashed[x] = first = M._trash(ls, lib.store, rel, row, taken=trashed.values(), since=None)
    second = M._trash(ls, lib.store, rel, row, taken=trashed.values(), since=None)
    assert first == f".trash/{base}_20000101000000{ext}"
    assert second == f".trash/{base}_20000101000001{ext}", "the second item takes the next copy, never the first's"


# --- Kura-JR (3.0.17): a refused journal write retried; a journal whose commands landed cleared at the start -------- #
held_refuses = pytest.mark.skipif(os.name != "nt", reason="only Windows refuses a replace / remove of a held file")


class Scanner:
    """Another program (a virus scanner, a backup tool) holding the journal open a while: a plain open — no
    FILE_SHARE_DELETE on Windows — so the writer's replace and remove are refused until `close()`."""
    made = []

    def __init__(self, path):
        for _ in range(200):                            # (the writer's own replace may hold it this instant)
            try:
                self.f = open(path, encoding="utf-8")
                break
            except PermissionError:
                time.sleep(0.01)
        else:
            raise AssertionError(f"the journal stayed locked: {path}")
        Scanner.made.append(self)

    def close(self):
        self.f.close()


@pytest.fixture
def scanners():
    """Every Scanner a test made is let go, whatever the test's end (a failed assert never leaves a handle open)."""
    yield Scanner
    while Scanner.made:
        Scanner.made.pop().close()


@held_refuses
def test_JR_a_last_journal_remove_refused_while_a_scanner_holds_it_is_retried_once_the_file_frees(lib, make_writer,
                                                                                                   short_lock_wait,
                                                                                                   scanners):
    # why (Kura-EO's S2 note): the writer tried a refused write ~0.1 s and, with nothing left queued, gave it up for
    # good — the journal stayed, and the next start replayed commands that had already landed
    w, heard = make_writer()
    now, goal = lib.ids("now"), lib.ids("goal")
    holder = LockHolder(lib.db)
    w.move([goal[5]], "goal", before_id=goal[0], label="moved")
    w.pin([now[1]])
    assert h.until(lambda: [op for op, _i in journalled(lib.language)] == ["move", "pin"])
    scanner = Scanner(M.journal_path(lib.language))
    holder.release()
    assert h.until(lambda: not w.pending() and len(heard.saved) == 2)
    time.sleep(0.5)                                     # the scanner holds it past the writer's ~0.1 s of tries
    w.nudge([now[2]], "up", label="nudged")             # the writer goes on meanwhile: never waits on the journal
    assert h.until(lambda: len(heard.saved) == 3, seconds=5)
    assert os.path.exists(M.journal_path(lib.language))
    scanner.close()
    assert h.until(lambda: journal(lib.language) is None, seconds=10), "a refused remove was never tried again"
    assert heard.notes == []


@held_refuses
def test_JR_a_start_that_finds_a_journal_whose_commands_all_landed_clears_it_without_replaying(lib, make_writer,
                                                                                               short_lock_wait,
                                                                                               monkeypatch, scanners):
    # why: a scanner that holds the journal past every retry (or a crash meanwhile) still leaves it behind; the start
    # must know its commands landed — never replay them (a note *couldn't be applied*, a reread, a write again)
    monkeypatch.setattr(M, "JOURNAL_RETRY_S", (0.05,), raising=False)
    w, heard = make_writer()
    now, goal = lib.ids("now"), lib.ids("goal")
    holder = LockHolder(lib.db)
    w.move([goal[5]], "goal", before_id=goal[0], label="moved")
    w.pin([now[1]])
    w.set_tier([lib.ids("soon")[0]], "goal")
    assert h.until(lambda: [op for op, _i in journalled(lib.language)] == ["move", "pin", "set_tier"])
    scanner = Scanner(M.journal_path(lib.language))
    holder.release()
    assert h.until(lambda: not w.pending() and len(heard.saved) == 3)
    time.sleep(0.5)                                     # every retry refused
    w._abandon()                                        # the crash, the scanner still on the file
    scanner.close()
    assert [op for op, _i in journalled(lib.language)] == ["move", "pin", "set_tier"]     # left behind, all landed
    order = {t: lib.ids(t) for t in ("now", "soon", "goal")}
    pinned = lib.store.item(now[1])["pinned"]
    w2, heard2 = make_writer()
    assert w2.replay()
    assert h.until(lambda: journal(lib.language) is None, seconds=10)
    assert h.until(lambda: not w2.pending())
    assert w2.attempts == 0, "a command that had landed was written again"
    assert heard2.notes == [] and heard2.saved == [] and heard2.rereads == 0
    assert {t: lib.ids(t) for t in ("now", "soon", "goal")} == order and lib.store.item(now[1])["pinned"] == pinned
    # (waited on: the writer removes the journal, then its note — a look between the two is too early)
    assert h.until(lambda: not left_beside(M.journal_path(lib.language))), "nothing of the journal left beside it"


@held_refuses
def test_JR_the_quit_tries_a_refused_journal_remove_again_until_its_deadline(lib, make_writer, short_lock_wait,
                                                                             scanners):
    # why: the quit is the last chance this run has: a scanner that lets go before the deadline leaves no journal
    w, heard = make_writer()
    goal = lib.ids("goal")
    holder = LockHolder(lib.db)
    w.move([goal[5]], "goal", before_id=goal[0], label="moved")
    assert h.until(lambda: journalled(lib.language) == [("move", [goal[5]])])
    scanner = Scanner(M.journal_path(lib.language))
    holder.release()
    assert h.until(lambda: not w.pending() and heard.saved)
    closing = threading.Timer(0.4, scanner.close)
    closing.start()
    assert w.finish(time.monotonic() + 5)
    closing.join(5)
    assert not os.path.exists(M.journal_path(lib.language)), "the quit gave the journal up while it had time left"


@held_refuses
def test_JR_a_start_replays_only_the_commands_still_queued_when_the_rewrite_that_dropped_the_landed_one_was_refused(
        stub_writer, tmp_path, monkeypatch, scanners):
    # why: one command landed, the next still waits on a busy store, and the rewrite without the first is refused to
    # the end (a crash): the next start replays the waiting one only — never the one that landed
    monkeypatch.setattr(M, "JOURNAL_RETRY_S", (0.05,), raising=False)
    w, heard, store, opener = stub_writer()
    path = tmp_path / "window_pending_ja.json"
    opener.mode, opener.reason = "unavailable", "busy"  # (the store busy: both wait and are journalled)
    w.set_tier([3], "goal")
    w.move([7], "now", before_id=1)
    assert h.until(lambda: os.path.exists(path) and [e["op"] for e in read_journal(path)["pending"]] ==
                   ["set_tier", "move"])
    scanner = Scanner(str(path))
    store.fail["move"] = ls.StoreBusy("busy")
    store.always.add("move")
    opener.mode, opener.reason = "store", None
    assert h.until(lambda: any(c[0] == "set_tier" for c in store.calls) and w.pending() == 1)
    note = tmp_path / "window_pending_ja.landed.json"
    assert h.until(lambda: os.path.exists(note))        # the refusal told the note what landed
    assert read_journal(note)["landed"] == [0]
    time.sleep(0.4)                                     # every retry of the rewrite refused
    w._abandon()
    scanner.close()
    store2 = StubStore()
    w2 = M.Writer(StubOpener(store2), "ja", journal_file=str(path), words=WORDS, retry=0.02, **Heard().kw())
    try:
        w2.start()
        assert w2.replay()
        assert h.until(lambda: store2.calls)
        assert h.until(lambda: not w2.pending())
        assert [c[0] for c in store2.calls] == ["move"], "the set_tier that had landed was replayed"
        assert h.until(lambda: not os.path.exists(path))
    finally:
        w2.finish(time.monotonic() + 5)


@held_refuses
def test_JR_a_new_journal_write_refused_after_an_earlier_one_was_given_up_gets_its_own_retries(
        stub_writer, tmp_path, monkeypatch, scanners):
    # why: the tries are bounded for each refused write, never for the whole run — a hold met hours later (a drag's
    # moves, journalled while nothing lands) is tried again too, or a crash then loses those moves
    monkeypatch.setattr(M, "JOURNAL_RETRY_S", (0.3, 0.6), raising=False)
    w, heard, store, opener = stub_writer()
    path = tmp_path / "window_pending_ja.json"
    opener.mode, opener.reason = "unavailable", "busy"
    w.set_tier([3], "goal")
    assert h.until(lambda: os.path.exists(path) and [e["op"] for e in read_journal(path)["pending"]] == ["set_tier"])
    scanner = Scanner(str(path))
    opener.mode, opener.reason = "store", None
    assert h.until(lambda: store.calls and not w.pending())
    assert h.until(lambda: w._owed is None and w._owed_tries == len(M.JOURNAL_RETRY_S))     # given up
    w.hold()                                            # a drag: its move is journalled, nothing lands
    w.move([7], "now", before_id=1)
    assert h.until(lambda: w._owed is not None)         # that write refused: tried again
    scanner.close()
    assert h.until(lambda: os.path.exists(path) and [e["op"] for e in read_journal(path)["pending"]] == ["move"])
    w.release()
    assert h.until(lambda: not w.pending() and not os.path.exists(path))


@held_refuses
def test_JR_a_quit_whose_deadline_the_hold_outlasts_leaves_the_journal_and_its_note_and_the_start_clears_both(
        lib, make_writer, short_lock_wait, scanners):
    # why: the quit never waits past its deadline for a held file (the window is closing); what it leaves behind is
    # read right at the next start — the landed move never written twice
    w, heard = make_writer()
    goal = lib.ids("goal")
    holder = LockHolder(lib.db)
    w.move([goal[5]], "goal", before_id=goal[0], label="moved")
    assert h.until(lambda: journalled(lib.language) == [("move", [goal[5]])])
    scanner = Scanner(M.journal_path(lib.language))
    holder.release()
    assert h.until(lambda: not w.pending() and heard.saved)
    tries, sync = [], w._sync_journal
    w._sync_journal = lambda *a, **kw: tries.append(time.monotonic()) or sync(*a, **kw)
    deadline = time.monotonic() + 0.6
    assert w.finish(deadline)
    late = [t for t in tries if t >= deadline]          # (told by its tries, not by how long a loaded disk took over one)
    assert len(late) <= 1, "the quit waited on the held journal past its deadline"     # (one: the clock looked at just before)
    w._thread.join(30)                                  # (the writer's own last try over before the file frees)
    scanner.close()
    note = M._landed_path(M.journal_path(lib.language))
    assert journalled(lib.language) == [("move", [goal[5]])] and read_journal(note)["landed"] == [0]
    order = lib.ids("goal")
    w2, heard2 = make_writer()
    assert w2.replay()
    assert h.until(lambda: journal(lib.language) is None and not os.path.exists(note))
    assert w2.attempts == 0 and heard2.notes == [] and heard2.rereads == 0 and lib.ids("goal") == order


def test_JR_a_note_of_another_journal_a_damaged_one_or_none_drops_nothing_and_a_journal_without_a_token_replays_whole(
        stub_writer, tmp_path):
    # why: a note is trusted only for the very file it was written about (its token): a note left over from an older
    # file, a damaged one, or a journal an older version wrote (no token) must never cost a command its replay
    path = str(tmp_path / "window_pending_ja.json")
    note = M._landed_path(path)
    assert note == str(tmp_path / "window_pending_ja.landed.json")
    assert M._landed_of(path, "abc") == set()                                   # no note
    for body, token, want in [({"version": M.JOURNAL_VERSION, "token": "abc", "landed": [0, 2]}, "abc", {0, 2}),
                              ({"version": M.JOURNAL_VERSION, "token": "old", "landed": [0]}, "abc", set()),
                              ({"version": M.JOURNAL_VERSION, "token": "abc", "landed": [0]}, None, set()),
                              ({"version": M.JOURNAL_VERSION + 1, "token": "abc", "landed": [0]}, "abc", set()),
                              ({"version": M.JOURNAL_VERSION, "token": "abc", "landed": [True, "1", 2.0, 3]}, "abc",
                               {3}),
                              ({"version": M.JOURNAL_VERSION, "token": "abc", "landed": None}, "abc", set()),
                              (["not", "a", "note"], "abc", set())]:
        with open(note, "w", encoding="utf-8") as f:
            json.dump(body, f)
        assert M._landed_of(path, token) == want, body
    with open(note, "w", encoding="utf-8") as f:
        f.write("{damaged")
    assert M._landed_of(path, "abc") == set()
    # an older version's journal (no token) beside a note that names its entries: every entry replays
    with open(note, "w", encoding="utf-8") as f:
        json.dump({"version": M.JOURNAL_VERSION, "token": None, "landed": [0, 1]}, f)
    with open(path, "w", encoding="utf-8") as f:
        json.dump({"version": M.JOURNAL_VERSION, "language": "ja",
                   "pending": [{"op": "move", "ids": [7], "tier": "goal"},
                               {"op": "set_tier", "ids": [8], "tier": "now"}]}, f)
    w, heard, store, opener = stub_writer()
    assert w.replay()
    assert h.until(lambda: len(store.calls) == 2 and not w.pending())
    assert [c[0] for c in store.calls] == ["move", "set_tier"]
    assert h.until(lambda: not os.path.exists(path) and not os.path.exists(note))


def test_JR_the_retries_pause_longer_each_time_and_stop_after_a_few():
    # why: a held file is tried again soon, then less and less often — never a spin, never forever (bounded: the
    # start's note covers a hold that outlasts them)
    pauses = M.JOURNAL_RETRY_S
    assert 3 <= len(pauses) <= 8 and pauses[0] >= 0.1 and sum(pauses) <= 30
    assert all(b > a for a, b in zip(pauses, pauses[1:]))


@held_refuses
def test_JR_a_command_queued_during_a_drag_whose_journal_write_was_refused_is_journalled_once_the_file_frees(
        lib, make_writer, scanners):
    # why: the refused write was the one that added a new command (a drag holds the queue: nothing lands, nothing
    # writes the journal again on its own) — the retry must write that command too, or a crash loses it
    w, heard = make_writer()
    now, goal = lib.ids("now"), lib.ids("goal")
    w.hold()                                            # a drag: the moves queue and are journalled at once
    w.move([goal[5]], "goal", before_id=goal[0], label="first")
    assert h.until(lambda: journalled(lib.language) == [("move", [goal[5]])])
    scanner = Scanner(M.journal_path(lib.language))
    w.pin([now[1]])
    assert h.until(lambda: w._owed is not None)         # its journal write refused
    scanner.close()
    assert h.until(lambda: journalled(lib.language) == [("move", [goal[5]]), ("pin", [now[1]])], seconds=10)
    w._abandon()                                        # the crash, the drag still held
    w2, heard2 = make_writer()
    assert w2.replay()
    assert h.until(lambda: journal(lib.language) is None and not w2.pending())
    assert lib.ids("goal")[0] == goal[5] and lib.store.item(now[1])["pinned"] is not None


@held_refuses
def test_JR_a_crashed_writer_writes_no_journal_after_its_crash_even_from_a_saving_timer_still_running(
        stub_writer, tmp_path, scanners):
    # why (a --stress-changed red, 2026-11-19): while the journal is held, each busy attempt's journal write takes its
    # ~0.1 s of tries, so the attempt's *saving…* timer fires on a thread of its own; the test's crash (`_abandon`)
    # stopped the writer's thread but not those, and one rewrote the journal after the next start had removed it.
    # A crash stops every journal write of the crashed writer — nothing written after `_abandon` returns.
    w, heard, store, opener = stub_writer(saving_after=0.01)
    path = tmp_path / "window_pending_ja.json"
    opener.mode, opener.reason = "unavailable", "busy"
    w.set_tier([3], "goal")
    w.move([7], "now", before_id=1)
    assert h.until(lambda: os.path.exists(path) and [e["op"] for e in read_journal(path)["pending"]] ==
                   ["set_tier", "move"])
    scanner = Scanner(str(path))
    store.fail["move"] = ls.StoreBusy("busy")
    store.always.add("move")
    opener.mode, opener.reason = "store", None          # the set_tier lands; the move's attempts stay busy, and
    assert h.until(lambda: any(c[0] == "set_tier" for c in store.calls))    # each one's journal write is refused
    time.sleep(0.5)                                     # (~0.1 s each: its timer fires on a thread of its own)
    w._abandon()                                        # the crash
    scanner.close()
    with open(path, "rb") as f:
        left = f.read()
    time.sleep(0.5)                                     # a window in which nothing may happen
    with open(path, "rb") as f:
        assert f.read() == left, "a timer of the crashed writer rewrote its journal"


@held_refuses
def test_JR_a_journal_the_writer_removed_while_another_program_still_holds_it_reads_as_gone(tmp_path):
    # why (a --stress-changed red, 2026-11-19): a scanner that looks at the journal just as the writer removes it
    # keeps it listed, and unopenable, until it lets go ("delete pending"); the tests' look read that as a lock held
    # and gave up after 0.5 s. The writer left it gone, and so must the look
    path = str(tmp_path / "window_pending_ja.json")
    with open(path, "w", encoding="utf-8") as f:
        json.dump({"version": M.JOURNAL_VERSION, "pending": []}, f)
    looking = open_journal(path)                        # the scanner's look (it shares delete, as scanners do)
    try:
        os.remove(path)                                 # the writer's remove: done — the name still listed here
        #   (delete pending, as on Windows 10 1809), or gone at once (a newer Windows' POSIX delete): gone either way
        assert read_journal(path) is None and journal_gone(path)
        assert left_beside(path) == []
    finally:
        looking.close()
    assert os.path.basename(path) not in os.listdir(tmp_path)


def journal_gone(path):
    try:
        open_journal(path).close()
        return False
    except FileNotFoundError:
        return True


def test_wl5_held_new_counts_what_the_rows_n_new_counts_and_its_stamp_moves_with_a_mark_never_with_a_move(tmp_path):
    """WL-5: *Best to mine next*'s count is the rows' rule (`Engine.held_new`, as if each title were at the top of
    Current): a title's three files together hold the word card's new + learned-on-the-way words; a move keeps the
    stamp (nothing is walked again), a word marked known gives a new one; no plan read, no count."""
    seed, analysed, path = _small(tmp_path)
    numbers = M.Numbers(seed.opener, "ja", plan_file=path)
    ids = [r["id"] for r in analysed[:3]]
    assert numbers.held_new([ids]) is None                                 # not read yet
    numbers.load()
    assert numbers.idle(30) and numbers.why() is None
    stamp, _data_dir, (files,) = numbers.held_new([ids])
    words = numbers.words(ids)
    assert sum(n for _i, _rel, n in files) == len(words.new) + len(words.before)
    assert [i for i, _rel, _n in files] == ids and [rel for _i, rel, _n in files] == [r["rel_path"] for r in analysed[:3]]
    assert numbers.held_new([[]])[2] == [[]] and numbers.held_new([])[0] == stamp
    lemma = (words.new or words.before)[0].word
    numbers.leave_out({lemma})
    assert numbers.idle(30)
    marked, _d, (after,) = numbers.held_new([ids])
    assert marked != stamp and sum(n for *_x, n in after) < sum(n for *_x, n in files)
    numbers.close()


# --- after a Generate: the plan read once, and politely (HOLD-LANDING) ------------------------------------------- #

def test_the_windows_readers_of_a_new_plan_share_one_read_of_it(tmp_path):
    # Why: at a Generate's end the numbers, the journey's keeper and the re-order host each decoded and checked the
    # same file, side by side, while a row was being moved
    from app import replan_preview
    from app.services import journey
    seed, _analysed, path = _small(tmp_path)
    kept = journey._load_plan(path)
    numbers = M.Numbers(seed.opener, "ja", plan_file=path)
    numbers.load()
    assert numbers.idle(30) and numbers.why() is None
    assert numbers._engine.plan.keys is kept.keys and journey._load_plan(path) is kept
    host = replan_preview.Host.__new__(replan_preview.Host)
    host._plan = host._plan_key = host._engine = host._ids = None
    real, replan_preview.plan_path = replan_preview.plan_path, lambda: path
    try:
        assert host._load_plan() == (kept, None)
    finally:
        replan_preview.plan_path = real
    before = [list(e) for e in kept.files], [list(k) for k in kept.keys], [list(t) for t in kept.ties]
    numbers.after_move([numbers._engine._ids[-1]], M.ANALYSED[numbers._engine._tier[-1]])
    numbers.leave_out({"語1", "語2"})
    assert numbers.idle(30)
    assert before == ([list(e) for e in kept.files], [list(k) for k in kept.keys], [list(t) for t in kept.ties])
    numbers.close()                                 # (a move and a marked word are the engine's own, never the plan's)


def test_a_shared_plan_is_the_files_bytes_checked_whole_and_goes_with_its_last_reader(tmp_path):
    import gc
    import weakref
    from concurrent.futures import ThreadPoolExecutor
    _seed, _analysed, path = _small(tmp_path)
    with ThreadPoolExecutor(max_workers=3) as pool:
        plans = list(pool.map(lambda _: plan_engine.load(path, pools=False, shared=True), range(3)))
    first = weakref.ref(plans[0])
    assert all(p is first() for p in plans)
    assert plan_engine.load(path, pools=False) is not first()
    assert plan_engine.load(path, pools=False, shared=True, trusted=True) is not first()     # (less checked: never lent)
    stamp = os.stat(path)                           # damaged, at the very same size and time: never the old plan
    with open(path, "r+b") as f:
        f.seek(-8, 2)
        byte = f.read(1)
        f.seek(-1, 1)
        f.write(bytes([byte[0] ^ 1]))
    os.utime(path, ns=(stamp.st_atime_ns, stamp.st_mtime_ns))
    with pytest.raises(plan_engine.PlanError):
        plan_engine.load(path, pools=False, shared=True)
    del plans
    gc.collect()
    assert first() is None


def test_the_numbers_read_of_a_plan_pauses_between_its_pieces_never_under_their_lock(tmp_path, monkeypatch):
    # Why: the read is most of a second of Python on its own thread: a save beside it queued at each of its steps
    from app.services import window_idle
    seed, analysed, path = _small(tmp_path)
    plain = M.Numbers(seed.opener, "ja", plan_file=path)
    plain.load()
    assert plain.idle(30)
    stages, locked = [], []
    numbers = M.Numbers(seed.opener, "ja", plan_file=path)

    def pacer():
        def step():
            names = set()
            frame = sys._getframe(1)
            while frame is not None:
                names.add(frame.f_code.co_name)
                frame = frame.f_back
            stages.append(next(n for n in ("_validate", "_numbers", "__init__", "_decode") if n in names))
            locked.append(numbers._lock.locked())
        return step
    monkeypatch.setattr(window_idle, "pacer", pacer)
    numbers.load()
    assert numbers.idle(30) and numbers.why() is None
    for stage in ("_decode", "_validate", "__init__", "_numbers"):
        assert stages.count(stage) >= len(analysed), (stage, stages.count(stage))        # (at least once a file)
    assert not any(locked)
    assert numbers()[1] == plain()[1]               # the same figures
    numbers.resync()                                # (the order compared: under the lock, so never paced)
    n = len(stages)
    assert numbers.idle(30) and len(stages) == n
    plain.close()
    numbers.close()


def test_a_save_under_way_goes_before_the_rest_of_the_numbers_read_and_takes_their_lock_meanwhile(tmp_path, monkeypatch):
    from app.services import window_idle
    seed, analysed, path = _small(tmp_path)
    monkeypatch.setattr(window_idle, "SAVE_SPAN_S", 30.0)           # (only the save's end can end the wait)
    order, begun, waiting = [], threading.Event(), threading.Event()
    real_wait = window_idle._saved.wait

    def wait(timeout=None):
        if threading.current_thread().name.startswith("window-numbers"):
            waiting.set()
        return real_wait(timeout)
    monkeypatch.setattr(window_idle._saved, "wait", wait)
    numbers = M.Numbers(seed.opener, "ja", plan_file=path)
    real_set = numbers._set
    monkeypatch.setattr(numbers, "_set", lambda *a: (order.append("numbers"), real_set(*a)))

    def save():
        with window_idle.saving():
            begun.set()
            assert waiting.wait(20)
            numbers.after_move([analysed[0]["id"]], "now")          # (as the writer: it takes the numbers' lock)
            order.append("save")
    saver = threading.Thread(target=save)
    saver.start()
    assert begun.wait(5)
    numbers.load()
    saver.join(25)
    assert numbers.idle(30) and order == ["save", "numbers"] and numbers.why() is None
    numbers.close()


def test_the_writer_says_a_save_is_under_way_from_its_start_to_its_end_however_it_ends(stub_writer):
    from app.services import window_idle
    w, heard, store, _opener = stub_writer()
    seen, real = [], store.move

    def move(*a, **kw):
        seen.append(window_idle._saved.is_set())
        if len(seen) == 2:
            raise RuntimeError("the disk")
        return real(*a, **kw)
    store.move = move
    w.move([1], "goal")
    assert h.until(lambda: heard.saved)
    w.move([2], "goal")
    assert h.until(lambda: len(seen) == 2 and window_idle._saved.is_set())
    assert seen == [False, False]


def test_a_row_moved_while_a_new_plan_is_read_has_its_numbers_at_once(tmp_path, monkeypatch):
    # Why: the read lets the save go first: its figures were then those of the order before the move, till a resync
    seed, analysed, path = _small(tmp_path)
    numbers, plain = (M.Numbers(seed.opener, "ja", plan_file=path) for _ in range(2))
    mover = analysed[-1]
    assert mover["tier"] != "now"
    top = min(r["ord"] for r in seed.library.items() if r["tier"] == "now")
    real, reads = numbers._order, []

    def order(store):
        got = real(store)
        reads.append(got)
        if len(reads) == 1:                         # (saved right after the read took its order)
            seed.library.commit(items=[{"id": mover["id"], "tier": "now", "ord": top - 1}], order=True)
        return got
    monkeypatch.setattr(numbers, "_order", order)
    numbers.load()
    assert numbers.idle(30) and numbers.why() is None and len(reads) == 2 and reads[0] != reads[1]
    plain.load()                                    # (the same plan, read after the move)
    assert plain.idle(30) and numbers()[1] == plain()[1]
    assert numbers._engine._order == plain._engine._order
    plain.close()
    numbers.close()


def test_the_check_of_a_new_plan_lets_a_save_go_first_between_its_steps(monkeypatch):
    # Why: it stats every file of the library, about half the numbers' read of a new plan
    from app import analyzer
    from app.services import window_idle
    steps = []
    monkeypatch.setattr(window_idle, "step_aside", lambda: steps.append("pause"))
    for name in ("resolve_found_files", "run_signature_parts", "read_run_stamp"):
        monkeypatch.setattr(analyzer, name, lambda *a, _n=name, **kw: steps.append(_n))
    monkeypatch.setattr(analyzer, "aside_files", lambda *a: ())

    class Store:
        def schedule(self, with_aside):
            steps.append("schedule")

        def versions(self):
            return {"epoch": 7}
    assert M.plan_inputs("ja", {}, Store())[1:] == (None, None, 7)
    assert steps == ["schedule", "pause", "resolve_found_files", "pause", "run_signature_parts", "pause", "read_run_stamp"]


def test_the_journeys_read_of_a_new_plan_pauses_a_short_time_in_all(tmp_path, monkeypatch):
    # Why: the numbers may be waiting for this very read (one plan for both): its pauses come on top of theirs
    from app.services import journey, window_idle
    _seed, _analysed, path = _small(tmp_path)
    most, paused = [], []
    monkeypatch.setattr(window_idle, "pacer", lambda most_s=None: (most.append(most_s), lambda: paused.append(1))[1])
    assert journey._load_plan(path) is not None
    assert paused and most[0] is not None and most[0] <= 0.25
