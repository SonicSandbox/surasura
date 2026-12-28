"""The Finished importer's job (W3.2 S5): `app/services/finished_import.py`.

What a wrong answer would cost a learner:
  * a show they finished years ago counted toward their list again, or its sentences lost for 例文 (N15: kept, never
    counted);
  * the same folder imported twice showing every episode twice (`name_1.srt` beside `name.srt`);
  * a cancelled import leaving half its episodes in Finished, or `.part` debris in their library;
  * an Undo that sends their own files to the trash (only the job's copies may go), or files copied for a store that
    can't take them, left behind with no row;
  * their originals moved or changed (the importer only copies).

The job runs in a real registry, its store half through the window's writer on a real migrated store (Japanese and
Chinese names from tests/Test Resources); the folders it imports from sit in the test's own folder, as Explorer's do.
"""
import json
import os
import shutil
import threading
import time

import pytest

from app import indexer
from app import library_store as ls
from app.qt.strings import MOVE_WORDS as WORDS
from app.services import finished_import as F
from app.services import jobs
from app.services import moves as M
from tests import services_helpers as h
from tests.test_library_store_support import migrated, roots
from tests.test_services_moves import LockHolder, short_lock_wait  # noqa: F401  (the fixture, by name)

SHOW = {"ja": ("進撃の巨人", "phrases_sample.srt", "ja"), "zh": ("进击的巨人", "night_market.srt", "zh")}


class Heard:
    def __init__(self):
        self.saved, self.notes, self.undone = [], [], []
        self.rereads = 0

    def kw(self):
        def reread():
            self.rereads += 1
        return dict(on_saved=lambda c, label: self.saved.append((c, label)), on_note=self.notes.append,
                    on_reread=reread, on_undone=lambda c, label: self.undone.append(c))


class Library:
    def __init__(self, language):
        self.language = language
        self.store = migrated(language)
        self.data_dir, self.user_files_dir = roots(language)
        self.heard = Heard()
        self.writer = M.Writer(ls.StoreOpener(language, self.data_dir, self.user_files_dir, role="window"), language,
                               journal_file=M.journal_path(language), retry=0.05, words=WORDS, **self.heard.kw())
        self.writer.start()
        self.registry = jobs.JobRegistry()

    def show_folder(self, where, episodes=(1, 2, 3)):
        """A finished show as it sits in Downloads: real subtitles named as fansubs name them, plus its poster."""
        title, resource, tag = SHOW[self.language]
        with open(os.path.join(h.RESOURCES, self.language, resource), encoding="utf-8") as f:
            text = f.read()
        folder = os.path.join(where, title)
        os.makedirs(folder, exist_ok=True)
        for n in episodes:
            with open(os.path.join(folder, f"[Group] {title} - {n:02d}.{tag}.srt"), "w", encoding="utf-8") as f:
                f.write(text + f"\n{n}\n")
        with open(os.path.join(folder, "poster.jpg"), "wb") as f:
            f.write(b"\xff\xd8\xff\xe0 not content")
        return folder

    def run(self, sources, **kw):
        job = F.ImportJob(self.language, sources, self.writer, self.registry, data_dir=self.data_dir, **kw)
        started = job.start()
        if started is not None:
            assert job.wait(30)
        assert h.until(lambda: not self.writer.pending())
        return job

    def finished(self):
        return {self.store.item(i)["rel_path"]: self.store.item(i) for i in self.store.ids("graduated")}

    def graduated_files(self):
        root = os.path.join(self.data_dir, ls.GRADUATED_FOLDER)
        return sorted(os.path.relpath(os.path.join(d, n), self.data_dir).replace("\\", "/")
                      for d, _s, files in os.walk(root) for n in files)

    def close(self):
        self.writer.finish(time.monotonic() + 5)
        self.store.close()


@pytest.fixture(params=["ja", "zh"])
def lib(request):
    library = Library(request.param)
    yield library
    library.close()


def _snapshot(folder):
    out = {}
    for d, _s, files in os.walk(folder):
        for n in files:
            p = os.path.join(d, n)
            with open(p, "rb") as f:
                out[os.path.relpath(p, folder)] = f.read()
    return out


def _parts(root):
    return [os.path.join(d, n) for d, _s, files in os.walk(root) for n in files if n.endswith(".part")]


