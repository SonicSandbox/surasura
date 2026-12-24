"""ASK-ONCE: a new show found in batches while the window is open — each episode is worked out once, and the show with the
fewest episodes left goes first.

`ArrivalNumbers` over a stand-in worker that answers one file at a time when told, and over the real client with a
stand-in process; the names, and the answers' keys, as the real ones make them.
"""
import collections
import json
import os
import sys
import threading
import time
import types

import pytest

from app import arrival_figures as figures
from app.qt import arrivals

SHOW = {"ja": "葬送のフリーレン", "zh": "漫长的季节"}
SHORT = {"ja": "夜は短し歩けよ乙女", "zh": "三体"}
UNIT = {"ja": "話", "zh": "集"}


class Line:
    """The warm worker and its client: what is asked waits in order, the first of it begun; `answer()` ends that one."""

    def __init__(self, world):
        self.world, self.waits, self.told, self.rid = world, collections.OrderedDict(), collections.Counter(), 0

    def estimate(self, path, placed=0, callback=None, piece=(), pressed=False, show=None):
        self.rid += 1
        self.waits[self.rid] = (path, tuple(piece[:placed]), callback, pressed)
        return self.rid

    def drop(self, rid):
        if rid not in self.waits or rid == next(iter(self.waits)):
            return False                            # (begun, or answered)
        del self.waits[rid]
        return True

    def answer(self, n=1):
        for _ in range(n):
            path, before, callback, _pressed = self.waits.pop(next(iter(self.waits)))
            self.told[os.path.basename(path)] += 1
            key = list(figures.file_keys(self.world.fits, map(figures.stamp, (*before, path))))[-1]
            callback({"plan": self.world.fits, "n_new_top": 100 + len(before), "n_new_after_show": 100 + len(before),
                      "known": 90, "counted": 100, "ks": [9, 5, 1], "key": key})

    def names(self):
        return [os.path.basename(path) for path, *_ in self.waits.values()]


@pytest.fixture(params=["ja", "zh"])
def world(request, tmp_path, monkeypatch):
    lang = request.param
    w = types.SimpleNamespace(lang=lang, fits="run-1", plan=1, data=tmp_path / "data", ids={})
    known = tmp_path / "KnownWord.json"
    known.write_text('{"words": ["猫"]}', encoding="utf-8")
    monkeypatch.setattr(figures, "fits", lambda language: w.fits)

    def name(n, title=SHOW[lang]):
        return f"{title} 第{n:03d}{UNIT[lang]}.srt"

    def shown(*episodes, title=SHOW[lang]):
        """The show's row with these episodes found, in the library's order."""
        rels = [f"HighPriority/{title}/{name(n, title)}" for n in sorted(episodes)]
        for rel in rels:
            path = w.data / rel
            if not path.exists():
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text(f"1\n00:00:01,000 --> 00:00:03,000\n{rel}\n", encoding="utf-8")
        return types.SimpleNamespace(key=title, item_ids=tuple(w.ids.setdefault(rel, len(w.ids) + 1) for rel in rels),
                                     rel_paths=tuple(rels))

    def numbers(client, **kw):
        kw = {"run": lambda fn: fn(), **kw}
        return arrivals.ArrivalNumbers(client, lang, data_path=str(w.data), known_file=str(known),
                                       plan_token=lambda: w.plan, every=0.0, **kw)
    w.name, w.shown, w.numbers = name, shown, numbers
    return w


def test_a_show_found_in_batches_is_worked_out_once_an_episode(world):
    """The look's case, smaller: each batch asked every episode without a figure again (695 answers for 202 files)."""
    line = Line(world)
    nums = world.numbers(line)
    for found in range(3, 13, 3):
        show = world.shown(*range(1, found + 1))
        nums.want((show,))
        assert len(line.waits) == len(set(line.names())), "never twice in the line"
        line.answer()                               # (one is answered between two batches)
    line.answer(len(line.waits))
    assert line.told == {world.name(n): 1 for n in range(1, 13)}
    assert nums.estimates() == {i: 100 + k for k, i in enumerate(show.item_ids)} and not nums._out
    nums.want((world.shown(*range(1, 14)),))        # one more, the rest answered
    assert line.names() == [world.name(13)]


