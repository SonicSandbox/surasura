"""The warm arrivals worker (E2.2 D10–D11, K9): `app_entry.py arrivals-worker --headless --language <ja|zh> [analyzer
arguments]` — one process per language that keeps the tokenizer, the last Generate's plan and its view (`arrivals.View`,
`arrivals.Gates`) loaded, and answers each arrival in one pass, so a drag never waits on a tokenizer or on Python's lock
in the window (the window's spec 04 §4.1).

JSON lines on stdin, one answer line each on stdout (UTF-8):

    {"id": 1, "op": "estimate", "path": "<file>", "placed": [<file> | {"path", "tier", "before", "after"}, …]}
        -> {"id": 1, "op": "estimate", "path", "words", "n_new_top", "n_new_after_show", "after", "known_pct",
            "known", "counted", "exact", "moved", "record", "pick", "cached", "key"}     (`arrivals.estimate`,
            `pick_words`; `key`: all it was counted from, what the window keeps it under: `arrival_figures`)
           with no plan for this language yet: {"exact": false, "reason": "no-plan", "known_pct", …} (the numbers a
           plan isn't needed for)
    {"id": 3, "op": "study", "path", "title", "scope"} -> {"elements", "words", …}: ▶ *Study this now*'s page
                                  data for one title (鵜 Ukai, UKAI-SCORE; `Worker.study`), or {"reason"}
    {"id": 2, "op": "reload"}  -> the view built again          {"op": "stats"} -> what it has worked out, its memory
    {"op": "quit"}             -> it answers, then ends
    {"id": 4, "op": "warm", "idle": 600} -> {"id": 4, "op": "warm"}: nothing worked out, it only stays (HIER-P1)

Any request may carry `"idle"`: the seconds it stays after it without a request, when longer than its own idle minutes
(HIER-P1: while 鵜 Ukai is in use the client keeps it warm, so an arrival Ukai adds never pays its cold start).

`placed`: the files placed since the plan, in the order placed — each counted in with this one by the gates, and in
the order *N new* reads (a bare path, or a tier of None: after its folder's last item, else the top of NOW; anchors are
data-folder-relative ids, as the plan names its files). A request it can't answer gets {"id", "error"}.

It ends when its input closes (its parent died), on "quit", and after `IDLE_SECONDS` without a request (Sonic, E2.2-2;
`--idle-seconds` for a test), or the last request's `"idle"` when that is longer. It reloads the view by itself when the plan file's run signature or the known words
change, and when the settings or the word lists change what a run reads (the analyzer's arguments read again from the
settings, unless the command line gave them; a new tokenizer then). A view whose known words, word lists, settings,
arguments, frequency lists or engine aren't the plan's (`order_free_parts`) answers nothing as exact ("stale"): the next
Generate's list isn't the plan's. A placed file the plan already holds is the plan's (a Generate re-baselined since):
never counted in twice. Every estimate names the plan it was read against ("plan": its run signature). An answer is
kept by (path, mtime, size, the plan's run signature, the known words' signature, what was placed): asked again,
nothing is worked out again (S19). **It writes nothing** — not the token store (the store is
opened only to build the view, and closed: the arrival is read here, `arrivals.read`), not results/, no known-words
cache (`read_known_words(keep=False)`).
"""
import argparse
import json
import os
import queue
import sys
import threading
from collections import OrderedDict

IDLE_SECONDS = 120              # Sonic (E2.2-2): "could even be after 1-2 minutes"
WARM_CAP_S = 3600.0             # HIER-P1: the longest a request may keep it (a client's mistake never holds it for ever)
_NO_LIST = object()             # a file read while a Generate wrote its list: its pick is made again (`_read`)
KEEP = 64                       # answers (and arrivals read) kept, newest last; a longer show's files all are (`keep`)
# A line each language's warm-up reads through every step of an answer (`Worker._warm_up`).
SAMPLE = {"ja": "今日は駅前の本屋で、友達と待ち合わせをしたんだけど、結局来なかった。", "zh": "今天我在车站前的书店等朋友，结果他没来。"}


