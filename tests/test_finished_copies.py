"""FINISHED-COPIES (Sonic 12-17, his Send report's record 3: "yes of course. That way they become good candidate
sentences"): Finished's rows copied in before FINISHED-VIDEOS — Finished's importer copied a show's subtitles into
`Graduated/` with no video recorded — find their videos when a look reads the folder that holds them (Finished's *A
folder…*, or any folder Surasura reads): the video is recorded on the row itself (its origin), so Connect and ▶ read
it; never a second row, never a guess, never a file moved, renamed or written in the learner's folders (S-R-1).

Why these matter: a copy whose video stays unknown gives no ▶ and no card sound — his finished seasons are worthless
as sentences; a video read as a new waiting row beside the copy is a second row for an episode he finished (OPEN 39
(a)); a video recorded on the wrong season's row gives cards the wrong audio. Japanese and Chinese alike, real
subtitles from tests/Test Resources/, tiny fake .mkv bytes and made-up show names in temp "drives", under the
per-test SURASURA_TEST_ROOT (nested seasons, an empty folder, a share that goes away).
"""
import os
import threading

import pytest

from app import library_store as ls
from app import sources
from app.connect.library import pairing_of
from tests.test_library_store_support import LANGUAGES
from tests.test_sources_scan import _SHOWS, _drive, _empty, _look, _text, _video, _write


@pytest.fixture(autouse=True)
def _fresh_module_state():
    """Each test starts as a new run of the app: no look made yet this run, no scan running."""
    for held in (sources._LOOKED, sources._RUNNING, sources._EMPTIED, sources._KEPT):
        held.clear()
    yield
    for held in (sources._LOOKED, sources._RUNNING, sources._EMPTIED, sources._KEPT):
        held.clear()


def _copied_before(store, data_dir, language, folder, names):
    """Finished's importer as it was before FINISHED-VIDEOS: a folder of subtitles (real text, one numbered line each)
    copied into `Graduated/` and listed in Finished, dated *Earlier* — no record of where it came from. -> {name:
    item id}."""
    for n, name in enumerate(names, 1):
        _write(os.path.join(folder, name), _text(language, n))
    rels = ls.copy_into_finished(data_dir, [folder], language=language)
    store.import_finished([os.path.join(data_dir, *r.split("/")) for r in rels])
    by_name = {}
    for item_id, entry, _a in store.ordered("graduated"):
        by_name[entry["physical_path"].rsplit("/", 1)[-1]] = item_id
    assert set(names) <= set(by_name)
    assert all(pairing_of(store, by_name[n]) is None for n in names)      # (no video known: no ▶, no card sound)
    return {n: by_name[n] for n in names}


def _video_of(store, item_id):
    record = pairing_of(store, item_id)
    return None if record is None else record.get("video_path")


def _rows(store):
    return store.conn.execute("SELECT COUNT(*) FROM items").fetchone()[0]


@pytest.mark.parametrize("language", LANGUAGES)
def test_finished_copies_from_before_find_their_videos_when_their_folder_is_read_into_finished(language):
    """The report's shape: a season's subtitles copied in before (named apart from their videos), then the folder of
    its videos added through Finished's *A folder…*: each copy takes its own episode's video (its number), nothing
    new for those episodes, Finished's row and text where they were; the one episode no copy has waits in Finished as
    FINISHED-VIDEOS does; a second look finds nothing more (once, then idempotent)."""
    store, data_dir = _empty(language)
    show = _SHOWS[language][0]
    with store:
        copies = _copied_before(store, data_dir, language, os.path.join(_drive("old"), f"{show} (01-03)"),
                                [f"{show}.S01E0{n}.{language}.srt" for n in (1, 2, 3)])
        src = _drive("videos")
        vids = {n: _video(os.path.join(src, show, f"[Grp] {show} - 0{n} (1080p).mkv"), body=b"fake matroska %d" % n)
                for n in (1, 2, 3, 4)}
        rows, rels = _rows(store), {i: store.item(i)["rel_path"] for i in copies.values()}
        root = store.add_source(src, placement=ls.FINISHED_PLACEMENT)
        result = _look(store, language, root, full=True)
        assert result["paired"] == 3 and result["added"] == 1
        for n in (1, 2, 3):
            item = copies[f"{show}.S01E0{n}.{language}.srt"]
            assert _video_of(store, item) == os.path.abspath(vids[n])
            assert store.item(item)["tier"] == "graduated" and store.item(item)["rel_path"] == rels[item]
        assert _rows(store) == rows + 1                  # (episode 4 alone: waiting, in Finished)
        (new,) = result["ids"]
        assert store.item(new)["availability"] == "waiting" and store.item(new)["tier"] == "graduated"
        again = _look(store, language, root, full=True)
        assert again["paired"] == 0 and again["added"] == 0 and _rows(store) == rows + 1


