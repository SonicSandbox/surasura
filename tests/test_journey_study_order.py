"""JOURNEY-STUDY-ORDER: the journey opens on Settings' study order (`study_order`: *As I'll meet it* · *By leverage*), as
its Settings row promises, and *By leverage* is the order Junban gives Anki — one list across the journey (the priority
list's rows: `reposition.journey_sort("priority")`), never a re-sort inside each episode.

The render carries the study order in the head (`journey_render.page_settings`) and the door's state answer carries a
later change (`journey_settings.door_state`), as COMPREHENSION-1's known_score does. The page's own ⇅ choice stays a view
the browser remembers while the study order it was saved under is the one in Settings; a change there opens on the new
one. Real words and lines (`tests/Test Resources`, through the page fixture), Japanese and Chinese.
"""
import csv
import json
import os
import sys
import types

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import journey_page_fixture as fx  # noqa: E402
from journey_page_edge import Edge, find_edge  # noqa: E402

from app import journey_render  # noqa: E402

needs_edge = pytest.mark.skipif(not find_edge(), reason="Edge isn't installed")
RES = os.path.join(HERE, "Test Resources")


# --- the head and the door: the setting reaches the page ------------------------------------------------------------ #
@pytest.mark.parametrize("settings,want", [
    ({}, "content"),                                          # the default: as you'll meet them
    ({"study_order": "priority"}, "priority"),
    ({"study_order": " Priority "}, "priority"),              # a hand edit, read as settings_manager reads it
    ({"junban_order": "priority"}, "priority"),               # 順's old key, before Kantan-MO moved it
    ({"study_order": "random"}, "content"),                   # a typo opens on the default, never on nothing
])
def test_the_head_carries_the_study_order_settings_manager_reads(settings, want):
    assert journey_render.page_settings(settings)["study_order"] == want


def test_the_doors_state_answer_carries_a_later_study_order():
    # a change in Settings after the render reaches an open page through the door (the page then follows it)
    from app.services import journey_settings
    app = types.SimpleNamespace(services=types.SimpleNamespace(settings=types.SimpleNamespace(
        get=lambda: {"study_order": "priority", "target_language": "zh"})))
    assert journey_settings.door_state("zh", None, app)["study_order"] == "priority"


def _ja_rows():
    """The analyzer's real Japanese output rows (Word, Reading, Score, occurrences), with a Source File each."""
    with open(os.path.join(RES, "ja", "expected_output.csv"), encoding="utf-8-sig", newline="") as f:
        rows = [r for r in csv.DictReader(f) if r.get("Word")]
    return rows


def test_by_leverage_in_the_head_is_junbans_own_order_across_the_whole_journey():
    # Junban, under By leverage, orders every card by journey_sort("priority", …) over the priority list's rows; the
    # head's orders.freq keeps that list's rows in order (a guard: the page's walk below reads it as Junban's order),
    # and that order crosses episodes, so a re-sort inside each one could never be it
    from modules.junban.reposition import journey_sort
    rows = _ja_rows()[:60]
    progressive = []
    for k, r in enumerate(rows):                              # three episodes, the words met in the list's order
        progressive.append(dict(r, **{"Source File": f"ep{k // 20 + 1:02}.srt"}))
    score = lambda r: float(r.get("Score") or 0)              # noqa: E731
    total = lambda r: int(float(r.get("Occurrences (Global)") or r.get("Occurrences") or 0))   # noqa: E731
    keyed = sorted(range(len(progressive)), key=lambda k: journey_sort(
        "priority", (0, score(progressive[k]), total(progressive[k])), None))
    priority = [progressive[k] for k in keyed]
    stats = [{"File": f"ep{n:02}.srt"} for n in (1, 2, 3)]
    out = journey_render.build("ja", progressive, stats, priority=priority, pitch=journey_render.Pitch("ja", kanjium={}))
    freq = out.head["orders"]["freq"]
    shown = {}                                               # word id -> (Word, Reading), from the chunks
    for chunk in out.chunks:
        data = json.loads(__import__("gzip").decompress(chunk).decode("utf-8")) if isinstance(chunk, bytes) else chunk
        for k, w in enumerate(data["w"]):
            shown[data["w0"] + k] = w[0]
    want = [r["Word"] for r in priority if r["Word"] in shown.values()]
    got = [shown[i] for i in freq]
    assert got[:len(want)] == want[:len(got)] and len(got) >= 20, (got[:8], want[:8])
    # and it crosses episodes: the walk is one list, not each episode's own
    eps_of = [next(e for e, ep in enumerate(out.head["eps"]) if ep[8] <= i < ep[8] + ep[7]) for i in freq]
    assert any(a > b for a, b in zip(eps_of, eps_of[1:])), eps_of


