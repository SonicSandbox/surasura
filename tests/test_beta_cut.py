"""The light beta cut and the preview feed (`packaging/beta_cut.py`, BETA-CHANNEL).

What a wrong answer would cost:
  * an untested tree published to testers — a beta whose base isn't a landed train's tested head, whose checks were
    red, or whose commit slipped in a change beside the version and its notes;
  * a library an older Surasura can't write — a beta that moved a data format past the guard without the lead's why;
  * a stable release made by mistake — a pre-release published as the latest, a flip without the promote check, on a
    commit off main, or a flip that changed the files testers already have;
  * a half-synced preview installed — the feed's update.json in place before its parts.

No test reaches git or GitHub: every call goes through a fake `run` that answers by the command's first words.
"""
import importlib.util
import json
import os

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
# packaging/ is no package (and `packaging` is pip's own): the script is loaded by its path, as install_proof's tests do
_spec = importlib.util.spec_from_file_location("beta_cut_under_test", os.path.join(ROOT, "packaging", "beta_cut.py"))
B = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(B)

V = "3.0.30"
BASE, HEAD, BETA = "a" * 40, "b" * 40, "c" * 40
GREEN_RUNS = {"check_runs": [{"name": f"core {n}", "status": "completed", "conclusion": "success"}
                             for n in range(8)] + [{"name": "lint", "status": "completed", "conclusion": "skipped"}]}


class Fake:
    """git / gh answers by prefix: `answers[(word, word…)] = (code, out)` or a function of the command."""

    def __init__(self, answers=None):
        self.calls = []
        self.answers = {
            ("git", "merge-base"): (0, ""),
            ("git", "diff", "--quiet"): (0, ""),
            ("gh", "api"): (0, json.dumps(GREEN_RUNS)),
            ("git", "diff", "--name-only"): (0, f"app/__init__.py\ndocs/releases/RELEASE_v{V}.md\n"),
            ("git", "show"): (0, f'__version__ = "{V}"\n'),
        }
        self.answers.update(answers or {})

    def __call__(self, cmd, cwd=None):
        self.calls.append(list(cmd))
        best = max((k for k in self.answers if tuple(cmd[:len(k)]) == k), key=len, default=None)
        if best is None:
            return 0, ""
        answer = self.answers[best]
        return answer(cmd) if callable(answer) else answer


def _prove(fake):
    return B.prove("repo", BASE, HEAD, BETA, V, runner=fake)


# --- prove --------------------------------------------------------------------------------------------------------- #
def test_a_beta_on_a_landed_trains_tested_tree_with_only_its_release_files_is_proven():
    fake = Fake()
    lines = _prove(fake)
    assert "9 checks green" in lines[0] and "RELEASE_v3.0.30.md" in lines[1]
    assert ["git", "diff", "--quiet", HEAD, BASE, "--"] in fake.calls       # the tree, not only the commit


@pytest.mark.parametrize("answers, why", [
    ({("git", "merge-base"): (1, "")}, "is not on origin/3.0-dev"),
    ({("git", "diff", "--quiet"): (1, "")}, "is not the train's tested head"),
    ({("gh", "api"): (1, "")}, "couldn't be read"),
    ({("gh", "api"): (0, "not json")}, "aren't an answer"),
    ({("gh", "api"): (0, json.dumps({"check_runs": []}))}, "has no checks"),
    ({("gh", "api"): (0, json.dumps({**GREEN_RUNS, "total_count": 140}))}, "more than one page"),
    ({("gh", "api"): (0, json.dumps({"check_runs": [{"name": "core 3", "status": "completed",
                                                      "conclusion": "failure"}]}))}, "core 3"),
    ({("gh", "api"): (0, json.dumps({"check_runs": [{"name": "core 1", "status": "in_progress",
                                                      "conclusion": None}]}))}, "core 1"),
    ({("git", "diff", "--name-only"): (0, "app/__init__.py\napp/analyzer.py\n")}, "app/analyzer.py"),
    ({("git", "diff", "--name-only"): (0, "app/assets/whats_new/3.0.29.json\n")}, "whats_new/3.0.29.json"),
    ({("git", "diff", "--name-only"): (0, "app/__init__.py\napp/qt/shell.py\n")}, "app/qt/shell.py"),
    ({("git", "diff", "--name-only"): (0, "docs/releases/RELEASE_v3.0.29.md\n")}, "RELEASE_v3.0.29.md"),   # another's
    ({("git", "show"): (0, '__version__ = "3.0.29"\n')}, "not 3.0.30"),
    ({("git", "show"): (0, '__version__ = "3.0.30"\n__version__ = "3.0.31"\n')}, "not 3.0.30"),   # the last binds
])
def test_prove_refuses_an_untested_tree_red_checks_or_an_extra_file(answers, why):
    with pytest.raises(B.Stop, match=why.replace("(", r"\(").replace(".", r"\.")):
        _prove(Fake(answers))


