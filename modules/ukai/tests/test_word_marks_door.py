# SPDX-License-Identifier: GPL-3.0-or-later
"""✓ Known from Ukai's popup (FRICTION-UKAI, ANTICIPATE a; Ukai's CONTRACT.md v12): a press on a word of the popup's
*N new ›* list marks it Known in Surasura — `POST /v1/words/mark`, the journey page's own `words/mark`
(`word_marks.door_route`), written as the word card writes it, the window following — and its ↩ takes that one write
back (`POST /v1/words/undo`, `words/undo`).

On the learner's real known-words files of each language (tests/Test Resources: KnownWord.json / KnownWords.json),
through the real door's Ukai class, with the window's own write (`word_marks.apply` / `undo`, as `Services` calls them).

What a wrong answer would cost a learner: a ✓ that says known and wrote nothing; a word marked in the wrong language's
file; an ↩ that undoes some other write (the window's own last one); a mark from a popup of an earlier Surasura's
session undoing today's; a word Ukai can't send that changes his files anyway.
"""
import os
import shutil
from types import SimpleNamespace

import pytest

from app import door, path_utils
from app.services import word_lists, word_marks
from modules import ukai
from modules.ukai.tests.test_youtube_auto import ORIGIN, TOKEN, _ask, _free_port

RES = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "..", "tests", "Test Resources")
KNOWN_SAMPLE = {"ja": os.path.join(RES, "ja", "KnownWord.json"), "zh": os.path.join(RES, "zh", "KnownWords.json")}
NEW = {"ja": "喫茶店", "zh": "风筝"}        # (in neither sample's known words: a word met in a show)


class Window:
    """The window's `Services` as the door's route reaches it: the write, then the window follows (counted here)."""

    def __init__(self):
        self.followed = []

    def mark_words(self, language, marks, known=None):
        result = word_marks.apply(language, marks, known=known)
        if result.done:
            self.followed.append(language)
        return result

    def undo_marks(self, language, undo_id=None):
        result = word_marks.undo(language, undo_id)
        if result.done:
            self.followed.append(language)
        return result


@pytest.fixture(params=["ja", "zh"])
def lib(request, tmp_path, monkeypatch):
    """The learner's real known words in User Files, the door's Ukai class over the window's own write."""
    language = request.param
    word_lists._BACKED_UP.clear()
    word_marks._UNDO.clear()
    uf = path_utils.get_user_files_path(language)
    os.makedirs(uf, exist_ok=True)
    shutil.copy(KNOWN_SAMPLE[language], os.path.join(uf, "KnownWord.json"))
    window = SimpleNamespace(services=Window())
    monkeypatch.setattr(door, "EXTENSION_ON", True)
    monkeypatch.setattr(door, "EXT_PORT", _free_port())
    ext = door.Extension(ukai.routes(writer=lambda: None, settings=lambda: {}, services=lambda: window.services),
                         lambda: (ORIGIN, TOKEN))
    d = door.Door({}, str(tmp_path / "results"), listen=True, extension=ext).start()
    yield SimpleNamespace(door=d, language=language, window=window)
    d.stop()
    word_lists._BACKED_UP.clear()
    word_marks._UNDO.clear()


def _known(language):
    """Every word known now, keyed as the marks' own check keys them (`word_marks._known_now`)."""
    return set(word_marks._known_now(language))


def _mark(lib, word=None, **kw):
    body = {"schema": 1, "lang": lib.language, "word": NEW[lib.language] if word is None else word, "mark": "known"}
    body.update(kw)
    return _ask(lib, "POST", "/v1/words/mark", body)


def test_contract_twelve_names_the_routes():
    assert ukai.CONTRACT >= 12
    table = ukai.routes(writer=lambda: None, settings=lambda: {})
    assert "POST /v1/words/mark" in table and "POST /v1/words/undo" in table


def test_known_from_ukai_is_written_as_the_word_cards_and_its_undo_takes_back_that_write(lib):
    """✓: the word in his known words, the window told; ↩: that one write back, the window told again."""
    word = NEW[lib.language]
    assert word not in _known(lib.language)
    status, got = _mark(lib)
    assert status == 200 and got["ok"] is True and got["done"] == 1
    assert isinstance(got["undo_id"], str) and got["undo_id"]
    assert word in _known(lib.language)
    assert lib.window.services.followed == [lib.language], "the window follows, as for the word card's mark"
    status, back = _ask(lib, "POST", "/v1/words/undo", {"schema": 1, "lang": lib.language, "undo_id": got["undo_id"]})
    assert status == 200 and back["done"] == 1
    assert word not in _known(lib.language)
    assert lib.window.services.followed == [lib.language, lib.language]


def test_a_word_already_known_is_one_press_that_changes_nothing(lib):
    """A word he knows already (the sample's first): no second entry, the answer still a yes."""
    first = sorted(_known(lib.language))[0]
    before = sorted(_known(lib.language))
    status, got = _mark(lib, word=first)
    assert status == 200
    assert sorted(_known(lib.language)) == before


@pytest.mark.parametrize("bad", [{"word": ""}, {"word": "   "}, {"word": 7}, {"word": "語" * 65}, {"mark": "ignore"},
                                 {"mark": None}])
def test_a_body_ukai_cant_send_is_a_400_and_nothing_is_written(lib, bad):
    """Ignore stays the journey page's and the window's: Ukai's ✓ is Known only (and its clear)."""
    before = sorted(_known(lib.language))
    status, got = _mark(lib, **bad)
    assert status == 400 and got["kind"] == "body"
    assert sorted(_known(lib.language)) == before
    assert lib.window.services.followed == []


def test_a_language_with_no_journey_is_refused(lib):
    status, got = _mark(lib, lang="en")
    assert status == 400 and got["kind"] == "refused"


def test_an_undo_from_an_earlier_surasura_or_with_no_id_is_refused_and_takes_back_nothing(lib):
    """The window's own last write is never Ukai's to undo; nor is a write of a Surasura opened before this one."""
    status, got = _mark(lib)
    assert status == 200
    for undo_id in ("0000.1", None, "", "x"):
        status, no = _ask(lib, "POST", "/v1/words/undo", {"schema": 1, "lang": lib.language, "undo_id": undo_id})
        assert status == 400 and no["kind"] == "refused"
    assert NEW[lib.language] in _known(lib.language)


def test_no_window_yet_is_busy_and_no_token_is_refused(lib):
    lib.window.services = None
    status, got = _mark(lib)
    assert status == 503 and got["kind"] == "busy"
    status, _got = _ask(lib, "POST", "/v1/words/mark", {"schema": 1, "lang": lib.language, "word": "喫茶店", "mark": "known"},
                        token="x" * 32)
    assert status == 401
    assert NEW[lib.language] not in _known(lib.language)


def test_a_mark_the_files_wont_take_is_busy_or_failed_in_plain_words_and_the_popup_keeps_its_check(lib, monkeypatch):
    """Another program holding the known words: 503 busy (the ✓ stays pressable); any other failed write: 409."""
    monkeypatch.setattr(word_marks, "apply", lambda *a, **k: SimpleNamespace(error="Anki is writing your known words",
                                                                             busy=True, done=(), undo_id=None))
    status, got = _mark(lib)
    assert status == 503 and got["kind"] == "busy" and got["why"] == "Anki is writing your known words"
    monkeypatch.setattr(word_marks, "apply", lambda *a, **k: SimpleNamespace(error="Surasura couldn't write that",
                                                                             busy=False, done=(), undo_id=None))
    status, got = _mark(lib)
    assert status == 409 and got["kind"] == "failed"
