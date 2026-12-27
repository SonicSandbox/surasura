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

from app import analyzer
from tests import plan_file_cases as cases

RUN = """
import sys
from app import analyzer, walk_core
walk_core.ON = sys.argv.pop(1) == "on"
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
    # (the finished show's own walk goes through it too)
    assert _run(root, case, "on", args).count("THE CORE RAN") == 1 + finished
    after = _outputs(root)
    assert sorted(after) == sorted(before) and len(before) >= 8
    assert [name for name in before if before[name] != after[name]] == []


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