def _memory():
    """This process's memory, MB: {"private_mb", "working_set_mb"} (Windows), else {"max_rss_mb"} or None."""
    try:
        if sys.platform == "win32":
            import ctypes
            from ctypes import wintypes

            class PMC(ctypes.Structure):
                _fields_ = [("cb", wintypes.DWORD), ("PageFaultCount", wintypes.DWORD)] + [
                    (name, ctypes.c_size_t) for name in (
                        "PeakWorkingSetSize", "WorkingSetSize", "QuotaPeakPagedPoolUsage", "QuotaPagedPoolUsage",
                        "QuotaPeakNonPagedPoolUsage", "QuotaNonPagedPoolUsage", "PagefileUsage", "PeakPagefileUsage",
                        "PrivateUsage")]
            k = ctypes.WinDLL("kernel32")
            k.GetCurrentProcess.restype = wintypes.HANDLE
            psapi = ctypes.WinDLL("psapi")
            psapi.GetProcessMemoryInfo.argtypes = [wintypes.HANDLE, ctypes.POINTER(PMC), wintypes.DWORD]
            pmc = PMC()
            pmc.cb = ctypes.sizeof(PMC)
            if psapi.GetProcessMemoryInfo(k.GetCurrentProcess(), ctypes.byref(pmc), pmc.cb):
                return {"private_mb": round(pmc.PrivateUsage / 1048576, 1),
                        "working_set_mb": round(pmc.WorkingSetSize / 1048576, 1)}
            return None
        import resource
        return {"max_rss_mb": round(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024, 1)}
    except Exception:
        return None


