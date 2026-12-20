"""鵜 Ukai inside Surasura (UKAI-SETUP, 3.0.28): the vendored learner build, the folder the browser loads (made on the
learner's press, refreshed at start by a checked swap) and the presses' launches (mocked: never a real browser here).

Why these: the browser loads ONE path for good, so the folder must stay put across updates and never be left half
written; the manifest's key must give the id Surasura accepts, or every pairing is refused."""
import hashlib
import json
import os
import shutil

import pytest

from app import path_utils
from app.services import ukai_pairing, ukai_setup
from scripts import vendor_ukai

PROJECT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
VENDOR = os.path.join(PROJECT, "vendor")


def _sha(path):
    with open(path, "rb") as f:
        return hashlib.sha256(f.read()).hexdigest()


@pytest.fixture
def bundled():
    """The program's Ukai under the test root (get_resource reads there), so a test may change it as an update would."""
    root = os.environ["SURASURA_TEST_ROOT"]
    shutil.copytree(VENDOR, os.path.join(root, "vendor"))
    return os.path.join(root, "vendor")


def _new_build(vendor, change):
    """An update's Ukai: `change` {name: bytes or None (gone)} applied to the bundled folder and its record."""
    record_path = os.path.join(vendor, "ukai.json")
    with open(record_path, encoding="utf-8") as f:
        record = json.load(f)
    for name, data in change.items():
        path = os.path.join(vendor, "ukai", *name.split("/"))
        if data is None:
            os.remove(path)
            record["files"].pop(name)
        else:
            os.makedirs(os.path.dirname(path), exist_ok=True)
            with open(path, "wb") as f:
                f.write(data)
            record["files"][name] = hashlib.sha256(data).hexdigest()
    record["ukai"]["commit"] = "0" * 40
    with open(record_path, "w", encoding="utf-8") as f:
        json.dump(record, f)


# --- the vendored build -------------------------------------------------------------------------------------------

def test_the_vendored_files_are_the_recorded_ones_and_nothing_else():
    with open(os.path.join(VENDOR, "ukai.json"), encoding="utf-8") as f:
        record = json.load(f)
    on_disk = sorted(os.path.relpath(os.path.join(d, n), os.path.join(VENDOR, "ukai")).replace(os.sep, "/")
                     for d, _dirs, names in os.walk(os.path.join(VENDOR, "ukai")) for n in names)
    assert on_disk == sorted(record["files"])
    for name, sha in record["files"].items():
        assert _sha(os.path.join(VENDOR, "ukai", *name.split("/"))) == sha, name
    assert len(record["ukai"]["commit"]) == 40 and record["ukai"]["repo"] == vendor_ukai.REPO


def test_the_manifest_keeps_its_key_and_it_gives_the_id_surasura_accepts(bundled):
    """pack.js's store zip strips the key; the vendored copy must keep it, or the unpacked Ukai gets a path id and
    every pairing ask is refused (`ukai_ids`)."""
    with open(os.path.join(VENDOR, "ukai", "manifest.json"), encoding="utf-8") as f:
        manifest = json.load(f)
    assert vendor_ukai.extension_id(manifest["key"]) == ukai_pairing.DEV_ID
    assert ukai_pairing.DEV_ID in ukai_pairing.ukai_ids()
    with open(os.path.join(VENDOR, "ukai.json"), encoding="utf-8") as f:
        record = json.load(f)["ukai"]
    assert record["id"] == ukai_pairing.DEV_ID and record["version"] == manifest["version"] == ukai_setup.version()


def test_the_learner_build_has_its_licence_no_probe_no_debug_and_no_name_the_browser_refuses():
    files = json.load(open(os.path.join(VENDOR, "ukai.json"), encoding="utf-8"))["files"]
    assert "LICENSE" in files and "popup/probe.js" not in files
    assert not [n for n in files if any(p.startswith("_") for p in n.split("/"))]    # Chrome refuses "_" names
    assert not [n for n in files if n.endswith((".pem", ".crx"))]
    with open(os.path.join(VENDOR, "ukai", "src", "debug.js"), encoding="utf-8") as f:
        assert "self.UKAI_DEBUG = false;" in f.read()
    with open(os.path.join(VENDOR, "ukai", "popup", "popup.html"), encoding="utf-8") as f:
        assert "probe:start" not in f.read()


