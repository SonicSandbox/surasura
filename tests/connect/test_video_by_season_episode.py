"""#809: a subtitle and its video named differently pair by the `SxxEyy` both names write (`videos.Index.episode`,
the lead's technical rule, PROVISIONAL), and #817's Related: a waiting swap says Anki Miner's own answer.

The rule: when the subtitle's name writes `SxxEyy` (a Netflix subtitle, `Re_ゼロ….S04E14.….ja[cc].srt`) and exactly one
video in the show's own folders writes the same (`[NanakoRaws] Re Zero … S04E14 (…).mkv`), it is the episode's video.
The show's own folders: the subtitle's and its original's, the folders its show's known videos are in, and the indexed
folders named like the show — never a folder of every show by itself.

What a wrong answer would cost a learner:
  * no pair: every episode waits on *Find video* and the journey's lines have no ▶ (the report);
  * a wrong pair: cards cut from another show's episode, or another season's, written into Anki unattended — so two
    that fit is none, another show's lone video beside this one's is none, and a special or a double episode is never
    an ordinary episode's;
  * a waiting swap that says *the episodes tried made no card* when Anki Miner's dictionary has no entry for the word
    sends the learner looking for a sentence that is there.

Real layouts in temp folders (tiny files with the Matroska magic; nothing is opened), real Japanese and Chinese
names; the store's read (`connect.library.show_videos`) runs on a real library store.
"""
import os

import pytest

from app.connect import library, runner, swap, videos
from app.connect.ledger import Ledger
from app.episode_names import season_episode
from app.services import needs
from tests import connect_helpers as c
from tests.cli_helpers import same_token_store_as_the_children  # noqa: F401  (autouse)

SUB_E14 = "Re_ゼロから始める異世界生活.新編集版.S04E14.五つの障害.WEBRip.Netflix.ja[cc].srt"
VID_E13 = "[NanakoRaws] Re Zero kara Hajimeru Isekai Seikatsu S04E13 (AT-X TV 1080p HEVC AAC).mkv"
VID_E14 = "[NanakoRaws] Re Zero kara Hajimeru Isekai Seikatsu S04E14 (AT-X TV 1080p HEVC AAC).mkv"
TITLE = "Re_ゼロから始める異世界生活"


def _video(path, size=64):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "wb") as f:
        f.write(b"\x1aE\xdf\xa3" + b"\0" * (size - 4))
    return path


def _subtitle(path):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        f.write("1\r\n00:00:01,000 --> 00:00:02,000\r\nスバル君、大丈夫？\r\n")
    return path


def _index(tmp_path, deep=(), shallow=(), sources=()):
    # a new index file each time: a test that adds a file and indexes again must never depend on its folder's
    # modified time moving within the clock's resolution (an unchanged time keeps the old listing, the index's rule)
    _index.made = getattr(_index, "made", 0) + 1
    index = videos.Index("ja", path=str(tmp_path / f"videos-ja-{_index.made}.json"))
    index.refresh(list(shallow), list(deep), sources=list(sources))
    return index


def _same(a, b):
    return a is not None and os.path.normcase(os.path.abspath(a)) == os.path.normcase(os.path.abspath(b))


# --- the reading ------------------------------------------------------------------------------------------------ #
def test_both_names_of_809_read_the_same_season_and_episode_and_a_name_without_sxxeyy_reads_none():
    assert season_episode(SUB_E14) == season_episode(VID_E14) == (4, (14,), None, False)
    assert season_episode("[SubsPlease] 葬送のフリーレン - 05 (1080p).ja.srt") is None     # no season written beside it
    assert season_episode("葬送のフリーレン 第05話.srt") is None
    assert season_episode("Show S01E05-E06.mkv") == (1, (5, 6), None, False)             # a double episode: both
    assert season_episode("Show OVA S01E01.mkv")[3] == "OVA"                                # a special stays one
    # a season said in the show's name or its folder, with another marker for the episode, is no SxxEyy: such a
    # name may be the same show's other release or another show's, and the rule asks both names to write it
    assert season_episode("Re Zero S2 - 05.mkv") is None
    assert season_episode("Re Zero 2nd Season - 05.ja.srt") is None


