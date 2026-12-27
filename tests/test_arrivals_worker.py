"""The warm arrivals worker, the estimate, and the pick made at *Study this now* (E2.2 RUNBOOK row 2.2.7: D10, D11, K9).

RP-2's libraries (`plan_file_cases`, ja + zh; one show's files in a folder of their own) are Generated; then an arrival
lands in the show's folder — T7's "recap", lines the library already holds, so no gate moves — with a subtitle in
hato's drop folder. The worker (`app_entry.py arrivals-worker --headless`, a real child process under the root) answers
each: the list words, *N new* at the top of NOW and after its show, and *% known* are what a full Generate of the
library with the file scheduled there writes (its plan line, its first places, its Baseline %); the record it returns
is one `Engine.add` takes, and the engine's *N new* is the worker's. The pick equals Connect's own pick
(`pick.pick` over `cues.read` / `cues.tokens`, the known words and the list read as the command line reads them). The
worker writes nothing under the root (every file hashed before and after; app_entry's own start line in the app's log
aside); a second ask works nothing out again; it ends when its input closes and when idle; a language with no plan
answers "no-plan". The client (`app/services/arrivals.py`) starts it on first use as a registry job, answers on its
reader thread, starts it again after an idle end, sends a request the ending worker never answered once more, and
answers what a crashed worker held with an error.
"""
import csv
import hashlib
import json
import os
import queue
import re
import shutil
import subprocess
import sys
import threading
import time

import pytest

from app import analyzer, plan_engine
from tests import plan_file_cases as cases
from tests.test_arrivals_parity import RECAP, _lines, _schedule, _write
from tests.test_plan_file import read_run

RES = os.path.join(cases.REPO, "tests", "Test Resources")
# One show per library, moved into a folder of its own: (its folder, its files — the first of NOW, in order).
SHOWS = {"rp2-ja": ("HighPriority/Gotoubun", ("gotoubun_ep01.srt", "gotoubun_ep02.srt", "gotoubun_ep03.srt")),
         "rp2-zh": ("HighPriority/Daily", ("zh_high_1.txt", "zh_high_2.txt"))}
# Two more arrivals in the show's folder, made of lines from 6+ Months (words the show hasn't met yet), the second
# overlapping the first: asked alone, and with the first placed before it (`placed`).
LATE = {"rp2-ja": (("eighty_six_ch2.txt", "runaway_transcript.txt"), 0, 12, 6, 18),
        "rp2-zh": (("patterns_zh_sample.txt", "mixed_script_transcript.txt"), 0, 10, 5, 15)}
SUBTITLE = {"rp2-ja": ("ja", "library_episode.ass"), "rp2-zh": ("zh", "night_market.srt")}
LOG = "local/logs/app_debug_log.txt"        # app_entry.py's start line, written by every verb


def _args(case):
    """The worker's analyzer arguments: the test Generate's own (a worker left to read them from the settings takes
    the dashboard's — `run_args`, its context lengths too — and would rightly find the plan's arguments not its own)."""
    return cases.ALL_CASES[case][3] or ["--static"]


def _language(case):
    return cases.ALL_CASES[case][0]


def _build(root, case):
    """The case's library with its show's files in the show's folder (the manifest following)."""
    cases.build(root, case)
    language = _language(case)
    folder, names = SHOWS[case]
    data = os.path.join(root, "data", language)
    os.makedirs(os.path.join(data, *folder.split("/")), exist_ok=True)
    for name in names:
        os.replace(os.path.join(data, "HighPriority", name), os.path.join(data, *folder.split("/"), name))
    path = os.path.join(root, "User Files", language, "master_manifest.json")
    with open(path, encoding="utf-8") as f:
        manifest = json.load(f)
    for phase in manifest["schedule"].values():
        for entry in phase:
            if entry["physical_path"].split("/")[-1] in names:
                entry["physical_path"] = f"{folder}/{entry['physical_path'].split('/')[-1]}"
    with open(path, "w", encoding="utf-8") as f:
        json.dump(manifest, f, ensure_ascii=False, indent=2)


def _text(case, sources, start, end):
    return "\n".join(_lines(case, sources)[start:end]) + "\n"


def _hashes(root):
    """Every file's sha256 and every folder under `root` (app_entry's log and its folders aside, and the folders of its
    running mark: the mark itself goes with the process, Fresh library P13)."""
    out = {}
    for folder, _dirs, files in os.walk(root):
        here = os.path.relpath(folder, root).replace("\\", "/")
        if here not in ("local", "local/logs", "local/locks", "local/locks/running"):
            out[here + "/"] = "folder"
        for name in files:
            path = os.path.join(folder, name)
            rel = os.path.relpath(path, root).replace("\\", "/")
            if rel != LOG:
                with open(path, "rb") as f:
                    out[rel] = hashlib.sha256(f.read()).hexdigest()
    return out


