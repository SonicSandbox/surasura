"""The journey opened right after an update is this version's page (OLD-PAGE-ONCE).

After an update the journey is drawn anew in the background; until that lands the file on disk is the page the version
before drew, and that page can't send what waited in the browser while Surasura was closed. The open puts this version's
page around the data already there (`static_html_generator.renew_page`), so it neither waits nor opens the old one.

What a wrong answer would cost a learner: marks left waiting although Surasura is open; the lists a Generate just wrote
covered by yesterday's; or no journey at all.
"""
import json
import os
import re
import threading
import time

import pytest

from app import journey_render as jr
from app import locks
from app import static_html_generator as gen
from app.services import word_marks
from tests.journey_page_edge import Edge
from tests.test_journey_queue_lands import Journey, _drawn, _fresh, _mark, _until, needs_edge
from tests.test_journey_render_shape import WORDS, _NoPitch, _rows, _stats
from tests.test_library_store_support import LANGUAGES

HEAD = re.compile(r'(<script type="application/json" id="j-head">)(.*?)(</script>)', re.S)


def _old_template(changed=("head", "script")):
    """The page of the version before: another head, and a script that never sends what waits (`changed`: only that)."""
    old = gen.journey_template()
    for part, was, now in (("head", "<head>", "<head>\n<!-- the version before -->"),
                           ("script", "async function flushQueue() {", "async function flushQueue() { return;")):
        assert was in old
        if part in changed:
            old = old.replace(was, now, 1)
    return old


def _data(language, episodes=3):
    return jr.build(language, _rows(language, episodes), _stats(episodes), pitch=_NoPitch(), stamp="1765300000000")


def _whole(out, template):
    return template.replace(jr.MARKER, "".join(jr.elements(out)))


@pytest.fixture
def report(tmp_path, monkeypatch):
    """The results folder's journey, and what the browser was asked to open with the page as it was at that moment."""
    results = tmp_path / "results"
    results.mkdir()
    page = results / gen.REPORT_NAME
    opened = []
    monkeypatch.setattr(gen, "get_user_file", lambda name: str(results))
    monkeypatch.setattr(gen.webbrowser, "open", lambda url: opened.append(page.read_text(encoding="utf-8")))
    return page, opened


def _left_nothing(page):
    return [p.name for p in page.parent.iterdir()] == [page.name]


def test_the_datas_place_has_one_name():
    assert gen.DATA_MARK == jr.MARKER and gen.journey_template().count(gen.DATA_MARK) == 1


@pytest.mark.parametrize("language", LANGUAGES)
@pytest.mark.parametrize("changed", ["head", "script"])
def test_the_version_befores_page_opens_as_this_versions_with_the_same_data(changed, language, report):
    page, opened = report
    out = _data(language)
    jr.write_page(out, _old_template((changed,)), str(page))
    assert WORDS[language] and gen.open_report() is True
    assert opened == [_whole(out, gen.journey_template())], "this version's page, every byte of the data as it was"
    assert _left_nothing(page)


@pytest.mark.parametrize("language", LANGUAGES)
def test_this_versions_page_opens_untouched(language, report, monkeypatch):
    # why: every other day's open — nothing written, no lock taken, nothing waited for
    page, opened = report
    jr.write_page(_data(language), gen.journey_template(), str(page))
    before = page.stat()
    monkeypatch.setattr(locks, "take", lambda *a, **k: pytest.fail("a lock taken at a plain open"))
    monkeypatch.setattr(gen.os, "replace", lambda *a: pytest.fail("the page written again"))
    assert gen.open_report() is True and len(opened) == 1
    assert (page.stat().st_mtime_ns, page.stat().st_ino) == (before.st_mtime_ns, before.st_ino)


def _another_shape(text):
    return HEAD.sub(lambda m: m[1] + json.dumps(dict(json.loads(m[2]), v=jr.SHAPE + 1)) + m[3], text, count=1)


@pytest.mark.parametrize("language", LANGUAGES)
@pytest.mark.parametrize("why", ["another shape", "cut short", "the page before v3", "held", "no template", "locked"])
def test_a_page_that_cant_be_renewed_opens_as_it_was(why, language, report, monkeypatch):
    # why: never nothing — whatever goes wrong, the old journey still opens, whole, with nothing left beside it
    page, opened = report
    old = _whole(_data(language), _old_template())
    if why == "another shape":
        old = _another_shape(old)
    elif why == "cut short":
        old = old[:old.index('id="j-stones"')]
    elif why == "the page before v3":
        old = f"<!DOCTYPE html><script>let globalData = {json.dumps([w for w, _r in WORDS[language]])}</script>"
    page.write_text(old, encoding="utf-8", newline="\n")
    held = None
    if why == "held":
        monkeypatch.setattr(gen.os, "replace", lambda *a: (_ for _ in ()).throw(PermissionError(13, "held", a[1])))
    elif why == "no template":
        monkeypatch.setattr(gen, "journey_template", lambda: (_ for _ in ()).throw(OSError("unreadable")))
    elif why == "locked":
        monkeypatch.setattr(gen, "RENEW_WAIT_S", 0.0)
        taken, done = threading.Event(), threading.Event()

        def hold():
            with locks.take(gen.PAGE_LOCK, "another program", wait=0):
                taken.set(), done.wait(20)
        held = threading.Thread(target=hold)
        held.start()
        assert taken.wait(10)
    try:
        assert gen.open_report() is True and opened == [old]
        assert _left_nothing(page)
    finally:
        if held is not None:
            done.set(), held.join(10)


