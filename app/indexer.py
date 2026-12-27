"""Background token-store reconciler.

Run as a short-lived SUBPROCESS (via the `index` dispatch) so the GUI never imports the tokenizer
— heavy work stays off the main process, per this codebase's architecture. It reconciles the
delta (changed / new / removed content files) and refreshes the tokenizer-normalized known-words
cache, then exits. Best-effort: it never crashes the app, and it only tokenizes files that changed.

This is what makes the word-selection preview *always fresh* without a full analysis run: the GUI
cheaply detects a delta (stat only), launches this, and re-reads the store when it finishes.
"""

import sys
import os

from app.batch_gc import without_cycle_collection


def _content_files(data_dir, language=None):
    # Must match the analyzer's list exactly, or the store would index files a run never reads (or
    # miss ones it does). With a library store (or its read-only copy) that IS the analyzer's list
    # (Library_Store_Spec K2): a file Graduate left in its tier folder is no longer in it, and indexing it
    # would only be undone by the next run's reconcile. Without one, the walk with the shared
    # CONTENT_EXTENSIONS, as before.
    if language:
        try:
            from app import library_store
            mode, _reason = library_store.check_mode(language, data_dir, busy_wait=0.0)
        except Exception:
            mode = "json"
        if mode in ("store", "read-only"):
            from app.analyzer import resolve_found_files
            return [path for path, _label, _weight, _type in resolve_found_files(language, verbose=False)]
    from app.path_utils import is_content_file
    files = []
    for folder in ("HighPriority", "LowPriority", "GoalContent"):
        base = os.path.join(data_dir, folder)
        if os.path.isdir(base):
            for root, _dirs, names in os.walk(base):
                for name in names:
                    if is_content_file(name):
                        files.append(os.path.join(root, name))
    return files


def token_store_lists(language, data_dir, files, busy_wait=0.0):
    """The token store's lists (L2.2 05 §5.10, 9b) for `files`, the run's list (`_content_files`, Generate's
    found files): (counted, {"kept", "aside", "elsewhere", "forgotten", "moved"}) — `Store.reconcile(counted, ...,
    **more)`, and `needs_reconcile`. With a ready library store: counted = `files` as given, then the store's counted
    items they lack (a missing item keeps counting until the user decides); kept = `text_lists()`' kept list (New
    arrivals, removed items whose text wasn't forgotten); aside = its set-aside list (reference: Finished, W-1b, and
    watched episodes while *Keep studying watched episodes* is off, W-1 — never summed, still the name tables' evidence
    and a sentence source), less what `files` names; elsewhere = {a removed item's path: where its file is in the
    trash}; forgotten = the removed items whose sentences the user forgot; moved = the library store's move notes
    (`text_moved`, D7a), (old, old size, old mtime_ns, new, size, mtime_ns).
    Absolute paths under `data_dir`. Without one (JSON mode, no library store): (`files`, {}) — the kept and set-aside
    rows and their text left as they are. (None, None) when a library store is there but its lists can't be read now
    (busy, read-only, an error): don't reconcile — `files` lacks its missing items, which would leave the token store
    with their text unkept. `busy_wait`: how long a busy store is waited out, at its check and at its open (none by
    default: the 2.x window asks on its own thread); Generate's `run_lists`, the indexer's run and the check before it
    (`chores.index_needed`, on the chores' worker) pass `BUSY_AT_OPEN`."""
    try:
        from app import library_store
        from app.path_utils import get_user_files_path
        mode, reason = library_store.check_mode(language, data_dir, busy_wait=busy_wait)
        if mode == "json":
            return files, {}
        if mode != "store":
            return None, None
        store = library_store.open_store(language, data_dir, get_user_files_path(language), role="reader",
                                         busy_wait=busy_wait)
        if store is None:
            return None, None
        with store:
            counted_rel, kept_rel, aside_rel = store.text_lists()
            trashed, forgotten, moved = store.text_elsewhere(), store.text_forgotten(), store.text_moved()
    except Exception:
        return None, None

    def full(rel):
        return os.path.join(data_dir, *(rel[2:] if rel.startswith("./") else rel).split("/"))

    from app.token_index import _norm
    seen = {_norm(p) for p in files}
    counted = list(files)
    for rel in counted_rel:
        path = full(rel)
        if _norm(path) not in seen:
            seen.add(_norm(path))
            counted.append(path)
    aside = [full(rel) for rel in aside_rel if _norm(full(rel)) not in seen]
    return counted, {"kept": [full(rel) for rel in kept_rel], "aside": aside,
                     "elsewhere": {full(rel): full(where) for rel, where in trashed.items()},
                     "forgotten": [full(rel) for rel in forgotten],
                     "moved": [(full(old), old_size, old_ns, full(new), size, ns)
                               for old, old_size, old_ns, new, size, ns in moved]}