def test_the_vendored_manifest_carries_its_build_so_the_browser_sees_each_vendoring_as_a_new_version():
    """UKAI-STALE (3.0.28.1, Sonic's laptop): the files on disk were new but the manifest still said 0.2.0, so Chrome
    kept running the old worker. Each vendoring stamps the ukai commit's count as the version's fourth part: a later
    commit is always a higher version, and hello's `ukai_build` is that version."""
    with open(os.path.join(VENDOR, "ukai", "manifest.json"), encoding="utf-8") as f:
        version = json.load(f)["version"]
    parts = version.split(".")
    assert len(parts) == 4 and all(p.isdigit() and int(p) <= 65535 for p in parts), version


@pytest.mark.parametrize("raw, build, want", [
    (b'{\n  "version": "0.2.0",\n  "name": "x"\n}\n', 431, b'{\n  "version": "0.2.0.431",\n  "name": "x"\n}\n'),
    (b'{"version":"1.4","key":"k"}', 7, b'{"version":"1.4.7","key":"k"}'),
    (b'{"version_name": "0.2.0", "version": "0.2.0"}', 9, b'{"version_name": "0.2.0", "version": "0.2.0.9"}'),
])
def test_the_stamp_changes_the_version_alone_byte_for_byte(raw, build, want):
    assert vendor_ukai.stamp(raw, build) == want


@pytest.mark.parametrize("raw, build", [
    (b'{"version": "0.2.0.9"}', 431),                   # (stamped already: four parts is Chrome's most)
    (b'{"version": "0.2.0"}', 65536),                   # (a part over Chrome's 65535)
    (b'{"version": "65536.0.0"}', 3),                   # (the manifest's own part over it: never a version Chrome takes)
    (b'{"version": "0.2.0"}', -1),
    (b'{"version": "v0.2"}', 3),
    (b'{"name": "no version"}', 3),
    (b'{"version": "0.2.0", "x": {"version": "0.2.0"}}', 3),   # (two: never a guess which is the manifest's)
])
def test_the_stamp_refuses_a_version_it_cant_make_a_higher_one_of(raw, build):
    with pytest.raises(SystemExit):
        vendor_ukai.stamp(raw, build)


@pytest.mark.parametrize("shallow", ["true", ""])
def test_a_shallow_clone_is_refused_before_anything_is_staged(monkeypatch, shallow):
    """A shallow clone's commit count is its depth (0.2.0.1 after 0.2.0.163): a lower version, so a browser running the
    older build would never reload it (UKAI-STALE review). Refused before anything is staged; an answer git didn't
    give (an old git: no `--is-shallow-repository`) is refused too."""
    head = "6a6e56dd" + "0" * 32
    answers = {("rev-parse", "HEAD"): head, ("status", "--porcelain"): "", ("rev-parse", "--is-shallow-repository"): shallow}
    monkeypatch.setattr(vendor_ukai, "_git", lambda checkout, *a: answers[a])
    monkeypatch.setattr(vendor_ukai, "stage", lambda *a: pytest.fail("nothing is staged"))
    with pytest.raises(SystemExit, match="shallow"):
        vendor_ukai.main(["ukai-checkout", "--commit", head[:7]])


def test_the_vendoring_script_refuses_a_name_the_browser_refuses(tmp_path):
    with pytest.raises(SystemExit):
        vendor_ukai.write({"_metadata/x.json": b"{}"}, {}, out=str(tmp_path / "ukai"),
                          record_path=str(tmp_path / "ukai.json"))
    assert not (tmp_path / "ukai").exists()


# --- the folder the browser loads -----------------------------------------------------------------------------------

