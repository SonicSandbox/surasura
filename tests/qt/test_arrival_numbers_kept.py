"""CLOSED-2: New arrivals' numbers at the next open come from the figures kept on disk, and only what moved is asked.

`ArrivalNumbers` over a stand-in worker that names its answers as the real one does (`arrival_figures.file_keys`; the
real worker's key is held to it by `tests/test_arrival_figures.py`); an open is a new `ArrivalNumbers` on the same file.
"""
import json
import os
import sys
import time
import types

import pytest

from app import arrival_figures as figures
from app.qt import arrivals

NAMES = {"ja": ("葬送のフリーレン", "夜は短し歩けよ乙女"), "zh": ("漫长的季节", "三体")}


class Worker:
    def __init__(self, world):
        self.world, self.asked, self.waiting = world, [], []

    def drop(self, _rid):
        return False                                # (it has every ask already: each one's answer comes)

    def estimate(self, path, placed=0, callback=None, piece=(), pressed=False, show=None):
        self.asked.append(os.path.basename(path))
        if self.world.paused:                       # (New arrivals' circle paused: unanswered until its resume)
            self.waiting.append(lambda: self.estimate(path, placed, callback, piece, pressed))
            return
        n = len(os.path.basename(path)) + os.stat(path).st_size + placed + self.world.more
        key = list(figures.file_keys(self.world.fits, map(figures.stamp, (*piece[:placed], path))))[-1]
        callback({"plan": self.world.plan, "n_new_top": n, "n_new_after_show": n - 1 if placed else None,
                  "known": 90, "counted": 100, "ks": [9, 5, 1], "key": key, "words": ["語"] * 50})

    def resume(self):
        self.world.paused, waiting, self.waiting = False, self.waiting, []
        for ask in waiting:
            ask()


@pytest.fixture(params=["ja", "zh"])
def world(request, tmp_path, monkeypatch):
    show, book = NAMES[request.param]
    w = types.SimpleNamespace(lang=request.param, fits="fits-1", plan="sig-1", paused=False, more=0)
    w.data = tmp_path / "data"
    rels = [[f"{show}/{show} - 0{n}.srt" for n in (1, 2, 3)], [f"{book}.txt"]]
    for rel in sum(rels, []):
        (w.data / rel).parent.mkdir(parents=True, exist_ok=True)
        (w.data / rel).write_text(rel, encoding="utf-8")
    w.arrivals = (types.SimpleNamespace(key="p1", item_ids=(1, 2, 3), rel_paths=tuple(rels[0])),
                  types.SimpleNamespace(key="i9", item_ids=(9,), rel_paths=tuple(rels[1])))
    known = tmp_path / "KnownWord.json"
    known.write_text("{}", encoding="utf-8")
    w.known = known
    monkeypatch.setattr(figures, "fits", lambda language: w.fits and f"{language} {w.fits}")
    w.fits_of = lambda language: f"{language} {w.fits}"

    def opened(show=True):
        worker, handed = Worker(types.SimpleNamespace(**{**vars(w), "fits": w.fits_of(w.lang)})), []
        nums = arrivals.ArrivalNumbers(worker, lambda: w.lang, on_change=handed.append, data_path=str(w.data),
                                       known_file=str(known), run=lambda fn: fn(), every=0.0,
                                       store_file=lambda language: str(tmp_path / f"arrival_numbers_{language}.json"))
        if show:
            nums.want(w.arrivals)
        return nums, worker, handed
    w.open, w.file = opened, tmp_path / f"arrival_numbers_{request.param}.json"
    return w


def _touch(path):
    st = os.stat(path)
    os.utime(path, ns=(st.st_atime_ns, st.st_mtime_ns + 2_000_000_000))


def test_the_next_open_shows_every_figure_at_once_and_asks_nothing(world):
    nums, worker, _handed = world.open()
    assert len(worker.asked) == 4
    first, shown = nums.estimates(), [nums.figures(i) for i in (1, 2, 3, 9)]
    nums.save()
    world.paused = True                                         # a paused circle: what is kept still shows
    nums, worker, handed = world.open()
    assert worker.asked == [] and handed == [first] and set(first) == {1, 2, 3, 9}    # one hand-on: one view built
    assert [nums.figures(i) for i in (1, 2, 3, 9)] == [(k, c, n, list(ks) and tuple(ks)) for k, c, n, ks in shown]
    before = world.file.stat().st_mtime_ns
    nums.save()
    assert world.file.stat().st_mtime_ns == before              # nothing moved: nothing written


