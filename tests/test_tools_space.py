"""Tools' *What's taking space?* — the pure part (`app/services/tools_space.py`; Settings revamp S15, Tools r2): each
thing's folders by its owner's own code, their sizes (a missing folder 0, never an error), biggest first, the total
and the free space, the session's measure kept until a remove forgets it.

What a wrong answer would cost: a crash on a tool that isn't installed, a size that counts a folder twice, a thing with
nothing on disk offered for removal, a measure that makes a folder in the learner's profile, a stale size after a
remove."""
import os
import shutil

import pytest

from app.services import tools_space


@pytest.fixture(autouse=True)
def fresh():
    tools_space.forget()
    yield
    tools_space.forget()


def _fill(folder, sources):
    """`folder` holding real files (subtitles, texts) — two of them a level down, as a program's folder nests."""
    os.makedirs(os.path.join(folder, "lib", "deep"), exist_ok=True)
    for i, src in enumerate(sources):
        where = folder if i % 2 == 0 else os.path.join(folder, "lib", "deep")
        shutil.copy(src, os.path.join(where, os.path.basename(src)))
    return sum(os.path.getsize(s) for s in sources)


def _real(resources, *names):
    return [os.path.join(resources, n) for n in names]


def test_each_thing_is_measured_from_its_owners_folders_biggest_first(tmp_path, ja_resources_dir, zh_resources_dir,
                                                                    monkeypatch):
    voice = _fill(str(tmp_path / "irodori"), _real(ja_resources_dir, "MigakuDb.db", "context_test.txt", "KnownWord.json"))
    covers = _fill(str(tmp_path / "covers"), _real(zh_resources_dir, "night_market.srt", "chinese_text_1.txt"))
    helper = _fill(str(tmp_path / "bin"), _real(zh_resources_dir, "mixed_script_transcript.txt"))
    where = {"ai_voice": lambda s: [str(tmp_path / "irodori")],
             "anki_miner": lambda s: [], "hato": lambda s: [str(tmp_path / "no-hato-here")],
             "youtube": lambda s: [str(tmp_path / "bin")]}
    monkeypatch.setattr(tools_space, "WHERE", where)
    monkeypatch.setattr(tools_space, "_covers_size", lambda language: tools_space.size_of([str(tmp_path / "covers")]))
    space = tools_space.measure({}, "ja")
    assert space.sizes == {"ai_voice": (voice, 3), "covers": (covers, 2), "youtube": (helper, 1)}
    assert "anki_miner" not in space.sizes and "hato" not in space.sizes, "not installed: no line"
    assert tools_space.order(space) == sorted(space.sizes, key=lambda t: -space.sizes[t].bytes)
    assert tools_space.total(space) == voice + covers + helper
    biggest = tools_space.order(space)[0]
    assert tools_space.share(space, biggest) == 100
    assert 0 < tools_space.share(space, "youtube") <= 100
    assert space.seconds >= 0 and (space.free is None or space.free > 0)


def test_a_missing_folder_a_failing_look_and_an_empty_folder_read_nothing_and_never_raise(tmp_path, monkeypatch):
    os.makedirs(tmp_path / "empty" / "nested")

    def broken(_settings):
        raise OSError("the drive went away")
    monkeypatch.setattr(tools_space, "WHERE", {"ai_voice": broken, "anki_miner": lambda s: [str(tmp_path / "empty")],
                                               "hato": lambda s: [None], "youtube": lambda s: []})

    def covers_broken(_language):
        raise OSError("the drive went away")
    monkeypatch.setattr(tools_space, "_covers_size", covers_broken)
    assert tools_space.folders("ai_voice", {}) == []
    assert tools_space.folders("covers", {}) == [], "Covers are measured by what their remove deletes, not a folder"
    assert tools_space.size_of([str(tmp_path / "gone")]) == (0, 0)
    space = tools_space.measure({}, "ja")
    assert space.sizes == {} and tools_space.order(space) == [] and tools_space.total(space) == 0


def test_a_folder_named_twice_or_a_file_named_beside_its_folder_counts_once(tmp_path, ja_resources_dir):
    # why: Anki Miner's program folder and its home may be one folder (a portable copy); counted twice, it doubles
    size = _fill(str(tmp_path / "miner"), _real(ja_resources_dir, "context_test.txt", "KnownWord.json"))
    folder = str(tmp_path / "miner")
    assert tools_space.size_of([folder, folder + os.sep, os.path.join(folder, ".")]) == (size, 2)
    one = os.path.join(folder, "context_test.txt")
    assert tools_space.size_of([one]) == (os.path.getsize(one), 1)
    # a home inside the program's folder: once
    assert tools_space.size_of([os.path.join(folder, "lib"), folder]) == (size, 2)


