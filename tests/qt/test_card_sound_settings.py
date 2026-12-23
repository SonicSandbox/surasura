"""Settings › Anki & mining › *Card sound*'s two presses (AUDIO-FILL, 3.0.21; Sonic § 106 decisions 9 + 10; PROVISIONAL
words): *Add sound* with its count beside it (`card_sound.counted`, the row Connect's pass kept, read on a worker),
the press running the real writer (`card_sound.press` → `act` → `sentence_audio.fill`) on a worker, then its toast
with *Undo*; *Remove all AI audio…* — the count first (nothing written), then the sheet (No by default, painted as a
danger, the AI voice's still-on line while it is on), the removal on a worker, a toast whose *Undo* puts the clips
back. Japanese and Chinese for *Add sound* (real sound needs no AI voice); *Remove all AI audio* is Japanese only (the
voice reads only Japanese).

Stand-ins only where the world outside the app is: Anki (the writer's fake), Anki Miner's field mapping, the cut, the
plan of each card's line (AUDIO-FIND's own suite), the window's toast (a recorder with its *Undo*).

What a wrong answer would cost: a row that writes on the window's thread (a freeze while clips are cut); a removal
before the yes, or with Yes under Enter; the learner's own audio taken; an Undo that says sound went when it came back.
"""
import threading

import pytest

pytest.importorskip("PyQt6")

from app.connect import card_sound as cs, sentence_audio as sa, sound_source
from app.connect.ledger import Ledger
from app.qt.settings_tools import open_tool
from app.qt import settings_catalog as catalog
from app.qt import settings_strings as S
from app.qt import strings
from tests.connect.test_add_audio import MAPPING
from tests.connect.test_card_sound import Anki, _clip
from tests.qt.conftest import wait_until

LINES = {"ja": {1700000000601: ("今日は朝から雨が降っている。", "雨"), 1700000000602: ("駅まで歩いて十分かかる。", "駅")},
         "zh": {1700000000601: ("今天早上一直在下雨。", "下雨"), 1700000000602: ("走到车站要十分钟。", "车站")}}
OWN = 1700000000609                                   # the learner's own audio: never touched


class Toasts:
    """The window's toast: its line and its *Undo* kept, the Undo pressed by the test."""

    def __init__(self):
        self.shown = []

    def show(self, text, undo=None, **_):
        self.shown.append((text, undo))


@pytest.fixture
def world(qapp, monkeypatch, tmp_path):
    from app.cli import verbs
    from app.connect import undo as undoing
    from tests.qt.test_settings_live import Fakes
    anki, main, cut, voice = Anki(), threading.main_thread(), [], [False]

    def plan(language, notes, mapping, steps, ledger_path=None):
        return {int(n["noteId"]): sound_source.Source(sound_source.LINE, 7, 0, 1000, f"7:{int(n['noteId'])}")
                for n in notes}

    def cut_line(language, line_id, settings, steps):
        cut.append(threading.current_thread() is not main)
        return _clip(tmp_path, "line-" + line_id.replace(":", "_") + ".mp3")
    monkeypatch.setattr(sound_source, "plan", plan)
    monkeypatch.setattr(cs, "Anki", lambda url: anki)
    monkeypatch.setattr(cs, "_mapping", lambda s, l: (str(tmp_path / "run"), MAPPING))
    monkeypatch.setattr(cs, "_cut_line", cut_line)
    monkeypatch.setattr(cs, "_voice_on", lambda s, l: voice[0])
    monkeypatch.setattr(cs, "_kick", lambda s: None)
    monkeypatch.setattr(cs, "_keep_dir", lambda: str(tmp_path / "kept"))
    monkeypatch.setattr(verbs, "require_set_up", lambda lang: None)
    monkeypatch.setattr(undoing, "owe_sync", lambda s: None)
    monkeypatch.delenv("SURASURA_NO_ANKI_SYNC", raising=False)
    return {"anki": anki, "cut": cut, "voice": voice, "fakes": Fakes(monkeypatch), "tmp": tmp_path}


