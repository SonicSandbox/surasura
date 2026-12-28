"""06-manga-read-the-pages.md (2026-12-22): a manga volume that is only its page images is named with *No text yet*, and
one press has Anki Miner 3.13's `ocr` (here the tests' fake, run as a child as the real one is) write its `.mokuro`,
which the next look takes in as a book (M1).

What a wrong answer would cost: hours of the learner's graphics card on a press he never gave; his own `.mokuro` read
over and replaced; a 3 GB download with no yes; a folder of screenshots, a show's folder or an EPUB called manga; a
volume passed over in silence. The page files are made here: names and a byte each (no image is ever opened)."""
import json
import os
import threading
import time
import zipfile
from types import SimpleNamespace

import pytest

from app import library_store as ls
from app import manga_pages, sources
from app.connect import anki_miner
from app.services import needs as service
from app.services import view_rows
from tests.test_library_store_support import LANGUAGES
from tests.test_manga_mokuro import _block, _lines, _mokuro, _page, _pages
from tests.test_sources_scan import _drive, _empty, _fresh_module_state, _look, _video, _write  # noqa: F401

FAKE = os.path.join(os.path.dirname(__file__), "connect", "fake_anki_miner.py")
VOLUME = "星の歌 第01巻"
AGE = 60


def _old(path, age=AGE):
    at = time.time() - age
    os.utime(path, (at, at))


def _page_folder(path, count=12, extra=(), ext=".jpg"):
    os.makedirs(path, exist_ok=True)
    for name in [f"{n:03}{ext}" for n in range(1, count + 1)] + list(extra):
        with open(os.path.join(path, name), "wb") as f:
            f.write(b"x")
        _old(os.path.join(path, name))
    _old(path)
    return path


def _archive(path, names):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with zipfile.ZipFile(path, "w") as z:
        for name in names:
            z.writestr(name, b"x")
    _old(path)
    return path


def _raw(store, language="ja"):
    """What the looks say of volumes with no text: {its path from the source's parent: its pages}."""
    out = {}
    for n in sources.notes(language, store).values():
        for v in n.get("raw") or ():
            out[os.path.basename(v["path"])] = v["pages"]
    return out


@pytest.fixture
def lib():
    made = []

    def make(language="ja"):
        store, data_dir = _empty(language)
        store.__enter__()
        made.append(store)
        return store, data_dir, _drive("driveA")
    yield make
    for store in made:
        store.__exit__(None, None, None)


# --- found ---------------------------------------------------------------------------------------------------------- #
@pytest.mark.parametrize("language", LANGUAGES)
def test_a_cbz_a_zip_a_page_folder_and_a_nested_one_are_named_and_no_image_is_opened(lib, language):
    store, _d, src = lib(language)
    pages = [f"{n:03}.jpg" for n in range(1, 13)]
    _archive(os.path.join(src, "a.cbz"), pages + ["ComicInfo.xml"])
    _archive(os.path.join(src, "b.zip"), ["灯 第02巻/" + p for p in pages])
    _page_folder(os.path.join(src, VOLUME))
    _page_folder(os.path.join(src, "棚", "古い", "灯 第01巻"), 30, ext=".avif")
    _look(store, language, store.add_source(src), first=True)
    assert _raw(store, language) == {"a.cbz": 12, "b.zip": 12, VOLUME: 12, "灯 第01巻": 30}


def test_what_is_no_volume_is_never_called_one(lib):
    """9 images; a volume with its `.mokuro`; an EPUB; a show's folder with its cover; a zip of subtitles; notes beside
    images."""
    store, _d, src = lib()
    pages = [f"{n:03}.jpg" for n in range(1, 13)]
    _page_folder(os.path.join(src, "nine"), 9)
    _page_folder(os.path.join(src, "棚", VOLUME))
    _mokuro(os.path.join(src, "棚", VOLUME + ".mokuro"), _pages(30))
    _archive(os.path.join(src, "棚", "two.cbz"), pages)
    _mokuro(os.path.join(src, "棚", "TWO.mokuro"), _pages(30))
    _archive(os.path.join(src, "images.epub"), pages)
    show = os.path.join(src, "Show")
    _video(os.path.join(show, "Show - 01.mkv"))
    _page_folder(show, 12)
    _archive(os.path.join(src, "subs.zip"), ["Show - 01.srt", "Show - 02.srt"])
    _archive(os.path.join(src, "mixed.zip"), pages + ["report.docx"])
    _page_folder(os.path.join(src, "notes"), 12, extra=["read me.pdf"])
    _page_folder(os.path.join(src, "chapters"), 12)
    os.makedirs(os.path.join(src, "chapters", "extras"))
    _look(store, "ja", store.add_source(src), first=True)
    assert _raw(store) == {}


def test_a_zip_is_a_volume_from_ten_page_images_and_a_cbz_from_one(lib):
    """Why: a `.zip` with one picture in it is any download; a `.cbz` is a comic whatever it holds."""
    store, _d, src = lib()
    for n in (1, 9, 10):
        _archive(os.path.join(src, f"灯 第{n}巻.zip"), [f"{p:03}.jpg" for p in range(1, n + 1)])
    _archive(os.path.join(src, "one.cbz"), ["001.jpg"])
    _look(store, "ja", store.add_source(src), first=True)
    assert _raw(store) == {"灯 第10巻.zip": 10, "one.cbz": 1}


@pytest.mark.parametrize("language", LANGUAGES)
def test_a_programs_pictures_are_no_volume_in_a_folder_nor_in_a_zip(lib, language):
    """Why: `clear` and `default`, a skin's digits, were offered to be read as manga. Chapters in one `.zip` are one
    volume; the folder a source names is itself read for its name too."""
    store, _d, src = lib(language)
    digits, pages = [f"{n}.png" for n in range(10)], [f"{n:03}.jpg" for n in range(1, 13)]
    for name in ("clear", "default"):
        _page_folder(os.path.join(src, "app", name), 0, extra=digits)
    _archive(os.path.join(src, "skin.zip"), ["default/" + n for n in digits])
    _archive(os.path.join(src, "wallpapers.zip"), pages)
    _archive(os.path.join(src, "灯 第02巻.zip"), [f"{c}/{n}" for c in ("1", "2") for n in pages])
    _look(store, language, store.add_source(src), first=True)
    assert _raw(store, language) == {"灯 第02巻.zip": 24}


def test_what_an_older_version_called_a_volume_is_gone_before_any_look(lib):
    """Why: the look cache kept `clear` with its 10 pictures; its folder's time never moves."""
    store, _d, src = lib()
    _page_folder(os.path.join(src, "clear"), 10)
    root = store.add_source(src)
    _look(store, "ja", root, first=True)
    meta = store.meta()
    cache = sources._load_cache("ja", (meta.get("store_id"), meta.get("epoch")))
    for entry in cache["roots"].values():
        for held in entry["dirs"].values():
            held["pages"] = 10
            held["archives"] = {"skin.zip": [1, 1, 10]}
    sources._save_cache("ja", cache)
    assert _raw(store) == {}


def test_a_volume_an_older_version_offered_is_still_offered_after_the_next_look(lib):
    """Why: its folder's time never moves, so its old entry was carried over and the volume was gone for good."""
    store, _d, src = lib()
    _page_folder(os.path.join(src, VOLUME), 12)
    _archive(os.path.join(src, "灯 第02巻.zip"), [f"{n:03}.jpg" for n in range(1, 13)])
    root = store.add_source(src)
    _look(store, "ja", root, first=True)
    meta = store.meta()
    cache = sources._load_cache("ja", (meta.get("store_id"), meta.get("epoch")))
    held = [d for entry in cache["roots"].values() for d in entry["dirs"].values()]
    for d in held:
        d.update({old: d.pop(new) for old, new in (("pages", "volume"), ("archives", "zips")) if new in d},
                 mtime_ns=os.stat(d["path"]).st_mtime_ns)
    sources._save_cache("ja", cache)
    assert _raw(store) == {}
    _look(store, "ja", root)
    assert _raw(store) == {VOLUME: 12, "灯 第02巻.zip": 12}


