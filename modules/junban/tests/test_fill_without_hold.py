# SPDX-License-Identifier: GPL-3.0-or-later
"""ORDER-EMPTY: the automatic fill reads and thinks without holding Anki.

After every Generate it looked through the whole library with the Anki-write lock held, mostly to fill nothing, while
the re-order and Connect waited. Now it takes the lock only to write — so these tests change Anki while it thinks and
prove that nothing planned from what was there before is written over what is there now.
"""
import threading
from unittest import mock

import pytest

from app import anki_connect, locks
from modules.junban import ankiconnect, backfill, first_touch, undo
from modules.junban.tests import test_backfill as tb
from modules.junban.tests.test_reposition import _patched

CASES = [("ja", "探検", "たんけん", "囲む", "かこむ"), ("zh", "学习", "xuéxí", "环境", "huánjìng")]
DONE = "<div>〜に 34%</div>"


class _Thinks(tb._Session):
    """A session whose long look (`prepare`) runs `meanwhile` — what happens in Anki while the fill thinks."""

    def __init__(self, language, meanwhile=None, finds=True):
        super().__init__()
        self.language, self.meanwhile, self.finds, self.looks = language, meanwhile, finds, 0

    def prepare(self, fill, notes, status=None, young=()):
        self.looks += 1
        if self.meanwhile is not None:
            self.meanwhile()

    def value(self, fill, note, field):
        return (DONE, None) if self.finds else ("", "no sentence")


def _settings(language, **over):
    return tb._settings(**{"target_language": language, "junban_backfill_deck": "TheBank",
                           "junban_backfill_note_languages": {"Lapis": language}, **over})


def _run(fake, session, **kwargs):
    with _patched(fake), mock.patch.object(backfill, "Session", lambda settings: session):
        return backfill.run_auto(_settings(session.language), **kwargs)


def _cards(case):
    _language, one, one_reading, two, two_reading = case
    return tb._fake(tb._lapis(0, one, one_reading), tb._lapis(1, two, two_reading))


@pytest.mark.parametrize("case", CASES, ids=["ja", "zh"])
def test_a_fill_with_nothing_to_write_never_holds_anki(case):
    fake, session = _cards(case), _Thinks(case[0], finds=False)
    with mock.patch.object(anki_connect, "writer", side_effect=AssertionError("Anki was held")):
        report = _run(fake, session)
    assert report["ok"] and report["message"] == "Nothing to fill." and session.looks == 1
    assert not fake.note_writes and undo.load(case[0], kind="backfill") is None


@pytest.mark.parametrize("case", CASES, ids=["ja", "zh"])
def test_another_writer_moves_a_card_while_it_thinks_and_the_card_stays_there(case):
    # The re-order (and Connect) get Anki at once; the fill then writes its field and never a position.
    fake, moved = _cards(case), []

    def reorder():
        assert locks.held_in_process(anki_connect.WRITER_LOCK) is None
        with anki_connect.writer("順 reorder", wait=0.0):
            moved.extend(ankiconnect.set_due(tb.URL, [(tb.FIRST_CARD, 7), (tb.FIRST_CARD + 1, 3)])[0])
    report = _run(fake, _Thinks(case[0], reorder))
    assert sorted(moved) == [tb.FIRST_CARD, tb.FIRST_CARD + 1]
    assert report["ok"] and sorted(report["written"]) == [tb.FIRST_NOTE, tb.FIRST_NOTE + 1]
    assert [fake.cards[c]["due"] for c in (tb.FIRST_CARD, tb.FIRST_CARD + 1)] == [7, 3]
    assert len(fake.writes) == 2


@pytest.mark.parametrize("case", CASES, ids=["ja", "zh"])
def test_a_card_made_while_it_thinks_is_left_alone_now_and_filled_by_the_next_run(case, tmp_path):
    # Connect mines an episode just marked pre-studied meanwhile: its card was never in the plan. The window's next
    # focus must see that something moved (`auto.moment`, read before the run), or the card stays empty for an hour.
    from modules.junban import auto
    fake = _cards(case)
    made = tb._lapis(2, *{"ja": ("眼鏡", "めがね"), "zh": ("眼镜", "yǎnjìng")}[case[0]])
    settings = _settings(case[0], junban_deck="TheBank")

    def moment():
        new = sorted(c for c, card in fake.cards.items() if card["type"] == 0)      # (its query names no note type)
        with _patched(fake), mock.patch.object(fake, "_find_new_cards", lambda _query: new), mock.patch(
                "modules.junban.reposition.order_csv_path", lambda s: str(tmp_path / "none.csv")):
            return auto.moment(settings)

    def connect():
        with anki_connect.writer("Connect's mine step", wait=0.0):
            fake.notes[made[0]["noteId"]], fake.cards[made[1]["cardId"]] = made
    before = moment()
    report = _run(fake, _Thinks(case[0], connect))
    assert report["ok"] and sorted(report["written"]) == [tb.FIRST_NOTE, tb.FIRST_NOTE + 1] and not report["skipped"]
    assert fake.notes[made[0]["noteId"]]["fields"]["Patterns"]["value"] == ""
    assert before is not None and moment() != before
    report = _run(fake, _Thinks(case[0]))
    assert report["ok"] and report["written"] == [made[0]["noteId"]]
    assert fake.notes[made[0]["noteId"]]["fields"]["Patterns"]["value"] == DONE


def _swap_line(fake):
    fake.notes[tb.FIRST_NOTE]["fields"]["Sentence"]["value"] = "別の行だ。"


def _own_text(fake):
    fake.notes[tb.FIRST_NOTE]["fields"]["Patterns"]["value"] = "mine"