# --- the import ------------------------------------------------------------------------------------------------- #
def test_N15_a_show_finished_before_lands_in_finished_dated_earlier_kept_for_its_sentences_never_counted(lib, tmp_path):
    folder = lib.show_folder(str(tmp_path / "Downloads"))
    before = _snapshot(folder)
    job = lib.run([folder])
    assert job.outcome == "imported" and job.job.view().state == jobs.DONE
    assert job.job.view().label == "Adding what you finished before"
    assert h.until(lambda: lib.heard.saved)
    title = SHOW[lib.language][0]
    rows = lib.finished()
    assert sorted(rows) == [f"Graduated/{title}/[Group] {title} - {n:02d}.{SHOW[lib.language][2]}.srt" for n in (1, 2, 3)]
    assert all(r["graduated_at"] is None for r in rows.values()), "dated Earlier"
    assert len({r["work_id"] for r in rows.values()}) == 1, "one title, by its folder"
    assert all(not p.endswith("poster.jpg") for p in lib.graduated_files()), "content files only"
    assert _snapshot(folder) == before, "the user's own files untouched, still where they were"
    counted, kept, aside = lib.store.text_lists()
    assert set(rows) <= set(aside) and not set(rows) & set(counted + kept), "reference: set aside (W-1b)"
    counted_paths, more = indexer.token_store_lists(lib.language, lib.data_dir, [])
    full = {os.path.normcase(os.path.join(lib.data_dir, *r.split("/"))) for r in rows}
    assert full <= {os.path.normcase(p) for p in more["aside"]}, "the token store keeps their text and their names"
    assert not full & {os.path.normcase(p) for p in counted_paths}, "never counted"


def test_importing_the_same_folder_again_adds_nothing_twice(lib, tmp_path):
    folder = lib.show_folder(str(tmp_path / "Downloads"))
    lib.run([folder])
    assert h.until(lambda: lib.heard.saved)
    files, rows = lib.graduated_files(), sorted(lib.finished())
    again = lib.run([folder])
    assert again.copied == [] and len(again.paths) == 3, "the copies are the files Finished holds already"
    assert h.until(lambda: lib.heard.rereads >= 1)
    assert lib.graduated_files() == files and sorted(lib.finished()) == rows, "no name_1 copies, no second rows"
    assert len(lib.heard.saved) == 1
    lib.show_folder(str(tmp_path / "Downloads"), episodes=(4,))              # a new episode since: only it is added
    newer = lib.run([folder])
    title, _resource, tag = SHOW[lib.language]
    assert [os.path.basename(p) for p in newer.copied] == [f"[Group] {title} - 04.{tag}.srt"]
    assert h.until(lambda: len(lib.heard.saved) == 2)
    assert len(lib.finished()) == 4 and len(lib.graduated_files()) == 4


def test_a_file_already_in_the_library_is_imported_where_it_is_never_copied_and_undo_leaves_it(lib, tmp_path):
    episode = lib.store.ids("now")[0]
    rel = lib.store.item(episode)["rel_path"]
    path = os.path.join(lib.data_dir, *rel.split("/"))
    outside = lib.show_folder(str(tmp_path / "Downloads"), episodes=(1,))
    job = lib.run([path, outside])
    assert h.until(lambda: lib.heard.saved)
    assert lib.store.item(episode)["tier"] == "graduated" and lib.store.item(episode)["rel_path"] == rel
    assert len(job.copied) == 1 and all(os.path.normcase(path) != os.path.normcase(c) for c in job.copied)
    lib.writer.undo()
    assert h.until(lambda: lib.heard.undone)
    assert os.path.isfile(path) and lib.store.item(episode)["tier"] == "now", "its own file and place back"
    assert not os.path.exists(job.copied[0]), "the job's copy went to the trash"
    assert any(os.listdir(os.path.join(lib.data_dir, ".trash")))
    assert _snapshot(outside), "the user's originals are still there"