def test_what_windows_and_a_mac_leave_beside_the_pages_is_nothing_else(lib):
    store, _d, src = lib()
    _page_folder(os.path.join(src, VOLUME), 12, extra=["Thumbs.db", "desktop.ini", ".DS_Store", "._001.jpg"])
    _look(store, "ja", store.add_source(src), first=True)
    assert _raw(store) == {VOLUME: 12}


def test_a_folder_and_its_archive_share_one_mokuro_and_are_named_once(lib):
    store, _d, src = lib()
    _page_folder(os.path.join(src, VOLUME))
    _archive(os.path.join(src, VOLUME + ".cbz"), [f"{n:03}.jpg" for n in range(1, 13)])
    _look(store, "ja", store.add_source(src), first=True)
    assert list(_raw(store)) == [VOLUME]


def test_a_mokuro_come_beside_an_unchanged_page_folder_ends_it_at_a_quick_look(lib):
    """Why: only the folder above changed, so the page folder isn't listed again — its *No text yet* must go anyway,
    and a quick look that lists nothing must keep it."""
    store, _d, src = lib()
    _page_folder(os.path.join(src, "棚", VOLUME))
    _old(os.path.join(src, "棚"))
    root = store.add_source(src)
    _look(store, "ja", root, first=True)
    _look(store, "ja", root)
    assert _raw(store) == {VOLUME: 12}
    _mokuro(os.path.join(src, "棚", VOLUME + ".mokuro"), _pages(30))
    _look(store, "ja", root)
    assert _raw(store) == {}


def test_a_library_from_before_names_its_volumes_at_the_windows_first_look(lib, monkeypatch):
    """Why: its look cache holds the folders with none of this kept, and their times never move."""
    store, _d, src = lib()
    _page_folder(os.path.join(src, "棚", VOLUME))
    _archive(os.path.join(src, "棚", "a.cbz"), [f"{n}.jpg" for n in range(12)])
    for folder in (os.path.join(src, "棚"), src):
        _old(folder)
    root = store.add_source(src)
    _look(store, "ja", root, first=True)
    meta = store.meta()
    cache = sources._load_cache("ja", (meta.get("store_id"), meta.get("epoch")))
    for entry in cache["roots"].values():
        for held in entry["dirs"].values():
            for key in ("volume", "mokuro", "zips"):
                held.pop(key, None)
    sources._save_cache("ja", cache)
    assert _raw(store) == {}
    monkeypatch.setattr(sources, "_LOOKED", set())                       # a new start of the program
    _look(store, "ja", root)
    assert _raw(store) == {VOLUME: 12, "a.cbz": 12}


def test_an_archive_unchanged_is_read_once(lib, monkeypatch):
    """Why: every run's first look lists everything; a share's hundred volumes opened again each start is a slow start."""
    store, _d, src = lib()
    _archive(os.path.join(src, "a.cbz"), [f"{n:03}.jpg" for n in range(1, 13)])
    root = store.add_source(src)
    opened = []
    real = sources._archive_pages
    monkeypatch.setattr(sources, "_archive_pages", lambda p, *a: opened.append(p) or real(p, *a))
    _look(store, "ja", root, first=True)
    _look(store, "ja", root, full=True)
    assert len(opened) == 1 and _raw(store) == {"a.cbz": 12}


def test_a_source_that_is_itself_the_volume_is_named_and_says_its_text_would_land_outside(lib):
    store, _d, src = lib()
    folder = _page_folder(os.path.join(src, VOLUME))
    _look(store, "ja", store.add_source(folder), first=True)
    (said,) = [v for n in sources.notes("ja", store).values() for v in n["raw"]]
    assert said["outside"] is True


def test_a_volume_two_sources_list_is_the_one_that_can_be_read(lib):
    """Why: the line says *Add the folder above it*; done, both sources list the volume, and it must get its press."""
    store, _d, src = lib()
    folder = _page_folder(os.path.join(src, VOLUME))
    roots = [store.add_source(folder), store.add_source(src)]
    for root in roots:
        _look(store, "ja", root, first=True)
    notes = sources.notes("ja", store)
    both = [dict(v, root=r) for r in roots for v in notes[r]["raw"]]
    assert [v["outside"] for v in both] == [True, False]
    for listed in (both, both[::-1]):
        (one,) = manga_pages.one_each(listed)
        assert one["outside"] is False and one["root"] == roots[1]


# --- Anki Miner reads one -------------------------------------------------------------------------------------------- #
@pytest.fixture
def fake(monkeypatch, tmp_path):
    plan, log = tmp_path / "plan.json", tmp_path / "calls.log"
    monkeypatch.setattr(manga_pages, "_MINERS", {})
    monkeypatch.setattr(manga_pages, "_NOTES", {})
    monkeypatch.setattr(manga_pages, "_card", [True])
    monkeypatch.setattr(manga_pages, "_driver", lambda: "a card's")          # (an NVIDIA card here, whatever this PC has)
    monkeypatch.setenv("FAKE_ANKI_MINER_PLAN", str(plan))
    monkeypatch.setenv("FAKE_ANKI_MINER_LOG", str(log))
    monkeypatch.setenv("ANKI_MINER_HOME", str(tmp_path / "am-home"))
    monkeypatch.setattr(anki_miner, "POLL_S", 0.05)
    models = tmp_path / "am-home" / "uv" / "model_cache"
    (models / "huggingface").mkdir(parents=True)             # (a volume was read here before)

    class Fake:
        home = models

        def set(self, **values):
            values.setdefault("app", "3.13.0")
            values.setdefault("features", ["named-words-whitelisted", "ocr", "setup-speech-ocr"])
            plan.write_text(json.dumps(values, ensure_ascii=False), encoding="utf-8")

        def calls(self, command):
            if not log.exists():
                return []
            got = [json.loads(line).get("argv") for line in log.read_text(encoding="utf-8").splitlines()]
            return [a for a in got if a and len(a) > 1 and a[1] == command]
    return Fake()


def _text(language, tmp_path, pages=45):
    path = _mokuro(str(tmp_path / "text.mokuro"), _pages(pages, language))
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def _read(volume, language="ja", **kw):
    return manga_pages.read(language, volume, {}, path=FAKE, **kw)


@pytest.mark.parametrize("language", LANGUAGES)
def test_a_volume_read_comes_in_at_the_next_look_once_and_its_row_says_the_pages_not_read(
        lib, fake, language, tmp_path, monkeypatch):
    store, _d, src = lib(language)
    volume = _page_folder(os.path.join(src, "棚", VOLUME))
    root = store.add_source(src)
    _look(store, language, root, first=True)
    fake.set(ocr={"installed": True, "volumes": {VOLUME: {"text": _text(language, tmp_path), "pages": 45,
                                                          "pages_failed": 2}}})
    jobs = []
    real = anki_miner.start

    def start(exe, args, out, **kw):
        with open(args[1], encoding="utf-8") as f:
            jobs.append(json.load(f))
        return real(exe, args, out, **kw)
    monkeypatch.setattr(anki_miner, "start", start)
    before = sorted(os.listdir(volume))
    got = _read(volume, language)
    assert got == {"done": True, "pages": 45, "pages_failed": 2}
    job, again = jobs
    assert again == job, "the pages lost, once more without the graphics card"
    (episode,) = job["episodes"]
    assert set(job) <= {"schema", "run_dir", "profile", "language", "episodes"} and job["schema"] == 1
    assert job["language"] == language and set(episode) == {"run_id", "volume"}
    assert os.path.isabs(episode["volume"]) and os.path.isabs(job["run_dir"])
    assert sorted(os.listdir(volume)) == before, "no page changed"
    assert not os.path.exists(job["run_dir"]), "Anki Miner's run folder gone"
    monkeypatch.setattr(sources, "SETTLE_S", 0)          # (its few seconds' wait for a file just written)
    _look(store, language, root)
    items = store.conn.execute("SELECT id, rel_path FROM items ORDER BY id").fetchall()
    assert len(items) == 2 and _raw(store, language) == {}
    _look(store, language, root)
    assert len(store.conn.execute("SELECT id FROM items").fetchall()) == 2, "once"
    manga_pages.tidy(store, language)
    said = [manga_pages.note(rel, language) for _i, rel in items]
    assert sorted(said, key=str) == [2, None], "said on the volume's first part alone: a title's row counts it once"