class Worker:
    """The worker's state: the warm view of the last Generate (built on first need, again when the plan or the known
    words change), and the answers kept."""

    def __init__(self, language, argv=()):
        from app import analyzer
        self.language = language
        self.argv = list(argv)                      # empty: the Generate the dashboard and the window run (settings)
        self._read_settings()
        self.plan_path = os.path.join(analyzer.RESULTS_DIR, analyzer.PLAN_FILE)
        self.warm = None                            # {"view", "gates", "order", "ids", "listed", "signature", "parts"}
        self.plan_stat = self.known_sig = self.inputs = None
        self.reads, self.answers = OrderedDict(), OrderedDict()
        self.keep = KEEP                            # arrivals read that are kept (`estimate`)
        self.counts = {"views": 0, "reads": 0, "estimates": 0}
        self._pitch = None                          # the journey's readings, made at the first ▶ (`study`)

    # --- the view ------------------------------------------------------------------------------------------------ #
    def _read_settings(self):
        """The settings as a run reads them: the logic block into the analyzer's, the arguments (unless given)."""
        from app import analyzer, settings_manager
        settings = settings_manager.load_settings()
        analyzer.LOGIC.update(settings.get("logic", {}))
        argv = self.argv
        if not argv:
            from app import run_args
            argv = run_args.analyzer_args(settings, self.language)[1:]
        self.args = analyzer.parse_analysis_args([f"--language={self.language}"] + list(argv))
        self.send_grammar = bool(settings.get("connect_send_grammar", True))

    def _known_file(self):
        from app.path_utils import get_user_files_path
        return os.path.join(get_user_files_path(self.language), "KnownWord.json")

    def _inputs(self):
        """The stat of what else a view reads: settings.json, then the word lists (stat only)."""
        from app.path_utils import get_settings_path, get_user_files_path
        folder = get_user_files_path(self.language)
        out = []
        for path in (get_settings_path(), *(os.path.join(folder, name) for name in (
                "IgnoreList.txt", "Blacklist.txt", "GraduatedList.txt"))):
            try:
                st = os.stat(path)
                out.append((st.st_mtime_ns, st.st_size))
            except OSError:
                out.append(None)
        return tuple(out)

    def _parts(self):
        from app import arrival_figures
        return arrival_figures.matched_parts(self.language, self.args)

    def current(self, force=False):
        """The warm state for the plan and known words as they stand (built again only when either changed)."""
        from app import plan_engine, token_index, zh_script
        try:
            st = os.stat(self.plan_path)
            plan_stat = (st.st_mtime_ns, st.st_size)
        except OSError:
            plan_stat = None
        inputs, fresh = self._inputs(), False      # fresh: the settings moved what a run reads (a new tokenizer)
        if self.warm is not None and inputs != self.inputs:
            settings_moved = inputs[0] != self.inputs[0]
            if settings_moved:
                self._read_settings()
            parts = self._parts()
            if parts is not None and parts == self.warm["parts"]:
                self.inputs = inputs                # saved, but nothing a run reads moved (a theme, a window's key)
            else:
                force, fresh = True, settings_moved
        known_sig = token_index.known_signature(self._known_file(),
                                                zh_script.effective(self.language, self.args.zh_script))
        if not force and self.warm is not None and plan_stat == self.plan_stat and known_sig == self.known_sig:
            return self.warm
        plan = None
        if plan_stat is not None:
            try:
                plan = plan_engine.load(self.plan_path, pools=False)
            except plan_engine.PlanError:
                plan = None
            if plan is not None and plan.header.get("language") != self.language:
                plan = None
        signature = plan.header.get("run_signature") if plan is not None else None
        if (not force and self.warm is not None and known_sig == self.known_sig
                and signature == self.warm["signature"]):
            self.plan_stat = plan_stat              # the same run's plan, written again: the view holds
            return self.warm
        self.warm = self._build(plan, fresh)
        self.plan_stat, self.known_sig, self.inputs = plan_stat, known_sig, inputs
        return self.warm

    def _build(self, plan, fresh=False):
        """The view of `plan` (None: no plan for this language — a bare view, its known words alone). `fresh`: the
        settings moved what a run reads, so the tokenizer is made again."""
        from app import arrival_figures, arrivals, names, plan_engine, token_index
        if self.warm is not None and not fresh:
            self._read_settings()                   # as the Generate read them
        tokenizer = self.warm["view"].tokenizer if self.warm is not None and not fresh else None
        parts = self._parts()
        self.counts["views"] += 1
        self.reads.clear()
        self.answers.clear()
        if plan is None:
            bare = plan_engine.Plan({"floor": 0, "run_signature": None, "phrase_entries": []}, [], [], [], [], [])
            view = arrivals.View.build(self.language, bare, None, self.args, tokenizer=tokenizer)
            return {"view": view, "gates": None, "order": None, "ids": frozenset(), "listed": {}, "signature": None,
                    "parts": parts, "evidence": frozenset()}
        store = token_index.open_reader(self.language)     # read only: no schema made, no damaged file rebuilt
        try:
            view = arrivals.View.build(self.language, plan, store, self.args, tokenizer=tokenizer)
            if self.language == "ja":
                names.use_library_tables(view.names_tables, pin=True)     # never re-read while warm
            gates = arrivals.Gates.build(view, store) if store is not None else None     # None: never "exact"
            # The files whose name records are in the gates' sums already — counted and set aside (Finished, watched
            # episodes; a row finished since the plan may still be counted until the indexer runs): never added twice
            evidence = (frozenset(store.counted_files() + store.aside_files()) if store is not None
                        and self.language == "ja" else frozenset())
        finally:
            if store is not None:
                store.close()                       # the arrivals are read here, never through the store
        view.store = None
        if gates is not None and not gates.stale:
            kept = plan.header.get("order_free_parts")
            moved = [name for name in arrival_figures.MATCHED if parts is None or not isinstance(kept, dict)
                     or kept.get(name) != parts[name]]
            if moved:                               # the next Generate's list isn't this plan's: nothing is exact
                gates.stale = f"the plan's {', '.join(moved)} moved since"
        order = arrivals.Order(plan)
        # The plan's tables only from here on: its per-file lines (most of its memory) are read into `order`.
        view.plan = plan_engine.Plan(plan.header, plan.files, plan.keys, plan.rows, plan.ties, None, plan.spell)
        signature = plan.header.get("run_signature")
        warm = {"view": view, "gates": gates, "order": order, "ids": frozenset(order.ids),
                "listed": self._listed(signature), "signature": signature, "parts": parts, "evidence": evidence}
        try:
            self._warm_up(warm)
        except Exception as e:                      # only a head start: the first arrival loads what this didn't
            print(f"arrivals worker: the warm-up failed: {e}", file=sys.stderr)
        return warm

    def _warm_up(self, warm):
        """One short line through every step an answer takes — reading it as the store would, the record, the gates,
        the pick over a cue — so the tables each step loads on first use are loaded with the view (the cold start pays
        for them, not the first arrival). Reads no file, writes nothing."""
        from app import arrivals, cues
        view, text = warm["view"], SAMPLE[self.language]
        sentences, names_record = arrivals.read_text(view, text)
        rec = arrivals.record(sentences, view, names=names_record)
        if warm["gates"] is not None:
            warm["gates"].check([rec])
        arrivals.estimate(view, warm["gates"], warm["order"], rec)
        arrivals.pick_cues(view, cues.Cues([cues.Cue(0, 0, 3000, text, 0, False, True)]), self._list_of(warm),
                           self.send_grammar)

    def _listed(self, signature=None):
        """{(Word, Reading): its place} on the last Generate's list (its priority CSV, as Connect's pick reads it), or
        None while a Generate is writing a new one: `results/`'s run stamp doesn't name the plan's run (`signature`)
        and the `results` lock is held (a7: the lists are written whole, temp + replace, so outside a run the last one
        is read — a run that was stopped or failed left the last good list). None is never kept: the next pick asks
        again (`_list_of`). {} when it can't be read: the pick ranks by nothing listed."""
        import csv
        from app import analyzer, locks
        from app.path_utils import list_reader
        if signature is not None and analyzer.read_run_stamp(analyzer.RESULTS_DIR) != signature \
                and locks.in_use("results"):
            return None
        from app import journey_render
        out, said, sources = _Listed(), {}, {}
        try:
            with open(os.path.join(analyzer.RESULTS_DIR, "priority_learning_list.csv"), encoding="utf-8-sig",
                      newline="") as f:
                for row in list_reader(f):
                    key = (row.get("Word", ""), row.get("Reading", ""))
                    if key in out:
                        continue
                    out[key] = len(out)
                    # (FRICTION-UKAI) ▶'s page shows each word's sentences from this Generate too: kept in the same one
                    # read, its sources' names shared (`study_rows`)
                    lines = journey_render.sentences_of(row, 0)
                    if lines:
                        said[key] = tuple((text, sources.setdefault(rel, rel)) for text, rel in lines)
        except (OSError, ValueError, csv.Error) as e:   # unreadable or damaged: the pick ranks by nothing listed
            print(f"arrivals worker: the list couldn't be read: {e}", file=sys.stderr)
            out, said = _Listed(), {}
        out.said = said
        return out

    def _list_of(self, warm):
        """The warm view's list: read once a Generate isn't writing it (`_listed`), kept from then on; {} meanwhile."""
        if warm["listed"] is None:
            warm["listed"] = self._listed(warm["signature"])
        return warm["listed"] or {}

    # --- the answers --------------------------------------------------------------------------------------------- #
    def _key(self, path, warm):
        st = os.stat(path)
        return (os.path.normcase(os.path.abspath(path)), st.st_mtime_ns, st.st_size, warm["signature"],
                self.known_sig)

    def _read(self, path, warm, placed=False):
        """(record, pick) of one arrival, kept by its key. `placed`: asked for its record alone (the
        pick it comes with may be `_NO_LIST`)."""
        from app import arrivals, token_index
        key = self._key(path, warm)
        held = self.reads.get(key)
        if held is not None:
            self.reads.move_to_end(key)
            if placed or held[1] is not _NO_LIST:
                return key, held
        view = warm["view"]
        if held is None:
            sentences, names_record = arrivals.read(view, path)
            if token_index._norm(path) in warm.get("evidence", ()):
                names_record = {}                   # a Finished row's *What if*: its names count once, as they do now
            rec = arrivals.record(sentences, view, path, names=names_record)
            self.counts["reads"] += 1
        else:
            rec = held[0]                           # (read before, its pick still owed)
        picked = None
        if warm["order"]:
            try:
                picked = arrivals.pick_words(view, path, self._list_of(warm), self.send_grammar)
            except Exception as e:                  # a subtitle the pick can't read: the estimate still answers
                print(f"arrivals worker: no pick for {os.path.basename(path)}: {e}", file=sys.stderr)
        unlisted = warm["listed"] is None and warm["order"]
        self.reads[key] = (rec, _NO_LIST if unlisted else picked)   # (a7: a pick made with no list, a Generate writing
        #                                                             it, is never kept; the file's record is)
        while len(self.reads) > self.keep:
            self.reads.popitem(last=False)
        return key, (rec, picked)

    def _rel(self, path):
        from app.path_utils import get_data_path
        try:
            rel = os.path.relpath(os.path.abspath(path), os.path.abspath(get_data_path(self.language)))
        except ValueError:                          # another drive: not in the library's data folder
            return None
        if rel == os.pardir or rel.startswith(os.pardir + os.sep) or os.path.isabs(rel):
            return None
        return rel.replace("\\", "/")

    def estimate(self, request):
        from app import arrivals
        path = request["path"]
        warm = self.current()
        figure = self._figure_key(request, warm)    # (CLOSED-2: before anything is read)
        placed_in = []
        for entry in request.get("placed") or ():
            entry = {"path": entry} if isinstance(entry, str) else dict(entry)
            if self._rel(entry["path"]) in warm["ids"]:
                continue                            # the plan holds it already (a Generate re-baselined since)
            placed_in.append(entry)
        # ARR-LONG: each episode is counted after all before it: a show longer than KEEP pushed out the very files its
        # next episode needs, and every one of them was read again for each. So the show is kept, and KEEP besides (a
        # file asked between two episodes pushes none out); never made smaller: the memory goes with the worker.
        self.keep = max(self.keep, KEEP + len(placed_in))
        key, (rec, picked) = self._read(path, warm)
        placed, keys = [], []
        for entry in placed_in:
            p_key, (p_rec, _p) = self._read(entry["path"], warm, placed=True)
            keys.append((p_key, entry.get("tier"), entry.get("before"), entry.get("after")))
            placed.append({"id": self._rel(entry["path"]) or entry["path"], "record": p_rec,
                           "tier": entry.get("tier"), "before": entry.get("before"), "after": entry.get("after")})
        answer_key = (key, tuple(keys))
        held = self.answers.get(answer_key)
        if held is not None:
            self.answers.move_to_end(answer_key)
            return dict(held, cached=True, key=figure)
        if warm["order"] is None:
            total, baseline = rec["prog"][0], rec["prog"][1]
            out = {"words": [], "n_new_top": None, "n_new_after_show": None, "after": None,
                   "known_pct": round(baseline / total * 100, 2) if total else None, "known": baseline,
                   "counted": total, "ks": rec.get("ks"), "exact": False, "moved": [], "reason": "no-plan", "record": None, "pick": None}
        else:
            out = arrivals.estimate(warm["view"], warm["gates"], warm["order"], rec, self._rel(path), placed)
            out["pick"] = picked
        out["plan"] = warm["signature"]
        self.counts["estimates"] += 1
        if warm["listed"] is None and warm["order"] is not None:
            return dict(out, cached=False, key=figure)      # its pick had no list (a Generate writing it): never kept (a7)
        self.answers[answer_key] = out
        while len(self.answers) > KEEP:
            self.answers.popitem(last=False)
        return dict(out, cached=False, key=figure)

    def _figure_key(self, request, warm):
        """CLOSED-2: what the window keeps this answer under (`arrival_figures`): the plan and the parts the view was
        built with, then the time and size of the files it is counted from, as they are before they are read. None: not
        New arrivals' own ask (a file placed at a place of its choosing), or a file that can't be looked at."""
        from app import arrival_figures as figures
        fits, before = figures.fits_of(self.plan_stat, warm["parts"]), request.get("placed") or ()
        if fits is None or not all(isinstance(p, str) for p in before):
            return None
        try:
            return list(figures.file_keys(fits, map(figures.stamp, (*before, request["path"]))))[-1]
        except OSError:
            return None

    def study(self, request):
        """鵜 Ukai's ▶ *Study this now* (UKAI-SCORE §8): the journey page's data for one title, as if it were first in
        NOW — `journey_render.build` over this file's estimate (its new words, the same as the score's) with, for each
        word, the line its card would be cut from (the pick's: the i+1 line first) and its next lines here. Read from
        the answers kept (the score asked this file already: nothing is worked out again) and the page's own tables;
        **writes nothing** — the door's thread writes the page. `scope`: the head's `scope` (SHAPE 1.4) the request
        names ({"kind": "study", "site", "video", "title", "url", "in_library", "item"}). -> {"elements": the page's
        data elements as text (`journey_render.elements`), "words", "n_new_top", "known_pct", "known", "counted", "ks"}
        or {"reason": "no-plan"} (no Generate yet) / {"reason": "none"} (no new word)."""
        from app import cues, journey_render, settings_manager
        path = request["path"]
        est = self.estimate({"path": path, "placed": []})
        if est.get("reason") == "no-plan":
            return {"reason": "no-plan"}
        if not est.get("words"):
            return {"reason": "none"}
        warm = self.current()
        _key, (rec, picked) = self._read(path, warm)
        view = warm["view"]
        if str(path).lower().endswith(cues.SUBTITLES):
            lines = cues.read(path, self.language)
        else:                                       # a downloader's transcript: its sidecar's timed lines
            lines = cues._transcript(path, self.language)[0]
            if picked is None and lines and warm["order"]:
                try:
                    picked = arrivals_pick(view, lines, self._list_of(warm), self.send_grammar)
                except Exception as e:              # the page still shows the words, with their first lines
                    print(f"arrivals worker: no pick for {os.path.basename(path)}: {e}", file=sys.stderr)
        facts = study_facts(request.get("facts"))
        title = request.get("title") or os.path.basename(path)
        listed = self._list_of(warm)
        rows = study_rows(est, rec, view, picked, lines, title,
                          facts.items[facts.order[0]]["rel_path"].replace("\\", "/") if facts else None,
                          said=getattr(listed, "said", None))
        priority = sorted(({"Word": r["Word"], "Reading": r["Reading"]} for r in rows),
                          key=lambda r: listed.get((r["Word"], r["Reading"]), len(listed)))
        try:
            settings = settings_manager.load_settings()
        except Exception:
            settings = {}
        if self._pitch is None:
            self._pitch = journey_render.Pitch(self.language)
        out = journey_render.build(self.language, rows, [{"File": title, "Path": rows[0]["Source Path"]}], priority,
                                   facts=facts, settings=settings, pitch=self._pitch)
        scope = dict(request.get("scope") or {}, kind="study", words=len(rows), new=est.get("n_new_top"),
                     pct=est.get("known_pct"), known=est.get("known"), counted=est.get("counted"), ks=est.get("ks"),
                     exact=bool(est.get("exact")),
                     times={f'{r["Word"]}\t{r["Reading"]}': r.pop("_times") for r in rows})
        out.head["scope"] = scope
        out.head["minor"] = journey_render.SHAPE_SCOPE
        return {"elements": "".join(journey_render.elements(out)), "words": len(rows),
                **{k: est.get(k) for k in ("n_new_top", "known_pct", "known", "counted", "ks")}}

    def answer(self, request):
        op = request.get("op")
        out = {"id": request.get("id"), "op": op}
        if op == "estimate":
            out["path"] = request.get("path")
            out.update(self.estimate(request))
        elif op == "study":
            out["path"] = request.get("path")
            out.update(self.study(request))
        elif op == "reload":
            warm = self.current(force=True)
            out["plan"] = warm["signature"] is not None
        elif op == "stats":
            out.update(self.counts, memory=_memory(), plan=self.warm is not None and self.warm["signature"] is not None)
        elif op not in ("quit", "warm"):
            out["error"] = f"unknown op {op!r}"
        return out


