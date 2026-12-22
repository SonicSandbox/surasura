# SPDX-License-Identifier: GPL-3.0-or-later
"""Every word's pitch colour through Backfill and Connect's fill (`junban_sentence_pitch`: "sentence").

The cause it answers: whoever writes SentenceFurigana first wins, and a card that got plain readings (AJT asleep as it
was added, or a swap that emptied the field) showed one word's colour, or none, for good.

What this file guards, most costly first:
  * a filled field only gains colours, whatever is ticked (*Every field* too), checked again right before the write;
  * an old card changes only on the press, a studied one by itself only when a swap gave it a new sentence;
  * Restore takes the colours off, but never from a card edited since;
  * on "word" (the default) nothing is written that wasn't before.

The fake Anki is `test_reading_fills.py`'s; the learner's Kanjium copy is a few lines in a temp folder.
"""
import copy as copying

import pytest

from modules.junban import backfill, sentence_pitch
from modules.junban.tests.test_backfill import _patched, _settings
from modules.junban.tests.test_reading_fills import AJT, FIRST_NOTE, LINES, URL, _fake, _note, _Session

SHOP = "この<b>店</b>、すごく気に入ったよ。"
SHOP_READ = "この<b>店[みせ]</b>、すごく 気[き]に 入[はい]ったよ。"
MATCH = LINES[5].replace("試合", "<b>試合</b>")            # 試合に勝って、大手を振って帰れますね。
FEST = "<b>文化祭</b>まで、あと三日しかないよ。"
RUN = "backfill-20261222-120000-000"


@pytest.fixture(autouse=True)
def miner(tmp_path, monkeypatch):
    """Anki Miner's folder is the test's own: never this PC's Kanjium copy."""
    monkeypatch.setenv("ANKI_MINER_HOME", str(tmp_path / "miner"))
    return tmp_path / "miner"


def _copy(miner, data):
    path = miner / "pitch" / "kanjium-pitch" / "source.txt"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)


def _on(**over):
    return _settings(**{"junban_backfill_fills": ["furigana", "pitch"], "junban_sentence_pitch": "sentence", **over})


def _plan(fake, settings, session=None, auto=False):
    with _patched(fake):
        scope = backfill.gather(URL, settings)
    return backfill.plan(scope, session or _Session(), settings, auto=auto)


def _field(fake, index, name="SentenceFurigana"):
    return fake.notes[FIRST_NOTE + index]["fields"][name]["value"]


def _named(fake, notes, settings=None, session=None, **more):
    with _patched(fake):
        return backfill.run_named(settings or _on(), session or _Session(), [n[0]["noteId"] for n in notes],
                                  run_id=RUN, **more)


def _coloured(value, kana):
    return f'pitch="{kana}"' in value


# --- cards Connect makes ------------------------------------------------------------------------------------------- #
def test_a_new_card_gets_readings_and_colours_in_one_write_and_a_plain_one_its_colours():
    bare = _note(0, "試合", "しあい", MATCH)
    plain = _note(1, "店", "みせ", SHOP, furigana=SHOP_READ, pitch="2")
    fake = _fake(bare, plain)
    report = _named(fake, [bare, plain])
    assert report["ok"] and sorted(report["filled"]) == [FIRST_NOTE, FIRST_NOTE + 1], report
    first, second = _field(fake, 0), _field(fake, 1)
    assert _coloured(first, "シアイ:heiban") and _coloured(first, "カツ:atamadaka") and "帰[かえ]れます" in first
    assert first.startswith('<b><span class="ajt__word_info"') and _field(fake, 0, "PitchPosition") == "0"
    assert sentence_pitch.adds_only(SHOP_READ, second) and _coloured(second, "ミセ:odaka"), second
    with _patched(fake):
        assert backfill.restore_run(_on(), RUN)["ok"]
    assert _field(fake, 0) == "" and _field(fake, 1) == SHOP_READ


def test_the_bold_word_wears_the_pitch_this_very_run_gives_the_card():
    """頭が痛い, a set phrase: PitchPosition empty, filled in this run with its first word's (nakadaka) — the sentence's
    bold words wear it too. A card whose PitchPosition stays empty (a name) keeps the dictionary's for the rest."""
    phrase = _note(0, "頭が痛い", "あたまがいたい", "ウッ、<b>頭が痛い</b>……")
    name = _note(1, "立川", "たちかわ", "<b>立川</b>は駅の近くだ。")
    fake = _fake(phrase, name)
    _named(fake, [phrase, name])
    assert _field(fake, 0, "PitchCategories") == "nakadaka"
    assert _field(fake, 0).count("#eb8500") == 2, _field(fake, 0)
    assert _field(fake, 1, "PitchPosition") == "" and "<b>立川[たちかわ]</b>" in _field(fake, 1)
    assert _coloured(_field(fake, 1), "エキ:atamadaka")


