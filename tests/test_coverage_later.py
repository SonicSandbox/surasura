"""Coverage %'s lines packed after the cut (COVERAGE-SPEED C, 3.0.27; `sentence_table.Later`).
A Coverage % Generate offers ~3.4× the lines a Level one does (its floor is 2 uses) and its cut keeps only some rows
(none, a target already met): the walk records each sentence once and only the kept rows' lines are packed, after the
cut. What these prove:
  - `Later` packs exactly what the walk packed for the rows it keeps — every column, co-word and phrase, the first
    line a file alone over *Never longer than*, the OVER mark — from real ja + zh lines, in one process and with the
    workers' answers (`Cores`, one question a sentence); every phrase line; nothing for a row past the cut;
  - a worker's one question a sentence answers what one question a word answers;
  - a Generate: every results/ file the same bytes as today's path but the table (the page's render stamp blanked);
    each kept row's lines the same, none past the cut; ja + zh, one process and workers, a partial cut and a met one.
What a wrong answer would cost a learner: a card's sentence chosen from lines the walk never offered, or a word past
the cut that Connect can no longer find a sentence for.
"""
import csv
import os

import numpy as np
import pytest

from app import plan_rules
from app import sentence_table as st
from tests.test_sentence_table_speed import _content, _lines


# --------------------------------------------------------------------------- #
# 1. Later packs the walk's lines for the kept rows
# --------------------------------------------------------------------------- #
FILE_LINES = 9          # the real lines cut into files of 9 (the first-line rule is a file's)
N_FILES = 1000         # the table's sources (more than the files the lines make)


def _rows(lines):
    from collections import Counter
    said = Counter(k for _text, tokens in lines for k in {(t[0], t[1]) for t in tokens})
    return sorted(k for k, n in said.items() if n >= 2)


def _walk(language, lines, keys, kept=None, later=False, cores=False):
    """The walk's side over real lines (files of FILE_LINES), as analyzer.main offers them: a set phrase's line first
    (on every fourth line), then the line's words — packed now (`later` False: today's, `kept` the rows past the cut
    left out as `replay` leaves them) or recorded and replayed (`Later`, one process or `Cores` answering)."""
    p = st.Packer()
    rec = st.Later(p) if later else None
    core = None
    if cores:
        files = [lines[i:i + FILE_LINES] for i in range(0, len(lines), FILE_LINES)]
        core = st.Cores(None)       # no pool: every file answered by the walk's side (`numbers_of`, as a worker does)
        core.reads(lambda path: (files[int(path)], None), language, frozenset())
    last = {}
    for number, (text, tokens) in enumerate(lines):
        seq, at = divmod(number, FILE_LINES)
        if core is not None and at == 0:
            core.file(str(seq), rec)
        words = core.line(text, tokens, at) if core is not None else st.LineWords(tokens, text, language)
        unknown = {(t[0], t[1]) for t in tokens} - set(keys[:3])
        phrases = (number % 3,) * (number % 2)
        over = len(text) > 40
        hashed = plan_rules.text_hash_of(text)
        if number % 4 == 0 and len(tokens) >= 2:
            if rec is not None:
                rec.span(number % 5, seq, at, len(text), hashed, unknown, phrases, over, words, 0, 2)
            else:
                p.add(number % 5, seq, at, len(text), hashed, unknown, phrases, *words.of_span(0, 2), over=over)
        here = [k for k in dict.fromkeys((t[0], t[1]) for t in tokens) if k in keys]
        if rec is not None:
            if here:
                rec.words(seq if number % 11 else -1, seq, at, len(text), hashed, unknown, phrases, over, here, words)
            continue
        for key in here:
            first = number % 11 == 0 or last.get(key) != seq      # (every 11th line a Finished file's: no rule)
            if number % 11:
                last[key] = seq
            if (not over or first) and (kept is None or key in kept):
                p.add(key, seq, at, len(text), hashed, unknown, phrases, *words.of_word(key), over=over)
    if core is not None:
        core.settle(rec)
    if rec is not None:
        rec.replay(keys if kept is None else kept)
    return p