def test_progress_is_said_and_a_second_press_meanwhile_starts_nothing(lib, fake, tmp_path):
    _store, _d, src = lib()
    one, two = _page_folder(os.path.join(src, "one")), _page_folder(os.path.join(src, "two"))
    answer = {"text": _text("ja", tmp_path), "pages": 45, "pages_failed": 0}
    fake.set(ocr={"installed": True, "volumes": {"one": answer, "two": answer}, "hold": 1.0})
    said, first = [], []
    t = threading.Thread(target=lambda: first.append(_read(one, on_progress=said.append)))
    t.start()
    try:
        deadline = time.monotonic() + 10
        while 40 not in said and time.monotonic() < deadline:
            time.sleep(0.01)
        assert 40 in said
        assert _read(two) == {"busy": True} and _read(one) == {"busy": True}
        assert manga_pages.record("ja", one)["status"] == manga_pages.RUNNING
    finally:
        t.join(20)
    assert first and first[0]["done"] and len(fake.calls("ocr")) == 1 and not os.path.exists(two + ".mokuro")


def test_a_stop_ends_it_and_the_press_is_there_again(lib, fake):
    _store, _d, src = lib()
    volume = _page_folder(os.path.join(src, VOLUME))
    fake.set(ocr={"installed": True, "volumes": {}, "hold": 5.0})
    going = []
    got = _read(volume, stop=lambda: bool(going), on_progress=going.append)
    assert got == {"stopped": True} and not os.path.exists(volume + ".mokuro")
    assert manga_pages.record("ja", volume)["status"] == manga_pages.STOPPED
    assert manga_pages.why("ja", volume)
    fake.set(ocr={"installed": True, "volumes": {VOLUME: {"text": {}, "pages": 12, "pages_failed": 0}}})
    assert _read(volume)["done"], "the stop's file is never the next run's"


# (Anki Miner 3.13's own words for a broken `.cbz`, 2026-12-24, its middle cut: mokuro's last 50 lines, coloured)
BROKEN = """mokuro did not produce broken.mokuro.
\x1b[36m│   │    └ \x1b[0m\x1b[36m\x1b[1m<function main at 0x0000015F777000E0>\x1b[0m
  File "C:\\uv\\mokuro\\Lib\\site-packages\\mokuro\\__main__.py", line 7, in main
    fire.Fire(run)
    │    │    └ <function run at 0x0000015F777039C0>
> File "C:\\uv\\mokuro\\Lib\\site-packages\\mokuro\\run.py", line 136, in run
    volume.unzip(tmp_dir)
    raise BadZipFile("File is not a zip file")
          └ <class 'zipfile.BadZipFile'>
\x1b[31m\x1b[1mzipfile.BadZipFile\x1b[0m:\x1b[1m File is not a zip file\x1b[0m
\x1b[32m2026-12-24 07:32:41.497\x1b[0m | \x1b[1mINFO    \x1b[0m | \x1b[36mmokuro.run\x1b[0m:\x1b[36mrun\x1b[0m:\x1b[36m146\x1b[0m - \x1b[1mProcessed successfully: 0/1\x1b[0m"""


def test_a_failure_keeps_the_real_reason_as_one_plain_line(lib, fake):
    _store, _d, src = lib()
    volume = _page_folder(os.path.join(src, VOLUME))
    fake.set(ocr={"installed": True, "message": BROKEN})
    got = _read(volume)
    assert got == {"failed": "File is not a zip file"} and manga_pages.why("ja", volume) == got["failed"]


@pytest.mark.parametrize("words, line", [
    ("mokuro did not produce x.mokuro.\nTraceback (most recent call last):\n  File x\ntorch.OutOfMemoryError: CUDA out of "
     "memory. Tried to allocate 2 GiB", "CUDA out of memory. Tried to allocate 2 GiB"),
    ("mokuro did not produce x.mokuro.\n2026-12-24 07:32:41.497 | ERROR    | mokuro.run:run:75 - Invalid path: D:\\m\\x\n"
     "2026-12-24 07:32:41.497 | INFO     | mokuro.run:run:80 - done", "Invalid path: D:\\m\\x"),
    ("mokuro did not produce x.mokuro.\nTraceback (most recent call last):\nMemoryError", "MemoryError"),
    ("mokuro did not produce x.mokuro.\nTraceback (most recent call last):\nKeyError: 'img'", "KeyError: 'img'"),
    ("mokuro did not produce x.mokuro (exit code 1).\nmodel.safetensors: 100%|███| 444M/444M",
     "mokuro did not produce x.mokuro (exit code 1)."),
    ("mokuro did not produce x.mokuro (exit code 9).\n2026-12-24 07:32:41.497 | INFO     | mokuro.run:run:80 - Scanning",
     "mokuro did not produce x.mokuro (exit code 9)."),
    ("mokuro timed out after 6 hours on x", "mokuro timed out after 6 hours on x"),
    ("", "Anki Miner couldn't read it")])
def test_the_reason_is_found_in_what_anki_miner_says(words, line):
    assert manga_pages._plain(words) == line


def test_a_run_no_one_holds_any_more_was_interrupted(lib, fake):
    _store, _d, src = lib()
    volume = _page_folder(os.path.join(src, VOLUME))
    manga_pages._write("ja", volume, status=manga_pages.RUNNING)
    assert manga_pages.why("ja", volume) == manga_pages.INTERRUPTED


def test_a_mokuro_come_between_the_look_and_the_press_is_never_read_over(lib, fake):
    _store, _d, src = lib()
    for volume, out in ((_page_folder(os.path.join(src, "one")), "one.mokuro"),
                        (_archive(os.path.join(src, "two.cbz"), ["1.jpg"]), "two.mokuro")):
        fake.set(ocr={"installed": True, "volumes": {os.path.basename(volume): {"text": {}, "pages": 1,
                                                                                "pages_failed": 0}}})
        with open(os.path.join(src, out), "w", encoding="utf-8") as f:
            f.write("theirs")
        assert _read(volume) == {"has_text": True}
        with open(os.path.join(src, out), encoding="utf-8") as f:
            assert f.read() == "theirs"
    assert not fake.calls("ocr")
    assert _read(os.path.join(src, "gone")) == {"gone": True}


@pytest.mark.parametrize("kind", ["folder", "cbz"])
def test_a_mokuro_come_while_the_pages_are_read_is_never_replaced(lib, fake, kind):
    """Why: Anki Miner writes over whatever is there when it is done; the learner's own text would be gone."""
    _store, _d, src = lib()
    volume = _page_folder(os.path.join(src, VOLUME)) if kind == "folder" else \
        _archive(os.path.join(src, "two.cbz"), ["1.jpg"])
    out = manga_pages.output(volume)
    fake.set(ocr={"installed": True, "hold": 4.0,
                  "volumes": {os.path.basename(volume): {"text": {}, "pages": 12, "pages_failed": 0}}})

    def theirs(_pct):
        if not os.path.exists(out):
            with open(out, "w", encoding="utf-8") as f:
                f.write("theirs")
    assert _read(volume, on_progress=theirs) == {"has_text": True}
    assert len(fake.calls("ocr")) == 1
    with open(out, encoding="utf-8") as f:
        assert f.read() == "theirs"
    assert manga_pages.why("ja", volume) is None
    assert manga_pages.offered("ja", [{"path": volume}], {}, path=FAKE) is None, "it has its text: no line, no press"


def test_the_mokuro_anki_miner_writes_itself_is_never_taken_for_the_learners(lib, fake):
    """Why: it is there a moment before Anki Miner has ended."""
    _store, _d, src = lib()
    volume = _page_folder(os.path.join(src, VOLUME))
    fake.set(ocr={"installed": True, "linger": 1.5, "volumes": {VOLUME: {"text": {}, "pages": 12, "pages_failed": 1}}})
    assert _read(volume) == {"done": True, "pages": 12, "pages_failed": 1}


