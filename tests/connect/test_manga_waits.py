"""A manga part gives no card while Connect makes no manga's cards, so no word is ever moved to one (N1), and no gap names
one (N4). Why: *Best* moved a video's word to a job on the manga part whose line was the better one; that job waits for
an update of Surasura, and nothing brought the word back to its video. The remake after deleted cards did the same.

The score's way is asked through the runner's Best, the library search through `choose`, both with the AI voice on (its
hearing hid the fault while it was off); the list's way shares their one rule (`_no_card`), held by its table; the remake
through `tidy.requeue`. An ask that
makes no card (`reach` None: the panel's lines) still shows a manga's lines, and once manga is mined its line is a choice.
"""
import os

import pytest

from app.connect import anki_miner, inbox, level, library, runner, sentences, tidy
from app.connect.ledger import Ledger
from tests import connect_helpers as c
from tests.connect.test_e_connect_score import FEST, LONG_JA, LONG_ZH, MARKET, World
from tests.connect.test_kantan_sd_dial import EASY, HARD, NEAR, _key, _lemmas, _library, _place, _Steps, no_store  # noqa: F401
from tests.connect.test_kyou_sh2_tidy import WORDS, _mined, _opener, ledger  # noqa: F401
from tests.connect.test_remake import Steps, _anki, _best_jobs, _remake
from tests.test_manga_mokuro import _items, _mokuro, _pages
from tests.test_sentence_score import FESTIVAL, NIGHT
from tests.test_sources_scan import _drive, _empty, _fresh_module_state, _look  # noqa: F401


class Mines(_Steps):
    """Books are mined (as now), no video for the manga part."""

    def mines(self, lang, kind):
        return kind == "books"


def _best(tmp_path, lang, key, line, here):
    with Ledger(str(tmp_path / "ledger.sqlite")) as led:
        job = {"id": 9, "item_id": 1, "kind": "new", "store_id": "s-1"}
        words = [{"word": key[0], "reading": key[1], "line_text": line, "other_new": 2}]
        kept, moved = runner._best(Mines(videos=()), led, lang, job, words, here)
        return [w["word"] for w in kept], [m["item_id"] for m in moved], [j["item_id"] for j in led.jobs(lang)]


def _manga_is_mined(monkeypatch):
    real = anki_miner.mines_now
    monkeypatch.setattr(anki_miner, "mines_now", lambda kind: kind == "manga" or real(kind))


@pytest.mark.parametrize("lang, key, word, own, better", [("ja", FEST, "文化祭", LONG_JA, FESTIVAL),
                                                          ("zh", MARKET, "夜市", LONG_ZH, NIGHT)])
def test_best_by_the_score_keeps_a_videos_word_whose_better_line_is_a_mangas(monkeypatch, tmp_path, lang, key, word, own,
                                                                             better):
    w = World(monkeypatch, lang)
    w.table(key, [("ep01", [own]), ("vol", [better])], word)
    w.place("ep01", 1, ctx=0.2)
    w.place("vol", 7, ctx=0.2, hear=sentences.AI_VOICE, text=sentences.MANGA)
    here = w.path("ep01")
    assert _best(tmp_path, lang, key, own, here) == ([word], [], [])
    shown = sentences.choose(lang, [key], young={})[key]
    assert better in [ch.text for ch in shown], "an ask that makes no card still shows the manga's line"
    w.place("vol", 7, ctx=0.2, hear=sentences.AI_VOICE, text=True)
    assert _best(tmp_path, lang, key, own, here) == ([], [7], [7]), "a book's line is mined: the word goes there"
    w.place("vol", 7, ctx=0.2, hear=sentences.AI_VOICE, text=sentences.MANGA)
    _manga_is_mined(monkeypatch)
    got = sentences.choose(lang, [key], here=here, dial=sentences.BEST, young={}, reach=lambda i: False)[key]
    assert got[0].item_id == 7, "once manga is mined its line is a choice"


@pytest.mark.parametrize("kind, items", [(sentences.MANGA, [1]), (True, [7, 1])])
def test_the_library_search_never_offers_a_mangas_line_where_a_card_is_made(no_store, kind, items):  # noqa: F811
    here, volume = _library("ja", {"第01話.txt": [HARD], "巻.txt": [EASY]}, known=_lemmas(EASY) - {"冒険"})
    _place(no_store, here, 1)
    _place(no_store, volume, 7, hear=sentences.AI_VOICE, text=kind)
    key = _key(EASY, "冒険")
    got = sentences.choose("ja", [key], here=here, dial=sentences.BEST, files=[here, volume], young={},
                           reach=lambda item: False)[key]
    assert [ch.item_id for ch in got] == items