@pytest.mark.parametrize("language", LANGUAGES)
def test_a_journey_the_generate_puts_in_place_meanwhile_is_kept(language, report, monkeypatch):
    # why: the run after the update lands its page while the old one is being opened; the old data written over it
    # would stay, for the run's record says the journey is current
    page, opened = report
    jr.write_page(_data(language, 2), _old_template(), str(page))
    new = _data(language, 4)
    monkeypatch.setattr(gen, "RENEW_WAIT_S", 30)         # (the open gives up after 2 s, as it should: a busy PC took longer here)
    taken, land = threading.Event(), threading.Event()

    def generate():
        with locks.take(gen.PAGE_LOCK, "Generate", wait=0):
            taken.set(), land.wait(20)
            jr.write_page(new, gen.journey_template(), str(page))
    run = threading.Thread(target=generate)
    run.start()
    assert taken.wait(10)
    press = threading.Thread(target=gen.open_report)
    press.start()
    press.join(0.5)
    assert press.is_alive() and not opened, "waits for the page being written"
    land.set()
    press.join(10), run.join(10)
    assert opened == [_whole(new, gen.journey_template())] and _left_nothing(page)


@needs_edge
@pytest.mark.parametrize("language", LANGUAGES)
def test_marks_waiting_over_an_update_arrive_at_the_first_open(language, monkeypatch):
    _drawn(language, monkeypatch)
    page = os.path.join(os.environ["SURASURA_TEST_ROOT"], "results", gen.REPORT_NAME)
    with open(page, encoding="utf-8") as f:
        text = f.read()
    head = json.loads(HEAD.search(text)[2])
    head.pop("store")                                       # (the versions before named no store on the page)
    start = text.index('<script type="application/json" id="j-head">')
    data = text[start:text.index("</script>\n", text.index('id="j-stones">')) + len("</script>\n")]
    data = HEAD.sub(lambda m: m[1] + jr._json(head) + m[3], data, count=1)
    with open(page, "w", encoding="utf-8", newline="\n") as f:
        f.write(_old_template().replace(jr.MARKER, data))
    monkeypatch.setattr(gen, "get_user_file", lambda name: os.path.dirname(page))
    monkeypatch.setattr(gen.webbrowser, "open", lambda url: None)
    known, ignored = (w for w, _r in WORDS[language][:2])
    with Edge(learners=True) as e:
        j = Journey(e, language)
        j.surasura(on=False)
        j.open("window.__J")
        at = int(time.time() * 1000)
        library = head["library"]
        j.js("localStorage.setItem(%s, %s), true" % (json.dumps(f"surasura_door_queue_{library}_{language}"), json.dumps(
            json.dumps([dict(_mark(known, "known", at), id=1, sent=False),
                        dict(_mark(ignored, "ignore", at + 1), id=2, sent=False)], ensure_ascii=False))))
        j.surasura(on=True)
        assert gen.open_report() is True                    # *Journey ↗*, before any Generate
        j.open()
        assert _until(lambda: not j.queue()), f"still waiting: {j.queue()}"
        marks = word_marks.marks(language)
        assert (marks.get(known), marks.get(ignored)) == ("known", "ignore")
        assert e.errors() == []


@pytest.mark.parametrize("language", LANGUAGES)
def test_the_generate_holds_the_pages_lock_while_it_writes(language, tmp_path, monkeypatch):
    # why: the other half of the race above — and a lock it can't have never costs the learner the journey
    held = []
    monkeypatch.setattr(gen, "OUTPUT_FILE", str(tmp_path / gen.REPORT_NAME))
    monkeypatch.setattr(jr, "open_library_look", lambda lang: (None, None))
    monkeypatch.setattr(jr, "store_facts", lambda lang, library=None: None)
    monkeypatch.setattr(jr, "render", lambda lang, **k: _data(lang))
    monkeypatch.setattr(jr, "write_page", lambda *a: held.append(locks.held_here(gen.PAGE_LOCK)))
    gen._write_journey(language, open_browser=False, settings={})
    monkeypatch.setattr(locks, "take", lambda *a, **k: (_ for _ in ()).throw(locks.Busy(a[0])))
    gen._write_journey(language, open_browser=False, settings={})
    assert held == [True, False]