def _page(world, language, toasts=True):
    from tests.qt.test_settings_live import make
    page, store, shell = make(world["fakes"], data={"connect_enabled": True}, language=language)
    page.fold("card")                                   # S2: the two rows are Card look's fold's
    if toasts:
        shell.toasts = Toasts()
    return page, store, shell


def _seed(world, language):
    anki = world["anki"]
    for n, (sentence, word) in LINES[language].items():
        anki.add(n, sentence, word)
    anki.add(OWN, LINES[language][1700000000601][0], "own", audio="[sound:mine.mp3]")
    with Ledger() as ledger:                            # Connect's pass kept the count (its own process)
        assert cs.recount(anki, ledger, language, MAPPING, None)["real"] == 2


def test_add_and_remove_sound_sit_together_in_card_looks_fold_filled_by_the_live_page():
    # why: S2 (the Settings revamp) put both rows in *How should your card look?*'s fold, side by side, with no header
    # inside the chapter (the fold is its only part); the AI voice's own row is a tool's (Tools, S3 / S14)
    rows = [r.id for r in catalog.ROWS]
    assert rows.index("card_sound_remove_ai") == rows.index("card_sound_add") + 1
    for row_id in ("card_sound_add", "card_sound_remove_ai"):
        row = catalog.ROW[row_id]
        assert (row.section, row.adv, row.group) == ("card", True, None)
        assert row.kind == "custom" and row.keys == ()
        assert catalog.FILLED_BY[row_id] == "app.qt.settings_live" and row.label and row.tip and row.help
    assert (catalog.ROW["ai_audio"].section, catalog.ROW["ai_audio"].group) == ("tools", "in_surasura")       # S2: r2's heading over it


@pytest.mark.parametrize("lang, found", [("ja", "all"), ("ja", "no voice"), ("zh", "all")])
def test_card_look_draws_no_header_and_its_fold_shows_add_sound_while_tools_holds_the_ai_voice(qapp, lang, found):
    # why (SETTINGS-PASS, then S2): the page once drew *Card sound* over each of three rows; in a chapter no group
    # header is drawn at all — *Add sound* shows in Card look's fold in both languages, the AI voice's row in Tools only
    # with its module in Japanese
    from PyQt6.QtWidgets import QLabel
    from tests.qt.test_settings_page import ALL_ON, EVERYTHING, make_page
    page, _store = make_page(ALL_ON, lang, found=EVERYTHING if found == "all" else EVERYTHING - {"modules.irodori"})
    slab = page.slabs["card"]
    assert not [w for w in slab.findChildren(QLabel) if w.objectName() == "settingsgroup" and w.isVisibleTo(page)]
    assert not page.rows["card_sound_add"].isVisibleTo(page), "in the fold until it opens"
    page.fold("card")
    assert wait_until(lambda: page.rows["card_sound_add"].isVisibleTo(page), 5)
    assert not page.rows["ai_audio"].isVisibleTo(page), "Tools' row stands on Tools' own screen only (S3)"
    open_tool(page, "ai_voice")                           # (S13: its rows in its tool's panel, opened)
    assert page.rows["ai_audio"].isVisibleTo(page) is (lang == "ja" and found == "all")