@pytest.mark.parametrize("which,asked", [(0, 3), (1, 2), (2, 1)])
def test_a_changed_file_drops_its_figure_and_the_later_ones_of_its_show_alone(world, which, asked):
    world.open()[0].save()
    _touch(world.data / world.arrivals[0].rel_paths[which])
    nums, worker, _handed = world.open()
    assert worker.asked == [os.path.basename(r) for r in world.arrivals[0].rel_paths[which:]]
    assert len(worker.asked) == asked and set(nums.estimates()) == {1, 2, 3, 9}


def test_a_pause_leaves_a_changed_file_unanswered_never_a_dash_and_never_saved(world):
    world.open()[0].save()
    _touch(world.data / world.arrivals[0].rel_paths[2])
    world.paused = True
    nums, worker, _handed = world.open()
    assert set(nums.estimates()) == {1, 2, 9} and nums.figures(3) is None       # (0, 0, None, None) is the dash
    nums.save()
    assert len(figures.read(str(world.file))) == 3
    worker.resume()                                             # each ask of it answered the same, however often
    n = nums.estimates()[3]
    assert set(nums.estimates()) == {1, 2, 3, 9} and set(worker.asked) == {os.path.basename(
        world.arrivals[0].rel_paths[2])}
    nums.save()
    world.paused = False
    nums, worker, _handed = world.open()
    assert worker.asked == [] and nums.estimates()[3] == n


def test_a_worker_stopped_before_its_answer_leaves_no_figure_on_disk(world):
    world.paused = True
    nums, _worker, _handed = world.open()
    nums._answer(9, False, nums._token[1], {"error": "the arrivals worker was stopped"}, world.lang)
    nums.save()
    assert not world.file.exists()


def test_a_late_answer_asked_before_the_known_words_moved_pushes_no_number_out(world):
    # The asks of before wait (a pause, a busy computer) while the known words move; the ones of now are answered first
    # (kept, or a press), with a file only they know. The late ones then took its number off the tray.
    world.paused = True
    nums, worker, _handed = world.open()
    late, worker.waiting, worker.world.paused = worker.waiting, [], False
    _touch(world.known)
    (world.data / "new.txt").write_text("新しい", encoding="utf-8")
    nums.want(world.arrivals + (types.SimpleNamespace(key="i12", item_ids=(12,), rel_paths=("new.txt",)),))
    shown = nums.estimates()
    assert set(shown) == {1, 2, 3, 9, 12}
    for ask in late:
        ask()
        assert nums.estimates() == shown
    assert nums.figures(12) is not None and nums.figures(1) is not None


def test_anything_else_moved_drops_every_figure_none_shown_as_todays(world):
    world.open()[0].save()
    world.fits, world.paused = "fits-2", True                   # the plan, a list, a setting, an update
    nums, worker, handed = world.open()
    assert len(worker.asked) == 4 and handed == [] and nums.estimates() == {}
    nums.save()                                                 # closed before any answer: the file is left alone
    world.fits = "fits-1"
    assert world.open()[1].asked == []


def test_a_damaged_file_is_ignored_and_written_whole_at_the_next_close(world):
    world.open()[0].save()
    world.file.write_text(world.file.read_text(encoding="utf-8")[:60], encoding="utf-8")
    nums, worker, _handed = world.open()
    assert len(worker.asked) == 4
    nums.save()
    assert world.open()[1].asked == []


def test_a_figure_whose_arrival_left_is_kept_no_longer_and_a_new_one_alone_is_asked(world):
    world.open()[0].save()
    world.arrivals = world.arrivals[:1]                         # the book was placed
    nums, worker, _handed = world.open()
    nums.save()
    assert worker.asked == [] and len(figures.read(str(world.file))) == 3
    (world.data / "new.txt").write_text("新しい", encoding="utf-8")
    world.arrivals += (types.SimpleNamespace(key="i12", item_ids=(12,), rel_paths=("new.txt",)),)
    assert world.open()[1].asked == ["new.txt"]