def test_a_name_with_no_show_of_its_own_is_never_evidence_of_one(tmp_path):
    # `S01E03.ja.srt` and `S01E03.mkv` both name no show: alike, they say nothing about being one show's
    sub = _subtitle(str(tmp_path / "data" / "ja" / "HighPriority" / "ぼっち・ざ・ろっく！" / "S01E03.ja.srt"))
    downloads = tmp_path / "Downloads"
    known = _video(str(downloads / "[SubsPlease] Bocchi the Rock! S01E02 (1080p).mkv"))
    _video(str(downloads / "S01E03.mkv"))
    index = _index(tmp_path, deep=[str(downloads)])
    assert index.episode(sub, None, "ぼっち・ざ・ろっく！", [known]) == (None, 1)


def test_a_folder_that_only_holds_the_title_in_its_name_is_not_the_shows(tmp_path):
    # `Dark Matter/` is not `Dark`'s folder (needs' substring rule asks the learner; Connect takes nothing on it)
    sub = _subtitle(str(tmp_path / "data" / "ja" / "HighPriority" / "Dark" / "Dark.S01E05.ja.srt"))
    _video(str(tmp_path / "Videos" / "Dark Matter" / "[Group] Dark Matter S01E05 (1080p).mkv"))
    index = _index(tmp_path, deep=[str(tmp_path / "Videos")])
    assert index.episode(sub, None, "Dark", ()) == (None, 0)
    mine = _video(str(tmp_path / "Videos" / "Dark S1" / "[Group] Dark (Netflix) S01E05 (1080p).mkv"))
    index = _index(tmp_path, deep=[str(tmp_path / "Videos")])
    assert _same(index.episode(sub, None, "Dark", ())[0], mine), "a season said at the folder's end aside"


def test_one_folder_spelled_in_nfc_and_nfd_is_one_place_and_its_video_one_video(tmp_path):
    import unicodedata
    folder = tmp_path / "Videos" / "ぼっち・ざ・ろっく！"
    mine = _video(str(folder / "[SubsPlease] Bocchi the Rock! S01E03 (1080p).mkv"))
    known = _video(str(folder / "[SubsPlease] Bocchi the Rock! S01E02 (1080p).mkv"))
    index = _index(tmp_path, deep=[str(tmp_path / "Videos")])
    sub = _subtitle(str(tmp_path / "data" / "ja" / "HighPriority" / "ぼっち・ざ・ろっく！" /
                        "ぼっち・ざ・ろっく！.S01E03.WEBRip.Netflix.ja[cc].srt"))
    nfd = unicodedata.normalize("NFD", known)                    # its record written on a Mac
    assert _same(index.episode(sub, None, "ぼっち・ざ・ろっく！", [known, nfd])[0], mine)


def test_a_folder_that_cant_be_listed_is_looked_at_again_not_kept_empty(tmp_path):
    # a share offline at the first look: the run's next look lists it once it is back
    sub = str(tmp_path / "Share" / "Bocchi" / "Bocchi the Rock! S01E03.ja.srt")
    index = _index(tmp_path)
    assert index.episode(sub, None, "", ()) == (None, 0)                          # the share isn't there
    _subtitle(sub)
    mine = _video(str(tmp_path / "Share" / "Bocchi" / "[SubsPlease] Bocchi the Rock! S01E03 (1080p).mkv"))
    assert _same(index.episode(sub, None, "", ())[0], mine), "back: listed now, never kept empty"


# --- the index's look ------------------------------------------------------------------------------------------- #
def test_the_netflix_subtitle_pairs_with_the_fansub_video_in_the_folder_its_show_is_known_in(tmp_path):
    # the report's pair: the subtitle in the library, the videos in a folder you added; episode 13 is paired there
    sub = _subtitle(str(tmp_path / "data" / "ja" / "HighPriority" / TITLE / SUB_E14))
    folder = tmp_path / "Videos" / "Re Zero S4"
    known = _video(str(folder / VID_E13))
    e14 = _video(str(folder / VID_E14))
    _video(str(folder / VID_E14.replace("S04E14", "S04E15")))
    index = _index(tmp_path, deep=[str(tmp_path / "Videos")])
    assert index.find(videos.names_for(sub)) is None, "by name alone it never pairs (the report)"
    path, n = index.episode(sub, None, TITLE, [known])
    assert _same(path, e14) and n == 1