@pytest.mark.parametrize("lang", ["ja", "zh"])
def test_add_sound_shows_its_count_writes_on_a_worker_and_the_toasts_undo_takes_it_off(world, lang):
    # why: the row's count is Connect's (one ledger row, read off the window's thread); the press cuts and writes off
    # it too; the learner's own audio stays; the toast's Undo empties exactly what the press wrote
    _seed(world, lang)
    page, store, shell = _page(world, lang)
    parts = page.live.parts["card_sound_add"]
    door, count = parts["add"], parts["count"]
    assert door.text() == S.SOUND_ADD and door.toolTip() and count.toolTip()
    assert wait_until(lambda: count.isVisible() and count.text() == S.SOUND_COUNT.format(n=2), 5)
    door.click()
    toasts = shell.toasts
    assert wait_until(lambda: toasts.shown, 10)
    text, undo = toasts.shown[-1]
    assert text == strings.NEEDS_SOUND_ADDED.format(n=2) and undo is not None
    anki = world["anki"]
    assert world["cut"] == [True, True], "cut on a worker, never the window's thread"
    assert all(anki.value(n).startswith("[sound:surasura-sa-") for n in LINES[lang])
    assert anki.value(OWN) == "[sound:mine.mp3]", "the learner's own audio stays"
    assert wait_until(lambda: count.text() == S.SOUND_COUNT_NONE, 5), "the count read again after the press"
    undo()
    assert wait_until(lambda: all(anki.value(n) == "" for n in LINES[lang]), 10)
    assert wait_until(lambda: shell.bar_line.lines[-1:] == [strings.NEEDS_SOUND_UNDONE.format(n=2)], 5)
    assert anki.value(OWN) == "[sound:mine.mp3]" and store.calls == [], "the press writes no setting"


@pytest.mark.parametrize("got, line", [
    ({"real": 12, "ai": 30, "voice": True, "days": 3}, "12 cards can get sound now"),     # real sound first, always
    ({"real": 1, "ai": 0, "voice": False, "days": 3}, "1 card can get sound now"),
    ({"real": 0, "ai": 12, "voice": True, "days": 1}, "12 cards wait for the AI voice (a day before they're due)"),
    ({"real": 0, "ai": 1_204, "voice": True, "days": 3},
     "1,204 cards wait for the AI voice (3 days before they're due)"),
    ({"real": 0, "ai": 1, "voice": True, "days": 7}, "1 card waits for the AI voice (a week before it's due)"),
    ({"real": 0, "ai": 12, "voice": False, "days": 3}, S.SOUND_COUNT_NONE),   # voice off: nothing waits for it
    ({"real": 0, "ai": 0, "silent": 9, "voice": False, "days": 3}, S.SOUND_COUNT_NONE),   # zh: no AI voice
    ({"real": 0, "ai": 0, "voice": True, "days": 3}, S.SOUND_COUNT_NONE),
    (None, ""), ({}, ""),
])
def test_add_sounds_line_says_cards_wait_for_the_ai_voice_only_while_it_is_on(got, line):
    # why (SETTINGS-PASS; words PROVISIONAL): "Every card that can get sound has it" read as done while a dozen
    # soundless cards waited for the AI voice; with it on the line says how many and when (its *Made ahead for*)
    from app.qt.settings_live import sound_count_line
    assert sound_count_line(got) == line


def test_the_counts_hover_names_each_silent_card_and_why():
    # why (VOICE-CHECK; words PROVISIONAL): a card the voice misread, or a swap left silent, said nothing anywhere
    from app.qt.settings_live import sound_count_tip
    why = [{"word": "みすぼらしい", "why": "misread", "heard": "見素晴らしく見えた"}, {"word": "追いやる", "why": "ai", "heard": ""},
           {"word": "下雨", "why": "silent"}, {"word": "雨", "why": "a later version's"}]
    on = sound_count_tip({"voice": True, "why": why}).split("\n")
    assert on[0] == S.SOUND_COUNT_TIP and len(on) == 4
    assert "みすぼらしい" in on[1] and "見素晴らしく見えた" in on[1] and "waits" in on[2] and "下雨" in on[3]
    assert "off" in sound_count_tip({"voice": False, "why": why}).split("\n")[2]
    long = sound_count_tip({"voice": True, "why": [dict(why[0], heard="見素晴らしく見えた" * 20)]}).split("\n")[1]
    assert len(long) < 110 and "見素晴らしく見えた…" not in on[1] and "…" in long, "a whole paragraph heard: its start"
    assert sound_count_tip(None) == sound_count_tip({"voice": True}) == S.SOUND_COUNT_TIP