# --- cancel, refusals, failures ---------------------------------------------------------------------------------- #
def test_cancel_mid_copy_leaves_no_part_no_row_and_its_copies_in_the_trash(lib, tmp_path):
    folder = lib.show_folder(str(tmp_path / "Downloads"), episodes=(1, 2, 3, 4))
    before = _snapshot(folder)
    holder = {}

    def heard(snapshot):                                # the first file's progress: the user presses Stop
        for view in snapshot:
            if view.kind == F.KIND and view.progress is not None and view.progress.done == 1 and "job" in holder:
                holder.pop("job").cancel()
    lib.registry.subscribe(heard)
    job = F.ImportJob(lib.language, [folder], lib.writer, lib.registry, data_dir=lib.data_dir)
    holder["job"] = job
    job.start()
    assert job.wait(30)
    view = job.job.view()
    assert job.outcome == "cancelled" and view.cancelled and view.state == jobs.DONE
    assert lib.finished() == {} and not lib.writer.pending() and lib.heard.saved == []
    assert lib.graduated_files() == [] and _parts(lib.data_dir) == []
    assert len(os.listdir(os.path.join(lib.data_dir, ".trash"))) == 1, "the one file it had copied"
    assert _snapshot(folder) == before


def test_a_job_cancelled_while_it_waits_for_another_import_copies_nothing(lib, tmp_path):
    folder = lib.show_folder(str(tmp_path / "Downloads"))
    gate, entered = threading.Event(), threading.Event()
    real = ls.copy_into_finished

    def slow(*a, **k):
        entered.set()
        gate.wait(10)
        return real(*a, **k)
    first = F.ImportJob(lib.language, [folder], lib.writer, lib.registry, data_dir=lib.data_dir)
    second = F.ImportJob(lib.language, [folder], lib.writer, lib.registry, data_dir=lib.data_dir)
    try:
        ls.copy_into_finished = slow
        first.start()
        assert entered.wait(10)
        second.start()
        assert second.job.view().state == jobs.WAITING, "never two imports at once"
        second.cancel()
        assert second.outcome == "cancelled"
    finally:
        gate.set()
        ls.copy_into_finished = real
    assert first.wait(30) and first.outcome == "imported"
    assert h.until(lambda: lib.heard.saved) and len(lib.finished()) == 3


class Writer:
    """The writer's face for a store that turns read-only between the copy and the write."""
    def __init__(self, writable=True, takes=False):
        self.writable, self.takes = writable, takes
        self.calls = []

    def can_write(self):
        return self.writable

    def reason(self):
        return "read-only"

    def import_finished(self, paths, copied=(), label=None, answer=None):
        self.calls.append((paths, copied))
        return 1 if self.takes else None


def test_E4_a_store_that_cant_be_written_is_refused_before_anything_is_copied(lib, tmp_path):
    folder = lib.show_folder(str(tmp_path / "Downloads"))
    w = Writer(writable=False)
    job = F.ImportJob(lib.language, [folder], w, lib.registry, data_dir=lib.data_dir)
    assert job.start() is None and job.outcome == "refused" and lib.registry.snapshot() == ()
    assert lib.graduated_files() == []


def test_a_store_that_turns_read_only_after_the_copy_gets_the_copies_sent_to_the_trash(lib, tmp_path):
    folder = lib.show_folder(str(tmp_path / "Downloads"))
    w = Writer()
    job = F.ImportJob(lib.language, [folder], w, lib.registry, data_dir=lib.data_dir)
    job.start()
    assert job.wait(30)
    view = job.job.view()
    assert job.outcome == "refused" and view.state == jobs.FAILED and view.message == "read-only"
    assert len(w.calls) == 1 and len(w.calls[0][1]) == 3, "it handed its three copies"
    assert lib.graduated_files() == [] and len(os.listdir(os.path.join(lib.data_dir, ".trash"))) == 3


def _graduated_rows(db):
    """Finished's rows, read from the file itself (the store is marked damaged: no handle opens it)."""
    import sqlite3
    conn = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
    try:
        return conn.execute("SELECT COUNT(*) FROM items WHERE tier = 'graduated'").fetchone()[0]
    finally:
        conn.close()