def test_a_video_beside_the_subtitle_pairs_only_when_something_says_it_is_the_shows(tmp_path):
    # a source folder may hold every show (hato's drop folder does): the subtitle's own folder alone is no evidence.
    # The same show written alike in both names is; a show written in two scripts with nothing else known is not
    source = tmp_path / "Anime"
    bocchi = _subtitle(str(source / "Bocchi the Rock! S01E03.ja.srt"))
    mine = _video(str(source / "[SubsPlease] Bocchi the Rock! S01E03 (1080p).mkv"))
    index = _index(tmp_path, sources=[str(source)])
    assert _same(index.episode(bocchi, None, "", ())[0], mine)
    copy = _subtitle(str(tmp_path / "data" / "ja" / "HighPriority" / "ぼっち" / "ぼっち - 03.ja.srt"))    # renamed
    assert _same(index.episode(copy, bocchi, "", ())[0], mine), "the original's name is read when the copy's isn't"
    os.remove(mine)
    _video(str(source / "[Erai-raws] Spy x Family S01E03 [1080p].mkv"))           # another show's lone S01E03
    index = _index(tmp_path, sources=[str(source)])
    assert index.episode(bocchi, None, "", ()) == (None, 1), "never across shows"
    rezero = tmp_path / "Anime2" / "Re Zero S4"
    sub = _subtitle(str(rezero / SUB_E14))
    _video(str(rezero / VID_E14))
    index = _index(tmp_path, sources=[str(tmp_path / "Anime2")])
    assert index.episode(sub, None, TITLE, ()) == (None, 1), "two scripts, nothing known: Find video asks once"


def test_a_folder_named_like_the_show_and_its_season_folder_count_as_the_shows(tmp_path):
    sub = _subtitle(str(tmp_path / "data" / "ja" / "HighPriority" / TITLE / SUB_E14))
    e14 = _video(str(tmp_path / "Videos" / "Re_ゼロから始める異世界生活" / "Season 4" / VID_E14))
    index = _index(tmp_path, deep=[str(tmp_path / "Videos")])
    assert _same(index.episode(sub, None, TITLE, ())[0], e14)
    assert index.episode(sub, None, "", ()) == (None, 0), "no title, no folder named like it: nothing is the show's"


def test_two_shows_with_s01e03_in_one_video_folder_pair_with_neither(tmp_path):
    # a folder of downloads holds every show: two videos write S01E03, Connect never guesses
    sub = _subtitle(str(tmp_path / "data" / "ja" / "HighPriority" / "ぼっち・ざ・ろっく！" /
                        "ぼっち・ざ・ろっく！.S01E03.WEBRip.Netflix.ja[cc].srt"))
    downloads = tmp_path / "Downloads"
    known = _video(str(downloads / "[SubsPlease] Bocchi the Rock! S01E02 (1080p).mkv"))
    _video(str(downloads / "[SubsPlease] Bocchi the Rock! S01E03 (1080p).mkv"))
    _video(str(downloads / "[Erai-raws] Spy x Family S01E03 [1080p].mkv"))
    index = _index(tmp_path, deep=[str(downloads)])
    assert index.episode(sub, None, "ぼっち・ざ・ろっく！", [known]) == (None, 2)


