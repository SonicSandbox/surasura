"""A press kept on the journey page while Surasura is closed or busy reaches Surasura (QUEUE-LANDS).

The page here is drawn by the app's own Generate and the door is the app's own (`door.start` with the registry's
routes): the page's queue once went nowhere, because the page and Surasura each had another name for the one library, and
every test of the queue used a made-up page that gave both sides the same one.

What a wrong answer would cost a learner: a ✓ or ⊘ that waits in the browser for ever while the page says it will go; a
press from weeks ago undoing what they have done in Surasura since; a card asked for long ago made all of a sudden.
"""
import json
import os
import sqlite3
import subprocess
import sys
import threading
import time

import pytest

from app import door, locks, path_utils
from app import library_store as ls
from app.connect import ledger
from app.services import flags, journey_door, word_lists, word_marks
from tests.journey_page_edge import Edge, find_edge
from tests.test_journey_cutover import ARGS, REPO, _as_the_child, _generate, _head, _page
from tests.test_journey_door import FakeServices
from tests.test_journey_stones import _library
from tests.test_library_store_support import LANGUAGES, roots
from tests.plan_file_cases import child_env

OLD = {"ja": "ハルヒ", "zh": "鲁迅"}                       # names, ignored on the page before v3
needs_edge = pytest.mark.skipif(not find_edge(), reason="Edge isn't installed")


@pytest.fixture(autouse=True)
def _fresh(tmp_path, monkeypatch):
    monkeypatch.setenv("ANKI_MINER_HOME", str(tmp_path / "anki_miner"))       # never the learner's own
    word_lists._BACKED_UP.clear(), word_marks._UNDO.clear(), word_marks._CHANGED.clear()
    yield
    door.stop()
    word_lists._BACKED_UP.clear(), word_marks._UNDO.clear(), word_marks._CHANGED.clear()


class Journey:
    """The page the app drew, in one browser, and Surasura's door: opened, closed and opened again."""

    def __init__(self, edge, language):
        self.edge, self.language = edge, language
        self.results = os.path.join(os.environ["SURASURA_TEST_ROOT"], "results")
        self.door = None
        self.calls = []                                                      # every write the door heard: (route, body)

    def _heard(self, name, fn):
        def call(body):
            if name not in ("hello", "state", "lines/held", "episode/cards"):
                self.calls.append((name, body))
            return fn(body)
        return call

    def sent(self, route):
        return [body for name, body in self.calls if name == route]

    def surasura(self, on):
        if on:
            word_marks._CHANGED.clear()                                      # (another process: nothing remembered)
            services = FakeServices()
            app = journey_door.App(services=services, language=lambda: self.language, closing=services.closing.is_set)
            routes = {name: self._heard(name, fn) for name, fn in journey_door.routes(app).items()}
            self.door = door.start(routes, self.results)
        else:
            door.stop()
            self.door = None

    def open(self, heard="window.__J.D.heard"):
        """The page as *Journey ↗* opens it: a new page, handed the door that is open now."""
        self.edge.call("Page.navigate", url="about:blank")
        url = "file:///" + os.path.join(self.results, "reading_list_static.html").replace("\\", "/")
        if self.door is not None:
            url += f"#door={self.door.port}.{self.door.token}"
        assert self.edge.open(url)
        assert self.edge.open_wait(heard)

    def js(self, expr):
        return self.edge.evaluate(expr)

    def queue(self):
        return json.loads(self.js("JSON.stringify(window.__J.QUEUE().map((q) => q.route))"))

    def kept(self):
        """What the browser holds of this language's queue, each press under its own name -> [press], the oldest first."""
        return sorted((json.loads(v) for v in json.loads(self.js(
            "JSON.stringify(Object.keys(localStorage).filter((k) => /^surasura_door_queue_\\w+_%s /.test(k)).map((k) => localStorage.getItem(k)))"
            % self.language))), key=lambda q: q["body"].get("at") or 0)

    def press(self, k, act, tab=None):
        """`act` pressed on the first episode's word `k`, by its own button (in `tab`, another one) -> the word."""
        js = (tab or self.edge).evaluate
        word = js(f"window.__J.go(window.__J.S.ep, {k}), window.__J.wordNow(window.__J.curWordId())[0]")
        js(f"document.querySelector('#stage [data-act=\"{act}\"]').click(), true")
        return word

    def by_hand(self):
        """The page's address with no door: opened by hand, not from Surasura."""
        return "file:///" + os.path.join(self.results, "reading_list_static.html").replace("\\", "/")


def _drawn(language, monkeypatch):
    """A library of the samples and its journey, drawn by a Generate -> its items' ids."""
    store, ids, _names = _library(language)
    store.close()
    root = os.environ["SURASURA_TEST_ROOT"]
    _generate(root, language)
    _as_the_child(monkeypatch, root)
    return ids


