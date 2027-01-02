"""Generate's walk on arrays (`app/walk_core.py`, GENERATE-5X) writes what the walk a word at a time writes.

What these prove:
  - a whole Generate with the core on and off leaves the same bytes in every file of results/ (the page's time stamp
    aside) — Japanese and Chinese; every word listed, one-character words too; *Only i+1* with the audio example;
    Coverage % by priority and by episode; a finished show; a file the learner skips songs in — and the core did run;
  - the pieces it is made of: the kept words' lines packed many at a time are the lines packed one at a time, and a
    plain frequency list read a column at a time is the list the csv reader reads.

What a difference would cost a learner: a word missing from the list, another order, or another sentence on a card —
only because the run was faster.
"""
import gzip
import os
import re
import subprocess
import sys

import pytest

from app import analyzer, walk_native
from tests import plan_file_cases as cases

RUN = """
import sys
from app import analyzer, walk_core, walk_native
mode = sys.argv.pop(1)
walk_core.ON = mode != "off"
if mode == "python":
    walk_native._held[:] = [None]
batches = walk_core.Core.batches
def said(self, *args, **more):
    print("THE CORE RAN")
    return batches(self, *args, **more)
walk_core.Core.batches = said
analyzer.main()
"""


def _run(root, case, core, args):
    language = cases.ALL_CASES[case][0]
    env = cases.child_env(root)
    env.update(SURASURA_SENTENCE_TABLE="2", SURASURA_FORCE_RUN="1")
    p = subprocess.run([sys.executable, "-c", RUN, core, f"--language={language}", "--static", "--no-open"]
                       + cases.ALL_CASES[case][3] + list(args), cwd=cases.REPO, env=env, capture_output=True,
                       text=True, encoding="utf-8", errors="replace")
    assert p.returncode == 0, (p.stdout + p.stderr)[-3000:]
    return p.stdout + p.stderr


def _outputs(root):
    """{file: bytes} of results/, unpacked, the page's own time taken out."""
    out, results = {}, os.path.join(root, "results")
    for folder, _dirs, files in os.walk(results):
        for name in files:
            path = os.path.join(folder, name)
            with open(path, "rb") as f:
                data = f.read()
            if name.endswith(".gz"):
                data = gzip.decompress(data)
            if name.endswith(".html"):
                data = re.sub(rb"\d{4}-\d\d-\d\d[ T]\d\d:\d\d(:\d\d)?|\b\d{10,13}\b", b"<time>", data)
            out[os.path.relpath(path, results)] = data
    return out


FINISH = """
import sys
from app import library_store, path_utils
language = sys.argv[1]
data, files = path_utils.get_data_path(language), path_utils.get_user_files_path(language)
with library_store.open_store(language, data, files) as db:
    assert db.finish(db.ids("now")[:1]) is not None
    assert len(db.ids("graduated")) == 1
"""


WAYS = {
    "every word": ("every-ja", [], False),
    "one-character words": ("every-ja-singles", [], False),
    "shipped lists ja": ("rp2-ja", ["--only-i-plus-one", "--ensure-audio-example"], False),
    "shipped lists zh": ("rp2-zh", ["--only-i-plus-one"], False),
    "coverage ja": ("rp2-ja", ["--target-coverage", "80"], False),
    "coverage by episode ja": ("rp2-ja", ["--target-coverage", "60", "--coverage-order", "content"], False),
    "coverage zh": ("rp2-zh", ["--target-coverage", "80"], False),
    "finished ja": ("rp2-ja", ["--max-contexts", "5"], True),
    "finished zh": ("rp2-zh", [], True),
    "traditional zh": ("samples-zh", ["--zh-script", "t"], False),
}


@pytest.mark.parametrize("way", WAYS)
def test_a_generate_with_the_core_writes_every_file_as_the_walk_a_word_at_a_time(tmp_path, way):
    # why: the core is the same walk by another road; one byte off is another word, order or sentence for the learner
    case, args, finished = WAYS[way]
    root = str(tmp_path / "lib")
    cases.build(root, case)
    _run(root, case, "off", args)                   # (the first run reads every file into the store)
    if finished:
        subprocess.run([sys.executable, "-c", FINISH, cases.ALL_CASES[case][0]], cwd=cases.REPO,
                       env=cases.child_env(root), check=True)
    said = _run(root, case, "off", args)
    assert "THE CORE RAN" not in said
    before = _outputs(root)
    # (in Python, then with the compiled half where it is built)
    for core in ("python", "on") if walk_native.library() is not None else ("python",):
        # (the finished show's own walk goes through it too)
        assert _run(root, case, core, args).count("THE CORE RAN") == 1 + finished
        after = _outputs(root)
        assert sorted(after) == sorted(before) and len(before) >= 8
        assert [name for name in before if before[name] != after[name]] == [], core


