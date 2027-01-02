"""The library's name tables stand while nothing they are made of changed (`Store._update_names_tables`, GENERATE-5X).

A mark moved or a show finished changes which files count, never the names' evidence: the tables, the names Ignore
names hides and the totals' adjustment are then what making them again would give — Japanese and Chinese, on real text —
without reading the dictionaries. A file added, or its text changed, makes them anew.

What a wrong skip would cost a learner: a name split into pieces in the list, or a word hidden as a name.
"""
import json
import subprocess
import sys

import pytest

from tests import plan_file_cases as cases

CHILD = r"""
import json, os, sys
from app import analyzer, library_store, names, path_utils, token_index
from tests import plan_file_cases as cases
language = sys.argv[1]
analyzer.SANITIZE_JA = language == "ja"
data = path_utils.get_data_path(language)
made = []
for name in ("compute_tables", "zh_tables"):
    def counted(*args, _made=getattr(names, name)):
        made.append(1)
        return _made(*args)
    setattr(names, name, counted)
store = token_index.open_reader(language)
paths = [row[0] for row in store.conn.execute("SELECT path FROM files WHERE counted=1 ORDER BY rowid")]
db = store.conn.execute("PRAGMA database_list").fetchone()[2]
store.close()
import sqlite3
def update(again=False):
    con = sqlite3.connect(db)
    st = token_index.Store.__new__(token_index.Store)
    st.conn, st.language, st._names, st.switches = con, language, None, None
    cur = con.cursor()
    if again:
        cur.execute("UPDATE meta SET value='' WHERE key='names_settled'")
    before = len(made)
    st._update_names_tables(cur)
    out = dict(cur.execute("SELECT key, value FROM meta WHERE key LIKE 'names_%'"))
    con.commit()
    con.close()
    return out, len(made) - before
def set_aside(path):
    con = sqlite3.connect(db)
    con.execute("UPDATE files SET counted=0, aside=1 WHERE path=?", (path,))
    con.commit()
    con.close()
say = {}
update()
set_aside(paths[0])
kept, n = update()
say["skipped"] = n == 0
whole, n = update(again=True)
say["made again"] = n == 1
say["the same"] = kept == whole
say["tables"] = len(json.loads(kept["names_tables"]))
con = sqlite3.connect(db)
con.execute("DELETE FROM files WHERE path=?", (paths[1],))
con.commit()
con.close()
say["a file gone makes them anew"] = update()[1] == 1
print(json.dumps(say))
"""


@pytest.mark.parametrize("case", ["rp2-ja", "rp2-zh"])
def test_the_tables_stand_until_a_name_could_change(tmp_path_factory, case):
    root = cases.kept_library(tmp_path_factory, case)
    env = cases.child_env(root)
    p = subprocess.run([sys.executable, "-c", CHILD, cases.ALL_CASES[case][0]], cwd=cases.REPO, env=env,
                       capture_output=True, text=True, encoding="utf-8")
    assert p.returncode == 0, p.stderr[-3000:]
    said = json.loads(p.stdout.splitlines()[-1])
    assert said.pop("tables") >= 2
    assert all(said.values()), said