def _left_by_the_page_before(j, entries):
    """The queue as the page before the mend left it in the browser (3.0.28 … 3.0.28.26: no library named)."""
    j.js("localStorage.setItem('surasura_door_queue_1_%s', %s), true" % (j.language, json.dumps(json.dumps(
        [dict(e, id=n + 1, sent=False) for n, e in enumerate(entries)], ensure_ascii=False))))


def _mark(word, mark, at, was=""):
    return {"route": "words/mark", "tag": "m:" + word, "body": {"marks": [{"word": word, "mark": mark, "was": was}], "at": at}}


def _until(check, seconds=8):
    end = time.time() + seconds
    while time.time() < end:
        if check():
            return True
        time.sleep(0.05)
    return False


@needs_edge
@pytest.mark.parametrize("language", LANGUAGES)
def test_what_was_pressed_with_surasura_closed_is_in_surasura_after_the_next_open(language, monkeypatch):
    _drawn(language, monkeypatch)
    with Edge(learners=True) as e:
        j = Journey(e, language)
        j.surasura(on=True)
        j.open()
        assert j.js("window.__J.D.state") == "on"
        j.surasura(on=False)
        j.js(f"localStorage.setItem('surasura_ignored_words_{language}', {json.dumps(json.dumps([OLD[language]]))}), true")
        known, ignored = j.press(0, "known"), j.press(1, "ignore")
        assert known != ignored and _until(lambda: j.queue().count("words/mark") == 2)
        episode = j.js("window.__J.page.ep(window.__J.S.ep).id")
        j.js("window.__J.flagLine(window.__J.curWordId(), 0, ['other'], '', true), true")
        j.js("window.__J.prestudied(window.__J.S.ep, 'press'), true")
        assert _until(lambda: {"words/mark", "line/flag", "episode/prestudied", "episode/seen"} <= set(j.queue()))
        assert word_marks.marks(language) == {}, "nothing yet: Surasura is closed"
        j.surasura(on=True)
        j.open()
        assert _until(lambda: not j.queue()), f"still waiting: {j.queue()}"
        marks = word_marks.marks(language)
        assert (marks.get(known), marks.get(ignored)) == ("known", "ignore")
        assert len(flags.read(language)) == 1
        with ls.open_store(language, *roots(language)) as store:
            assert episode in store.prestudied_marks()
            assert store.conn.execute("SELECT COUNT(*) FROM prestudied_words WHERE item_id = ?", (episode,)).fetchone()[0]
        assert not j.js("Object.keys(localStorage).some((k) => k.startsWith('surasura_door_queue'))")
        # the page before v3 kept its ignored words in the browser alone: they come over at the same opening
        assert _until(lambda: word_marks.marks(language).get(OLD[language]) == "ignore")
        # Surasura busy with the known words (a sync): the press waits, and goes by itself once it is free
        held, refused = word_marks.anki_sync.hold_known_words(language, "a sync")
        assert refused is None
        busy = j.press(2, "known")
        try:
            assert _until(lambda: j.queue() == ["words/mark"], 30)
        finally:
            held.release()
        assert _until(lambda: word_marks.marks(language).get(busy) == "known" and not j.queue(), 30)
        assert e.errors() == []


