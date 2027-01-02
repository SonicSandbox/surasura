# SPDX-License-Identifier: GPL-3.0-or-later
"""PRESTUDY-ORDER (3.0.30): the cards of pre-studied episodes come first, in the study list's order, whatever was pressed.

What went wrong: a learner pre-studied four chapters in one evening and pressed a sentence for some of the words. Every
word got its card within a minute, but the pressed ones jumped the whole queue (`swap.asked_first`), and Anki's daily
limit let in only those: the round looked skipped. The older tests asked only where one pressed card stands. None
pre-studied two rounds, and none looked at what a day's limit lets through.

So these tests walk the whole way, Japanese and Chinese: the page's own routes mark each episode and send its words
(`episode/prestudied`, `episode/seen`), *Add now* asks through the door, Connect's look makes the card, Junban's run
writes Anki's order, and a day's limit smaller than one round is studied off the front, day after day:

- the pre-studied words come in the list's order, pressed or not, whichever episode was marked first (here the
  later-listed one was), and only then the words of episodes never pre-studied. Ordered by the marks, a show marked
  weeks ago but far down the list kept the list's first words waiting behind all of its cards;
- an episode marked while another is half studied takes its list place too;
- a press in an episode not marked yet still goes first, and takes its list place once the mark comes;
- un-marking an episode takes its words out again.

The library store, the ledger and the door are real; Anki is the Junban suite's fake collection.
"""
import os

import pytest

pytest.importorskip("modules.junban")

from app import library_store  # noqa: E402
from app.connect import swap  # noqa: E402
from app.services import prestudied  # noqa: E402
from modules.junban import auto, reposition  # noqa: E402
from modules.junban.tests.connect_scene import CONNECT_TAG, ConnectCollection, settings  # noqa: E402
from modules.junban.tests.test_reposition import (FIRST_CARD, FIRST_NOTE, _known, _patched, _results,  # noqa: E402
                                                  _settings)
from tests import cli_helpers as h  # noqa: E402
from tests import connect_helpers as c  # noqa: E402
from tests.connect.test_kantan_sl_swap import JA, ZH, Anki, _lists, ledger  # noqa: E402,F401  (`ledger`: the fixture)
from tests.connect.test_kyou_af_whole_path import _add_now, _look, _made  # noqa: E402

LIMIT = 3                   # Anki's new cards a day: fewer than one round's words
FILES = {"ja": [JA, "readings_sample.srt", "phrases_sample.srt"], "zh": [ZH, "utterances_sample.srt", "chinese_text_1.txt"]}
# (word, reading, the card's sentence), each list in the study list's own order. NEVER: an episode nobody pre-studied,
# its words first on the list. FIRST: the round pre-studied first, though the list has it last.
NEVER = {"ja": [("約束", "ヤクソク", "約束を守った。"), ("階段", "カイダン", "階段で転んだ。")],
         "zh": [("天气", "", "今天天气很好。"), ("练习", "", "他每天练习。")]}
SECOND = {"ja": [("散歩", "サンポ", "毎朝散歩に出かける。"), ("眼鏡", "メガネ", "新しい眼鏡を買った。"),
                 ("延長", "エンチョウ", "延長もできますよ"), ("美術館", "ビジュツカン", "美術館へ行った。")],
          "zh": [("关系", "", "他们的关系一直很好。"), ("头发", "", "她的头发很长。"), ("价格", "", "这个价格很合理"),
                 ("经济", "", "经济越来越好。")]}
FIRST = {"ja": [("冒険", "ボウケン", "冒険が始まった。"), ("図書館", "トショカン", "図書館で本を読んだ。"),
                ("老婆", "ロウバ", "老婆が笑った。"), ("借りる", "カリル", "ペンを借りてもいいですか")],
         "zh": [("发展", "", "这个城市发展得很快。"), ("学习", "", "我每天晚上学习中文。"), ("机会", "", "这是一个好机会。"),
                ("我们", "", "我们先点一碗牛肉面")]}
# pressed: the last word of the first round, the third of the second (each with the real line of the case's file)
PRESSED = {"ja": [("借りる", "ペンを借りてもいいですか"), ("延長", "延長もできますよ")],
           "zh": [("我们", "我们先点一碗牛肉面"), ("价格", "这个价格很合理")]}


@pytest.fixture(autouse=True)
def _junbans_own_folder(tmp_path, monkeypatch):
    """Junban's undo snapshots in a folder of this test's (as Junban's own suite isolates them)."""
    persistent = tmp_path / "persistent"
    persistent.mkdir()
    monkeypatch.setattr("app.path_utils.get_persistent_user_data_path", lambda: str(persistent), raising=False)


def _words(rows):
    return [row[0] for row in rows]