def test_nothing_is_made_at_start_before_the_learner_sets_ukai_up(bundled):
    assert ukai_setup.refresh() == ukai_setup.ABSENT
    assert not os.path.exists(ukai_setup.folder())


def test_the_press_makes_the_folder_in_local_data_with_the_bundled_files(bundled):
    path = ukai_setup.ready()
    assert path == os.path.join(path_utils.get_local_data_path(), "ukai")
    with open(os.path.join(bundled, "ukai.json"), "rb") as f:
        want = f.read()
    with open(path + ".json", "rb") as f:
        assert f.read() == want
    for name, sha in json.loads(want)["files"].items():
        assert _sha(os.path.join(path, *name.split("/"))) == sha
    assert ukai_setup.refresh() == ukai_setup.SAME


def test_an_update_swaps_the_new_ukai_in_at_the_same_path_and_drops_a_file_it_no_longer_has(bundled):
    path = ukai_setup.ready()
    _new_build(bundled, {"src/debug.js": b"self.UKAI_DEBUG = false; // 0.3.0\n", "icons/icon-512.png": None,
                         "ui/new.css": b"body{}\n"})
    assert ukai_setup.refresh() == ukai_setup.UPDATED
    assert ukai_setup.folder() == path
    with open(os.path.join(path, "src", "debug.js"), "rb") as f:
        assert f.read().endswith(b"0.3.0\n")
    assert os.path.isfile(os.path.join(path, "ui", "new.css"))
    assert not os.path.exists(os.path.join(path, "icons", "icon-512.png"))
    left = sorted(os.listdir(os.path.dirname(path)))
    assert not [n for n in left if n.startswith("ukai.") and n not in ("ukai.json", "ukai.lock")], left
    assert ukai_setup.refresh() == ukai_setup.SAME


def test_a_refused_rename_keeps_the_old_ukai_whole_and_tries_again_next_start(bundled, monkeypatch):
    path = ukai_setup.ready()
    with open(path + ".json", "rb") as f:
        kept = f.read()
    _new_build(bundled, {"src/debug.js": b"// new\n"})
    real = os.replace

    def held(src, dst):                    # the browser holds a file: Windows refuses the folder's rename
        if os.path.normcase(src) == os.path.normcase(path):
            raise PermissionError(32, "in use")
        return real(src, dst)
    monkeypatch.setattr(ukai_setup.os, "replace", held)
    said = ukai_setup.refresh()            # the refusal's own words, never a later step's (a missing ukai.old)
    assert said.startswith("failed") and "in use" in said, said
    with open(path + ".json", "rb") as f:
        assert f.read() == kept
    assert _sha(os.path.join(path, "src", "debug.js")) == json.loads(kept)["files"]["src/debug.js"]
    assert not os.path.exists(path + ".new")
    monkeypatch.setattr(ukai_setup.os, "replace", real)
    assert ukai_setup.refresh() == ukai_setup.UPDATED


def test_a_refused_second_rename_puts_the_old_ukai_back_whole(bundled, monkeypatch):
    """The old folder moved aside, then the new one refused its place: the old goes back where the browser loads it
    (never a missing Ukai), the new copy is dropped, the record is the old one's."""
    path = ukai_setup.ready()
    with open(path + ".json", "rb") as f:
        kept = f.read()
    _new_build(bundled, {"src/debug.js": b"// new\n"})
    real = os.replace

    def refused(src, dst):
        if os.path.normcase(src) == os.path.normcase(path + ".new"):
            raise PermissionError(5, "access denied")
        return real(src, dst)
    monkeypatch.setattr(ukai_setup.os, "replace", refused)
    assert ukai_setup.refresh().startswith("failed")
    assert _sha(os.path.join(path, "src", "debug.js")) == json.loads(kept)["files"]["src/debug.js"]
    with open(path + ".json", "rb") as f:
        assert f.read() == kept
    assert not os.path.exists(path + ".new") and not os.path.exists(path + ".old")


