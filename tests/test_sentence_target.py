"""Coverage % by sentences (COVERAGE-SENT, 3.0.27; app/sentence_cover.py, the analyzer's cut, the move, the settings).

Sonic's six decisions (12-09): Coverage % counts sentences with no new word (COMPREHENSION-1's *Known sentences*); 80 %
by default; *By leverage* = the list's Score order to one library target, *As I'll meet it* = episode by episode, each
to the target, the library at the target the outer stop; a learner on the old word target is moved over once, to the
sentence % their word target's list gave. The prototypes (TheForge `tracks/engine/work/coverage-scope/cs_run.py`,
`cs_ep.py`) are the oracle: the naive loops below are theirs, run on the engine's own sets.
"""
import csv
import gzip
import json
import os
import re
import shutil
from pathlib import Path
from unittest.mock import patch

import numpy as np
import pytest

from app import analyzer, run_args, sentence_cover, settings_manager
from app.sentence_cover import Cover, Sets

# Real words (a sentence's new words, as the walk keys them)
NEKO, INU, TORI, HASHIRU, TABERU = ("猫", "ねこ"), ("犬", "いぬ"), ("鳥", "とり"), ("走る", "はしる"), ("食べる", "たべる")
KIKU = ("気がする", "きがする")                       # a set phrase's row: it clears nothing


def _cover(files, ks, rows, phrases=()):
    """`files`: each file's unclear sentences (each a list of keys); `ks` each file's (sentences, clear, one away)."""
    sets = Sets()
    for sentences in files:
        for keys in sentences:
            sets.add(keys)
        sets.end_file()
    return Cover(sets, ks, rows, [row in phrases for row in rows], np)


# --- the oracle: the prototypes' own loops (cs_ep.py: library_cut, per_episode with the outer stop) ------------------ #

def _naive(sets, ks, keys, phrase, target, by_episode):
    rank = {}
    for i, key in enumerate(keys):
        if not phrase[i]:
            rank.setdefault(key, i)
    ids = list(sets.ids)
    by_id = {v: k for k, v in sets.key_id.items()}
    sents, sfile, start, f = [], [], 0, 0
    file_ends = list(sets.file_ends)
    for n, end in enumerate(sets.ends):
        while f < len(file_ends) and n >= file_ends[f]:
            f += 1
        rr = [rank.get(by_id[i]) for i in ids[start:end]]
        start = end
        if None not in rr:
            sents.append(rr)
            sfile.append(f)
    S, clear0 = sum(k[0] for k in ks), sum(k[1] for k in ks)
    inv = {}
    for si, s in enumerate(sents):
        for r in s:
            inv.setdefault(r, []).append(si)
    rem = [len(s) for s in sents]
    if not by_episode:
        cleared, cut = clear0, set()
        for r in range(len(keys)):
            if 100.0 * cleared / S >= target - 1e-9 if S else True:
                break
            if phrase[r]:
                continue
            cut.add(r)
            for si in inv.get(r, ()):
                rem[si] -= 1
                if rem[si] == 0:
                    cleared += 1
        return cut
    clear, lib, known = [k[1] for k in ks], clear0, set()
    pct = lambda c, f: 100.0 * c / ks[f][0] if ks[f][0] else 100.0     # noqa: E731
    file_sents = [[si for si, ff in enumerate(sfile) if ff == f] for f in range(len(ks))]
    stopped = False
    for f in range(len(ks)):
        if stopped:
            break
        want = {r for si in file_sents[f] for r in sents[si] if r not in known}
        for r in sorted(want):
            if pct(clear[f], f) >= target - 1e-9:
                break
            if 100.0 * lib / S >= target - 1e-9:
                stopped = True
                break
            known.add(r)
            for si in inv.get(r, ()):
                rem[si] -= 1
                if rem[si] == 0:
                    clear[sfile[si]] += 1
                    lib += 1
        if 100.0 * lib / S >= target - 1e-9:
            stopped = True
    return known


# --- the cut itself ---------------------------------------------------------------------------------------------- #