def test_another_shows_lone_episode_beside_this_shows_known_video_is_never_taken(tmp_path):
    # this show's S01E03 isn't downloaded yet; the folder holds another show's: one fits by SxxEyy, never across shows
    sub = _subtitle(str(tmp_path / "data" / "ja" / "HighPriority" / "ぼっち・ざ・ろっく！" /
                        "ぼっち・ざ・ろっく！.S01E03.WEBRip.Netflix.ja[cc].srt"))
    downloads = tmp_path / "Downloads"
    known = _video(str(downloads / "[SubsPlease] Bocchi the Rock! S01E02 (1080p).mkv"))
    _video(str(downloads / "[Erai-raws] Spy x Family S01E03 [1080p].mkv"))
    index = _index(tmp_path, deep=[str(downloads)])
    assert index.episode(sub, None, "ぼっち・ざ・ろっく！", [known]) == (None, 1)
    mine = _video(str(downloads / "[SubsPlease] Bocchi the Rock! S01E03 (1080p).mkv"))
    index = _index(tmp_path, deep=[str(downloads)])
    assert index.episode(sub, None, "ぼっち・ざ・ろっく！", [known]) == (None, 2), "two fit: none, even one of its own"
    os.remove(os.path.join(str(downloads), "[Erai-raws] Spy x Family S01E03 [1080p].mkv"))
    index = _index(tmp_path, deep=[str(downloads)])
    assert _same(index.episode(sub, None, "ぼっち・ざ・ろっく！", [known])[0], mine)


def test_a_folder_with_s04e14_twice_pairs_with_neither(tmp_path):
    sub = _subtitle(str(tmp_path / "data" / "ja" / "HighPriority" / TITLE / SUB_E14))
    folder = tmp_path / "Videos" / "Re Zero S4"
    known = _video(str(folder / VID_E13))
    _video(str(folder / VID_E14))
    _video(str(folder / "[Erai-raws] Re Zero kara Hajimeru Isekai Seikatsu S04E14 [1080p][HEVC].mkv"))
    index = _index(tmp_path, deep=[str(tmp_path / "Videos")])
    assert index.episode(sub, None, TITLE, [known]) == (None, 2)


def test_a_double_episode_pairs_only_with_the_same_double_episode(tmp_path):
    folder = tmp_path / "Videos" / "Re Zero S1"
    known = _video(str(folder / "[Group] Re Zero S01E01-E02 (BD 1080p).mkv"))
    double = _video(str(folder / "[Group] Re Zero S01E05-E06 (BD 1080p).mkv"))
    index = _index(tmp_path, deep=[str(tmp_path / "Videos")])
    show = tmp_path / "data" / "ja" / "HighPriority" / TITLE
    one = _subtitle(str(show / "Re_ゼロから始める異世界生活.S01E05.ja.srt"))
    both = _subtitle(str(show / "Re_ゼロから始める異世界生活.S01E05-E06.ja.srt"))
    assert index.episode(one, None, TITLE, [known]) == (None, 0), "episode 5 alone is never the double's video"
    assert _same(index.episode(both, None, TITLE, [known])[0], double)


def test_a_special_never_pairs_with_the_ordinary_episode_of_the_same_number(tmp_path):
    folder = tmp_path / "Videos" / "Re Zero"
    known = _video(str(folder / "[Group] Re Zero S01E02 (1080p).mkv"))
    ordinary = _video(str(folder / "[Group] Re Zero S01E01 (1080p).mkv"))
    ova = _video(str(folder / "[Group] Re Zero OVA S01E01 (1080p).mkv"))
    index = _index(tmp_path, deep=[str(tmp_path / "Videos")])
    show = tmp_path / "data" / "ja" / "HighPriority" / TITLE
    sp = _subtitle(str(show / "Re_ゼロから始める異世界生活 SP S01E01.ja.srt"))
    assert index.episode(sp, None, TITLE, [known]) == (None, 0), "an SP is no OVA and no episode 1"
    assert _same(index.episode(_subtitle(str(show / "Re_ゼロから始める異世界生活 OVA S01E01.ja.srt")), None, TITLE,
                               [known])[0], ova)
    assert _same(index.episode(_subtitle(str(show / "Re_ゼロから始める異世界生活.S01E01.ja.srt")), None, TITLE,
                               [known])[0], ordinary)