class _Listed(dict):
    """{(Word, Reading): its place on the list} (`Worker._listed`), and `said`: {(Word, Reading): ((sentence, its
    source), …)} — the list's own sentences of each word, as the journey shows them (`journey_render.sentences_of`)."""
    said = None


def arrivals_pick(view, lines, listed, send_grammar):
    from app import arrivals
    return arrivals.pick_cues(view, lines, listed, send_grammar)


STUDY_LINES = 3                 # the lines a word shows on ▶'s page: the pick's, then its next ones in the title


def study_facts(given):
    """▶'s one library item's facts (`modules.ukai.study._item_facts`' JSON) as `journey_render.StoreFacts` with that
    item alone, or None (a title outside the library, or facts unreadable): the page's episode is then the journey's
    own — its id, so its stone presses and its pre-studied mark shows (the lead's ruling, 12-17)."""
    from app import journey_render
    try:
        row = dict(given["item"])
        item = row["id"]
        if item is None or not row.get("rel_path"):
            return None
        work = given.get("work")
        pre, seen = given.get("pre"), given.get("seen")
        return journey_render.StoreFacts(
            {item: row}, {work["id"]: work} if work else {}, [item], {item: given["cards"]} if given.get("cards") else {},
            {item: tuple(pre)} if pre else {}, {}, "", None, None,
            {item: (frozenset(map(tuple, seen[0])), frozenset(map(tuple, seen[1])))} if pre and seen else
            ({} if pre and seen == [] else None))
    except (KeyError, TypeError, ValueError, IndexError):
        return None