@needs_edge
@pytest.mark.parametrize("language", LANGUAGES)
def test_a_queue_left_by_the_page_before_goes_and_a_weeks_old_press_undoes_nothing_newer(language, monkeypatch):
    ids = _drawn(language, monkeypatch)
    # Surasura drew it from this very store, so what the page keeps is still found under the name it always had
    assert _head(_page(os.environ["SURASURA_TEST_ROOT"]))["library"] == "1"
    weeks = int(time.time() * 1000) - 21 * 24 * 60 * 60 * 1000
    with Edge(learners=True) as e:
        j = Journey(e, language)
        j.open()                                                             # by hand, Surasura closed
        words = json.loads(j.js("JSON.stringify([0, 1, 2, 3, 4].map((k) => window.__J.wordNow(window.__J.seq(window.__J.S.ep)[k])[0]))"))
        kept, ignored_since, known_since, asked, learning_since = words
        line = {"word": asked, "line_id": f"{ids['A1']}:1000", "item": ids["A1"], "line": "x", "at": weeks}
        _left_by_the_page_before(j, [
            _mark(kept, "known", weeks), _mark(ignored_since, "known", weeks), _mark(known_since, "ignore", weeks),
            _mark(learning_since, "known", weeks),
            {"route": "episode/prestudied", "tag": f"p:{ids['A1']}", "body": {"id": ids["A1"], "on": True, "why": "press", "at": weeks}},
            {"route": "episode/prestudied", "tag": f"p:{ids['A2']}", "body": {"id": ids["A2"], "on": True, "why": "press", "at": weeks}},
            {"route": "episode/seen", "tag": f"n:{ids['A1']}\u0001x", "body": {"id": ids["A1"], "keys": [[kept, ""]]}},
            {"route": "settings/set", "tag": "s:journey_word_size", "body": {"key": "journey_word_size", "value": "l", "at": weeks}},
            {"route": "card/make", "tag": "a:" + asked, "body": line},
            {"route": "words/mark", "lib": "another library", "tag": "m:他", "body": {"marks": [{"word": "他", "mark": "known", "was": ""}], "at": weeks}},
            {"route": "episode/prestudied", "lib": "another library", "tag": f"p:{ids['A3']}", "body": {"id": ids["A3"], "on": True, "why": "press", "at": weeks}},
        ])
        # done in Surasura since: a word ignored, one learned in Anki, one turned Still learning, an episode un-marked
        path = os.path.join(path_utils.get_user_files_path(language), "KnownWord.json")
        os.makedirs(os.path.dirname(path), exist_ok=True)
        entry = dict(word_marks.anki_sync._entry(known_since, 7, language, word_marks.anki_sync._now_iso()))
        also = dict(word_marks.anki_sync._entry(learning_since, 8, language, "2026-01-01T10:00:00"))
        with open(path, "w", encoding="utf-8") as f:
            json.dump({"words": [entry, also]}, f, ensure_ascii=False)
        assert word_marks.apply(language, [(ignored_since, "ignore"), (learning_since, "learning")]).error is None
        with ls.open_store(language, *roots(language)) as store:
            store.set_prestudied([ids["A2"]], True, "press")
            store.set_prestudied([ids["A2"]], False, "press")
        j.surasura(on=True)
        j.open()
        assert _until(lambda: not j.queue()), j.queue()
        marks = word_marks.marks(language)
        assert marks.get(kept) == "known", "weeks in the browser, and not lost"
        assert marks.get("他") == "known", "their own word: right whichever library's page it was pressed on"
        assert marks.get(ignored_since) == "ignore" and known_since not in marks
        assert learning_since in word_marks.learning(language)
        with ls.open_store(language, *roots(language)) as store:
            assert set(store.prestudied_marks()) == {ids["A1"]}
        assert len(j.sent("episode/seen")) == 1 and j.calls[-1][0] == "episode/seen", "a mark never waits behind them"
        assert not j.sent("card/make") and not j.sent("settings/set"), "asked for long ago: never all of a sudden"
        assert "⇄ 1 · ⚙ 1" in j.js("document.getElementById('toast').textContent")
        assert j.js("window.__J.SET.word_size") == "m" and not j.js("window.__J.ASKS.size"), "the page shows what is so"
        assert [(q["lib"], q["route"]) for q in j.kept()] == [("another library", "episode/prestudied")], "names another library's episode: neither sent nor thrown away"
        assert e.errors() == []


@needs_edge
@pytest.mark.parametrize("language", LANGUAGES)
def test_the_pages_queue_keeps_every_press_and_a_page_of_another_library_sends_none(language, monkeypatch):
    _drawn(language, monkeypatch)
    with Edge(learners=True) as e:
        j = Journey(e, language)
        j.surasura(on=True)
        j.open()
        j.surasura(on=False)
        # ✓, then ⊘ on the same word, both while closed: the files written since must not make the second look stale
        word = j.press(0, "known")
        assert _until(lambda: j.queue() == ["words/mark"])
        assert j.press(0, "ignore") == word
        assert _until(lambda: j.js("window.__J.MARK.get(window.__J.wordNow(window.__J.seq(window.__J.S.ep)[0])[0])") == "ignore")
        assert [q["body"]["marks"] for q in j.kept()] == [[{"word": word, "mark": "ignore", "was": ""}]]
        time.sleep(0.05)
        assert word_marks.apply(language, [("無関係", "known"), ("无关", "ignore")]).error is None
        # another tab, opened from Surasura, sent it: this one never keeps it again
        sent = j.js("JSON.stringify(Object.entries(localStorage).filter(([k]) => k.startsWith('surasura_door_queue')))")
        take = "Object.keys(localStorage).filter((k) => k.startsWith('surasura_door_queue')).forEach((k) => localStorage.removeItem(k))"
        second = e.tab(j.by_hand(), until="document.readyState === 'complete'")
        second.evaluate(take + ", true")
        assert _until(lambda: not j.queue()), "the browser said so"
        assert j.js(f"window.__J.MWAIT.has({json.dumps(word)})") is False
        other = j.press(2, "known")
        assert _until(lambda: [q["tag"] for q in j.kept()] == ["m:" + other])
        # everything the browser kept cleared: what waits here is written again
        second.evaluate("localStorage.clear(), true")
        assert _until(lambda: [q["tag"] for q in j.kept()] == ["m:" + other])
        second.leave()
        # the browser's room full: the words gone through give way, never a mark
        j.js("window.__J.prestudied(window.__J.S.ep, 'press'), true")
        assert _until(lambda: "episode/seen" in [q["route"] for q in j.kept()])
        j.js("(() => { let n = 1 << 22; localStorage.room = ''; while (n) { try { localStorage.room += 'x'.repeat(n); } catch (e) { n >>= 1; } } return true; })()")
        third = j.press(3, "known")
        assert _until(lambda: [q["tag"] for q in j.kept() if q["route"] == "words/mark"] == ["m:" + other, "m:" + third])
        assert "episode/seen" not in [q["route"] for q in j.kept()] and "episode/seen" in j.queue(), "still here, to be sent"
        j.js(f"(localStorage.removeItem('room'), JSON.parse({json.dumps(sent)}).forEach(([k, v]) => localStorage.setItem(k, v))), true")

        # Surasura opened on another library (*Start over*), this page still the one before's
        db = ls.library_db_path(language, roots(language)[0])
        conn = sqlite3.connect(db)
        was = conn.execute("SELECT value FROM meta WHERE key = 'store_id'").fetchone()[0]
        conn.execute("UPDATE meta SET value = 'another' WHERE key = 'store_id'"), conn.commit()
        j.surasura(on=True)
        j.open()
        assert "library changed" in j.js("document.getElementById('door').dataset.tip")
        fourth = j.press(4, "known")                                         # their own words: right in any library
        assert _until(lambda: word_marks.marks(language).get(fourth) == "known")
        j.js("window.__J.flagLine(window.__J.curWordId(), 0, ['other'], '', true), true")
        assert _until(lambda: "line/flag" in j.queue())
        time.sleep(0.3)
        assert {name for name, _body in j.calls} == {"words/mark"}, "nothing that names an item or a line, pressed now or waiting"
        assert _until(lambda: {"line/flag", "episode/prestudied"} <= set(j.queue()) and "words/mark" not in j.queue())
        assert j.js("window.__J.D.state") == "on"
        assert "waiting for Surasura" not in j.js("document.getElementById('stage').innerHTML")
        conn.execute("UPDATE meta SET value = ? WHERE key = 'store_id'", (was,)), conn.commit(), conn.close()
        j.open()
        assert _until(lambda: not j.queue()), j.queue()
        marks = word_marks.marks(language)
        assert (marks[word], marks[other], marks[third], marks[fourth]) == ("ignore", "known", "known", "known")
        assert e.errors() == []