def test_read_sound_adds_the_voice_and_its_days_to_connects_count(world, monkeypatch):
    # why: the line's two new facts are read beside the count, on the same worker — never from a stale page
    from app.qt import settings_live as live
    monkeypatch.setattr(cs, "counted", lambda language: {"real": 0, "ai": 2, "silent": 0})
    world["voice"][0] = True
    assert live.read_sound("ja", {"card_sound_days": 7}) == {"real": 0, "ai": 2, "silent": 0, "voice": True, "days": 7}
    assert live.read_sound("ja", {"card_sound_days": "x"})["days"] == cs.DAYS_DEFAULT
    monkeypatch.setattr(cs, "counted", lambda language: None)
    assert live.read_sound("ja", {}) is None, "none kept yet: still nothing"


def test_the_page_says_cards_wait_for_the_ai_voice_and_follows_its_switch_and_days(world, monkeypatch):
    # why: the whole road — Connect's pass counts two cards with no real sound in Japanese (the AI voice's turn), the
    # page reads that count with the voice on; turning the voice off, or its days, reads the line again
    from tests.qt.test_settings_live import make
    monkeypatch.setattr(sound_source, "plan", lambda language, notes, mapping, steps, ledger_path=None: {
        int(n["noteId"]): sound_source.Source(sound_source.NONE, why=sound_source.AI) for n in notes})
    anki = world["anki"]
    for n, (sentence, word) in LINES["ja"].items():
        anki.add(n, sentence, word)
    with Ledger() as ledger:
        got = cs.recount(anki, ledger, "ja", MAPPING, None)
        assert (got["real"], got["ai"]) == (0, 2)
    world["voice"][0] = True
    page, store, _shell = make(world["fakes"], data={"connect_enabled": True, "card_sound_days": 1}, language="ja")
    page.fold("card")                                   # (S2: *Add sound* is Card look's fold's)
    count = page.live.parts["card_sound_add"]["count"]
    assert wait_until(lambda: count.isVisible() and count.text() == S.SOUND_WAIT_AI.format(n=2, ahead="a day"), 5)
    store.file["card_sound_days"] = 7
    page.live._written({"card_sound_days"})
    assert wait_until(lambda: count.text() == S.SOUND_WAIT_AI.format(n=2, ahead="a week"), 5)
    world["voice"][0] = False
    page.live._written({"enable_irodori"})
    assert wait_until(lambda: count.text() == S.SOUND_COUNT_NONE, 5)


def test_two_reads_landing_out_of_order_leave_the_latest_line(world, monkeypatch):
    # why (review, state): the pool may hand two reads back in either order — the voice turned on then off at once
    # must never leave "cards wait for the AI voice" showing from the first read
    from tests.qt.test_settings_live import make
    page, _store, _shell = make(world["fakes"], data={"connect_enabled": True}, language="ja")
    live = page.live
    asked = []
    monkeypatch.setattr(live, "_run", lambda fn, *args, then=None, failed=None: asked.append(then))
    live._read_sound()                                  # the voice on
    live._read_sound()                                  # then off
    first, second = asked
    second({"real": 0, "ai": 2, "voice": False, "days": 3})
    first({"real": 0, "ai": 2, "voice": True, "days": 3})          # the older answer lands last
    assert page.live.parts["card_sound_add"]["count"].text() == S.SOUND_COUNT_NONE


def test_no_count_kept_yet_shows_no_count_line(world):
    # why: before Connect's first pass there is no count: the row never shows a 0 it didn't count
    page, _store, _shell = _page(world, "ja")
    count = page.live.parts["card_sound_add"]["count"]
    wait_until(lambda: False, 0.3)
    assert not count.isVisible() and count.text() == ""


