"""Four real libraries, each run through a full Generate as the dashboard runs it, and a hash of every file it writes.

The plan file's proof (E1.1 01 §6, RUNBOOK E1.2.0): every output a Generate wrote before the plan file existed is
byte for byte the same with it. `tests/Test Resources/plan_file_base_hashes.json` holds the hashes the base
(2.x-dev 42325db, before any E1.2 change) wrote; `test_plan_file.py` runs the same Generates and compares.

    python tests/plan_file_cases.py --record      # re-record the hash list (only on purpose: it is the proof)

The libraries: the bundled samples (ja, zh) with tests/Test Resources' known words, and RP-2's two libraries
(E0.1: the samples and Test Resources split into a dozen files across NOW / Soon / 6+ Months, with the shipped word
lists), all real text. Each Generate is a child process (`app/analyzer.py --static --no-open`, the dashboard's
command) under its own SURASURA_TEST_ROOT, APPDATA and LOCALAPPDATA, with PYTHONHASHSEED fixed: word_stats.json
lists each word's sources from a set, so its bytes follow the hash seed. Every file's mtime is pinned, so a run's
signature is the same each time. Paths are the root's, so the root is written as <ROOT> before hashing; the run
signature (results/run_signature.txt) hashes the root itself and is proven apart (`test_plan_file.py`).
"""
import gc
import hashlib
import json
import os
import re
import re
import shutil
import subprocess
import sys
import time

import pytest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RES = os.path.join(REPO, "tests", "Test Resources")
SAMPLES = os.path.join(REPO, "samples")
BASE_HASHES = os.path.join(RES, "plan_file_base_hashes.json")
TIER_FOLDER = {"now": "HighPriority", "soon": "LowPriority", "goal": "GoalContent"}
PHASE = {"now": "PHASE_1_NOW", "soon": "PHASE_2_SOON", "goal": "PHASE_3_LATER"}
MTIME = 1_759_000_000           # every library file's mtime (2025-09-27): a run's signature is the same each time
# Written by the run but not part of the comparison: the plan file is the new output; the stamp is the run signature,
# which hashes the root's own path (the formula is proven on its own).
NOT_COMPARED = {"plan.json.gz", "run_signature.txt"}


def _read(path):
    with open(path, "r", encoding="utf-8-sig") as f:
        return f.read()