def test_prove_refuses_a_version_that_isnt_one():
    with pytest.raises(B.Stop, match="is not a version"):
        B.prove("repo", BASE, HEAD, BETA, "v3.0", runner=Fake())


# --- guard --------------------------------------------------------------------------------------------------------- #
def _tree(store=5, ledger=2, words=3, engine=73):
    return {"app/library_store.py": f"STORE_SCHEMA = {store}\nCOPY_FORMAT = 1\n",
            "app/connect/ledger.py": f"SCHEMA = {ledger}\n",
            "app/token_index.py": f"SCHEMA_VERSION = {words}\n",
            "app/analyzer.py": f"ENGINE_REVISION = {engine}\n"}


def _shows(beta, stable):
    def show(cmd):
        rev, path = cmd[2].split(":", 1)
        files = beta if rev == BETA else stable
        return (0, files[path]) if path in files else (128, "")
    return Fake({("git", "show"): show})


def test_guard_passes_a_beta_that_moves_no_data_format_and_notes_a_cache_one():
    lines = B.guard("repo", BETA, "v3.0.29", runner=_shows(_tree(engine=74), _tree()))
    assert "data unchanged" in lines[0] and "engine 73 → 74" in lines[0]
    assert lines[-1].startswith("guard: NOTE")


@pytest.mark.parametrize("beta", [_tree(store=6), _tree(ledger=3)])
def test_guard_stops_a_data_format_move_unless_the_lead_names_why(beta):
    with pytest.raises(B.Stop, match="moves a data format"):
        B.guard("repo", BETA, "v3.0.29", runner=_shows(beta, _tree()))
    with pytest.raises(B.Stop):
        B.guard("repo", BETA, "v3.0.29", data_change_ok="   ", runner=_shows(beta, _tree()))
    lines = B.guard("repo", BETA, "v3.0.29", data_change_ok="Sonic's yes, OPEN 70", runner=_shows(beta, _tree()))
    assert "Sonic's yes, OPEN 70" in lines[1]


def test_guard_reads_an_older_stable_that_carries_fewer_numbers_and_stops_on_an_empty_beta():
    old = {k: v for k, v in _tree().items() if k != "app/connect/ledger.py"}
    assert "data unchanged" in B.guard("repo", BETA, "v3.0.10", runner=_shows(_tree(), old))[0]
    with pytest.raises(B.Stop, match="no data format"):
        B.guard("repo", BETA, "v3.0.29", runner=_shows({}, _tree()))


# --- publish ------------------------------------------------------------------------------------------------------- #
def _dist(tmp_path, version=V, sig=True):
    d = tmp_path / "dist"
    d.mkdir()
    (d / "update.json").write_text(json.dumps({"version": version}), encoding="utf-8")
    names = ["update.json", f"Surasura-{version}-setup.exe"]
    (d / names[1]).write_bytes(b"MZ setup")
    if sig:
        (d / "update.json.sig").write_bytes(b"\x01" * 64)
        names.append("update.json.sig")
    (d / "SHA256SUMS.txt").write_text("".join(f"{B.sha256(str(d / n))} *{n}\n" for n in names), encoding="utf-8")
    return d


def _gh_release(dist, latest=("v3.0.29", "v3.0.29"), tamper=False):
    seen = list(latest)

    def latest_tag(cmd):
        return 0, seen.pop(0) if len(seen) > 1 else seen[0]

    def download(cmd):
        out = cmd[cmd.index("-D") + 1]
        for name in ("update.json", "update.json.sig"):
            data = (dist / name).read_bytes()
            with open(os.path.join(out, name), "wb") as f:
                f.write(data + (b"x" if tamper and name == "update.json" else b""))
        return 0, ""
    return Fake({("gh", "api"): latest_tag, ("gh", "release", "download"): download})