def _library(lang):
    """Three real files in NOW, Connect on -> their item ids (the case's file, with the lines pressed, first)."""
    h.seed_library(lang, files=[os.path.basename(f) for f in FILES[lang]], templates=False)
    h.write_settings(target_language=lang, connect_enabled=True)
    data_dir, user_files = c.dirs(lang)
    assert library_store.maintain(lang, data_dir, user_files, from_folders=True) == library_store.EXIT_DONE
    _lists(lang)
    with c.store(lang) as s:
        ids = s.ids("now")
        case = next(i for i in ids if os.path.basename(FILES[lang][0]) in s.item(i)["rel_path"])
    assert len(ids) == 3
    return [case] + [i for i in ids if i != case]


def _deck(lang):
    """The new cards Connect made, the last-listed at the front of Anki's queue, and the study list they follow."""
    listed = NEVER[lang] + SECOND[lang] + FIRST[lang]
    if lang == "ja":
        rows = [(n, word, word, 900 - 10 * k, 5) for n, part in enumerate((NEVER, SECOND, FIRST), 1)
                for k, (word, _r, _s) in enumerate(part["ja"])]
        _results(h.root(), progressive=rows, library={}, floor=1)
        _known(h.root(), ["毎朝", "本", "読む", "笑う", "ペン", "新しい", "買う", "行く", "出かける", "始まる"])
    else:
        folder = os.path.join(h.root(), "results")
        os.makedirs(folder, exist_ok=True)
        with open(os.path.join(folder, "priority_learning_list.csv"), "w", encoding="utf-8-sig") as f:
            f.write("Word,Orth,Reading,Tier\n" + "".join(f"{w},{w},,NOW\n" for w in _words(listed)))
    notes, cards = [], []
    for i, (word, _reading, sentence) in enumerate(reversed(listed)):
        notes.append({"noteId": FIRST_NOTE + i, "modelName": "Lapis", "tags": [CONNECT_TAG], "fields": {
            "Expression": {"value": word, "order": 0}, "Sentence": {"value": sentence, "order": 1},
            "FreqSort": {"value": "5000", "order": 2}, "MiscInfo": {"value": "", "order": 3}}})
        cards.append({"cardId": FIRST_CARD + i, "note": FIRST_NOTE + i, "due": 2800 + i, "type": 0, "queue": 0,
                      "deckName": "TheBank"})
    return ConnectCollection(cards, notes)


def _settings_for(lang, **over):
    return settings(**over) if lang == "ja" else _settings(target_language="zh", zh_script="s", connect_enabled=True)


def _reordered(fake, lang, **over):
    """The normal re-sort, written -> the words in the order Anki shows them."""
    with _patched(fake):
        report = reposition.run(_settings_for(lang, **over))
    assert report["ok"], report["problems"]
    return fake.queue_order()


def _prestudied(lang, item, rows, why="end"):
    """The page reaching the episode's end card: the mark, then the words it showed (`page.html`'s two posts)."""
    assert prestudied.door_route({"id": item, "on": True, "why": why, "lang": lang})["on"] is True
    assert prestudied.door_seen({"id": item, "keys": [[w, r] for w, r, _s in rows], "lang": lang})["seen"] == len(rows)


def _a_day(fake, lang, limit=LIMIT, **over):
    """One study day: the re-sort, then Anki's first `limit` new cards studied -> their words."""
    today = _reordered(fake, lang, **over)[:limit]
    for word in today:
        fake.card_of(word).update(type=2, queue=2, due=140)
    return today


def _press_and_make(ledger, lang, item, fake, word, line, anki):
    """*Add now* on the page, then Connect's look makes its card (the one already in the fake deck)."""
    row = _look(ledger, lang, anki, _add_now(lang, item, word, line))
    _made(ledger, lang, row, fake.card_of(word)["note"], anki)


@pytest.mark.parametrize("lang", ["ja", "zh"])
def test_pre_studied_episodes_come_day_by_day_in_the_lists_order_whichever_was_marked_first(ledger, lang):  # noqa: F811
    """The laptop's evening: two rounds, one word of each pressed, a limit of three. The episode marked last stands
    first on the list, so its words come first; the pressed ones in their places, the never pre-studied episode last."""
    case, second, _never = _library(lang)
    fake, anki = _deck(lang), Anki()
    for word, line in PRESSED[lang]:
        _press_and_make(ledger, lang, case, fake, word, line, anki)
    assert len(swap.asked_first(lang)) == 2
    _prestudied(lang, case, FIRST[lang])
    _prestudied(lang, second, SECOND[lang])

    whole = _words(SECOND[lang]) + _words(FIRST[lang]) + _words(NEVER[lang])
    days = [_a_day(fake, lang) for _ in range(4)]
    assert days == [whole[0:3], whole[3:6], whole[6:9], whole[9:]]


