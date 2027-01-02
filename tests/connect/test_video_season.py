"""A video of the wrong season (VIDEO-SEASON): which season of its show a file is, one rule for Connect's own look,
▶ and *Find videos* (`episode_names.season_of`).

The report: a release that numbers each season from 1 writes `S01E10` in season 2's folder, under season 2's title, and
the one video that wrote `S01E10` was season 1's. Nobody is asked in Connect's look or on ▶, so a card got season 1's
picture and sound under season 2's sentence. What the show says counts over the file's own number, and nothing is
taken on a doubt; the pairs that were right before stay.

Made-up shows in Japanese and Chinese, tiny files in temp folders.
"""
import os

import pytest

from app.connect import library, videos
from app.episode_names import FINAL, season_episode, season_of, seasons_apart
from app.services import needs
from tests.connect.test_video_by_season_episode import _index, _same, _steps, _subtitle, _video

SHOWS = [  # (title, the show's folder, season 2's subtitle, season 1's video, season 2's video)
    ("風守りの宿 Season 2", "風守りの宿", "S02/風守りの宿 S2 (01-13)/風守りの宿 II.S01E10.JA.srt",
     "S01/風守りの宿 - S01E10 [1080p].mkv", "S02/風守りの宿 - S02E10 [1080p].mkv"),
    ("云上客栈 第二季", "云上客栈", "第二季/云上客栈 第二季.S01E10.zh-Hans.srt",
     "第一季/云上客栈.S01E10.1080p.mkv", "第二季/云上客栈.S02E10.1080p.mkv"),
]


@pytest.fixture(params=SHOWS, ids=["ja", "zh"])
def show(request, tmp_path):
    title, folder, sub, first, second = request.param

    class Show:
        pass
    s = Show()
    s.title, s.rel, s.videos = title, f"Graduated/{folder}/{sub}", tmp_path / "Videos"
    s.data = tmp_path / "data"
    s.sub = _subtitle(str(s.data / "Graduated" / folder / sub))
    s.first, s.second = str(s.videos / folder / first), str(s.videos / folder / second)
    return s


def _look(tmp_path, show):
    return _index(tmp_path, deep=[str(show.videos)]).episode(show.sub, None, show.title, ())


# --- the rule ------------------------------------------------------------------------------------------------------ #
@pytest.mark.parametrize("path, title, want", [
    ("風守り/S02/風守り II.S01E10.srt", "風守り Season 2", (2, True)),             # the report: three places say 2
    ("風守り II/S01/風守り.S01E10.srt", "", (2, True)),                          # each season a folder of its own
    ("云上/第二季/云上.S01E10.srt", "", (2, True)),
    ("云上客栈第二季.S01E10.srt", "", (2, True)),                                  # no space before it
    ("Kazamori/Kazamori 2nd Season S01E10.mkv", "", (2, True)),
    ("Kazamori/Kazamori.Season.3.S01E10.mkv", "", (3, True)),
    ("Kazamori Season 3 Part 2/Kazamori S01E05.srt", "", (3, True)),
    ("Kazamori/S02/Webrip/Kazamori.S01E10.srt", "", (2, True)),
    ("Kazamori S2/Kazamori - 10.srt", "", (2, True)),                             # no season beside its number
    ("Kazamori The Final Season/Kazamori.S01E10.srt", "", (FINAL, True)),         # a season, its number not said
    # as written, as before
    ("Kazamori/Kazamori.S01E10.srt", "Kazamori", (1, True)),
    ("Kazamori/Kazamori - S02E14.mkv", "Kazamori", (2, True)),
    ("Kazamori/S04/Kazamori S04E01.mkv", "Kazamori Season 4", (4, True)),
    ("Kazamori/S02/Kazamori.S00E01.srt", "Kazamori Season 2", (0, True)),         # a special keeps its own
    ("Mob Psycho 100/Mob Psycho 100.S01E10.srt", "Mob Psycho 100", (1, True)),    # a show's own numeral
    ("86/86.S01E10.srt", "86", (1, True)),
    ("K/K.S01E10.srt", "K", (1, True)),
    ("Kazamori/Kazamori - 10.srt", "Kazamori", (None, True)),
    ("Kazamori Final Season/Kazamori.S04E10.srt", "", (4, True)),
    # one folder holding several seasons says none of them: each file's own number stands
    ("Kazamori S1 + S2/Kazamori S01E03.mkv", "", (1, True)),
    ("Kazamori S1 + S2/Kazamori S02E03.mkv", "", (2, True)),
    ("Kazamori Season 1 & Season 2/Kazamori S01E03.mkv", "", (1, True)),
    ("Kazamori 1st & 2nd Season/Kazamori S01E03.mkv", "", (1, True)),
    ("Kazamori I + II/Kazamori S01E03.mkv", "", (1, True)),
    ("Kazamori.S01.S02/Kazamori.S01E03.mkv", "", (1, True)),
    ("風守り 第1期・第2期/風守り S01E03.mkv", "風守り 第1期・第2期", (1, True)),
    ("云上客栈 第一季+第二季/云上客栈 S01E03.mkv", "", (1, True)),
    ("云上客栈 第一季至第三季/云上客栈 S01E03.mkv", "", (1, True)),
    ("Kazamori V S2/Kazamori V S01E03.mkv", "Kazamori V S2", (1, False)),          # a show's own numeral, no pack
    # two places that disagree: a doubt
    ("Kazamori/S01/Kazamori II.S01E10.srt", "", (1, False)),
    ("Kazamori/S01/Kazamori.S01E10.srt", "Kazamori Season 2", (1, False)),
    ("Kazamori/S02/Kazamori.S03E10.srt", "", (3, False)),
    ("Kazamori/S03/Kazamori.S03E10.srt", "Kazamori Season 2", (3, True)),         # ... its folder behind the number
])
def test_the_season_the_show_says_counts_over_the_files_own_number(path, title, want):
    assert season_of(path, title=title) == want