@pytest.mark.parametrize("language", LANGUAGES)
def test_a_plain_source_holding_the_videos_gives_them_to_finisheds_copies_at_its_next_look(language):
    """The next look of any folder Surasura reads: a copy whose video is there takes it — never a waiting row in New
    arrivals for an episode he finished (before: one each, or skipped as shown with no video kept)."""
    store, data_dir = _empty(language)
    show = _SHOWS[language][1]
    with store:
        copies = _copied_before(store, data_dir, language, os.path.join(_drive("old"), show),
                                [f"{show} - 0{n}.{language}.srt" for n in (1, 2)])
        src = _drive("shows")
        vids = {n: _video(os.path.join(src, show, f"{show} - 0{n}.mkv"), body=b"fake matroska %d" % n) for n in (1, 2)}
        root = store.add_source(src)
        result = _look(store, language, root, full=True)
        assert result["paired"] == 2 and result["added"] == 0
        assert store.ordered("arrivals") == []
        for n in (1, 2):
            assert _video_of(store, copies[f"{show} - 0{n}.{language}.srt"]) == os.path.abspath(vids[n])


@pytest.mark.parametrize("language", LANGUAGES)
def test_a_copy_and_its_video_named_alike_pair_by_name_even_with_no_episode_number(language):
    """The one pairing rule's name first (`video_for`): a film's subtitle `<stem>.<lang>.srt` and `<stem>.mkv` —
    no number to read, still its video."""
    store, data_dir = _empty(language)
    stem = f"{_SHOWS[language][0]} 劇場版"
    with store:
        copies = _copied_before(store, data_dir, language, os.path.join(_drive("old"), "films"),
                                [f"{stem}.{language}.srt"])
        src = _drive("films")
        video = _video(os.path.join(src, f"{stem}.mkv"))
        result = _look(store, language, store.add_source(src, placement=ls.FINISHED_PLACEMENT), full=True)
        assert result["paired"] == 1 and result["added"] == 0
        assert _video_of(store, copies[f"{stem}.{language}.srt"]) == os.path.abspath(video)


@pytest.mark.parametrize("language", LANGUAGES)
def test_two_seasons_numbered_alike_each_take_their_own_seasons_video_or_none(language):
    """Nested seasons as the report had them (`<show>/S02/<show> S2 (01-13)/<show> II.S01E05`, the same for S03: each
    file named season 1): a video that says season 3 (`<show> III - 05`) is S03's; one named like the subtitles
    (`<show>.III.S01E05`) is S03's by its show as written; one that says no season, beside both, could be either:
    left alone — no link, and no waiting row beside two finished episodes."""
    store, data_dir = _empty(language)
    show = "Hoshizora Kissa"
    old = _drive("old")
    for season, roman in ((2, "II"), (3, "III")):
        _write(os.path.join(old, show, f"S0{season}", f"{show} S{season} (01-13)", f"{show} {roman}.S01E05.ja.srt"),
               _text(language, season))
    with store:
        rels = ls.copy_into_finished(data_dir, [os.path.join(old, show)], language=language)
        store.import_finished([os.path.join(data_dir, *r.split("/")) for r in rels])
        by_season = {e["physical_path"].split("/")[2]: i for i, e, _a in store.ordered("graduated")}
        assert sorted(by_season) == ["S02", "S03"]
        rows = _rows(store)
        for name, wanted in (("[Grp] Hoshizora Kissa III - 05 (1080p).mkv", "S03"),
                             ("Hoshizora.Kissa.III.S01E05.1080p.mkv", "S03"),
                             ("Hoshizora Kissa - 05.mkv", None)):
            src = _drive(f"v-{len(name)}")
            video = _video(os.path.join(src, show, name), body=name.encode())
            root = store.add_source(src, placement=ls.FINISHED_PLACEMENT)
            result = _look(store, language, root, full=True)
            assert result["added"] == 0 and _rows(store) == rows
            if wanted is None:
                assert result["paired"] == 0
                assert all(_video_of(store, i) in (None,) or _video_of(store, i) != os.path.abspath(video)
                           for i in by_season.values())
            else:
                assert result["paired"] == 1 and _video_of(store, by_season[wanted]) == os.path.abspath(video)
            with store._writing():                       # (the next case asks of both copies again)
                store.conn.execute("DELETE FROM pairings WHERE content_key = ?", (ls.origin_key(video),))
            assert store.stop_source(root) is not None


