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


def test_the_move_run_is_signed_as_the_run_after_it_and_its_saved_keys_sign_nothing():
    # Why (red first: the window's Generate after a move re-ran the whole library): the move's args, re-signed with the
    # moved target and no move, are the args the next run signs; the keys the move saves are in no settings signature.
    def args(*flags, move=None):
        found = analyzer.parse_analysis_args(["--language=ja", *flags])
        found.coverage_move = move
        return found
    parts = lambda a, settings=None: analyzer.run_signature_parts("ja", [], a, settings=settings or {})   # noqa: E731
    for order in ("priority", "content"):
        moving = parts(args("--target-coverage=80", f"--coverage-order={order}", move=90))["args"]
        after = parts(args("--target-coverage=62", f"--coverage-order={order}"))["args"]
        assert moving != after and analyzer._moved_args(moving, 62) == after
    whole = lambda **keys: dict(settings_manager.DEFAULT_SETTINGS, **keys)       # noqa: E731 (a run's read: `loaded`)
    plain = parts(args("--target-coverage=62"), whole())["settings"]
    saved = whole(sentence_target=70, sentence_target_by_language={"ja": 62}, coverage_moved={"ja": [90, 62]})
    assert parts(args("--target-coverage=62"), saved)["settings"] == plain
    assert parts(args("--target-coverage=62"), whole(exclude_single=False))["settings"] != plain, "(the control)"


def test_the_move_is_open_once_per_language():
    assert settings_manager.coverage_move_open({}, "ja")
    assert not settings_manager.coverage_move_open({"sentence_target_by_language": {"ja": 70}}, "ja")
    assert not settings_manager.coverage_move_open({"coverage_moved": {"ja": [90, 63]}}, "ja")
    assert settings_manager.coverage_move_open({"coverage_moved": {"ja": [90, 63]}}, "zh")


@pytest.mark.parametrize("hand_edited", [None, "62", "abc", 0, 101, 62.5, True, [62]])
def test_a_hand_edited_target_that_is_no_target_leaves_the_move_open_and_the_move_writes_over_it(hand_edited):
    # Why (a review finding, red first: the save skipped any key present, the open check only None — so a null moved
    # again every run, and "abc" closed the move while the list read 80): what `sentence_target` can't read as a target
    # is none, to all three; a real target the learner set stays theirs.
    edited = {"sentence_target_by_language": {"ja": hand_edited}, "coverage_moved": {"ja": None}}
    assert settings_manager.coverage_move_open(edited, "ja")
    on_file = json.loads(json.dumps(edited))
    with patch("app.settings_manager.save_keys", lambda update: update(on_file)), \
         patch("app.settings_manager.flush_keys", lambda timeout=None: True):
        assert analyzer.save_coverage_move("ja", 90, 62)
    assert on_file["sentence_target_by_language"] == {"ja": 62} and on_file["coverage_moved"] == {"ja": [90, 62]}
    assert settings_manager.sentence_target(on_file, "ja") == 62 and not settings_manager.coverage_move_open(on_file, "ja")
    own = {"sentence_target_by_language": {"ja": 70}}
    with patch("app.settings_manager.save_keys", lambda update: update(own)), \
         patch("app.settings_manager.flush_keys", lambda timeout=None: True):
        assert analyzer.save_coverage_move("ja", 90, 62)
    assert own["sentence_target_by_language"] == {"ja": 70}, "a target the learner set meanwhile wins"


def test_the_move_is_saved_only_once_the_settings_are_written():
    # Why (a review finding): a write still queued when the wait ends is not saved — the run then signs nothing new.
    with patch("app.settings_manager.save_keys", lambda update: None), \
         patch("app.settings_manager.flush_keys", lambda timeout=None: False):
        assert analyzer.save_coverage_move("ja", 90, 62) is False


@pytest.mark.parametrize("clear,total,want", [(626, 1000, 62), (625, 1000, 62), (620, 1000, 62), (619, 1000, 61),
                                              (999, 1000, 99), (1, 3, 33), (2, 3, 66), (0, 9, 1), (9, 9, 100),
                                              (3, 0, None)])
def test_the_moved_target_rounds_the_sentence_share_down_so_a_met_target_stays_met(clear, total, want):
    # Why (the lead's call on s1's lean, 12-09: "exactly" never asks for more than the old target gave): 62.6 → 62, so
    # the new cut never needs a word the old list didn't hold; 1 at the least (the setting's range).
    assert analyzer.moved_target(clear, total) == want