def _theirs(folder, name, language="ja", **top):
    """A volume the learner has the text of already, beside the one read -> (its path, its bytes and time)."""
    path = _mokuro(os.path.join(folder, name + ".mokuro"), _pages(3, language), **top)
    return path, _as_it_is(path)


def _as_it_is(path):
    with open(path, "rb") as f:
        return f.read(), os.stat(path).st_mtime_ns


@pytest.mark.parametrize("language, kind", [("ja", "folder"), ("ja", "cbz"), ("zh", "nested")])
def test_a_volume_is_read_whatever_its_name_and_only_its_text_comes_into_its_folder(lib, fake, tmp_path, language, kind):
    """Why: uv's launcher of mokuro turned a Japanese name into `???` on an English Windows, so no manga was read there; and
    mokuro gives every `.mokuro` in the folder one title id, so a manga reader showed a shelf of series as one."""
    _store, _d, src = lib(language)
    name = {"ja": "灯 第02巻", "zh": "城南新闻"}[language]
    volume = _archive(os.path.join(src, name + ".cbz"), ["1.jpg"]) if kind == "cbz" else _page_folder(
        os.path.join(src, name))
    if kind == "nested":
        _page_folder(os.path.join(volume, "第一章"))
    title = os.path.basename(src)
    one = _theirs(src, "灯 第01巻", language, title=title, title_uuid="the series")
    two = _theirs(src, "海の音", language, title="海の音", title_uuid="b")
    before = {os.path.relpath(os.path.join(d, f), src) for d, _s, fs in os.walk(src) for f in fs}
    fake.set(ocr={"installed": True, "title_id": "t",
                  "volumes": {name: {"text": _text(language, tmp_path), "pages": 45, "pages_failed": 0}}})
    assert _read(volume, language)["done"]
    now = {os.path.relpath(os.path.join(d, f), src) for d, _s, fs in os.walk(src) for f in fs}
    assert now - before == {name + ".mokuro"} and not before - now
    assert _as_it_is(one[0]) == one[1] and _as_it_is(two[0]) == two[1]
    with open(os.path.join(src, name + ".mokuro"), encoding="utf-8") as f:
        text = json.load(f)
    assert (text["title"], text["volume"], text["title_uuid"]) == (title, name, "the series")
    assert os.listdir(manga_pages._stages(language)) == []


@pytest.mark.parametrize("ending", ["stopped", "a crash"])
def test_a_read_that_ends_early_leaves_nothing_half_done_and_keeps_the_pages_read(lib, fake, monkeypatch, ending):
    """Why: half a `.mokuro` beside the volume hid it for good; and a long read begun again starts from its first page."""
    store, _d, src = lib()
    volume = _page_folder(os.path.join(src, VOLUME))
    fake.set(ocr={"installed": True, "half": True})
    half = lambda: any("volume.mokuro" in fs for _p, _s, fs in os.walk(manga_pages._stages("ja")))      # noqa: E731
    with monkeypatch.context() as cut:
        if ending == "a crash":
            cut.setattr(manga_pages, "_no_copies", lambda _l: None)
        assert _read(volume, stop=half) == {"stopped": True}
    (kept,) = os.listdir(manga_pages._stages("ja"))
    kept = os.path.join(manga_pages._stages("ja"), kept)
    os.makedirs(os.path.join(kept, "_ocr", "volume"), exist_ok=True)
    manga_pages.tidy(store, "ja")
    assert os.listdir(kept) == ["_ocr"] and os.listdir(src) == [VOLUME]
    assert manga_pages._stage("ja", volume, lambda: False) == os.path.join(kept, "volume")
    assert os.path.isdir(os.path.join(kept, "_ocr", "volume")), "the next read goes on from it"
    manga_pages._stage("ja", _page_folder(os.path.join(src, "もう一冊")), lambda: False)
    assert not os.path.exists(kept), "one volume's at a time"


@pytest.mark.parametrize("old_card, got", [(True, {"done": True, "pages": 45, "pages_failed": 0}),
                                           ("and more", {"failed": manga_pages.NO_PAGE})])
def test_a_graphics_card_that_reads_no_page_is_left_out_and_no_empty_text_comes_in(
        lib, fake, tmp_path, monkeypatch, old_card, got):
    """Why: the PyTorch mokuro gets has nothing for an older NVIDIA card (a GTX 1060): every page failed, and Anki Miner
    called it done with an empty text."""
    _store, _d, src = lib()
    volume = _page_folder(os.path.join(src, VOLUME))
    fake.set(ocr={"installed": True, "old_card": old_card,
                  "volumes": {VOLUME: {"text": _text("ja", tmp_path), "pages": 45, "pages_failed": 0}}})
    assert _read(volume) == got and len(fake.calls("ocr")) == 2
    assert os.path.exists(manga_pages.output(volume)) is (old_card is True)
    if old_card is True:
        assert _read(_page_folder(os.path.join(src, "次の巻")))["done"] and len(fake.calls("ocr")) == 3, "known by now"


def test_a_stopped_read_goes_on_with_no_page_lost_on_a_card_that_reads_none(lib, fake, tmp_path):
    """Why (seen on a GTX 1060): the 6 pages read before the stop hid that the card failed the other 26: *done*."""
    _store, _d, src = lib()
    volume = _page_folder(os.path.join(src, VOLUME))
    kept = os.path.join(os.path.dirname(manga_pages._stage("ja", volume, lambda: False)), "_ocr", "volume")
    os.makedirs(kept)
    for n in range(6):
        open(os.path.join(kept, f"{n:03}.json"), "w").close()
    fake.set(ocr={"installed": True, "old_card": True,
                  "volumes": {"x": {"text": _text("ja", tmp_path), "pages": 45, "pages_failed": 0}}})
    assert _read(volume) == {"done": True, "pages": 45, "pages_failed": 0} and len(fake.calls("ocr")) == 2
    assert manga_pages._load(manga_pages.CARD)["failed"]["times"] == 1


def test_pages_a_good_card_loses_are_read_on_the_processor_and_the_card_is_kept(lib, fake, tmp_path):
    _store, _d, src = lib()
    text = {"text": _text("ja", tmp_path), "pages": 45, "pages_failed": 0}
    fake.set(ocr={"installed": True, "card_loses": 2, "volumes": {"x": text}})
    assert _read(_page_folder(os.path.join(src, VOLUME))) == {"done": True, "pages": 45, "pages_failed": 0}
    assert len(fake.calls("ocr")) == 2 and manga_pages._card_reads("3.13.0")


def test_a_page_no_one_can_read_is_tried_once_on_a_computer_with_no_graphics_card(lib, fake, tmp_path, monkeypatch):
    _store, _d, src = lib()
    monkeypatch.setattr(manga_pages, "_driver", lambda: None)
    fake.set(ocr={"installed": True, "volumes": {"x": {"text": _text("ja", tmp_path), "pages": 45, "pages_failed": 2}}})
    assert _read(_page_folder(os.path.join(src, VOLUME)))["pages_failed"] == 2 and len(fake.calls("ocr")) == 1


@pytest.mark.parametrize("crash, got, starts", [(3, {"done": True, "pages": 45, "pages_failed": 0}, 4),
                                                ("always", {"failed": manga_pages.CRASHED}, 2)])
def test_a_page_reader_that_crashes_goes_on_while_it_gains_pages_and_is_said_in_plain_words(
        lib, fake, tmp_path, crash, got, starts):
    """Why (seen twice in 32 pages): mokuro crashed at a page it reads the next time, so a long volume meets several; the
    line named an exit code."""
    _store, _d, src = lib()
    fake.set(ocr={"installed": True, "crash": crash,
                  "volumes": {"x": {"text": _text("ja", tmp_path), "pages": 45, "pages_failed": 0}}})
    assert _read(_page_folder(os.path.join(src, VOLUME))) == got and len(fake.calls("ocr")) == starts