def test_a_leftover_old_beside_a_whole_ukai_is_never_put_back_over_it(bundled):
    """An earlier swap's `ukai.old` that couldn't be removed then (a file held), beside a whole `ukai`: the next look
    keeps `ukai` as it is and the update removes the leftover."""
    path = ukai_setup.ready()
    shutil.copytree(path, path + ".old")
    with open(os.path.join(path + ".old", "src", "debug.js"), "wb") as f:
        f.write(b"// an older Ukai\n")
    assert ukai_setup.refresh() == ukai_setup.SAME
    with open(os.path.join(path, "src", "debug.js"), "rb") as f:
        assert f.read() != b"// an older Ukai\n"
    _new_build(bundled, {"src/debug.js": b"// new\n"})
    assert ukai_setup.refresh() == ukai_setup.UPDATED
    assert not os.path.exists(path + ".old")


def test_a_stop_between_the_two_renames_is_put_back_at_the_next_look(bundled):
    path = ukai_setup.ready()
    os.replace(path, path + ".old")        # as a stop right after the first rename leaves it
    assert ukai_setup.refresh() == ukai_setup.SAME
    assert os.path.isdir(path) and not os.path.exists(path + ".old")


def test_a_bundled_file_unlike_its_record_is_never_swapped_in(bundled, monkeypatch):
    path = ukai_setup.ready()
    _new_build(bundled, {"src/debug.js": b"// new\n"})
    with open(os.path.join(bundled, "ukai", "src", "debug.js"), "wb") as f:
        f.write(b"// damaged\n")
    renamed = []
    real = os.replace
    monkeypatch.setattr(ukai_setup.os, "replace", lambda src, dst: renamed.append(src) or real(src, dst))
    assert "differs from its record" in ukai_setup.refresh()
    assert renamed == [], "the learner's Ukai is never moved aside for a copy that failed"
    assert not os.path.exists(path + ".new")
    with open(os.path.join(path, "src", "debug.js"), "rb") as f:
        assert f.read() != b"// damaged\n"


@pytest.mark.parametrize("name", ["../outside.js", "_metadata/x.json", "src//x.js", "src/..\\..\\outside.js",
                                  "C:outside.js", "src/C:\\outside.js"])
def test_a_record_naming_a_path_outside_or_a_refused_name_fails_and_writes_nothing_outside(bundled, name):
    record_path = os.path.join(bundled, "ukai.json")
    record = json.load(open(record_path, encoding="utf-8"))
    record["files"][name] = "0" * 64
    with open(record_path, "w", encoding="utf-8") as f:
        json.dump(record, f)
    with open(os.path.join(bundled, "outside.js"), "wb") as f:     # (there to copy: only the name check stops it)
        f.write(b"// outside\n")
    with pytest.raises(OSError):
        ukai_setup.ready()
    assert not os.path.exists(ukai_setup.folder())
    assert not os.path.exists(os.path.join(os.path.dirname(ukai_setup.folder()), "outside.js"))


def test_no_bundled_ukai_fails_the_press_and_never_the_start():
    os.makedirs(ukai_setup.folder())
    assert ukai_setup.refresh().startswith("failed")
    with pytest.raises(OSError):
        ukai_setup.ready()


def test_another_surasura_at_it_is_skipped_at_start_and_said_on_a_press(bundled, monkeypatch):
    """Held all along: the start skips it; a press waits READY_TRIES turns, then says so."""
    monkeypatch.setattr(ukai_setup, "READY_WAIT_S", 0.01)
    os.makedirs(ukai_setup.folder())
    lock = path_utils.try_lock(ukai_setup.folder() + ".lock")
    try:
        assert ukai_setup.refresh() == ukai_setup.BUSY
        with pytest.raises(OSError, match="press again"):
            ukai_setup.ready()
    finally:
        path_utils.release_lock(lock)


