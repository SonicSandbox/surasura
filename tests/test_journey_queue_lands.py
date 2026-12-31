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
import time

import pytest

from app import door, path_utils
from app import library_store as ls
from app.services import flags, journey_door, word_lists, word_marks
from tests.journey_page_edge import Edge, find_edge
from tests.test_journey_cutover import _as_the_child, _generate, _head, _page
from tests.test_journey_door import FakeServices
from tests.test_journey_stones import _library
from tests.test_library_store_support import LANGUAGES, roots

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

    def open(self):
        """The page as *Journey ↗* opens it: a new page, handed the door that is open now."""
        self.edge.call("Page.navigate", url="about:blank")
        url = "file:///" + os.path.join(self.results, "reading_list_static.html").replace("\\", "/")
        if self.door is not None:
            url += f"#door={self.door.port}.{self.door.token}"
        assert self.edge.open(url)
        assert self.edge.open_wait("window.__J.D.heard")

    def js(self, expr):
        return self.edge.evaluate(expr)

    def queue(self):
        return json.loads(self.js("JSON.stringify(window.__J.QUEUE().map((q) => q.route))"))

    def press(self, k, act):
        """`act` pressed on the first episode's word `k`, by its own button -> the word."""
        word = self.js(f"window.__J.go(window.__J.S.ep, {k}), window.__J.wordNow(window.__J.curWordId())[0]")
        self.js(f"document.querySelector('#stage [data-act=\"{act}\"]').click(), true")
        return word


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
        assert not j.js("localStorage.getItem(Object.keys(localStorage).find((k) => k.startsWith('surasura_door_queue')))")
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
        assert marks.get(ignored_since) == "ignore" and known_since not in marks
        assert learning_since in word_marks.learning(language)
        with ls.open_store(language, *roots(language)) as store:
            assert set(store.prestudied_marks()) == {ids["A1"]}
        assert len(j.sent("episode/seen")) == 1 and j.calls[-1][0] == "episode/seen", "a mark never waits behind them"
        assert not j.sent("card/make") and not j.sent("settings/set"), "asked for long ago: never all of a sudden"
        assert "⇄ 1 · ⚙ 1" in j.js("document.getElementById('toast').textContent")
        assert j.js("window.__J.SET.word_size") == "m" and not j.js("window.__J.ASKS.size"), "the page shows what is so"
        left = json.loads(j.js(f"localStorage.getItem('surasura_door_queue_1_{language}')"))
        assert [q["lib"] for q in left] == ["another library"], "another library's: neither sent nor thrown away"
        assert e.errors() == []


@needs_edge
@pytest.mark.parametrize("language", LANGUAGES)
def test_the_pages_queue_keeps_every_press_and_a_page_of_another_library_sends_none(language, monkeypatch):
    _drawn(language, monkeypatch)
    key = f"surasura_door_queue_1_{language}"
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
        assert json.loads(j.js(f"localStorage.getItem('{key}')"))[0]["body"]["marks"] == [{"word": word, "mark": "ignore", "was": ""}]
        time.sleep(0.05)
        assert word_marks.apply(language, [("無関係", "known"), ("无关", "ignore")]).error is None
        # another tab, opened from Surasura, sent it: this one never keeps it again
        sent = j.js(f"localStorage.getItem('{key}')")
        j.js(f"localStorage.removeItem('{key}'), true")
        other = j.press(2, "known")
        assert _until(lambda: j.js(f"localStorage.getItem('{key}')"))
        assert [q["tag"] for q in json.loads(j.js(f"localStorage.getItem('{key}')"))] == ["m:" + other]
        assert j.js(f"window.__J.MWAIT.has({json.dumps(word)})") is False
        # the browser's room full: the words gone through give way, never a mark
        j.js("window.__set = Storage.prototype.setItem, Storage.prototype.setItem = function (k, v) {"
             " if (k.startsWith('surasura_door_queue') && v.includes('episode/seen')) throw new DOMException('full', 'QuotaExceededError');"
             " return window.__set.call(this, k, v); }, true")
        j.js("window.__J.prestudied(window.__J.S.ep, 'press'), true")
        assert _until(lambda: "episode/seen" in j.queue())
        third = j.press(3, "known")
        assert _until(lambda: [q["tag"] for q in json.loads(j.js(f"localStorage.getItem('{key}')")) if q["route"] == "words/mark"]
                      == ["m:" + other, "m:" + third])
        assert "episode/seen" in j.queue(), "still here, to be sent"
        j.js("Storage.prototype.setItem = window.__set, true")
        both = json.loads(sent) + json.loads(j.js(f"localStorage.getItem('{key}')"))
        j.js(f"localStorage.setItem('{key}', {json.dumps(json.dumps(both, ensure_ascii=False))}), true")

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
        assert [name for name, _body in j.calls] == ["words/mark"], "not the queue, nor a press that names a line"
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
        assert j.js("window.__J.MWAIT.size") == 0 and e.errors() == []


# --- the door's own rules for a press that waited ---------------------------------------------------------------------- #
def _call(route, body, language="ja"):
    services = FakeServices()
    app = journey_door.App(services=services, language=lambda: language)
    return journey_door.routes(app)[route](dict(body, lang=language))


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