def study_rows(est, rec, view, picked, lines, title, source=None, said=None):
    """▶'s rows, one per new word of the estimate (`est["words"]`, the score's), as the journey's list rows read:
    `Word`, `Reading`, `Orth`, its uses here, `Src 1…` = the title, `Context 1` = the line its card would be cut from
    (the pick's; a word the pick didn't offer — its line taken, too long — its first line met), `Context 2–3` its next
    lines here; `_times`: each line's start, seconds (the page's ▶ watch-it-there: the head's `scope.times`,
    "<Word>\t<Reading>" -> [s, …] in the `Context n` order). Lines are the title's cues
    (`lines`), found by the word's spellings in this file (the record's `spc`) or its listed form. `source`: the
    library item's path from the data folder (its episode's key on the page), else the title.

    FRICTION-UKAI (Sonic 12-19: "the other sentences that we've already gotton from the generate … extremely fast"):
    `said` — the last Generate's sentences of each word, as its list keeps them (`_Listed.said`, read with the list,
    already spoiler-filtered by the run) — come after the line its card would be cut from, each with its own source
    and no time here (not from this video); then this title's next lines. The page shows the journey's count of them
    (`sentences_of`). One dict look per word: nothing read here."""
    name = title
    where = source or title
    spc = rec.get("spc") or {}
    index = getattr(view, "index", {}) or {}
    offered = {(w.get("word"), w.get("reading")): w for w in (picked or {}).get("words") or ()}
    texts = [(c.text, c.start / 1000.0) for c in lines] if lines else []
    rows = []
    for (word, reading), uses in zip(est["words"], est.get("uses") or [None] * len(est["words"])):
        k = index.get((word, reading))
        spellings = {word}
        for table in spc.get(k) or () if k is not None else ():
            spellings.update(s for s in table if s)
        found = [(t, at) for t, at in texts if any(s in t for s in spellings)]
        first = offered.get((word, reading))
        chosen = []                             # (text, its start here or None, its source)
        if first and first.get("line_text"):
            chosen.append((first["line_text"], float(first.get("line_start") or 0), where))
        elif found:
            chosen.append((found[0][0], found[0][1], where))
        for t, rel in (said or {}).get((word, reading)) or ():
            if all(t != c[0] for c in chosen):
                chosen.append((t, None, rel))
        own = 0
        for t, at in found:
            if own >= STUDY_LINES - 1:
                break
            if all(t != c[0] for c in chosen):
                chosen.append((t, at, where))
                own += 1
        row = {"Source File": name, "Source Path": where, "Word": word, "Reading": reading,
               "Orth": (first or {}).get("orth") or word, "Occurrences (File)": uses or 0,
               "Occurrences": uses or 0, "_times": [None if at is None else round(at, 1) for _t, at, _r in chosen]}
        for n, (t, _at, rel) in enumerate(chosen, 1):
            row[f"Context {n}"] = t
            row[f"Src {n}"] = name if rel == where else rel
        rows.append(row)
    return rows