def test_a_copy_is_read_with_its_originals_folders():
    copy, origin = "data/ja/Library/風守り/風守り.S01E10.ja.srt", "D:\\Anime\\風守り\\S02\\風守り.S01E10.ja.srt"
    assert season_episode(copy, origin, "風守り") == (2, (10,), None, False)
    assert season_episode(copy, None, "風守り") == (1, (10,), None, False)


def test_two_files_are_of_two_seasons_only_when_both_surely_say_so():
    assert seasons_apart(("風守り/S2/風守り - 10.srt", None), "V/風守り/S1/風守り - 10.mkv")
    assert not seasons_apart(("風守り/S2/風守り - 10.srt", None), "V/風守り/風守り - 10.mkv"), "the video says none"
    assert not seasons_apart(("風守り/風守り.S01E10.srt", None), "V/S01/風守り II.S01E10.mkv"), "a doubt"
    assert not seasons_apart(("風守り Final Season/風守り - 10.srt", None), "V/風守り S4/風守り - 10.mkv")


def test_a_film_of_one_name_is_its_own_whatever_seasons_folder_either_is_in():
    # why: no episode number, so no other season has one of its name; the base took it, by its name
    assert not seasons_apart(("風守り/S2/劇場版 風守り.srt", None), "V/風守り/S1/劇場版 風守り.mkv")
    assert not seasons_apart(("云上客栈/第二季/云上客栈 大电影.srt", None), "V/云上客栈/第一季/云上客栈 大电影.mkv")


# --- Connect's own look and ▶: nobody is asked ----------------------------------------------------------------------- #
def test_the_look_nobody_is_asked_in_never_takes_another_seasons_video(tmp_path, show):
    _video(show.first)
    assert _look(tmp_path, show) == (None, 0), "season 1's S01E10 is not season 2's"
    _video(show.second)
    assert _same(_look(tmp_path, show)[0], show.second), "season 2's own, whatever number the subtitle writes"


def test_a_video_numbered_from_one_in_its_seasons_folder_is_that_seasons(tmp_path, show):
    # the video's side reads by the same rule: season 2's own S01E10 pairs, and is never taken for season 1's
    own = _video(os.path.join(os.path.dirname(show.second), "KMZ.S01E10.mkv"))
    assert _same(_look(tmp_path, show)[0], own)
    first = _subtitle(str(show.data / "Graduated" / "S01" / os.path.basename(show.first).replace(".mkv", ".ja.srt")))
    title = show.title.rsplit(" ", 2 if "Season" in show.title else 1)[0]
    assert _index(tmp_path, deep=[str(show.videos)]).episode(first, None, title, ()) == (None, 0)


def test_connects_step_and_play_say_the_same(tmp_path, show, monkeypatch):
    from app.services import play
    _video(show.first)
    monkeypatch.setattr(library, "show_videos", lambda store, item: library.ShowVideos(show.title, (), (7,)))
    monkeypatch.setattr("app.path_utils.get_data_path", lambda lang: str(show.data))

    def both():
        index = _index(tmp_path, deep=[str(show.videos)])
        monkeypatch.setattr(videos, "index_path", lambda lang: index.path)
        found, _why = play._find("ja", show.rel, "subtitle", {}, {}, play._finder("ja"),
                                 show=lambda: library.ShowVideos(show.title, (), ()))
        return _steps(show.sub, index, None).video("ja", {"id": 1, "item_id": 7}), found
    assert both() == (None, None)
    _video(show.second)
    connects, plays = both()
    assert _same(connects, show.second) and _same(plays, show.second)