def test_a_mangas_lines_never_crowd_out_a_line_that_can_be_cut(no_store):  # noqa: F811
    """Why: the corpus keeps a word's 8 best lines; ten clear ones of a manga took every place, the video's line was lost."""
    lines = [f"{s}から冒険に出かけよう。" for s in ("明日", "今日", "来週", "週末", "朝", "夜", "春", "夏", "秋", "冬")]
    files = _library("ja", dict({f"巻{k}.txt": lines[2 * k:2 * k + 2] for k in range(5)}, **{"第02話.txt": [NEAR]}),
                     known=set().union(*(_lemmas(x) for x in lines)) - {"冒険"})
    for n, path in enumerate(files[:-1], 10):
        _place(no_store, path, n, hear=sentences.AI_VOICE, text=sentences.MANGA)
    _place(no_store, files[-1], 2)
    key = _key(NEAR, "冒険")
    got = sentences.choose("ja", [key], dial=sentences.BEST, files=files, young={}, reach=lambda item: True)[key]
    assert [ch.text for ch in got] == [NEAR]


@pytest.mark.parametrize("text, books, card, no", [
    (False, False, True, False), (True, True, True, False), (True, False, True, True), (True, False, False, True),
    (sentences.MANGA, True, True, True), (sentences.MANGA, True, False, False), (sentences.MANGA, False, False, True)])
def test_the_one_rule_of_a_line_no_card_can_be_made_from(text, books, card, no):
    assert sentences._no_card(text, books, (lambda item: True) if card else None) is no


@pytest.mark.parametrize("lang", ["ja", "zh"])
def test_the_remake_queues_a_removed_cards_word_at_its_own_episode_never_at_a_manga(ledger, lang, monkeypatch):  # noqa: F811
    """Why: the card was gone, its word queued on a manga part that waits: never made again."""
    item, tag, done_at = _mined(ledger, lang)
    word = WORDS[lang][0]
    done = _remake(_anki(lang, tag, done_at), ledger, lang)
    w = World(monkeypatch, lang)
    line = f"{word}。" * 3
    w.table((word, ""), [("vol", [line])], word)
    w.place("vol", 7, hear=sentences.AI_VOICE, text=sentences.MANGA)
    monkeypatch.setattr(Steps, "mines", lambda self, language, kind: kind == "books")
    tidy.requeue(Steps(), ledger, lang, done, {}, _opener(lang))
    jobs = _best_jobs(ledger, lang)
    assert set(jobs) == {item} and (word, "") in jobs[item]


@pytest.mark.parametrize("lang", ["ja", "zh"])
def test_the_library_read_tells_a_volumes_parts_from_a_book_and_a_subtitle(lang):
    store, _data = _empty(lang)
    src = _drive("Manga")
    _mokuro(os.path.join(src, "星の歌 第03巻.mokuro"), _pages(45, lang))
    with store:
        _look(store, lang, store.add_source(src), first=True)
        parts = {i for i, _rel in _items(store)}
        got = {v[0]: v[3] for v in sentences._library(lang, store).values()}
    assert parts and {got[i] for i in parts} == {sentences.MANGA}
    assert sentences._text_of({"rel_path": "a/b_01.txt", "source_type": "epub"}) is True
    assert sentences._text_of({"rel_path": "a/ep01.srt"}) is False


@pytest.mark.parametrize("lang", ["ja", "zh"])
def test_no_gap_names_a_manga_part_though_books_are_mined(lang, monkeypatch):
    c.library(lang)
    monkeypatch.setattr(anki_miner, "mines_now", lambda kind: kind == "books")
    with c.store(lang) as s:
        text = next(i for i in s.ids("now") + s.ids("soon") if library.text_only(s.item(i)))
        assert not inbox._waits_for_books(s, text), "a book is named: its cards can be made"
        with s._writing():
            s.conn.execute("UPDATE items SET source_type = 'manga' WHERE id = ?", (text,))
        assert inbox._waits_for_books(s, text)
        with Ledger() as led:
            monkeypatch.setattr(led, "held_back", lambda *_a: [text])
            monkeypatch.setattr(inbox, "first_run_waits", lambda *_a: False)
            assert inbox._held_back(s, lang, led, [text]) == [], "nor the ones a pressed card held back"
        _manga_is_mined(monkeypatch)
        assert not inbox._waits_for_books(s, text)