def test_by_score_stops_at_the_first_row_where_the_target_is_met():
    # Why: a sentence clears with the row of its LAST new word in the list's order; 4 sentences, 1 clear already.
    # 猫 clears s1 (2/4 = 50 %); 犬 clears nothing alone (s2 waits for 鳥); 鳥 clears s2 and s3 (4/4).
    c = _cover([[[NEKO], [INU, TORI], [TORI]]], [(4, 1, 2)], [NEKO, INU, TORI])
    assert c.by_score(50) == (list(range(1)), 2, 4, None, True)
    assert c.by_score(51).rows == [0, 1, 2] and c.by_score(51).clear == 4
    assert c.by_score(25).rows == [], "met before any word: the list's header alone"
    assert c.clear_after(0) == 1 and c.clear_after(2) == 2 and c.clear_after(99) == 4


def test_a_sentence_holding_a_word_no_row_offers_never_clears_and_every_row_is_kept():
    # Why: 走る was said once (no row): its sentence can't clear, so 100 % is never met and the whole list is kept,
    # as the word cut kept it ("Could only reach") — `--target-coverage 100` still means "list everything".
    c = _cover([[[NEKO], [NEKO, HASHIRU]]], [(2, 0, 1)], [NEKO, INU])
    cut = c.by_score(100)
    assert cut.rows == [0, 1] and cut.clear == 1 and not cut.reached


def test_a_phrase_row_clears_nothing_but_is_kept_above_the_last_word_kept():
    # Why: a set phrase is a row of its own whose words are rows too (the word cut never counted its tokens either).
    c = _cover([[[NEKO], [INU]]], [(2, 0, 2)], [KIKU, NEKO, INU], phrases={KIKU})
    assert c.by_score(50).rows == [0, 1], "the phrase above 猫 is kept with it"
    assert c.by_score(100).rows == [0, 1, 2]


@pytest.mark.parametrize("target", [1, 100])
def test_an_empty_library_and_one_with_everything_known_list_nothing(target):
    # Why (edge): no sentence at all, and every sentence clear already — 0 rows by either order, never a crash.
    for ks in ([], [(0, 0, 0)], [(3, 3, 0)]):
        c = _cover([[] for _ in ks], ks, [NEKO])
        assert c.by_score(target).rows == [] and c.by_episode(target).rows == []
        assert c.by_score(target).reached


def test_by_episode_takes_each_episodes_own_words_until_that_episode_is_at_the_target():
    # Why (Sonic's picture): episode 1 (2 sentences) reaches 50 % with 猫 alone — 鳥, its other word, waits; episode 2
    # has no sentence (always at its target); episode 3 (one sentence) learns 犬. 3 sentences in the library.
    files = [[[NEKO], [TORI]], [], [[INU]]]
    ks = [(2, 0, 2), (0, 0, 0), (1, 0, 1)]
    c = _cover(files, ks, [INU, NEKO, TORI])          # Score: 犬, 猫, 鳥
    cut = c.by_episode(30)
    assert cut.rows == [1] and cut.at == {1: 0}, "the library is at 33 % after episode 1: nothing more is learned"
    cut = c.by_episode(50)
    assert cut.rows == [0, 1] and cut.at == {1: 0, 0: 2} and cut.clear == 2, "鳥 waits: episode 1 is at 50 %"
    assert c.by_score(50).rows == [0, 1], "by Score: 犬 then 猫"