@pytest.mark.parametrize("language", LANGUAGES)
def test_a_video_of_another_season_never_takes_a_lone_copy_of_its_number(language):
    """The only copy of episode 5 says no season (season 1); a video of season 2's episode 5 is not its video: the copy
    keeps no video (and the video is left as FINISHED-VIDEOS' rule leaves an episode number shown already)."""
    store, data_dir = _empty(language)
    show = _SHOWS[language][1]
    with store:
        copies = _copied_before(store, data_dir, language, os.path.join(_drive("old"), show),
                                [f"{show} - 05.{language}.srt"])
        src = _drive("videos")
        _video(os.path.join(src, show, f"{show} S2 - 05.mkv"))
        result = _look(store, language, store.add_source(src, placement=ls.FINISHED_PLACEMENT), full=True)
        assert result["paired"] == 0
        assert _video_of(store, copies[f"{show} - 05.{language}.srt"]) is None


@pytest.mark.parametrize("language", LANGUAGES)
def test_only_finisheds_rows_with_no_record_take_a_video_and_never_one_another_item_holds(language):
    """Never a candidate: a row in Current with no record (a 2.x tier's file), a Finished row a source took in (its
    origin), a copy whose episode is another show's. Never a video kept out (S6) nor one another item's record holds
    already: the copy is left as it was. An empty folder read finds nothing."""
    store, data_dir = _empty(language)
    show, other = _SHOWS[language]
    with store:
        copies = _copied_before(store, data_dir, language, os.path.join(_drive("old"), other),
                                [f"{other} - 07.{language}.srt"])
        current = os.path.join(data_dir, "HighPriority", show, f"{show} - 01.{language}.srt")
        _write(current, _text(language, 1))
        store.import_finished([current])
        (item_now,) = [i for i, e, _a in store.ordered("graduated") if e["physical_path"].endswith(f"{show} - 01."
                                                                                                    f"{language}.srt")]
        store.set_tier([item_now], "now")
        assert store.finished_copies() == [(copies[f"{other} - 07.{language}.srt"],
                                            store.item(copies[f"{other} - 07.{language}.srt"])["rel_path"])]
        empty = _drive("empty")
        os.makedirs(os.path.join(empty, "nothing", "here"), exist_ok=True)
        result = _look(store, language, store.add_source(empty, placement=ls.FINISHED_PLACEMENT), full=True)
        assert result["found"] == 0 and result["paired"] == 0
        src = _drive("videos")
        _video(os.path.join(src, show, f"{show} - 01.mkv"))              # Current's episode: never its video here
        _video(os.path.join(src, show, f"{show} - 07.mkv"))              # another show's number 7
        result = _look(store, language, store.add_source(src), full=True)
        assert result["paired"] == 0
        assert _video_of(store, item_now) is None and _video_of(store, copies[f"{other} - 07.{language}.srt"]) is None


@pytest.mark.parametrize("language", LANGUAGES)
def test_a_video_another_item_already_holds_is_never_given_to_a_copy(language):
    """The same video's bytes recorded on another item (its content key): the copy never takes it (one video, one
    row); a copy a source's item already is (its origin) is never asked."""
    store, data_dir = _empty(language)
    show = _SHOWS[language][0]
    with store:
        copies = _copied_before(store, data_dir, language, os.path.join(_drive("old"), show),
                                [f"{show} - 02.{language}.srt"])
        first = _drive("first")
        body = b"\x1a\x45\xdf\xa3 the one video"
        _write(os.path.join(first, "elsewhere", f"Other {show} - 02.{language}.srt"), _text(language, 9))
        _video(os.path.join(first, "elsewhere", f"Other {show} - 02.mkv"), body=body)
        _look(store, language, store.add_source(first), full=True)        # (another item now holds those bytes)
        src = _drive("videos")
        _video(os.path.join(src, show, f"{show} - 02.mkv"), body=body)
        result = _look(store, language, store.add_source(src, placement=ls.FINISHED_PLACEMENT), full=True)
        assert result["paired"] == 0
        assert _video_of(store, copies[f"{show} - 02.{language}.srt"]) is None