def test_the_owners_folders_are_their_own_and_reading_them_makes_no_folder(monkeypatch, tmp_path):
    # why: the helper's folder must never be made by a look (a real, empty %APPDATA%\\...\\bin once was, 2026-10-31)
    import sys
    import types
    # the AI voice's runtime as its owner names its home (a fake: GitHub's public checkout has no `modules/irodori`)
    runtime = types.SimpleNamespace(home=lambda: str(tmp_path / "irodori-home"), SIZE_GB={"cpu": 5.0})
    monkeypatch.setitem(sys.modules, "modules.irodori.runtime", runtime)
    monkeypatch.setitem(sys.modules, "modules.irodori", types.SimpleNamespace(runtime=runtime))
    from modules.youtube_downloader import ytdlp_manager
    assert tools_space.folders("ai_voice", {}) == [runtime.home()]
    assert tools_space.folders("youtube", {}) == [ytdlp_manager._bin_dir()]
    assert tools_space.folders("anki_miner", {}) == [], "a test never finds a real Anki Miner"
    program = tmp_path / "AnkiMiner" / "anki_miner.py"
    program.parent.mkdir()
    program.write_text("print('fake')", encoding="utf-8")
    monkeypatch.setenv("ANKI_MINER_HOME", str(tmp_path / "home"))
    # a program the learner picked outside Anki Miner's own install counts itself alone (its folder: Downloads, a
    # source checkout); in its installed folder, the folder
    assert tools_space.folders("anki_miner", {"connect_anki_miner_path": str(program)}) == [
        str(program), str(tmp_path / "home")]
    from app.connect import anki_miner
    monkeypatch.setattr(anki_miner, "_registry_location", lambda: str(program.parent))
    assert tools_space.folders("anki_miner", {"connect_anki_miner_path": str(program)}) == [
        str(program.parent), str(tmp_path / "home")]
    before = os.path.exists(ytdlp_manager._bin_dir()), os.path.exists(runtime.home())
    tools_space.measure({})
    assert (os.path.exists(ytdlp_manager._bin_dir()), os.path.exists(runtime.home())) == before


def test_hato_is_found_by_its_tools_entry_and_measured_from_its_programs_folder(monkeypatch, tmp_path):
    from app.services import hato_update
    cli = tmp_path / "hato" / "hato.exe"
    cli.parent.mkdir()
    cli.write_bytes(b"MZ" + b"\0" * 4094)
    monkeypatch.setattr(hato_update, "hato_cli", lambda: str(cli))
    assert tools_space.folders("hato", {}) == [str(cli)], "a folder without hato's own programs: its program alone"
    ext = ".exe" if os.name == "nt" else ""
    for name in hato_update.PROGRAMS:
        (cli.parent / (name + ext)).write_bytes(b"MZ" + b"\0" * 1022)
    assert tools_space.folders("hato", {}) == [str(cli.parent)]
    # (hato.exe among them: written again at 1 KB)
    assert tools_space.size_of(tools_space.folders("hato", {})) == (1024 * len(hato_update.PROGRAMS),
                                                                     len(hato_update.PROGRAMS))
    monkeypatch.setattr(hato_update, "hato_cli", lambda: None)
    assert tools_space.folders("hato", {}) == []


def test_the_session_keeps_one_measure_of_its_library_until_a_remove_forgets_it():
    assert tools_space.cached("ja") is None
    space = tools_space.Space({"covers": tools_space.Size(512_000_000, 1204)}, 212_000_000_000, 0.2)
    assert tools_space.keep(space, "ja") is space and tools_space.cached("ja") is space
    assert tools_space.cached("zh") is None, "Covers are a library's: the other library measures its own"
    other = tools_space.Space({}, None, 0.1)
    tools_space.keep(other, "zh")
    assert tools_space.cached("ja") is space and tools_space.cached("zh") is other, "each kept: neither measured twice"
    tools_space.forget()
    assert tools_space.cached("ja") is None and tools_space.cached("zh") is None