def test_S2_a_store_that_turns_read_only_after_the_import_was_queued_keeps_no_copy_and_the_job_says_refused(
        lib, tmp_path):
    """S2: the writer let a queued import go on a store gone read-only, but only a drop's copies went to the trash —
    the import's stayed in `Graduated/` (never walked: invisible, for ever) and the job had already said *imported*."""
    folder = lib.show_folder(str(tmp_path / "Downloads"))
    lib.writer.hold()                                   # a drag: the import queues behind it
    job = F.ImportJob(lib.language, [folder], lib.writer, lib.registry, data_dir=lib.data_dir)
    job.start()
    assert h.until(lambda: lib.writer.pending() == 1)
    assert len(lib.graduated_files()) == 3, "copied, waiting for the store"
    lib.store.close()
    ls.mark_damaged(lib.store.db_path, "test: a damaged store")
    assert h.until(lambda: not lib.writer.can_write(), seconds=M.MODE_RECHECK_S * 3)
    lib.writer.release()
    assert job.wait(30)
    view = job.job.view()
    assert job.outcome == "refused" and view.state == jobs.FAILED and view.message
    assert job.paths == [] and job.copied == []
    assert lib.graduated_files() == [] and len(os.listdir(os.path.join(lib.data_dir, ".trash"))) == 3
    assert _graduated_rows(lib.store.db_path) == 0 and lib.heard.saved == []


def test_S2_an_import_the_store_fails_keeps_no_copy_and_the_job_says_failed(lib, tmp_path, monkeypatch):
    def fails(self, paths):
        raise ls.NotInLibrary("not in the library: a folder moved meanwhile")
    monkeypatch.setattr(ls.Store, "import_finished", fails)
    folder = lib.show_folder(str(tmp_path / "Downloads"))
    job = lib.run([folder])
    view = job.job.view()
    assert job.outcome == "failed" and view.state == jobs.FAILED and "a folder moved meanwhile" in view.message
    assert lib.graduated_files() == [] and len(os.listdir(os.path.join(lib.data_dir, ".trash"))) == 3
    assert lib.finished() == {} and lib.heard.saved == [] and not lib.writer.can_undo()


def test_S2_an_import_the_store_refuses_read_only_as_it_lands_says_refused_with_its_reason_never_failed(
        lib, tmp_path, monkeypatch):
    # the mode read "store" a moment before: read-only met inside the write is the store's reason, never an error
    def refuses(self, paths):
        raise ls.StoreReadOnly("the library store is damaged and needs Repair")
    monkeypatch.setattr(ls.Store, "import_finished", refuses)
    folder = lib.show_folder(str(tmp_path / "Downloads"))
    job = lib.run([folder])
    view = job.job.view()
    assert job.outcome == "refused" and view.state == jobs.FAILED and "needs Repair" in view.message
    assert lib.graduated_files() == [] and len(os.listdir(os.path.join(lib.data_dir, ".trash"))) == 3


def test_a_copy_that_fails_half_way_sends_what_it_made_to_the_trash_and_says_why(lib, tmp_path, monkeypatch):
    folder = lib.show_folder(str(tmp_path / "Downloads"))
    real = shutil.copy2
    n = []

    def copy2(src, dst, *a, **k):
        n.append(src)
        if len(n) == 2:
            with open(dst, "wb") as f:              # half a file, then the disk is full
                f.write(b"half")
            raise OSError(28, "No space left on device")
        return real(src, dst, *a, **k)
    monkeypatch.setattr(shutil, "copy2", copy2)
    job = lib.run([folder])
    view = job.job.view()
    assert job.outcome == "failed" and view.state == jobs.FAILED and "No space left" in view.message
    assert lib.graduated_files() == [] and lib.finished() == {} and lib.heard.saved == []
    assert len(os.listdir(os.path.join(lib.data_dir, ".trash"))) == 2, "the whole copy and the half one"


def test_nothing_to_import_is_a_job_done_with_nothing_written(lib, tmp_path):
    empty = tmp_path / "空のフォルダ"
    empty.mkdir()
    (empty / "cover.jpg").write_bytes(b"\xff\xd8\xff")
    job = lib.run([str(empty)])
    assert job.outcome == "nothing" and job.job.view().state == jobs.DONE and lib.heard.saved == []