@needs_edge
@pytest.mark.parametrize("way", ["a started-over backup", "a sorted-again backup"])
@pytest.mark.parametrize("language", LANGUAGES)
def test_a_library_put_back_takes_presses_on_the_page_made_before_any_generate(language, way, monkeypatch):
    # both ways give the library a new name while the page on disk still has the old one
    from app import analyzer
    _drawn(language, monkeypatch)
    args = ["analyzer.py", f"--language={language}", "--static", "--no-open", "--min-freq", "1"]
    data, user_files = roots(language)
    before = ls.library_name(language, data)
    if way == "a started-over backup":
        assert ls.renew_after_put_back(language, data, user_files)
    else:
        with ls.open_store(language, data, user_files) as store:
            made = ls.start_fresh(store)
        with ls.open_store(language, data, user_files) as store:
            ls.put_back_library(store, made["backup"])
    assert ls.library_name(language, data) not in (None, before)
    print("STATE", language, way, "| list current", analyzer.journey_is_current(args, language), "| page current",
          analyzer.report_is_current(args, language))
    assert analyzer.report_is_current(args, language) is False, "the page is drawn again at the next look"
    with Edge(learners=True) as e:
        j = Journey(e, language)
        j.surasura(on=True)
        j.open()
        known, ignored = j.press(0, "known"), j.press(1, "ignore")
        assert _until(lambda: {known, ignored} <= set(word_marks.marks(language))), j.queue()
        assert _until(lambda: j.js("window.__J.MWAIT.size") == 0) and e.errors() == []
        # Surasura busy: the same rule for a press that waits. A word goes by itself; what names a line stays, and says so
        held, _refused = word_marks.anki_sync.hold_known_words(language, "a sync")
        try:
            busy = j.press(2, "known")
            assert _until(lambda: j.queue() == ["words/mark"], 30)
            j.js("window.__J.go(window.__J.S.ep, 2), true")
            assert "waiting for Surasura" in j.js("document.querySelector('#stage [data-act=\"known\"]').dataset.tip")
            j.js("window.__J.flagLine(window.__J.curWordId(), 0, ['other'], '', true), true")
            assert _until(lambda: "line/flag" in j.queue())
        finally:
            held.release()
        assert _until(lambda: word_marks.marks(language).get(busy) == "known" and j.queue() == ["line/flag"], 30), j.queue()
        assert flags.read(language) == []
        # still waiting when the page is made anew: the new page shows it, and it goes
        held, _refused = word_marks.anki_sync.hold_known_words(language, "a sync")
        try:
            late = j.press(3, "known")
            e.call("Page.navigate", url="about:blank")                       # (closed at once, before Surasura answered)
        finally:
            held.release()
        j.open()
        assert _until(lambda: word_marks.marks(language).get(late) == "known", 30)
        j.surasura(on=False)
        j.js("window.__J.hello().then(() => true)")
        last = j.press(4, "known")
        assert _until(lambda: "m:" + last in [q["tag"] for q in j.kept()])
        _generate(os.environ["SURASURA_TEST_ROOT"], language)
        j.open()                                                             # by hand, the library's own page now
        assert j.js("window.__J.page.head.store") == ls.library_name(language, data)
        assert j.js(f"window.__J.MARK.get({json.dumps(last)})") == "known" and j.queue() == ["words/mark"]
        j.surasura(on=True)
        j.open()
        assert _until(lambda: word_marks.marks(language).get(last) == "known" and not j.queue())
        assert [q["route"] for q in j.kept()] == ["line/flag"] and e.errors() == []