def test_a_swapped_studied_card_gets_its_new_sentence_in_colour():
    """An in-place swap empties the field (the old line's colours never stay under a new line): readings and colours
    in one write, studied and known or not. A studied card beside it that wasn't swapped is left."""
    swapped = _note(0, "試合", "しあい", MATCH, pitch="0", studied=True)
    other = _note(1, "店", "みせ", SHOP, furigana=SHOP_READ, pitch="2", studied=True)
    refilled = _note(2, "店", "みせ", SHOP, furigana=SHOP_READ, pitch="2", studied=True)      # plain readings there already
    fake, session = _fake(swapped, other, refilled), _Session()
    session.is_known = lambda word, sentence=None: True
    report = _named(fake, [swapped, other, refilled], session=session,
                    rewritten=[swapped[0]["noteId"], refilled[0]["noteId"]])
    assert sorted(report["filled"]) == [FIRST_NOTE, FIRST_NOTE + 2]
    assert _coloured(_field(fake, 0), "シアイ:heiban") and _coloured(_field(fake, 2), "ミセ:odaka")
    assert _field(fake, 1) == SHOP_READ


def test_connect_colours_nothing_with_pitch_pressed_out():
    """Connect always fills readings and the word's pitch; the sentence's colours are the chip's own choice."""
    bare = _note(0, "試合", "しあい", MATCH)
    fake = _fake(bare)
    _named(fake, [bare], settings=_on(junban_backfill_fills=["patterns"]))
    assert "span" not in _field(fake, 0) and _field(fake, 0).startswith("<b>試合[しあい]</b>")


# --- the press ----------------------------------------------------------------------------------------------------- #
def test_the_press_shows_old_cards_first_fills_them_and_restore_puts_back_all_but_an_edited_one():
    old = [_note(i, "店", "みせ", SHOP, furigana=SHOP_READ, pitch="2", studied=True) for i in range(3)]
    fake, settings, session = _fake(*old), _on(), _Session()
    planned = _plan(fake, settings, session)
    assert planned["by_fill"] == {"furigana": {"colour": 3}, "pitch": {"filled": 3}}
    assert backfill.summary(planned) == "Fill 3 notes" and backfill.skipped(planned["counts"]) == [("already filled", 3)]
    for change in planned["edits"].values():
        assert change["SentenceFurigana"]["before"] == SHOP_READ
        assert sentence_pitch.adds_only(SHOP_READ, change["SentenceFurigana"]["after"])
    assert _field(fake, 0) == SHOP_READ, "a preview writes nothing"
    fake.notes[FIRST_NOTE + 2]["fields"]["SentenceFurigana"]["value"] = SHOP_READ + "！"          # changed since the preview
    with _patched(fake):
        report = backfill.run(settings, session, planned)
        assert report["ok"] and len(report["written"]) == 2 and report["skipped"] == 1, report
        assert _field(fake, 2) == SHOP_READ + "！"
        edited = _field(fake, 1) + "♪"
        fake.notes[FIRST_NOTE + 1]["fields"]["SentenceFurigana"]["value"] = edited
        back = backfill.restore(settings)
    assert back["ok"] and _field(fake, 0) == SHOP_READ and _field(fake, 1) == edited
    assert _plan(fake, settings, session)["edits"].keys() == {FIRST_NOTE, FIRST_NOTE + 2}, "a coloured card: nothing more"


def test_with_readings_out_an_empty_field_stays_empty_and_a_filled_one_gains_colours():
    empty = _note(0, "試合", "しあい", MATCH, pitch="0")
    plain = _note(1, "店", "みせ", SHOP, furigana=SHOP_READ, pitch="2")
    planned = _plan(_fake(empty, plain), _on(junban_backfill_fills=["pitch"]))
    assert list(planned["edits"]) == [FIRST_NOTE + 1]
    assert planned["by_fill"] == {"pitch": {"filled": 2}, "furigana": {"colour": 1}}


def test_every_field_ticked_still_only_adds():
    ajt = _note(0, "店", "みせ", SHOP, furigana=f"この<b>{AJT}</b>、すごく 気[き]に 入[はい]ったよ。", pitch="2", studied=True)
    planned = _plan(_fake(ajt), _on(junban_backfill_replace=True))
    change = planned["edits"][FIRST_NOTE]
    assert list(change) == ["SentenceFurigana"] and planned["counts"] == {"colour": 1, "filled": 1}
    assert sentence_pitch.adds_only(change["SentenceFurigana"]["before"], change["SentenceFurigana"]["after"])