# --- Covers: what their remove frees, for this library ---------------------------------------------------------------- #
def _cache_file(folder, name, source):
    os.makedirs(folder, exist_ok=True)
    shutil.copy(source, os.path.join(folder, name))
    return os.path.getsize(os.path.join(folder, name))


@pytest.mark.parametrize("language", ["ja", "zh"])
def test_covers_count_only_what_their_remove_deletes_for_this_library(language, ja_resources_dir, zh_resources_dir):
    """The lead's ruling (S15): Covers' line shows what *Remove downloaded covers* frees — this library's fetched,
    unlocked covers and the YouTube window's pictures; a locked one, the other library's and the user's own stay, so
    they are not counted. After the remove's own steps, the line has nothing left of what it counted."""
    from app import library_store as ls
    from app import path_utils
    from app.services import covers_online
    from tests.test_library_store_support import migrated
    store = migrated(language, shows=3, episodes=2)
    works = sorted({store.item(i)["work_id"] for i in store.ids("now") + store.ids("soon")})[:3]
    store.set_cover(works[0], "anilist", ref="1", path="cache:anilist-1.jpg")
    store.set_cover(works[1], "anilist", ref="2", path="cache:anilist-2.jpg", locked=True)     # locked: stays
    store.set_cover(works[2], "user", path="user:mine.png", locked=True)                       # the user's: stays
    folder = path_utils.get_covers_cache_path()
    ours = _cache_file(folder, "anilist-1.jpg", os.path.join(ja_resources_dir, "context_test.txt"))
    ours += _cache_file(folder, "anilist-1.jpg.part", os.path.join(ja_resources_dir, "KnownWord.json"))   # (goes too)
    video = _cache_file(folder, "video-abc123.jpg", os.path.join(zh_resources_dir, "night_market.srt"))
    _cache_file(folder, "anilist-2.jpg", os.path.join(zh_resources_dir, "chinese_text_1.txt"))
    _cache_file(folder, "anilist-other-library.jpg", os.path.join(ja_resources_dir, "KnownWord.json"))
    assert sorted(ls.read_downloaded_covers(language, path_utils.get_data_path(language))) == ["anilist-1.jpg"]
    assert tools_space.measure({}, language).sizes["covers"] == (ours + video, 2)
    # the remove's own steps (`forget_covers`: the records, then their files; then the window's pictures)
    assert store.forget_downloaded_covers() == [works[0]]
    covers_online.drop_cached(["cache:anilist-1.jpg"])
    covers_online.drop_window_pictures()
    store.close()
    assert "covers" not in tools_space.measure({}, language).sizes, "nothing left of what the line counted"
    assert sorted(os.listdir(folder)) == ["anilist-2.jpg", "anilist-other-library.jpg"]


@pytest.mark.parametrize("language", ["ja", "zh"])
def test_a_cover_file_a_locked_title_still_names_is_not_counted(language, ja_resources_dir):
    """Two titles on one fetched picture, one of them locked: the remove keeps the file (`forget_covers`: the unlocked
    names less the locked ones), so the line doesn't count it."""
    from app import library_store as ls
    from app import path_utils
    from tests.test_library_store_support import migrated
    store = migrated(language, shows=3, episodes=2)
    works = sorted({store.item(i)["work_id"] for i in store.ids("now") + store.ids("soon")})[:2]
    store.set_cover(works[0], "anilist", ref="7", path="cache:anilist-7.jpg")
    store.set_cover(works[1], "anilist", ref="7", path="cache:anilist-7.jpg", locked=True)
    store.close()
    _cache_file(path_utils.get_covers_cache_path(), "anilist-7.jpg", os.path.join(ja_resources_dir, "KnownWord.json"))
    assert ls.read_downloaded_covers(language, path_utils.get_data_path(language)) == []
    assert "covers" not in tools_space.measure({}, language).sizes


def test_covers_with_no_store_no_library_or_a_damaged_store_count_nothing_and_never_raise(tmp_path):
    from app import library_store as ls
    from app import path_utils
    data_dir = path_utils.get_data_path("ja")
    assert ls.read_downloaded_covers("ja", data_dir) == [], "no store: no cover recorded"
    assert tools_space._covers_size(None) == (0, 0), "no library: nothing of its own"
    assert tools_space._covers_size("ja") == (0, 0)                     # (no cache folder: none made)
    assert not os.path.exists(os.path.join(path_utils.get_local_data_path(), "covers"))
    db = ls.library_db_path("ja", data_dir)
    os.makedirs(os.path.dirname(db), exist_ok=True)
    with open(db, "wb") as f:
        f.write(b"not a database")
    assert ls.read_downloaded_covers("ja", data_dir) is None, "unreadable now: not known"
    assert tools_space._covers_size("ja") == (0, 0)