def test_by_episode_on_random_libraries_matches_the_prototypes_loops():
    # Why: the vector version (CSR inverse, whole-number compares) against cs_ep.py's own loops, on many shapes.
    import random
    rng = random.Random(7)
    words = [NEKO, INU, TORI, HASHIRU, TABERU, KIKU] + [(f"語{i}", f"ご{i}") for i in range(30)]
    for _ in range(150):
        n_files = rng.randint(1, 6)
        rows = rng.sample(words, rng.randint(1, len(words)))
        phrases = {rows[0]} if rng.random() < 0.3 else set()
        files, ks = [], []
        for _f in range(n_files):
            sentences = [rng.sample(words, rng.randint(1, 3)) for _s in range(rng.randint(0, 6))]
            files.append(sentences)
            ks.append((len(sentences) + (extra := rng.randint(0, 3)), extra, 0))
        c = _cover(files, ks, rows, phrases)
        flags = [r in phrases for r in rows]
        for target in (1, 30, 70, 80, 90, 100):
            assert {i for i in c.by_score(target).rows if not flags[i]} == _naive(c.sets, ks, rows, flags, target, False)
            assert set(c.by_episode(target).rows) == _naive(c.sets, ks, rows, flags, target, True)


# --- settings and args ------------------------------------------------------------------------------------------- #

def test_sentence_target_reads_the_languages_own_number_else_the_top_level_else_80():
    assert settings_manager.sentence_target(None, "ja") == 80 == settings_manager.DEFAULT_SETTINGS["sentence_target"]
    assert settings_manager.sentence_target({"sentence_target": 70}, "zh") == 70
    own = {"sentence_target": 70, "sentence_target_by_language": {"ja": 95}}
    assert settings_manager.sentence_target(own, "ja") == 95 and settings_manager.sentence_target(own, "zh") == 70
    for hand_edited in (0, 101, "80", 92.5, True, None, -3):     # a target hand-edited out of range
        assert settings_manager.sentence_target({"sentence_target_by_language": {"ja": hand_edited}}, "ja") == 80
        assert settings_manager.sentence_target({"sentence_target": hand_edited}, "ja") == 80


def test_run_args_pass_the_sentence_target_and_the_order_only_under_coverage():
    settings = {"strategy": "coverage", "target_coverage": 95, "sentence_target_by_language": {"ja": 60},
                "study_order": "priority"}
    ja = run_args.analyzer_args(settings, "ja")
    assert "--target-coverage=60" in ja and "--coverage-order=priority" in ja, "the sentence % — never the old 95"
    assert "--target-coverage=80" in run_args.analyzer_args({"strategy": "coverage"}, "zh")
    assert "--coverage-order=content" in run_args.analyzer_args({"strategy": "coverage"}, "zh"), "the default order"
    for level in ({"strategy": "freq", "study_order": "priority"}, {"strategy": "freq"}):
        argv = run_args.analyzer_args(level, "ja")
        assert not any(a.startswith(("--target-coverage", "--coverage-order")) for a in argv), \
            "Level's argv (and signature) as before: the order setting stays the journey's"


def test_switching_the_order_signs_a_coverage_run_apart_and_a_level_run_not():
    # Why: under Coverage % the order picks the words (a Generate); under Level it only re-orders (no new run).
    def args(*flags):
        return analyzer.parse_analysis_args(["--language=ja", *flags])
    parts = lambda a: analyzer.run_signature_parts("ja", [], a, settings={})["args"]    # noqa: E731
    assert parts(args("--target-coverage=80", "--coverage-order=content")) != \
        parts(args("--target-coverage=80", "--coverage-order=priority"))
    assert parts(args("--coverage-order=content")) == parts(args("--coverage-order=priority")) == parts(args())


def test_the_move_is_open_once_per_language():
    assert settings_manager.coverage_move_open({}, "ja")
    assert not settings_manager.coverage_move_open({"sentence_target_by_language": {"ja": 70}}, "ja")
    assert not settings_manager.coverage_move_open({"coverage_moved": {"ja": [90, 63]}}, "ja")
    assert settings_manager.coverage_move_open({"coverage_moved": {"ja": [90, 63]}}, "zh")


@pytest.mark.parametrize("clear,total,want", [(626, 1000, 63), (625, 1000, 63), (624, 1000, 62), (0, 9, 1),
                                              (9, 9, 100), (3, 0, None)])
def test_the_moved_target_is_the_sentence_share_to_the_nearest_whole_number(clear, total, want):
    assert analyzer.moved_target(clear, total) == want


# --- Generate on the sample libraries (books and subtitles; ja + zh) ---------------------------------------------- #

