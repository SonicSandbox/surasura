"""JOURNEY-PENDING: a line asked on the journey (⇄ on a carded word, *Add now* on one without) shows that it waits for
its card, and keeps showing it — the page reads its asks back from the door (`state`'s `swaps`,
`door_routes.swaps_state`), which reads Swap's own record (`swap.journey_asks`: the ledger's `swaps` rows, the job
Connect made for each), never a second store.

What each test holds still, through the door's HTTP as the page calls it:
  - an ask is read back under the key the page sent (`page_line`), even where the door turned that key into a time
    (a line the page gave none: SWAP-TIME) — so the page finds the very line it marked;
  - it says where it is: pending (asked; its job waiting — in Connect's own words, *No video*, *Anki closed*),
    running (Connect making its card now), waits (no line can make it: Needs you's reason, in Needs you's words), made
    (since the page's render, from the line pressed: the page shows it as its card's);
  - made before the render (the render shows its card itself), made from another line, dropped or undone: none;
  - `only` reads just the readers asked (the page's look while one waits reads `swaps` alone); no ledger: none.

What a wrong answer costs: a learner who asked for a card and can't tell they did (the report this lane answers), a
mark on a line they didn't press, one that never turns to the card, or a mark that stays after the ask was undone.
Real Japanese (.ass) and Chinese (.srt) subtitles from tests/Test Resources; the library store, the ledger and the door
are real; Anki is Kantan-SL's fake.
"""
import time

import pytest

from app import cues
from app.connect import door_routes, ledger as ledger_mod, runner, swap
from app.services import journey_door, needs
from tests.connect.test_kantan_sl_swap import CASES, _make_the_job, _row, ledger  # noqa: F401  (`ledger`: the fixture)
from tests.connect.test_swap_time import (_cue, _library, _page_body, _page_line, _post, _queued_job, _settings,  # noqa: F401
                                          opened)


def _asks(d, lang, since=None):
    got = _post(d, "state", lang, {"since": since, "only": ["swaps"]})
    assert got.get("ok"), got
    return got


@pytest.mark.parametrize("lang", ["ja", "zh"])
@pytest.mark.parametrize("route", ["swap/queue", "card/make"])
def test_an_asked_line_reads_back_pending_then_its_jobs_wait_then_running_then_made_under_the_pages_own_key(
        tmp_path, ledger, lang, opened, route, monkeypatch):
    # why: the learner's report — "I can't tell that I asked it to": the line pressed must read back as waiting, under
    # the key the page holds for it (with the audio switch off the page gave it no time, and the door asked Swap by
    # the time it found), through each step to its card
    word, _old, other = CASES[lang]
    item, rel, abs_path = _library(lang, video=False)
    cue = _cue(lang, other)
    text, at, src = _page_line(tmp_path, lang, word, rel, abs_path, cue.text)
    body = _page_body(word, text, at, src)
    assert body["line_id"].startswith("p")          # the page's own key: the door asks Swap by the line's time
    monkeypatch.setattr(door_routes, "_connect_running", lambda: False)
    got = _post(opened, route, lang, body)
    assert got.get("ok"), got
    assert _row(ledger, got["id"])["line_id"] == swap.line_id(item, cues.seconds(cue.start))
    state = _asks(opened, lang)
    assert set(state) == {"ok", "at", "swaps"}       # `only`: no other reader read
    assert state["swaps"] == [{"id": got["id"], "word": word, "line": body["line_id"], "state": "pending",
                               "why": door_routes.ASK_NEXT_START, "retry": True}]   # 19c: a press again goes through
    monkeypatch.setattr(door_routes, "_connect_running", lambda: True)
    soon = _asks(opened, lang)["swaps"][0]
    assert soon["why"] == door_routes.ASK_SOON and "retry" not in soon, "Connect running: a press again stays one ask"
    # Swap's look: Connect's job for it; its video isn't here, so the job waits on *No video* — said in its words
    row, job = _queued_job(ledger, lang, got)
    with pytest.raises(runner.Wait) as w:
        runner._pick(runner.Steps(_settings()), ledger, lang, job)
    runner._wait(ledger, job, w.value, {"waiting": {}})
    (ask,) = _asks(opened, lang)["swaps"]
    assert (ask["state"], ask["why"]) == ("pending", door_routes.ASK_WAITING.format(runner.NO_VIDEO))
    assert "retry" not in ask, "a job waiting on its own reason: a press again can't help it"
    # its video found, Connect at it: running
    ledger.set_state(job["id"], "mining")
    (ask,) = _asks(opened, lang)["swaps"]
    assert (ask["state"], ask["why"], ask["line"]) == ("running", door_routes.ASK_MAKING, body["line_id"])
    monkeypatch.setattr(door_routes, "_connect_running", lambda: False)      # a job left mid-step by a Connect gone
    left = _asks(opened, lang)["swaps"][0]
    assert (left["state"], left["why"], left.get("retry")) == ("pending", door_routes.ASK_NEXT_START, True)
    # made from the line pressed: the page shows it as its card's — until a render newer than it shows the card itself
    _make_the_job(ledger, row)
    swap.look(runner.Steps(_settings()), ledger, lang, anki=_anki(), files=5)
    assert _row(ledger, got["id"])["state"] == swap.MADE
    rendered = time.time_ns() // 1_000_000 - 120_000     # a render two minutes before it was made
    (ask,) = _asks(opened, lang, since=rendered)["swaps"]
    assert (ask["state"], ask["line"]) == ("made", body["line_id"])
    assert _asks(opened, lang, since=rendered + 240_000)["swaps"] == []