def run_lists(language, data_dir, files, store):
    """Generate's lists for `store.reconcile` (the token store `store`): `token_store_lists`; when the library store
    can't be read now (busy, read-only), the run's list alone, with every other counted or set-aside row the token
    store holds handed on as set aside — summed nowhere, dropped never (a watched episode the indexer hasn't moved
    yet keeps its tokens); the indexer's next pass, with the library's lists, puts each where it belongs.
    A store busy for a moment is waited out, as an open waits (`BUSY_AT_OPEN`; Generate is a child process): the run
    reads these lists while the store's helper it spawned at its start writes the copy, and a read with no wait lost
    the set-aside list there — a watched episode the token store had no row for was read again by the next Generate
    (Flake-F3)."""
    from app.library_store import BUSY_AT_OPEN
    counted, more = token_store_lists(language, data_dir, files, busy_wait=BUSY_AT_OPEN)
    if counted is not None:
        return counted, more
    from app.token_index import _norm
    named = {_norm(p) for p in files}
    return list(files), {"aside": [p for p in store.counted_files() + store.aside_files() if p not in named]}


PROGRESS_LINE = "Indexer: {done} of {total}"     # read back by setup's load screen (`services.setup_load.read_count`)
PROGRESS_EVERY = 0.5                             # seconds between two progress lines (and the last one, always)


# The file the window makes when a Generate waits for this run (`Chores._yield_index`): asked between two batches of
# the one step that can wait, the sieves' back-fill.
YIELD_ENV = "SURASURA_INDEX_YIELD"


def yielding():
    """Has the window asked this run to end soon (a Generate waits)? False outside the window."""
    path = os.environ.get(YIELD_ENV)
    return bool(path) and os.path.exists(path)


def _progress_printer(clock=None):
    """`reconcile`'s `progress`: a line `PROGRESS_LINE` at most every PROGRESS_EVERY s, and the last, flushed — the
    window's log of this run (`Chores`' `indexer-window.log`) is where setup's load screen reads its count."""
    import time
    clock = clock or time.monotonic
    last = [float("-inf")]

    def told(done, total):
        now = clock()
        if done >= total or now - last[0] >= PROGRESS_EVERY:
            last[0] = now
            print(PROGRESS_LINE.format(done=done, total=total), flush=True)
    return told


def _holding_indexer(run):
    """Run `run` holding the `indexer` lock (`app/locks.py`): informative — `surasura-cli status` reports the indexer
    busy while it is held (P0.3 03) — and one index run at a time per install: a second waits for the first, then
    reconciles whatever the first did not see."""
    import functools

    @functools.wraps(run)
    def wrapper(*args, **kwargs):
        held = None
        try:
            from app import locks
            held = locks.take("indexer", "indexing", wait=None)
        except Exception as e:
            print(f"Indexer: its lock can't be used ({e}); indexing without it.")
        try:
            return run(*args, **kwargs)
        finally:
            if held is not None:
                held.release()
    return wrapper


# --- CLOSED-1: new files are read while Surasura is closed. A drop (`register`), or a window closing with indexing
# left, wakes this program with no window (`wake`); it reads what is new and leaves: no tray, no startup entry.
# **Nothing asked is lost:** each ask is stamped first (`owe`), looked at after. A run writes down the stamp it answered
# (`_index`, whoever started it) and looks again once its lock is let go; a window looks once its claim is let go
# (`chores.hand_over`). One such run a language; `indexer`'s lock keeps one index run at a time, as ever.
CLOSED_LOOK_S = 0.5             # how often a windowless run looks whether it must leave