def test_a_window_closed_before_its_arrivals_came_leaves_the_file_as_it_was(world):
    world.open()[0].save()
    held = world.file.read_bytes()
    nums, _worker, _handed = world.open(show=False)
    nums.save()
    assert world.file.read_bytes() == held


def test_a_window_closed_while_the_kept_file_is_still_read_leaves_it_as_it_was(world):
    world.open()[0].save()
    held = world.file.read_bytes()
    nums, _worker, _handed = world.open(show=False)
    nums._answer(9, False, None, {"plan": "sig-1", "n_new_top": 4, "key": "a press's, before the first look"})
    nums.save()                                                 # (nothing raised out of the window's close either)
    assert world.file.read_bytes() == held


def test_a_window_closed_amid_the_count_after_a_generate_keeps_the_new_plans_figures_alone(world):
    nums, _worker, _handed = world.open()
    nums._answer(9, False, nums._token[1], {"plan": "sig-2", "n_new_top": 4, "known": 9, "counted": 10, "key": "new"},
                 world.lang)
    nums.save()
    assert {k: a["plan"] for k, a in figures.read(str(world.file)).items()} == {"new": "sig-2"}


def test_a_language_switch_keeps_the_figures_of_the_library_left(world):
    nums, worker, _handed = world.open()
    left, world.lang = world.lang, "zh" if world.lang == "ja" else "ja"
    nums.want(())
    assert len(figures.read(str(world.file))) == 4 and nums.estimates() == {}
    world.lang = left
    nums.want(tuple(world.arrivals))
    assert len(worker.asked) == 4 and set(nums.estimates()) == {1, 2, 3, 9}


def test_a_plan_read_late_at_the_start_asks_nothing_again(world):
    # The window's plan key is None until its numbers load; the tray's first opening then found it moved and asked
    # every file again.
    world.open()[0].save()
    nums, worker, _handed = world.open()
    nums.plan_token = lambda: (5, 5)
    nums.recheck()
    assert worker.asked == [] and nums.figures(9) is not None


@pytest.mark.parametrize("when", ["in the open's look", "after it"])
def test_a_generate_landing_on_the_open_beside_a_paused_circle_leaves_no_dash_and_no_old_number(
        world, monkeypatch, when):
    # why: three things meet at an open here, each with its own tests: numbers kept on disk, a Generate that lands (new
    # known words with it), New arrivals paused. The kept ones are the last plan's; nothing may call them today's, put a
    # dash over them, or write them down as the new plan's
    world.open()[0].save()
    held, ids = world.file.read_bytes(), (1, 2, 3, 9)
    world.paused = True
    nums, worker, _handed = world.open(show=False)
    plan = [1]
    nums.plan_token = lambda: plan[0]

    def land():
        world.fits, world.plan, plan[0] = "fits-2", "sig-2", 2
        worker.world.fits, worker.world.plan, worker.world.more = world.fits_of(world.lang), "sig-2", 100
        _touch(world.known)
    if when == "in the open's look":
        fits = figures.fits

        def as_it_stood(language):                              # the key is made, then the plan file moves
            monkeypatch.setattr(figures, "fits", fits)
            said = fits(language)
            land()
            return said
        monkeypatch.setattr(figures, "fits", as_it_stood)
    nums.want(world.arrivals)
    old = nums.estimates()
    assert set(old) == set(ids) and worker.asked == []          # the last open's, there at once
    if when == "after it":
        assert None not in [nums.figures(i) for i in ids]
        land()
    nums.recheck()                                              # (the window's, once the new plan is read)
    assert len(worker.asked) == 4 and nums.estimates() == old   # they stand until the new ones come ...
    assert [nums.figures(i) for i in ids] == [None] * 4         # ... as no answer: not today's, and never the dash
    nums.save()
    assert world.file.read_bytes() == held                      # closed now: nothing is kept as the new plan's
    assert world.open()[0].estimates() == {}                    # ... and the next open shows none of them
    worker.resume()
    today = nums.estimates()
    assert today == {i: n + 100 for i, n in old.items()} and None not in [nums.figures(i) for i in ids]
    nums.save()
    nums, worker, _handed = world.open()
    assert worker.asked == [] and nums.estimates() == today


