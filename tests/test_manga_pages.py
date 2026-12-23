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
    _archive(os.path.join(src, "b.zip"), ["v/" + p for p in pages])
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
            for key in ("pages", "mokuro", "archives"):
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
    monkeypatch.setattr(sources, "_archive_pages", lambda p: opened.append(p) or real(p))
    _look(store, "ja", root, first=True)
    _look(store, "ja", root, full=True)
    assert len(opened) == 1 and _raw(store) == {"a.cbz": 12}


def test_a_source_that_is_itself_the_volume_is_named_and_says_its_text_would_land_outside(lib):
    store, _d, src = lib()
    folder = _page_folder(os.path.join(src, VOLUME))
    _look(store, "ja", store.add_source(folder), first=True)
    (said,) = [v for n in sources.notes("ja", store).values() for v in n["raw"]]
    assert said["outside"] is True


# --- Anki Miner reads one -------------------------------------------------------------------------------------------- #
@pytest.fixture
def fake(monkeypatch, tmp_path):
    plan, log = tmp_path / "plan.json", tmp_path / "calls.log"
    monkeypatch.setattr(manga_pages, "_MINERS", {})
    monkeypatch.setattr(manga_pages, "_NOTES", {})
    monkeypatch.setenv("FAKE_ANKI_MINER_PLAN", str(plan))
    monkeypatch.setenv("FAKE_ANKI_MINER_LOG", str(log))
    monkeypatch.setenv("ANKI_MINER_HOME", str(tmp_path / "am-home"))
    monkeypatch.setattr(anki_miner, "POLL_S", 0.05)

    class Fake:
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
    (job,) = jobs
    (episode,) = job["episodes"]
    assert set(job) <= {"schema", "run_dir", "profile", "language", "episodes"} and job["schema"] == 1
    assert job["language"] == language and set(episode) == {"run_id", "volume"}
    assert episode["volume"] == os.path.abspath(volume) and os.path.isabs(job["run_dir"])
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


def test_a_failure_keeps_one_plain_line_why(lib, fake):
    _store, _d, src = lib()
    volume = _page_folder(os.path.join(src, VOLUME))
    fake.set(ocr={"installed": True, "message": "mokuro failed: out of memory\nTraceback …\n  File x"})
    got = _read(volume)
    assert got == {"failed": "mokuro failed: out of memory"} and manga_pages.why("ja", volume) == got["failed"]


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
    assert _read(volume) == {"no_reader": True} and not fake.calls("setup")


@pytest.mark.parametrize("language", LANGUAGES)
def test_its_install_is_anki_miners_own_and_judged_by_its_page_reader_alone(lib, fake, language):
    fake.set(ocr={"installed": False}, ocr_setup="video-failed")
    assert manga_pages.install(language, {}, path=FAKE) is None
    (call,) = fake.calls("setup")
    assert "--ocr" in call and "--speech-model" not in call and call[call.index("--language") + 1] == language
    assert manga_pages.ready(language, {}, path=FAKE) is True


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
    assert all(ln.actions == ("read_pages",) for ln in entry.lines) and entry.unseen
    assert _entry(()) is None


def test_a_volume_that_failed_says_why_and_keeps_its_press():
    entry = _entry(RAW, whys={RAW[0]["path"]: "mokuro failed: out of memory"})
    assert entry.lines[0].text == f"{VOLUME}: No text yet. mokuro failed: out of memory"
    assert entry.lines[0].actions == ("read_pages",)


@pytest.mark.parametrize("offer, word", [(manga_pages.NO_MINER, "Anki Miner"), (manga_pages.OLD_MINER, "newer")])
def test_no_press_without_an_anki_miner_that_reads_pages_and_the_card_says_so(offer, word):
    entry = _entry(RAW, offer=offer)
    assert all(ln.actions == () for ln in entry.lines) and word in entry.say


def test_a_source_that_is_the_volume_has_no_press_and_says_the_way_on():
    entry = _entry((dict(RAW[0], outside=True),))
    assert entry.lines[0].actions == () and "folder above" in entry.lines[0].text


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