def test_undo_trashes_only_the_jobs_copies_never_a_file_that_was_already_in_finisheds_folder(lib, tmp_path):
    """A file already in `Graduated/` but no row yet (put there by hand) is imported where it is; its Undo leaves the
    file and its row — only what the job copied goes to the trash, with its row."""
    title, resource, tag = SHOW[lib.language]
    there = os.path.join(lib.data_dir, ls.GRADUATED_FOLDER, f"{title} 総集編.{tag}.srt")
    os.makedirs(os.path.dirname(there), exist_ok=True)
    shutil.copy2(os.path.join(h.RESOURCES, lib.language, resource), there)
    outside = lib.show_folder(str(tmp_path / "Downloads"), episodes=(1,))
    job = lib.run([there, outside])
    assert h.until(lambda: lib.heard.saved)
    assert len(job.paths) == 2 and len(job.copied) == 1
    lib.writer.undo()
    assert h.until(lambda: lib.heard.undone)
    # C2: a file it didn't copy stays where it was, row and all (Finished's folder is never walked)
    assert list(lib.finished()) == [f"{ls.GRADUATED_FOLDER}/{os.path.basename(there)}"] and os.path.isfile(there)
    assert not os.path.exists(job.copied[0])


# --- W3.2 H: the last fix round ------------------------------------------------------------------------------------ #
def test_H_F4_a_job_that_fails_after_the_writer_took_its_import_never_trashes_the_saved_copies(lib, tmp_path,
                                                                                              monkeypatch):
    """Once the import is the writer's, the job's own failure (its bar's end raising) sent the copies to the trash
    — rows saved, pointing at files that were gone. The copies are the writer's from the queue on."""
    folder = lib.show_folder(str(tmp_path / "Downloads"))
    real = jobs.Job.finish
    calls = []

    def finish(self, *a, **k):
        calls.append(k)
        if len(calls) == 1:
            raise RuntimeError("the jobs bar went away")
        return real(self, *a, **k)
    monkeypatch.setattr(jobs.Job, "finish", finish)
    job = lib.run([folder])
    assert job.outcome == "failed"                      # (the job's own end said so)
    assert h.until(lambda: lib.heard.saved) and len(lib.finished()) == 3
    assert sorted(lib.finished()) == lib.graduated_files(), "every saved row's file is where it says"


def _held_import(lib, tmp_path):
    """An import whose store half waits behind a drag (the writer held): -> (job, its folder) once it is queued."""
    folder = lib.show_folder(str(tmp_path / "Downloads"))
    lib.writer.hold()
    job = F.ImportJob(lib.language, [folder], lib.writer, lib.registry, data_dir=lib.data_dir)
    job.start()
    assert h.until(lambda: lib.writer.pending() == 1)
    return job, folder


def test_H_T3_stop_pressed_while_the_store_saves_takes_the_writers_answer_never_imported_for_a_refusal(lib,
                                                                                                     tmp_path):
    """T3: Stop while the job waited for the writer ended it *imported* — then the store refused the command and
    trashed the copies. The job's outcome now follows the writer's answer."""
    job, _folder = _held_import(lib, tmp_path)
    job.cancel()
    assert job.wait(10) and job.outcome == "pending"
    lib.store.close()
    ls.mark_damaged(lib.store.db_path, "test: a damaged store")
    assert h.until(lambda: not lib.writer.can_write(), seconds=M.MODE_RECHECK_S * 3)
    lib.writer.release()
    assert h.until(lambda: job.outcome == "refused")
    assert job.paths == [] and lib.graduated_files() == []


def test_H_T2_an_import_whose_writer_stopped_ends_stopped_and_stays_in_the_journal(lib, tmp_path, short_lock_wait):
    """T2: a language switch (or the quit) stopped the writer with the import queued: the job waited for an answer
    that never comes — RUNNING for ever, every later import of the session waiting behind it."""
    holder = LockHolder(lib.store.db_path)              # another program's save: the import can't land
    try:
        job = F.ImportJob(lib.language, [lib.show_folder(str(tmp_path / "Downloads"))], lib.writer, lib.registry,
                          data_dir=lib.data_dir)
        job.start()
        assert h.until(lambda: lib.writer.pending() == 1)
        lib.writer.finish(time.monotonic() + 0.3)       # the switch's wait ran out: the writer let go
        assert job.wait(5) and job.outcome == "stopped"
    finally:
        holder.release()
    assert job.job.view().state == jobs.DONE
    with open(M.journal_path(lib.language), encoding="utf-8") as f:
        assert [e["op"] for e in json.load(f)["pending"]] == ["import_finished"], "the next start lands it"