# --- the page ------------------------------------------------------------------------------------------------------- #
def _page(folder, name, lang, n, **kw):
    path = os.path.join(str(folder), name)
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        f.write(fx.assemble(fx.build(lang, n, **kw)))
    return path


def _url(path):
    return "file:///" + path.replace("\\", "/")


def _leverage_walk(head):
    """The words By leverage walks, in order: the priority list's rows, then any word not on it as met — each one not in
    a watched episode."""
    n = head["counts"]["words"]
    ep_of = {}
    for i, e in enumerate(head["eps"]):
        for k in range(e[7]):
            ep_of[e[8] + k] = i
    order = list(dict.fromkeys(i for i in head["orders"]["freq"] if 0 <= i < n))
    listed = set(order)
    order += [i for i in range(n) if i not in listed]
    return [i for i in order if i in ep_of and not (head["eps"][ep_of[i]][10] & 1)], ep_of


def _where(e):
    return e.evaluate("JSON.stringify([window.__J.S.order, window.__J.S.ep, window.__J.S.wi, window.__J.curWordId()])")


@needs_edge
@pytest.mark.parametrize("lang", ["ja", "zh"])
@pytest.mark.parametrize("order", ["content", "priority"])
def test_the_page_opens_on_the_study_order_and_the_arrows_stay_in_the_episode_the_walk_its_own_press(tmp_path, lang,
                                                                                                      order):
    # OPEN 67 b (2026-12-19): ↑ / ↓ follow the words as on screen and stay inside the episode — By leverage sorts the
    # episode's words in Junban's order; the walk along Junban's one list across the journey is its own press, which
    # names the episode it goes to (it used to be ↓ itself, so each ↓ could land in another show)
    parts = fx.build(lang, 40, study_order=order)
    path = os.path.join(str(tmp_path), f"j-{lang}-{order}.html")
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        f.write(fx.assemble(parts))
    walk, ep_of = _leverage_walk(parts["head"])
    label = "(document.querySelector('[data-act=walk]') || {}).textContent || ''"
    with Edge() as e:
        assert e.open(_url(path), seconds=30), e.errors()
        first = json.loads(_where(e))
        words = json.loads(e.evaluate("JSON.stringify(window.__J.seq(window.__J.S.ep))"))
        seen = [first]
        for _ in range(min(8, len(words) - 1)):              # ↓ (the arrow's own press) up to the episode's last word
            e.evaluate("window.__J.step(1)")
            seen.append(json.loads(_where(e)))
        e.evaluate("window.__J.go(%d, 0)" % first[1])
        to, said = e.evaluate("window.__J.walkNext()"), e.evaluate(label)
        e.evaluate("window.__J.walk()")
        e.evaluate("new Promise((r) => setTimeout(r, 300))")
        walked = json.loads(_where(e))
        last = walk[-1]                                      # the list's last word: nowhere further to walk
        e.evaluate("window.__J.go(%d, window.__J.seq(%d).indexOf(%d))" % (ep_of[last], ep_of[last], last))
        end = (e.evaluate("window.__J.walkNext()"), e.evaluate(label))
        errs = e.errors()
    assert not errs, errs
    assert all(w[1] == first[1] for w in seen), [w[1] for w in seen]
    assert [w[3] for w in seen] == words[:len(seen)], (seen, words)
    if order == "priority":
        assert first[0] == "freq" and first[3] == walk[0], (first, walk[:2])
        assert words == sorted(words, key=walk.index), "the episode's words in Junban's order"
        nxt = next(i for i in walk[1:] if ep_of[i] != first[1])     # the walk's next word in another episode
        assert to == ep_of[nxt] and said.startswith("→ next: ") and parts["head"]["eps"][to][2] in said, (to, said)
        assert walked[1] == ep_of[nxt] and walked[3] == nxt, (walked, nxt)
        assert end == (-1, ""), end
    else:
        assert first[0] == "meet"
        e0 = parts["head"]["eps"][first[1]]                  # the first unwatched episode's words, as met
        assert words[:9] == list(range(e0[8], e0[8] + e0[7]))[:9], words
        assert (to, said) == (-1, "") and walked[1] == first[1], "no walk while the words go as met"


