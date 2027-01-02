"""An episode marked pre-studied whose only video is another season's (MINE-STUDIED and VIDEO-SEASON together).

The mark asks Connect for the episode's cards by itself; the look for its video no longer takes season 1's `S01E10` for
season 2's. So the mark's job meets "no video" where the day before it made cards with the wrong pictures. What must
hold: no card from the other season, each mark asked once and its job kept (not used up, not asked again at every
look), the cards made by themselves, each word once, the day the right video is there; an un-mark meanwhile ends it.

The suite's store and lists (`test_mine_studied`), real files by name on the disk, Connect's own look for a video
(`runner.Steps.video`); a stand-in Anki Miner and Anki. Japanese and Chinese.
"""
import os

import pytest

from app.connect import level, library, runner
from app.connect.ledger import Ledger
from tests import connect_helpers as c
from tests.cli_helpers import same_token_store_as_the_children  # noqa: F401  (autouse)
from tests.connect.fake_steps import FakeSteps
from tests.connect.test_mine_studied import ON, _jobs, _mark, _mined, evening, lang  # noqa: F401  (fixtures)
from tests.connect.test_video_by_season_episode import _index, _same, _steps, _subtitle, _video

# (the show's title, season 2's subtitle, season 1's video, season 2's video): each season numbered from 1
SHOW = {"ja": ("風守りの宿 Season 2", "風守りの宿/S02/風守りの宿 II.S01E{n}.JA.srt",
               "風守りの宿/S01/風守りの宿 - S01E{n} [1080p].mkv", "風守りの宿/S02/風守りの宿 - S02E{n} [1080p].mkv"),
        "zh": ("云上客栈 第二季", "云上客栈/第二季/云上客栈 第二季.S01E{n}.zh-Hans.srt",
               "云上客栈/第一季/云上客栈.S01E{n}.1080p.mkv", "云上客栈/第二季/云上客栈.S02E{n}.1080p.mkv")}
OWN = {"ja": ("夜市", "ヤイチ"), "zh": ("夜市", "yè shì")}


class _Evening:
    """`mined` (episode 10, its cards made before) and `never` (episode 11), both far from season 2's videos."""

    def __init__(self, lang, evening, tmp_path, monkeypatch):
        (self.top, self.other, self.mined, self.never), self.before, self.added, _held = evening
        self.lang, self.root, self.cut = lang, tmp_path, {}
        title, self.sub, self.first, self.second = SHOW[lang]
        monkeypatch.setattr(library, "show_videos", lambda store, item: library.ShowVideos(title, (), ()))
        self.number = {self.mined: 10, self.never: 11}
        self.subs = {i: _subtitle(str(tmp_path / "data" / self.sub.format(n=n))) for i, n in self.number.items()}
        _mined(lang, self.mined, *self.before)

    def video(self, which, item_id):
        return _video(str(self.root / "Videos" / which.format(n=self.number[item_id])))

    def run(self, marked):
        """Connect's run: its own look at the marks, then the jobs -> (its answer, {job's item: its newest job})."""
        world, index = self, _index(self.root, deep=[str(self.root / "Videos")])

        class Steps(FakeSteps):
            def consume(self, language, ledger):
                return runner.Steps.consume(self, language, ledger)

            def store_id(self, _lang):
                with c.store(world.lang) as s:
                    return library.store_id(s)

            def video(self, language, job):
                found = _steps(world.subs[job["item_id"]], index, None).video(language, job)
                world.cut[job["item_id"]] = found
                return found
        steps = Steps(str(self.root), {"line": {self.lang: [self.top, self.other]}, "prestudied_only": True,
                                       "prestudied": list(marked), "words": {str(self.never): [OWN[self.lang]]}})
        steps.loaded = dict(ON)
        with Ledger() as ledger:
            out = runner.run({}, [self.lang], steps=steps, ledger=ledger, sleep=lambda s: None, looks=1)
        return out["languages"][self.lang], {j["item_id"]: j for j in _jobs(self.lang)}, steps.anki.words()


@pytest.fixture
def world(lang, evening, tmp_path, monkeypatch):  # noqa: F811
    return _Evening(lang, evening, tmp_path, monkeypatch)


def test_a_marked_episode_waits_for_its_own_seasons_video_and_then_makes_each_card_once(world):
    both = (world.mined, world.never)
    for item_id in both:
        world.video(world.first, item_id)                   # season 1's, with the very numbers the subtitles write
        _mark(world.lang, item_id)
    for _look in range(2):                                  # (the next start: nothing asked twice, nothing used up)
        out, jobs, cards = world.run(both)
        assert not out["done"] and cards == [] and world.cut == dict.fromkeys(both)
        assert {i: (j["source"], j["state"], j["reason"]) for i, j in jobs.items()} == {
            world.mined: (level.TOP_UP, "waiting", runner.LEVEL_NO_VIDEO),      # cards there already: waits quietly
            world.never: (level.PRESTUDIED, "waiting", runner.NO_VIDEO)}        # none yet: *Needs you* asks for it
        assert len(_jobs(world.lang)) == 2
    right = {i: world.video(world.second, i) for i in both}
    out, jobs, cards = world.run(both)
    assert sorted(out["done"]) == sorted(both) and {j["state"] for j in jobs.values()} == {"done"}
    assert all(_same(world.cut[i], right[i]) for i in both)
    assert sorted(cards) == sorted([w for w, _r in world.added] + [OWN[world.lang][0]])
    out, _jobs_now, again = world.run(both)
    assert not out["done"] and sorted(again) == sorted(cards) and len(_jobs(world.lang)) == 2


def test_un_marked_while_it_waits_for_its_video_it_makes_nothing_when_the_video_comes(world):
    world.video(world.first, world.never)
    _mark(world.lang, world.never)
    world.run([world.never])
    _mark(world.lang, world.never, on=False)
    world.video(world.second, world.never)
    out, jobs, cards = world.run([])
    assert cards == [] and not out["done"] and jobs[world.never]["state"] == "dropped"