def _anki():
    from tests.connect.test_kantan_sl_swap import Anki
    return Anki()


@pytest.mark.parametrize("lang", ["ja", "zh"])
def test_a_waiting_swap_reads_back_needs_yous_reason_and_a_dropped_undone_or_elsewhere_made_one_none(
        ledger, lang, monkeypatch):
    # why: "a reason when it can't be" must be the one Needs you gives (never a second wording), and an ask that is
    # over without a card from that line must take its mark away
    word, _old, other = CASES[lang]
    monkeypatch.setattr(swap, "word_state", lambda *a, **k: None)          # neither Known nor Ignored
    ids = {}
    for name, line_id in (("waits", "7:1000"), ("dropped", "7:2000"), ("undone", "7:3000"), ("elsewhere", "7:4000"),
                          ("made", "b9"), ("loop", None)):
        ids[name] = swap.make_card(lang, f"{word}{name}", line_id=line_id, ledger=ledger, wake=False,
                                   by=swap.BY_JOURNEY if name != "loop" else swap.BY_SWAP,
                                   page_line=f"p{name}" if name != "made" else None)["id"]
    swap._set(ledger, ids["waits"], state=swap.WAITS, why=swap.TRIED)
    swap._set(ledger, ids["dropped"], state=swap.DROPPED, why="known")
    swap._set(ledger, ids["undone"], state=swap.UNDONE)
    swap._set(ledger, ids["elsewhere"], state=swap.MADE, item_id=8)        # the pressed line gone: another file's
    swap._set(ledger, ids["made"], state=swap.MADE, item_id=9)             # a book's line (`b<item>`): its item
    out = door_routes.swaps_state(lang, None, journey_door.App())
    assert "retry" not in out[0], "it comes up by itself: a press again stays one ask"
    swap._set(ledger, ids["waits"], why=swap.NO_DEFINITION)
    assert door_routes.swaps_state(lang, None, journey_door.App())[0]["retry"], "only a press asks for it again"
    swap._set(ledger, ids["waits"], why=swap.TRIED)
    assert [(a["word"], a["line"], a["state"]) for a in out] == [
        (f"{word}waits", "pwaits", "waits"), (f"{word}made", "b9", "made")]   # an ask from before: its own line id
    assert out[0]["why"] == door_routes.ASK_NONE.format(needs.STRINGS["swap_why"]["tried"])
    assert needs._swap_wait_why(swap.TRIED) in out[0]["why"]
    # a render stamp past any date the ledger can hold (the page's `since` is any whole ms below 2**53): none made since,
    # never an error that would leave every ask out
    far = door_routes.swaps_state(lang, (2 ** 53 - 1) * 1_000_000, journey_door.App())
    assert [(a["word"], a["state"]) for a in far] == [(f"{word}waits", "waits")]
    other_lang = "zh" if lang == "ja" else "ja"
    assert door_routes.swaps_state(other_lang, None, journey_door.App()) == []      # one language's asks (D31)


@pytest.mark.parametrize("lang", ["ja", "zh"])
def test_a_renamed_ask_reads_back_by_the_word_the_page_sent(ledger, lang, monkeypatch):
    # why: Swap may ask by another key than the card's spelling (SWAP-FIX: 塊 -> 固まり); the page knows the word it
    # pressed, so the record's `card_word` is what it is read back by
    monkeypatch.setattr(swap, "word_state", lambda *a, **k: None)
    word = CASES[lang][0]
    got = swap.make_card(lang, word, line_id="7:1000", ledger=ledger, wake=False, by=swap.BY_JOURNEY, page_line="7:1000")
    swap._set(ledger, got["id"], word=word + "の", card_word=word)
    assert [a["word"] for a in door_routes.swaps_state(lang, None, journey_door.App())] == [word]


def test_no_ledger_reads_no_asks_and_state_without_only_reads_every_reader(tmp_path, monkeypatch):
    # why: a first start (no ledger yet) answers "nothing asked", never an error the page would read as "unknown";
    # `only` is a filter the page asks for, never the default
    monkeypatch.setattr(ledger_mod, "path", lambda: str(tmp_path / "none" / "ledger.sqlite"))
    assert swap.journey_asks("ja") == []
    assert door_routes.swaps_state("ja", None, journey_door.App()) == []
    assert journey_door.resolve(journey_door.READERS["swaps"]) is door_routes.swaps_state
    seen = []
    monkeypatch.setattr(journey_door, "READERS", {"a": ("x", "a"), "b": ("x", "b")})
    monkeypatch.setattr(journey_door, "resolve", lambda spec: lambda lang, since, app: seen.append(spec[1]) or spec[1])
    assert journey_door.state({"lang": "ja"}, journey_door.App()) | {"at": 0} == {"at": 0, "a": "a", "b": "b"}
    assert journey_door.state({"lang": "ja", "only": ["b", 3]}, journey_door.App()) | {"at": 0} == {"at": 0, "b": "b"}
    assert seen == ["a", "b", "b"]