@pytest.mark.parametrize("text", [
    "Word,Rank\nの,1\nする,2\nの,3\n",                         # a word twice: its last rank
    "Word,Rank\r\nの,1\r\n食べる,2",                           # CRLF, no line end at the end
    "Word,Form,Rank\nの,の,1\n食べる,たべる,2\n",               # another column between
    "Rank,Word\n1,的\n2,了\n",
    "Word,Rank\n\"は,が\",1\nの,2\n",                          # quoted
    "Word,Rank\nの,1\n\nする,2\n",                             # an empty line
    "Word,Rank\nの,1,x\nする,2\n",                             # a field too many
    "Word,Rank\nの\nする,2\n",                                 # one too few
    "Word,Rank\nの,1,\n,する,2\n",                             # the same number of fields, in the wrong rows
    "Word,Rank\nの,一\nする,2\n",                              # no number
    "Word,Rank\nの\u2028,1\nする,2\n",                         # a line end only splitlines knows
    "Word,Rank\n", "Word\nの\n", "", "Lemma,Rank\nの,1\n",
])
def test_a_plain_frequency_list_split_at_once_is_the_list_the_csv_reader_reads(text):
    # why: the tiers and the young words' weights come from these lists; a row read off by one field moves every rank
    columns = analyzer._two_columns(text)
    if columns is None:
        return                                      # (read by the csv reader, as before)
    split = analyzer._plain_frequency_list((), "asis", columns)
    read = analyzer._plain_frequency_list(text.splitlines(), "asis")
    assert split == read and list(split or ()) == list(read or ())


def test_the_shipped_frequency_list_is_split_at_once():
    # why: the split is there for these files; a list it quietly refused would only be slow, so nothing would say it
    text = cases._shipped("ja", "frequency_list_ja_global50k.csv").decode("utf-8-sig")
    columns = analyzer._two_columns(text)
    assert columns is not None and len(columns[0]) == len(columns[1]) > 40_000


class _Walk:
    """What `walk_core.FilesRead` reads of the walk: its words, numbered."""

    def __init__(self, keys):
        import numpy
        self.np, self.keys, self._kids = numpy, list(keys), {key: k for k, key in enumerate(keys)}


@pytest.mark.parametrize("language", ["ja", "zh"])
def test_the_progressive_pass_on_arrays_is_the_pass_file_by_file(language):
    # why: a word is new in one file and known in every later one; the arrays work that file out for every word at
    # once, and a word put in the wrong file is learned in the wrong episode. Real words, in made-up files that hold
    # each case many times over: another reading of a lemma, a piece, a phrase's use, a rare compound's part, a set
    # phrase that is a word of the list too, an empty file
    import random
    from app import plan_rules, walk_core
    from app.path_utils import list_reader
    text = cases._shipped("ja", "frequency_list_ja_global50k.csv").decode("utf-8-sig")
    lemmas = [row["Word"] for _n, row in zip(range(70), list_reader(text.splitlines()))]
    if language == "zh":
        lemmas = sorted(set(cases._rp2("zh")[0][2]))[:70]
    for seed in range(60):
        rng = random.Random(seed)
        keys = [(w, r) for w in lemmas for r in (("", "ヨミ") if rng.random() < .3 else ("",))]
        phrases = [(w + "する", "") for w in lemmas[:6]] + rng.sample(keys, 2)
        walk = _Walk(keys)
        known = set(rng.sample(keys, 12))
        known_lemmas = {key[0] for key in known if rng.random() < .8}
        fixed = walk.np.array([key in known or key[0] in known_lemmas for key in keys])
        listed = frozenset(key for key in keys + phrases if rng.random() < .6)
        rank = {key: rng.randrange(9) for key in listed}
        read = walk_core.FilesRead(walk, fixed, {}, set())
        plain, asked = [], []
        for _file in range(rng.choice((0, 1, 25))):
            words = rng.sample(range(len(keys)), rng.choice((0, 3, 12)))
            uses = {k: rng.randint(1, 5) for k in words}
            pieces = {keys[k]: rng.randint(1, uses[k]) for k in words if not fixed[k] and rng.random() < .15}
            bound = {keys[k]: rng.randint(1, uses[k]) for k in words if rng.random() < .2}
            credits = [(key, 1) for key in rng.sample(keys + phrases, 2) if rng.random() < .3]
            said = [(key, rng.randint(1, 3)) for key in rng.sample(phrases, 2) if rng.random() < .4]
            total, baseline, fresh = sum(uses.values()), 0, ([], [], [])
            for k in words:
                key, n = keys[k], uses[k]
                if fixed[k]:
                    baseline += n
                    continue
                baseline, n = baseline + pieces.get(key, 0), n - pieces.get(key, 0)
                if n > 0:
                    for column, value in zip(fresh, (key, n, bound.get(key, 0))):
                        column.append(value)
            plain.append((total, baseline, fresh, (), credits, said))
            asked.append(((walk.np.array(words, "int64"), walk.np.array([uses[k] for k in words], "int64")), pieces,
                          bound, credits, said))
        assert [(one[0][0], one[0][1], one[1]) for one in read.read(asked)] == [
            (total, baseline, len(fresh[0])) for total, baseline, fresh, *_rest in plain]
        for keep in (listed, frozenset(key for key in listed if rng.random() < .7)):    # (*Only i+1*'s next round)
            want = list(plan_rules.progressive_pass(plain, set(known), set(known_lemmas), lambda key: key[0],
                                                    keep.__contains__, rank.__getitem__))
            assert read.rounds(known, known_lemmas, keep, rank) == want, seed