def _reading(ids, entries, keys):
    """Days of words gone through, waiting: `entries` pieces of `keys` words, as the page before left them."""
    every = list(ids.values())
    return [{"route": "episode/seen", "tag": f"N:{every[n % len(every)]}:{n}:0",
             "body": {"id": every[n % len(every)], "keys": [[f"語{n}x{k}", ""] for k in range(keys)]}} for n in range(entries)]


@needs_edge
@pytest.mark.parametrize("entries, keys", [(130, 700), (30, 60)])
@pytest.mark.parametrize("language", LANGUAGES)
def test_a_press_in_a_second_tab_is_never_lost_while_the_first_sends_a_long_queue(language, entries, keys, monkeypatch):
    # Why: the journey opened again from Surasura sends for seconds; a ✓ in the tab still open from before, which has no
    # Surasura, was written into the one list the first kept rewriting, and was gone from the browser and from that tab
    ids = _drawn(language, monkeypatch)
    with Edge(learners=True) as e:
        j = Journey(e, language)
        j.open()
        _left_by_the_page_before(j, _reading(ids, entries, keys) + [_mark(f"語彙{n}", "known", int(time.time() * 1000) - 3600_000) for n in range(20)])
        e.call("Page.navigate", url="about:blank")
        b = e.tab(j.by_hand())
        assert b.evaluate("window.__J.D.state") == "unopened"
        pressed = [j.press(0, "known", b), j.press(1, "ignore", b)]           # before
        j.surasura(on=True)
        url = j.by_hand() + f"#door={j.door.port}.{j.door.token}"
        e.call("Page.navigate", url=url)
        e.call("Page.bringToFront")                                          # (a page out of sight waits with its hello)
        for k in range(2, 8):                                                # during
            pressed.append(j.press(k, "known", b))
            time.sleep(0.05)
        assert e.open_wait("window.__J && window.__J.D.state === 'on'", 60)    # (`heard` comes once all of it is sent)
        assert _until(lambda: not j.queue(), 60), len(j.queue())
        pressed.append(j.press(8, "known", b))                               # after, and the tab shut at once
        b.leave()
        marks = word_marks.marks(language)
        assert all(f"語彙{n}" in marks for n in range(20)), "nor did the second tab take one from the first"
        assert len({(q["id"], *k) for q in j.sent("episode/seen") for k in q["keys"]}) >= entries * keys
        waiting = {q["tag"][2:] for q in j.kept()}
        assert [w for w in pressed if w not in marks and w not in waiting] == [], "in Surasura, or still in the browser"
        j.open()
        assert _until(lambda: not j.queue())
        marks = word_marks.marks(language)
        assert [marks.get(w) for w in pressed] == ["known", "ignore"] + ["known"] * 7 and not j.kept()
        assert e.errors() == []


@needs_edge
@pytest.mark.parametrize("language", LANGUAGES)
def test_a_tab_takes_from_the_browser_only_the_presses_it_sent_and_one_shut_before_the_answer_keeps_its_own(language, monkeypatch):
    # Why this is the whole of the race: a tab can only lose another's press by writing over it or taking it away. It
    # writes under a press's own name alone, and takes away only names it holds: whatever the timing, theirs isn't touched
    ids = _drawn(language, monkeypatch)
    with Edge(learners=True) as e:
        j = Journey(e, language)
        j.open()
        mine = _reading(ids, 6, 5) + [_mark("語彙", "known", int(time.time() * 1000) - 3600_000)]
        _left_by_the_page_before(j, mine)
        j.open()                                                             # (read, and each given its own name)
        names = set(json.loads(j.js("JSON.stringify(Object.keys(localStorage).filter((k) => k.startsWith('surasura_door_queue')))")))
        assert len(names) == len(mine) and f"surasura_door_queue_1_{language}" not in names
        e.call("Page.addScriptToEvaluateOnNewDocument", source="window.__did = []; for (const f of ['setItem', 'removeItem', 'clear']) {"
               " const was = Storage.prototype[f]; Storage.prototype[f] = function (k, ...v) { if (this === localStorage &&"
               " (f === 'clear' || k.startsWith('surasura_door_queue'))) window.__did.push([f, k]); return was.call(this, k, ...v); }; }")
        j.surasura(on=True)
        j.open()
        assert _until(lambda: not j.queue())
        did = [tuple(d) for d in json.loads(j.js("JSON.stringify(window.__did)"))]
        assert sorted(did) == sorted(("removeItem", k) for k in names)
        # a press while Surasura is busy, and the tab shut before it answers: kept, and there at the next opening
        held, _refused = word_marks.anki_sync.hold_known_words(language, "a sync")
        try:
            word = j.press(0, "known")
            assert [q["tag"] for q in j.kept()] == ["m:" + word]
            e.call("Page.navigate", url="about:blank")
            j.surasura(on=False)
        finally:
            held.release()
        time.sleep(0.3)
        j.surasura(on=True)
        j.open()
        assert _until(lambda: word_marks.marks(language).get(word) == "known" and not j.kept())
        quick = j.press(1, "ignore")                                         # answered: nothing of it stays behind
        assert _until(lambda: word_marks.marks(language).get(quick) == "ignore" and not j.kept())
        assert e.errors() == []