@needs_edge
@pytest.mark.parametrize("lang", ["ja", "zh"])
def test_a_saved_view_stays_until_the_study_order_changes_in_settings(tmp_path, lang):
    a = _page(tmp_path, "a.html", lang, 30, study_order="content", stamp="1763700000001")
    b = _page(tmp_path, "b.html", lang, 30, study_order="priority", stamp="1763700000002")
    c = _page(tmp_path, "c.html", lang, 30, study_order="content", stamp="1763700000003")
    with Edge() as e:
        e.open(_url(a), seconds=30)
        e.evaluate("localStorage.clear()")
        assert e.open(_url(a), seconds=30)
        # the learner walks into the journey and picks By leverage in the page: a view of its own
        e.evaluate("window.__J.go(3, 1)")
        e.evaluate("window.__J.setOrder('freq')")
        e.evaluate("new Promise((r) => setTimeout(r, 500))")    # the view is saved after 300 ms
        before = json.loads(_where(e))
        assert e.open(_url(a), seconds=30)
        again = json.loads(_where(e))                        # the same render, the same setting: the view as left
        # Settings' study order becomes By leverage (a new render): it opens on it, at its start
        assert e.open(_url(b), seconds=30)
        on_b = json.loads(_where(e))
        # in the page the learner goes back to As you'll meet them: that stays while Settings says By leverage
        e.evaluate("window.__J.setOrder('meet')")
        e.evaluate("new Promise((r) => setTimeout(r, 500))")
        assert e.open(_url(b), seconds=30)
        kept = json.loads(_where(e))
        # Settings goes back to As I'll meet it: it opens on that
        assert e.open(_url(c), seconds=30)
        on_c = json.loads(_where(e))
        errs = e.errors()
    assert not errs, errs
    assert before[0] == "freq" and again[0] == "freq" and again[1] == before[1], (before, again)
    walk, _ep_of = _leverage_walk(fx.build(lang, 30, study_order="priority")["head"])
    assert on_b[0] == "freq" and on_b[3] == walk[0], (on_b, walk[:2])
    assert kept[0] == "meet", kept
    assert on_c[0] == "meet" and on_c[2] == 0, on_c


@needs_edge
def test_a_change_in_settings_while_the_page_is_open_follows_through_the_door(tmp_path):
    path = _page(tmp_path, "d.html", "ja", 30, study_order="content")
    with Edge() as e:
        e.open(_url(path), seconds=30)
        e.evaluate("localStorage.clear()")
        assert e.open(_url(path), seconds=30)
        e.evaluate("window.__J_FAKE_DOOR = async (route) => route === 'state' ? "
                   "{ ok: true, at: Date.now(), settings: { study_order: 'priority' } } : { ok: false, kind: 'not_yet' }")
        e.evaluate("window.__J.readState()")
        after = json.loads(_where(e))
        e.evaluate("window.__J.setOrder('meet')")              # the learner's own choice after it
        e.evaluate("window.__J.readState()")                   # the same answer again: the choice stays
        kept = json.loads(_where(e))
        e.evaluate("new Promise((r) => setTimeout(r, 500))")
        # this render's view, saved under the door's newer study order: a reopen keeps both
        assert e.open(_url(path), seconds=30)
        e.evaluate("window.__J_FAKE_DOOR = undefined")
        reopened = json.loads(_where(e))
        errs = e.errors()
    assert not errs, errs
    walk, _ep_of = _leverage_walk(fx.build("ja", 30, study_order="content")["head"])
    assert after[0] == "freq" and after[3] == walk[0], (after, walk[:2])    # at the list's start, as an open on it
    assert kept[0] == "meet" and reopened[0] == "meet", (kept, reopened)


@needs_edge
def test_a_view_saved_before_this_change_opens_by_leverage_when_settings_say_so(tmp_path):
    # a view from an older page holds no study order: that page always opened on As you'll meet them, so a learner
    # whose Settings say By leverage now opens on it, at its start
    path = _page(tmp_path, "old.html", "ja", 30, study_order="priority")
    old = json.dumps({"id": None, "name": None, "wi": 3, "list": False, "focus": False, "filter": 0, "order": "meet",
                      "open": {}})
    with Edge() as e:
        e.open(_url(path), seconds=30)
        e.evaluate("localStorage.setItem('surasura_journey_view_lib-fixture_ja', %s)" % json.dumps(old))
        assert e.open(_url(path), seconds=30)
        where = json.loads(_where(e))
        errs = e.errors()
    assert not errs, errs
    walk, _ep_of = _leverage_walk(fx.build("ja", 30, study_order="priority")["head"])
    assert where[0] == "freq" and where[3] == walk[0], (where, walk[:2])


