"""ASK-WHY 2: the journey page and Connect's own pick go by one record of the sentences cards have.

What a wrong answer costs: a ☆ on a sentence that can only end in *!*, or an icon naming the wrong card. The page reads
`lines/held`; the picks read `ledger.used_lines`. Real lines (tests/Test Resources/ja and zh); the ledger is real.
"""
import sqlite3

import pytest

from app import door
from app.connect import deleted, ledger as ledger_mod, sentences
from app.services import journey_door
from tests import cli_helpers as h
from tests.connect.test_one_line import (NOTE, SHARED, TWICE, _a_run, _cue, _key, _left, _made, book,  # noqa: F401
                                         verb)

LANGS = pytest.mark.parametrize("lang", ["ja", "zh"])


def _held(lang, have=None):
    return journey_door.routes(journey_door.App())["lines/held"]({"lang": lang, "have": have})


@LANGS
def test_the_page_is_told_the_very_lines_connects_own_pick_leaves_alone_and_whose_they_are(book, verb, lang):  # noqa: F811
    _file, line, first, other = SHARED[lang]
    file, said = _cue(lang)
    key = _key(line, other, lang)
    _made(book, lang, 7, [(first, _key(line, first, lang)[1], said, NOTE)])
    got = _held(lang)["lines"]
    assert got == [[sentences.norm_line(said), first]]
    assert {text for text, *_words in got} == ledger_mod.used_lines(lang)
    # why: what Surasura takes by itself. The word said only there waits; it is never cut from that line
    assert _left(verb(lang, file, {key: 0}, {key}, job="8")) == {other: "line-taken"}
    deleted.seen(lang, [NOTE], state_of=lambda w, r: None, ledger=book, likely_of=lambda *a: {})
    assert _held(lang)["lines"] == [], "the card is gone: its line is free on the page too"


@LANGS
def test_a_line_two_cards_have_names_both_and_a_card_swapped_away_names_none(book, lang):  # noqa: F811
    word, one, two = TWICE[lang]
    _made(book, lang, 1, [(word, "", one, NOTE), ("a", "", two, NOTE + 1), ("b", "", two, NOTE + 2)])
    assert dict((t, w) for t, *w in _held(lang)["lines"])[sentences.norm_line(two)] == ["a", "b"]
    _made(book, lang, 2, [("a", "", one, NOTE + 1), ("b", "", one, NOTE + 2)])      # both cards rewritten in place
    assert _held(lang)["lines"] == [[sentences.norm_line(one), word, "a", "b"]]


@LANGS
def test_asked_again_with_what_it_has_the_page_gets_the_stamp_alone(book, lang):  # noqa: F811
    word, one, two = TWICE[lang]
    _made(book, lang, 1, [(word, "", one, NOTE)])
    first = _held(lang)
    assert _held(lang, first["stamp"]) == {"stamp": first["stamp"]}
    _made(book, lang, 2, [("a", "", two, NOTE + 1)])
    assert len(_held(lang, first["stamp"])["lines"]) == 2


def test_no_ledger_holds_none_and_a_busy_one_is_said_so_the_page_keeps_its_own(tmp_path, monkeypatch):
    monkeypatch.setattr(ledger_mod, "path", lambda: str(tmp_path / "none.sqlite"))
    assert _held("ja")["lines"] == []
    bad = tmp_path / "bad.sqlite"
    bad.write_bytes(b"not a database at all" * 100)
    monkeypatch.setattr(ledger_mod, "path", lambda: str(bad))
    with pytest.raises(door.RouteError) as e:
        _held("ja")
    assert e.value.kind == "busy"
    with pytest.raises(sqlite3.DatabaseError):      # (the record really can't be read: no empty answer)
        sqlite3.connect(str(bad)).execute("SELECT 1 FROM outcomes")


def test_chinese_is_told_in_the_script_the_page_shows(book):  # noqa: F811
    # why: the card keeps the subtitle's own 這家店…; a page shown in Simplified holds 这家店…
    _file, line, first, _other = SHARED["zh"]
    _made(book, "zh", 1, [(first, "", line, NOTE)])
    h.write_settings(target_language="zh", zh_script="s")
    assert _held("zh")["lines"] == [["这家店的牛肉面非常有名", "牛肉面"]]
    _made(book, "zh", 2, [("有名", "", "这家店的牛肉面非常有名，", NOTE + 1)])       # the same line in a Simplified file
    assert _held("zh")["lines"] == [["这家店的牛肉面非常有名", "牛肉面", "有名"]]
