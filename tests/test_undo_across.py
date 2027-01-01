"""An Undo that meets another way in: the journey's waiting marks, the page a version before drew, Connect's ask.

Each Undo is tested where it lives; here one meets what another part writes to the same word. The page, its door, the
word lists, Connect's ledger and its own steps are real; Anki is Kantan-SL's fake.

What a wrong answer would cost a learner: a mark taken back that comes again with the next opening, a newer choice
undone with an older one, or a card for a word they have just ignored.
"""
import json
import os
import time

import pytest

from app import static_html_generator as gen
from app.connect import swap
from app.services import word_lists, word_marks
from tests.connect.test_ask_move import LANGS, _look, _marks, _quiet, _third, _undo  # noqa: F401 (a fixture)
from tests.connect.test_j_swap_door import _asks, _library, _line, _press
from tests.connect.test_kantan_sl_swap import CASES, _row, ledger  # noqa: F401 (a fixture)
from tests.journey_page_edge import Edge
from tests.test_journey_old_page import HEAD, _old_template
from tests.test_journey_queue_lands import Journey, _call, _drawn, _fresh, _mark, _until, needs_edge  # noqa: F401
from tests.test_library_store_support import LANGUAGES


def _as_the_version_before_drew_it(page):
    """The journey on disk given the old page around its data, which named no store."""
    with open(page, encoding="utf-8") as f:
        text = f.read()
    head = json.loads(HEAD.search(text)[2])
    head.pop("store")
    start = text.index('<script type="application/json" id="j-head">')
    data = text[start:text.index("</script>\n", text.index('id="j-stones">')) + len("</script>\n")]
    data = HEAD.sub(lambda m: m[1] + json.dumps(head, ensure_ascii=False).replace("<", "\\u003c") + m[3], data, count=1)
    with open(page, "w", encoding="utf-8", newline="\n") as f:
        f.write(_old_template().replace(gen.DATA_MARK, data))
    return head["library"]


@needs_edge
@pytest.mark.parametrize("language", LANGUAGES)
def test_marks_that_waited_on_the_old_page_are_taken_back_in_the_window_for_good(language, monkeypatch):
    # why: they arrive by themselves at the first open after an update, so the window's Undo is the learner's only way
    # back; sent again from the browser, they would return at the next open
    _drawn(language, monkeypatch)
    page = os.path.join(os.environ["SURASURA_TEST_ROOT"], "results", gen.REPORT_NAME)
    library = _as_the_version_before_drew_it(page)
    monkeypatch.setattr(gen, "get_user_file", lambda name: os.path.dirname(page))
    monkeypatch.setattr(gen.webbrowser, "open", lambda url: None)
    with Edge(learners=True) as e:
        j = Journey(e, language)
        j.surasura(on=False)
        j.open("window.__J")
        a, b, c = json.loads(j.js("JSON.stringify([0, 1, 2].map((k) => window.__J.wordNow(window.__J.seq(window.__J.S.ep)[k])[0]))"))
        at = int(time.time() * 1000)
        j.js("localStorage.setItem(%s, %s), true" % (json.dumps(f"surasura_door_queue_{library}_{language}"), json.dumps(
            json.dumps([dict(_mark(w, mark, at + n), id=n + 1, sent=False)
                        for n, (w, mark) in enumerate(((a, "known"), (b, "ignore"), (c, "known")))], ensure_ascii=False))))
        j.surasura(on=True)
        assert gen.open_report() is True
        j.open()
        assert _until(lambda: not j.queue()), j.queue()
        assert word_marks.states(language, [a, b, c]) == {a: "known", b: "ignore", c: "known"}
        sent = len(j.sent("words/mark"))
        # one of them chosen anew in the window before the Undos: that choice is the learner's newest
        assert word_marks.apply(language, [(c, "ignore")]).done
        writes = [uid for uid, _words in word_marks._UNDO[language]][:-1]
        for uid in reversed(writes):
            assert word_marks.undo(language, uid).error is None
        left = {a: None, b: None, c: "ignore"}
        assert word_marks.states(language, [a, b, c]) == left
        shown = "JSON.stringify(%s.map((w) => window.__J.MARK.get(w) || null))" % json.dumps([a, b, c])
        # the open page follows at a look of its own (an earlier look's answer, late on a busy machine, may land last once)
        assert _until(lambda: j.js("window.__J.readState().then(() => true)") and json.loads(j.js(shown)) == list(left.values()))
        for _again in ("the page opened again", "Surasura started again"):
            j.surasura(on=False)
            j.surasura(on=True)
            assert gen.open_report() is True
            j.open()
            assert j.queue() == [] and json.loads(j.js(shown)) == list(left.values())
        assert word_marks.states(language, [a, b, c]) == left and len(j.sent("words/mark")) == sent
        assert e.errors() == []


@LANGS
@pytest.mark.parametrize("when", ["asked", "queued", "waits"])
@pytest.mark.parametrize("lit", [True, False], ids=["a sentence lit", "none lit"])
def test_an_ask_taken_back_then_its_word_ignored_gives_no_card_and_neither_undo_brings_one(ledger, lang, when, lit):  # noqa: F811
    # why: the ask waits for Connect with the learner's Undo on it when the ⊘ lands; the ⊘ taken back later makes the
    # word one to learn again, and the old ask must not wake with it
    word, _old, other = CASES[lang]
    item = _library(lang)
    word_lists._BACKED_UP.clear(), word_marks._UNDO.clear(), word_marks._CHANGED.clear()
    line, second = _line(lang, item, other)[0], _third(lang, item)[0]
    a = _press("card/make", lang, word, line)
    if when == "queued":
        _look(ledger, lang)
    if when == "waits":
        swap._set(ledger, a["id"], state=swap.WAITS, why=swap.TRIED)
    assert _undo(lang, word, line)["undone"]
    if lit:
        _press("line/choose", lang, word, second)               # (the page lights the sentence chosen before again)
    ignored = _call("words/mark", {"marks": [{"word": word, "mark": "ignore", "was": ""}]}, lang)
    assert ignored["done"] == 1 and swap.word_state(lang, word) == "ignored"
    assert _marks(lang) == []
    _look(ledger, lang)
    gone = [(r["state"], r["why"]) for r in _asks(ledger)]
    assert gone == [(swap.DROPPED, swap.TAKEN_BACK)] and ledger.open_jobs(lang) == [] and not swap.due(ledger, lang)
    assert _call("words/undo", {"undo_id": ignored["undo_id"]}, lang)["done"] == 1
    assert swap.word_state(lang, word) is None
    _look(ledger, lang)
    assert [(r["state"], r["why"]) for r in _asks(ledger)] == gone and ledger.open_jobs(lang) == []
    assert swap.chosen(lang) == ([{"word": word, "line": second}] if lit else []), "the choice itself is kept"
    again = _press("card/make", lang, word, line)               # a new press is a new ask, made like any
    _look(ledger, lang)
    assert not again["already"] and _row(ledger, again["id"])["state"] == swap.QUEUED