@needs_edge
@pytest.mark.parametrize("language", LANGUAGES)
def test_an_old_ignore_never_covers_a_word_the_learner_has_chosen_for_since(language, monkeypatch):
    _drawn(language, monkeypatch)
    with Edge(learners=True) as e:
        j = Journey(e, language)
        j.open()
        still, here, plain = json.loads(j.js("JSON.stringify([0, 1, 2].map((k) => window.__J.wordNow(window.__J.seq(window.__J.S.ep)[k])[0]))"))
        path = os.path.join(path_utils.get_user_files_path(language), "KnownWord.json")
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as f:                         # learned in Anki, then turned Still learning
            json.dump({"words": [dict(word_marks.anki_sync._entry(still, 8, language, "2026-01-01T10:00:00"))]}, f, ensure_ascii=False)
        assert word_marks.apply(language, [(still, "learning")]).error is None
        j.js(f"localStorage.setItem('surasura_ignored_words_{language}', {json.dumps(json.dumps([still, here, plain], ensure_ascii=False))}), true")
        j.surasura(on=True)
        assert word_marks.apply(language, [(here, "ignore")]).error is None and word_marks.apply(language, [(here, None)]).error is None
        j.open()                                                             # (`here`: its ⊘ taken back in this Surasura)
        assert _until(lambda: word_marks.marks(language).get(plain) == "ignore")
        assert still in word_marks.learning(language)
        assert not {still, here} & set(word_marks.marks(language)) and j.js(f"window.__J.MARK.has({json.dumps(still)})") is False
        assert j.js("document.getElementById('toast').textContent").startswith("⊘ 1 word ")
        assert e.errors() == []


@needs_edge
@pytest.mark.parametrize("language", LANGUAGES)
def test_the_queue_goes_out_whole_while_a_generate_runs_and_connect_works(language, monkeypatch):
    # Why: a day's reading is sent at the first opening, which is when a Generate and Connect start too. All three write
    # the known words and the library: a press must not go missing between them, nor land twice, nor spoil the page
    ids = _drawn(language, monkeypatch)
    root, every = os.environ["SURASURA_TEST_ROOT"], list(ids.values())
    day = int(time.time() * 1000) - 20 * 60 * 60 * 1000
    words = [("語彙" if language == "ja" else "词汇") + str(n) for n in range(200)]
    right = {w: "known" if n % 2 else "ignore" for n, w in enumerate(words)}
    gone = {(i, w) for n, i in enumerate(every * 20) for w in words[n:n + 20]}
    with Edge(learners=True) as e:
        j = Journey(e, language)
        j.open()                                                             # by hand, Surasura closed
        _left_by_the_page_before(j, [_mark(w, mark, day + n) for n, (w, mark) in enumerate(right.items())]
            + [{"route": "episode/prestudied", "tag": f"p:{i}", "body": {"id": i, "on": True, "why": "press", "at": day}} for i in every]
            + [{"route": "episode/seen", "tag": f"N:{i}:{n}", "body": {"id": i, "keys": [[w, ""] for w in words[n:n + 20]]}}
               for n, i in enumerate(every * 20)])
        with open(os.path.join(path_utils.get_data_path(language), "HighPriority", "ShowA", "ShowA_ep04.txt"), "w", encoding="utf-8") as f:
            f.write("図書館で文化祭の本を読んだ。" if language == "ja" else "我们在夜市吃了很多东西。")    # (something to analyse)
        stop, worked = threading.Event(), [0]

        def connect():                                                       # its look: its lock, its ledger, and a sync's
            sync, path = word_marks.anki_sync, os.path.join(path_utils.get_user_files_path(language), "KnownWord.json")
            with locks.take(ls.CONNECT_MINING, "Connect"):                   # rewriting of the known words, one more each time
                while not stop.is_set():
                    held, refused = sync.hold_known_words(language, "Anki known-words sync")
                    if refused is None:
                        try:
                            now = {"words": []}
                            if os.path.exists(path):
                                with open(path, encoding="utf-8") as f:
                                    now = json.load(f)
                            with ledger.Ledger() as own, own.transaction():
                                time.sleep(0.15)
                            now["words"].append(sync._entry(f"同期{worked[0]}", 1, language, sync._now_iso()))
                            sync._atomic_write_json(path, now)
                            worked[0] += 1
                        finally:
                            held.release()
                    time.sleep(0.05)
        look = threading.Thread(target=connect, daemon=True)
        ended = []                                                           # each Generate's (exit code, output)

        def generates():                                                     # one that met the known words in the moment they
            while len(ended) < 5:                                            # are replaced stops (tests/FLAKES.md): pressed again
                got = subprocess.run([sys.executable, os.path.join(REPO, "app", "analyzer.py"), *ARGS(language)[1:]], cwd=REPO,
                                     env=child_env(root), stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=180)
                ended.append((got.returncode, got.stdout.decode("utf-8", "replace")))
                last = ended[-1][1].strip().splitlines()[-1:]
                if got.returncode == 0 or not (last and last[0].startswith("PermissionError") and "KnownWord.json" in last[0]):
                    return
        said = threading.Thread(target=generates, daemon=True)
        try:
            said.start(), look.start()
            assert _until(lambda: locks.read_holder("results") and worked[0]), "both at work"
            j.surasura(on=True)
            j.open(heard="window.__J.D.state === 'on'")                       # (its sending still going)
            assert _until(lambda: j.sent("words/mark"), 30)
            assert said.is_alive() and look.is_alive(), "sent beside them, not after"
            assert _until(lambda: not j.queue(), 60), j.queue()
        finally:
            stop.set()
            look.join(10), said.join(90)
        assert ended and ended[-1][0] == 0, ended[-1:] and ended[-1][1][-2000:]
        assert e.errors() == []
    assert {w: m for w, m in word_marks.marks(language).items() if w in right} == right
    with open(os.path.join(path_utils.get_user_files_path(language), "KnownWord.json"), encoding="utf-8") as f:
        known = [w["dictForm"] for w in json.load(f)["words"]]
    with open(word_lists.list_path("ignore", language), encoding="utf-8") as f:
        ignored = [line.strip() for line in f if line.strip() and not line.startswith("#")]
    synced = [f"同期{n}" for n in range(worked[0])]
    assert sorted(known) == sorted([w for w in words if right[w] == "known"] + synced), "each once, and Connect's own"
    assert sorted(ignored) == sorted(w for w in words if right[w] == "ignore"), "each once"
    with ls.open_store(language, *roots(language)) as store:
        assert set(store.prestudied_marks()) == set(every)
        kept = {(i, w) for i, w in store.conn.execute("SELECT item_id, word FROM prestudied_words WHERE waiting = 0")}
    assert gone <= kept
    assert len(_head(_page(root))["eps"]) >= len(every), "and the page drawn meanwhile is whole"