def test_publish_makes_a_pre_release_never_the_latest_and_reads_it_back(tmp_path):
    dist = _dist(tmp_path)
    fake = _gh_release(dist)
    lines = B.publish("repo", str(dist), V, BETA, "notes.md", str(tmp_path / "back"), runner=fake)
    create = next(c for c in fake.calls if c[:3] == ["gh", "release", "create"])
    assert {"--prerelease", "--latest=false"} <= set(create) and create[create.index("--target") + 1] == BETA
    assert ["git", "push", "github", f"{BETA}:refs/heads/beta/{V}"] in fake.calls
    assert not any("main" in " ".join(c) for c in fake.calls)
    assert "latest still v3.0.29" in lines[0]


def test_publish_stops_when_the_latest_moved_or_the_published_file_isnt_the_built_one(tmp_path):
    dist = _dist(tmp_path)
    with pytest.raises(B.Stop, match="releases/latest moved"):
        B.publish("repo", str(dist), V, BETA, "n", str(tmp_path / "b1"), runner=_gh_release(dist, ("v3.0.29", V)))
    with pytest.raises(B.Stop, match="is not the one built"):
        B.publish("repo", str(dist), V, BETA, "n", str(tmp_path / "b2"), runner=_gh_release(dist, tamper=True))


def test_publish_refuses_an_unsigned_build_or_another_version(tmp_path):
    with pytest.raises(B.Stop, match="no signed update.json"):
        B.publish("repo", str(_dist(tmp_path, sig=False)), V, BETA, "n", str(tmp_path / "b"), runner=Fake())
    other = tmp_path / "o"
    other.mkdir()
    with pytest.raises(B.Stop, match="not 3.0.30"):
        B.publish("repo", str(_dist(other, version="3.0.31")), V, BETA, "n", str(tmp_path / "b"), runner=Fake())


# --- the promote check and the flip -------------------------------------------------------------------------------- #
def test_the_promote_record_passes_only_whole_and_only_for_its_own_commit():
    text = B.promote_record(BETA, [("R1", True, "2.5 → ok"), ("R6", True, "store timings ok")])
    assert text.endswith("PROMOTE: 2/2 PASS\n") and B.promote_ok(text, BETA)
    assert not B.promote_ok(text, BASE)                                   # another build's check
    assert not B.promote_ok(B.promote_record(BETA, [("R1", True, ""), ("R6", False, "")]), BETA)
    assert not B.promote_ok(B.promote_record(BETA, []), BETA)
    assert not B.promote_ok(text.replace("2/2", "1/2"), BETA) and not B.promote_ok("", BETA)
    assert not B.promote_ok(f"commit {BETA}\nPROMOTE: 3/3 PASS\n", BETA)                # counts no check at all
    assert not B.promote_ok(f"commit {BETA}\nPASS R1: ok\nPROMOTE: 2/2 PASS\n", BETA)   # counts a check not there
    assert not B.promote_ok(f"commit {BETA}\nFAIL R1: boom\ncommit {BASE}\nPROMOTE: 1/1 PASS\n", BETA)


def _flip_fake(on_main=True, prerelease=True, latest=f"v{V}", assets_after=None):
    assets = [{"name": "update.json", "size": 10, "digest": "sha256:1"}]
    views = [assets, assets_after if assets_after is not None else assets]

    def api(cmd):
        if cmd[2].endswith("/releases/latest"):
            return 0, latest
        return 0, json.dumps({"prerelease": prerelease, "assets": views.pop(0) if len(views) > 1 else views[0]})
    return Fake({("git", "rev-list"): (0, BETA + "\n"),
                   ("git", "merge-base"): (0 if on_main else 1, ""), ("gh", "api"): api})


def test_flip_makes_the_tested_beta_the_latest_with_its_files_unchanged(tmp_path):
    promote = tmp_path / "promote.txt"
    promote.write_text(B.promote_record(BETA, [("R1", True, "ok")]), encoding="utf-8")
    fake = _flip_fake()
    assert "is the latest" in B.flip("repo", V, str(promote), runner=fake)[0]
    assert ["git", "merge-base", "--is-ancestor", BETA, "origin/main"] in fake.calls
    assert any(c[:3] == ["gh", "release", "edit"] and "--latest" in c for c in fake.calls)