def test_a_cloud_placeholder_is_never_taken_and_a_name_without_sxxeyy_reads_nothing(tmp_path, monkeypatch):
    sub = _subtitle(str(tmp_path / "data" / "ja" / "HighPriority" / TITLE / SUB_E14))
    folder = tmp_path / "Videos" / "Re Zero S4"
    known = _video(str(folder / VID_E13))
    e14 = _video(str(folder / VID_E14))
    index = _index(tmp_path, deep=[str(tmp_path / "Videos")])
    real = runner._on_disk
    monkeypatch.setattr(runner, "_on_disk", lambda p: False if _same(p, e14) else real(p))
    assert index.episode(sub, None, TITLE, [known]) == (None, 0)
    monkeypatch.setattr(videos, "_list", lambda *a, **k: pytest.fail("a name without SxxEyy lists nothing"))
    plain = str(tmp_path / "data" / "ja" / "HighPriority" / TITLE / "Re Zero - 14.ja.srt")
    assert index.episode(plain, None, TITLE, [known]) == (None, 0)


def test_a_chinese_subtitle_pairs_with_its_video_by_sxxeyy_too(tmp_path):
    folder = tmp_path / "视频" / "雪中悍刀行"
    known = _video(str(folder / "[字幕组] Xue Zhong Han Dao Xing S01E01 [1080p].mp4"))
    e02 = _video(str(folder / "[字幕组] Xue Zhong Han Dao Xing S01E02 [1080p].mp4"))
    index = _index(tmp_path, deep=[str(tmp_path / "视频")])
    sub = _subtitle(str(tmp_path / "data" / "zh" / "HighPriority" / "雪中悍刀行" / "雪中悍刀行.S01E02.WEB-DL.zh-Hans.srt"))
    assert _same(index.episode(sub, None, "雪中悍刀行", [known])[0], e02)
    assert _same(index.episode(sub, None, "雪中悍刀行", ())[0], e02), "the folder is named like the show"


# --- Connect's step and ▶ --------------------------------------------------------------------------------------- #
class _Store:
    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


def _steps(sub, index, show, pairing=None):
    s = runner.Steps({"connect_enabled": True})
    s.pairing = lambda lang, job: pairing or {}
    s.subtitle = lambda lang, job: sub
    s._videos = lambda lang: index
    s._open = lambda lang: _Store()
    return s


def test_connects_video_step_takes_the_episodes_video_after_its_name_look_misses(tmp_path, monkeypatch):
    sub = _subtitle(str(tmp_path / "data" / "ja" / "HighPriority" / TITLE / SUB_E14))
    folder = tmp_path / "Videos" / "Re Zero S4"
    known = _video(str(folder / VID_E13))
    e14 = _video(str(folder / VID_E14))
    index = _index(tmp_path, deep=[str(tmp_path / "Videos")])
    asked = []
    monkeypatch.setattr(library, "show_videos",
                        lambda store, item: asked.append(item) or library.ShowVideos(TITLE, (known,), (7,)))
    assert _same(_steps(sub, index, None).video("ja", {"id": 1, "item_id": 7}), e14)
    assert asked == [7]
    plain = _subtitle(str(tmp_path / "data" / "ja" / "HighPriority" / TITLE / "Re Zero - 14.ja.srt"))
    assert _steps(plain, index, None).video("ja", {"id": 1, "item_id": 8}) is None
    assert asked == [7], "the store is read only for a name that writes SxxEyy"