def test_a_reading_with_no_page_in_it_is_never_brought_in(lib, fake):
    _store, _d, src = lib()
    volume = _page_folder(os.path.join(src, VOLUME))
    fake.set(ocr={"installed": True, "volumes": {"x": {"text": {"pages": []}, "pages": 0, "pages_failed": 0}}})
    assert _read(volume) == {"failed": manga_pages.NO_PAGE} and not os.path.exists(manga_pages.output(volume))


def test_a_fault_before_the_copy_is_one_line_too_and_the_next_press_reads(lib, fake, monkeypatch):
    _store, _d, src = lib()
    volume = _page_folder(os.path.join(src, VOLUME))
    fake.set(ocr={"installed": True, "volumes": {"x": {"text": {}, "pages": 12, "pages_failed": 0}}})

    real = os.makedirs

    def full(path, **kw):
        if "manga-pages-run" in path:
            raise OSError(28, "No space left on device")
        real(path, **kw)
    with monkeypatch.context() as broken:
        broken.setattr(manga_pages.os, "makedirs", full)
        assert _read(volume) == {"failed": manga_pages.DISK_FULL}
    assert _read(volume)["done"]


def test_a_folder_that_takes_no_file_is_said_before_the_long_read(lib, fake, monkeypatch):
    _store, _d, src = lib()
    volume = _page_folder(os.path.join(src, VOLUME))
    monkeypatch.setattr(manga_pages, "_takes_a_file", lambda _l, _v: False)
    fake.set(ocr={"installed": True})
    assert _read(volume) == {"failed": manga_pages.CLOSED_FOLDER} and not fake.calls("ocr")


def _all(folder):
    return sorted(os.path.relpath(os.path.join(d, f), folder).replace("\\", "/") for d, _s, fs in os.walk(folder) for f in fs)


@pytest.mark.parametrize("language, kind", [("ja", "cbz"), ("zh", "folder")])
def test_a_slow_copy_says_its_percent_and_a_cancel_ends_it_before_anki_miner_starts(lib, fake, monkeypatch, language, kind):
    """Why: a big volume on a slow share was copied with nothing shown, and *Cancel* waited for all of it."""
    _store, _d, src = lib(language)
    names = [f"{n:03}.jpg" for n in range(12)]
    volume = _archive(os.path.join(src, "灯.cbz"), names) if kind == "cbz" else _page_folder(os.path.join(src, "城南新闻"))
    before = _all(src)
    monkeypatch.setattr(manga_pages, "COPY_SAID_S", -1)
    fake.set(ocr={"installed": True, "volumes": {"x": {"text": {}, "pages": 12, "pages_failed": 0}}})
    said = []
    assert _read(volume, language, stop=lambda: len(said) > 2, on_copy=said.append) == {"stopped": True}
    assert len(said) == 3 and 0 < said[0] < said[2] < 50 and not fake.calls("ocr")
    assert _all(src) == before and _all(manga_pages._stages(language)) == []
    reading = []
    assert _read(volume, language, on_copy=said.append, on_progress=reading.append)["done"]
    assert said[-1] == 99 and reading[0] is None, "then it says it reads, with no percent of the copy's"


def test_a_copy_done_at_once_says_nothing_of_itself(lib, fake):
    _store, _d, src = lib()
    fake.set(ocr={"installed": True, "volumes": {"x": {"text": {}, "pages": 12, "pages_failed": 0}}})
    said = []
    assert _read(_page_folder(os.path.join(src, VOLUME)), on_copy=said.append)["done"] and said == []


@pytest.mark.parametrize("language, kind", [("ja", "folder"), ("zh", "cbz")])
def test_too_little_room_is_said_before_anything_is_copied(lib, fake, monkeypatch, language, kind):
    _store, _d, src = lib(language)
    volume = _page_folder(os.path.join(src, VOLUME)) if kind == "folder" else _archive(
        os.path.join(src, "城南新闻.cbz"), ["1.jpg"])
    fake.set(ocr={"installed": True})
    monkeypatch.setattr(manga_pages.shutil, "disk_usage", lambda _p: type("Usage", (), {"free": 120 * 2 ** 20}))
    got = _read(volume, language)
    assert "not enough room on drive" in got["failed"] and "::" not in got["failed"] and "0.2 GB" in got["failed"] and "0.1 GB is free" in got["failed"]
    assert manga_pages.why(language, volume) == got["failed"] and not fake.calls("ocr")
    assert _all(manga_pages._stages(language)) == []


def test_a_disk_that_fills_while_it_copies_is_said_in_plain_words(lib, fake, monkeypatch):
    _store, _d, src = lib()
    fake.set(ocr={"installed": True})

    def full(_path, _to):
        raise OSError(28, "No space left on device")
        yield
    monkeypatch.setattr(manga_pages, "_copied", full)
    assert _read(_page_folder(os.path.join(src, VOLUME))) == {"failed": manga_pages.DISK_FULL}


def test_what_a_crash_left_goes_at_the_next_look_whichever_library_is_shown(lib, fake, tmp_path):
    """Why: a volume's copy is hundreds of megabytes; and half a file of ours beside a volume is no one's to clean up."""
    store, _d, src = lib()
    volume = _page_folder(os.path.join(src, "城南新闻"))
    theirs = os.path.join(src, "城南新闻.mokuro.part")
    with open(theirs, "w", encoding="utf-8") as f:
        f.write("the learner's own")
    assert manga_pages._stage("zh", volume, lambda: False)
    os.makedirs(os.path.join(manga_pages._run_dir("zh"), "volume"))
    ours, away = manga_pages._part("zh", volume), manga_pages._part("zh", str(tmp_path / "away" / "巻"))
    open(ours, "w").close()
    manga_pages.tidy(store, "ja")
    assert _all(manga_pages._stages("zh")) == [] and not os.path.exists(manga_pages._run_dir("zh"))
    assert not os.path.exists(ours) and manga_pages._load("zh")["parts"] == [away], "a share that is away is asked again"
    with open(theirs, encoding="utf-8") as f:
        assert f.read() == "the learner's own"
    assert len(_all(volume)) == 12


def test_nothing_is_written_over_a_file_of_the_learners_whatever_its_name(lib, fake, monkeypatch):
    _store, _d, src = lib()
    volume = _page_folder(os.path.join(src, VOLUME))
    held = {}
    for name in (VOLUME + ".mokuro.part", VOLUME + ".mokuro.tmp", VOLUME + ".mokuro.bak"):
        with open(os.path.join(src, name), "w", encoding="utf-8") as f:
            f.write(name)
        held[name] = _as_it_is(os.path.join(src, name))
    fake.set(ocr={"installed": True, "volumes": {"x": {"text": {}, "pages": 12, "pages_failed": 0}}})
    real, out = os.rename, manga_pages.output(volume)

    def late(a, b):                                     # theirs comes in the last moment of all
        if b == out:
            with open(out, "w", encoding="utf-8") as f:
                f.write("theirs")
        real(a, b)
    monkeypatch.setattr(manga_pages.os, "rename", late)
    assert _read(volume) == {"has_text": True}
    with open(out, encoding="utf-8") as f:
        assert f.read() == "theirs"
    assert {n: _as_it_is(os.path.join(src, n)) for n in held} == held
    assert sorted(os.listdir(src)) == sorted([VOLUME, VOLUME + ".mokuro", *held]) and not manga_pages._load("ja")["parts"]


def test_a_folder_that_goes_while_it_is_read_is_said_and_the_pages_read_are_kept(lib, fake, monkeypatch):
    _store, _d, src = lib()
    fake.set(ocr={"installed": True, "volumes": {"x": {"text": {}, "pages": 12, "pages_failed": 0}}})

    def gone(*_a):
        raise FileNotFoundError(2, "The network path was not found")
    monkeypatch.setattr(manga_pages, "_bring", gone)
    assert _read(_page_folder(os.path.join(src, VOLUME))) == {"failed": manga_pages.CLOSED_FOLDER}
    (kept,) = os.listdir(manga_pages._stages("ja"))
    assert os.listdir(os.path.join(manga_pages._stages("ja"), kept)) == ["_ocr"]