@pytest.mark.parametrize("language", LANGUAGES)
def test_undo_of_the_read_takes_the_found_videos_back_and_leaves_the_copies(language):
    """E8 with FINISHED-COPIES: the read's Undo (the writer's take-back) takes off the videos it found for copies —
    the copies stay in Finished with their text, nothing trashed of theirs — and the folder is no longer read; read
    again, they take their videos again."""
    from app.services import moves
    store, data_dir = _empty(language)
    show = _SHOWS[language][0]
    with store:
        copies = _copied_before(store, data_dir, language, os.path.join(_drive("old"), show),
                                [f"{show} - 0{n}.{language}.srt" for n in (1, 2)])
        src = _drive("videos")
        for n in (1, 2):
            _video(os.path.join(src, show, f"{show} - 0{n}.mkv"), body=b"fake matroska %d" % n)
        since = ls._now()
        root = store.add_source(src, placement=ls.FINISHED_PLACEMENT)
        assert _look(store, language, root, full=True)["paired"] == 2
        change = store.finished_change(root, None, since)
        assert store.finished_items(change) == {}       # (the copies are no item this read took in)
        out = moves.take_back_read(store, change)
        assert out.unlinked == 2
        for item in copies.values():
            assert store.item(item)["tier"] == "graduated" and _video_of(store, item) is None
            assert os.path.isfile(os.path.join(data_dir, *store.item(item)["rel_path"].split("/")))
        assert store.sources(all=True, counts=False) == []
        again = store.add_source(src, placement=ls.FINISHED_PLACEMENT)
        assert _look(store, language, again, full=True)["paired"] == 2


@pytest.mark.parametrize("language", LANGUAGES)
def test_a_finished_folder_that_cant_be_read_says_one_plain_line_and_logs_the_error(language, monkeypatch, capsys):
    """Q6a (Sonic 12-17): a finished folder whose look fails (a share gone mid-read) — the learner's line is one plain
    line naming the folder; the system's error (`[WinError 53] …` with its doubled backslashes) goes to the log only;
    nothing stays read."""
    from app.qt import strings
    from app.qt.finished import finished_read_line
    from app.services import source_looks
    store, data_dir = _empty(language)
    with store:
        user_files = store.user_files_dir
    src = _drive("share")
    _video(os.path.join(src, "x", "x - 01.mkv"))
    looks = source_looks.SourceLooks(ls.StoreOpener(language, data_dir, user_files), language,
                                     kind=lambda _p: "network")
    monkeypatch.setattr(looks, "_scan", lambda *a, **k: (_ for _ in ()).throw(
        OSError(53, "The network path was not found", r"\\nas\anime\x")))
    answers, done = [], threading.Event()
    try:
        assert looks.add(src, lambda a: answers.append(a) or done.set(), placement=ls.FINISHED_PLACEMENT)
        assert done.wait(30) and looks.idle(30)
    finally:
        looks.close()
    (answer,) = answers
    assert answer["refused"] == source_looks.READ_FAILED and answer["taken_back"]
    line = finished_read_line("share", answer)
    assert line == strings.FIN_IMPORT_UNREADABLE.format(name="share")
    assert "53" not in line and "\\" not in line
    assert "The network path was not found" in capsys.readouterr().out


@pytest.mark.parametrize("answer,line", [
    ({"result": {"found": 3, "added": 0, "paired": 3}}, "▶ 3 finished episodes found their videos"),
    ({"result": {"found": 4, "added": 1, "paired": 3}, "waiting": 1},
     "Added 1 to Finished · 1 wait for subtitles · ▶ 3 found their videos"),
    ({"result": {"found": 4, "added": 2, "paired": 1}}, "Added 2 to Finished · ▶ 1 found their videos"),
    ({"refused": "read-failed", "taken_back": True, "change": object()}, "Couldn't read 葬送: nothing was added"),
    ({"refused": "read-failed", "taken_back": False, "change": object()}, "Couldn't read all of 葬送"),
    ({"refused": "read-failed", "taken_back": False, "change": None}, "Couldn't read 葬送: nothing was added"),
])
def test_the_bars_line_says_how_many_finished_episodes_found_their_videos(answer, line):
    """The line for a read that found copies' videos (alone, or beside what it added), and Q6a's plain line — "nothing
    was added" only when that is so (the read taken back, or nothing ever read)."""
    from app.qt.finished import finished_read_line
    assert finished_read_line("葬送", answer) == line