def _mark(language, name):
    from app.path_utils import get_local_data_path
    return os.path.join(get_local_data_path(), "indexing", f"{language}.{name}")


def _stamp(language, name):
    try:
        with open(_mark(language, name), encoding="utf-8") as f:
            return f.read(64)
    except (OSError, RuntimeError):
        return None


def _write_stamp(language, name, stamp):
    """Whole or not at all; a mark that can't be written (a full disk) is no error: the next open reads the files."""
    path = _mark(language, name)
    tmp = f"{path}.{os.getpid()}.tmp"
    try:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(tmp, "w", encoding="utf-8") as f:
            f.write(stamp)
        os.replace(tmp, path)
    except OSError as e:
        print(f"Indexer: a mark couldn't be written: {e}")


def owe(language):
    """`language` has files to read: stamped, unique an ask."""
    import uuid
    _write_stamp(language, "asked", uuid.uuid4().hex)


def owed(language):
    """Was `language` asked for since the last run that answered?"""
    asked = _stamp(language, "asked")
    return asked is not None and asked != _stamp(language, "read")


def closed_lock(language):
    return f"index-closed-{language}"


def wake(language, settings, popen=None):
    """`language` has files to read and no window may be open to do it: the ask stamped, then a windowless run started
    below normal priority -> its process, or None: a window is open (its own work), one runs already (it looks again
    before it leaves), an update is staged, *Surasura*'s circle is paused, or automatic indexing is off."""
    if os.environ.get("SURASURA_NO_AUTOINDEX"):
        return None
    if os.environ.get("SURASURA_TEST_ROOT") and os.environ.get("SURASURA_CLOSED_INDEX") != "1":
        return None                             # (as Connect's kick: a detached process would outlive its test)
    owe(language)
    from app import library_store, locks, settings_manager
    from app.instance_name import window_open
    if (settings_manager.paused(settings, "surasura") or window_open() or locks.in_use(closed_lock(language))
            or library_store.update_staged(looks=library_store.PROBE_LOOKS)):
        return None
    import subprocess
    from app.connect import kick
    from app.connect.power import popen_below_normal
    from app.path_utils import build_subprocess_env, get_local_data_path, is_frozen, program_beside
    command = ([program_beside("Surasura"), "index", "--headless"] if is_frozen()
               else [sys.executable, os.path.abspath(__file__)]) + ["--language", language, "--closed"]
    options = dict(popen=popen, cwd=get_local_data_path(), env=build_subprocess_env(is_frozen()), close_fds=True,
                   stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    if sys.platform != "win32":
        return popen_below_normal(command, start_new_session=True, **options)
    flags = kick.CREATE_NO_WINDOW | kick.CREATE_NEW_PROCESS_GROUP
    try:                                        # outlives hato, which may end its own children with it
        return popen_below_normal(command, creationflags=flags | kick.CREATE_BREAKAWAY_FROM_JOB, **options)
    except OSError:
        return popen_below_normal(command, creationflags=flags, **options)


def _must_leave():
    """A window opened (it reads the files itself), or an update waits to swap this program."""
    from app import library_store
    from app.instance_name import window_open
    return window_open() or library_store.update_staged(looks=library_store.PROBE_LOOKS)


def _leave_when_asked():
    """(A thread.) Ends this process as soon as it must leave: what it was writing is one transaction, rolled back, and
    the ask stays owed."""
    import time
    while True:
        try:
            if _must_leave():
                os._exit(0)
        except Exception as e:
            print(f"Indexer: a look failed: {e}")
        time.sleep(CLOSED_LOOK_S)


def _closed_can(language):
    """May a windowless run read `language` now? Not a whole re-read after an update (the window's, with its own
    screen and order: FIRST-START), nor on battery as many files as the pool takes: both wait for the next open."""
    from app import settings_manager, token_index
    from app.connect import power
    from app.library_store import BUSY_AT_OPEN
    from app.path_utils import get_data_path
    from app.zh_script import effective
    settings = settings_manager.load_settings()
    script = effective(language, settings.get("zh_script", "asis"))
    if settings_manager.paused(settings, "surasura") or token_index.whole_read_needed(
            language, token_index.build_signature(language, script=script)):
        return False
    if not power.on_battery():
        return True
    data_dir = get_data_path(language)
    files, more = token_store_lists(language, data_dir, _content_files(data_dir, language), busy_wait=BUSY_AT_OPEN)
    if files is None:
        return False
    store = token_index.open_store(language)
    try:
        return store.unread_files(files, **more) < token_index.POOL_MIN_FILES
    finally:
        store.close()


def _closed(language, turn=None):
    """The windowless run: while something is owed, its turn waited for, then the indexer's own run."""
    from app import locks
    from app.connect import power
    if turn is None:
        from app.services.gentle import alone as turn
    while owed(language):
        try:
            held = locks.take(closed_lock(language), "indexing while closed", wait=1.0)   # (a look holds it a ms)
        except locks.Busy:
            return                              # that one looks again before it leaves
        try:
            turn()
            asked = _stamp(language, "asked")
            if not _closed_can(language):
                return
            _index(language, fills=not power.on_battery())
            if _stamp(language, "read") != asked and _stamp(language, "asked") == asked:
                return                          # it couldn't be read now (busy, a full disk): never a loop of tries
        finally:
            held.release()


def main():
    import argparse
    parser = argparse.ArgumentParser(description="Surasura background token indexer")
    parser.add_argument("--language", type=str, default="ja")
    parser.add_argument("--grammar", action="store_true",
                        help="the grammar step after a Japanese Generate (the window's `grammar` job)")
    parser.add_argument("--closed", action="store_true", help="no window is open: read what is owed, then leave")
    args, _ = parser.parse_known_args()
    if args.closed:
        from app.services import window_idle
        window_idle.thread(_leave_when_asked, name="indexer-leave", tier=window_idle.T2).start()
        return _closed(args.language)
    return (_grammar if args.grammar else _index)(args.language)


@without_cycle_collection
def _grammar(language):
    """YARDSTICK (option D): the window's background step after a Japanese Generate — each file's JLPT grammar found
    once (the one-time fill: a batch a transaction, so a stop keeps its batches and the next step goes on), then the
    Stats page's grammar table folded from the Generate's clear lines (`jlpt.refresh`). Never the indexer's lock (a
    Generate's reconcile and the indexer are never held by it: the window stops it when a Generate is asked)."""
    try:
        from app import jlpt, settings_manager
        filled, table = jlpt.refresh(language, settings_manager.load_settings())
        if table is None:
            print("Grammar: no Japanese list yet.")
        else:
            print(f"Grammar: {filled} files read for grammar; {len(table['points'])} points in your library"
                  + (f", {table['unread']} files not read yet" if table.get("unread") else "") + ".")
    except Exception as e:
        print(f"Grammar: skipped ({e})")     # never fatal: the Grammar view says it is getting ready


@without_cycle_collection
@_holding_indexer
def _index(language, fills=True):
    """`fills`: the one-time back-fills of a store from before them (lengths, sieves) too; on battery a windowless run
    leaves them for later (CLOSED-1)."""
    try:
        from app import token_index
        from app import settings_manager
        from app.path_utils import get_data_path, get_user_files_path
        from app.zh_script import effective

        asked = _stamp(language, "asked")       # CLOSED-1: before the lists: an ask from here on is another run's
        data_dir = get_data_path(language)
        # START-INDEX: the window starts this child and the store's helper together: a store busy for a moment is
        # waited out, as Generate's `run_lists` does
        from app.library_store import BUSY_AT_OPEN
        files, more = token_store_lists(language, data_dir, _content_files(data_dir, language),
                                        busy_wait=BUSY_AT_OPEN)
        if files is None:
            print(f"Indexer: the library can't be read now; '{language}' is indexed next time.")
            return

        # Must match the tokenizer identity a Generate run uses, or the two would fight over the
        # store (each rebuilding the other's tokens). The GUI passes --reinforce and --zh-script to
        # the analyzer for zh from these settings; mirror that here.
        settings = settings_manager.load_settings()
        reinforce = bool(settings.get("reinforce_segmentation", False))
        script = effective(language, settings.get("zh_script", "asis"))

        store = token_index.open_store(language)
        try:
            # Delta reconcile: only changed/new files are tokenized; a file in neither list is dropped, a kept one's
            # text kept (its own file) and never counted.
            store.reconcile(files, token_index.make_tokenizer(language, reinforce=reinforce, script=script),
                            build_signature=token_index.build_signature(language, reinforce, script),
                            data_dir=data_dir, progress=_progress_printer(), **more)
            # HOURS-REAL: the lengths a store from before lacks, a batch a transaction (each short: a Generate waiting
            # on the store's write lock waits for one batch at most); the level's hours count those at Minutes per
            # file meanwhile, so the readout moves to the real number as they fill.
            # A file it couldn't read before (a drive unplugged then) is read again first, once a run.
            try:
                if fills and store.retry_unread(language):
                    print("Indexer: some lengths still can't be read; next time.")
                filled, rows = 0, store.conn.execute("SELECT COUNT(*) FROM files").fetchone()[0]
                passes = rows // token_index.BACKFILL_BATCH + 1 if fills else 0         # (never more than rows)
                for _ in range(passes):
                    looked = store.backfill_lengths(language)
                    filled += looked
                    if looked < token_index.BACKFILL_BATCH:
                        break
                if filled:
                    print(f"Indexer: lengths read for {filled} files.")
            except Exception as e:
                print(f"Indexer: lengths not read now ({e}); next time.")
            if language in ("ja", "zh"):
                # The library's name tables the reconcile just computed: the known words read with them.
                from app import names
                names.use_library_tables(store.names_tables(), language=language)

            # Refresh the tokenizer-normalized known-words cache if KnownWord.json changed (edit,
            # delete, or new). Makes the preview's known-filter EXACT (not the GUI's dictForm approx).
            known_file = os.path.join(get_user_files_path(language), "KnownWord.json")
            sig = token_index.known_signature(known_file, script)
            suffix = store.known_suffix()    # the key's settings and tables, worked out once (STORE-KEY)
            from app import analyzer
            # (and the known-words figure's record, when the store has none for this file: KNOWN-COUNT)
            if store.get_cached_known(sig, suffix) is None or analyzer._figure_missing(store, known_file):
                analyzer.SANITIZE_JA = (language == "ja")
                # The SAME tokenizer a run uses. This used to build ChineseTokenizer() with no
                # reinforce while the analyzer passed it, and both write this one cache entry.
                tok = (analyzer.ChineseTokenizer(reinforce_segmentation=reinforce, script=script)
                       if language == "zh" else analyzer.JapaneseTokenizer())
                # Through the store's per-term cache (G8): after a sync only the words it added are tokenized.
                analyzer.read_known_words(store, known_file, sig, tok, missed=suffix)
            # Words made whole (だから) that were known by their pieces start known, once; then the file is read again.
            from app.services import new_words
            if new_words.is_open(settings, language):
                try:
                    from app.sentence_corpus import known_sets
                    analyzer.SANITIZE_JA = True
                    if new_words.settle(language, *known_sets(language, store, settings)) is not None:
                        known_sets(language, store, settings)
                except Exception as e:
                    print(f"Indexer: words known by their pieces not marked now ({e}); next time.")
            # PICK-SLOW: which words each file may hold, for a store from before `sieves` — last, the learner's words
            # are ready by now; it ends for a waiting Generate, and the next run goes on from its last batch.
            try:
                made = store.backfill_sieves(stop=yielding) if fills else 0
                if made:
                    print(f"Indexer: word sieves made for {made} files"
                          + (", the rest next time." if store.sieves_missing() else "."))
            except Exception as e:
                print(f"Indexer: word sieves not made now ({e}); next time.")
        finally:
            store.close()
        if asked is not None:
            _write_stamp(language, "read", asked)
        print(f"Indexer: reconciled {len(files)} files for '{language}'.")
    except Exception as e:
        # Never fatal — the preview just falls back to 'as of last run'.
        print(f"Indexer: skipped ({e})")


if __name__ == "__main__":
    main()