def test_a_settings_export_carries_the_sentence_target_and_the_move_and_an_old_export_still_imports(tmp_path):
    # Why (robust: export / import): a learner's sentence % and the move's record travel to another PC (so it is not
    # moved again there); an export from 3.0.26 (the word keys only) still imports, its word keys kept for the move.
    from app.services import settings_io
    held = dict(settings_manager.DEFAULT_SETTINGS, strategy="coverage", sentence_target=75,
                sentence_target_by_language={"ja": 62, "zh": 69}, coverage_moved={"ja": [90, 62], "zh": [90, 69]})
    out = tmp_path / "設定.json"
    out.write_text(json.dumps(settings_io.build(held), ensure_ascii=False), encoding="utf-8")
    plan = settings_io.read(str(out), isdir=lambda p: True)
    assert plan.refused is None
    for key in ("sentence_target", "sentence_target_by_language", "coverage_moved"):
        assert plan.settings[key] == held[key], key
        assert key not in plan.dropped
    older = {k: v for k, v in held.items() if k not in ("sentence_target", "sentence_target_by_language",
                                                         "coverage_moved")}
    older.update(target_coverage=85, target_coverage_by_language={"zh": 95})
    out.write_text(json.dumps(dict(settings_io.build(older), version="3.0.26"), ensure_ascii=False), encoding="utf-8")
    plan = settings_io.read(str(out), isdir=lambda p: True)
    assert plan.refused is None and plan.settings["target_coverage"] == 85
    assert plan.settings["target_coverage_by_language"] == {"zh": 95}
    assert settings_manager.coverage_move_open(plan.settings, "ja") and settings_manager.coverage_move_open(
        plan.settings, "zh"), "nothing moved yet: the first Generate there moves it (from its own old plan)"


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
        else:       # (mutant M20) by episode, a phrase row is kept above the last word kept, as by Score
            last = max(want) if want else -1
            assert {k for k in listed if k in {keys[i] for i, p in enumerate(phrase) if p}} == \
                {keys[i] for i in range(last) if phrase[i]}, f"{target} %: phrase rows"


@pytest.mark.parametrize("order", ["priority", "content"])
@pytest.mark.parametrize("library", ["ja", "zh"], indirect=True)
def test_everything_known_lists_no_word_and_says_so(library, order, capsys):
    # Why (edge): every word the list could offer is known — 0 words, no crash, by Score and by episode; the run says
    # so (the analyzer's own line for an empty list, as at the base: no list is written then).
    root, language = library
    assert _generate(root, language, "--target-coverage=100") is None
    known = [{"dictForm": word, "knownStatus": "KNOWN"} for word, _reading in _rows(root)]
    (root / "User Files" / language / "KnownWord.json").write_text(json.dumps({"words": known}, ensure_ascii=False),
                                                                   encoding="utf-8")
    capsys.readouterr()
    seen = []
    assert _generate(root, language, "--target-coverage=80", f"--coverage-order={order}", seen=seen) is None
    said = capsys.readouterr().out
    assert "No unknown words found!" in said or "Goal Achieved" in said, said[-2000:]
    if seen:                                          # (a cut was asked: it kept no word)
        (_sets, _ks, keys, phrase, _np), cover = seen[-1]
        cut = cover.by_episode(80) if order == "content" else cover.by_score(80)
        assert [r for r in cut.rows if not phrase[r]] == []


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
    # Why (red first: the saved keys and the moved target changed the run's signature, so the window's next Generate —
    # its args from the saved settings — re-ran the whole library for the same list): the move run is signed as the
    # run after it, so that Generate reuses it.
    assert _generate(root, language, f"--target-coverage={sentences}", "--coverage-order=priority") is None
    assert "reusing existing results" in capsys.readouterr().out
    _old_plan(root, language)                          # an older build ran again in between
    assert _generate(root, language, f"--target-coverage={sentences}", "--coverage-order=priority") is None
    assert "now counts sentences" not in capsys.readouterr().out
    assert json.loads(path.read_text(encoding="utf-8")) == saved, "never again"