def test_an_archives_pages_have_the_names_mokuro_gives_them(lib):
    """Why: a manga reader finds a line's picture by its name: a lone folder named as the archive is no part of it."""
    _store, _d, src = lib()
    alone = _archive(os.path.join(src, "灯.cbz"), ["灯/001.jpg", "灯/第一章/002.png", "灯/ComicInfo.xml", "灯/._001.jpg"])
    kept = _archive(os.path.join(src, "海.cbz"), ["海/001.jpg", "ComicInfo.xml"])
    assert _all(manga_pages._stage("ja", alone, lambda: False)) == ["001.jpg", "第一章/002.png"]
    assert _all(manga_pages._stage("ja", kept, lambda: False)) == ["海/001.jpg"]


@pytest.mark.parametrize("change", ["another scan", "renamed", "swapped"])
def test_pages_changed_since_a_stopped_read_are_read_from_the_first(lib, change):
    """Why: mokuro takes a page's text from its cache by the page's name alone."""
    _store, _d, src = lib()
    volume = _page_folder(os.path.join(src, VOLUME))
    first = os.path.dirname(manga_pages._stage("ja", volume, lambda: False))
    manga_pages._no_copies("ja")
    assert os.path.dirname(manga_pages._stage("ja", volume, lambda: False)) == first
    page, other = (os.path.join(volume, n) for n in ("001.jpg", "002.jpg"))
    if change == "another scan":
        with open(page, "wb") as f:                     # (as long as it was, and older than the newest page)
            f.write(b"y")
        os.utime(page, (time.time() - 9999,) * 2)
    elif change == "renamed":
        os.rename(page, os.path.join(volume, "013.jpg"))
    else:
        os.utime(other, (time.time() - 9999,) * 2)
        manga_pages._no_copies("ja")
        first = os.path.dirname(manga_pages._stage("ja", volume, lambda: False))
        os.rename(page, page + "x"), os.rename(other, page), os.rename(page + "x", other)
    assert os.path.dirname(manga_pages._stage("ja", volume, lambda: False)) != first and not os.path.exists(first)


def test_a_folder_that_cant_be_listed_is_never_read_with_pages_missing(lib, monkeypatch):
    _store, _d, src = lib()
    volume = _page_folder(os.path.join(src, VOLUME))
    _page_folder(os.path.join(volume, "第二章"))
    real = os.scandir

    def scandir(path):
        if str(path).endswith("第二章"):
            raise PermissionError(13, "Permission denied")
        return real(path)
    monkeypatch.setattr(os, "scandir", scandir)
    with pytest.raises(PermissionError):
        manga_pages._stage("ja", volume, lambda: False)


def test_a_graphics_card_that_never_reads_isnt_tried_at_every_start(lib, fake, tmp_path, monkeypatch):
    """Why: a learner with an older card paid a whole failed try at each start of Surasura."""
    _store, _d, src = lib()
    text = {"text": _text("ja", tmp_path), "pages": 45, "pages_failed": 0}
    fake.set(ocr={"installed": True, "old_card": True, "volumes": {"x": text}})
    calls = []

    def start(name):                                    # Surasura started anew, and one volume read
        manga_pages._card[0] = True
        at = len(fake.calls("ocr"))
        assert _read(_page_folder(os.path.join(src, name)))["done"]
        calls.append(len(fake.calls("ocr")) - at)
    start("一"), start("二"), start("三")
    assert calls == [2, 2, 1], "one failure alone can be a game holding the card"
    monkeypatch.setattr(manga_pages, "_driver", lambda: "a new card's")
    start("四")
    assert calls[-1] == 2, "a new card is tried"
    start("五"), start("六")
    assert calls[-2:] == [2, 1]
    monkeypatch.setattr(manga_pages, "CARD_AGAIN_S", 0.0)
    start("七")
    assert calls[-1] == 2, "tried once in a month: two games in a row must not shut a good card out for good"
    manga_pages._card[0] = True
    fake.set(ocr={"installed": True, "old_card": "and more", "volumes": {"x": text}})
    assert _read(_page_folder(os.path.join(src, "八"))) == {"failed": manga_pages.NO_PAGE}
    assert not manga_pages._load(manga_pages.CARD).get("failed"), "pages no one can read are no fault of the card's"


def test_a_press_while_what_a_crash_left_is_cleared_waits_for_it_and_reads(lib, fake):
    _store, _d, src = lib()
    volume = _page_folder(os.path.join(src, VOLUME))
    fake.set(ocr={"installed": True, "volumes": {"x": {"text": {}, "pages": 12, "pages_failed": 0}}})
    got, t = [], threading.Thread(target=lambda: got.append(_read(volume)))
    with manga_pages._read_lock:
        assert manga_pages.pressed("ja", {}, FAKE) == manga_pages.READY
        t.start()
        time.sleep(0.2)
        assert t.is_alive()
    t.join(20)
    assert got and got[0]["done"]


def test_no_anki_miner_or_one_without_ocr_never_starts(lib, fake, monkeypatch):
    _store, _d, src = lib()
    volume = _page_folder(os.path.join(src, VOLUME))
    monkeypatch.setattr(anki_miner, "find", lambda settings: None)
    assert manga_pages.offer("ja", {}) == manga_pages.NO_MINER
    assert manga_pages.read("ja", volume, {}) == {"no_miner": manga_pages.NO_MINER}
    fake.set(features=["named-words-whitelisted"], app="3.12.0")
    assert manga_pages.offer("ja", {}, path=FAKE) == manga_pages.OLD_MINER
    assert _read(volume) == {"no_miner": manga_pages.OLD_MINER} and not fake.calls("ocr")


def test_the_page_reader_missing_is_said_never_installed_by_itself(lib, fake):
    _store, _d, src = lib()
    volume = _page_folder(os.path.join(src, VOLUME))
    fake.set(ocr={"installed": False})
    assert manga_pages.ready("ja", {}, path=FAKE) is False
    assert manga_pages.pressed("ja", {}, path=FAKE) == manga_pages.NO_READER
    assert _read(volume) == {"no_reader": True} and not fake.calls("setup")


@pytest.mark.parametrize("language", LANGUAGES)
def test_the_first_reads_models_are_never_downloaded_without_a_yes(lib, fake, language, monkeypatch):
    """Why: its page reader installed but never used, Anki Miner's first read downloads about 1 GB by itself."""
    monkeypatch.delenv("HF_HOME", raising=False)
    _store, _d, src = lib(language)
    volume = _page_folder(os.path.join(src, VOLUME))
    fake.set(ocr={"installed": True, "volumes": {VOLUME: {"text": {}, "pages": 12, "pages_failed": 0}}})
    assert manga_pages.pressed(language, {}, path=FAKE) == manga_pages.READY
    (fake.home / "huggingface").rmdir()
    fake.home.rmdir()
    assert manga_pages.pressed(language, {}, path=FAKE) == manga_pages.NO_MODELS
    assert _read(volume, language) == {"no_models": True} and not fake.calls("ocr")
    assert _read(volume, language, yes=manga_pages.NO_MODELS)["done"]


def test_a_chinese_volume_read_first_leaves_the_japanese_model_to_ask_about(fake, monkeypatch):
    """Why: Chinese pages use only mokuro's text finder, which makes the folder; the Japanese model is still to come."""
    monkeypatch.delenv("HF_HOME", raising=False)
    fake.set(ocr={"installed": True})
    (fake.home / "huggingface").rmdir()
    assert manga_pages.pressed("zh", {}, path=FAKE) == manga_pages.READY
    assert manga_pages.pressed("ja", {}, path=FAKE) == manga_pages.NO_MODELS