def test_a_video_of_the_same_name_in_another_seasons_folder_is_not_this_ones(tmp_path, monkeypatch):
    monkeypatch.setattr(library, "show_videos", lambda store, item: library.ShowVideos("風守り", (), (7,)))
    # both seasons numbered from 1 and named alike: the name look took the one it found, wherever it was
    sub = _subtitle(str(tmp_path / "data" / "ja" / "Library" / "風守り" / "S2" / "風守り - 10.ja.srt"))
    _video(str(tmp_path / "Videos" / "風守り" / "S1" / "風守り - 10.mkv"))
    names = videos.names_for(sub)
    index = _index(tmp_path, deep=[str(tmp_path / "Videos")])
    assert index.find(names, of=(sub, None)) is None
    assert _steps(sub, index, None).video("ja", {"id": 1, "item_id": 7}) is None
    mine = _video(str(tmp_path / "Videos" / "風守り" / "S2" / "風守り - 10.mkv"))
    index = _index(tmp_path, deep=[str(tmp_path / "Videos")])
    assert _same(index.find(names, of=(sub, None)), mine), "two of one name: the one of its own season"


def test_only_the_title_says_the_season_of_a_video_named_the_same(tmp_path, monkeypatch):
    sub = _subtitle(str(tmp_path / "data" / "ja" / "Library" / "云上客栈" / "云上客栈.S01E10.zh.srt"))
    _video(str(tmp_path / "Videos" / "第一季" / "云上客栈.S01E10.mkv"))
    titles = []
    monkeypatch.setattr(library, "show_videos",
                        lambda store, item: titles.append(item) or library.ShowVideos("云上客栈 第二季", (), (7,)))
    index = _index(tmp_path, deep=[str(tmp_path / "Videos")])
    assert _steps(sub, index, None).video("zh", {"id": 1, "item_id": 7}) is None
    mine = _video(str(tmp_path / "Videos" / "第二季" / "云上客栈.S01E10.mkv"))
    index = _index(tmp_path, deep=[str(tmp_path / "Videos")])
    assert _same(_steps(sub, index, None).video("zh", {"id": 1, "item_id": 7}), mine)
    assert titles


def test_a_link_made_by_hand_stands_whatever_season_its_name_says(tmp_path, show):
    first = _video(show.first)
    _video(show.second)
    linked = {"producer": "surasura", "video_path": first}
    steps = _steps(show.sub, _index(tmp_path, deep=[str(show.videos)]), None, pairing=linked)
    assert _same(steps.video("ja", {"id": 1, "item_id": 7}), first)


def test_an_answer_the_journey_kept_under_the_old_rule_is_looked_for_again(tmp_path, monkeypatch):
    from app.services import play
    monkeypatch.setattr(videos, "index_path", lambda lang: str(tmp_path / "none.json"))

    def key():
        return play._memo_key("ja", "subtitle", [], "", [], {}, {}, {})
    now = key()
    monkeypatch.setattr(play, "LOOK_RULE", "")
    assert key() != now


# --- Find videos ----------------------------------------------------------------------------------------------------- #
def _find(show, number=10, places=None):
    line = needs.NeedLine(key="item:7", text="Ep 10", item_id=7, label="Ep 10", number=number, rel_path=show.rel,
                          actions=())
    return needs._find_one(line, str(show.data), ((), tuple(places or (str(show.videos),))), show.title,
                           needs._Lister())


def test_find_videos_shows_another_seasons_as_a_question_never_as_found(show):
    first = _video(show.first)
    label, path, why = _find(show)
    assert (label, path) == ("Ep 10", None), "nothing to link"
    assert why == needs.STRINGS["why_season"].format(name=os.path.basename(first), s=1)
    assert "found" not in why and why.endswith("Season 1?")
    second = _video(show.second)
    _label, path, why = _find(show)
    assert _same(path, second) and "found" in why


def test_the_very_number_looked_for_in_another_seasons_folder_is_asked_about_never_said_to_be_nowhere(show):
    # why: the card said *nothing with "S02E10" in its name* of a file named just so
    odd = _video(os.path.join(os.path.dirname(show.first), os.path.basename(show.second)))
    asked = needs.STRINGS["why_season_unsure"].format(name=os.path.basename(odd))
    assert _find(show)[1:] == (None, asked)
    assert needs.find_in_folder(_card(show, 10), str(show.videos))[0][1:] == (None, asked)