@pytest.mark.parametrize("library", ["ja", "zh"], indirect=True)
@pytest.mark.parametrize("order", ["priority", "content"])
def test_a_met_word_target_moves_to_a_sentence_target_met_with_no_new_word(library, order, capsys):
    # Why (the lead's call, red first: half up asked a met learner for a few words): a learner whose 50 % of words was
    # already met (everything known but the list's last three words) moves to the sentence share they have now, rounded
    # down — the list stays empty, by Score and by episode.
    root, language = library
    assert _generate(root, language, "--target-coverage=100") is None
    rows = _rows(root)
    assert len(rows) > 3
    known = [{"dictForm": word, "knownStatus": "KNOWN"} for word, _reading in rows[:-3]]
    (root / "User Files" / language / "KnownWord.json").write_text(json.dumps({"words": known}, ensure_ascii=False),
                                                                   encoding="utf-8")
    _settings(root, strategy="coverage", target_coverage=50)
    _old_plan(root, language, target=50)
    capsys.readouterr()
    seen = []
    assert _generate(root, language, "--target-coverage=80", f"--coverage-order={order}", seen=seen) is None
    said = capsys.readouterr().out
    moved = re.search(r"Coverage % now counts sentences: 50% of words was (\d+)% of sentences", said)
    assert moved, said[-2000:]
    (_sets, ks, keys, phrase, _np), cover = seen[-1]
    assert int(moved.group(1)) == cover.clear * 100 // cover.total, "the share before the list, rounded down"
    assert [r for r in _rows(root) if r not in {keys[i] for i, p in enumerate(phrase) if p}] == [], "no new word"


@pytest.mark.parametrize("library", ["ja"], indirect=True)
@pytest.mark.parametrize("revision", [64, 65])
def test_a_word_plan_from_the_revisions_just_before_is_still_moved(library, revision, capsys):
    # Why: the number Coverage % by sentences took moved at train 132's fold (64 → 66) — a plan written by a build
    # between (KOTOBA-B's 64, KOTOBA-ROWBREAK's 65) still counted words, so its learner is moved over all the same.
    root, language = library
    _settings(root, strategy="coverage", target_coverage=85)
    _old_plan(root, language, engine=f"3.0.27|schema40|rev{revision}")
    assert _generate(root, language, "--target-coverage=80") is None
    assert "Coverage % now counts sentences: 85% of words was" in capsys.readouterr().out


@pytest.mark.parametrize("library", ["ja"], indirect=True)
@pytest.mark.parametrize("case", ["own-target", "level-plan", "new-plan", "level-chosen", "other-language-plan"])
def test_no_move_without_an_old_word_plan_on_coverage(library, case, capsys):
    # Why: a fresh pick of Coverage % (a Level plan before), a learner who set a sentence % already, a plan by
    # sentences, or a language not on Coverage % — the target as given, nothing saved.
    root, language = library
    path = _settings(root, strategy="level" if case == "level-chosen" else "coverage", target_coverage=85,
                     **({"sentence_target_by_language": {language: 70}} if case == "own-target" else {}))
    # (mutant M13) results/ holds one language's run: another language's word plan moves nothing here
    _old_plan(root, "zh" if case == "other-language-plan" else language,
              **({"target": 0} if case == "level-plan"
                 else {"engine": f"3.0.27|schema40|rev{analyzer.COVERAGE_SENTENCES_REV}"} if case == "new-plan" else {}))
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


# --- the window's half of the move: the Generate's end reads the saved move, the note shows once per language -------- #
class _Settings:
    """`Services.settings` as `_coverage_moved` reads it: the copy in memory, and the file read again."""

    def __init__(self, held, on_file):
        self.held, self.on_file, self.reloads = held, on_file, 0

    def get(self):
        return self.held

    def reload(self):
        self.reloads += 1
        return self.on_file


@pytest.mark.parametrize("case, held, on_file, outcome, told", [
    ("moved", {"strategy": "coverage"}, {"coverage_moved": {"ja": [90, 69]}}, "current", [("ja", 90, 69)]),
    ("a failed run", {"strategy": "coverage"}, {"coverage_moved": {"ja": [90, 69]}}, "failed", []),
    ("the level", {"strategy": "freq"}, {"coverage_moved": {"ja": [90, 69]}}, "current", []),
    ("moved before", {"strategy": "coverage", "coverage_moved": {"ja": [90, 69]}}, {}, "current", []),
    ("own target", {"strategy": "coverage", "sentence_target_by_language": {"ja": 85}}, {}, "current", []),
    ("nothing saved", {"strategy": "coverage"}, {"coverage_moved": {"zh": [90, 70]}}, "current", []),
    ("hand-edited", {"strategy": "coverage"}, {"coverage_moved": {"ja": "90→69"}}, "current", []),
])
def test_the_window_hears_a_move_once_the_file_holds_it_and_only_after_a_finished_coverage_run(
        case, held, on_file, outcome, told):
    """`shell.Services._coverage_moved` (a Generate's thread): the analyzer saved the move in settings.json itself; the
    window's copy in memory is read again (every later Generate's args come from it) and the note told, only when the
    run finished, the language is on Coverage %, its move was open, and the file says what it became."""
    pytest.importorskip("PyQt6")
    from types import SimpleNamespace

    from app.qt import shell
    heard = []
    services = SimpleNamespace(settings=_Settings(held, on_file), coverage_heard=[lambda *v: heard.append(v)])
    shell.Services._coverage_moved(services, SimpleNamespace(language="ja"), outcome)
    assert heard == told, case
    # (the file is read only when the move was open after a finished Coverage % run: never on every Generate)
    assert services.settings.reloads == (1 if case in ("moved", "nothing saved", "hand-edited") else 0), case