def _split_lines(text, n):
    lines = text.splitlines(keepends=True)
    size = -(-len(lines) // n)
    return ["".join(lines[i:i + size]) for i in range(0, len(lines), size)]


def _split_srt(text, n):
    blocks = [b for b in text.replace("\r\n", "\n").split("\n\n") if b.strip()]
    size = -(-len(blocks) // n)
    return ["\n\n".join(blocks[i:i + size]) + "\n" for i in range(0, len(blocks), size)]


def _samples(language):
    """[(tier, name, text)]: the bundled samples as they ship, NOW then Soon."""
    out = []
    for tier, folder in (("now", "HighPriority"), ("soon", "LowPriority")):
        d = os.path.join(SAMPLES, language, folder)
        for name in sorted(os.listdir(d)):
            out.append((tier, name, _read(os.path.join(d, name))))
    return out


def _rp2(language):
    """[(tier, name, text)] in RP-2's order A (E0.1's order probe, which split the same texts)."""
    s = os.path.join(SAMPLES, language)
    r = os.path.join(RES, language)
    if language == "ja":
        ep = _split_srt(_read(os.path.join(s, "HighPriority", "喫茶店の朝.srt")), 3)
        h1 = _split_lines(_read(os.path.join(s, "HighPriority", "蜘蛛の糸（芥川龍之介）.txt")), 2)
        l1 = _split_lines(_read(os.path.join(s, "LowPriority", "注文の多い料理店（宮沢賢治）.txt")), 3)
        return [
            ("now", "gotoubun_ep01.srt", ep[0]), ("now", "gotoubun_ep02.srt", ep[1]),
            ("now", "gotoubun_ep03.srt", ep[2]),
            ("now", "novel_school_part1.txt", h1[0]), ("now", "novel_school_part2.txt", h1[1]),
            ("soon", "eighty_six_part1.txt", l1[0]), ("soon", "eighty_six_part2.txt", l1[1]),
            ("soon", "eighty_six_part3.txt", l1[2]),
            ("soon", "phrases_sample.srt", _read(os.path.join(r, "phrases_sample.srt"))),
            ("goal", "eighty_six_ch2.txt", _read(os.path.join(s, "LowPriority", "ごん狐（新美南吉）.txt"))),
            ("goal", "context_test.txt", _read(os.path.join(r, "context_test.txt"))),
            ("goal", "runaway_transcript.txt", _read(os.path.join(r, "runaway_transcript.txt"))),
        ]
    c1 = _split_lines(_read(os.path.join(r, "chinese_text_1.txt")), 2)
    return [
        ("now", "zh_high_1.txt", _read(os.path.join(s, "HighPriority", "孔乙己（鲁迅）.txt"))),
        ("now", "zh_high_2.txt", _read(os.path.join(s, "HighPriority", "从百草园到三味书屋（鲁迅）.txt"))),
        ("now", "news_part1.txt", c1[0]),
        ("soon", "zh_low_1.txt", _read(os.path.join(s, "LowPriority", "故乡（鲁迅）.txt"))),
        ("soon", "zh_low_2.txt", _read(os.path.join(s, "LowPriority", "风筝（鲁迅）.txt"))),
        ("soon", "news_part2.txt", c1[1]),
        ("soon", "traditional_news.txt", _read(os.path.join(r, "traditional_news.txt"))),
        ("goal", "mixed_script_transcript.txt", _read(os.path.join(r, "mixed_script_transcript.txt"))),
        ("goal", "patterns_zh_sample.txt", _read(os.path.join(r, "patterns_zh_sample.txt"))),
        ("goal", "context_test.txt", _read(os.path.join(r, "context_test.txt"))),
    ]


# RP-2's Japanese library with nothing known and a cut-off of one use: every word met is listed — one-kanji words met
# as pieces too, words a set phrase takes — so the plan's every branch moves an output; at two uses a lemma's rare
# reading sits below the cut-off beside its listed one (a sibling). Not in the base's hash list (they came with the
# plan file).
EDGE_CASES = {"every-ja": ("ja", lambda: _rp2("ja"), False, ["--min-freq", "1"]),
              "every-ja-2": ("ja", lambda: _rp2("ja"), False, ["--min-freq", "2"]),
              # The one-kanji rule off: every one-character word listed, and its uses as pieces (三年's 年) counted.
              "every-ja-singles": ("ja", lambda: _rp2("ja"), False, ["--min-freq", "1", "--include-single-chars"])}

# name -> (language, the library, the shipped word lists too, extra analyzer args)
CASES = {
    "samples-ja": ("ja", lambda: _samples("ja"), False, ["--min-freq", "1"]),
    "samples-zh": ("zh", lambda: _samples("zh"), False, []),
    "rp2-ja": ("ja", lambda: _rp2("ja"), True, []),
    "rp2-zh": ("zh", lambda: _rp2("zh"), True, []),
}

# The shipped word lists (git-tracked in User Files/<lang>/): the frequency list's Tier column, the default lists.
SHIPPED = {"ja": ["Blacklist.txt", "IgnoreList.txt", "frequency_list_ja_global50k.csv"],
           "zh": ["Blacklist.txt", "IgnoreList.txt"]}


def build(root, case, order=None, preview=False):
    """A case's library under `root`, every file's mtime pinned. `order`: [(tier, name)] in place of the case's own
    (the same files; RP-2's other orders). `preview`: the fast re-plan's preview switched on in the root's
    settings.json, for the case's language (E3.1: the switch is its language's); False (the 3.0 line's default)
    leaves no settings.json, so a Generate runs on the defaults. On the 3.0 line every Generate writes the plan file
    either way (E1.2-1: "every Generate from 3.0"); 2.x needs the switch on for it. A test that needs the preview
    itself asks `needs_junban()`."""
    language, library, shipped, _args = ALL_CASES[case]
    for sub in ("results", "appdata", "localappdata"):
        os.makedirs(os.path.join(root, sub), exist_ok=True)
    if preview:
        with open(os.path.join(root, "settings.json"), "w", encoding="utf-8") as f:
            json.dump({"junban_replan_preview": True, "junban_replan_language": language}, f)
    shutil.copytree(os.path.join(REPO, "templates"), os.path.join(root, "templates"), dirs_exist_ok=True)
    data = os.path.join(root, "data", language)
    uf = os.path.join(root, "User Files", language)
    os.makedirs(uf, exist_ok=True)
    known = "KnownWord.json" if language == "ja" else "KnownWords.json"
    pinned = []
    if case not in EDGE_CASES:
        pinned.append(os.path.join(uf, "KnownWord.json"))
        shutil.copy(os.path.join(RES, language, known), pinned[0])
    if shipped:
        for name in SHIPPED[language]:
            with open(os.path.join(uf, name), "wb") as f:
                f.write(_shipped(language, name))
            pinned.append(os.path.join(uf, name))
    texts = {name: (tier, text) for tier, name, text in library()}
    schedule = {p: [] for p in PHASE.values()}
    for tier, name in (order or [(tier, name) for name, (tier, _t) in texts.items()]):
        folder = os.path.join(data, TIER_FOLDER[texts[name][0]])
        os.makedirs(folder, exist_ok=True)
        path = os.path.join(folder, name)
        with open(path, "w", encoding="utf-8", newline="") as f:
            f.write(texts[name][1])
        pinned.append(path)
        schedule[PHASE[tier]].append({"physical_path": f"{TIER_FOLDER[texts[name][0]]}/{name}", "title": name,
                                      "origin_source": "Manual Import"})
    with open(os.path.join(uf, "master_manifest.json"), "w", encoding="utf-8") as f:
        json.dump({"schedule": schedule}, f, ensure_ascii=False, indent=2)
    for path in pinned:
        os.utime(path, (MTIME, MTIME))


def write_plan_header(results_dir, run_signature):
    """A plan file holding only its header, naming `run_signature`: what the up-to-date check reads
    (`analyzer._plan_kept`, `plan_engine.read_header`). On the 3.0 line every Generate writes a plan, so a test that
    seeds a finished Generate (its stamp, its outputs) seeds its plan too."""
    import gzip
    from app import analyzer, plan_engine
    with gzip.open(os.path.join(results_dir, analyzer.PLAN_FILE), "wb") as f:
        f.write((json.dumps({"format": plan_engine.FORMAT, "run_signature": run_signature}) + "\n").encode("utf-8"))


def needs_junban():
    """The fast re-plan's preview needs Junban installed (E3.1: `replan_preview.is_on`): a build without modules/
    (the public CI) skips a test that needs the preview on. (2.x: the plan file too; 3.0 writes it either way.)"""
    from app import replan_preview
    if not replan_preview.junban_present():
        pytest.skip("no Junban (a build without modules/): the preview is off")


def _shipped(language, name):
    """A shipped list as committed (`git show HEAD:`): the working tree's copy is user data the app edits when run
    from source (the Ignore button). Without git, the file."""
    rel = f"User Files/{language}/{name}"
    try:
        p = subprocess.run(["git", "show", f"HEAD:{rel}"], cwd=REPO, capture_output=True)
        if p.returncode == 0:
            return p.stdout
    except OSError:
        pass
    with open(os.path.join(REPO, rel), "rb") as f:
        return f.read()


ALL_CASES = dict(CASES, **EDGE_CASES)


def child_env(root):
    env = os.environ.copy()
    env.update(SURASURA_TEST_ROOT=root, APPDATA=os.path.join(root, "appdata"),
               LOCALAPPDATA=os.path.join(root, "localappdata"), PYTHONIOENCODING="utf-8", PYTHONHASHSEED="0",
               PYTHONPATH=REPO + (os.pathsep + env["PYTHONPATH"] if env.get("PYTHONPATH") else ""))
    env.pop("SURASURA_DEBUG_WORD_STATS", None)
    # Never this PC's Anki Miner (~/.anki_miner): the v3 page reads its dictionaries and Kanjium copy. conftest's guard
    # sets one per test, but a module's `runs` is made before it, and --record runs with no guard at all (J-CUT G2:
    # the Japanese pages' hashes were recorded with this PC's, and GitHub, which has none, wrote other pages).
    env.setdefault("ANKI_MINER_HOME", os.path.join(root, "no-anki-miner"))
    return env


def generate(root, case, extra_env=None, extra_args=(), argv=None):
    """A full Generate of the case's library, as the dashboard runs it; the store's helper finished after. Returns
    the analyzer's output (stdout + stderr). `extra_args`: more analyzer arguments (a setting the dashboard passes on
    the command line: --zh-script). `argv`: the analyzer's arguments in place of the case's (the dashboard's own,
    `run_args.analyzer_args(…, headless=True)[1:]`)."""
    language, _library, _shipped_lists, args = ALL_CASES[case]
    env = child_env(root)
    env.update(extra_env or {})
    cmd = [sys.executable, os.path.join(REPO, "app", "analyzer.py")] + (
        list(argv) if argv is not None else
        [f"--language={language}", "--static", "--no-open"] + args + list(extra_args))
    p = subprocess.run(cmd, cwd=REPO, env=env, capture_output=True, text=True, encoding="utf-8", errors="replace")
    out = p.stdout + "\n--- stderr ---\n" + p.stderr
    if p.returncode != 0:
        raise RuntimeError(f"Generate failed ({p.returncode}):\n{out[-3000:]}")
    # The run may have started the store's helper (the library copy's export): let it finish, so the root can go.
    subprocess.run([sys.executable, os.path.join(REPO, "app", "library_store.py"), "maintain", "--language",
                    language], cwd=REPO, env=child_env(root), capture_output=True)
    return out


# --------------------------------------------------------------------------------------------------------------- #
# A library made once: a Generate per key, a clean copy of it for each test (TEST-LIB)
# --------------------------------------------------------------------------------------------------------------- #

_KEPT_FOR = {}                  # a kept library's root -> the test that had it last: this pytest process's own
# In a test's environment and no part of what its Generate writes: the test's own name, the root's three (child_env
# sets them), and the fake Anki Miner's two files (tests/connect: no Generate starts Anki Miner).
NOT_IN_KEY = {"PYTEST_CURRENT_TEST", "SURASURA_TEST_ROOT", "APPDATA", "LOCALAPPDATA",
              "FAKE_ANKI_MINER_PLAN", "FAKE_ANKI_MINER_LOG"}
MEMO_MAX = 5000                 # a longer table is the app's data (a dictionary), never a memo of paths


LET_GO_S = 15                   # what the app started and is still ending is waited for; a leak never ends


def _key_env(extra_env):
    env = {k: v for k, v in dict(os.environ, **(extra_env or {})).items() if k not in NOT_IN_KEY}
    # tests/connect names a home of each test's own that isn't there: an absent home reads the same wherever it isn't
    if not os.path.isdir(env.get("ANKI_MINER_HOME", "")):
        env["ANKI_MINER_HOME"] = "(absent)"
    return env


def kept_library(factory, case, monkeypatch=None, settings=None, argv=None, extra_env=None, extra_args=()):
    """`case`'s library as a Generate left it, for this test alone -> its root. `factory`: pytest's `tmp_path_factory`.

    For the Generate that sets a test up; one in the middle of a test, or one the test is about, is `generate`. It runs
    once per key: the case, `settings` (settings.json's contents; None: no file), the analyzer's arguments (`argv`,
    `extra_args`: `generate`'s) and the environment (`_key_env`, `extra_env`). `monkeypatch`: the root becomes this
    test's own data root too, its folders made sure of before the Generate as every window's open does."""
    def make(root):
        build(root, case)
        if settings is not None:
            with open(os.path.join(root, "settings.json"), "w", encoding="utf-8") as f:
                json.dump(settings, f, ensure_ascii=False)
        if monkeypatch is not None:
            from app.path_utils import ensure_data_setup
            ensure_data_setup(ALL_CASES[case][0])
        generate(root, case, extra_env=extra_env, extra_args=extra_args, argv=argv)
    key = [case, settings, argv, list(extra_args), sorted(_key_env(extra_env).items()), monkeypatch is not None]
    return kept_tree(factory, json.dumps(key, ensure_ascii=False), make, monkeypatch)


def kept_tree(factory, key, make, monkeypatch=None):
    """The folder `make(root)` leaves, made once per `key` in this pytest process, a clean copy for each ask -> root.

    The clean copy goes back **at the same path**, file times kept: a run's signature holds the library's folder, so a
    copy anywhere else reads as out of date. The folder the last test had is removed first, and what the app remembers
    of it in this process with it; one that can't be removed is an error, never handed out again."""
    folder = os.path.join(str(factory.getbasetemp()), "kept-" + hashlib.sha256(key.encode("utf-8")).hexdigest()[:12])
    root, clean = os.path.join(folder, "lib"), os.path.join(folder, "clean")
    if monkeypatch is not None:
        env = child_env(root)
        for name in ("SURASURA_TEST_ROOT", "APPDATA", "LOCALAPPDATA"):
            monkeypatch.setenv(name, env[name])
    _remove_used(root, _KEPT_FOR.get(root, "a Generate that failed"))
    if root in _KEPT_FOR:
        shutil.copytree(clean, root)
    else:
        shutil.rmtree(clean, ignore_errors=True)        # (a copy cut short)
        make(root)
        shutil.copytree(root, clean)
    _KEPT_FOR[root] = os.environ.get("PYTEST_CURRENT_TEST", "?").rpartition(" ")[0]
    return root


def close_numbers(numbers):
    """A window's numbers (`moves.Numbers`) a test made, closed: its worker's store handle, and this thread's own. Until
    then the kept library it read can't be removed."""
    numbers.close()
    if numbers.worker._thread is not None:
        numbers.worker._thread.join(30)
    numbers.opener.close()


def _remove_used(root, user):
    """The library `user` had, gone from the disk and from what the app remembers by path."""
    def refused(_function, path, error):
        raise AssertionError(f"{user} left {path} open ({error[1]}): the library can't be put back for the next test")
    _let_go(root, user)
    deadline = time.monotonic() + LET_GO_S
    while os.path.isdir(root):
        try:
            shutil.rmtree(root, onerror=refused)
        except AssertionError:      # held by an object nothing uses any more, or by the app's helper about to end?
            if time.monotonic() >= deadline:
                raise
            gc.collect()
            time.sleep(0.1)
    _forget(root)


def _let_go(root, user):
    """Close the write-lock files of `root`'s stores, which the app keeps open for the process's life
    (`library_store._WriteLock`), as it does itself for a scratch store (`_drop_scratch`)."""
    from app import library_store
    here = os.path.normcase(root)
    with library_store._WRITE_LOCKS_GUARD:
        for key in [k for k in library_store._WRITE_LOCKS if here in k]:
            if library_store._WRITE_LOCKS[key].depth:
                raise AssertionError(f"{user} still holds the write lock of {key}: a write of its never ended")
            library_store._WRITE_LOCKS.pop(key).file.close()


def _forget(root):
    """Drop what the app's modules keep that names `root`, in its key or its value (the files backed up this session,
    a store's own bumps, the list Junban last looked for parked cards by): each test's library was a new path to them
    before it was kept, and a clean copy's files have the times and sizes the memo knows."""
    here = os.path.normcase(root)

    def names_it(held):
        if isinstance(held, (tuple, frozenset)):
            return any(names_it(part) for part in held)
        return isinstance(held, str) and here in os.path.normcase(held)
    for name, module in list(sys.modules.items()):
        if module is None or not name.startswith(("app.", "modules.")):
            continue
        for held in list(vars(module).values()):
            if isinstance(held, (dict, set)) and len(held) <= MEMO_MAX:
                if isinstance(held, dict):
                    for key in [k for k, v in list(held.items()) if names_it(k) or names_it(v)]:
                        held.pop(key, None)
                else:
                    held.difference_update([k for k in list(held) if names_it(k)])


def _root_spellings(root):
    root = os.path.abspath(root)
    forms = {root, root.replace("\\", "/"), json.dumps(root)[1:-1], json.dumps(root.replace("\\", "/"))[1:-1]}
    return sorted(forms, key=len, reverse=True)


def _normal_parts(root):
    """The root's spellings and the run signature, as output_hashes blanks them."""
    spellings = [s.encode("utf-8") for s in _root_spellings(root)]
    # The run signature hashes the root's path: written as <STAMP> where an output carries it (the journey's counts,
    # plan_counts.bin, name the plan they were written with)
    try:
        with open(os.path.join(root, "results", "run_signature.txt"), "rb") as f:
            stamp = f.read().strip()
    except OSError:
        stamp = b""
    return spellings, stamp


_TABLE_MAGIC = b"SURATBL\n"     # app/sentence_table.py's MAGIC


def _table_normal(data, spellings, stamp):
    """Release 2's sentence table (`sentences.bin`) as compared: its head and its sources read out of their zlib, the
    head's run signature written as <STAMP> and each source's digest blanked — `source_digest` hashes the file's path
    where it is (the root's; the sources name it from the data folder already) — the rest its own bytes."""
    import struct
    import zlib
    hl, sl, _fl = struct.unpack("<III", data[len(_TABLE_MAGIC):len(_TABLE_MAGIC) + 12])
    at = len(_TABLE_MAGIC) + 12
    head = _normal("head", zlib.decompress(data[at:at + hl]), spellings, stamp)
    sources = json.loads(zlib.decompress(data[at + hl:at + hl + sl]))
    blanked = json.dumps([[rel, kind, ""] for rel, kind, _digest in sources], ensure_ascii=False).encode("utf-8")
    return b"\n".join((_TABLE_MAGIC, head, _normal("sources", blanked, spellings, stamp), data[at + hl + sl:]))


def _normal(name, data, spellings, stamp):
    # Release 2's files hold the run's signature inside their compression (and the table each source's digest):
    # read out first, then as the rest (the root's spellings, the stamp)
    if name == "sentences.bin" and data.startswith(_TABLE_MAGIC):
        return _table_normal(data, spellings, stamp)
    if name == "shown.json.gz":
        import gzip
        data = gzip.decompress(data)
    for s in spellings:
        data = data.replace(s, b"<ROOT>")
    if stamp:
        data = data.replace(stamp, b"<STAMP>")
    if name == "reading_list_static.html":     # the v3 page's head names its render time (`stamp`, ms)
        data = re.sub(rb'"store": ?"[0-9a-f]{32}"', b'"store":"<STORE>"', data)    # and its library (random, a store's own)
        data = re.sub(rb'"stamp":"\d+"', b'"stamp":""', data, count=1)
        # and each episode's days (the growth row's added / done, the pre-studied mark): the store's UTC stamps of
        # the run itself, so a run after midnight UTC is another page (11-23). The page writes no other clock.
        data = re.sub(rb'"\d{4}-\d{2}-\d{2}"', b'"<DAY>"', data)
    if name == "journey_words.json":           # the memo's pitch key names unidic's file by size and time:
        data = re.sub(rb'"p_key":"[^"]*"', b'"p_key":""', data, count=1)   # this install's, not the run's
        data = re.sub(rb'"n_key":"[^"]*"', b'"n_key":""', data, count=1)   # its names key, the code's files by
        #                                                                     size and time (L2-WASTE): this copy's
    if name == "journey_redrawn.json":         # release 2's marker names the day it was drawn (the daily redraw)
        data = re.sub(rb'"day": "\d{4}-\d{2}-\d{2}"', b'"day": ""', data, count=1)
    return data


def normalised(root, name, data):
    """`data`, the bytes of results/`name` from the run under `root`, as output_hashes hashes them."""
    return _normal(name, data, *_normal_parts(root))


def output_hashes(root):
    """{relative path under results/: sha256} of every file the run wrote there but NOT_COMPARED, the root's path
    written as <ROOT> (and the v3 page's render time and days blanked; at level 2 the sentence table and the shown
    lines read out of their compression, the table's source digests and the redraw marker's day blanked: `_normal`)."""
    results = os.path.join(root, "results")
    out = {}
    parts = _normal_parts(root)
    for folder, _dirs, files in os.walk(results):
        for name in files:
            if name in NOT_COMPARED or name.endswith(".tmp"):
                continue
            path = os.path.join(folder, name)
            with open(path, "rb") as f:
                data = _normal(name, f.read(), *parts)
            out[os.path.relpath(path, results).replace("\\", "/")] = hashlib.sha256(data).hexdigest()
    return dict(sorted(out.items()))


# The run signature on fixed inputs (paths that exist nowhere, so no stat, no root): the base's digests are the proof
# that the signature's formula is unchanged — the Generates' own stamps hash their root's path.
SIGNATURE_INPUTS = {
    "ja-ordered": ("ja", [["C:/library/data/ja/HighPriority/ep01.srt", "HighPriority", 10, "subtitle"],
                          ["C:/library/data/ja/HighPriority/小説 第1巻.txt", "HighPriority", 10, "text"],
                          ["C:/library/data/ja/LowPriority/ep02.srt", "LowPriority", 5, "subtitle"],
                          ["C:/library/data/ja/GoalContent/動画.srt", "GoalContent", 2, "youtube"]], []),
    "ja-moved": ("ja", [["C:/library/data/ja/LowPriority/ep02.srt", "HighPriority", 10, "subtitle"],
                        ["C:/library/data/ja/HighPriority/ep01.srt", "HighPriority", 10, "subtitle"],
                        ["C:/library/data/ja/HighPriority/小説 第1巻.txt", "LowPriority", 5, "text"],
                        ["C:/library/data/ja/GoalContent/動画.srt", "GoalContent", 2, "youtube"]], []),
    "zh-ordered": ("zh", [["C:/library/data/zh/HighPriority/新闻.txt", "HighPriority", 10, "text"],
                          ["C:/library/data/zh/GoalContent/news.txt", "GoalContent", 2, "text"]], ["--zh-script", "s"]),
    "ja-empty": ("ja", [], ["--min-freq", "3", "--only-i-plus-one"]),
}


def signatures(root, order_free=False):
    """{input name: compute_run_signature(...)} in a child process under an empty `root` (settings: the defaults)."""
    code = r"""
import json, sys
from app import analyzer
inputs, order_free = json.loads(sys.stdin.read()), sys.argv[1] == "1"
out = {}
for name, (language, found, argv) in inputs.items():
    args = analyzer.parse_analysis_args(["--language", language] + argv)
    found = [tuple(f) for f in found]
    out[name] = (analyzer.compute_run_signature(language, found, args, order_free=True) if order_free
                 else analyzer.compute_run_signature(language, found, args))
print(json.dumps(out))
"""
    os.makedirs(root, exist_ok=True)
    p = subprocess.run([sys.executable, "-c", code, "1" if order_free else "0"], cwd=REPO, env=child_env(root),
                       input=json.dumps(SIGNATURE_INPUTS), capture_output=True, text=True, encoding="utf-8")
    if p.returncode != 0:
        raise RuntimeError("signature run failed:\n" + p.stderr[-3000:])
    return json.loads(p.stdout.strip().splitlines()[-1])


def record(base_dir):
    """Every case's hash list, from the code as it stands (run on the base, on purpose only)."""
    hashes = {"signatures": signatures(os.path.join(base_dir, "signatures"))}
    for case in CASES:
        root = os.path.join(base_dir, case)
        shutil.rmtree(root, ignore_errors=True)
        build(root, case, preview=False)
        generate(root, case)
        hashes[case] = output_hashes(root)
        print(case, len(hashes[case]), "files")
    return hashes


if __name__ == "__main__":
    import tempfile
    if "--record" not in sys.argv:
        raise SystemExit(__doc__)
    work = tempfile.mkdtemp(prefix="plan-file-cases-")
    hashes = record(work)
    hashes["_base"] = subprocess.run(["git", "rev-parse", "HEAD"], cwd=REPO, capture_output=True,
                                     text=True).stdout.strip()
    with open(BASE_HASHES, "w", encoding="utf-8") as f:
        json.dump(hashes, f, ensure_ascii=False, indent=1)
        f.write("\n")
    shutil.rmtree(work, ignore_errors=True)
    print("recorded", BASE_HASHES)