def test_by_itself_never_touches_a_studied_card_or_a_known_words():
    new = _note(0, "店", "みせ", SHOP, furigana=SHOP_READ, pitch="2")
    studied = _note(1, "店", "みせ", SHOP, furigana=SHOP_READ, pitch="2", studied=True)
    settings = _on(junban_backfill_cards="new")
    assert list(_plan(_fake(new, studied), settings, auto=True)["edits"]) == [FIRST_NOTE]
    session = _Session()
    session.is_known = lambda word, sentence=None: True
    assert _plan(_fake(new, studied), settings, session, auto=True)["edits"] == {}


def test_a_change_that_isnt_only_colours_is_never_written():
    """The last look before the write: a planned colour that would alter the field is left out, and said."""
    old = _note(0, "店", "みせ", SHOP, furigana=SHOP_READ, pitch="2", studied=True)
    fake, settings, session = _fake(old), _on(), _Session()
    planned = _plan(fake, settings, session)
    change = planned["edits"][FIRST_NOTE]["SentenceFurigana"]
    change["after"] = change["after"].replace("すごく", "")
    with _patched(fake):
        report = backfill.run(settings, session, planned)
    assert report["written"] == [] and report["skipped"] == 1 and _field(fake, 0) == SHOP_READ
    assert not fake_writes(fake)


def fake_writes(fake):
    return [call for call in getattr(fake, "calls", ()) if "updateNoteFields" in str(call)]


# --- nothing new where it isn't chosen ------------------------------------------------------------------------------ #
@pytest.mark.parametrize("value", ["word", None, "", True, "every"])
def test_on_word_the_plan_is_the_one_it_was(value):
    cards = [_note(0, "試合", "しあい", MATCH), _note(1, "店", "みせ", SHOP, furigana=SHOP_READ, pitch="2"),
             _note(2, "店", "みせ", SHOP, furigana=AJT, studied=True)]
    settings = _on(junban_sentence_pitch=value)
    without = {k: v for k, v in settings.items() if k != "junban_sentence_pitch"}
    got, was = _plan(_fake(*cards), settings), _plan(_fake(*copying.deepcopy(cards)), without)
    assert {k: got[k] for k in ("edits", "rows", "counts", "by_fill")} == {k: was[k] for k in ("edits", "rows", "counts", "by_fill")}
    assert "span" not in str(got["edits"]) and "colour" not in got["counts"]


def test_the_default_is_the_word_alone():
    from modules.junban import SETTINGS_DEFAULTS
    assert SETTINGS_DEFAULTS["junban_sentence_pitch"] == "word"


def test_a_chinese_session_is_never_coloured():
    pair = _note(0, "试合", "", "试合", furigana="试合")
    settings = _on(target_language="zh", junban_backfill_note_languages={"Lapis": "zh"})

    class Chinese(_Session):
        def __init__(self):
            super().__init__()
            self.language = "zh"
    planned = _plan(_fake(pair), settings, Chinese())
    assert planned["edits"] == {} and planned["counts"] == {"language": 2}
    assert Chinese().coloured("话[huà]", "", "", "") == "话[huà]"


# --- the learner's own Kanjium copy --------------------------------------------------------------------------------- #
def test_the_learners_copy_colours_a_compound_and_is_read_once(miner, monkeypatch):
    _copy(miner, "文化祭\tぶんかさい\t3\n三日\tみっか\t0\n".encode("utf-8"))
    from app import own_dicts
    reads, real = [], own_dicts.kanjium
    monkeypatch.setattr(own_dicts, "kanjium", lambda *a, **k: reads.append(1) or real(*a, **k))
    cards = [_note(i, "試合", "しあい", "<b>試合</b>は文化祭のあとだ。") for i in range(3)]
    planned = _plan(_fake(*cards), _on())
    assert all(_coloured(c["SentenceFurigana"]["after"], "ブンカサイ:nakadaka-3") for c in planned["edits"].values())
    assert len(reads) == 1
    own = _plan(_fake(_note(0, "文化祭", "ぶんかさい", FEST)), _on())["edits"][FIRST_NOTE]
    assert own["PitchPosition"]["after"].startswith("1") and _coloured(own["SentenceFurigana"]["after"],
                                                                       "ブンカサイ:atamadaka"), \
        "the card's own word: as its front has it (a compound takes its first word's), never the copy's"


@pytest.mark.parametrize("data", [None, b"", b"\xff\xfe\x00\x81garbage\n\t\t\n", "文化祭\n文化祭\tぶんかさい\n".encode("utf-8")],
                         ids=["none", "empty", "damaged", "cut-short"])
def test_no_copy_or_a_broken_one_leaves_the_shipped_data(miner, data):
    if data is not None:
        _copy(miner, data)
    after = _plan(_fake(_note(0, "文化祭", "ぶんかさい", FEST)), _on())["edits"][FIRST_NOTE]["SentenceFurigana"]["after"]
    assert "ブンカサイ" not in after and _coloured(after, "ナイ:atamadaka"), after