@pytest.mark.parametrize("kw, promote, why", [
    ({}, None, "no passing promote check"),
    ({}, "PROMOTE: 1/1 PASS", "no passing promote check"),                # names no commit
    ({"on_main": False}, "ok", "is not on origin/main"),
    ({"prerelease": False}, "ok", "is not a pre-release"),
    ({"latest": "v3.0.29"}, "ok", "is not v3.0.30 after the flip"),
    ({"assets_after": []}, "ok", "assets changed"),
])
def test_flip_refuses_without_the_check_off_main_or_when_it_changes_anything(tmp_path, kw, promote, why):
    path = tmp_path / "promote.txt"
    if promote == "ok":
        path.write_text(B.promote_record(BETA, [("R1", True, "ok")]), encoding="utf-8")
    elif promote:
        path.write_text(promote, encoding="utf-8")
    fake = _flip_fake(**kw)
    with pytest.raises(B.Stop, match=why):
        B.flip("repo", V, str(path), runner=fake)
    if why in ("no passing promote check", "is not on origin/main", "is not a pre-release"):
        assert not any(c[:3] == ["gh", "release", "edit"] for c in fake.calls)    # refused before anything changed


# --- 🔥 previews ----------------------------------------------------------------------------------------------------- #
def test_a_preview_is_numbered_above_the_stable_it_builds_on():
    assert B.preview_version("3.0.29") == "3.0.29.1"
    assert B.preview_version("3.0.29", ["3.0.29.1", "3.0.29.4", "3.0.28.9", "junk"]) == "3.0.29.5"
    with pytest.raises(B.Stop):
        B.preview_version("3.0.29.1")


def _preview_dist(tmp_path, version, name="dist"):
    d = tmp_path / name
    d.mkdir()
    part = f"surasura_part_1_v{version}.zip"
    (d / part).write_bytes(version.encode() * 10)
    (d / "update.json.sig").write_bytes(b"\x02" * 64)
    (d / "update.json").write_text(json.dumps({"version": version, "package": {"parts": [{"asset": part}]}}),
                                   encoding="utf-8")
    (d / "stray.txt").write_text("never copied", encoding="utf-8")
    return d


def test_the_feed_gets_the_new_preview_whole_and_keeps_the_old_one(tmp_path):
    feed = tmp_path / "feed"
    feed.mkdir()
    assert B.write_feed(str(feed), str(_preview_dist(tmp_path, "3.0.29.1", "d1")), "first") == "3.0.29.1"
    on = (feed / "Turn previews on here.cmd").read_bytes()
    assert b'setx SURASURA_PREVIEW_FEED "%~dp0."' in on and b"\r\n" in on
    assert B.write_feed(str(feed), str(_preview_dist(tmp_path, "3.0.29.2", "d2")), "second") == "3.0.29.2"
    now = sorted(os.listdir(feed))
    assert now == sorted(["NOTES.md", "Turn previews off here.cmd", "Turn previews on here.cmd", "older",
                          "surasura_part_1_v3.0.29.2.zip", "update.json", "update.json.sig"])
    assert json.loads((feed / "update.json").read_text(encoding="utf-8"))["version"] == "3.0.29.2"
    assert sorted(os.listdir(feed / "older" / "3.0.29.1")) == ["NOTES.md", "surasura_part_1_v3.0.29.1.zip",
                                                               "update.json", "update.json.sig"]
    assert B.preview_version("3.0.29", B.feed_versions(str(feed))) == "3.0.29.3"
    for _again in range(2):                         # the same version built again twice: older/<v>-1, then -2
        B.write_feed(str(feed), str(_preview_dist(tmp_path, "3.0.29.2", f"again{_again}")), "again")
    assert sorted(os.listdir(feed / "older")) == ["3.0.29.1", "3.0.29.2", "3.0.29.2-1"]


def test_a_build_missing_a_part_never_touches_the_feed(tmp_path):
    feed = tmp_path / "feed"
    feed.mkdir()
    B.write_feed(str(feed), str(_preview_dist(tmp_path, "3.0.29.1", "d1")), "first")
    bad = _preview_dist(tmp_path, "3.0.29.2", "d2")
    os.remove(bad / "surasura_part_1_v3.0.29.2.zip")
    with pytest.raises(B.Stop, match="no surasura_part_1"):
        B.write_feed(str(feed), str(bad), "second")
    assert json.loads((feed / "update.json").read_text(encoding="utf-8"))["version"] == "3.0.29.1"