@needs_edge
@pytest.mark.parametrize("lang", ["ja", "zh"])
def test_an_empty_journey_by_leverage_opens_on_its_empty_state(tmp_path, lang):
    path = _page(tmp_path, f"empty-{lang}.html", lang, 0, study_order="priority")
    with Edge() as e:
        assert e.open(_url(path), until="window.__J && window.__J.TIMES.firstWord", seconds=30), e.errors()
        e.evaluate("window.__J.step(1)")
        e.evaluate("window.__J.step(-1)")
        order = e.evaluate("window.__J.S.order")
        stage = e.evaluate("document.getElementById('stage').textContent")
        errs = e.errors()
    assert not errs, errs
    assert order == "freq" and "Generate" in stage, (order, stage)


_KEYS = {"ArrowDown": ("ArrowDown", 40, ""), "ArrowUp": ("ArrowUp", 38, ""), "q": ("KeyQ", 81, "q"), "w": ("KeyW", 87, "w")}


def _press(e, key):
    # a real key through DevTools, as the learner presses it: the page's keydown handler, never step() or doAction()
    code, vk, text = _KEYS[key]
    e.call("Input.dispatchKeyEvent", type="keyDown", key=key, code=code, text=text, windowsVirtualKeyCode=vk,
           nativeVirtualKeyCode=vk)
    e.call("Input.dispatchKeyEvent", type="keyUp", key=key, code=code, windowsVirtualKeyCode=vk, nativeVirtualKeyCode=vk)
    e.evaluate("new Promise((r) => setTimeout(r, 300))")     # a walk across the journey loads its episode first


@needs_edge
@pytest.mark.parametrize("lang", ["ja", "zh"])
@pytest.mark.parametrize("order", ["content", "priority"])
def test_the_arrow_keys_and_known_ignore_keys_go_to_the_next_word_in_the_same_episode_never_another_show(tmp_path,
                                                                                                         lang, order):
    # RR-WC9B7Q (a tester on 3.0.28, By leverage): ↑ / ↓ changed the show, and Known (Q) / Ignore (W) too, where each
    # should go to the next word in the list on screen. OPEN 67 b: inside the episode; the walk across is its own press.
    # Q / W step on after the mark (markWord → step), so they keep the arrows' rule. The real keys, not step().
    path = _page(tmp_path, f"k-{lang}-{order}.html", lang, 40, words_per_ep=8, study_order=order)
    with Edge() as e:
        assert e.open(_url(path), seconds=30), e.errors()
        e.evaluate("localStorage.clear(), true")
        assert e.open(_url(path), seconds=30), e.errors()
        first = json.loads(_where(e))
        words = json.loads(e.evaluate("JSON.stringify(window.__J.seq(window.__J.S.ep))"))
        assert len(words) >= 6, words                          # room for every press below inside the episode
        seen, marked = [first], []
        for key in ("ArrowDown", "ArrowDown", "ArrowUp", "q", "w", "ArrowDown"):
            on = json.loads(_where(e))[3]
            _press(e, key)
            seen.append(json.loads(_where(e)))
            if key in ("q", "w"):
                marked.append((on, json.loads(e.evaluate("JSON.stringify(window.__J.wordNow(%d))" % on))[0]))
        marks = json.loads(e.evaluate("JSON.stringify([...window.__J.MARK])"))
        errs = e.errors()
    assert not errs, errs
    assert first[0] == ("freq" if order == "priority" else "meet"), first     # By leverage: the order the tester had
    assert [w[1] for w in seen] == [first[1]] * len(seen), ("a key changed the episode", seen)
    assert [w[2] for w in seen] == [0, 1, 2, 1, 2, 3, 4], seen  # ↓ ↓ ↑, then Q and W each one word on, then ↓
    assert [w[3] for w in seen] == [words[k] for k in (0, 1, 2, 1, 2, 3, 4)], (seen, words)
    assert [m[0] for m in marked] == [words[1], words[2]], "Q / W mark the word on screen, then step on"
    assert dict(marks) == {marked[0][1]: "known", marked[1][1]: "ignore"}, marks