@pytest.fixture
def library(project_root, request):
    language = request.param
    root = Path(os.environ["SURASURA_TEST_ROOT"])
    shutil.copytree(os.path.join(project_root, "samples", language), str(root / "data" / language))
    (root / "User Files" / language).mkdir(parents=True, exist_ok=True)
    (root / "results").mkdir()
    return root, language


def _generate(root, language, *flags, seen=None):
    results = root / "results"
    real = sentence_cover.Cover

    def keep(*a, **k):                  # the engine's own sets, for the oracle
        cover = real(*a, **k)
        if seen is not None:
            seen.append((a, cover))
        return cover
    with patch("app.analyzer.RESULTS_DIR", str(results)), \
         patch("app.analyzer.OUTPUT_CSV", str(results / "priority_learning_list.csv")), \
         patch("app.analyzer.OUTPUT_STATS", str(results / "file_statistics.txt")), \
         patch("app.analyzer.OUTPUT_PROGRESSIVE", str(results / "progressive_learning_list.csv")), \
         patch("app.sentence_cover.Cover", keep), \
         patch("sys.argv", ["analyzer.py", "--language", language, *flags]):
        return analyzer.main()


def _rows(root):
    path = root / "results" / "priority_learning_list.csv"
    if not path.exists():
        return []
    with open(path, encoding="utf-8-sig", newline="") as handle:
        return [(row["Word"], row["Reading"]) for row in csv.DictReader(handle)]


@pytest.mark.parametrize("order", ["priority", "content"])
@pytest.mark.parametrize("library", ["ja", "zh"], indirect=True)
def test_a_coverage_generate_lists_what_the_prototypes_loops_list_on_the_engines_own_sentences(library, order):
    # Why (red first: the token cut listed other rows): the rows written are exactly the oracle's, at 30 / 60 / 90 %;
    # the sets kept are *Known sentences*' (every unclear sentence: Σ sentences − Σ clear, each file in its place).
    root, language = library
    for target in (30, 60, 90):
        seen = []
        assert _generate(root, language, f"--target-coverage={target}", f"--coverage-order={order}", seen=seen) is None
        (sets, ks, keys, phrase, _np), _cover = seen[-1]
        assert len(sets.ends) == sum(k[0] - k[1] for k in ks) and len(sets.file_ends) == len(ks)
        want = _naive(sets, ks, keys, phrase, target, order == "content")
        listed = set(_rows(root))
        assert {k for k in listed if k not in {keys[i] for i, p in enumerate(phrase) if p}} == \
            {keys[i] for i in want}, f"{target} %"
        if order == "priority":
            assert _rows(root) == list(keys[:len(_rows(root))]), "by Score: the list's first rows, in its order"


@pytest.mark.parametrize("library", ["ja"], indirect=True)
def test_everything_known_lists_no_word_and_says_so(library, capsys):
    # Why (edge): every word the list could offer is known — 0 words, no crash; the run says which (met, or the rest
    # hold a word said once).
    root, language = library
    assert _generate(root, language, "--target-coverage=100") is None
    known = [{"dictForm": word, "knownStatus": "KNOWN"} for word, _reading in _rows(root)]
    (root / "User Files" / language / "KnownWord.json").write_text(json.dumps({"words": known}, ensure_ascii=False),
                                                                   encoding="utf-8")
    capsys.readouterr()
    assert _generate(root, language, "--target-coverage=80") is None
    said = capsys.readouterr().out
    assert len(_rows(root)) <= 1, "nothing left to learn but a word the known list can't name"
    assert "Goal Achieved" in said or "Could only reach" in said


def _old_plan(root, language, engine="3.0.26|schema39|rev63", target=90):
    """results/plan.json.gz as an older build left it: its header (the first line) is all the move reads."""
    with gzip.open(root / "results" / analyzer.PLAN_FILE, "wt", encoding="utf-8") as handle:
        handle.write(json.dumps({"format": 5, "language": language, "engine": engine, "target_coverage": target}) + "\n")