def stay_after(request, idle_seconds):
    """HIER-P1: how long the worker waits for its next request after `request` — its own idle minutes, or the
    request's `"idle"` when longer (the client keeps it warm while 鵜 Ukai is in use); a bad value is never trusted."""
    asked = request.get("idle")
    if isinstance(asked, bool) or not isinstance(asked, (int, float)) or not asked == asked:
        return idle_seconds                         # (a bool, a string, NaN: its own minutes)
    return max(idle_seconds, float(min(asked, WARM_CAP_S)))    # (capped before float: a huge int never overflows)


def main(argv=None, before_exit=None):
    """The worker: its loop, then the process ends — exit 0 when its input closed, on "quit", or idle. Ended with
    `os._exit`: the thread reading stdin is blocked in a read nothing can interrupt, and an interpreter shutting down
    around it aborts (the store is closed and every answer flushed by then: nothing is left to tidy). `before_exit(code)`
    is called first (app_entry's end line in the app's log, which `os._exit` would skip)."""
    code = 1
    try:
        code = _loop(argv)
    except BaseException:
        import traceback
        traceback.print_exc()                       # to stderr (the client's log), then exit 1
    finally:
        try:
            if before_exit is not None:
                before_exit(code)
            sys.stderr.flush()
        except Exception:
            pass
        os._exit(code)