class _Worker:
    """The worker as a child process under `root`, asked one request at a time."""

    def __init__(self, root, language, args=()):
        cmd = [sys.executable, os.path.join(cases.REPO, "app_entry.py"), "arrivals-worker", "--headless",
               "--language", language] + list(args)
        self.started = time.perf_counter()
        self.p = subprocess.Popen(cmd, cwd=cases.REPO, env=cases.child_env(root), stdin=subprocess.PIPE,
                                  stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        self.lines, self.err = queue.Queue(), []
        threading.Thread(target=lambda: [self.lines.put(line) for line in self.p.stdout], daemon=True).start()
        threading.Thread(target=lambda: [self.err.append(line) for line in self.p.stderr], daemon=True).start()

    def ask(self, request, timeout=180):
        self.p.stdin.write((json.dumps(request, ensure_ascii=False) + "\n").encode("utf-8"))
        self.p.stdin.flush()
        deadline = time.monotonic() + timeout
        while True:
            try:
                answer = json.loads(self.lines.get(timeout=0.5).decode("utf-8"))
                break
            except queue.Empty:
                if self.p.poll() is not None or time.monotonic() > deadline:
                    raise AssertionError("no answer:\n" + b"".join(self.err).decode("utf-8", "replace")[-4000:]) \
                        from None
        assert "error" not in answer, (answer, b"".join(self.err).decode("utf-8", "replace")[-4000:])
        return answer

    def close(self, timeout=60):
        self.p.stdin.close()
        return self.p.wait(timeout)


def _path(root, language, rel):
    return os.path.join(root, "data", language, *rel.split("/"))


@pytest.fixture(scope="module")
def library(tmp_path_factory):
    """Each library Generated, then its arrivals written (the recap and a second one in the show's folder, a subtitle in
    hato's drop folder) and one worker session asked about them — the root hashed before and after."""
    out = {}
    for case in SHOWS:
        language = _language(case)
        root = str(tmp_path_factory.mktemp(f"{case}-worker"))
        _build(root, case)
        cases.generate(root, case)
        folder = SHOWS[case][0]
        rels = {"recap": f"{folder}/recap.txt", "late": f"{folder}/late.txt", "late2": f"{folder}/late2.txt",
                "subtitle": f"HighPriority/Hato/{SUBTITLE[case][1]}"}
        _write(root, language, rels["recap"], _text(case, *RECAP[case]))
        sources, a, b, c, d = LATE[case]
        _write(root, language, rels["late"], _text(case, sources, a, b))
        _write(root, language, rels["late2"], _text(case, sources, c, d))
        with open(os.path.join(RES, *SUBTITLE[case]), encoding="utf-8") as f:
            _write(root, language, rels["subtitle"], f.read())
        before = _hashes(root)
        worker = _Worker(root, language, _args(case))
        paths = {name: _path(root, language, rel) for name, rel in rels.items()}
        answers = {"recap": worker.ask({"id": 1, "op": "estimate", "path": paths["recap"]})}
        answers["stats1"] = worker.ask({"id": 2, "op": "stats"})
        answers["again"] = worker.ask({"id": 3, "op": "estimate", "path": paths["recap"]})
        answers["stats2"] = worker.ask({"id": 4, "op": "stats"})
        answers["subtitle"] = worker.ask({"id": 5, "op": "estimate", "path": paths["subtitle"]})
        answers["late"] = worker.ask({"id": 6, "op": "estimate", "path": paths["late"]})
        answers["late2"] = worker.ask({"id": 7, "op": "estimate", "path": paths["late2"]})
        answers["late2_placed"] = worker.ask({"id": 8, "op": "estimate", "path": paths["late2"],
                                              "placed": [paths["late"]]})
        # A file the plan already holds, named as placed (a Generate re-baselined since the window placed it).
        answers["late2_placed_held"] = worker.ask({"id": 10, "op": "estimate", "path": paths["late2"],
                                                   "placed": [_path(root, language, f"{folder}/{SHOWS[case][1][0]}")]})
        answers["quit"] = worker.ask({"id": 9, "op": "quit"})
        assert worker.p.wait(60) == 0
        out[case] = {"root": root, "rels": rels, "paths": paths, "answers": answers, "before": before,
                     "after": _hashes(root)}
    return out


@pytest.fixture(scope="module")
def placed(library, tmp_path_factory):
    """Each library Generated with the recap scheduled at the top of NOW, and after its show's last file."""
    out = {}
    for case in SHOWS:
        language = _language(case)
        rel = library[case]["rels"]["recap"]
        for name, at in (("top", 0), ("after", len(SHOWS[case][1]))):
            root = str(tmp_path_factory.mktemp(f"{case}-{name}"))
            _build(root, case)
            _write(root, language, rel, _text(case, *RECAP[case]))
            _schedule(root, language, rel, "now", at)
            cases.generate(root, case)
            out[(case, name)] = read_run(root)
    return out


def _line(run, rel):
    plan = run["plan"]
    f = next(f for f, entry in enumerate(plan["files"]) if entry[0] == rel)
    return f, plan["per_file"][f]


def _new_at(run, rel):
    """How many of the plan's keys a Generate first meets in the file `rel` (its first places: library_frequency)."""
    f, _line_ = _line(run, rel)
    seq = f + 1
    return sum(1 for word, reading, *_rest in run["plan"]["keys"]
               if run["library_frequency"][f"{word}|{reading}"][4] == seq)


@pytest.mark.parametrize("case", list(SHOWS))
def test_the_estimate_is_the_next_generates_numbers(library, placed, case):
    """List words, N new at the top of NOW and after its show, % known: each what a full Generate with the recap
    scheduled there writes; no gate moves (exact)."""
    rel = library[case]["rels"]["recap"]
    answer = library[case]["answers"]["recap"]
    assert (answer["exact"], answer["moved"], answer["cached"]) == (True, [], False)
    top, after = placed[(case, "top")], placed[(case, "after")]
    _f, line = _line(top, rel)
    keys = top["plan"]["keys"]
    rows = top["plan"]["rows"]
    want = [[keys[k][0], keys[k][1]] for k in list(line["main"][0::2]) + list(line["ph"][0::2]) if rows[k] is not None]
    assert answer["words"] == want and want
    assert answer["n_new_top"] == _new_at(top, rel) > 0
    folder, names = SHOWS[case]
    assert answer["after"] == f"{folder}/{names[-1]}"
    assert answer["n_new_after_show"] == _new_at(after, rel)
    assert answer["n_new_after_show"] < answer["n_new_top"], "the show's own files met its words first"
    # % known: the plan line's progressive sums, and the Baseline % the Generate's progressive list shows for it.
    assert [answer["counted"], answer["known"]] == line["prog"][:2]
    shown = {row["Baseline %"] for row in top["progressive"] if row["Source File"] == "recap.txt"}
    assert len(shown) == 1 and float(shown.pop()) == answer["known_pct"]
    # The record's uses, word by word (each plan numbers its own keys).
    base = plan_engine.load(os.path.join(library[case]["root"], "results", analyzer.PLAN_FILE)).keys
    main = answer["record"]["main"]
    assert [(base[k][:2], n) for k, n in zip(main[0::2], main[1::2])] ==         [(keys[k][:2], n) for k, n in zip(line["main"][0::2], line["main"][1::2])]


@pytest.mark.parametrize("case", list(SHOWS))
def test_the_record_is_one_the_engine_adds_and_its_n_new_is_the_engines(library, case):
    """The answer's record goes into `Engine.add` as it is (JSON): at the top of NOW and after the show's last file the
    engine's *N new* is the worker's (the recap, and lines from 6+ Months the show hasn't met) — and with another
    arrival of the show placed first (`placed`: after the show), the next follows that one and counts only what it
    didn't bring."""
    root, rels, answers = library[case]["root"], library[case]["rels"], library[case]["answers"]
    plan = plan_engine.load(os.path.join(root, "results", analyzer.PLAN_FILE))
    for name in ("recap", "late", "late2"):
        answer = answers[name]
        for place, want in ((dict(), answer["n_new_top"]), (dict(after_id=answer["after"]), answer["n_new_after_show"])):
            eng = plan_engine.Engine(plan)
            eng.add(rels[name], answer["record"], "now", **place)
            assert eng.result().n_new[rels[name]] == want, (name, place)
    late, alone, then = answers["late"], answers["late2"], answers["late2_placed"]
    assert late["after"] == alone["after"] == f"{SHOWS[case][0]}/{SHOWS[case][1][-1]}" and then["after"] == rels["late"]
    assert alone["n_new_after_show"] > 0
    eng = plan_engine.Engine(plan)
    eng.add(rels["late"], late["record"], "now", after_id=late["after"])
    eng.add(rels["late2"], alone["record"], "now", after_id=rels["late"])
    assert eng.result().n_new[rels["late2"]] == then["n_new_after_show"] < alone["n_new_after_show"]
    assert then["n_new_top"] == alone["n_new_top"] and then["cached"] is False


# Connect's pick, its inputs read as the command line reads them: the known words read afresh, the ignore lists, the
# list from the last Generate's priority CSV, the library's name tables (`app/cli/verbs.py`'s pick).
_PICK_CHILD = r"""
import csv, json, os, sys
from app import analyzer, cues, names, token_index
from app.connect import pick
from app.path_utils import get_user_files_path
language, path = sys.argv[1], sys.argv[2]
analyzer.SANITIZE_JA = language == "ja"
if language == "ja":
    names.use_library_tables(token_index.read_names_tables("ja"), pin=True)
tokenizer = analyzer.JapaneseTokenizer() if language == "ja" else analyzer.ChineseTokenizer()
folder = get_user_files_path(language)
tuples, lemmas = analyzer.load_known_words(os.path.join(folder, "KnownWord.json"), tokenizer)
ignore = analyzer.load_ignore_set(folder, "asis", language)
is_known = lambda key: key in tuples or key[0] in lemmas or key[0] in ignore
listed = {}
with open(os.path.join(analyzer.RESULTS_DIR, "priority_learning_list.csv"), encoding="utf-8-sig", newline="") as f:
    for row in csv.DictReader(f):
        listed.setdefault((row["Word"], row["Reading"]), len(listed))
phrase_set = None
if language == "ja":
    from app import phrases
    phrase_set = phrases.load()
read = cues.read(path, language)
out = pick.pick(read, cues.tokens(read, language, "asis", tokenizer), language, is_known, mode="list", listed=listed,
                carded=None, readable=analyzer.LearningView(known=is_known).readable if language == "ja" else None,
                phrase_set=phrase_set)
print("OUT " + json.dumps(out, ensure_ascii=False))
"""


# The worker itself, in a process of its own, each pick it makes written down.
_PICKS_CHILD = r"""
import json, os, sys
from app import arrivals_worker
from app.connect import pick
language, args, paths = sys.argv[1], json.loads(sys.argv[2]), json.loads(sys.argv[3])
made, real = [], pick.pick
def told(*a, **k):
    made.append(real(*a, **k))
    return made[-1]
pick.pick = told
worker = arrivals_worker.Worker(language, args)
worker.current()
made.clear()                                    # (the warm-up's one line)
answers = [worker.answer({"id": i, "op": "estimate", "path": path, "placed": paths[:i]}) for i, path in enumerate(paths)]
by_estimates = len(made)
made.clear()
text = worker.answer({"id": 90, "op": "study", "path": paths[0], "title": "t"})
by_text = len(made)
made.clear()
study = worker.answer({"id": 91, "op": "study", "path": paths[-1], "title": "t"})
def fails(*a, **k):
    raise ValueError("no pick")
pick.pick = fails
without = worker.answer({"id": 92, "op": "study", "path": paths[-1], "title": "t"})
print("OUT " + json.dumps({"estimates": by_estimates, "text": by_text, "picks": made, "new": len(answers[-1]["words"]),
                           "errors": [a["error"] for a in answers + [text, study, without] if "error" in a],
                           "elements": study["elements"], "words": study["words"],
                           "without": without["words"]}, ensure_ascii=False))
"""


def _child(source, root, *args):
    p = subprocess.run([sys.executable, "-c", source, *args], cwd=cases.REPO, env=cases.child_env(root),
                       capture_output=True, text=True, encoding="utf-8", errors="replace")
    assert p.returncode == 0, p.stderr[-4000:]
    return json.loads(next(line for line in p.stdout.splitlines() if line.startswith("OUT "))[4:])


@pytest.mark.parametrize("case", list(SHOWS))
def test_a_new_files_number_chooses_no_words_for_cards(library, case):
    """PICK-LATER: with every new file the worker also chose the words Connect would make cards of, a third to two
    thirds of a long show's time, though its number never reads them. Four new files: none is chosen; *Study this now*
    on the subtitle chooses once, on a text (no lines to cut a card from) never. When the choosing fails, its page still
    shows every word."""
    lib = library[case]
    paths = [lib["paths"][name] for name in ("recap", "late", "late2", "subtitle")]
    got = _child(_PICKS_CHILD, lib["root"], _language(case), json.dumps(_args(case)), json.dumps(paths))
    assert got["errors"] == [] and got["new"] > 0
    assert got["estimates"] == 0, "a new file's number chose words for cards"
    assert (got["text"], len(got["picks"])) == (0, 1)
    assert got["without"] == got["words"] == got["new"]


@pytest.mark.parametrize("case", list(SHOWS))
def test_the_pick_is_connects_pick_on_the_same_cues(library, case):
    """D11: the pick *Study this now* makes for a subtitle (its words and lines) = `pick.pick` over the same cues with
    the command line's inputs, and its lines are the ones the page shows first."""
    root, paths = library[case]["root"], library[case]["paths"]
    language = _language(case)
    want = _child(_PICK_CHILD, root, language, paths["subtitle"])
    got = _child(_PICKS_CHILD, root, language, json.dumps(_args(case)),
                 json.dumps([paths["recap"], paths["subtitle"]]))
    assert got["picks"][-1:] == [want]
    assert want["words"], "the subtitle holds list words to make cards from"
    times = json.loads(re.search(r'id="j-head">(.*?)</script>', got["elements"], re.S).group(1))["scope"]["times"]
    firsts = {f"{w['word']}\t{w['reading']}": round(w["line_start"], 1) for w in want["words"] if w.get("line_text")}
    shown = {key: at for key, at in firsts.items() if key in times}
    assert shown and {key: times[key][0] for key in shown} == shown


def _study(worker, path, rid):
    """*Study this now*'s answer, but the time the page was made."""
    answer = worker.ask({"id": rid, "op": "study", "path": path, "title": "t"})
    answer.pop("id")
    answer["elements"] = re.sub(r'"stamp": ?"\d+"', '"stamp":""', answer["elements"])
    return answer


@pytest.mark.parametrize("case", list(SHOWS))
def test_a_press_gets_the_words_of_now(library, case, tmp_path):
    """The number was counted, then the file was saved again, or a Generate landed, before the press: *Study this now*
    answers as a worker that never saw the older file or the older list."""
    language, root = _language(case), str(tmp_path / "root")
    shutil.copytree(library[case]["root"], root)
    rels = library[case]["rels"]
    path = _path(root, language, rels["subtitle"])

    def fresh():
        other = _Worker(root, language, _args(case))
        try:
            return _study(other, path, 1)
        finally:
            other.close()
    worker = _Worker(root, language, _args(case))
    try:
        worker.ask({"id": 1, "op": "estimate", "path": path})
        first = _study(worker, path, 2)
        assert first == fresh() and first["words"]
        with open(path, encoding="utf-8") as f:
            text = f.read()
        lines = text.splitlines(keepends=True)
        cut = len(lines) * 2 // 3
        _write(root, language, rels["subtitle"], "".join(lines[:cut]))
        saved = _study(worker, path, 3)
        assert saved == fresh() and saved["words"] < first["words"]
        _write(root, language, rels["subtitle"], text)
        word = worker.ask({"id": 4, "op": "estimate", "path": path})["words"][0][0]
        with open(os.path.join(root, "User Files", language, "IgnoreList.txt"), "a", encoding="utf-8") as f:
            f.write(f"\n{word}\n")
        _schedule(root, language, rels["recap"], "now", 0)
        cases.generate(root, case)
        landed = _study(worker, path, 5)
        assert landed == fresh()
        assert f'"{word}\\t' in first["elements"] and f'"{word}\\t' not in landed["elements"]
    finally:
        worker.close()


@pytest.mark.parametrize("case", list(SHOWS))
def test_the_worker_writes_nothing_and_a_second_ask_works_nothing_out_again(library, case):
    """Every file under the root is byte-identical after the session (the token store, results/, the known words,
    the kept text — app_entry's start line in the app's log aside); asked again, the answer is the one kept: no
    arrival read again, no estimate worked out again, no view built again."""
    lib = library[case]
    assert lib["after"] == lib["before"]
    first, again = lib["answers"]["recap"], lib["answers"]["again"]
    assert again["cached"] is True
    assert {k: v for k, v in again.items() if k not in ("id", "cached")} == \
        {k: v for k, v in first.items() if k not in ("id", "cached")}
    s1, s2 = lib["answers"]["stats1"], lib["answers"]["stats2"]
    assert (s1["views"], s1["reads"], s1["estimates"]) == (1, 1, 1)
    assert (s2["views"], s2["reads"], s2["estimates"]) == (1, 1, 1)
    assert s1["plan"] is True and s1["memory"] is None or s1["memory"]["private_mb"] > 0


def test_the_worker_reloads_its_view_when_the_plan_or_the_known_words_change(tmp_path):
    """The same plan written again keeps the view (and the answer kept); a Generate run beside the live worker (it
    holds no file open) gives a new plan, which the next answer is read against; edited known words build it again."""
    case, language = "rp2-ja", "ja"
    root = str(tmp_path / "root")
    _build(root, case)
    cases.generate(root, case)
    rel = f"{SHOWS[case][0]}/recap.txt"
    _write(root, language, rel, _text(case, *RECAP[case]))
    with open(os.path.join(RES, "ja", "library_episode.ass"), encoding="utf-8") as f:
        path = _write(root, language, "HighPriority/Hato/library_episode.ass", f.read())
    worker = _Worker(root, language)
    first = worker.ask({"id": 1, "op": "estimate", "path": path})
    plan_path = os.path.join(root, "results", analyzer.PLAN_FILE)
    os.utime(plan_path, (cases.MTIME, cases.MTIME))
    assert worker.ask({"id": 2, "op": "estimate", "path": path})["cached"] is True
    assert worker.ask({"id": 3, "op": "stats"})["views"] == 1
    _schedule(root, language, rel, "now", 0)
    cases.generate(root, case)
    second = worker.ask({"id": 4, "op": "estimate", "path": path})
    signature = plan_engine.load(plan_path).header["run_signature"]
    assert second["cached"] is False and second["record"]["plan"] == signature != first["record"]["plan"]
    assert worker.ask({"id": 5, "op": "stats"})["views"] == 2
    known = os.path.join(root, "User Files", language, "KnownWord.json")
    os.utime(known, (cases.MTIME + 60, cases.MTIME + 60))
    assert worker.ask({"id": 6, "op": "estimate", "path": path})["cached"] is False
    assert worker.ask({"id": 7, "op": "stats"})["views"] == 3
    assert worker.close() == 0


def test_a_language_with_no_plan_answers_no_plan(library):
    """results/ hold the Japanese plan: a Chinese worker has none — its estimate says so, with the numbers it can
    give without one (% known), and writes nothing."""
    root = library["rp2-ja"]["root"]
    path = _write(root, "zh", "HighPriority/Hato/night_market.srt",
                  open(os.path.join(RES, "zh", "night_market.srt"), encoding="utf-8").read())
    before = _hashes(root)
    worker = _Worker(root, "zh")
    answer = worker.ask({"id": 1, "op": "estimate", "path": path})
    assert worker.close() == 0
    assert (answer["exact"], answer["reason"], answer["words"]) == (False, "no-plan", [])
    assert answer["counted"] > 0 and answer["known_pct"] is not None
    assert _hashes(root) == before


def test_the_worker_ends_when_its_input_closes(library):
    """Its parent died (stdin closed): it ends, exit 0, with or without a request answered — and says so in the app's
    log, though it ends by `os._exit` (a7: each command's end line, with how long it ran)."""
    root = library["rp2-ja"]["root"]
    ended = _ended_lines(root)
    worker = _Worker(root, "ja")
    worker.ask({"id": 1, "op": "stats"})
    assert worker.close(timeout=60) == 0
    silent = _Worker(root, "ja")
    assert silent.close(timeout=60) == 0
    assert _ended_lines(root) == ended + 2


def _ended_lines(root):
    try:
        with open(os.path.join(root, LOG), encoding="utf-8") as f:
            return sum(1 for line in f if "] Ended arrivals-worker after " in line and line.rstrip().endswith("(exit 0)"))
    except OSError:
        return 0


def test_the_worker_ends_when_idle(library):
    """No request for its idle time (`--idle-seconds`, `IDLE_SECONDS` = 2 minutes by default): it ends by itself."""
    from app import arrivals_worker
    assert arrivals_worker.IDLE_SECONDS == 120
    root = library["rp2-ja"]["root"]
    worker = _Worker(root, "ja", ["--idle-seconds", "1"])
    worker.ask({"id": 1, "op": "stats"})
    asked = time.perf_counter()
    assert worker.p.wait(timeout=30) == 0
    assert time.perf_counter() - asked >= 0.9


# --- the client (app/services/arrivals.py) ------------------------------------------------------------------------- #

def _client_env(monkeypatch, root):
    for name, value in cases.child_env(root).items():
        monkeypatch.setenv(name, value)


def test_the_client_starts_the_worker_on_first_use_and_again_after_it_idles(library, monkeypatch):
    """A registry job (`arrivals-ja`, automatic, cancelled on quit) started by the first request — never on the caller's
    thread: the answer comes on the reader thread; idle, the worker and its job end; the next request starts it again;
    `stop` ends it."""
    from app.services import jobs
    from app.services.arrivals import ArrivalsWorker
    lib = library["rp2-ja"]
    _client_env(monkeypatch, lib["root"])
    registry = jobs.JobRegistry()
    client = ArrivalsWorker(registry, "ja", args=["--idle-seconds", "3"] + _args("rp2-ja"))
    got, threads = queue.Queue(), []

    def on(answer):
        threads.append(threading.current_thread().name)
        got.put(answer)
    assert registry.live() == ()
    client.estimate(lib["paths"]["recap"], callback=on)
    first = registry.live("arrivals-ja")
    assert len(first) == 1 and first[0].automatic and first[0].on_quit == "cancel"
    answer = got.get(timeout=300)
    want = lib["answers"]["recap"]
    assert {k: v for k, v in answer.items() if k not in ("id", "cached")} == \
        {k: v for k, v in want.items() if k not in ("id", "cached")}
    assert threads == ["arrivals-reader"]
    deadline = time.monotonic() + 60
    while registry.live("arrivals-ja") and time.monotonic() < deadline:
        time.sleep(0.1)
    assert registry.live("arrivals-ja") == () and not client.running        # idle: ended by itself
    client.stats(callback=on)
    again = got.get(timeout=300)
    assert again["op"] == "stats" and again["views"] == 1                 # a new worker
    second = registry.live("arrivals-ja")
    assert len(second) == 1 and second[0].id != first[0].id
    client.stop()
    registry.quit(timeout=30)
    assert registry.live("arrivals-ja") == () and not client.running
    late = []
    client.stats(callback=late.append)
    assert late and "error" in late[0]                                    # stopped: no request starts it again


# A stand-in worker: the first run takes a request and ends without answering (an idle end in between); the second
# answers; with "crash" it ends with exit code 3 instead.
_FAKE = r"""
import json, os, sys
marker, mode = sys.argv[1], sys.argv[2]
line = sys.stdin.buffer.readline()
if mode == "crash":
    sys.exit(3)
if not os.path.exists(marker):
    open(marker, "w").close()
    sys.exit(0)
request = json.loads(line)
sys.stdout.buffer.write((json.dumps({"id": request["id"], "op": request["op"], "run": 2}) + "\n").encode())
sys.stdout.buffer.flush()
"""


@pytest.mark.parametrize("case", list(SHOWS))
def test_a_press_while_an_estimate_waits_its_turn_is_sent_at_once_not_at_the_next_look(library, case, monkeypatch):
    """UKAI-FAST (measured: a press beside Connect's mining waited ~1 s): an automatic estimate waiting its turn naps
    between the scheduler's looks (`gentle.STEP_LOOK_S`); a press asked meanwhile wakes it — sent and answered at
    once, while the automatic one still waits. The real worker on a gentle PC with Connect's job live."""
    from app.services import gentle, jobs
    from app.services.arrivals import ArrivalsWorker
    lib = library[case]
    _client_env(monkeypatch, lib["root"])
    monkeypatch.setattr(gentle, "STEP_LOOK_S", 60.0)    # (a look far apart: whatever waits for it shows)
    monkeypatch.setattr(gentle, "SETTLE_S", 0.0)
    registry = jobs.JobRegistry()
    g = gentle.Gentle(registry, machine=lambda: (True, "8 logical CPUs"), load=type("Q", (), {"sample": lambda s: 0.0})(),
                      log=lambda line: None).attach(watch=False)
    g.ready()
    client = ArrivalsWorker(registry, _language(case), args=_args(case))
    got = queue.Queue()
    try:
        client.estimate(lib["paths"]["recap"], callback=got.put, pressed=True)      # the worker warm
        assert "error" not in got.get(timeout=300)
        mine = registry.record(jobs.CONNECT_KIND, "Connect: making cards")
        held = queue.Queue()
        client.estimate(lib["paths"]["late"], callback=held.put)                    # automatic: waits its turn
        time.sleep(0.5)
        assert held.empty()
        began = time.monotonic()
        client.estimate(lib["paths"]["late2"], callback=got.put, pressed=True)
        answer = got.get(timeout=60)
        took = time.monotonic() - began
        assert "error" not in answer and answer["path"] == lib["paths"]["late2"]
        assert took < 1.0, f"the press waited {took:.2f} s for the scheduler's next look"
        assert mine.state == jobs.RUNNING
        # (the held one went with it: the kind's way is open while a press waits — Haya-LD's rule, as before the wake)
        assert "error" not in held.get(timeout=30)
        # one asked after it waits its turn and naps between looks (a nap left awake by the press spins a core) …
        looks, real_hold = [], gentle.hold
        monkeypatch.setattr(gentle, "hold", lambda kind: looks.append(kind) or real_hold(kind))
        held_after = queue.Queue()
        client.estimate(lib["paths"]["late"], callback=held_after.put)
        time.sleep(1.5)
        assert held_after.empty() and 1 <= len(looks) <= 2, f"the held estimate looked {len(looks)} times in 1.5 s"
        # … and its nap ends with its worker (stopped mid-nap: answered then, not at the next look a minute on;
        # no closer clock: a worker slow to end is killed 2 s after the stop, and a busy computer adds its own)
        client.stop()
        try:
            last = held_after.get(timeout=30)
        except queue.Empty:
            pytest.fail("the held estimate's nap outlived its worker")
        assert "error" in last
        mine.finish(ok=True)
    finally:
        g.close()
        client.stop()
        registry.quit(timeout=30)


@pytest.mark.parametrize("mode", ["idle", "crash"])
def test_a_request_the_ending_worker_never_answered(tmp_path, mode):
    """Taken by a worker that ended as it idled: sent once more to a new one, which answers. Held by one that crashed:
    answered with an error, the job failed."""
    from app.services import jobs
    from app.services.arrivals import ArrivalsWorker
    registry = jobs.JobRegistry()
    marker = str(tmp_path / "ran-once")
    client = ArrivalsWorker(registry, "ja", command=[sys.executable, "-c", _FAKE, marker, mode])
    got = queue.Queue()
    client.stats(callback=got.put)
    answer = got.get(timeout=60)
    if mode == "idle":
        assert answer == {"id": 1, "op": "stats", "run": 2}
    else:
        assert answer["id"] == 1 and "exit code 3" in answer["error"]
        assert [job.state for job in registry.snapshot()] == [jobs.FAILED]
    client.stop()


# --- the worker review's fixes (E2.2 row 2.2.8): a client that never spins, waits forever or leaves a worker -------- #

_DEAF = r"""
import sys, time
sys.stdin.buffer.readline()
time.sleep(120)                 # takes a request, answers nothing, ignores its input closing
"""
_MUTE = r"""
import sys
for _line in sys.stdin.buffer:  # reads every request, answers none, ends when its input closes
    pass
"""


def _until(predicate, timeout):
    deadline = time.monotonic() + timeout
    while not predicate() and time.monotonic() < deadline:
        time.sleep(0.05)
    return predicate()


def test_a_worker_that_cant_start_answers_each_request_and_never_starts_again_by_itself(tmp_path):
    """A worker whose program can't be started: the request waiting is answered with the reason, and the client tries
    no new start on its own (one job for one request — never a loop of starts); the next request tries once more."""
    from app.services import jobs
    from app.services.arrivals import ArrivalsWorker
    registry = jobs.JobRegistry()
    client = ArrivalsWorker(registry, "ja", command=[str(tmp_path / "no-such-program.exe")])
    got = queue.Queue()
    client.stats(callback=got.put)
    answer = got.get(timeout=30)
    assert answer["id"] == 1 and "couldn't start" in answer["error"]
    time.sleep(1.0)
    assert len(registry.snapshot()) == 1 and not client.running
    client.stats(callback=got.put)
    assert "couldn't start" in got.get(timeout=30)["error"]
    assert len(registry.snapshot()) == 2
    client.stop()


def test_a_failure_before_the_worker_starts_is_answered_and_leaves_the_client_usable(monkeypatch):
    """Anything that fails before the process starts (its command line, its environment) is answered like a failed
    start — the client is never left holding a job that will never finish."""
    from app.services import arrivals as client_module, jobs

    def broken(*args, **kwargs):
        raise RuntimeError("no app folder")
    monkeypatch.setattr(client_module, "command_line", broken)
    registry = jobs.JobRegistry()
    client = client_module.ArrivalsWorker(registry, "ja")
    got = queue.Queue()
    client.stats(callback=got.put)
    assert "no app folder" in got.get(timeout=30)["error"]
    client.stats(callback=got.put)
    assert "no app folder" in got.get(timeout=30)["error"], "the client still answers: not wedged on a lost job"
    client.stop()


def test_a_worker_that_stops_answering_is_ended_and_its_requests_answered(monkeypatch):
    """A worker alive but answering nothing (stuck) for STUCK seconds is ended: the request it held is answered with an
    error, so the window never waits on it for ever."""
    from app.services import arrivals as client_module, jobs
    monkeypatch.setattr(client_module, "STUCK", 1.0)
    registry = jobs.JobRegistry()
    client = client_module.ArrivalsWorker(registry, "ja", command=[sys.executable, "-c", _MUTE])
    got = queue.Queue()
    client.stats(callback=got.put)
    answer = got.get(timeout=30)
    assert answer["id"] == 1 and "stopped answering" in answer["error"]
    assert _until(lambda: not client.running, 10)
    client.stop()


# --- HIER-P1: the architecture review's blocker 2 — a press never lost, the gate told in order ---------------------- #

_MUTE_ONCE = r"""
import json, os, sys
marker = sys.argv[1]
first = not os.path.exists(marker)
open(marker, "a").close()
for line in sys.stdin.buffer:   # the first worker takes every request and answers none (stuck); the next answers each
    if not first:
        r = json.loads(line)
        sys.stdout.buffer.write((json.dumps({"id": r["id"], "op": r["op"], "run": 2}) + "\n").encode())
        sys.stdout.buffer.flush()
"""

_CRASH_ONCE = r"""
import json, os, sys
marker = sys.argv[1]
line = sys.stdin.buffer.readline()
if not os.path.exists(marker):
    open(marker, "w").close()
    sys.exit(3)                 # the first worker crashes on its first request; the next answers
r = json.loads(line)
sys.stdout.buffer.write((json.dumps({"id": r["id"], "op": r["op"], "run": 2}) + "\n").encode())
sys.stdout.buffer.flush()
"""


def test_a_press_taken_from_the_queue_as_the_worker_is_found_stuck_is_sent_to_the_next_worker(tmp_path, monkeypatch):
    """A request taken from the queue in the very look that found the worker stuck was in neither the queue nor the
    sent set: the worker ended, what it was sent answered, and that one — a press — waited for ever, its press kept
    on (every automatic estimate after it put back and taken again at once). It goes back in the queue: the next
    worker answers it and the press ends."""
    from app.services import arrivals as client_module, jobs
    monkeypatch.setattr(client_module, "STUCK", 120.0)
    registry = jobs.JobRegistry()
    client = client_module.ArrivalsWorker(registry, "ja",
                                          command=[sys.executable, "-c", _MUTE_ONCE, str(tmp_path / "first")])
    looks, take = [], client._take

    def turning(timeout):                # the second request taken: the first is found past STUCK as it is taken
        rid = take(timeout)
        if rid is not None:
            looks.append(rid)
        if rid == 2 and looks.count(2) == 1:
            attempt = client._attempt
            client_module.STUCK = 0.0    # (the watch's next look ends the worker, before this one is sent)
            assert _until(attempt.done.is_set, 10)
            client_module.STUCK = 120.0
        return rid
    client._take = turning
    first, pressed = queue.Queue(), queue.Queue()
    client.stats(callback=first.put)
    try:
        assert _until(lambda: client.running and 1 in looks, 30)
        # (the first worker is up: ended before it wrote its file, the next one would take itself for the first, mute)
        assert _until((tmp_path / "first").exists, 30), "the first worker never started"
        client._ask({"op": "stats"}, pressed.put, pressed=True)
        assert "stopped answering" in first.get(timeout=15)["error"]
        assert pressed.get(timeout=15) == {"id": 2, "op": "stats", "run": 2}     # the next worker answered it
        assert _until(lambda: not client._pressed, 5)
    finally:
        client.stop()


@pytest.mark.parametrize("always", [False, True])
def test_a_press_the_crashing_worker_held_is_asked_once_more_of_a_new_worker(tmp_path, always):
    """A press's request held by a worker that crashed is sent once more to a new one (answered, not an error for a
    worker's one-off crash); a second crash answers it with the error — once, never a loop of starts. (An automatic
    one still gets the error at once: `test_a_request_the_ending_worker_never_answered`.)"""
    from app.services import jobs
    from app.services.arrivals import ArrivalsWorker
    registry = jobs.JobRegistry()
    marker = str(tmp_path / "first")
    script, args = (_FAKE, [marker, "crash"]) if always else (_CRASH_ONCE, [marker])
    client = ArrivalsWorker(registry, "ja", command=[sys.executable, "-c", script, *args])
    got = queue.Queue()
    client._ask({"op": "stats"}, got.put, pressed=True)
    try:
        answer = got.get(timeout=60)
        if always:
            assert answer["id"] == 1 and "exit code 3" in answer["error"]
            assert [job.state for job in registry.snapshot()] == [jobs.FAILED, jobs.FAILED]
        else:
            assert answer == {"id": 1, "op": "stats", "run": 2}
        assert _until(lambda: not client._pressed, 5)
        time.sleep(0.5)
        assert len(registry.snapshot()) == 2 and got.empty()     # (no third worker, one answer)
    finally:
        client.stop()


def test_a_warm_asked_as_the_live_worker_ends_starts_no_worker():
    """`keep_warm` saw a live worker, which ends before its `warm` is asked: the warm rides with no new worker (one is
    never started for a stay alone — the review's R3)."""
    from app.services import arrivals as client_module
    started = []

    class Registry:
        def submit(self, *args, **kwargs):
            started.append(args)
            raise AssertionError("a worker started for a warm")
    client = client_module.ArrivalsWorker(Registry(), "ja", command=[sys.executable, "-c", _MUTE])
    client._proc = object()              # (live as `keep_warm` looked; ended before the warm is asked: no job)
    assert client.keep_warm()
    assert started == []
    client._proc = None
    client.stop()


def test_a_last_answer_and_the_next_press_tell_the_gate_in_their_order(monkeypatch):
    """A press's last answer turns the gate's way through off, and a press asked at that moment turns it on — each
    told outside the client's lock, the off could land after the on (the gate kept the newest word), and the new
    press waited behind the rest for nothing. Each word is numbered as the state it tells (s4, M6: told outside every
    lock of the client): the newest word is on, whatever order they land in (the real gate keeps it: below)."""
    from app.services import arrivals as client_module, gentle, jobs
    told, inside, go = [], threading.Event(), threading.Event()

    def press(kind, on, owner=None, word=None):
        if not on and not inside.is_set():
            inside.set()
            go.wait(2)                   # (the last answer's off, between the client's lock and the gate)
        told.append((word, on))
    monkeypatch.setattr(gentle, "press", press)
    client = client_module.ArrivalsWorker(jobs.JobRegistry(), "ja", command=[sys.executable, "-c", _MUTE])
    ignore = lambda _answer: None        # noqa: E731
    client._ask({"op": "stats"}, ignore, pressed=True, start=False)
    off = threading.Thread(target=client._unpress, args=(1,))
    off.start()
    assert inside.wait(5)
    on = threading.Thread(target=client._ask, args=({"op": "stats"}, ignore), kwargs={"pressed": True, "start": False})
    on.start()
    time.sleep(0.3)                      # (the next press asked meanwhile)
    go.set()
    off.join(5)
    on.join(5)
    try:
        assert client._pressed == {2} and max(told)[1] is True, told
    finally:
        client.stop()


# --- HIER-P1 s4: the request contract C0.5–C0.8 (the v3 review's B4; SPEC § 1.7) ----------------------------------- #

_EOF_FIRST = r"""
import json, os, sys
starts, mode = sys.argv[1], sys.argv[2]
with open(starts, "a", encoding="utf-8") as f:
    f.write("start\n")
with open(starts, encoding="utf-8") as f:
    first = f.read().count("start") == 1
if mode == "always" or first:
    sys.exit(0)                 # ends before it reads anything: its input never taken
for line in sys.stdin.buffer:
    r = json.loads(line)
    sys.stdout.buffer.write((json.dumps({"id": r["id"], "op": r["op"], "run": 2}) + "\n").encode())
    sys.stdout.buffer.flush()
"""
_NO_PUMP = r"""
import time
time.sleep(60)                  # never reads its input: a long request fills the pipe and the write blocks
"""
_LONG_PATH = "吾輩は猫である。名前はまだ無い。" * 40000 + ".txt"      # (~2 MB as written: far past any pipe's buffer)


def _kill_left(client):
    """(A red run's leftover: the child a blocked write keeps alive is ended, so the test's end never hangs.)"""
    proc = getattr(client, "_proc", None)
    if proc is not None:
        try:
            proc.kill()
        except Exception:
            pass


def _starts(path):
    return path.read_text(encoding="utf-8").count("start") if path.exists() else 0


@pytest.mark.parametrize("mode", ["once", "always"])
def test_a_worker_that_ends_while_an_estimate_waits_its_turn_starts_again_only_with_that_turn(tmp_path, monkeypatch,
                                                                                              mode):
    """C0.5: a worker that ended while the writer held an estimate for its turn (a busy computer) had been sent
    nothing — no retry charged — and the estimate still waiting started another at once, which ended the same way:
    one start after another for as long as the turn stayed shut. No new worker starts until the turn comes; then one
    that answers answers it (once), and two in a row that end before answering answer it with the error (always) —
    three starts in all, never a fourth."""
    from app.services import arrivals as client_module, gentle, jobs
    turn_open = threading.Event()

    def turn(kind, stopped, nap):
        while not stopped() and not turn_open.is_set():
            nap(0.05)
    monkeypatch.setattr(gentle, "wait_turn", turn)
    registry = jobs.JobRegistry()
    starts = tmp_path / "starts.txt"
    client = client_module.ArrivalsWorker(registry, "ja", command=[sys.executable, "-c", _EOF_FIRST, str(starts), mode])
    got = queue.Queue()
    try:
        client.stats(callback=got.put)
        assert _until(lambda: _starts(starts) == 1 and not client.running, 30)
        time.sleep(1.5)
        assert _starts(starts) == 1, f"{_starts(starts)} workers started while the turn was shut"
        turn_open.set()
        answer = got.get(timeout=60)
        if mode == "once":
            assert answer == {"id": 1, "op": "stats", "run": 2}
        else:
            assert answer["id"] == 1 and "ended before answering" in answer["error"]
        time.sleep(1.0)
        assert _starts(starts) == (2 if mode == "once" else 3) and got.empty() and not client._pending
    finally:
        turn_open.set()
        client.stop()
        registry.quit(timeout=30)


def test_a_worker_that_ends_before_its_first_take_twice_answers_the_request_with_the_error(tmp_path):
    """C0.5, the order forced: each worker ends before the writer takes its first request (the reader sees its end,
    nothing sent, no retry charged). Two such attempts in a row answer the request with the error: two starts,
    never a third."""
    from app.services import jobs
    from app.services.arrivals import ArrivalsWorker
    registry = jobs.JobRegistry()
    starts = tmp_path / "starts.txt"
    client = ArrivalsWorker(registry, "ja", command=[sys.executable, "-c", _EOF_FIRST, str(starts), "always"])
    take, firsts = client._take, set()

    def after_its_end(timeout):          # each attempt's first take comes only once its worker has ended
        attempt = client._attempt
        if attempt is not None and attempt.number not in firsts:
            firsts.add(attempt.number)
            assert _until(attempt.done.is_set, 10)
        return take(timeout)
    client._take = after_its_end
    got = queue.Queue()
    try:
        client.stats(callback=got.put)
        answer = got.get(timeout=30)
        assert answer["id"] == 1 and "ended before answering" in answer["error"]
        time.sleep(1.0)
        assert _starts(starts) == 2 and len(registry.snapshot()) == 2 and got.empty()
    finally:
        client.stop()
        registry.quit(timeout=30)


_ENDS_AT_RELOAD = r"""
import json, sys
with open(sys.argv[1], "a", encoding="utf-8") as f:
    f.write("start\n")
for line in sys.stdin.buffer:   # answers each request but a reload, at which it ends (exit 0) without answering
    r = json.loads(line)
    if r["op"] == "reload":
        sys.exit(0)
    sys.stdout.buffer.write((json.dumps({"id": r["id"], "op": r["op"]}) + "\n").encode())
    sys.stdout.buffer.flush()
"""


def test_a_request_every_worker_ends_on_is_sent_once_more_though_the_worker_answered_others(tmp_path):
    """C0.5's other bound: a worker that answered other requests made progress, so the run of attempts that answered
    nothing never counts it — the request it ended on is still sent only once more, then answered with the error:
    two starts, never a third."""
    from app.services import jobs
    from app.services.arrivals import ArrivalsWorker
    registry = jobs.JobRegistry()
    starts = tmp_path / "starts.txt"
    client = ArrivalsWorker(registry, "ja", command=[sys.executable, "-c", _ENDS_AT_RELOAD, str(starts)])
    got = queue.Queue()
    try:
        client.stats(callback=got.put)
        assert got.get(timeout=30) == {"id": 1, "op": "stats"}
        client.reload(callback=got.put)
        answer = got.get(timeout=30)
        assert answer["id"] == 2 and "ended before answering" in answer["error"]
        time.sleep(1.0)
        assert _starts(starts) == 2 and got.empty()
    finally:
        client.stop()
        registry.quit(timeout=30)

def test_a_request_that_cant_be_written_is_answered_and_the_worker_goes_on():
    """C0.6: a request whose written form can't be made (its piece holds something that is no path) raised inside the
    writer, after it was marked sent — the writer died, the worker's end was never settled, and every request after
    it waited for ever. It is answered with why; the next request is written and answered by the same worker."""
    from app.services import jobs
    from app.services.arrivals import ArrivalsWorker
    registry = jobs.JobRegistry()
    client = ArrivalsWorker(registry, "ja", command=[sys.executable, "-c", _ECHO])
    got = queue.Queue()
    try:
        bad = client.estimate("猫の事務所.txt", placed=1, piece=(object(),), callback=got.put)
        good = client.stats(callback=got.put)
        answers = {a["id"]: a for a in (got.get(timeout=30), got.get(timeout=30))}
        assert "couldn't be asked" in answers[bad]["error"]
        assert answers[good] == {"id": good, "op": "stats"}
        assert len(registry.snapshot()) == 1 and client.running        # (the same worker)
    finally:
        client.stop()
        registry.quit(timeout=30)


def test_a_worker_that_stops_reading_is_found_stuck_though_the_write_to_it_is_blocked(monkeypatch):
    """C0.7: the STUCK look lived on the writer, and a child that stopped reading its input blocks that writer inside
    its write once the pipe is full — never found stuck, the press never answered. Its own watch finds it: the press
    is answered with the error and the worker ended."""
    from app.services import arrivals as client_module, jobs
    monkeypatch.setattr(client_module, "STUCK", 1.0)
    registry = jobs.JobRegistry()
    client = client_module.ArrivalsWorker(registry, "ja", command=[sys.executable, "-c", _NO_PUMP])
    got = queue.Queue()
    try:
        client.estimate(_LONG_PATH, callback=got.put, pressed=True)
        answer = got.get(timeout=20)
        assert answer["id"] == 1 and "stopped answering" in answer["error"]
        assert _until(lambda: not client.running, 10) and not client._pressed
    finally:
        _kill_left(client)
        client.stop()


def test_stop_while_a_write_is_blocked_on_a_full_pipe_returns_at_once_and_ends_the_worker():
    """C0.7: Stop closed the worker's input before it armed the kill — and a close waits for the write under way into
    a full pipe: the window's Stop (its quit) hung for ever. The kill is armed first, the close runs apart: Stop
    returns at once, the worker is ended after GRACE, the request answered."""
    from app.services import arrivals as client_module, jobs
    registry = jobs.JobRegistry()
    client = client_module.ArrivalsWorker(registry, "ja", command=[sys.executable, "-c", _NO_PUMP])
    got = queue.Queue()
    try:
        client.estimate(_LONG_PATH, callback=got.put)
        assert _until(lambda: client.running, 30)
        time.sleep(1.0)                                     # (the write under way, blocked on the full pipe)
        stopping = threading.Thread(target=client.stop, daemon=True)
        began = time.monotonic()
        stopping.start()
        stopping.join(1.0)
        assert not stopping.is_alive(), "Stop waited on the blocked write"
        assert "stopped" in got.get(timeout=client_module.GRACE + 10)["error"]
        assert _until(lambda: not client.running, client_module.GRACE + 10)
        assert time.monotonic() - began < client_module.GRACE + 10
    finally:
        _kill_left(client)


def test_a_new_ask_while_a_failed_launch_is_settled_is_the_next_workers_and_answered_by_it(tmp_path):
    """C0.8: a launch that failed cleared the client's job, then read what was waiting to fail it — a request asked
    between the two (here: by a listener of the failed job's end) started the next worker and was failed with the
    old one's error. Only what the failed launch held gets its error, once; the new ask is answered by the next."""
    from app.services import jobs
    from app.services.arrivals import ArrivalsWorker
    registry = jobs.JobRegistry()
    client = ArrivalsWorker(registry, "ja", command=[str(tmp_path / "no-such-program.exe")])
    first, second, asked = queue.Queue(), queue.Queue(), []

    def listener(snapshot):
        if not asked and any(job.state == jobs.FAILED for job in snapshot):
            asked.append(None)                              # (once: the ask's own job change calls this again)
            client._command = [sys.executable, "-c", _ECHO]   # (the next start works)
            asked[0] = client.stats(callback=second.put)
    registry.subscribe(listener)
    try:
        client.stats(callback=first.put)
        assert "couldn't start" in first.get(timeout=30)["error"]
        assert second.get(timeout=30) == {"id": asked[0], "op": "stats"}
        time.sleep(0.5)
        assert first.empty() and second.empty()             # (each answered once)
        assert [job.state for job in registry.snapshot()][:1] == [jobs.FAILED] and client.running
    finally:
        client.stop()
        registry.quit(timeout=30)


def test_an_error_in_the_writer_ends_its_worker_and_the_next_one_answers(monkeypatch):
    """C0.6: anything unforeseen raised in the writer (here the turn's own wait) ends that worker and its end is still
    settled — never a client holding a job that never finishes: the estimate it had taken goes to the next worker."""
    from app.services import arrivals as client_module, gentle, jobs
    raised, real_wait = [], gentle.wait_turn

    def wait_turn(kind, stopped, sleep=None):
        if not raised:
            raised.append(kind)
            raise RuntimeError("the scheduler went away")
        return real_wait(kind, stopped, sleep)
    monkeypatch.setattr(gentle, "wait_turn", wait_turn)
    registry = jobs.JobRegistry()
    client = client_module.ArrivalsWorker(registry, "ja", command=[sys.executable, "-c", _ECHO])
    got = queue.Queue()
    try:
        client.stats(callback=got.put)
        assert got.get(timeout=30) == {"id": 1, "op": "stats"}
        assert raised and len(registry.snapshot()) == 2
    finally:
        client.stop()
        registry.quit(timeout=30)

# --- HIER-P1 s4: a press always settles (the v3 review's M7, its P1 part; the lead's scope ruling) ----------------- #

def test_a_press_goes_before_held_estimates_without_moving_them_and_two_presses_keep_their_order(monkeypatch):
    """M7: a press asked while an estimate waits its turn put that one back at the queue's end and took every other
    waiting estimate through its turn and back before reaching the press (the queue rotated). The press is taken
    first; the held one goes back to the front: one turn looked at, the rest untouched, their order kept."""
    from app.services import arrivals as client_module, gentle, jobs
    turn_open, entered = threading.Event(), []

    def turn(kind, stopped, nap):                       # every automatic estimate waits until the turn opens
        entered.append(kind)
        while not stopped() and not turn_open.is_set():
            nap(0.05)
    monkeypatch.setattr(gentle, "wait_turn", turn)
    registry = jobs.JobRegistry()
    client = client_module.ArrivalsWorker(registry, "ja", command=[sys.executable, "-c", _ECHO])
    got = queue.Queue()
    try:
        held = [client.stats(callback=got.put) for _ in range(3)]
        assert _until(lambda: len(entered) == 1, 30)    # (the first held for its turn)
        press = client._ask({"op": "stats"}, got.put, pressed=True)
        assert got.get(timeout=30)["id"] == press
        time.sleep(0.5)
        assert len(entered) == 2, f"{len(entered)} turns looked at for one press"      # (the first, again)
        presses = [client._ask({"op": "stats"}, got.put, pressed=True) for _ in range(2)]
        assert [got.get(timeout=30)["id"] for _ in presses] == presses
        time.sleep(0.3)
        assert got.empty()                              # (the held ones still wait)
        turn_open.set()
        assert [got.get(timeout=30)["id"] for _ in held] == held
    finally:
        turn_open.set()
        client.stop()
        registry.quit(timeout=30)


_SLOW_ECHO = r"""
import json, sys, time
for line in sys.stdin.buffer:   # answers each request a second after it came
    r = json.loads(line)
    time.sleep(1.0)
    sys.stdout.buffer.write((json.dumps({"id": r["id"], "op": r["op"]}) + "\n").encode())
    sys.stdout.buffer.flush()
"""


def test_an_estimate_waiting_its_turn_looks_again_at_each_answer_not_at_its_next_look(monkeypatch):
    """M7: the turn's nap ended on a press or the worker's end only — an answer that came meanwhile (the estimate in
    the worker done: its mark, which holds a gentle PC's other heavy work, can go) was seen at the next look, up to
    `STEP_LOOK_S` later. Each answer ends the nap: the mark goes with the answer."""
    from app.services import arrivals as client_module, gentle, jobs
    monkeypatch.setattr(gentle, "STEP_LOOK_S", 5.0)
    holds, marks = [], []

    def hold(kind):                                     # the first estimate's turn open, every later one held
        holds.append(kind)
        return "busy" if len(holds) > 1 else None
    monkeypatch.setattr(gentle, "hold", hold)
    monkeypatch.setattr(gentle, "working", lambda kind, on: marks.append((on, time.monotonic())))
    registry = jobs.JobRegistry()
    client = client_module.ArrivalsWorker(registry, "ja", command=[sys.executable, "-c", _SLOW_ECHO])
    first, second = queue.Queue(), queue.Queue()
    try:
        client.stats(callback=first.put)                # its turn open: sent, its mark on
        assert _until(lambda: marks, 30)
        client.stats(callback=second.put)               # held: a busy computer
        assert _until(lambda: len(holds) >= 2, 10)
        first.get(timeout=30)
        answered_at = time.monotonic()
        assert _until(lambda: any(not on for on, _ in marks), 10)
        off = next(t for on, t in marks if not on)
        assert off - answered_at < 1.0, f"the mark went {off - answered_at:.2f} s after the answer"
        assert second.empty()
    finally:
        client.stop()
        registry.quit(timeout=30)


@pytest.mark.parametrize("first", ["press", "automatic"])
def test_a_press_on_a_paused_worker_is_answered_at_once_and_starts_nothing(first):
    """M7: the worker's job is automatic, so a circle paused at the bar holds it at the registry's gate — and a press
    asked of it (Finished's *What if*, Ukai's figure) waited there with no answer. The press is answered at once with
    the gate's reason and nothing starts; what was asked automatically waits for the resume, then is answered."""
    from app.services import jobs
    from app.services.arrivals import ArrivalsWorker
    registry = jobs.JobRegistry()
    paused = [True]
    registry.gate(lambda kind: "paused" if paused[0] else None, automatic=True)
    client = ArrivalsWorker(registry, "ja", command=[sys.executable, "-c", _ECHO])
    auto, press = queue.Queue(), queue.Queue()
    try:
        if first == "automatic":
            client.stats(callback=auto.put)
        rid = client._ask({"op": "stats"}, press.put, pressed=True)
        if first == "press":
            client.stats(callback=auto.put)
        answer = press.get(timeout=5)
        assert answer["id"] == rid and "paused" in answer["error"]
        time.sleep(0.3)
        assert not client.running and [job.state for job in registry.snapshot()] == [jobs.WAITING]
        assert not client._pressed and auto.empty()
        paused[0] = False
        registry.reschedule()
        assert "error" not in auto.get(timeout=30)
        assert press.empty()
    finally:
        client.stop()
        registry.quit(timeout=30)


def test_a_press_whose_worker_waits_for_another_job_of_its_kind_is_answered_by_it_not_at_once():
    """M7's `_held` answers only a press a gate holds: a worker job waiting behind another of its kind (an old
    client's, after a quick ja → zh → ja switch) starts once that one ends, and the press is answered by it."""
    from app.services import jobs
    from app.services.arrivals import ArrivalsWorker
    registry = jobs.JobRegistry()
    client = ArrivalsWorker(registry, "ja", command=[sys.executable, "-c", _ECHO])
    got = queue.Queue()
    try:
        blocker = registry.submit("arrivals-ja", "Counting new arrivals", start=lambda job: None)  # (the old client's)
        rid = client._ask({"op": "stats"}, got.put, pressed=True)
        time.sleep(0.5)
        assert got.empty() and not client.running       # (waits for the other job: never answered with its reason)
        blocker.finish(ok=True)
        assert got.get(timeout=30) == {"id": rid, "op": "stats"}
    finally:
        client.stop()
        registry.quit(timeout=30)

def test_an_answer_from_an_attempt_the_request_was_not_sent_to_is_dropped():
    """M7: one id per request, sent again with a new attempt's number — an answer read by another attempt's reader is
    never taken for it; the attempt it was sent to answers it."""
    from app.services import arrivals as client_module, jobs
    client = client_module.ArrivalsWorker(jobs.JobRegistry(), "ja")
    got = []
    client._pending[7] = [{"id": 7, "op": "stats"}, got.append, 1, 2]       # (sent again, to attempt 2)

    class Ended:
        def __init__(self):
            self.stdout = [(json.dumps({"id": 7, "op": "stats"}) + "\n").encode()]

        def wait(self):
            return 0
    client._read(client_module._Attempt(1, Ended()))
    assert got == [] and 7 in client._pending
    client._read(client_module._Attempt(2, Ended()))
    assert got == [{"id": 7, "op": "stats"}] and 7 not in client._pending
    client.stop()


# --- HIER-P1 s4: the press gate by owner (the v3 review's M6) ------------------------------------------------------ #

def _gentle(registry, slow=True):
    from app.services import gentle
    return gentle.Gentle(registry, machine=lambda: (slow, "2 logical CPUs"),
                         load=type("Q", (), {"sample": lambda s: 0.0})(), log=lambda line: None).attach(watch=False)


def test_a_press_inside_the_gates_own_publish_never_waits_on_itself():
    """M6: the client held its own lock while it told the gate, and the gate's reschedule calls the registry's
    listeners before it returns — a listener pressing the same client (a window answering a job's change with a
    press) waited on that lock for ever. Nothing of the client is held while the gate is told."""
    from app.services import jobs
    from app.services.arrivals import ArrivalsWorker
    registry = jobs.JobRegistry()
    g = _gentle(registry)
    client = ArrivalsWorker(registry, "ja", command=[sys.executable, "-c", _MUTE])
    ignore, again = (lambda _answer: None), []

    def listener(_snapshot):
        if not again:                                   # (once: the press's own publish calls this again)
            again.append(None)
            again[0] = client._ask({"op": "stats"}, ignore, pressed=True, start=False)
    registry.subscribe(listener)
    try:
        asking = threading.Thread(target=client._ask, args=({"op": "stats"}, ignore),
                                  kwargs={"pressed": True, "start": False}, daemon=True)
        asking.start()
        asking.join(5)
        assert not asking.is_alive(), "the press waited on its own publish"
        assert again and client._pressed == {1, 2} and g.hold("arrivals-ja") is None
    finally:
        g.close()
        if not asking.is_alive():
            client.stop()


def test_an_old_clients_late_off_never_clears_a_new_clients_press():
    """M6: the gate kept one flag per kind, so a quick ja → zh → ja switch (an old Japanese client and a new one side
    by side) let the old one's last answer, late, clear the new one's press: the new press held behind the rest. The
    gate keeps each client's press: the kind is let through while any is on."""
    from app.services import jobs
    from app.services.arrivals import ArrivalsWorker
    registry = jobs.JobRegistry()
    g = _gentle(registry)                               # (not booted yet: every background kind waits)
    clients = [ArrivalsWorker(registry, lang, command=[sys.executable, "-c", _MUTE]) for lang in ("ja", "zh", "ja")]
    old_ja, zh, new_ja = clients
    ignore = lambda _answer: None                       # noqa: E731
    try:
        assert g.hold("arrivals-ja") and g.hold("arrivals-zh")
        for client in clients:
            client._ask({"op": "stats"}, ignore, pressed=True, start=False)
        old_ja._unpress(1)                              # (the old Japanese client's last answer, late)
        assert g.hold("arrivals-ja") is None, "the old client's off cleared the new one's press"
        new_ja._unpress(1)
        assert g.hold("arrivals-ja") and g.hold("arrivals-zh") is None
        zh._unpress(1)
        assert g.hold("arrivals-zh")
    finally:
        g.close()
        for client in clients:
            client.stop()


def test_the_gate_keeps_an_owners_newest_word_whatever_order_its_words_arrive_in():
    """M6 on the real scheduler (the ordering test above stubs it): two words of one client that crossed on their way
    — the newer on, then the older off — leave the press on; a newer off ends it."""
    from app.services import jobs
    registry = jobs.JobRegistry()
    g = _gentle(registry)
    owner = object()
    try:
        assert g.hold("arrivals-ja")
        g.pressed("arrivals-ja", True, owner, 2)
        g.pressed("arrivals-ja", False, owner, 1)       # (older: dropped)
        assert g.hold("arrivals-ja") is None
        g.pressed("arrivals-ja", False, owner, 3)
        assert g.hold("arrivals-ja")
    finally:
        g.close()


def test_stop_ends_a_worker_that_ignores_its_input_closing_and_answers_what_it_held():
    """`stop` (the window closing) closes the worker's input; one that doesn't end is stopped after GRACE seconds, and
    the request it held is answered with an error."""
    from app.services import arrivals as client_module, jobs
    registry = jobs.JobRegistry()
    client = client_module.ArrivalsWorker(registry, "ja", command=[sys.executable, "-c", _DEAF])
    got = queue.Queue()
    client.stats(callback=got.put)
    assert _until(lambda: client.running, 30)
    time.sleep(0.5)                                         # the request written
    client.stop()
    assert "stopped" in got.get(timeout=30)["error"]
    assert _until(lambda: not client.running, client_module.GRACE + 10)


def test_stop_while_the_worker_is_being_made_leaves_no_worker_running():
    """`stop` called while the first request's job is being made: the job is cancelled as soon as it exists, and the
    worker it started is ended (input closed, stopped after GRACE) — nothing stays running after the window closed."""
    from app.services import arrivals as client_module, jobs
    registry = jobs.JobRegistry()
    client = client_module.ArrivalsWorker(registry, "ja", command=[sys.executable, "-c", _DEAF])
    submit = registry.submit

    def stopped_first(*args, **kwargs):
        client.stop()                                       # the window closes between the request and its job
        return submit(*args, **kwargs)
    registry.submit = stopped_first
    got = queue.Queue()
    client.stats(callback=got.put)
    assert "stopped" in got.get(timeout=30)["error"]
    time.sleep(1.0)
    assert _until(lambda: not client.running, client_module.GRACE + 10)


def test_stop_before_any_request_starts_nothing():
    """A client stopped before its first request answers every request with an error and never starts a worker."""
    from app.services import jobs
    from app.services.arrivals import ArrivalsWorker
    registry = jobs.JobRegistry()
    client = ArrivalsWorker(registry, "ja", command=[sys.executable, "-c", _DEAF])
    client.stop()
    got = []
    client.stats(callback=got.append)
    assert got and got[0]["id"] == 1 and "stopped" in got[0]["error"]
    assert list(registry.snapshot()) == [] and not client.running


def test_the_worker_reads_the_token_store_without_ever_writing_it(tmp_path):
    """The worker opens the token store read only (`token_index.open_reader`): no file is made where there is none, a
    damaged file is left byte for byte as it is (never rebuilt), and a write through the reader is refused."""
    from app import token_index as ti
    assert ti.open_reader("ja", path=str(tmp_path / "none.db")) is None
    assert not (tmp_path / "none.db").exists()
    damaged = tmp_path / "damaged.db"
    damaged.write_bytes(b"\x00not a database" * 64)
    assert ti.open_reader("ja", path=str(damaged)) is None
    assert damaged.read_bytes() == b"\x00not a database" * 64
    real = str(tmp_path / "real.db")
    ti.open_store("ja", path=real).close()
    reader = ti.open_reader("ja", path=real)
    try:
        assert reader.get_meta("build_sig") is None
        with pytest.raises(Exception):
            reader.set_meta("build_sig", "x")
    finally:
        reader.close()


def test_an_arrival_outside_the_data_folder_has_no_id(monkeypatch):
    """An arrival's id is its path in the data folder; one elsewhere — another folder, or another drive (where a
    relative path can't be made) — has none, and a folder whose name starts with two dots is still inside."""
    from types import SimpleNamespace
    from app import arrivals_worker, path_utils
    data = os.path.join(os.path.abspath(os.sep), "Surasura", "data", "ja")
    monkeypatch.setattr(path_utils, "get_data_path", lambda language: data)
    me = SimpleNamespace(language="ja")
    rel = arrivals_worker.Worker._rel
    assert rel(me, os.path.join(data, "HighPriority", "作品", "第01話.srt")) == "HighPriority/作品/第01話.srt"
    assert rel(me, os.path.join(data, "..Old", "第01話.srt")) == "..Old/第01話.srt"
    assert rel(me, os.path.join(os.path.dirname(data), "zh", "a.srt")) is None
    if sys.platform == "win32":
        other = "E:" if data.upper().startswith("D:") else "D:"
        assert rel(me, os.path.join(other + os.sep, "Anime", "第01話.srt")) is None


def test_a_list_that_cant_be_read_gives_an_empty_list_never_a_failure(monkeypatch, tmp_path):
    """The last Generate's priority list damaged (not UTF-8): the worker's pick ranks by an empty list, and no request
    fails until the file changes."""
    from types import SimpleNamespace
    from app import arrivals_worker
    monkeypatch.setattr(analyzer, "RESULTS_DIR", str(tmp_path))
    (tmp_path / "priority_learning_list.csv").write_bytes(b"Word,Reading\n\xff\xfe\x00\x81bad,\x82\n")
    assert arrivals_worker.Worker._listed(SimpleNamespace()) == {}


# --- E2.2 final review (adversary X6 / X8 / X9 / X13 / X14, intent keeper #2) ------------------------------------- #

@pytest.mark.parametrize("case", list(SHOWS))
def test_a_placed_file_the_plan_already_holds_is_never_counted_twice(library, case):
    """X9: the window's "placed since the plan" list can still name a file a background Generate has since put in the
    plan: the worker counts it once (as the plan's), so the answer is the one asked with nothing placed — and every
    answer names the plan it was read against."""
    answers = library[case]["answers"]
    held, alone = answers["late2_placed_held"], answers["late2"]
    # (`key`, CLOSED-2: the window's name for the answer, over the files it asked with: another ask, another name)
    assert {k: v for k, v in held.items() if k not in ("id", "cached", "key")} == \
        {k: v for k, v in alone.items() if k not in ("id", "cached", "key")}
    signature = plan_engine.load(os.path.join(library[case]["root"], "results", analyzer.PLAN_FILE)) \
        .header["run_signature"]
    assert alone["plan"] == signature and answers["recap"]["plan"] == signature


def test_a_view_whose_settings_or_lists_are_not_the_plans_is_never_exact(tmp_path):
    """X6 / X14 / intent keeper #2: the worker reads the analyzer's settings again when settings.json changes what a
    run reads, and an answer read with known words, word lists or settings other than the plan's is never "exact"
    (the next Generate's list isn't the plan's). A saved key no run reads (the theme) builds nothing again; the
    plan's own settings back make it exact again."""
    from app import run_args, settings_manager
    case, language = "rp2-ja", "ja"
    root = str(tmp_path / "root")
    _build(root, case)
    dashboards = [a for a in run_args.analyzer_args(settings_manager.get_default_settings(), language)[1:]
                  if a != "--static" and not a.startswith("--language")]
    cases.generate(root, case, extra_args=dashboards)       # as the dashboard runs it: the worker's own arguments
    folder = SHOWS[case][0]
    path = _write(root, language, f"{folder}/recap.txt", _text(case, *RECAP[case]))
    settings = os.path.join(root, "settings.json")
    assert not os.path.exists(settings), "the Generate ran on the defaults"
    worker = _Worker(root, language)
    first = worker.ask({"id": 1, "op": "estimate", "path": path})
    assert (first["exact"], first["moved"]) == (True, [])

    def write(values):
        with open(settings, "w", encoding="utf-8") as f:
            json.dump(values, f)
    write({"theme": "light"})
    assert worker.ask({"id": 2, "op": "estimate", "path": path})["cached"] is True
    assert worker.ask({"id": 3, "op": "stats"})["views"] == 1
    write({"exclude_single": False})                    # the one-kanji rule off: --include-single-chars
    off = worker.ask({"id": 4, "op": "estimate", "path": path})
    assert (off["cached"], off["exact"], off["moved"]) == (False, False, ["stale"])
    assert worker.ask({"id": 5, "op": "stats"})["views"] == 2
    os.remove(settings)
    back = worker.ask({"id": 6, "op": "estimate", "path": path})
    assert (back["exact"], back["moved"]) == (True, []) and back["record"] == first["record"]
    with open(os.path.join(root, "User Files", language, "IgnoreList.txt"), "a", encoding="utf-8") as f:
        f.write("\n学校\n")
    listed = worker.ask({"id": 7, "op": "estimate", "path": path})
    assert (listed["exact"], listed["moved"]) == (False, ["stale"])
    assert worker.close() == 0


_ECHO = r"""
import json, sys
for line in sys.stdin.buffer:   # answers each request, ends when its input closes
    request = json.loads(line)
    sys.stdout.buffer.write((json.dumps({"id": request["id"], "op": request["op"]}) + "\n").encode())
    sys.stdout.buffer.flush()
"""
_LOUD = r"""
import sys
sys.stdin.buffer.readline()
sys.stderr.write("Traceback: 到着の読み込みに失敗しました\n")
sys.exit(3)
"""


def test_a_japanese_and_a_chinese_worker_run_side_by_side():
    """X8: one worker per language — a Chinese request is answered while the Japanese worker is alive (its job never
    waits for the other's: a kind per language)."""
    from app.services import jobs
    from app.services.arrivals import ArrivalsWorker
    registry = jobs.JobRegistry()
    ja = ArrivalsWorker(registry, "ja", command=[sys.executable, "-c", _ECHO])
    zh = ArrivalsWorker(registry, "zh", command=[sys.executable, "-c", _ECHO])
    got = queue.Queue()
    try:
        ja.stats(callback=got.put)
        assert got.get(timeout=30)["id"] == 1 and ja.running
        zh.stats(callback=got.put)
        assert got.get(timeout=15)["op"] == "stats", "the Chinese worker never waits on the Japanese one"
        assert sorted(job.kind for job in registry.live() if job.state == jobs.RUNNING) ==             ["arrivals-ja", "arrivals-zh"]
    finally:
        ja.stop()
        zh.stop()
        registry.quit(timeout=30)


def test_what_a_crashed_worker_printed_is_in_its_log(tmp_path, monkeypatch):
    """X13: the worker's stderr (a crash's traceback) goes to its log in the logs folder, never nowhere."""
    from app.services import jobs
    from app.services.arrivals import ArrivalsWorker
    monkeypatch.setenv("SURASURA_TEST_ROOT", str(tmp_path))
    registry = jobs.JobRegistry()
    client = ArrivalsWorker(registry, "ja", command=[sys.executable, "-c", _LOUD])
    got = queue.Queue()
    client.stats(callback=got.put)
    assert "exit code 3" in got.get(timeout=30)["error"]
    client.stop()
    log = tmp_path / "local" / "logs" / "arrivals-worker-ja.log"
    assert "到着の読み込みに失敗しました" in log.read_bytes().decode("utf-8", "replace")


def test_a_settings_change_that_moves_the_arguments_is_read_again_by_the_next_view(tmp_path, monkeypatch):
    """When settings.json changes what a run reads through its arguments (the one-kanji rule off, which is
    --include-single-chars), the worker's next view is built with the new arguments, never the old ones."""
    from app import arrivals_worker, path_utils
    monkeypatch.setenv("SURASURA_TEST_ROOT", str(tmp_path / "root"))
    results = tmp_path / "results"                      # no plan: the view is a bare one, its arguments alone
    results.mkdir()
    monkeypatch.setattr(analyzer, "RESULTS_DIR", str(results))
    worker = arrivals_worker.Worker("ja")
    worker.current()
    assert worker.args.include_single_chars is False    # the default: exclude_single on
    settings = path_utils.get_user_file("settings.json")
    os.makedirs(os.path.dirname(settings), exist_ok=True)
    with open(settings, "w", encoding="utf-8") as f:
        json.dump({"exclude_single": False}, f)
    later = time.time() + 10                            # a new mtime: the settings file has moved
    os.utime(settings, (later, later))
    worker.current()
    assert worker.args.include_single_chars is True


def test_a_request_line_that_is_not_an_object_is_answered_and_the_worker_goes_on(library):
    """A line that is JSON but not an object (`[1, 2]`) and a line that is not JSON at all are each answered
    `{"id": null, "error": "bad request: ..."}`, and the worker goes on: a `stats` after them is answered. A worker that
    died on the first line (or ended on the second) answers nothing, so the read times out and the test fails."""
    root = library["rp2-ja"]["root"]
    worker = _Worker(root, "zh")
    try:
        for raw in (b"[1, 2]\n", "これはJSONではない\n".encode("utf-8")):
            worker.p.stdin.write(raw)
            worker.p.stdin.flush()
            try:
                answer = json.loads(worker.lines.get(timeout=180).decode("utf-8"))
            except queue.Empty:
                raise AssertionError("no answer:\n" + b"".join(worker.err).decode("utf-8", "replace")[-4000:]) from None
            assert answer["id"] is None and answer["error"].startswith("bad request: "), answer
        after = worker.ask({"id": 3, "op": "stats"})
        assert after["id"] == 3
        assert worker.close() == 0
    finally:
        if worker.p.poll() is None:
            worker.p.kill()
            worker.p.wait()


def test_an_estimate_of_a_missing_file_is_an_error_and_the_worker_lives_on(library):
    """One arrival the worker can't read (a file that is not there) is answered with its error under the same id
    (an error that is no KeyError); the worker is not ended by it, so the next request is answered too."""
    root = library["rp2-ja"]["root"]
    missing = _path(root, "zh", "HighPriority/Hato/no_such_arrival.srt")
    worker = _Worker(root, "zh")
    try:
        worker.p.stdin.write((json.dumps({"id": 7, "op": "estimate", "path": missing}) + "\n").encode("utf-8"))
        worker.p.stdin.write((json.dumps({"id": 8, "op": "stats"}) + "\n").encode("utf-8"))
        worker.p.stdin.flush()
        first = json.loads(worker.lines.get(timeout=60).decode("utf-8"))
        second = json.loads(worker.lines.get(timeout=60).decode("utf-8"))
        assert first["id"] == 7 and "FileNotFoundError" in first["error"], first
        assert second["id"] == 8 and "error" not in second, second
        assert worker.close() == 0
    finally:
        if worker.p.poll() is None:
            worker.p.kill()


def test_a_rewritten_arrival_of_the_same_size_is_read_again_never_answered_from_the_old_answer(library):
    """An arrival rewritten with other text of the same byte size and a new mtime is read again (cached False, a
    second read, its own numbers); asking the same text twice is answered from the kept answer (cached True)."""
    root = library["rp2-ja"]["root"]
    rel = "HighPriority/Hato/f4_rewrite.srt"
    text_a = "1\n00:00:01,000 --> 00:00:02,000\n他昨天在书店买了书。\n\n"
    text_b = "1\n00:00:01,000 --> 00:00:02,000\n我们今天去市场买菜。\n\n"
    assert len(text_a.encode("utf-8")) == len(text_b.encode("utf-8"))
    path = _write(root, "zh", rel, text_a)
    worker = _Worker(root, "zh")
    try:
        first = worker.ask({"id": 1, "op": "estimate", "path": path})
        again = worker.ask({"id": 2, "op": "estimate", "path": path})
        assert first["cached"] is False and again["cached"] is True
        _write(root, "zh", rel, text_b)
        os.utime(path, (cases.MTIME + 10, cases.MTIME + 10))   # a rewrite the same size, a moment later
        second = worker.ask({"id": 3, "op": "estimate", "path": path})
        stats = worker.ask({"id": 4, "op": "stats"})
    finally:
        worker.close()
    assert second["cached"] is False
    assert stats["reads"] == 2
    assert (second["counted"], second["known"]) != (first["counted"], first["known"])


def test_an_answer_asked_without_a_callback_goes_to_on_answer():
    """A request asked with no callback is answered to the client's `on_answer` listener — the window's
    fallback for every answer nobody asked for by name; without it the answer would be dropped."""
    from app.services import jobs
    from app.services.arrivals import ArrivalsWorker
    registry = jobs.JobRegistry()
    got = queue.Queue()
    client = ArrivalsWorker(registry, "ja", on_answer=got.put, command=[sys.executable, "-c", _ECHO])
    try:
        client.stats()
        answer = got.get(timeout=30)
        # The echo child writes exactly {"id", "op"}; an error answer (a dead child) carries "error" and must fail here.
        assert answer == {"id": 1, "op": "stats"}
    finally:
        client.stop()
        registry.quit(timeout=30)


def test_a_warm_up_that_fails_is_only_a_lost_head_start(library, tmp_path):
    """A warm-up that raises costs only the head start — the view still builds and an estimate is answered with no
    error, the failure is printed to stderr (a warm-up is an optimisation, never a reason to end the worker)."""
    root = library["rp2-ja"]["root"]
    child = ("import sys; from app import arrivals_worker as w\n"
             "def boom(self, warm): raise RuntimeError('warm-up broken')\n"
             "w.Worker._warm_up = boom\n"
             "w.main(sys.argv[1:])")
    err_path = tmp_path / "stderr.txt"
    with open(err_path, "wb") as err:      # a file, not a pipe: a child that prints never blocks on a full pipe
        p = subprocess.Popen([sys.executable, "-c", child, "--language", "ja", *_args("rp2-ja")], cwd=cases.REPO,
                             env=cases.child_env(root), stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=err)
    try:
        lines = queue.Queue()
        threading.Thread(target=lambda: [lines.put(line) for line in p.stdout], daemon=True).start()
        request = {"id": 1, "op": "estimate", "path": library["rp2-ja"]["paths"]["recap"]}
        p.stdin.write((json.dumps(request, ensure_ascii=False) + "\n").encode("utf-8"))
        p.stdin.flush()
        deadline = time.monotonic() + 180
        while True:
            try:
                answer = json.loads(lines.get(timeout=0.5).decode("utf-8"))
                break
            except queue.Empty:
                if p.poll() is not None or time.monotonic() > deadline:
                    raise AssertionError("no answer: " + err_path.read_bytes().decode("utf-8", "replace")[-2000:]) \
                        from None
        assert answer["id"] == 1 and "error" not in answer, answer
        p.stdin.close()
        assert p.wait(60) == 0
    finally:
        if p.poll() is None:
            p.kill()
    assert "warm-up failed" in err_path.read_bytes().decode("utf-8", "replace")


def test_a_view_whose_build_fails_is_built_again_on_the_next_request(tmp_path, monkeypatch):
    """When the known words changed and building the view raises, the next current() builds again instead of
    returning the old view as if the new known words were read (the signatures are recorded only once a build returns)."""
    from app import analyzer
    from app.arrivals_worker import Worker
    root = tmp_path / "root"
    results = tmp_path / "results"                 # an empty folder: no plan, so the view is a bare one
    results.mkdir(parents=True)
    monkeypatch.setenv("SURASURA_TEST_ROOT", str(root))
    monkeypatch.setattr(analyzer, "RESULTS_DIR", str(results))
    worker = Worker("zh")
    before = worker.current()
    assert worker.counts["views"] == 1
    known = root / "User Files" / "zh" / "KnownWord.json"
    known.parent.mkdir(parents=True)
    shutil.copyfile(os.path.join(RES, "zh", "KnownWords.json"), known)
    real, calls = Worker._build, []

    def fail_once(self, plan, fresh=False):
        calls.append(plan)
        if len(calls) == 1:
            raise RuntimeError("the view could not be built")
        return real(self, plan, fresh)

    monkeypatch.setattr(Worker, "_build", fail_once)
    with pytest.raises(RuntimeError):
        worker.current()
    after = worker.current()
    assert len(calls) == 2
    assert worker.counts["views"] == 2
    # the retry hands back the new build, never the old view that was returned before the failure
    assert after is not before


def test_a_worker_whose_answers_nobody_reads_ends_with_code_zero(library):
    """A worker whose stdout reader is gone (the pipe closed) ends with exit 0 at its next answer, though its
    input is still open and it is far from idle; a worker that kept going would wait out the timeout instead."""
    cmd = [sys.executable, os.path.join(cases.REPO, "app_entry.py"), "arrivals-worker", "--headless",
           "--language", "zh", "--idle-seconds", "600"]
    p = subprocess.Popen(cmd, cwd=cases.REPO, env=cases.child_env(library["rp2-ja"]["root"]),
                         stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
    try:
        # Prove the worker is up first (its startup and warm-up can be slow on a loaded machine), then stop reading.
        p.stdin.write((json.dumps({"id": 1, "op": "stats"}) + "\n").encode("utf-8"))
        p.stdin.flush()
        # Read the first answer on a thread so a worker that hangs in startup fails the test instead of hanging it.
        first_line = queue.Queue()
        threading.Thread(target=lambda: first_line.put(p.stdout.readline()), daemon=True).start()
        first = json.loads(first_line.get(timeout=180))
        assert first["id"] == 1 and "views" in first
        p.stdout.close()                            # nobody reads the answers from now on
        for request_id in (2, 3):
            try:
                p.stdin.write((json.dumps({"id": request_id, "op": "stats"}) + "\n").encode("utf-8"))
                p.stdin.flush()
            except OSError:                         # the worker has ended already: its answer's write failed first
                break
        assert p.wait(timeout=180) == 0
    finally:
        p.kill()
        p.wait(timeout=60)
        try:
            p.stdin.close()
        except OSError:
            pass


def test_a_worker_that_cannot_run_its_loop_exits_non_zero(tmp_path):
    """A worker that can't run its loop (here an unknown --language) exits non-zero, so the client takes it for a
    crash and never sends its request again — an exit 0 would read as a worker that finished its work."""
    cmd = [sys.executable, "-c", "import sys; from app import arrivals_worker as w; w.main(sys.argv[1:])",
           "--language", "xx"]
    p = subprocess.Popen(cmd, cwd=cases.REPO, env=cases.child_env(str(tmp_path)), stdin=subprocess.DEVNULL,
                         stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    try:
        out, err = p.communicate(timeout=60)
    finally:
        if p.poll() is None:
            p.kill()
            p.wait()
    # the failure must come from the loop refusing the language (argparse's "invalid choice"), not from some other crash
    assert p.returncode != 0, err.decode("utf-8", "replace")[-2000:]
    assert b"invalid choice" in err, err.decode("utf-8", "replace")[-2000:]


_ODD_LINES = r"""
import json, sys
request = json.loads(sys.stdin.buffer.readline())
for odd in ("[1]", "7"):                 # JSON, but not an object: the client skips these lines
    sys.stdout.buffer.write((odd + "\n").encode())
sys.stdout.buffer.write((json.dumps({"id": request["id"], "op": request["op"]}) + "\n").encode())
sys.stdout.buffer.flush()
for _line in sys.stdin.buffer:           # ends when its input closes
    pass
"""


def test_a_json_line_that_is_not_an_object_is_skipped_and_the_real_answer_still_comes():
    """A worker printing a JSON list and a bare number before its real answer: the client's reader skips those lines
    and still answers the request (a reader that dies on them leaves the window waiting for ever)."""
    from app.services import jobs
    from app.services.arrivals import ArrivalsWorker
    registry = jobs.JobRegistry()
    client = ArrivalsWorker(registry, "ja", command=[sys.executable, "-c", _ODD_LINES])
    got = queue.Queue()
    try:
        client.stats(callback=got.put)
        answer = got.get(timeout=30)
        assert answer == {"id": 1, "op": "stats"}, "the odd lines are skipped, the real answer (no error) is delivered"
    finally:
        client.stop()
        registry.quit(timeout=30)


# A stand-in worker that takes one request, answers nothing and ends as an idle worker does (exit 0).
_QUIET_END = r"""
import sys
sys.stdin.buffer.readline()
sys.exit(0)
"""


def test_a_request_every_ending_worker_leaves_unanswered_is_sent_once_more_then_failed():
    """Taken by a worker that ends without answering: sent once to a new worker; that one ends without answering too,
    so the request is answered with an error. Exactly two workers start: a request is never sent again for ever."""
    from app.services import jobs
    from app.services.arrivals import ArrivalsWorker
    registry = jobs.JobRegistry()
    client = ArrivalsWorker(registry, "ja", command=[sys.executable, "-c", _QUIET_END])
    got = queue.Queue()
    try:
        client.stats(callback=got.put)
        answer = got.get(timeout=60)
        assert answer["id"] == 1 and "ended before answering" in answer["error"]
        assert len(registry.snapshot()) == 2, "one resend to one new worker, then the error, never a third worker"
    finally:
        client.stop()
        registry.quit(timeout=30)


def test_a_listener_that_raises_a_runtime_error_never_stops_the_reader():
    """A listener whose callback raises a RuntimeError (not only a ValueError) for one answer still gets every
    later answer — the reader thread survives it, so the second request's answer is delivered."""
    from app.services import jobs
    from app.services.arrivals import ArrivalsWorker
    registry = jobs.JobRegistry()
    client = ArrivalsWorker(registry, "ja", command=[sys.executable, "-c", _ECHO])
    received = queue.Queue()
    broke = []

    def listener(answer):
        received.put(answer)
        if not broke:
            broke.append(answer)
            raise RuntimeError("the listener broke on its first answer")
    try:
        client.stats(callback=listener)
        client.stats(callback=listener)
        first = received.get(timeout=30)
        second = received.get(timeout=30)
        assert second["id"] != first["id"], "the reader still delivers the answer after a listener's RuntimeError"
    finally:
        client.stop()
        registry.quit(timeout=30)


# --- HIER-P1: warm while 鵜 Ukai is in use (`keep_warm`, a request's `"idle"`, the `warm` request) ----------------- #
# A stand-in worker that answers each request with the request as it was written (its `"idle"` read back).
_ASKED = r"""
import json, sys
for line in sys.stdin.buffer:
    request = json.loads(line)
    sys.stdout.buffer.write((json.dumps({"id": request["id"], "op": request["op"], "asked": request}) + "\n").encode())
    sys.stdout.buffer.flush()
"""


def test_a_requests_stay_is_read_only_when_longer_than_its_own_and_sane():
    """`stay_after`: a request's `"idle"` keeps the worker longer, never shorter than its own minutes, never past
    `WARM_CAP_S`, and a value that isn't a number (a bool, a string, NaN) is never trusted."""
    from app import arrivals_worker as w
    assert w.stay_after({"op": "estimate", "idle": 600}, 120) == 600.0
    assert w.stay_after({"op": "estimate", "idle": 30.5}, 120) == 120
    assert w.stay_after({"op": "estimate"}, 120) == 120
    for bad in (True, "600", None, float("nan"), -5, [600]):
        assert w.stay_after({"op": "warm", "idle": bad}, 120) == 120, bad
    assert w.stay_after({"op": "warm", "idle": float("inf")}, 120) == w.WARM_CAP_S
    assert w.stay_after({"op": "warm", "idle": 10 ** 9}, 120) == w.WARM_CAP_S
    assert w.stay_after({"op": "warm", "idle": 10 ** 400}, 120) == w.WARM_CAP_S    # (no float overflow)


def test_a_request_asking_a_longer_stay_keeps_the_real_worker_past_its_idle_minutes(library):
    """The real worker (`--idle-seconds 1`): a `warm` request with `"idle": 4` is answered (nothing worked out) and
    keeps it past its own idle second, then it ends by itself — Ukai's next add finds it warm, never cold."""
    root = library["rp2-ja"]["root"]
    worker = _Worker(root, "ja", ["--idle-seconds", "1"])
    answer = worker.ask({"id": 1, "op": "warm", "idle": 4})
    asked = time.perf_counter()
    assert answer == {"id": 1, "op": "warm"}
    time.sleep(2.0)
    assert worker.p.poll() is None                      # past its own idle second: still warm
    assert worker.p.wait(timeout=30) == 0
    assert time.perf_counter() - asked >= 3.5


def _asked(got):
    return got.get(timeout=30)["asked"]


def test_while_ukai_is_in_use_each_request_carries_its_stay_and_a_live_worker_is_pinged_once(monkeypatch):
    """`keep_warm` (Ukai's door, each figures poll): every request written from now on carries the stay left of
    `WARM_S`; a live worker whose stay runs short is sent one `warm` request — not one per poll — and it is never held
    for a turn (a laptop behind Connect's mining). With nobody asking it warm, a request carries no stay."""
    from app.services import arrivals as client_module, gentle, jobs
    turns = []

    def busy_laptop(kind, stop, nap):                   # every automatic request waits until the worker ends
        turns.append(kind)
        while not stop():
            nap(0.05)
    registry = jobs.JobRegistry()
    client = client_module.ArrivalsWorker(registry, "ja", command=[sys.executable, "-c", _ASKED])
    got = queue.Queue()
    try:
        client.estimate("猫の事務所.txt", callback=got.put, pressed=True)      # a press: never held, warm from it
        first = _asked(got)
        assert first["op"] == "estimate" and first["idle"] >= client_module.WARM_S - 5
        assert _until(lambda: client.running, 10)
        monkeypatch.setattr(gentle, "wait_turn", busy_laptop)
        assert client.keep_warm() is False              # its stay was told with the press: nothing to send
        now = time.monotonic()
        client._stay_ends = now + 10                    # (the stay told long ago: ten seconds of it left)
        assert client.keep_warm() is True
        assert client.keep_warm() is False and client.keep_warm() is False   # one ping, however often it is polled
        warm = client._pending                          # (the ping's answer goes nowhere: `_nothing`)
        assert _until(lambda: not warm, 10), "the warm request was answered though every turn is held"
        assert turns == []
    finally:
        client.stop()
        registry.quit(timeout=30)


_ENDS_AT_WARM = r"""
import json, os, sys
with open(os.environ["HIER_P1_STARTS"], "a", encoding="utf-8") as f:
    f.write("start\n")
for line in sys.stdin.buffer:
    request = json.loads(line)
    if request["op"] == "warm":
        sys.exit(0)                                     # (its idle minutes ran out just as the warm came)
    sys.stdout.buffer.write((json.dumps({"id": request["id"], "op": request["op"]}) + "\n").encode())
    sys.stdout.buffer.flush()
"""


def test_a_warm_the_ending_worker_never_answered_starts_no_worker(tmp_path, monkeypatch):
    """A `warm` written as the worker's idle minutes ran out (it ended, exit 0, unanswered): never sent again to a new
    worker — `keep_warm` starts none, and a retry would start one for nothing (the review's finding)."""
    from app.services import arrivals as client_module, jobs
    starts = tmp_path / "starts.txt"
    monkeypatch.setenv("HIER_P1_STARTS", str(starts))
    registry = jobs.JobRegistry()
    client = client_module.ArrivalsWorker(registry, "ja", command=[sys.executable, "-c", _ENDS_AT_WARM])
    got = queue.Queue()
    try:
        client.stats(callback=got.put)
        assert got.get(timeout=30)["op"] == "stats"
        assert _until(lambda: client.running, 10)
        client._stay_ends = time.monotonic() + 10       # (its stay nearly out: the ping is due)
        assert client.keep_warm() is True
        assert _until(lambda: not client.running, 10)
        time.sleep(0.5)
        assert not client.running and not client._pending
        assert starts.read_text(encoding="utf-8").count("start") == 1
    finally:
        client.stop()
        registry.quit(timeout=30)


def test_keep_warm_never_starts_a_worker_and_a_plain_request_carries_no_stay():
    """Ukai polling with no worker running starts none (it may never add anything); a worker started later for an
    arrival is told the stay all the same. Nobody asking warm: the request is written as before."""
    from app.services import arrivals as client_module, jobs
    registry = jobs.JobRegistry()
    client = client_module.ArrivalsWorker(registry, "ja", command=[sys.executable, "-c", _ASKED])
    got = queue.Queue()
    try:
        client.stats(callback=got.put)
        assert "idle" not in _asked(got)                # nobody asked it warm
        client.stop()
        registry.quit(timeout=30)
        registry = jobs.JobRegistry()
        client = client_module.ArrivalsWorker(registry, "zh", command=[sys.executable, "-c", _ASKED])
        assert client.keep_warm() is False
        time.sleep(0.3)
        assert registry.live() == () and not client.running
        client.stats(callback=got.put)
        assert _asked(got)["idle"] >= client_module.WARM_S - 5
    finally:
        client.stop()
        registry.quit(timeout=30)


# --- ARR-PAUSE: a pause or a *Stop* ends the worker, never the client ------------------------------------------------- #
SHOW = {"ja": [f"HighPriority/葬送のフリーレン/第{n:02d}話 旅立ちの章.srt" for n in range(1, 6)],
        "zh": [f"HighPriority/漫长的季节/第{n:02d}集 桦林往事.srt" for n in range(1, 6)]}
_STEADY = r"""
import json, sys, time
for line in sys.stdin.buffer:   # answers each request with its own path
    r = json.loads(line)
    sys.stdout.buffer.write((json.dumps({"id": r["id"], "op": r["op"], "path": r.get("path")}) + "\n").encode())
    sys.stdout.buffer.flush()
"""


_FIRST = r"""
import json, sys, time
r = json.loads(sys.stdin.buffer.readline())     # answers the first request, then works on the second for ever
sys.stdout.buffer.write((json.dumps({"id": r["id"], "op": r["op"], "path": r.get("path")}) + "\n").encode())
sys.stdout.buffer.flush()
time.sleep(120)
"""


def _circle(language="ja", command=_STEADY):
    """A registry whose circle can be paused, its client over a stand-in worker, and the circle's press: `pause()`
    holds the kind and cancels its live jobs, as the window's does; `resume()` opens the gate and asks again."""
    from app.services import jobs
    from app.services.arrivals import ArrivalsWorker
    registry, held = jobs.JobRegistry(), []
    registry.gate(lambda kind: "paused" if held else None, automatic=True, pause=True)
    client = ArrivalsWorker(registry, language, command=[sys.executable, "-c", command])

    def stop():
        for view in registry.live():
            registry.cancel(view.id)

    def pause():
        held.append(True)
        stop()

    def resume():
        held.clear()
        registry.reschedule()
    return registry, client, pause, resume, stop


def _ended(client, registry):
    return _until(lambda: not client.running and not [j for j in registry.live() if j.state != "waiting"], 30)


@pytest.mark.parametrize("language", ["ja", "zh"])
def test_a_pause_while_the_files_are_counted_keeps_the_rest_and_the_resume_counts_them(language):
    """The report: New arrivals paused with one click and resumed with the next, and no number ever came again. The
    pause ends the worker; what it hadn't answered waits at the gate, nothing runs meanwhile, and the resume alone
    brings every file's answer, once each."""
    registry, client, pause, resume, _stop = _circle(language, command=_FIRST)
    got = queue.Queue()
    try:
        for path in SHOW[language]:
            client.estimate(path, callback=got.put)
        answers = [got.get(timeout=30)]
        client._command = [sys.executable, "-c", _STEADY]                # (the next one answers them all)
        pause()
        assert _until(lambda: [j.reason for j in registry.live()] == ["paused"], 30), "what waits says why"
        time.sleep(0.3)
        assert got.empty() and not client.running, "paused: nothing is counted"
        resume()
        while len(answers) < len(SHOW[language]):
            answers.append(got.get(timeout=30))
        assert [a.get("error") for a in answers] == [None] * 5
        assert sorted(a["path"] for a in answers) == SHOW[language]
        time.sleep(0.5)
        assert got.empty(), "each file answered once"
    finally:
        client.stop()
        registry.quit(timeout=30)


@pytest.mark.parametrize("language", ["ja", "zh"])
def test_a_pause_of_a_worker_at_rest_leaves_the_next_files_counted(language):
    """The common way in: every number is there, the worker idles in its warm minutes, the circle is clicked twice — a
    file that lands during the pause, and one after it, are counted."""
    registry, client, pause, resume, _stop = _circle(language)
    got = queue.Queue()
    first, during, after = SHOW[language][:3]
    try:
        client.estimate(first, callback=got.put)
        assert got.get(timeout=30)["path"] == first
        pause()
        assert _ended(client, registry) and registry.live() == (), "nothing waits: no job in the bar"
        client.estimate(during, callback=got.put)
        time.sleep(0.5)
        assert got.empty() and not client.running
        resume()
        client.estimate(after, callback=got.put)
        answers = [got.get(timeout=30), got.get(timeout=30)]
        assert [(a.get("path"), a.get("error")) for a in answers] == [(during, None), (after, None)]
    finally:
        client.stop()
        registry.quit(timeout=30)


@pytest.mark.parametrize("case", list(SHOWS))
def test_the_real_worker_paused_and_resumed_gives_the_same_numbers(library, case, monkeypatch):
    """The real worker over a real library: the files paused before their answers get, after the resume, the numbers a
    worker never paused gives."""
    lib = library[case]
    _client_env(monkeypatch, lib["root"])
    registry, client, pause, resume, _stop = _circle(_language(case))
    client._command, client.args = None, _args(case)
    names, got = ("recap", "late", "late2"), queue.Queue()
    try:
        for name in names:
            client.estimate(lib["paths"][name], callback=lambda a, n=name: got.put((n, a)))
        assert _until(lambda: client.running, 60)
        pause()
        assert _ended(client, registry)
        resume()
        answers = dict(got.get(timeout=120) for _ in names)
        for name in names:
            assert {k: v for k, v in answers[name].items() if k not in ("id", "cached")} == \
                {k: v for k, v in lib["answers"][name].items() if k not in ("id", "cached")}
    finally:
        client.stop()
        registry.quit(timeout=30)


def test_a_plain_stop_answers_what_waited_and_the_next_file_starts_a_worker():
    """*Stop* in the circle's menu drops what waited (answered: stopped), starts nothing by itself, and is no switch:
    the next new file is counted."""
    registry, client, _pause, _resume, stop = _circle(command=_FIRST)
    got = queue.Queue()
    try:
        for path in SHOW["ja"][:4]:
            client.estimate(path, callback=got.put)
        assert "error" not in got.get(timeout=30)
        stop()
        assert _ended(client, registry) and registry.live() == ()
        rest = [got.get(timeout=5) for _ in range(3)]
        assert all("stopped" in a["error"] for a in rest)
        time.sleep(0.3)
        assert not client.running and not client._pending
        client._command = [sys.executable, "-c", _STEADY]
        client.estimate(SHOW["ja"][4], callback=got.put)
        assert got.get(timeout=30) == {"id": 5, "op": "estimate", "path": SHOW["ja"][4]}
    finally:
        client.stop()
        registry.quit(timeout=30)


def test_a_stop_on_a_busy_computer_is_a_stop_not_a_pause():
    """A busy computer's hold is a gate too, never a pause: *Stop* drops what waited at it; nothing comes back by
    itself once the computer is quiet."""
    from app.services import jobs
    from app.services.arrivals import ArrivalsWorker
    registry, busy, got = jobs.JobRegistry(), [True], queue.Queue()
    registry.gate(lambda kind: "this computer is busy" if busy else None, automatic=True)
    client = ArrivalsWorker(registry, "ja", command=[sys.executable, "-c", _STEADY])
    try:
        client.estimate(SHOW["ja"][0], callback=got.put)
        registry.cancel(registry.live()[0].id)
        assert "stopped" in got.get(timeout=5)["error"]
        busy.clear()
        registry.reschedule()
        assert registry.live() == () and not client.running
        client.estimate(SHOW["ja"][1], callback=got.put)
        assert got.get(timeout=30)["path"] == SHOW["ja"][1]
    finally:
        client.stop()
        registry.quit(timeout=30)


def test_a_pause_keeps_what_already_waited_for_a_quiet_computer():
    """The circle paused while its job still waits at another gate: the job is cancelled before it ever ran, and what
    it was for waits for the resume all the same."""
    registry, client, pause, resume, _stop = _circle("zh")
    busy, got = [True], queue.Queue()
    registry.gate(lambda kind: "this computer is busy" if busy else None, automatic=True)
    try:
        client.estimate(SHOW["zh"][0], callback=got.put)
        pause()
        assert got.empty() and [j.state for j in registry.live()] == ["waiting"]
        busy.clear()
        registry.reschedule()
        time.sleep(0.3)
        assert got.empty() and not client.running
        resume()
        assert got.get(timeout=30) == {"id": 1, "op": "estimate", "path": SHOW["zh"][0]}
    finally:
        client.stop()
        registry.quit(timeout=30)


@pytest.mark.parametrize("how", ["pause", "stop"])
def test_a_press_is_answered_at_once_though_its_worker_takes_a_while_to_end(how):
    """*What if I added it back?* never waits on a pause: one the worker held is answered at the click, one asked while
    the paused worker is still ending is answered as it is asked."""
    registry, client, pause, _resume, stop = _circle(command=_DEAF)      # (ends only when it is killed, GRACE later)
    got = queue.Queue()
    try:
        client.estimate(SHOW["ja"][0], callback=got.put, pressed=True)
        assert _until(lambda: client.running, 30)
        time.sleep(0.5)
        began = time.monotonic()
        (pause if how == "pause" else stop)()
        answer = got.get(timeout=1)
        assert "stopped" in answer["error"] and answer.get("held", False) is (how == "pause"), "a *Stop* is no wait"
        if how == "pause":
            client.estimate(SHOW["ja"][1], callback=got.put, pressed=True)
            answer = got.get(timeout=1)
            assert "paused" in answer["error"] and answer["held"] is True
            assert client.running and time.monotonic() - began < 1.5, "answered before the worker ended"
        assert not client._pressed
    finally:
        client.stop()
        registry.quit(timeout=30)


@pytest.mark.parametrize("how", ["pause", "stop"])
def test_a_file_asked_while_the_old_worker_still_ends_is_the_next_workers(how):
    """Paused and resumed (or stopped) quicker than the worker ends: what was asked meanwhile, and what the pause kept,
    goes to the next worker without another press; a file the *Stop* dropped doesn't."""
    registry, client, pause, resume, stop = _circle(command=_DEAF)
    kept, asked = queue.Queue(), queue.Queue()
    try:
        client.estimate(SHOW["ja"][0], callback=kept.put)
        assert _until(lambda: client.running, 30)
        time.sleep(0.5)
        client._command = [sys.executable, "-c", _STEADY]                # (the next one answers)
        if how == "pause":
            pause()
            resume()
        else:
            stop()
        assert client.running, "the old one still ends"
        client.estimate(SHOW["ja"][1], callback=asked.put)
        assert asked.get(timeout=30)["path"] == SHOW["ja"][1]
        first = kept.get(timeout=5)
        assert first.get("path") == SHOW["ja"][0] if how == "pause" else "stopped" in first["error"]
    finally:
        client.stop()
        registry.quit(timeout=30)


@pytest.mark.parametrize("how", ["pause", "stop"])
def test_a_file_that_waits_its_turn_is_kept_by_a_pause_and_dropped_by_a_stop(monkeypatch, how):
    """Never sent to the worker: held for its turn on a small PC as the circle is clicked. The pause keeps it for the
    resume; the *Stop* answers it and starts no worker for it."""
    from app.services import gentle
    turn = ["Connect: making cards"]
    monkeypatch.setattr(gentle, "hold", lambda kind: turn[0] if turn else None)
    registry, client, pause, resume, stop = _circle("zh")
    got = queue.Queue()
    try:
        client.estimate(SHOW["zh"][0], callback=got.put, pressed=True)      # (a press: the worker is up)
        assert "error" not in got.get(timeout=30)
        client.estimate(SHOW["zh"][1], callback=got.put)
        time.sleep(0.5)
        assert got.empty()
        (pause if how == "pause" else stop)()
        if how == "stop":
            assert "stopped" in got.get(timeout=10)["error"]
            assert _ended(client, registry) and registry.live() == ()
        else:
            assert _until(lambda: [j.reason for j in registry.live()] == ["paused"], 30)
            turn.clear()
            resume()
            assert got.get(timeout=30)["path"] == SHOW["zh"][1]
    finally:
        client.stop()
        registry.quit(timeout=30)


def test_pausing_again_and_again_before_an_answer_never_gives_a_file_up(monkeypatch):
    """A worker paused before it answered anything isn't one that fails: three pauses on the same file, more than the
    client's own tries, and the file is still counted."""
    from app.services import arrivals as client_module
    monkeypatch.setattr(client_module, "GRACE", 0.3)
    registry, client, pause, resume, _stop = _circle(command=_DEAF)
    got = queue.Queue()
    try:
        client.estimate(SHOW["ja"][0], callback=got.put)
        for _ in range(client_module.BARREN_MAX + 1):
            assert _until(lambda: client._attempt is not None and client._attempt.sent, 30)
            pause()
            assert _ended(client, registry)
            resume()
        pause()
        assert _ended(client, registry) and got.empty()
        assert not [j for j in registry.snapshot() if j.state == "failed"], "a pause never turns the circle red"
        client._command = [sys.executable, "-c", _STEADY]
        resume()
        assert got.get(timeout=30)["path"] == SHOW["ja"][0]
    finally:
        client.stop()
        registry.quit(timeout=30)


@pytest.mark.parametrize("paused", ["no", "still ending", "held"])
def test_the_window_closing_starts_no_worker_paused_or_not(paused):
    """The quit: its gate held first, then every job told. What waited is answered or still held; no worker starts,
    not for a file asked after it either."""
    registry, client, pause, _resume, _stop = _circle(command=_FIRST)
    got, starts = queue.Queue(), []
    begin = client._begin
    client._begin = lambda job: starts.append(job.id) or begin(job)
    try:
        for path in SHOW["ja"]:
            client.estimate(path, callback=got.put)
        assert "error" not in got.get(timeout=30)
        if paused != "no":
            pause()
        if paused == "held":
            assert _until(lambda: [j.reason for j in registry.live()] == ["paused"], 30)
        registry.gate(lambda kind: "Surasura is closing")
        registry.quit(timeout=30)
        client.estimate(SHOW["ja"][0], callback=got.put)
        registry.reschedule()
        time.sleep(0.5)
        assert len(starts) == 1 and not client.running
        assert all(j.state == "waiting" for j in registry.live())
    finally:
        client.stop()
    assert not client._pending, "the client's own stop answers whatever was held"


def test_a_language_switch_during_a_pause_answers_what_waited_and_the_resume_starts_nothing_old():
    """The window stops the old language's client (`stop`): paused or not, that one never starts again."""
    registry, client, pause, resume, _stop = _circle("zh")
    got = queue.Queue()
    client.estimate(SHOW["zh"][0], callback=got.put)
    assert got.get(timeout=30)["path"] == SHOW["zh"][0]
    pause()
    assert _ended(client, registry)
    client.estimate(SHOW["zh"][1], callback=got.put)
    client.stop()
    assert "stopped" in got.get(timeout=5)["error"]
    resume()
    client.estimate(SHOW["zh"][2], callback=got.put)
    assert "stopped" in got.get(timeout=5)["error"]
    assert registry.live() == () and not client.running


def test_a_pause_as_the_workers_job_is_being_made_leaves_the_next_one_in_charge():
    """Review: a file asked on one thread as the circle is clicked on another. The first job, cancelled while it was
    being made, never takes the place of the one that waits for the resume: a press is still answered at once, and
    the resume still counts the file."""
    registry, client, pause, resume, _stop = _circle()
    submit, second, returned, made = registry.submit, threading.Event(), threading.Event(), []

    def slow(*args, **kwargs):
        job = submit(*args, **kwargs)
        made.append(job)
        if len(made) == 1:
            clicks.start()
            assert second.wait(10)                      # (the click's own job is being made as this one returns)
        elif len(made) == 2:
            second.set()
            assert returned.wait(10)
        return job
    clicks = threading.Thread(target=pause)
    busy, got = [True], queue.Queue()
    registry.gate(lambda kind: "this computer is busy" if busy else None, automatic=True)
    registry.submit = slow
    try:
        client.estimate(SHOW["ja"][0], callback=got.put)
        returned.set()
        clicks.join(10)
        assert client._job is made[1] and made[0].cancelled
        client.estimate(SHOW["ja"][1], callback=got.put, pressed=True)
        assert "error" in got.get(timeout=1)
        busy.clear()
        resume()
        assert got.get(timeout=30)["path"] == SHOW["ja"][0]
    finally:
        client.stop()
        registry.quit(timeout=30)


def test_a_late_cancel_of_a_job_already_settled_never_ends_the_next_worker():
    """A *Stop* that lands as its worker ended by itself: what waited is answered, and the worker started since goes
    on (the same process answers the next file)."""
    registry, client, _pause, _resume, _stop = _circle()
    got, dropped = queue.Queue(), queue.Queue()
    try:
        client.estimate(SHOW["ja"][0], callback=got.put)
        assert "error" not in got.get(timeout=30)
        now = client._attempt
        client._pending[99] = [{"id": 99, "op": "estimate"}, dropped.put, 0, None]
        client._cancel(type("Settled", (), {"kind": "arrivals-ja", "state": "cancelling"})())
        assert "stopped" in dropped.get(timeout=1)["error"] and not client._dropped
        client.estimate(SHOW["ja"][1], callback=got.put)
        assert got.get(timeout=30)["path"] == SHOW["ja"][1] and client._attempt is now
    finally:
        client.stop()
        registry.quit(timeout=30)


# --- ARR-LONG: a show of hundreds of episodes ------------------------------------------------------------------------- #
_SLOW = r"""
import json, os, sys, time
gate, n = sys.argv[1], 0
for line in sys.stdin.buffer:   # answers its first request, then each other one only when its number is let go
    r, n = json.loads(line), n + 1
    while n > 1 and not os.path.exists(f"{gate}.{n}"):
        time.sleep(0.02)
    sys.stdout.buffer.write((json.dumps({"id": r["id"], "op": r["op"], "path": r.get("path")}) + "\n").encode())
    sys.stdout.buffer.flush()
"""


def _slow_client(tmp_path, language="ja"):
    """A client whose worker takes every request at once and answers when told: `let(n)` lets the nth answer go;
    `aged(s)` makes the live worker's requests, and its last answer when `heard`, `s` seconds older."""
    from app.services import jobs
    from app.services.arrivals import ArrivalsWorker
    gate = str(tmp_path / "go")
    client = ArrivalsWorker(jobs.JobRegistry(), language, command=[sys.executable, "-c", _SLOW, gate])

    def let(n):
        open(f"{gate}.{n}", "w").close()

    def aged(s, heard=False):
        with client._lock:
            attempt = client._attempt
            for rid in attempt.sent_at:
                attempt.sent_at[rid] -= s
            if heard:
                attempt.heard -= s
    return client, let, aged


@pytest.mark.parametrize("language", ["ja", "zh"])
def test_a_long_show_the_worker_still_answers_is_never_found_stuck_and_a_silent_one_still_is(tmp_path, language):
    """A show pressed (Finished's *What if*) is sent all at once, and the last one's answer comes after the others': timed from
    when they were sent, a show of 200 and more was ended as stuck at STUCK seconds with a third of it answered, its
    number never shown. A worker is stuck when it has answered nothing for that long, however old its requests are."""
    client, let, aged = _slow_client(tmp_path, language)
    got = queue.Queue()
    try:
        for rel in SHOW[language]:
            client.estimate(rel, callback=got.put, pressed=True)
        assert got.get(timeout=30)["path"] == SHOW[language][0]
        assert _until(lambda: len(client._attempt.sent) == 5, 10)
        aged(1000)                                  # (asked long ago; its last answer a moment ago)
        time.sleep(0.7)                             # (three looks of the watch)
        for n in (2, 3, 4):
            before = client._attempt.heard = client._attempt.heard - 1      # (Windows' clock ticks every 16 ms: never a tie)
            let(n)
            answer = got.get(timeout=30)
            assert answer == {"id": n, "op": "estimate", "path": SHOW[language][n - 1]}
            assert client._attempt.heard > before   # (each answer starts the time again)
        assert client.running and got.empty()
        aged(1000, heard=True)                      # (silent since: the fifth never comes)
        answer = got.get(timeout=30)
        assert answer["id"] == 5 and "stopped answering" in answer["error"]
        assert _until(lambda: not client.running, 10)
    finally:
        client.stop()


def test_a_worker_long_at_rest_has_its_whole_time_for_the_next_request(tmp_path):
    """Its last answer may be minutes old when the next file comes (鵜 Ukai keeps it warm): the time runs from that
    request then, never from the answer before it."""
    client, let, aged = _slow_client(tmp_path)
    got = queue.Queue()
    try:
        client.estimate(SHOW["ja"][0], callback=got.put)
        assert "error" not in got.get(timeout=30)
        aged(1000, heard=True)
        client.estimate(SHOW["ja"][1], callback=got.put)
        time.sleep(0.7)
        assert got.empty() and client.running
        let(2)
        assert got.get(timeout=30) == {"id": 2, "op": "estimate", "path": SHOW["ja"][1]}
    finally:
        client.stop()


@pytest.mark.parametrize("case", sorted(SHOWS))
def test_a_show_longer_than_what_is_kept_reads_each_file_once_and_its_numbers_are_a_fresh_workers(library, case):
    """Each episode is counted after all before it. A show longer than KEEP pushed its first files out just before its
    next episode asked for them, so every one was read again for each (209 episodes: 1.6 s each and more). Each file is
    read once; a file asked in between (an arrival 鵜 Ukai added) doesn't push the show out; and the last episode's
    numbers are those of a worker asked for it alone."""
    from app.arrivals_worker import KEEP
    root, language = library[case]["root"], _language(case)
    lines = _lines(case, LATE[case][0])
    folder, n = f"{SHOWS[case][0]} long", KEEP + 8
    paths = [_write(root, language, f"{folder}/ep{i:03d}.txt", "\n".join(lines[i % 7:i % 7 + 3]) + f"\n{i}\n")
             for i in range(n)]
    other = _write(root, language, "HighPriority/Hato/between.txt", "\n".join(lines[2:5]) + "\n")
    worker = _Worker(root, language, _args(case))
    try:
        for i, path in enumerate(paths):
            last = worker.ask({"id": i, "op": "estimate", "path": path, "placed": paths[:i]})
            if i == n - 3:
                worker.ask({"id": 900, "op": "estimate", "path": other})
        counts = worker.ask({"id": 901, "op": "stats"})
    finally:
        worker.close()
    assert counts["reads"] == n + 1 and counts["estimates"] == n + 1
    fresh = _Worker(root, language, _args(case))
    try:
        alone = fresh.ask({"id": 1, "op": "estimate", "path": paths[-1], "placed": paths[:-1]})
    finally:
        fresh.close()
    same = ("words", "n_new_top", "n_new_after_show", "known", "counted", "ks", "exact", "moved", "key", "record")
    assert {k: last[k] for k in same} == {k: alone[k] for k in same}


# --- ARR-ONE: one automatic estimate in the worker at a time ----------------------------------------------------------- #
@pytest.mark.parametrize("what", ["number", "study"])
@pytest.mark.parametrize("language", ["ja", "zh"])
def test_a_press_is_the_workers_next_request_however_many_files_wait(tmp_path, language, what):
    """Fifty new files counted by a slow worker, then a press: all fifty were written to the worker at once, and it
    answers in the order it was asked, so the press waited behind every one. One is in the worker; the press is next —
    *Study this now* too, which has its words for cards still to choose (PICK-LATER)."""
    client, let, _aged = _slow_client(tmp_path, language)
    got = queue.Queue()
    files = [rel.replace("/第", f"/{season}期 第") for season in range(1, 11) for rel in SHOW[language]]
    try:
        for rel in files:
            client.estimate(rel, callback=got.put)
        assert got.get(timeout=30)["path"] == files[0]
        assert _until(lambda: len(client._attempt.sent) >= 2, 10)
        time.sleep(0.5)                             # (two looks of the writer: nothing more goes)
        assert len(client._attempt.sent) == 2
        press = (client.estimate(files[-1], callback=got.put, pressed=True) if what == "number" else
                 client.study(files[-1], "t", {}, callback=got.put))
        assert _until(lambda: press in client._attempt.sent, 10), "a press goes at once"
        for n in range(2, 5):
            let(n)
        assert [got.get(timeout=30)["id"] for _ in range(3)] == [2, press, 3]
    finally:
        client.stop()


def test_the_next_file_goes_as_the_answer_comes_not_at_the_writers_next_look(monkeypatch):
    """One at a time costs a long show nothing: the answer wakes the writer. Six files take five hand-overs; with looks
    three seconds apart, waiting for one would show."""
    from app.services import arrivals as client_module
    _registry, client, *_ = _circle("zh")
    got = queue.Queue()
    try:
        client.stats(callback=got.put)
        got.get(timeout=30)                         # (the worker is up)
        monkeypatch.setattr(client_module, "LOOK_S", 3.0)
        time.sleep(0.5)                             # (the writer's look under way is a long one now)
        began = time.monotonic()
        for rel in SHOW["zh"] + SHOW["zh"][:1]:
            client.estimate(rel, callback=got.put)
        assert [got.get(timeout=30)["id"] for _ in range(6)] == [2, 3, 4, 5, 6, 7]
        assert time.monotonic() - began < 6.0
    finally:
        client.stop()


@pytest.mark.parametrize("pressed", [False, True])
def test_answers_longer_than_stuck_in_all_but_none_alone_never_end_the_worker(tmp_path, pressed):
    """Five files of a minute and a half each, STUCK two minutes: seven minutes of work, never a silence of two."""
    client, let, aged = _slow_client(tmp_path, "zh")
    got = queue.Queue()
    try:
        for rel in SHOW["zh"]:
            client.estimate(rel, callback=got.put, pressed=pressed)
        assert got.get(timeout=30)["path"] == SHOW["zh"][0]
        for n in range(2, 6):
            assert _until(lambda: n in client._attempt.sent, 10)
            aged(90, heard=True)
            time.sleep(0.5)                         # (two looks of the watch)
            let(n)
            assert got.get(timeout=30) == {"id": n, "op": "estimate", "path": SHOW["zh"][n - 1]}
        assert client.running
    finally:
        client.stop()


_BAD_FILE = r"""
import json, os, sys, time
gate, starts = sys.argv[1], sys.argv[2]
with open(starts, "a", encoding="utf-8") as f:
    f.write("start\n")
for line in sys.stdin.buffer:   # answers each file; one it can't take, asked or placed before the one asked, ends it
    r = json.loads(line)
    if any("壊" in p or "坏" in p for p in [r["path"]] + r["placed"]):
        while not os.path.exists(gate):
            time.sleep(0.02)
        os._exit(3)
    sys.stdout.buffer.write((json.dumps({"id": r["id"], "op": r["op"], "path": r["path"]}) + "\n").encode())
    sys.stdout.buffer.flush()
"""
BAD = {"ja": "HighPriority/葬送のフリーレン/第02話 壊れた字幕.srt", "zh": "HighPriority/漫长的季节/第02集 坏掉的字幕.srt"}


def _bad_client(tmp_path, language):
    from app.services import jobs
    from app.services.arrivals import ArrivalsWorker
    gate, starts = tmp_path / "go", tmp_path / "starts.txt"
    registry = jobs.JobRegistry()
    client = ArrivalsWorker(registry, language, command=[sys.executable, "-c", _BAD_FILE, str(gate), str(starts)])
    return registry, client, gate, starts


@pytest.mark.parametrize("how", ["crash", "stuck"])
@pytest.mark.parametrize("language", ["ja", "zh"])
def test_a_file_that_ends_the_worker_costs_that_file_alone(tmp_path, language, how):
    """A file the worker crashes on, or never comes back from, took every file waiting with it, each a dash until the
    next Generate. It alone is answered with the error; a press waiting behind it in the worker, and the files not sent
    yet, are the next worker's."""
    registry, client, gate, starts = _bad_client(tmp_path, language)
    got = {}
    files = [SHOW[language][0], BAD[language]] + SHOW[language][2:]
    try:
        for rel in files:
            client.estimate(rel, callback=lambda a, rel=rel: got.setdefault(rel, []).append(a))
        assert _until(lambda: client._attempt is not None and 2 in client._attempt.sent, 30)
        press = SHOW[language][1]
        client.estimate(press, callback=lambda a: got.setdefault(press, []).append(a), pressed=True)
        assert _until(lambda: 6 in client._attempt.sent, 10)
        if how == "crash":
            gate.touch()
        else:
            with client._lock:                      # (silent for longer than STUCK)
                attempt = client._attempt
                attempt.heard -= 1000
                attempt.sent_at.update({rid: at - 1000 for rid, at in attempt.sent_at.items()})
        assert _until(lambda: len(got) == 6, 60), got
        assert all(len(answers) == 1 for answers in got.values()), "each answered once"
        why = "exit code 3" if how == "crash" else "stopped answering"
        assert why in got.pop(BAD[language])[0]["error"]
        assert all(answers[0].get("path") == rel for rel, answers in got.items()), got
        assert _starts(starts) == 2 and not client._pressed
    finally:
        client.stop()
        registry.quit(timeout=30)


@pytest.mark.parametrize("language", ["ja", "zh"])
def test_a_bad_episode_ends_its_own_shows_count_and_the_next_shows_goes_on(tmp_path, language):
    """Each episode is counted after all before it, so every one after a bad one ends the worker too: two in a row and
    all that waited was given up, another show with it. The show's later episodes are answered with the bad one's
    error, by one worker's end; the episode before it, and the other show, keep their numbers."""
    registry, client, gate, starts = _bad_client(tmp_path, language)
    gate.touch()
    show = (SHOW[language][0], BAD[language]) + tuple(SHOW[language][2:])
    other = tuple(SHOW["zh" if language == "ja" else "ja"])
    got = queue.Queue()
    try:
        for piece in (show, other):
            for k, rel in enumerate(piece):
                client.estimate(rel, placed=k, piece=piece, callback=lambda a, rel=rel: got.put((rel, a.get("error"))))
        answers = dict(got.get(timeout=60) for _ in range(10))
        assert {rel for rel, error in answers.items() if error} == set(show[1:])
        assert _starts(starts) == 2
        client.estimate(show[0], placed=0, piece=show, callback=lambda a: got.put(a), pressed=True)
        assert got.get(timeout=30)["path"] == show[0] and got.empty()       # (nothing else owed)
    finally:
        client.stop()
        registry.quit(timeout=30)


_HOLDS_RESULTS = r"""
import sys
sys.path.insert(0, sys.argv[1])
from app import locks
with locks.take("results", "Generate"):
    print("held", flush=True)
    sys.stdin.read()
"""


@pytest.mark.parametrize("case", sorted(SHOWS))
def test_a_worker_started_while_a_generate_writes_its_list_reads_each_file_once(library, case, tmp_path):
    """A pick made with no list to rank by is never kept (a7) — and the file read for it was thrown away with it, so a
    show's every episode read all before it again until that Generate ended. What was read is kept: once the list is
    there, the number and *Study this now* are those of a worker that never met the Generate, pressed meanwhile or not."""
    language, root = _language(case), str(tmp_path / "root")
    shutil.copytree(library[case]["root"], root)
    paths = [_path(root, language, library[case]["rels"][name]) for name in ("late", "late2", "recap", "subtitle")]
    stamp = os.path.join(root, "results", analyzer.RUN_STAMP_FILE)
    with open(stamp, encoding="utf-8") as f:
        kept = f.read()
    with open(stamp, "w", encoding="utf-8") as f:
        f.write("a-run-under-way")
    generate = subprocess.Popen([sys.executable, "-c", _HOLDS_RESULTS, cases.REPO], cwd=cases.REPO,
                                env=cases.child_env(root), stdin=subprocess.PIPE, stdout=subprocess.PIPE)
    try:
        assert generate.stdout.readline().strip() == b"held"
        worker = _Worker(root, language, _args(case))
        try:
            for i, path in enumerate(paths):
                worker.ask({"id": i, "op": "estimate", "path": path, "placed": paths[:i]})
            assert _study(worker, paths[-1], 89)["words"]
            assert worker.ask({"id": 90, "op": "stats"})["reads"] == len(paths)
            generate.stdin.close()
            assert generate.wait(30) == 0
            with open(stamp, "w", encoding="utf-8") as f:
                f.write(kept)
            after = worker.ask({"id": 91, "op": "estimate", "path": paths[-1], "placed": paths[:-1]})
            pressed = _study(worker, paths[-1], 93)
            assert worker.ask({"id": 92, "op": "stats"})["reads"] == len(paths)
        finally:
            worker.close()
    finally:
        if generate.poll() is None:
            generate.kill()
        generate.stdout.close()
    fresh = _Worker(root, language, _args(case))
    try:
        alone = fresh.ask({"id": 1, "op": "estimate", "path": paths[-1], "placed": paths[:-1]})
        assert pressed == _study(fresh, paths[-1], 2), "the list is read again: the pick ranks by it"
    finally:
        fresh.close()
    assert {k: v for k, v in after.items() if k not in ("id", "cached")} == \
        {k: v for k, v in alone.items() if k not in ("id", "cached")}