def test_a_press_during_the_install_is_told_one_is_being_read_and_starts_nothing(lib, fake):
    """Why: it asked for the 3 GB again, then said it didn't install."""
    _store, _d, src = lib()
    one, two = _page_folder(os.path.join(src, "one")), _page_folder(os.path.join(src, "two"))
    fake.set(ocr={"installed": False}, ocr_setup="hang")
    said, first, stop = [], [], threading.Event()
    t = threading.Thread(target=lambda: first.append(_read(
        one, yes=manga_pages.NO_READER, on_install=said.append, stop=stop.is_set)))
    t.start()
    try:
        deadline = time.monotonic() + 10
        while 25 not in said and time.monotonic() < deadline:
            time.sleep(0.01)
        assert 25 in said
        assert manga_pages.pressed("ja", {}, path=FAKE) == manga_pages.BUSY
        assert _read(two, yes=manga_pages.NO_READER) == {"busy": True}
    finally:
        stop.set()
        t.join(20)
    assert first == [{"stopped": True}] and len(fake.calls("setup")) == 1 and not fake.calls("ocr")


def test_the_yes_installs_the_page_reader_then_reads(lib, fake):
    _store, _d, src = lib()
    volume = _page_folder(os.path.join(src, VOLUME))
    fake.set(ocr={"installed": False, "volumes": {VOLUME: {"text": {}, "pages": 12, "pages_failed": 0}}})
    assert _read(volume, yes=manga_pages.NO_READER)["done"]
    fake.set(ocr={"installed": False}, ocr_setup="failed")
    os.remove(volume + ".mokuro")
    os.remove(fake.home.parent.parent / "fake-ocr.json")
    assert _read(volume, yes=manga_pages.NO_READER) == {"not_installed": "the download failed"}


@pytest.mark.parametrize("during", ["install", "read"])
def test_waiting_that_fails_ends_anki_miner_before_another_can_start(lib, fake, during, monkeypatch):
    """Why: left running, it would write beside the volume while the next one is read."""
    _store, _d, src = lib()
    volume = _page_folder(os.path.join(src, VOLUME))
    fake.set(ocr={"installed": during == "read", "volumes": {}, "hold": 20.0}, ocr_setup="hang")
    procs, real = [], anki_miner.start
    monkeypatch.setattr(anki_miner, "start", lambda *a, **k: procs.append(real(*a, **k)) or procs[-1])

    def broken(pct):
        if pct is not None:
            raise RuntimeError("the window is gone")
    got = _read(volume, on_progress=broken, on_install=broken,
                yes=manga_pages.NO_READER if during == "install" else None)
    assert "the window is gone" in (got.get("failed") or got.get("not_installed"))
    assert len(procs) == 1 and procs[0].poll() is not None, "ended"
    assert manga_pages.pressed("ja", {}, path=FAKE) != manga_pages.BUSY


@pytest.mark.parametrize("language", LANGUAGES)
def test_its_install_is_anki_miners_own_and_judged_by_its_page_reader_alone(lib, fake, language):
    fake.set(ocr={"installed": False}, ocr_setup="video-failed")
    assert manga_pages.install(language, {}, path=FAKE) is None
    (call,) = fake.calls("setup")
    assert "--ocr" in call and "--speech-model" not in call and call[call.index("--language") + 1] == language
    assert manga_pages.ready(language, {}, path=FAKE) is True


OWN = {"ja": ("大辞林 第四版", "Jitendex.org [2026-06-06]"), "zh": ("现代汉语词典", "汉语大词典 [2025-01-01]")}
TWIN = {"ja": "JMdict [2024-03-01]", "zh": "CC-CEDICT [2024-03-01]"}
SLOT = {"ja": "jmdict-english", "zh": "cc-cedict"}


def _dictionaries(home, language, *names, slot=None, mines=None, lists=()):
    """The learner's Anki Miner: `names` on disk in their order, every second one switched off, the recommended one
    last (`slot`: its index's version); `mines`: the language it mines."""
    from app import own_dicts
    chain = []
    for n, name in enumerate(names + (("the recommended one",) if slot else ())):
        dict_id = f"own-{n}" if n < len(names) else SLOT[language]
        folder = home / "dicts" / dict_id
        folder.mkdir(parents=True)
        (folder / "meta.json").write_text(json.dumps({"source_name": name, "schema_version": str(slot or 7)},
                                                     ensure_ascii=False), encoding="utf-8")
        chain.append({"dict_id": dict_id, "enabled": n % 2 == 0})
    config = {"language": mines or language, "dictionary_chain": chain}
    for kind, ids in own_dicts.LISTS[language].items() if lists else ():
        config[kind] = [{"source_id": i, "enabled": True} for i in ids]
        for i in ids:
            folder = home / ("freqs" if kind == "frequency_chain" else "pitch") / i
            folder.mkdir(parents=True)
            (folder / "index.sqlite").write_bytes(b"")
    (home / "gui_config.json").write_text(json.dumps(config), encoding="utf-8")


def test_the_folder_a_profile_made_before_names_is_looked_at_too(lib, fake, tmp_path):
    """Why: that profile keeps the dictionaries' folder of the day it was made."""
    home, old = tmp_path / "am-home", tmp_path / "old"
    _dictionaries(home, "ja", *OWN["ja"])
    _dictionaries(old, "ja", TWIN["ja"])
    (home / "profiles").mkdir()
    (home / "profiles" / "p-9.json").write_text(json.dumps({"language": "ja", "dicts_root": str(old / "dicts")}),
                                                encoding="utf-8")
    fake.set(ocr={"installed": False}, active_profile="default",
             profiles=[{"id": "default", "name": "Default", "active": True}, {"id": "p-9", "name": manga_pages.OWN_PROFILE}])
    assert manga_pages.install("ja", {}, path=FAKE) == manga_pages.IN_ITS_WINDOW and not fake.calls("setup")


def _theirs_in(home):
    """Every file of the learner's dictionaries and settings, as it is."""
    return {p.relative_to(home).as_posix(): p.read_bytes() for p in [home / "gui_config.json",
                                                                     *(home / "dicts").glob("own-*/*")]}


@pytest.mark.parametrize("language, mines", [("ja", "ja"), ("zh", "zh"), ("zh", "ja")])
def test_the_install_leaves_the_learners_dictionaries_as_they_were(lib, fake, tmp_path, language, mines):
    """Why: `setup --ocr` also puts its dictionary first and on in the profile it runs on, so other definitions on every
    new card; and it refuses a profile that never mined the language (a first Chinese manga)."""
    home = tmp_path / "am-home"
    _dictionaries(home, language, *OWN[language], mines=mines)
    before = _theirs_in(home)
    fake.set(ocr={"installed": False}, active_profile="default")
    assert manga_pages.pressed(language, {}, path=FAKE) == manga_pages.NO_READER
    assert manga_pages.install(language, {}, path=FAKE) is None
    assert _theirs_in(home) == before
    (made,), (call,) = fake.calls("settings-import"), fake.calls("setup")
    assert made[made.index("--name") + 1] == manga_pages.OWN_PROFILE and made[made.index("--language") + 1] == language
    assert call[call.index("--profile") + 1] == "p-made"


def test_the_version_is_the_one_the_asked_anki_miner_says(lib, fake, tmp_path):
    """Why: an Anki Miner installed no usual way was taken for one of an unknown version, so its recommended dictionary
    for an old one, and the learner's of the same title for one about to be deleted: sent to its window for nothing."""
    _dictionaries(tmp_path / "am-home", "ja", OWN["ja"][0], TWIN["ja"], slot=7)
    fake.set(ocr={"installed": False}, app="3.15.0")
    assert manga_pages.pressed("ja", {}, path=FAKE) == manga_pages.NO_READER
    fake.set(ocr={"installed": False}, app="3.15.0")
    assert manga_pages.install("ja", {}, path=FAKE) is None
    assert fake.calls("setup")[0][-1] == "p-made"