def test_H_F5_a_twin_copy_that_cant_go_to_the_trash_is_listed_never_left_hidden(lib, tmp_path, monkeypatch):
    """The same folder imported again makes `name_1.srt` twins, which go to the trash; one that couldn't stayed in
    Finished's folder — never walked, listed nowhere, outside Undo. Now it is listed as it stands."""
    folder = lib.show_folder(str(tmp_path / "Downloads"))
    lib.run([folder])
    assert h.until(lambda: len(lib.heard.saved) == 1)

    def held(data_dir, rel):
        raise PermissionError(13, "the file is open in another program")
    monkeypatch.setattr(ls, "trash_file", held)
    lib.run([folder])
    assert h.until(lambda: len(lib.heard.saved) == 2)
    assert len(lib.graduated_files()) == 6 and sorted(lib.finished()) == lib.graduated_files()


def test_H_F5_copies_a_cancel_couldnt_trash_are_listed_never_left_hidden(lib, tmp_path, monkeypatch):
    folder = lib.show_folder(str(tmp_path / "Downloads"), episodes=(1, 2, 3, 4))
    holder = {}

    def heard(snapshot):                                # the first file's progress: the user presses Stop
        for view in snapshot:
            if view.kind == F.KIND and view.progress is not None and view.progress.done == 1 and "job" in holder:
                holder.pop("job").cancel()
    lib.registry.subscribe(heard)

    def held(data_dir, rel):
        raise PermissionError(13, "the file is open in another program")
    monkeypatch.setattr(ls, "trash_file", held)
    job = F.ImportJob(lib.language, [folder], lib.writer, lib.registry, data_dir=lib.data_dir)
    holder["job"] = job
    job.start()
    assert job.wait(30) and job.outcome == "cancelled"
    assert h.until(lambda: not lib.writer.pending() and lib.graduated_files())
    assert sorted(lib.finished()) == lib.graduated_files()
def test_a_store_that_turns_read_only_while_the_job_waits_copies_nothing(lib, tmp_path):
    """E4 asked again when the job starts (it may wait behind another import): no copy made only to go to the trash."""
    class Turning(Writer):
        def __init__(self):
            super().__init__()
            self.asked = 0

        def can_write(self):
            self.asked += 1
            return self.asked == 1                  # writable at the click, read-only when the job runs
    folder = lib.show_folder(str(tmp_path / "Downloads"))
    w = Turning()
    job = F.ImportJob(lib.language, [folder], w, lib.registry, data_dir=lib.data_dir)
    assert job.start() is not None and job.wait(30)
    assert job.outcome == "refused" and job.job.view().message == "read-only" and w.calls == []
    trash = os.path.join(lib.data_dir, ".trash")
    assert lib.graduated_files() == [] and (not os.path.isdir(trash) or os.listdir(trash) == [])


def test_a_copy_with_the_same_size_and_time_but_other_words_is_no_twin_and_is_kept(lib, tmp_path):
    """A twin is byte for byte, never by size and time alone (copy2 keeps the time): an episode re-timed by its
    fansub, the same length, is imported beside the old one, never sent to the trash in its place."""
    title, _resource, tag = SHOW[lib.language]
    outside = lib.show_folder(str(tmp_path / "Downloads"), episodes=(1,))
    name = f"[Group] {title} - 01.{tag}.srt"
    src = os.path.join(outside, name)
    with open(src, encoding="utf-8") as f:
        text = f.read()
    there = os.path.join(lib.data_dir, ls.GRADUATED_FOLDER, title, name)
    os.makedirs(os.path.dirname(there), exist_ok=True)
    with open(there, "w", encoding="utf-8") as f:
        f.write(text[:-2] + "9\n")                  # the same length, another line
    st = os.stat(src)
    os.utime(there, ns=(st.st_atime_ns, st.st_mtime_ns))
    job = lib.run([outside])
    assert h.until(lambda: lib.heard.saved)
    assert len(job.copied) == 1 and os.path.isfile(job.copied[0]), "the new episode kept, not trashed as a twin"
    assert os.path.basename(job.copied[0]) == f"[Group] {title} - 01.{tag}_1.srt"