@pytest.mark.parametrize("language", LANGUAGES)
def test_a_finished_row_a_source_took_in_is_never_a_copy_to_give_a_video(language):
    """A row with a record of where it came from (a source's text, finished since) is never asked: its own folder's
    look pairs its video (A19), another folder's video of its number is never given to it."""
    store, data_dir = _empty(language)
    show = _SHOWS[language][0]
    with store:
        texts = _drive("texts")
        _write(os.path.join(texts, show, f"{show} - 03.{language}.srt"), _text(language, 3))
        (item,) = _look(store, language, store.add_source(texts), full=True)["ids"]
        store.set_tier([item], "graduated")
        assert store.finished_copies() == []
        src = _drive("videos")
        _video(os.path.join(src, show, f"{show} - 03.mkv"))
        assert _look(store, language, store.add_source(src, placement=ls.FINISHED_PLACEMENT), full=True)["paired"] == 0
        assert _video_of(store, item) is None


@pytest.mark.parametrize("language", LANGUAGES)
def test_one_copy_takes_one_video_and_a_name_two_copies_share_is_left_alone(language):
    """Two releases' videos of one episode (two folders): the copy takes one, never both; two copies of the same name
    (two folders copied in, each its own text) and one video of that name: either could be its — left alone (one text
    in both: each takes it, `test_video_found.py`)."""
    store, data_dir = _empty(language)
    show, film = _SHOWS[language][0], f"{_SHOWS[language][1]} 劇場版"
    old = _drive("old")
    with store:
        copies = _copied_before(store, data_dir, language, os.path.join(old, show), [f"{show} - 01.{language}.srt"])
        for where, names in (("a", [f"{film}.{language}.srt"]), ("b", [f"{show} - 09.{language}.srt", f"{film}.{language}.srt"])):
            _copied_before(store, data_dir, language, os.path.join(old, where), names)     # (a text a place in `names`)
        src = _drive("videos")
        _video(os.path.join(src, "r1", show, f"{show} - 01.mkv"), body=b"release one")
        _video(os.path.join(src, "r2", show, f"[Grp] {show} - 01 (720p).mkv"), body=b"release two")
        _video(os.path.join(src, "films", f"{film}.mkv"), body=b"the film")
        result = _look(store, language, store.add_source(src), full=True)
        assert result["paired"] == 1
        assert _video_of(store, copies[f"{show} - 01.{language}.srt"]) is not None


@pytest.mark.parametrize("language", LANGUAGES)
def test_a_specials_video_never_takes_an_episodes_copy_of_its_number(language):
    """`<show> OVA - 01` is no episode 1: a special is paired by its name only, never by its number."""
    store, data_dir = _empty(language)
    show = _SHOWS[language][1]
    with store:
        copies = _copied_before(store, data_dir, language, os.path.join(_drive("old"), show),
                                [f"{show} - 01.{language}.srt"])
        src = _drive("videos")
        _video(os.path.join(src, show, f"{show} OVA - 01.mkv"))
        assert _look(store, language, store.add_source(src), full=True)["paired"] == 0
        assert _video_of(store, copies[f"{show} - 01.{language}.srt"]) is None


@pytest.mark.parametrize("language", LANGUAGES)
def test_undo_of_a_read_of_a_folder_read_already_takes_its_links_off_and_says_so(language):
    """A read whose folder was read already (its kind before: 'source'): its Undo leaves the folder read and takes
    the videos it found off — done, never "nothing was undone"."""
    from app.services import moves
    store, data_dir = _empty(language)
    show = _SHOWS[language][0]
    with store:
        copies = _copied_before(store, data_dir, language, os.path.join(_drive("old"), show),
                                [f"{show} - 0{n}.{language}.srt" for n in (1, 2)])
        src = _drive("videos")
        root = store.add_source(src, placement=ls.FINISHED_PLACEMENT)
        since = ls._now()
        for n in (1, 2):
            _video(os.path.join(src, show, f"{show} - 0{n}.mkv"), body=b"fake matroska %d" % n)
        assert _look(store, language, root, full=True)["paired"] == 2
        out = moves.take_back_read(store, store.finished_change(root, "source", since))
        assert out.unlinked == 2 and all(_video_of(store, i) is None for i in copies.values())
        assert [r["id"] for r in store.sources(counts=False)] == [root]