def test_play_finds_the_same_video_for_the_window_and_the_journey(tmp_path, monkeypatch):
    from app.services import play
    sub = _subtitle(str(tmp_path / "data" / "ja" / "HighPriority" / TITLE / SUB_E14))
    folder = tmp_path / "Videos" / "Re Zero S4"
    known = _video(str(folder / VID_E13))
    e14 = _video(str(folder / VID_E14))
    saved = _index(tmp_path, deep=[str(tmp_path / "Videos")]).path
    monkeypatch.setattr(videos, "index_path", lambda lang: saved)
    monkeypatch.setattr("app.path_utils.get_data_path", lambda lang: str(tmp_path / "data" / lang))
    rel = f"HighPriority/{TITLE}/{SUB_E14}"
    found, why = play._find("ja", rel, "subtitle", {}, {}, play._finder("ja"),
                            show=lambda: library.ShowVideos(TITLE, (known,), ()))
    assert _same(found, e14) and why is None
    found, _why = play._find("ja", rel, "subtitle", {}, {}, play._finder("ja"),
                             show=lambda: library.ShowVideos(TITLE, (), ()))
    assert found is None, "no folder of the show known, none named like it: no ▶"
    assert os.path.exists(sub)
    # the journey's memo never keeps such a miss: a sibling linked later makes the show's folder known, and nothing
    # in its key moves with that; a hit, or an episode the look can't answer for, is kept as before
    assert play._by_episode(rel, {}) is True
    assert play._by_episode(rel, {"video_path": known}) is False
    assert play._by_episode(f"HighPriority/{TITLE}/Re Zero - 14.ja.srt", {}) is False
    assert play._by_episode(f"HighPriority/{TITLE}/Re Zero - 14.ja.srt",
                            {"producer": "source", "origin": str(tmp_path / SUB_E14)}) is True


def test_play_reads_a_shows_known_videos_once_for_all_its_episodes(monkeypatch):
    # ▶'s look asks up to 200 episodes a round: one store read answers every episode of the show
    from app import library_store
    from app.services import play
    c.library("ja")
    show = {"title": "Example Show", "season": 1, "episode": 5, "movie": False}
    with c.store() as s:
        ids = []
        for n in (5, 6, 7):
            sub = c.drop(f"Example Show - 0{n}.ja.srt")
            ids.append(s.register(sub, c.record(sub, f"v{n}", show=dict(show, episode=n),
                                                video_path=f"D:\\Shows\\Example Show\\Example Show - 0{n}.mkv")).added[0])
    opened = []
    real = library_store.open_store
    monkeypatch.setattr(library_store, "open_store", lambda *a, **k: opened.append(a) or real(*a, **k))
    shows = play._shows("ja")
    got = [shows(i) for i in ids]
    assert len(opened) == 1, "one reader open for the show's three episodes"
    assert got[0] is got[1] is got[2] and len(got[0].known) == 3
    assert shows(10 ** 9) == ("", (), ()) and len(opened) == 2


def test_show_videos_reads_the_folders_its_shows_records_name_from_the_store():
    c.library("ja")
    show = {"title": "Example Show", "season": 1, "episode": 5, "movie": False}
    with c.store() as s:
        e5 = c.drop("Example Show - 05.ja.srt")
        e6 = c.drop("Example Show - 06.ja.srt")
        a = s.register(e5, c.record(e5, "v5", show=show, video_path="D:\\Shows\\Example Show\\Example Show - 05.mkv"))
        b = s.register(e6, c.record(e6, "v6", show=dict(show, episode=6),
                                    video_path="D:\\Shows\\Example Show\\Example Show - 06.mkv"))
        five, six = a.added[0], b.added[0]
        got = library.show_videos(s, six)
        assert library.show_videos(s, 10 ** 9) == ("", (), ())
        assert s.item(five)["work_id"] == s.item(six)["work_id"]
    assert got.title and "D:\\Shows\\Example Show\\Example Show - 05.mkv" in got.known
    assert len(got.known) == len(set(got.known)) and {five, six} <= set(got.items)


# --- Find video's line ------------------------------------------------------------------------------------------ #
def _no_video_card(data_dir, names):
    from tests.test_services_needs import no_video_jobs, view_of, work
    work(31, TITLE)
    view = view_of([(31, f"HighPriority/{TITLE}", names, {})])
    for n, name in enumerate(names):
        _subtitle(os.path.join(data_dir, "HighPriority", TITLE, name))
    return needs.entries(view, connect=no_video_jobs(*range(1, len(names) + 1)))[0]