def test_episodes_found_before_the_ones_that_wait_put_those_asks_in_the_right_place(world):
    """Each episode is counted after the ones before it: found first, 5 to 8 stand for something else once 1 to 4 are
    there. What waited is dropped, never worked out for nothing; what the worker had is answered to nobody."""
    line = Line(world)
    nums = world.numbers(line)
    nums.want((world.shown(*range(5, 9)),))
    show = world.shown(*range(1, 9))
    nums.want((show,))
    assert line.names() == [world.name(5)] + [world.name(n) for n in range(1, 9)]
    line.answer()
    assert nums.estimates() == {}, "the fifth counted as the first is no figure of this show"
    line.answer(8)
    assert line.told == {world.name(n): 2 if n == 5 else 1 for n in range(1, 9)}
    assert nums.estimates() == {i: 100 + k for k, i in enumerate(show.item_ids)}


def test_a_plan_that_moves_half_way_asks_each_file_anew_and_once(world):
    line = Line(world)
    nums = world.numbers(line)
    nums.want((world.shown(*range(1, 7)),))
    line.answer(2)
    world.plan, world.fits = 2, "run-2"             # a Generate landed
    show = world.shown(*range(1, 10))
    nums.want((show,))
    nums.recheck()
    assert line.names() == [world.name(3)] + [world.name(n) for n in range(1, 10)]
    line.answer(len(line.waits))
    assert line.told == {world.name(n): 2 if n <= 3 else 1 for n in range(1, 10)}
    assert set(nums.estimates()) == set(show.item_ids) and nums._sig[0] == "run-2"


def test_a_file_saved_again_while_it_waits_is_asked_as_it_is_now(world):
    line = Line(world)
    nums = world.numbers(line)
    nums.want((world.shown(1, 2, 3, 4),))
    path = world.data / world.shown(1, 2, 3, 4).rel_paths[2]
    at = path.stat().st_mtime_ns + 2_000_000_000
    os.utime(path, ns=(at, at))
    nums.want((world.shown(1, 2, 3, 4, 5),))
    assert line.names() == [world.name(n) for n in (1, 2, 3, 4, 5)] and line.rid == 7     # (3 and 4 asked anew)
    line.answer(5)
    assert line.told == {world.name(n): 1 for n in range(1, 6)}


def test_a_press_takes_the_place_of_its_own_ask_that_waits_and_a_batch_after_it_adds_none(world):
    line = Line(world)
    nums = world.numbers(line)
    show = world.shown(1, 2, 3)
    nums.want((show,))
    assert nums.figures(show.item_ids[2]) is None   # 鵜 Ukai's line looks at the third
    assert line.names() == [world.name(n) for n in (1, 2, 3)]
    assert [pressed for *_, pressed in line.waits.values()] == [False, False, True]
    nums.want((world.shown(1, 2, 3, 4),))
    assert line.names() == [world.name(n) for n in (1, 2, 3, 4)]
    line.answer(4)
    assert set(line.told.values()) == {1}


def test_the_answer_of_an_ask_a_press_replaced_is_shown_only_while_it_stands_for_the_same(world):
    """The worker had the first ask when the press came: its answer is as good as the press's, unless the file was
    saved again between the two (and a crash can bring the older answer last)."""
    line = Line(world)
    nums = world.numbers(line)
    show = world.shown(1)
    nums.want((show,))
    assert nums.press(show.item_ids[0]) is True
    line.answer()
    assert nums.estimates() == {show.item_ids[0]: 100}
    line.answer()
    path = world.data / world.shown(2, title="2").rel_paths[0]
    other = world.shown(2, title="2")
    nums.want((other,))
    at = path.stat().st_mtime_ns + 2_000_000_000
    os.utime(path, ns=(at, at))
    assert nums.press(other.item_ids[0]) is True
    line.answer()
    assert other.item_ids[0] not in nums.estimates()
    line.answer()
    assert nums.estimates()[other.item_ids[0]] == 100