# --- HELP-1213 (a learner's #help report, 12-13): a book finished before comes in as its parts ------------------- #
def _book(path, title, language, chapters=3, lines=None):
    """A real EPUB in Downloads: `chapters` chapters of tests/Test Resources' sentences in `language` (or `lines`)."""
    from ebooklib import epub
    if lines is None:
        with open(os.path.join(h.RESOURCES, language, "context_test.txt"), encoding="utf-8") as f:
            lines = [ln for ln in f.read().splitlines() if ln.strip()]
    book = epub.EpubBook()
    book.set_identifier("help-1213-" + title)
    book.set_title(title)
    book.set_language(language)
    body = "".join(f"<p>{ln}</p>" for ln in lines) * 10
    items = []
    for n in range(1, chapters + 1):
        c = epub.EpubHtml(title=f"第{n}章", file_name=f"c{n}.xhtml", lang=language)
        c.content = f"<html><body><h1>第{n}章</h1>{body}</body></html>"
        book.add_item(c)
        items.append(c)
    book.toc = items
    book.add_item(epub.EpubNcx())
    book.add_item(epub.EpubNav())
    book.spine = ["nav"] + items
    os.makedirs(os.path.dirname(path), exist_ok=True)
    epub.write_epub(str(path), book)
    return str(path)


BOOK = {"ja": "銀河鉄道の夜", "zh": "城南旧事"}


def test_an_epub_picked_comes_into_finished_as_its_parts_dated_earlier_and_the_epub_stays_where_it_was(lib, tmp_path):
    # The learner's report: an EPUB picked in *Add what you finished before…* was skipped, and the line said it was in
    # Finished already. It must come in as the library's own add brings a book: split into its parts (one splitter).
    title = BOOK[lib.language]
    epub_path = _book(tmp_path / "Downloads" / f"{title}.epub", title, lib.language)
    before = _snapshot(os.path.dirname(epub_path))
    job = lib.run([epub_path])
    assert job.outcome == "imported" and job.left == []
    assert h.until(lambda: lib.heard.saved)
    rows = lib.finished()
    from app import sources
    parts, _why = sources.book_parts(epub_path, lib.language)
    names = sources.part_names(title, len(parts), [p.label for p in parts])
    assert sorted(rows) == sorted(f"Graduated/{title}/{n}" for n in names) and len(rows) >= 2
    assert all(r["graduated_at"] is None for r in rows.values()), "dated Earlier"
    assert len({r["work_id"] for r in rows.values()}) == 1, "one title: the book"
    for name, part in zip(names, parts):
        with open(os.path.join(lib.data_dir, ls.GRADUATED_FOLDER, title, name), "rb") as f:
            assert f.read() == part.data, "the parts as the library's own split writes them"
    assert not any(p.endswith(".epub") for p in lib.graduated_files()), "the EPUB itself is never a row"
    assert _snapshot(os.path.dirname(epub_path)) == before, "the learner's EPUB untouched, still where it was"


def test_an_epub_in_a_folder_picked_comes_in_beside_the_folders_subtitles(lib, tmp_path):
    folder = lib.show_folder(str(tmp_path / "Downloads"))
    title = BOOK[lib.language]
    _book(os.path.join(folder, "原作", f"{title}.epub"), title, lib.language, chapters=1)
    job = lib.run([folder])
    assert job.outcome == "imported" and job.left == []
    show = SHOW[lib.language][0]
    assert f"Graduated/{show}/原作/{title}/{title}.txt" in lib.finished(), "a one-part book: one text, in its folder"
    assert len(lib.finished()) == 4


def test_the_same_epub_imported_again_adds_nothing_twice(lib, tmp_path):
    title = BOOK[lib.language]
    epub_path = _book(tmp_path / "Downloads" / f"{title}.epub", title, lib.language)
    lib.run([epub_path])
    assert h.until(lambda: lib.heard.saved)
    files, rows = lib.graduated_files(), sorted(lib.finished())
    again = lib.run([epub_path])
    assert again.copied == [] and again.left == []
    assert lib.graduated_files() == files and sorted(lib.finished()) == rows, "no name_1 copies, no second rows"