# answers its nth request once its number is let go (`<gate>.<n>`, or `<gate>.all`)
_TOLD = r"""
import json, os, sys, time
gate, n = sys.argv[1], 0
for line in sys.stdin.buffer:
    r, n = json.loads(line), n + 1
    while not (os.path.exists(f"{gate}.all") or os.path.exists(f"{gate}.{n}")):
        time.sleep(0.02)
    sys.stdout.buffer.write((json.dumps({"id": r["id"], "op": r["op"], "path": r["path"]}) + "\n").encode())
    sys.stdout.buffer.flush()
"""


def _until(seen, timeout=30):
    end = time.monotonic() + timeout
    while not seen() and time.monotonic() < end:
        time.sleep(0.02)
    return seen()


def test_a_long_show_closed_amid_its_count_goes_on_at_the_next_open_beside_numbers_already_there(world, tmp_path):
    # why: a show of 72 is counted for longer than a worker may be silent, and here the window is closed in the middle
    # of it. The next open has a finished number (the book's) and half a show from the disk, and asks the rest all at
    # once. The book keeps its number throughout, the show has none until its last episode is in, and a worker that
    # answers is never ended for the age of what it was asked, which would leave the show a dash for good.
    from app.services import jobs
    from app.services.arrivals import ArrivalsWorker
    from app.services.view_rows import per_episode
    name, n, kept = NAMES[world.lang][0], 72, 40
    rels = [f"{name} long/{name} - {i:02d}.srt" for i in range(1, n + 1)]
    (world.data / rels[0]).parent.mkdir()
    for rel in rels:
        (world.data / rel).write_text(rel, encoding="utf-8")
    show = tuple(range(101, 101 + n))
    world.arrivals = (world.arrivals[1], types.SimpleNamespace(key="p7", item_ids=show, rel_paths=tuple(rels)))
    registry, clients = jobs.JobRegistry(), []

    def opened(gate):
        """The window's numbers over the real client; its process answers when told, with the stand-in's figures."""
        nums, figured, handed = world.open(show=False)
        client = ArrivalsWorker(registry, world.lang, command=[sys.executable, "-c", _TOLD, str(tmp_path / gate)])
        clients.append(client)
        asked = []

        def estimate(path, placed=0, callback=None, piece=(), pressed=False, show=None):
            asked.append(os.path.basename(path))
            return client.estimate(path, placed, lambda said: callback(said) if said.get("error")
                                   else figured.estimate(path, placed, callback, piece), piece, pressed, show)
        nums._client = types.SimpleNamespace(estimate=estimate, drop=client.drop)
        nums.want(world.arrivals)
        return nums, client, asked, handed

    def let(gate, *which):
        for one in which:
            (tmp_path / f"{gate}.{one}").touch()
    try:
        nums, client, asked, _handed = opened("first")
        let("first", *range(1, kept + 2))                       # the book and forty episodes, then the window closes
        assert _until(lambda: nums.answers == kept + 1) and len(asked) == n + 1
        nums.save()
        client.stop()
        assert _until(lambda: not client.running)
        was = nums.estimates()

        nums, client, asked, handed = opened("second")
        assert nums.estimates() == was and len(was) == kept + 1          # there at once, the rest alone is asked
        assert asked == [os.path.basename(r) for r in rels[kept:]]
        assert per_episode(show, was) is None and per_episode((9,), was) == was[9]
        let("second", 1)
        assert _until(lambda: nums.answers == kept + 2)
        assert _until(lambda: len(client._attempt.sent) > 1 and client._attempt.sent_at)      # (the next is in the worker)
        with client._lock:                                      # asked long ago; its last answer a moment ago
            first = client._attempt
            for rid in first.sent_at:
                first.sent_at[rid] -= 1000
        time.sleep(0.7)                                         # (three looks of the watch)
        assert client.running and not first.stuck and not nums._failed
        assert per_episode(show, nums.estimates()) is None
        let("second", "all")
        assert _until(lambda: len(nums.estimates()) == n + 1)
        nums.flush()
        now = nums.estimates()
        assert client._attempt is first and not nums._failed and per_episode(show, now) is not None
        assert all(was.items() <= one.items() for one in handed) and handed[-1] == now     # no number taken back
        nums.save()
    finally:
        for client in clients:
            client.stop()
        registry.quit(timeout=30)
    nums, worker, _handed = world.open()
    assert worker.asked == [] and nums.estimates() == now