@pytest.mark.parametrize("lang", ["ja", "zh"])
def test_an_episode_marked_later_but_earlier_on_the_list_goes_ahead_of_what_is_left(ledger, lang):  # noqa: F811
    """Day one is studied before the second mark exists. Then the list decides, and the pressed word keeps its place."""
    case, second, _never = _library(lang)
    fake, anki = _deck(lang), Anki()
    _prestudied(lang, case, FIRST[lang])
    first, second_words = _words(FIRST[lang]), _words(SECOND[lang])
    assert _a_day(fake, lang) == first[:3]
    word, line = PRESSED[lang][1]
    _press_and_make(ledger, lang, case, fake, word, line, anki)
    _prestudied(lang, second, SECOND[lang])
    assert _a_day(fake, lang) + _a_day(fake, lang) == second_words + first[3:] + _words(NEVER[lang])[:1]


@pytest.mark.parametrize("lang", ["ja", "zh"])
def test_a_press_goes_first_until_its_round_is_marked_then_joins_it(ledger, lang):  # noqa: F811
    """Mid-round: the second round's word is pressed before that episode is marked. It leads the queue (an ask outside
    any pre-studied episode), then the mark gives it its place; un-marked again, the round is gone and it leads again."""
    case, second, _never = _library(lang)
    fake, anki = _deck(lang), Anki()
    _prestudied(lang, case, FIRST[lang])
    word, line = PRESSED[lang][1]
    _press_and_make(ledger, lang, case, fake, word, line, anki)
    rest = [w for w in _words(NEVER[lang]) + _words(SECOND[lang]) if w != word]
    before = [word] + _words(FIRST[lang]) + rest
    assert _reordered(fake, lang) == before
    _prestudied(lang, second, SECOND[lang])
    assert _reordered(fake, lang) == _words(SECOND[lang]) + _words(FIRST[lang]) + _words(NEVER[lang])
    prestudied.door_route({"id": second, "on": False, "why": "press", "lang": lang})
    assert _reordered(fake, lang) == before


@pytest.mark.parametrize("lang", ["ja", "zh"])
def test_undo_puts_back_the_order_from_before_the_rounds_and_leaves_a_studied_card(ledger, lang):  # noqa: F811
    """The re-sort writes Anki: *Undo* gives every new card its number from before it, and never touches a card of the
    round studied in between."""
    case, second, _never = _library(lang)
    fake = _deck(lang)
    before = {c["cardId"]: c["due"] for c in fake.cards.values()}
    order = fake.queue_order()
    _prestudied(lang, case, FIRST[lang])
    _prestudied(lang, second, SECOND[lang])
    studied, *rest = _reordered(fake, lang)
    assert [studied] + rest != order
    fake.card_of(studied).update(type=2, queue=2, due=140)
    with _patched(fake):
        report = reposition.restore(_settings_for(lang))
    assert report["ok"], report["problems"]
    assert fake.queue_order() == [w for w in order if w != studied]
    card = fake.card_of(studied)
    assert card["due"] == 140
    assert all(c["due"] == before[c["cardId"]] for c in fake.cards.values() if c is not card)


@pytest.mark.parametrize("lang", ["ja", "zh"])
def test_a_word_new_in_the_episode_since_joins_its_round_once_looked_at(ledger, lang):  # noqa: F811
    """A Generate found one more word in a pre-studied episode: not gone through yet, its card keeps the list's place.
    Stepped onto, it takes its place in the round."""
    case, _second, _never = _library(lang)
    fake = _deck(lang)
    late, reading, _line = FIRST[lang][-1]
    _prestudied(lang, case, FIRST[lang][:-1])
    with c.store(lang) as s:
        assert s.record_prestudy(add={case: [(late, reading)]}) == 1
    rest = _words(NEVER[lang]) + _words(SECOND[lang])
    assert _reordered(fake, lang) == _words(FIRST[lang])[:-1] + rest + [late]
    assert prestudied.door_seen({"id": case, "keys": [[late, reading]], "lang": lang})["was_waiting"] == 1
    assert _reordered(fake, lang) == _words(FIRST[lang]) + rest


def test_the_window_coming_back_after_a_mark_re_sorts_though_no_card_changed(ledger):  # noqa: F811
    """A round whose cards were all made before the mark gives Connect nothing to make, so no re-sort of its own: the
    window's focus must see that something moved (`auto.moment`), or the round waits for the next Generate."""
    case, _second, _never = _library("ja")
    fake = _deck("ja")
    with _patched(fake):
        seen = auto.moment(settings())
        assert seen is not None and auto.moment(settings()) == seen
        _prestudied("ja", case, FIRST["ja"])
        assert auto.moment(settings()) != seen


def test_a_library_that_cannot_be_read_places_every_card_as_before(ledger, monkeypatch):  # noqa: F811
    """The store held by another program: the run still orders, without the rounds, and the next one has them."""
    case, _second, _never = _library("ja")
    plain = _reordered(_deck("ja"), "ja")
    _prestudied("ja", case, FIRST["ja"])
    from modules.junban import pins

    def busy(_language):
        raise library_store.StoreBusy("held")
    with monkeypatch.context() as held:
        held.setattr(pins, "_open_store", busy)
        assert _reordered(_deck("ja"), "ja") == plain
    assert _reordered(_deck("ja"), "ja")[:4] == _words(FIRST["ja"])