def test_the_one_time_note_says_both_numbers_once_per_language_never_per_library():
    """`Hints.coverage_moved`: the move happens once per language (settings.json's `coverage_moved`), so its note is
    kept per language, not per library — and says the word % and the sentence % it became."""
    pytest.importorskip("PyQt6")
    from types import SimpleNamespace

    from app.qt import hints as hints_module
    from app.qt import strings
    settings = {"hints_seen": []}
    shown = []
    win = SimpleNamespace(
        services=SimpleNamespace(settings=SimpleNamespace(get=lambda: settings, set=settings.update), setup_open=None),
        toasts=SimpleNamespace(dragging=False, alive=False, show=lambda text, **_k: shown.append(text)),
        moves=SimpleNamespace(reader=SimpleNamespace(store_id=lambda: "lib1")), isMinimized=lambda: False)
    now = [0.0]
    h = hints_module.Hints(win, clock=lambda: now[0])
    h.coverage_moved("ja", 90, 69)
    assert shown == [strings.HINT_COVERAGE_MOVED.format(words=90, sentences=69)]
    assert "90% of words" in shown[0] and "69% of sentences" in shown[0]
    now[0] += hints_module.GAP_S + 1
    win.moves.reader.store_id = lambda: "lib2"                   # another library: the same language, moved already
    h2 = hints_module.Hints(win, clock=lambda: now[0])
    h2.coverage_moved("ja", 90, 69)
    assert len(shown) == 1
    h2.coverage_moved("zh", 90, 70)                              # the other language's own move: its own note
    assert len(shown) == 2 and "70% of sentences" in shown[1]


def _progressive(root):
    """results/progressive_learning_list.csv as written: (its header, its rows' words), or None when there is none."""
    path = root / "results" / "progressive_learning_list.csv"
    if not path.exists():
        return None
    with open(path, encoding="utf-8-sig", newline="") as handle:
        reader = csv.reader(handle)
        head = next(reader, [])
        return head, [row[head.index("Word")] for row in reader if row]


@pytest.mark.parametrize("order", ["priority", "content"])
@pytest.mark.parametrize("library", ["ja", "zh"], indirect=True)
def test_a_met_target_writes_an_empty_journey_never_the_last_generates(library, order):
    # Why (COVERAGE-SPEED D; red first: the file was left as the run before wrote it): a Generate whose sentence target
    # is already met lists no word, and its journey (the rows handed to it in the run, else this file) and every
    # reader of the progressive list (Junban, Connect, surasura-cli) must read that — no words — never the words an
    # earlier Generate listed. The empty list keeps the progressive list's own header.
    root, language = library
    assert _generate(root, language, "--target-coverage=20", f"--coverage-order={order}") is None
    head, words = _progressive(root)
    learned = _rows(root)
    assert words and learned, "20 %: words to learn, and a journey with them"
    assert [c for c in head if not c.startswith(("Context ", "Src "))] == list(analyzer.PROGRESSIVE_HEAD), \
        "the empty list's header is a written one's, but the sentences"
    known = [{"dictForm": word, "knownStatus": "KNOWN"} for word, _reading in learned]
    (root / "User Files" / language / "KnownWord.json").write_text(json.dumps({"words": known}, ensure_ascii=False),
                                                                   encoding="utf-8")
    assert _generate(root, language, "--target-coverage=20", f"--coverage-order={order}") is None
    assert _rows(root) == [], "those words known: 20 % is met before any word"
    assert _progressive(root) == (list(analyzer.PROGRESSIVE_HEAD), []), "the journey's list: written, empty"
    from app import journey_render
    assert journey_render._records(str(root / "results" / "progressive_learning_list.csv")) == [], \
        "the page drawn from the file reads no words"