def test_an_ask_that_was_stopped_is_made_again_with_the_next_batch(world):
    """Answered with an error it is out no more: never taken as still waiting."""
    line = Line(world)
    nums = world.numbers(line)
    nums.want((world.shown(1, 2),))
    for _path, _before, callback, _pressed in list(line.waits.values()):
        callback({"error": "the arrivals worker was stopped"})
    line.waits.clear()
    nums.want((world.shown(1, 2, 3),))
    assert line.names() == [world.name(n) for n in (1, 2, 3)]


def test_batches_looked_at_side_by_side_ask_each_file_once(world, monkeypatch):
    """Each batch has a thread of its own: two that meet never both ask (they meet where the figures kept are
    matched: the word lists are read there)."""
    line = Line(world)
    threads = []
    monkeypatch.setattr(figures, "fits", lambda _language: time.sleep(0.05) or world.fits)

    def run(fn):
        threads.append(threading.Thread(target=fn))
        threads[-1].start()
    nums = world.numbers(line, run=run)
    nums.want((world.shown(1),))
    threads[0].join(30)
    line.answer()
    for found in range(5, 41, 5):
        nums.want((world.shown(*range(1, found + 1)),))
    for thread in threads:
        thread.join(30)
    assert sorted(line.names()) == [world.name(n) for n in range(2, 41)] and line.rid == 40


# --- the order, over the real client ----------------------------------------------------------------------------------- #
_ONE_BY_ONE = r"""
import json, os, sys, time
gate, n = sys.argv[1], 0
for line in sys.stdin.buffer:   # each answer when its number is let go; a file it can't take ends it
    r, n = json.loads(line), n + 1
    while not os.path.exists(f"{gate}.{n}") and not os.path.exists(gate):
        time.sleep(0.01)
    if any("壊" in p or "坏" in p for p in [r["path"]] + r["placed"]):
        os._exit(3)
    said = {"id": r["id"], "op": r["op"], "n_new_top": 9, "n_new_after_show": 3, "plan": "p"}
    sys.stdout.buffer.write((json.dumps(said) + "\n").encode())
    sys.stdout.buffer.flush()
"""


def _until(predicate, timeout=30):
    end = time.monotonic() + timeout
    while not predicate():
        if time.monotonic() > end:
            return False
        time.sleep(0.01)
    return True


@pytest.fixture
def counted(world, tmp_path):
    """The window's numbers over the real client: `let(n)` lets the worker's nth answer go (none: all of them);
    `order`: the files as their numbers came."""
    from app.services import jobs
    from app.services.arrivals import ArrivalsWorker
    gate, order = str(tmp_path / "go"), []
    registry = jobs.JobRegistry()
    client = ArrivalsWorker(registry, world.lang, command=[sys.executable, "-c", _ONE_BY_ONE, gate])
    nums = world.numbers(client)
    answer = nums._answer

    def told(item_id, *a, **kw):
        order.append(next(os.path.basename(rel) for rel, i in world.ids.items() if i == item_id))
        answer(item_id, *a, **kw)
    nums._answer = told

    def let(n=None):
        open(gate if n is None else f"{gate}.{n}", "w").close()
    yield types.SimpleNamespace(nums=nums, client=client, let=let, order=order)
    client.stop()
    registry.quit(timeout=30)


def test_a_short_show_found_while_a_long_one_is_counted_goes_next(world, counted):
    """It waited for the whole long one, 180 s and 214 s after the start. The long one's episodes, asked in two batches,
    are one show's: its second batch is no short show; it goes on, in its own order, once the shorter ones are done."""
    short, name = SHORT[world.lang], world.name
    first = world.shown(*range(1, 9))
    counted.nums.want((first,))
    assert _until(lambda: counted.client._attempt is not None and counted.client._attempt.automatic)
    grown = world.shown(*range(1, 13))
    counted.nums.want((grown,))
    counted.nums.want((world.shown(1, 2, 3, 4, 5, title=short), grown))
    counted.let()
    assert _until(lambda: len(counted.order) >= 17)
    assert counted.order == ([name(1)] + [name(n, short) for n in range(1, 6)] + [name(n) for n in range(2, 13)])