def test_find_videos_finds_a_later_season_numbered_plainly_and_asks_about_the_first(tmp_path, show):
    show.rel = show.rel.rsplit("/", 1)[0] + "/10.srt"            # no season written beside its number
    _video(show.first)
    _label, path, why = _find(show)
    assert path is None and why.endswith("Season 1?")
    _video(show.second)
    assert _same(_find(show)[1], show.second)


def test_find_videos_never_asks_about_another_shows_same_number(tmp_path, show):
    _video(str(tmp_path / "Videos" / "Other" / "別の話 - S01E10.mkv"))
    assert _find(show)[2] == needs.STRINGS["why_none"].format(n="S02E10")


@pytest.mark.parametrize("title, sub, first, second", [
    ("風守りの宿", "風守りの宿 S2 - 03.ja.srt", "[G] 風守りの宿 - 03.mkv", "[G] 風守りの宿 S2 - 03.mkv"),
    ("云上客栈", "云上客栈 第二季 第03集.zh.srt", "云上客栈 第03集.mkv", "云上客栈 第二季 第03集.mkv")], ids=["ja", "zh"])
def test_of_two_with_one_number_the_one_that_says_the_lines_season_is_its_own(tmp_path, title, sub, first, second):
    # why: one folder holds every season, the first one's files naming none: every later episode asked to choose one
    one, two = (_video(str(tmp_path / "Videos" / title / n)) for n in (first, second))

    class Show:
        rel, data, videos = f"HighPriority/{title}/{sub}", tmp_path / "data", tmp_path / "Videos"
    Show.title = title
    assert _same(_find(Show, 3)[1], two)
    card = needs.Entry(key="video:1", kind=needs.NO_VIDEO, title="", actions=(), unseen=False, say="", lines=(
        needs.NeedLine(key="item:3", text="Ep 3", item_id=3, label="Ep 3", number=3, rel_path=Show.rel, actions=()),),
        data={"title": title})
    assert _same(needs.find_in_folder(card, str(tmp_path / "Videos"))[0][1], two)
    Show.rel = f"HighPriority/{title}/{first[4:] if first.startswith('[G] ') else first}".replace(".mkv", ".srt")
    assert _same(_find(Show, 3)[1], one), "the first season's line: the one that says no season either"


# --- *Choose a folder…* ---------------------------------------------------------------------------------------------- #
def _card(show, *numbers):
    base = show.rel.rsplit("/", 1)
    lines = [needs.NeedLine(key=f"item:{n}", text=f"Ep {n}", item_id=n, label=f"Ep {n}", number=n,
                            rel_path=f"{base[0]}/{base[1].replace('E10', f'E{n:02d}')}", actions=()) for n in numbers]
    return needs.Entry(key="video:1", kind=needs.NO_VIDEO, title="", lines=tuple(lines), actions=(), unseen=False,
                       say="", data={"title": show.title})


def test_a_folder_chosen_matches_its_videos_to_the_waiting_episodes_by_number(tmp_path, show):
    # a folder Surasura never looks in, its files named in another script with no season at all
    folder = tmp_path / "Elsewhere" / "KMZ"
    nine, ten = (_video(str(folder / f"[Kumo] KMZ - {n:02d} [BD 1080p].mkv")) for n in (9, 10))
    got = needs.find_in_folder(_card(show, 9, 10, 11), str(folder))
    assert [g[0] for g in got] == ["Ep 9", "Ep 10", "Ep 11"]
    assert _same(got[0][1], nine) and _same(got[1][1], ten) and "found" in got[1][2]
    assert got[2][1:] == (None, needs.STRINGS["why_none"].format(n="S02E11"))


def test_the_shows_whole_folder_chosen_gives_its_own_season_and_asks_when_only_another_is_there(show):
    first, top = _video(show.first), os.path.dirname(os.path.dirname(show.first))
    assert needs.find_in_folder(_card(show, 10), top)[0][1:] == (
        None, needs.STRINGS["why_season"].format(name=os.path.basename(first), s=1))
    second = _video(show.second)
    assert _same(needs.find_in_folder(_card(show, 10), top)[0][1], second)
    # the very folder of the videos chosen: the learner's word counts over their names'
    assert _same(needs.find_in_folder(_card(show, 10), os.path.dirname(first))[0][1], first)


def test_a_folder_with_two_of_one_number_gone_or_empty_gives_nothing_to_link(tmp_path, show):
    folder = tmp_path / "Elsewhere"
    _video(str(folder / "A - 10.mkv"))
    _video(str(folder / "B - 10.mkv"))
    assert needs.find_in_folder(_card(show, 10), str(folder))[0][1:] == (
        None, needs.STRINGS["why_many"].format(k=2, n="S02E10"))
    assert needs.find_in_folder(_card(show, 10), str(tmp_path / "gone"))[0][1] is None