def _settings(root, **values):
    path = root / "settings.json"
    found = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
    found.update(values)
    path.write_text(json.dumps(found, ensure_ascii=False), encoding="utf-8")
    return path


@pytest.mark.parametrize("library", ["ja", "zh"], indirect=True)
def test_a_learner_on_the_word_target_is_moved_over_exactly_once(library, capsys):
    # Why (his 4: "move over exactly"): the first Generate by sentences finds the sentence % the old 85 % of words gave
    # (the word cut on the same rows), lists by it, saves it as the language's own target with a record for the note —
    # and never moves again, even when an older build writes a word plan once more.
    root, language = library
    path = _settings(root, strategy="coverage", target_coverage=85)
    _old_plan(root, language)
    seen = []
    assert _generate(root, language, "--target-coverage=80", "--coverage-order=priority", seen=seen) is None
    said = capsys.readouterr().out
    moved = re.search(r"Coverage % now counts sentences: 85% of words was (\d+)% of sentences", said)
    assert moved, said[-2000:]
    sentences = int(moved.group(1))
    saved = json.loads(path.read_text(encoding="utf-8"))
    assert saved["sentence_target_by_language"] == {language: sentences}
    assert saved["coverage_moved"] == {language: [85, sentences]}
    assert saved["target_coverage"] == 85, "the old key kept as it was, for an older build"
    (_sets, ks, keys, phrase, _np), cover = seen[-1]
    assert 1 <= sentences <= 100 and cover.total == sum(k[0] for k in ks)
    assert len([r for r in _rows(root) if r not in {keys[i] for i, p in enumerate(phrase) if p}]) == \
        len(_naive(_sets, ks, keys, phrase, sentences, False)), "listed by the moved target"
    _old_plan(root, language)                          # an older build ran again in between
    assert _generate(root, language, f"--target-coverage={sentences}", "--coverage-order=priority") is None
    assert "now counts sentences" not in capsys.readouterr().out
    assert json.loads(path.read_text(encoding="utf-8")) == saved, "never again"


@pytest.mark.parametrize("library", ["ja"], indirect=True)
@pytest.mark.parametrize("case", ["own-target", "level-plan", "new-plan", "level-chosen"])
def test_no_move_without_an_old_word_plan_on_coverage(library, case, capsys):
    # Why: a fresh pick of Coverage % (a Level plan before), a learner who set a sentence % already, a plan by
    # sentences, or a language not on Coverage % — the target as given, nothing saved.
    root, language = library
    path = _settings(root, strategy="level" if case == "level-chosen" else "coverage", target_coverage=85,
                     **({"sentence_target_by_language": {language: 70}} if case == "own-target" else {}))
    _old_plan(root, language, **({"target": 0} if case == "level-plan" else
                                 {"engine": "3.0.27|schema39|rev64"} if case == "new-plan" else {}))
    before = path.read_text(encoding="utf-8")
    assert _generate(root, language, "--target-coverage=80") is None
    assert "now counts sentences" not in capsys.readouterr().out
    assert path.read_text(encoding="utf-8") == before


@pytest.mark.parametrize("library", ["ja"], indirect=True)
def test_by_episode_the_progressive_list_learns_each_word_in_the_episode_that_took_it(library):
    # Why (his "the rest wait for later episodes"): the journey shows a word where the cut took it, never earlier.
    root, language = library
    seen = []
    assert _generate(root, language, "--target-coverage=90", "--coverage-order=content", seen=seen) is None
    (_sets, _ks, keys, _phrase, _np), cover = seen[-1]
    at = {keys[r]: f for r, f in cover.by_episode(90).at.items()}
    with open(root / "results" / "progressive_learning_list.csv", encoding="utf-8-sig", newline="") as handle:
        rows = list(csv.DictReader(handle))
    assert rows
    for row in rows:
        key = (row["Word"], row["Reading"])
        if key in at:
            assert int(row["Sequence"]) - 1 >= at[key], f"{key}: shown before the episode that took it"