@needs_edge
@pytest.mark.parametrize("language", LANGUAGES)
def test_a_step_and_a_pre_studied_of_one_episode_sent_together_leave_the_right_n_new(language, monkeypatch):
    # Why: the stone's *n new* is what the learner still has to look at. Two kinds of press about it wait side by side:
    # in the wrong order, or one without the other, it would ask for words gone through, or hide one that wasn't
    ids = _drawn(language, monkeypatch)
    root, first, second = os.environ["SURASURA_TEST_ROOT"], ids["A1"], ids["A2"]

    def listed(j, item):                                                     # the episode's words, as the page sends them
        return [tuple(k) for k in json.loads(j.js(
            "(async () => { const J = window.__J; let i = 0; while (J.page.ep(i).id !== %d) i++; await J.loadEp(i);"
            " return JSON.stringify(J.seq(i).map((id) => J.wordNow(id)).map((w) => [w[0], w[6] & 16 ? '' : w[2] || ''])); })()" % item))]

    def new(j, item):                                                        # the stone's *n new*, and Surasura's own
        with ls.open_store(language, *roots(language)) as store:
            waits = {k for k in store.prestudy_waiting([item]).get(item, ())}
        return j.js("(() => { const J = window.__J; let i = 0; while (J.page.ep(i).id !== %d) i++; return J.newCount(i); })()" % item), waits
    with Edge(learners=True) as e:
        j = Journey(e, language)
        j.open()
        words = {item: listed(j, item) for item in (first, second)}
        assert min(map(len, words.values())) > 4
        with ls.open_store(language, *roots(language)) as store:             # both pre-studied before three words joined them
            store.set_prestudied([first, second], True, "press")
            for item in (first, second):
                store.add_seen(item, words[item][3:])
        os.remove(os.path.join(root, "results", "reading_list_static.html"))  # (drawn anew, as when words join one)
        _generate(root, language)
        j.surasura(on=True)
        j.open()
        assert new(j, first) == (3, set(words[first][:3])) and new(j, second) == (3, set(words[second][:3]))
        j.surasura(on=False)
        j.js("window.__J.hello().then(() => true)")
        # closed: one word of the first gone through; the second un-marked and pre-studied again, which goes through it all
        step = "(async () => { const J = window.__J; let i = 0; while (J.page.ep(i).id !== %d) i++; await J.loadEp(i); %s; return true; })()"
        j.js(step % (first, "J.go(i, J.seq(i).findIndex((id) => J.isNew(i, id)))"))
        j.js(step % (second, "J.prestudied(i, 'unmark'), J.prestudied(i, 'press')"))
        assert _until(lambda: {q["body"]["id"] for q in json.loads(j.js("JSON.stringify(window.__J.QUEUE())")) if q["route"] == "episode/seen"}
                      == {first, second} and "episode/prestudied" in j.queue())
        j.surasura(on=True)
        j.open()
        assert _until(lambda: not j.queue()), j.queue()
        names = [name for name, _body in j.calls]
        assert names.index("episode/seen") == len(names) - 2, "the marks before the words gone through"
        left = new(j, first)
        assert left[0] == len(left[1]) == 2 and left[1] < set(words[first][:3])
        assert new(j, second) == (0, set())
        j.open()                                                             # and the same on the page opened again
        assert new(j, first) == left and new(j, second) == (0, set())
        assert e.errors() == []