def _finished(p, keys, language, path):
    row = {k: i for i, k in enumerate(keys)}
    clauses = (lambda k: plan_rules.TRUE if k in keys[:3] else ((row[k],),) if k in row else plan_rules.FALSE)
    tab = p.finish(keys, row.get, clauses, lambda k: row.get(k, -1), lambda k: k, lambda i: i if i < 3 else None,
                   [[f"show/{n}.srt", "subtitle", None] for n in range(N_FILES)],
                   {"engine": "e67", "run_signature": "sig", "language": language}, places=list(range(len(keys))))
    tab.write(str(path))
    return _content(str(path))


@pytest.mark.parametrize("language", ["ja", "zh"])
@pytest.mark.parametrize("cores", [False, True], ids=["one process", "workers"])
def test_later_packs_what_the_walk_packs_for_the_rows_it_keeps(language, cores, tmp_path):
    # why: C keeps a run's lists byte for byte only if the kept rows' lines are the walk's own — every column, co-word,
    # phrase, OVER mark and the first-line rule over the cap; real lines, one process and the workers' answers
    lines = _lines(language)
    keys = _rows(lines)
    assert len(lines) > 100 and len(keys) > 50 and len(lines) < N_FILES * FILE_LINES
    for name, kept in (("every row", None), ("every other row", set(keys[::2])), ("the cut keeps none", set())):
        want = _finished(_walk(language, lines, keys, kept), keys, language, tmp_path / f"want-{len(kept or keys)}")
        got = _finished(_walk(language, lines, keys, kept, later=True, cores=cores), keys, language,
                        tmp_path / f"got-{len(kept or keys)}")
        assert got == want, name


def test_over_the_cap_only_a_words_first_line_in_each_file_is_packed_and_marked():
    # why: the walk's rule, now the replay's — a long line is kept only as a word's first in its file (with OVER),
    # never a later one there; a short line always; a Finished file's (no rule: -1) always (M8-M11's ground)
    neko, inu = ("猫", "ねこ"), ("犬", "いぬ")
    p = st.Packer()
    rec = st.Later(p)

    class Two:
        def of_word(self, key):
            return 3, 1
    for seq, number, over in ((0, 0, True), (0, 1, True), (0, 2, False), (1, 0, True), (1, 1, True), (-1, 5, True)):
        rec.words(seq, max(seq, 0), number, 60 if over else 20, number + 7, {neko, inu}, (), over, [neko, inu], Two())
    rec.replay({neko})
    lines = [st._LINE.unpack_from(p._lines, i * st._LINE.size) for i in range(len(p))]
    assert [(p._keys[w], src, number, marks) for w, src, number, _c, _n, _p, _h, marks, _b, _s in lines] == [
        (neko, 0, 0, st.OVER), (neko, 0, 2, 0), (neko, 1, 0, st.OVER), (neko, 0, 5, st.OVER)]
    assert all(line[8:] == (3, 1) for line in lines)
    rec.replay({neko, inu})
    assert len(p) == 4, "a second finish of the same walk packs nothing again"


def test_answers_that_are_not_the_records_fail_the_table_never_the_run():
    # why: a worker's answers short of the records would shift every line's numbers onto the next word's
    p = st.Packer()
    rec = st.Later(p)
    rec._keys.append(0)
    rec._add(0, 0, 0, 5, 1, set(), (), 0)
    rec.fill(0, b"\x01\x02\x03\x04")
    with pytest.raises(ValueError):
        rec.replay({("猫", "ねこ")})


# --------------------------------------------------------------------------- #
# 2. A worker's one question a sentence
# --------------------------------------------------------------------------- #
@pytest.mark.parametrize("language", ["ja", "zh"])
def test_one_question_a_sentence_answers_what_one_question_a_word_answers(language):
    # why: the workers now hear a sentence's words in one question (Later): two numbers a word, in the asked order
    lines = _lines(language)
    one, each = [], []
    for no, (text, tokens) in enumerate(lines):
        words = list(dict.fromkeys((t[0], t[1]) for t in tokens))[::-1]
        one.append((no, len(tokens), len(text), words))
        each += [(no, len(tokens), len(text), key) for key in words]
    got = st.numbers_of(lines, None, one, language)
    assert got is not None and len(got) == 2 * len(each)
    assert got == st.numbers_of(lines, None, each, language)