def test_a_manga_volume_picked_is_marked_as_manga_and_never_shares_a_book_of_its_names_folder(lib, tmp_path):
    # Sonic's review of #890: a volume came into Finished as a plain text. An EPUB of its name, before or after it,
    # keeps its own folder: the mark is the folder's, so either would be taken for the other's kind.
    from tests.test_manga_mokuro import _mokuro, _pages
    title = BOOK[lib.language]
    downloads = tmp_path / "Downloads"
    epub_path = _book(downloads / f"{title}.epub", title, lib.language)
    volume = _mokuro(str(downloads / f"{title}.mokuro"), _pages(45, lib.language))

    def kinds():
        rows = lib.store.conn.execute("SELECT rel_path, source_type FROM items WHERE tier = 'graduated'").fetchall()
        return {k: {os.path.dirname(r) for r, t in rows if (t == "manga") == (k == "manga")} for k in ("manga", "book")}
    job = lib.run([volume])
    assert job.outcome == "imported" and job.left == [] and len(job.copied) == 2
    assert kinds() == {"manga": {f"Graduated/{title}"}, "book": set()}
    lib.run([epub_path])
    assert kinds() == {"manga": {f"Graduated/{title}"}, "book": {f"Graduated/{title} (2)"}}
    files = lib.graduated_files()
    for again in ([volume], [epub_path], [str(downloads)]):
        lib.run(again)
        both = {k: {f for f in v if f.startswith(f"Graduated/{title}")} for k, v in kinds().items()}
        assert both == {"manga": {f"Graduated/{title}"}, "book": {f"Graduated/{title} (2)"}}
        assert [f for f in lib.graduated_files() if f.startswith(f"Graduated/{title}")] == files, "nothing twice"
    inside = {k: v - both[k] for k, v in kinds().items()}
    assert len(inside["manga"]) == len(inside["book"]) == 1 and inside["manga"] != inside["book"], "a folder picked"


def test_a_book_with_no_text_in_the_librarys_language_is_named_with_why_never_nothing_new(lib, tmp_path):
    # An English translation (K6: no text of the library's language) can't be taken: said by its name, and the job
    # says what it couldn't take, never "nothing new" as if it were in Finished already.
    english = _book(tmp_path / "Downloads" / "Night on the Galactic Railroad.epub", "Night", "en",
                    lines=["Giovanni ran down the hill as the festival lights came on."] * 40)
    picture = tmp_path / "Downloads" / "表紙.jpg"
    picture.write_bytes(b"\xff\xd8\xff\xe0 not content")
    job = lib.run([english, str(picture)])
    assert job.outcome == "nothing" and lib.heard.saved == []
    assert job.left == [("Night on the Galactic Railroad.epub", "text"), ("表紙.jpg", "kind")]
    assert lib.graduated_files() == []


def test_a_folder_with_nothing_it_can_take_is_named_never_nothing_new(lib, tmp_path):
    empty = tmp_path / "写真"
    empty.mkdir()
    (empty / "cover.jpg").write_bytes(b"\xff\xd8\xff")
    job = lib.run([str(empty)])
    assert job.outcome == "nothing" and job.left == [("写真", "empty")]


def test_a_locked_book_is_named_as_locked(lib, tmp_path, monkeypatch):
    # A shop's DRM (B6): `sources.book_parts` says "locked"; the import passes that on, by the book's name.
    title = BOOK[lib.language]
    epub_path = _book(tmp_path / "Downloads" / f"{title}.epub", title, lib.language)
    from app import sources
    monkeypatch.setattr(sources, "_locked", lambda path: True)
    job = lib.run([epub_path])
    assert job.outcome == "nothing" and job.left == [(f"{title}.epub", "locked")]


def test_a_damaged_book_is_named_and_the_rest_still_comes_in(lib, tmp_path, monkeypatch):
    # (HELP-1213 review) One EPUB whose reading raises must not fail the whole import: the folder's subtitles land.
    folder = lib.show_folder(str(tmp_path / "Downloads"))
    title = BOOK[lib.language]
    _book(os.path.join(folder, f"{title}.epub"), title, lib.language, chapters=1)
    from app import sources

    def broken(path, language, by=None):
        raise ValueError("a damaged zip member")
    monkeypatch.setattr(sources, "book_parts", broken)
    job = lib.run([folder])
    assert job.outcome == "imported" and job.left == [(f"{title}.epub", "text")]
    assert len(lib.finished()) == 3