def test_the_command_line_says_stop_and_exits_3_on_a_refusal(capsys):
    fake = Fake({("git", "merge-base"): (1, "")})
    code = B.main(["prove", "--repo", "r", "--base", BASE, "--train-head", HEAD, "--beta", BETA, "--version", V],
                  runner=fake)
    assert code == 3 and capsys.readouterr().out.strip().startswith("STOP: ")


# --- 🔥 a preview's What's new (Sonic 2026-12-18, OPEN 62 d) -------------------------------------------------------- #
PREVIEW_ITEMS = [
    {"id": "test-versions", "kind": "new", "for": ["everyone"], "where": "settings:update_test_versions",
     "text": "🧪 Test versions: new versions a few days early, and ↩ Back is one press."},
    {"id": "journey-order", "kind": "tweak", "for": ["ja"], "where": "control:journey",
     "text": "Journey: 坊っちゃん's words in your study order, by leverage across chapters."},
]


def _repo(tmp_path):
    (tmp_path / "app" / "assets" / "whats_new").mkdir(parents=True)
    return tmp_path


def test_a_previews_whats_new_is_the_guides_own_file_and_every_line_has_its_show_me(tmp_path):
    """The preview's notes become the feature guide's own file for its version, so the ✦ shows them with *Show me*
    the guide's way; the guide reads them back above the stable it builds on (3.0.29 seen → 3.0.29.1 shows)."""
    from app.services import guide
    repo = _repo(tmp_path)
    path = B.preview_notes(str(repo), "3.0.29.1", PREVIEW_ITEMS, "2026-12-19")
    assert os.path.basename(path) == "3.0.29.1.json"
    data = json.loads(open(path, encoding="utf-8").read())
    assert data["version"] == "3.0.29.1" and [i["id"] for i in data["items"]] == ["test-versions", "journey-order"]
    assert data["date"] == "2026-12-19"
    releases = guide.read_notes(os.path.dirname(path))
    shown = guide.unseen(releases, "3.0.29", "3.0.29.1")
    assert [r.version for r in shown] == ["3.0.29.1"] and all(i.where for i in shown[0].items)


@pytest.mark.parametrize("version, items, why", [
    ("3.0.29", PREVIEW_ITEMS, "not a preview's version"),
    ("3.0.29.1", [], "no items"),
    ("3.0.29.1", [dict(PREVIEW_ITEMS[1], where=None)], "no where"),
    ("3.0.29.1", [{k: v for k, v in PREVIEW_ITEMS[1].items() if k != "where"}], "no where"),
    ("3.0.29.1", [dict(PREVIEW_ITEMS[0], where="settings:no_such_row")], "names no place"),
    ("3.0.29.1", [dict(PREVIEW_ITEMS[0], text="改行\nのある行")], "one plain line"),
    ("3.0.29.1.2", PREVIEW_ITEMS, "not a preview's version"),
    ("alpha7", PREVIEW_ITEMS, "not a preview's version"),
    ("3.0.29.1", [dict(PREVIEW_ITEMS[0], id=["a list"])], "can't be checked"),
    ("3.0.29.1", [dict(PREVIEW_ITEMS[0], text="壊れた\ud800文字")], "couldn't be written"),
])
def test_a_previews_whats_new_is_refused_without_a_show_me_or_with_what_the_guide_refuses(tmp_path, version, items,
                                                                                          why):
    repo = _repo(tmp_path)
    with pytest.raises(B.Stop, match=why):
        B.preview_notes(str(repo), version, items, "2026-12-19")
    assert os.listdir(repo / "app" / "assets" / "whats_new") == []      # nothing written on a refusal


def test_a_previews_whats_new_never_overwrites_a_file_and_the_command_line_reads_its_items(tmp_path, capsys):
    repo = _repo(tmp_path)
    items = tmp_path / "items.json"
    items.write_text(json.dumps(PREVIEW_ITEMS, ensure_ascii=False), encoding="utf-8")
    argv = ["preview-notes", "--repo", str(repo), "--version", "3.0.29.2", "--items", str(items), "--date", "2026-12-19"]
    assert B.main(argv) == 0 and capsys.readouterr().out.startswith("notes: ")
    assert B.main(argv) == 3 and "there already" in capsys.readouterr().out
    items.write_text("[{half", encoding="utf-8")
    argv[4] = "3.0.29.3"
    assert B.main(argv) == 3 and "can't be read" in capsys.readouterr().out