def test_a_press_while_the_start_refreshes_waits_for_it_and_goes_on(bundled, monkeypatch):
    """The start's refresh (or the other button's press) holds the folder for a moment: the press waits its turn
    and makes the folder, never says *another Surasura*."""
    monkeypatch.setattr(ukai_setup, "READY_WAIT_S", 0.01)
    real, turns = ukai_setup._bring, []

    def busy_twice(only_if_there):
        turns.append(only_if_there)
        return ukai_setup.BUSY if len(turns) <= 2 else real(only_if_there)
    monkeypatch.setattr(ukai_setup, "_bring", busy_twice)
    assert ukai_setup.ready() == ukai_setup.folder() and len(turns) == 3
    assert os.path.isfile(os.path.join(ukai_setup.folder(), "manifest.json"))


# --- the presses' launches (mocked) -----------------------------------------------------------------------------------

def test_browsers_lists_chrome_then_edge_from_app_paths_then_the_usual_folders(monkeypatch):
    monkeypatch.setattr(ukai_setup.sys, "platform", "win32")
    monkeypatch.setenv("ProgramFiles(x86)", r"C:\PF86")
    paths = {"msedge.exe": r"C:\Edge\msedge.exe"}
    there = {r"C:\PF86\Google\Chrome\Application\chrome.exe"}
    found = ukai_setup.browsers(app_path=paths.get, isfile=lambda p: p in there)
    assert found == [("chrome", r"C:\PF86\Google\Chrome\Application\chrome.exe"), ("edge", r"C:\Edge\msedge.exe")]
    assert ukai_setup.browsers(app_path=lambda exe: None, isfile=lambda p: False) == []
    monkeypatch.setattr(ukai_setup.sys, "platform", "linux")
    assert ukai_setup.browsers(app_path=paths.get) == []


class _Popen:
    def __init__(self, refuse_breakaway=False):
        self.calls, self.refuse = [], refuse_breakaway

    def __call__(self, command, **options):
        self.calls.append((command, options))
        if self.refuse and options.get("creationflags", 0) & 0x01000000:
            raise OSError("breakaway refused")
        return object()


def test_a_browser_press_makes_the_folder_starts_the_browser_alone_and_hands_back_its_page(bundled, monkeypatch):
    """The page can't be handed to the browser (it drops chrome:// from its command line): only the program starts,
    detached, and the window copies the page's address."""
    monkeypatch.setattr(ukai_setup.sys, "platform", "win32")
    monkeypatch.setenv("_MEIPASS2", "x")
    popen = _Popen(refuse_breakaway=True)
    path, page = ukai_setup.open_browser("edge", found=[("edge", r"C:\Edge\msedge.exe")], popen=popen)
    assert (path, page) == (ukai_setup.folder(), "edge://extensions") and os.path.isdir(path)
    assert [c[0] for c in popen.calls] == [[r"C:\Edge\msedge.exe"]] * 2          # breakaway refused: once more
    assert popen.calls[-1][1]["creationflags"] & 0x08 and "_MEIPASS2" not in popen.calls[-1][1]["env"]


def test_a_browser_that_isnt_here_fails_the_press_with_nothing_started(bundled):
    popen = _Popen()
    with pytest.raises(OSError):
        ukai_setup.open_browser("chrome", found=[("edge", r"C:\Edge\msedge.exe")], popen=popen)
    assert popen.calls == []


def test_the_folder_press_shows_the_folder_selected_and_hands_back_its_path(bundled, monkeypatch):
    monkeypatch.setattr(ukai_setup.sys, "platform", "win32")
    popen = _Popen()
    path = ukai_setup.open_folder(popen=popen)
    assert path == ukai_setup.folder() and os.path.isdir(path)
    assert popen.calls[0][0] == ["explorer", "/select,", os.path.normpath(path)]


def test_an_explorer_that_wont_start_still_hands_back_the_path(bundled):
    def refuse(command, **options):
        raise OSError("no explorer")
    assert ukai_setup.open_folder(popen=refuse) == ukai_setup.folder()