def test_youtube_lines_sound_is_measured_and_its_remove_leaves_nothing(tmp_path):
    """LINE-SOUND: up to 5 GB must be found here and go on one press; both languages', as the 5 GB are."""
    from app import line_sounds
    assert "line_sounds" not in tools_space.measure({}, "ja").sizes, "nothing kept: no line"
    for language, n in (("ja", 3000), ("zh", 2000)):
        (tmp_path / "in.m4a").write_bytes(b"\0" * n)
        line_sounds.keep(language, "dQw4w9WgXcQ", str(tmp_path / "in.m4a"))
    assert tools_space.measure({}, "ja").sizes["line_sounds"] == (5000, 2)
    assert "line_sounds" in tools_space.REMOVES and "line_sounds:remove" in tools_space.REMOVE_KEYS
    line_sounds.remove_all()
    assert "line_sounds" not in tools_space.measure({}, "ja").sizes


def test_ai_voice_s_install_size_is_its_runtimes_own(monkeypatch):
    """The dim *+ 5.0 GB · Install* line says the size AI voice's own row tells before its press (`runtime.SIZE_GB`);
    with its module absent (GitHub's public checkout), no size and so no line."""
    import sys
    import types
    runtime = types.SimpleNamespace(SIZE_GB={"cpu": 5.0, "cu126": 8.5, "cu128": 8.5})
    monkeypatch.setitem(sys.modules, "modules.irodori.runtime", runtime)
    monkeypatch.setitem(sys.modules, "modules.irodori", types.SimpleNamespace(runtime=runtime))
    assert tools_space.install_sizes() == (5_000_000_000, 8_500_000_000)
    assert tools_space.words(tools_space.install_sizes()[0]) == "5.0 GB"
    monkeypatch.setitem(sys.modules, "modules.irodori.runtime", None)
    monkeypatch.setitem(sys.modules, "modules.irodori", None)
    assert tools_space.install_sizes() is None


@pytest.mark.parametrize("n, words", [(0, "0 B"), (999, "999 B"), (120_400, "120 KB"), (31_200_000, "31 MB"),
                                      (512_000_000, "512 MB"), (4_940_000_000, "4.9 GB"), (212_300_000_000, "212 GB"),
                                      (999_600_000, "1.0 GB"), (999_600, "1 MB"), (99_960_000_000, "100 GB"),
                                      (None, "0 B"), (-5, "0 B")])
def test_sizes_read_as_a_learner_reads_them(n, words):
    assert tools_space.words(n) == words


def test_ai_voice_s_panel_foot_says_its_size_once_measured():
    from app.services import tools_shelf
    tile = tools_shelf.tile("ai_voice", {"enable_irodori": True}, "ja", {"looked", "modules.irodori"}, {})
    assert tools_shelf.foot("ai_voice", tile, {}) == ("", "")
    assert tools_shelf.foot("ai_voice", tile, {"ai_voice_size": 0}) == ("", "")
    assert tools_shelf.foot("ai_voice", tile, {"ai_voice_size": 4_900_000_000}) == ("size", "4.9 GB")


@pytest.mark.skipif(os.name != "nt", reason="Windows junctions")
def test_a_junction_inside_a_tools_folder_is_not_walked(tmp_path, ja_resources_dir):
    # why: a junction back up the tree walked forever; one elsewhere counted another thing's bytes as this tool's
    import subprocess
    size = _fill(str(tmp_path / "tool"), _real(ja_resources_dir, "context_test.txt"))
    _fill(str(tmp_path / "elsewhere"), _real(ja_resources_dir, "MigakuDb.db"))
    made = [subprocess.run(["cmd", "/c", "mklink", "/J", str(tmp_path / "tool" / name), str(target)],
                           capture_output=True).returncode for name, target in
            (("loop", tmp_path / "tool"), ("away", tmp_path / "elsewhere"))]
    if any(made):
        pytest.skip("no junction made here")
    assert tools_space.size_of([str(tmp_path / "tool")]) == (size, 1)