def _loop(argv):
    """-> the exit code (0: its input closed, "quit", or idle)."""
    parser = argparse.ArgumentParser(prog="arrivals-worker", add_help=False)
    parser.add_argument("--language", required=True, choices=("ja", "zh"))
    parser.add_argument("--idle-seconds", type=float, default=IDLE_SECONDS)
    ours, rest = parser.parse_known_args(sys.argv[1:] if argv is None else argv)
    stream = sys.stdout                             # held: the stream app_entry made, closed if it were let go
    out = stream.buffer
    sys.stdout = sys.stderr                         # anything the analyzer prints stays off the answer stream
    lines = queue.Queue()

    def pump():
        try:
            for raw in sys.stdin.buffer:
                lines.put(raw)
        except (OSError, ValueError):
            pass
        lines.put(None)                             # the input closed: the parent is gone
    threading.Thread(target=pump, name="arrivals-stdin", daemon=True).start()

    def send(answer):
        out.write((json.dumps(answer, ensure_ascii=False) + "\n").encode("utf-8"))
        out.flush()

    worker = Worker(ours.language, rest)
    try:
        worker.current()                            # warm before the first request (cold start)
    except Exception as e:
        print(f"arrivals worker: the view couldn't be built yet: {e}", file=sys.stderr)
    idle = ours.idle_seconds
    while True:
        try:
            raw = lines.get(timeout=idle)
        except queue.Empty:
            return 0                                # idle: memory back to the system
        if raw is None:
            return 0
        try:
            request = json.loads(raw.decode("utf-8"))
            if not isinstance(request, dict):
                raise ValueError("a request is a JSON object")
        except (ValueError, UnicodeDecodeError) as e:
            send({"id": None, "error": f"bad request: {e}"})
            continue
        idle = stay_after(request, ours.idle_seconds)
        try:
            answer = worker.answer(request)
        except Exception as e:                      # one arrival it can't read never ends the worker
            answer = {"id": request.get("id"), "op": request.get("op"), "error": f"{e.__class__.__name__}: {e}"}
        try:
            send(answer)
        except (OSError, ValueError):
            return 0                                # nobody reads the answers any more
        if request.get("op") == "quit":
            return 0


if __name__ == "__main__":
    sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    sys.exit(main())