def _ai(world, tmp_path):
    """Two AI clips the writer put on (Iro-AA's tag) and the learner's own audio."""
    anki = world["anki"]
    for n, (sentence, word) in LINES["ja"].items():
        anki.add(n, sentence, word)
    anki.add(OWN, "猫が好きだ。", "猫", audio="[sound:mine.mp3]")
    with Ledger() as ledger:
        sa.fill(anki, ledger, {n: _clip(tmp_path, f"ai-{n}.mp3") for n in LINES["ja"]}, tag=cs.AI_TAG, by="ai-audio")
    return {n: anki.value(n) for n in LINES["ja"]}


def _sheet(page):
    assert wait_until(lambda: getattr(page.live, "remove_card", None) is not None
                      and page.live.remove_card.isVisible(), 5), "the sheet opens"
    return page.live.remove_card


@pytest.mark.parametrize("voice", [False, True])
def test_remove_all_ai_audio_counts_first_asks_then_removes_and_its_undo_puts_them_back(world, qapp, voice):
    # why: the count never writes; the sheet's default is No (Enter never removes) and says a voice still on makes the
    # clips again; the yes removes only the AI's clips, off the window's thread; the toast's Undo puts them back
    world["voice"][0] = voice
    was = _ai(world, world["tmp"])
    page, store, shell = _page(world, "ja")
    door = page.live.parts["card_sound_remove_ai"]["remove"]
    assert door.text() == S.SOUND_REMOVE and door.toolTip()
    door.click()
    card = _sheet(page)
    anki = world["anki"]
    assert all(anki.value(n) == was[n] for n in LINES["ja"]), "nothing removed before the yes"
    assert card.title.text() == S.SOUND_REMOVE_ASK.format(n=2)
    assert S.SOUND_REMOVE_BODY in card.body.text()
    assert (S.SOUND_REMOVE_VOICE_ON in card.body.text()) is voice
    assert card.yes.property("kind") == "danger" and card.yes.toolTip() and card.no.toolTip()
    assert qapp.focusWidget() is not card.yes, "No by default: Enter never removes"
    card.yes.click()
    toasts = shell.toasts
    assert wait_until(lambda: toasts.shown, 10)
    text, undo = toasts.shown[-1]
    assert text == S.SOUND_REMOVED.format(n=2) and undo is not None
    assert all(anki.value(n) == "" for n in LINES["ja"]) and anki.value(OWN) == "[sound:mine.mp3]"
    undo()
    assert wait_until(lambda: all(anki.value(n) == was[n] for n in LINES["ja"]), 10)
    assert wait_until(lambda: shell.bar_line.lines[-1:] == [S.SOUND_BACK.format(n=2)], 5), "its own words: back on"
    assert store.calls == []


def test_remove_with_no_ai_audio_says_so_and_opens_no_sheet(world):
    world["anki"].add(OWN, "猫が好きだ。", "猫", audio="[sound:mine.mp3]")
    page, _store, shell = _page(world, "ja")
    page.live.parts["card_sound_remove_ai"]["remove"].click()
    assert wait_until(lambda: shell.bar_line.lines[-1:] == [S.SOUND_REMOVE_NONE], 5)
    assert getattr(page.live, "remove_card", None) is None


def test_remove_is_japanese_only_and_both_rows_need_connect(world):
    # why: the AI voice reads only Japanese, so a Chinese library has no AI audio to remove; with Connect off there is
    # no Anki Miner field mapping to write through
    from tests.qt.test_settings_live import make
    # (every row is built; its `when` shows or hides it)
    page, _store, _shell = _page(world, "zh")
    assert wait_until(lambda: page.rows["card_sound_add"].isVisibleTo(page), 5)
    assert not page.rows["card_sound_remove_ai"].isVisibleTo(page)
    off, _s, _sh = make(world["fakes"], data={"connect_enabled": False}, language="ja")
    off.fold("card")
    assert not off.rows["card_sound_add"].isVisibleTo(off) and not off.rows["card_sound_remove_ai"].isVisibleTo(off)