def _new_word(fake):
    fake.notes[tb.FIRST_NOTE]["fields"]["Expression"]["value"] = "大切"


def _study(fake):
    fake.cards[tb.FIRST_CARD].update(type=1, queue=1)


def _other_deck(fake):
    fake.cards[tb.FIRST_CARD]["deckName"] = "Elsewhere"


def _delete(fake):
    del fake.notes[tb.FIRST_NOTE], fake.cards[tb.FIRST_CARD]


@pytest.mark.parametrize("case", CASES, ids=["ja", "zh"])
@pytest.mark.parametrize("change", [_swap_line, _own_text, _new_word, _study, _other_deck, _delete])
def test_a_card_changed_while_it_thinks_is_left_alone(case, change):
    fake = _cards(case)
    report = _run(fake, _Thinks(case[0], lambda: change(fake)))
    assert report["ok"] and report["written"] == [tb.FIRST_NOTE + 1] and report["skipped"] == 1
    assert [note_id for note_id, _values in fake.note_writes] == [tb.FIRST_NOTE + 1]
    assert list(undo.load(case[0], kind="backfill")["fields"]) == [str(tb.FIRST_NOTE + 1)], "only what it wrote"


@pytest.mark.parametrize("case", CASES, ids=["ja", "zh"])
def test_a_review_begun_while_it_thinks_stops_it(case):
    fake = _cards(case)
    report = _run(fake, _Thinks(case[0], lambda: setattr(fake, "reviewing", True)))
    assert report["busy"] and not fake.note_writes     # "busy": quietly not now, the next trigger tries again


@pytest.mark.parametrize("case", CASES, ids=["ja", "zh"])
def test_fields_put_back_while_it_thinks_stay_put_back(case, monkeypatch):
    fake, lines = _cards(case), []
    monkeypatch.setattr(first_touch, "journal", lambda language: list(lines))
    report = _run(fake, _Thinks(case[0], lambda: lines.append(
        {"kind": "put_back", "fields": 2, "field_decks": ["TheBank"]})))
    assert not report["ok"] and not fake.note_writes


def test_it_waits_for_the_writer_it_meets_and_then_writes():
    fake, go, met = _cards(CASES[0]), threading.Event(), threading.Event()

    def other():
        with anki_connect.writer("Connect's mine step"):
            met.set()
            go.wait(20)
    thread = threading.Thread(target=other)

    def begin():
        thread.start()
        assert met.wait(20)
    report = _run(fake, _Thinks("ja", begin), on_wait=lambda holder: go.set())
    thread.join(20)
    assert report["ok"] and len(report["written"]) == 2


def test_a_writer_that_keeps_anki_leaves_it_for_the_next_time():
    fake, go, met = _cards(CASES[0]), threading.Event(), threading.Event()

    def other():
        with anki_connect.writer("Connect's mine step"):
            met.set()
            go.wait(20)
    thread = threading.Thread(target=other)

    def begin():
        thread.start()
        assert met.wait(20)
    report = _run(fake, _Thinks("ja", begin), wait=0.0)
    go.set()
    thread.join(20)
    assert report["busy"] and not fake.note_writes


def test_an_earlier_fill_cut_short_is_said_before_any_long_look():
    fake, session = _cards(CASES[0]), _Thinks("ja")
    undo.save([], ["TheBank"], language="ja", fields={tb.FIRST_NOTE: {"Patterns": {"before": "", "after": "x"}}},
              kind="backfill")
    report = _run(fake, session)
    assert not report["ok"] and "did not finish" in report["problems"][0] and not session.looks


@pytest.mark.parametrize("language", ["ja", "zh"])
@pytest.mark.parametrize("ends", [True, False], ids=["it ends", "it goes on"])
def test_connects_own_fill_under_way_is_waited_for_and_never_read_as_one_cut_short(language, ends):
    # why: its undo file stands unfinished while it writes. Read without Anki held, that said *An automatic fill did
    # not finish. Press Restore first*: a Restore would have taken good fields off
    case = next(c for c in CASES if c[0] == language)
    fake, go, met = _cards(case), threading.Event(), threading.Event()
    fields = {tb.FIRST_NOTE + 50: {"Patterns": {"before": "", "after": "x"}}}

    def connect():
        with anki_connect.writer("Connect's mine step"):
            undo.save([], ["TheBank"], language=language, fields=fields, kind="backfill", run_id="connect-7")
            met.set()
            go.wait(20)
            undo.mark_complete(language, kind="backfill", run_id="connect-7")
    thread = threading.Thread(target=connect)
    thread.start()
    assert met.wait(20)
    try:
        report = _run(fake, _Thinks(language), **({"on_wait": lambda holder: go.set()} if ends else {"wait": 0.0}))
    finally:
        go.set()
        thread.join(20)
    if ends:
        assert report["ok"] and sorted(report["written"]) == [tb.FIRST_NOTE, tb.FIRST_NOTE + 1]
    else:
        assert report["busy"] and not report.get("unfinished") and not fake.note_writes    # "busy": said to nobody


@pytest.mark.parametrize("language", ["ja", "zh"])
def test_one_of_connects_fills_cut_short_is_still_said(language):
    undo.save([], ["TheBank"], language=language, fields={tb.FIRST_NOTE: {"Patterns": {"before": "", "after": "x"}}},
              kind="backfill", run_id="connect-8")
    session = _Thinks(language)
    report = _run(_cards(next(c for c in CASES if c[0] == language)), session)
    assert not report["ok"] and report["unfinished"] == "connect-8" and not report.get("busy") and not session.looks