# --------------------------------------------------------------------------- #
# 3. Connect asks a word past the cut: the library search, as a word under the floor
# --------------------------------------------------------------------------- #
@pytest.mark.parametrize("places, left_out", [((0, -1), True), ((0, 1), False)],
                         ids=["off the list", "on the list"])
def test_a_row_with_no_line_is_left_out_only_when_it_is_off_the_list(places, left_out, tmp_path):
    # why: past the cut a row keeps no line (C) — the score must leave it to the caller's library search, as it does a
    # word under the floor; a listed row with no usable line still answers [] (the pinned rule: no library search)
    from tests.test_sentence_score import FEST, FESTIVAL, LENGTH, Library, L
    from app import sentence_score as SS
    sign = ("看板", "かんばん")
    lib = Library(tmp_path)
    tab = lib.table([FEST[0], sign], [("ep01", [FESTIVAL])], lambda f, n, t: L(0, f, n, t, "文化祭"))
    tab.head["places"] = list(places)
    for whole in (False, True):
        got = SS.choose("ja", [FEST[0], sign], moment=lib.moment(), length=LENGTH, table=tab, shown=tab.shown(),
                        whole=whole)
        assert [l.text for l in got[FEST[0]]] == [FESTIVAL]
        if left_out and not whole:
            assert sign not in got
        else:
            assert got[sign] == [], "the redraw (whole) and a listed row: [] as before"


def test_best_mining_finds_a_word_past_the_cut_by_the_library_search(monkeypatch):
    # why: Connect's Best (runner / Swap / remake all ask `sentences.choose`) took the score's [] as "no sentence" — a
    # word past a Coverage % cut would get none; now it gets the library search's line, as a Level word under its floor
    from tests.connect.test_e_connect_score import FEST, FESTIVAL, World, _texts
    from tests.connect.test_kantan_sd_dial import EASY, _key, _lemmas
    from tests.connect.test_kantan_sd_dial import _library as indexed
    from tests.test_sentence_score import L
    from app import sentence_score as SS
    from app.connect import sentences
    (new,) = indexed("ja", {"新着第01話.txt": [EASY]}, known=_lemmas(EASY) - {"冒険"})
    w = World(monkeypatch)
    monkeypatch.setattr(sentences, "_library", lambda language, store=None, ai=False, only=None, scored=False: {})
    key = _key(EASY, "冒険")
    w.table(FEST, [("ep01", [FESTIVAL])], "文化祭")
    tab = w.lib.table([FEST, key], [("ep01", [FESTIVAL])],
                      lambda f, n, t: L(0, f, n, t, "文化祭") if "文化祭" in t else None, folder="HighPriority/show")
    tab.head["places"] = [0, -1]                # the word past the cut: a row, no line, off the list
    monkeypatch.setattr(SS, "_table", lambda language: tab)
    got = sentences.choose("ja", [key, FEST], here=new, dial=sentences.BEST, files=[new], young={})
    assert _texts(got[key]) == [EASY] and got[key][0].cost is None, "the library search's line"


# --------------------------------------------------------------------------- #
# 4. A Generate: the same results/ but the table; kept rows' lines the same, none past the cut
# --------------------------------------------------------------------------- #
# Today's path in the Generate's process: `sentence_table.Later` gives no recorder, so every line is packed as the
# walk meets it (as before C)
_TODAY = """
import importlib.machinery, sys
class _Today:
    def find_spec(self, name, path=None, target=None):
        if name != "app.sentence_table":
            return None
        spec = importlib.machinery.PathFinder.find_spec(name, path)
        run = spec.loader.exec_module
        def exec_module(module):
            run(module)
            module.Later = lambda packer: None
        spec.loader.exec_module = exec_module
        return spec
sys.meta_path.insert(0, _Today())
"""


def _generate(language, target, today, spy, *extra):
    from tests import services_helpers as h
    from tests.test_services_progress import _analyzer
    env = {"SURASURA_SENTENCE_TABLE": "2", "PYTHONHASHSEED": "0", "SURASURA_FORCE_RUN": "1"}
    if today:
        env["PYTHONPATH"] = str(spy) + os.pathsep + h.PROJECT_ROOT
    proc = _analyzer(language, f"--target-coverage={target}", "--coverage-order=priority", *extra, env=env)
    log = proc.stdout.decode("utf-8", "replace")
    assert proc.returncode == 0, log[-3000:]
    return log