def test_two_shows_as_long_go_in_the_order_they_were_asked_and_a_press_goes_before_all(world, counted):
    short, name = SHORT[world.lang], world.name
    long, other = world.shown(*range(1, 6)), world.shown(1, 2, 3, title=short)
    counted.nums.want((long,))
    assert _until(lambda: counted.client._attempt is not None and counted.client._attempt.automatic)
    counted.nums.want((other, long))
    assert counted.nums.press(long.item_ids[4]) is True
    assert _until(lambda: len(counted.client._attempt.sent) == 2)               # (sent: three wait of each)
    counted.let()
    assert _until(lambda: len(counted.order) >= 8)
    assert counted.order == [name(1), name(5), name(2), name(3), name(4)] + [name(n, short) for n in (1, 2, 3)]


def test_a_bad_episode_ends_the_count_of_those_found_after_it_too(world, counted):
    """The worker ends on it, and on every later episode (each is counted after it) — those of a later batch too, though
    their piece is a longer one: one end, and the other show keeps its numbers."""
    bad = {"ja": "壊れた字幕", "zh": "坏掉的字幕"}[world.lang]
    counted.nums.want((world.shown(1, 2, 3, title=bad),))
    assert _until(lambda: counted.client._attempt is not None and counted.client._attempt.automatic)
    counted.nums.want((world.shown(*range(1, 7), title=bad), world.shown(*range(1, 9))))
    counted.let()
    assert _until(lambda: len(counted.order) >= 14)
    assert len(counted.nums._failed) == 6 and len(counted.nums.estimates()) == 8
    assert next(counted.client._attempts) == 3, "two workers: one ended by the bad file, one for the rest"


def test_an_ask_dropped_while_it_waits_its_turn_is_never_sent(world, counted, monkeypatch):
    """A computer in use holds the next estimate at the writer, out of the queue: dropped there, it is not sent when its
    turn comes, and the one in its place is."""
    from app.services import gentle
    busy = ["busy"]
    monkeypatch.setattr(gentle, "STEP_LOOK_S", 0.02)
    monkeypatch.setattr(gentle, "hold", lambda _kind: busy[0])
    counted.let()
    counted.nums.want((world.shown(2),))
    assert _until(lambda: counted.client._attempt is not None and not counted.client._outbox)
    counted.nums.want((world.shown(1, 2),))
    busy[0] = None
    assert _until(lambda: len(counted.order) >= 2)
    time.sleep(0.2)
    assert counted.order == [world.name(1), world.name(2)] and len(counted.client._attempt.sent) == 2


def test_a_shows_files_go_in_their_own_order_however_they_were_asked(world, counted):
    """A press a pause turned away is asked again last of its show: it still goes in its place."""
    piece, got = world.shown(1, 2, 3, 4), []
    paths = tuple(str(world.data / rel) for rel in piece.rel_paths)

    def ask(k):
        counted.client.estimate(paths[k], placed=k, piece=paths, show="p1", callback=lambda _a: got.append(k))
    ask(0)
    assert _until(lambda: counted.client._attempt is not None and counted.client._attempt.automatic)
    for k in (3, 1, 2):
        ask(k)
    counted.let()
    assert _until(lambda: len(got) == 4) and got == [0, 1, 2, 3]


def test_a_press_dropped_before_it_was_sent_holds_nothing_open(world, monkeypatch):
    """The gate stays open to a press that waits, and the next estimate steps back for it: never for one that is gone."""
    from app.services import gentle, jobs
    from app.services.arrivals import ArrivalsWorker
    said = []
    monkeypatch.setattr(gentle, "press", lambda kind, on, **_kw: said.append(on))
    registry = jobs.JobRegistry()
    client = ArrivalsWorker(registry, world.lang, command=[sys.executable, "-c", "import sys; sys.stdin.read()"])
    monkeypatch.setattr(client, "_ensure", lambda: None)            # (its worker not started yet)
    rid = client.estimate(world.name(1), pressed=True, callback=said.append)
    assert client.drop(rid) is True and client.drop(rid) is False
    assert not client._pressed and not client._pending and said == [True, False]
    assert client._take(0) is None
    client.stop()