def test_its_own_profile_is_made_once_and_never_one_the_learner_uses(lib, fake, tmp_path):
    _dictionaries(tmp_path / "am-home", "ja", *OWN["ja"])
    listed = [{"id": "default", "name": "Default", "active": True}, {"id": "p-9", "name": manga_pages.OWN_PROFILE}]
    fake.set(ocr={"installed": False}, active_profile="default", profiles=listed)
    assert manga_pages.install("ja", {}, path=FAKE) is None
    (made,), (call,) = fake.calls("settings-import"), fake.calls("setup")
    assert "--name" not in made and made[made.index("--profile") + 1] == call[call.index("--profile") + 1] == "p-9"
    fake.set(ocr={"installed": False}, profiles=[dict(p, active=p["id"] == "p-9") for p in listed])
    assert manga_pages.install("ja", {}, path=FAKE) == manga_pages.IN_ITS_WINDOW
    assert len(fake.calls("setup")) == 1


@pytest.mark.parametrize("language", LANGUAGES)
def test_the_learners_own_profile_will_do_where_nothing_of_it_changes(lib, fake, tmp_path, language):
    """Why: then no profile more in Anki Miner's list."""
    _dictionaries(tmp_path / "am-home", language, slot=7, lists=True)
    fake.set(ocr={"installed": False}, profiles=[{"id": "default", "name": "Default", "active": True}])
    assert manga_pages.install(language, {}, path=FAKE) is None
    (call,) = fake.calls("setup")
    assert call[call.index("--profile") + 1] == "default" and not fake.calls("settings-import")
    path = tmp_path / "am-home" / "gui_config.json"
    config = json.loads(path.read_text(encoding="utf-8"))
    config["dictionary_chain"][0]["enabled"] = False
    path.write_text(json.dumps(config), encoding="utf-8")
    assert manga_pages.install(language, {}, path=FAKE) is None, "first but switched off: it would be switched on"
    assert fake.calls("setup")[1][-1] == "p-made"


@pytest.mark.parametrize("language", LANGUAGES)
def test_a_dictionary_its_setup_would_delete_is_kept_and_anki_miners_window_named(lib, fake, tmp_path, language):
    """Why: every profile shares one folder, and `setup` deletes another dictionary there of the same dated title."""
    home = tmp_path / "am-home"
    _dictionaries(home, language, OWN[language][0], TWIN[language])
    before = _theirs_in(home)
    fake.set(ocr={"installed": False}, profiles=[{"id": "default", "name": "Default"}])     # (none marked active)
    assert manga_pages.pressed(language, {}, path=FAKE) == manga_pages.BY_HAND
    assert manga_pages.install(language, {}, path=FAKE) == manga_pages.IN_ITS_WINDOW
    assert _theirs_in(home) == before and not fake.calls("setup") and not fake.calls("settings-import")


@pytest.mark.parametrize("outcome, why", [("failed", "the download failed"), ("busy", "Anki Miner's window is open")])
def test_an_install_that_failed_says_why(lib, fake, outcome, why):
    fake.set(ocr={"installed": False}, ocr_setup=outcome)
    assert manga_pages.install("ja", {}, path=FAKE) == why


def test_an_install_can_be_stopped_and_says_its_percent(lib, fake):
    fake.set(ocr={"installed": False}, ocr_setup="hang")
    said = []
    assert manga_pages.install("ja", {}, path=FAKE, stop=lambda: bool(said),
                               on_progress=said.append) == manga_pages.STOPPED
    assert said[0] == 25


def test_an_install_says_no_percent_while_there_is_no_count(lib, fake):
    """Why: its first small file is whole (100 %) all through the big download after it, which gives no count."""
    fake.set(ocr={"installed": False}, ocr_setup="no-count")
    said = []
    assert manga_pages.install("ja", {}, path=FAKE, stop=lambda: len(said) > 3,
                               on_progress=said.append) == manga_pages.STOPPED
    assert set(said) == {None}


# --- the card and the row -------------------------------------------------------------------------------------------- #
def _entry(raw, offer=manga_pages.READY, whys=None, **kw):
    view = SimpleNamespace(rows=(), mode="store", language="ja", needs=())
    got = [e for e in service.entries(view, manga={"volumes": raw, "offer": offer, "why": whys or {}}, **kw)
           if e.kind == service.MANGA_RAW]
    return got[0] if got else None


RAW = ({"path": os.path.join("D:", "m", VOLUME), "pages": 180, "outside": False},
       {"path": os.path.join("D:", "m", "two.cbz"), "pages": 20, "outside": False})


def test_one_card_names_each_volume_with_no_text_yet_and_its_press():
    entry = _entry(RAW)
    assert [ln.text for ln in entry.lines] == [f"{VOLUME}: No text yet", "two: No text yet"]
    assert all(ln.actions == ("read_pages", "not_manga") for ln in entry.lines) and entry.unseen
    assert _entry(()) is None


def test_a_volume_that_failed_says_why_and_keeps_its_press():
    entry = _entry(RAW, whys={RAW[0]["path"]: "mokuro failed: out of memory"})
    assert entry.lines[0].text == f"{VOLUME}: No text yet. Mokuro failed: out of memory"
    assert entry.lines[0].actions == ("read_pages", "not_manga")


@pytest.mark.parametrize("offer, word", [(manga_pages.NO_MINER, "Anki Miner"), (manga_pages.OLD_MINER, "newer")])
def test_no_press_without_an_anki_miner_that_reads_pages_and_the_card_says_so(offer, word):
    entry = _entry(RAW, offer=offer)
    assert all(ln.actions == ("not_manga",) for ln in entry.lines) and word in entry.say


def test_a_source_that_is_the_volume_has_no_press_and_says_the_way_on():
    entry = _entry((dict(RAW[0], outside=True),))
    assert entry.lines[0].actions == ("not_manga",) and "folder above" in entry.lines[0].text


def test_not_now_holds_until_another_volume_comes():
    entry = _entry(RAW[:1])
    hidden = frozenset(service.own_keys(entry))
    assert _entry(RAW[:1], hidden=hidden) is None
    again = _entry(RAW, hidden=hidden)
    assert [ln.text for ln in again.lines] == ["two: No text yet"]
    assert _entry(RAW, seen=frozenset(service.own_keys(_entry(RAW)))).unseen is False


@pytest.mark.parametrize("n, label", [(1, "1 page couldn't be read"), (3, "3 pages couldn't be read")])
def test_a_manga_parts_row_says_the_pages_that_couldnt_be_read(n, label, monkeypatch):
    monkeypatch.setattr(view_rows, "_mines", lambda kind: False)
    ep = SimpleNamespace(label="1", cards=0, mined=False, missing=False, removed=False, in_top=False, mining=False,
                         deleted=False, waiting=False, text="manga", rel_path="Library/x.txt", tracks=None, subs=None,
                         own=False, pages_failed=n)
    st, _mark = view_rows.status_of([ep], "file", 20)
    assert st.label == label and st.tip.startswith(label)


def test_a_read_and_its_install_run_below_the_windows_priority(lib, fake, monkeypatch):
    """Why: hours of the processor with no graphics card, beside the window."""
    from app.connect import power
    from app.services import jobs, window_idle
    _store, _d, src = lib()
    volume = _page_folder(os.path.join(src, VOLUME))
    fake.set(ocr={"installed": False, "volumes": {VOLUME: {"text": {}, "pages": 12, "pages_failed": 0}}})
    below, real = [], power.popen_below_normal
    monkeypatch.setattr(power, "popen_below_normal", lambda args, **k: below.append(args) or real(args, **k))
    assert _read(volume, yes=manga_pages.NO_READER)["done"]
    said = [next(a for a in args if a in ("setup", "ocr")) for args in below]
    assert said == ["setup", "ocr"] and jobs.tier_of(manga_pages.JOB_KIND) == window_idle.T2


def test_a_waiting_manga_rows_words_are_a_mangas():
    """Why: the tip named an Anki Miner that reads books, which the learner has; and nothing opens a manga in an e-book reader."""
    from app.services import view_rows
    tip = view_rows._wait_tip({"manga"})
    assert tip == view_rows.STRINGS["tip_manga_wait"] and "books" not in tip
    assert view_rows._wait_tip({"books", "manga"}) != tip
    assert view_rows.STRINGS["player"]["manga"] == "image viewer"