def test_the_known_words_moving_amid_a_shows_count_move_the_footers_count_and_every_number(world, tmp_path):
    # why: the count of the known words is kept while its file stands, and a show's episodes go to the worker one at a
    # time, the rest waiting here. A word learned halfway leaves asks of before still waiting: the count must move at
    # once, every file be asked again, the one waited on next, and no late answer may push the new number out.
    from app import anki_sync
    from app.services import jobs
    from app.services.arrivals import ArrivalsWorker
    name, n, learned = NAMES[world.lang][0], 12, {"ja": ("友達", "駅", "勘違い"), "zh": ("夜市", "朋友", "小吃")}[world.lang]
    rels = [f"{name} long/{name} - {i:02d}.srt" for i in range(1, n + 1)]
    (world.data / rels[0]).parent.mkdir()
    for rel in rels:
        (world.data / rel).write_text(rel, encoding="utf-8")
    show = tuple(range(101, 101 + n))
    world.arrivals = (world.arrivals[1], types.SimpleNamespace(key="p7", item_ids=show, rel_paths=tuple(rels)))

    def know(count):
        """The first `count` words known; the figures worked out from now on go by them. -> the footer's count."""
        world.known.write_text(json.dumps({"words": [{"dictForm": w, "knownStatus": "KNOWN", "hasCard": 1}
                                                     for w in learned[:count]]}, ensure_ascii=False), encoding="utf-8")
        world.more = 1000 * anki_sync.count_known(world.lang, str(world.known))
        world.fits = f"known {world.more}"
        return world.more // 1000

    def let(*which):
        for one in which:
            (tmp_path / f"gate.{one}").touch()
    assert [know(1), know(1)] == [1, 1]
    registry, asked, came = jobs.JobRegistry(), [], []
    client = ArrivalsWorker(registry, world.lang, command=[sys.executable, "-c", _TOLD, str(tmp_path / "gate")])
    nums, figured, _handed = world.open(show=False)

    def estimate(path, placed=0, callback=None, piece=(), pressed=False, show=None):
        asked.append((os.path.basename(path), pressed))

        def told(said):
            callback(said) if said.get("error") else figured.estimate(path, placed, callback, piece)
            came.append(path)
        return client.estimate(path, placed, told, piece, pressed, show)
    nums._client = types.SimpleNamespace(estimate=estimate, drop=client.drop)
    try:
        nums.want(world.arrivals)
        let(1, 2, 3)                                            # the book, two episodes; the third is in the worker
        assert _until(lambda: nums.answers == 3 and len(client._attempt.sent) == 4) and len(asked) == n + 1

        assert know(3) == 3                                     # two words learned: counted at once
        figured.world.more, figured.world.fits = world.more, world.fits_of(world.lang)
        assert nums.figures(show[-1]) is None                   # (Ukai's line waits on the last episode)
        assert sorted(name for name, _p in asked[n + 1:]) == sorted(name for name, _p in asked[:n + 1])
        assert [name for name, pressed in asked if pressed] == [os.path.basename(rels[-1])]
        let(4)                                                  # the one that was in the worker: too old to be shown
        assert _until(lambda: len(came) == 4) and show[2] not in nums.estimates()
        let(5)                                                  # the press
        assert _until(lambda: set(nums.estimates()) == {show[-1]})
        today = nums.estimates()
        let(6, 7)                                               # (ASK-ONCE: those that waited as the words moved were
        assert _until(lambda: set(nums.estimates()) == {9, show[0], show[-1]})      # dropped: the next are today's)
        today.update(nums.estimates())
        let("all")
        assert _until(lambda: len(nums.estimates()) == n + 1) and not nums._failed
        assert len(asked) == 2 * (n + 1) and today.items() <= nums.estimates().items()
    finally:
        client.stop()
        registry.quit(timeout=30)
    assert nums.estimates() == world.open()[0].estimates()      # each as an open that knows only today's words has it