def test_find_video_never_offers_another_seasons_same_number_and_names_sxxeyy_on_its_line(tmp_path):
    data = str(tmp_path / "data" / "ja")
    entry = _no_video_card(data, [SUB_E14, SUB_E14.replace("S04E14", "S04E15")])
    videos_dir = tmp_path / "Videos"
    _video(str(videos_dir / "old" / VID_E14.replace("S04E14", "S01E14")))      # season 1's 14: never season 4's
    e14 = _video(str(videos_dir / "new" / VID_E14))
    _video(str(videos_dir / "a" / VID_E14.replace("S04E14", "S04E15")))
    _video(str(videos_dir / "b" / "[Erai-raws] Re Zero kara Hajimeru Isekai Seikatsu S04E15 [1080p].mkv"))
    settings = {"connect_video_folders": {"ja": [str(videos_dir)]}}
    _video(str(videos_dir / "Re Zero" / "Season 1" / "Re Zero - 14.mkv"))      # season 1's by its folder: never
    got = needs.find_videos("ja", entry, settings, data_dir=data, _sources_=[])
    (_l14, p14, why14), (_l15, p15, why15) = got
    assert _same(p14, e14) and why14.endswith("✓ found")
    assert (p15, why15) == (None, '✗ 2 videos have "S04E15" in their names: choose one')


# --- #817's Related: a waiting swap names Anki Miner's answer --------------------------------------------------- #
@pytest.fixture
def ledger(tmp_path):
    book = Ledger(str(tmp_path / "connect" / "ledger.sqlite"))
    try:
        yield book
    finally:
        book.close()


def _answered(ledger, item, word, outcome, app="3.13.0"):
    ledger.conn.execute("INSERT INTO jobs (language, item_id, state, created_at, updated_at) VALUES "
                        "('ja', ?, 'done', 't', 't')", (item,))
    job = ledger.conn.execute("SELECT MAX(id) FROM jobs").fetchone()[0]
    with ledger.transaction():
        ledger.conn.execute("INSERT INTO batches (job_id, attempt, run_dir, anki_miner, state, started_at) VALUES "
                            "(?, 1, 'r', ?, 'done', 't')", (job, app))
        ledger.record_outcomes(job, 1, [{"word": word, "reading": "ググット", "outcome": outcome}])


def test_a_wait_after_anki_miner_had_no_definition_says_so_not_the_episodes_tried(ledger):
    row = {"word": "ぐぐっと", "reading": "ググット"}
    assert swap._tried_why(ledger, "ja", row, [11]) == swap.TRIED                       # nothing said: as before
    _answered(ledger, 11, "ぐぐっと", "not_found")
    assert swap._tried_why(ledger, "ja", row, [11]) == swap.NOT_FOUND
    _answered(ledger, 12, "ぐぐっと", "no_definition")
    assert swap._tried_why(ledger, "ja", row, [11, 12]) == swap.NO_DEFINITION           # the dictionary's answer first
    assert swap._tried_why(ledger, "ja", {"word": "上昇", "reading": ""}, [11, 12]) == swap.TRIED   # another word's


def test_a_word_no_pick_sends_any_more_waits_as_no_definition_though_its_tried_episodes_never_sent_it(ledger):
    # two episodes answered no definition (`Ledger.uncardable`): the swap's own episodes never sent it, the reason
    # is still the dictionary's
    _answered(ledger, 3, "ぐぐっと", "no_definition")
    _answered(ledger, 4, "ぐぐっと", "no_definition")
    assert swap._tried_why(ledger, "ja", {"word": "ぐぐっと", "reading": "ググット"}, [11]) == swap.NO_DEFINITION


def test_the_waiting_card_says_anki_miners_answer_in_its_words():
    record = {"made": [], "waits": [{"id": 1, "word": "ぐぐっと", "why": swap.NO_DEFINITION}]}
    e = needs._swap_entries({"swaps": record}, frozenset())[0]
    assert e.title == "No new card for 「ぐぐっと」 yet."
    assert [ln.text for ln in e.lines] == ["「ぐぐっと」: Anki Miner's dictionary has no entry for it"]
    from app.connect.ledger import LEFT_WHY
    assert needs.STRINGS["swap_why"][swap.NO_DEFINITION] == LEFT_WHY["no_definition"]     # one set of words
    assert needs.STRINGS["swap_why"][swap.NOT_FOUND] == LEFT_WHY["not_found"]
