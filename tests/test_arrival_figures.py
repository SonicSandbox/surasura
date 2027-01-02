"""New arrivals' figures kept on disk (CLOSED-2): the key a figure is kept under.

The worker names each answer by all it was counted from; the window, at its next open, works the same key out from the
disk. Were the two to differ, every open would count again; were one condition left out of the key, a learner would see
an old number as today's. So: the real worker's key (a child process over a Generated library, ja + zh) equals the one
worked out here, and each thing a figure depends on moves it, alone.
"""
import json
import os
import subprocess
import sys

import pytest

from app import arrival_figures as figures
from tests import plan_file_cases as cases
from tests.test_arrivals_worker import RECAP, SHOWS, SUBTITLE, RES, _Worker, _build, _text, _write

# Run under the library's root, as the window reads it: the key's first half as it stands, then after each change.
CHANGES = """
import json, os, sys
import app
from app import analyzer, arrival_figures as figures, settings_manager
from app.path_utils import get_user_files_path
lang, uf = sys.argv[1], get_user_files_path(sys.argv[1])
plan = os.path.join(analyzer.RESULTS_DIR, analyzer.PLAN_FILE)
out = {"start": figures.fits(lang), "again": figures.fits(lang)}
def later(path):
    st = os.stat(path)
    os.utime(path, ns=(st.st_atime_ns, st.st_mtime_ns + 2_000_000_000))
def grow(name):
    with open(os.path.join(uf, name), "a", encoding="utf-8") as f:
        f.write("\\n" + ("図書館" if lang == "ja" else "图书馆"))
def after(name, change):
    change()
    out[name] = figures.fits(lang)
settings_manager.save_keys({"app_theme": "dark", "text_size": "large"})
out["a look"] = figures.fits(lang)
after("known, moved alone", lambda: later(os.path.join(uf, "KnownWord.json")))
def byte(name):
    with open(os.path.join(uf, name), "ab") as f:
        f.write(b"\\n")
after("known", lambda: byte("KnownWord.json"))
after("ignore", lambda: grow("IgnoreList.txt"))
after("graduated", lambda: grow("GraduatedList.txt"))
after("length", lambda: settings_manager.save_keys({"exclude_single": False, "logic": dict(
    settings_manager.load_settings()["logic"], count_song_lyrics=True)}))
app.__version__ += ".1"
out["an update"] = figures.fits(lang)
after("plan", lambda: later(plan))
os.remove(plan)
out["no plan"] = figures.fits(lang)
print("@@" + json.dumps(out))
"""


def _under(root, script, *argv):
    p = subprocess.run([sys.executable, "-c", script, *argv], cwd=cases.REPO, env=cases.child_env(root),
                       capture_output=True, text=True, encoding="utf-8", timeout=180)
    assert p.returncode == 0, p.stderr[-3000:]
    return json.loads(p.stdout.split("@@")[1])


@pytest.mark.parametrize("case", sorted(SHOWS))
def test_the_workers_key_is_the_one_the_window_works_out_and_every_condition_moves_it(tmp_path, case):
    root, language, folder = str(tmp_path / "root"), case[-2:], SHOWS[case][0]
    _build(root, case)
    cases.generate(root, case)
    first = _write(root, language, f"{folder}/recap.txt", _text(case, *RECAP[case]))
    with open(os.path.join(RES, *SUBTITLE[case]), encoding="utf-8") as f:
        second = _write(root, language, f"HighPriority/Hato/{SUBTITLE[case][1]}", f.read())
    worker = _Worker(root, language)                                # (its arguments from the settings, as the window's)
    try:
        ask = [worker.ask({"id": 1, "op": "estimate", "path": first}),
               worker.ask({"id": 2, "op": "estimate", "path": second, "placed": [first]}),
               worker.ask({"id": 3, "op": "estimate", "path": second, "placed": [first]}),
               worker.ask({"id": 4, "op": "estimate", "path": second, "placed": [{"path": first, "tier": "now"}]})]
    finally:
        worker.close()
    fits = _under(root, CHANGES, language)
    assert ask[0]["n_new_top"] is not None
    keys = list(figures.file_keys(fits["start"], map(figures.stamp, (first, second))))
    assert [a["key"] for a in ask[:3]] == [keys[0], keys[1], keys[1]] and ask[2]["cached"] is True
    assert ask[3]["key"] is None                                    # a place of its choosing: not New arrivals' figure
    assert fits["start"] == fits["again"] == fits["a look"]         # a theme, a text size: no figure dropped
    assert fits["known, moved alone"] == fits["a look"]             # ... nor the very words the last run read
    chain = [fits[k] for k in ("a look", "known", "ignore", "graduated", "length", "an update", "plan")]
    assert None not in chain and len(set(chain)) == len(chain), "each change moves the key, alone"
    assert fits["no plan"] is None


def test_a_file_moves_its_own_key_and_the_later_ones_of_its_show_never_an_earlier_one(tmp_path):
    paths = [str(tmp_path / f"葬送のフリーレン - 0{n}.srt") for n in (1, 2, 3)]
    for p in paths:
        with open(p, "w", encoding="utf-8") as f:
            f.write("図書館で本を借りました")
    before = list(figures.file_keys("今", map(figures.stamp, paths)))
    assert len(set(before)) == 3
    st = os.stat(paths[1])
    os.utime(paths[1], ns=(st.st_atime_ns, st.st_mtime_ns + 1_000_000))
    after = list(figures.file_keys("今", map(figures.stamp, paths)))
    assert after[0] == before[0] and after[1] != before[1] and after[2] != before[2]
    assert list(figures.file_keys("別", map(figures.stamp, paths)))[0] != before[0]


ANSWER = {"key": "k1", "plan": "sig", "n_new_top": 12, "n_new_after_show": 4, "known": 90, "counted": 100,
          "ks": [5, 3, 1], "words": [["図書館", "トショカン"]], "record": {"main": [1]}}


def test_what_is_written_is_read_back_and_a_damaged_file_is_no_figure(tmp_path, capsys):
    path = str(tmp_path / "arrival_numbers_ja.json")
    assert figures.read(path) == {}                                             # none yet
    assert figures.write(path, "sig", [figures.kept_part(ANSWER)])
    assert figures.read(path) == {"k1": figures.kept_part(ANSWER)}
    assert "words" not in figures.kept_part(ANSWER) and os.listdir(tmp_path) == ["arrival_numbers_ja.json"]
    with open(path, encoding="utf-8") as f:
        whole = f.read()
    for broken in (whole[:len(whole) // 2], "", "[]", "null", "\x00" * 200, '{"version": 1, "plan": "s", "rows": 3}',
                   '{"version": 1, "plan": "s", "rows": {"k1": null}}', whole.replace('"sig"', '["sig"]'),
                   whole.replace("12,", '"12",'), whole.replace("12,", "null,"), whole.replace("[5,3,1]", "7"),
                   whole.replace("[5,3,1]", "[5,3,1],0"), whole.replace('"version":1', '"version":99')):
        with open(path, "w", encoding="utf-8") as f:
            f.write(broken)
        assert figures.read(path) == {}, broken[:40]
    with open(path, "wb") as f:
        f.write(b"\xff\xfe\x00broken")
    assert figures.read(path) == {}
    assert figures.write(str(tmp_path / "gone" / "x.json"), "sig", [ANSWER]) is False    # a disk that can't: no error