def _blocks(path):
    """{(word, reading): (its columns, its co-words as formulas, its phrases)} of every row with lines."""
    tab = st.open_table(path)
    own, n_clauses, n_rows, flat = tab.formulas()
    formulas, c_at, r_at = [], 0, 0
    for c in range(len(own)):
        clauses = []
        for _ in range(int(n_clauses[c])):
            n = int(n_rows[c_at])
            clauses.append(tuple(flat[r_at:r_at + n].tolist()))
            r_at, c_at = r_at + n, c_at + 1
        formulas.append((int(own[c]), tuple(clauses)))
    rows = tab.rows()
    blocks = tab.blocks(list(rows.values()))
    return {key: (tuple((name, cols[name].tolist()) for name, _t in st.COLUMNS),
                  [formulas[c] for c in cow.tolist()], phr.tolist())
            for key, k in rows.items() for cols, cow, phr in [blocks[k]]}


def _learned(results):
    with open(os.path.join(results, "progressive_learning_list.csv"), encoding="utf-8-sig", newline="") as f:
        return {(r["Word"], r["Reading"]) for r in csv.DictReader(f)}


@pytest.mark.parametrize("language, workers, target, extra", [
    ("ja", 0, 10, ()), ("zh", 0, 10, ()), ("ja", 2, 10, ()), ("ja", 0, 1, ()), ("zh", 0, 1, ()),
    ("ja", 0, 10, ("--only-i-plus-one",))],
    ids=["ja cut", "zh cut", "ja cut, workers", "ja first words", "zh first words", "ja only i+1: today's path"])
def test_a_coverage_generate_writes_today_s_results_and_the_kept_rows_lines_alone(language, workers, target, extra,
                                                                                  tmp_path, monkeypatch):
    # why: C's promise — every list, the journey and the plan the same bytes; the table keeps each kept row's lines
    # exactly as the walk offered them and no line past the cut; the switch back (`Later` gives None) is today's path
    from tests import services_helpers as h
    from tests.test_generate_finished import _shows
    from tests.test_services_progress import _outputs
    monkeypatch.delenv("SURASURA_SENTENCE_TABLE", raising=False)
    store, _paths, ids = _shows(language, names=(language == "ja"))
    assert store.finish([ids["A1"], ids["A2"]]) is not None   # the Finished pass offers lines too
    store.close()
    h.write_settings({"target_language": language, "anki_connect_url": "http://127.0.0.1:9",
                      "index_pool_workers": workers})
    spy = tmp_path / "spy"
    spy.mkdir()
    (spy / "sitecustomize.py").write_text(_TODAY, encoding="utf-8")
    results = os.path.join(h.root(), "results")
    table = os.path.join(results, st.TABLE_FILE)
    log = _generate(language, target, True, spy, *extra)
    assert ("lines' words in 2 processes" in log) == bool(workers)
    want, want_rows = _outputs(), _blocks(table)
    log = _generate(language, target, False, spy, *extra)
    got, got_rows = _outputs(), _blocks(table)
    assert sorted(got) == sorted(want)
    if extra:
        # *Only i+1*: its rounds may list a word past the first cut — C never runs there; every file today's, the table too
        assert [name for name in want if want[name] != got[name]] == [] and got_rows == want_rows
        return
    assert [name for name in want if want[name] != got[name]] == [st.TABLE_FILE]
    learned = _learned(results)
    words = [key for key in want_rows if key in learned]
    # (the seeded library is 0 % clear and reaches ~40 % only with every word: 10 % and 1 % cut it; a met target —
    # no word kept — is `replay`'s empty cut above and D's tests)
    assert words, "the cut keeps words with lines"
    assert set(got_rows) - set(want_rows) == set(), "no row has lines it didn't have"
    past = [key for key in want_rows if key not in got_rows]
    assert past, "rows past the cut lose their lines"
    assert not set(past) & learned, "a kept word keeps its lines"
    for key in got_rows:
        assert got_rows[key] == want_rows[key], key