# --- the door's own rules for a press that waited ---------------------------------------------------------------------- #
def _call(route, body, language="ja"):
    services = FakeServices()
    app = journey_door.App(services=services, language=lambda: language)
    return journey_door.routes(app)[route](dict(body, lang=language))


@pytest.mark.parametrize("language", LANGUAGES)
def test_a_press_sent_twice_leaves_what_it_left_once(language, monkeypatch):
    # a tab shut before the answer keeps its press, and two tabs opened together both hold it: it may come twice
    from app import settings_manager
    ids = _library(language)[1]
    at, word = int(time.time() * 1000) - 60_000, OLD[language]
    line = {"line_id": f"{ids['A1']}:1000", "word": word, "line": word, "show": "s", "episode": "e", "time": "0:01", "reasons": ["other"], "note": "", "on": True, "at": at}
    presses = [("words/mark", {"marks": [{"word": word, "mark": "known", "was": "", "at": at}]}),
               ("words/mark", {"marks": [{"word": word + "二", "mark": "ignore", "was": "", "at": at}]}),
               ("line/flag", line), ("episode/prestudied", {"id": ids["A1"], "on": True, "why": "press", "at": at}),
               ("episode/seen", {"id": ids["A1"], "keys": [[word, ""]]}),
               ("settings/set", {"key": "journey_word_size", "value": "l", "was": "m", "at": at})]

    def now():
        with open(os.path.join(path_utils.get_user_files_path(language), "KnownWord.json"), encoding="utf-8") as f:
            known = [w["dictForm"] for w in json.load(f)["words"]]
        with open(word_lists.list_path("ignore", language), encoding="utf-8") as f:
            ignored = [x.strip() for x in f if x.strip() and not x.startswith("#")]
        with ls.open_store(language, *roots(language)) as store:
            seen = store.conn.execute("SELECT item_id, word FROM prestudied_words ORDER BY 1, 2").fetchall()
            return known, ignored, len(flags.read(language)), store.prestudied_marks(), list(map(tuple, seen)), settings_manager.load_settings()["journey_word_size"]
    for route, body in presses:
        _call(route, body, language)
    once = now()
    assert once[0] == [word] and once[1] == [word + "二"] and once[2] == 1 and set(once[3]) == {ids["A1"]} and once[5] == "l"
    for start in ("the same Surasura", "opened again"):
        if start == "opened again":
            word_marks._CHANGED.clear()
        for route, body in presses:
            try:
                _call(route, body, language)
            except door.RouteError as said:
                assert said.kind == journey_door.STALE, (route, said)
        assert now() == once, start


def test_a_setting_pressed_before_it_was_changed_in_surasura_stays_as_changed():
    from app import settings_manager
    pressed = int(time.time() * 1000) - 60 * 60 * 1000                       # an hour ago
    settings_manager.save_keys({"journey_word_size": "s"})
    with pytest.raises(door.RouteError) as said:
        _call("settings/set", {"key": "journey_word_size", "value": "l", "was": "m", "at": pressed})
    assert said.value.kind == journey_door.STALE
    assert settings_manager.load_settings()["journey_word_size"] == "s"
    # another setting changed meanwhile: this one is as the page showed it, so its press goes
    _call("settings/set", {"key": "journey_sentence_size", "value": "l", "was": "m", "at": pressed})
    assert settings_manager.load_settings()["journey_sentence_size"] == "l"
    # and a press made now is the learner's last, whatever the page showed before it
    _call("settings/set", {"key": "journey_word_size", "value": "l", "was": "m", "at": int(time.time() * 1000) + 1000})
    assert settings_manager.load_settings()["journey_word_size"] == "l"


@pytest.mark.parametrize("language", LANGUAGES)
def test_the_page_and_its_door_name_the_library_by_the_stores_own_id_wherever_its_folder_is(language, monkeypatch):
    store, _ids, _names = _library(language)
    store_id = store.meta()["store_id"]
    store.close()
    assert journey_door.library_id(language) == store_id
    assert ls.library_name(language, os.path.join(os.environ["SURASURA_TEST_ROOT"], "nowhere")) is None
