"""KNOWN-FLIP: the known-words figure is one number, whoever shows it and whenever it is read.

Why: the bar's count jumped by over a thousand — up as an Anki sync ended, down again at the next Generate or the next
word marked known. The count had moved from rows to words (`anki_sync.known_figure`: a sentence row never counts), but
the sync's own end still told the bar its rows (`len(keys)`), so the two rules took turns. Now every total is
`known_figure`'s, and it never dips while the sentence words wait to be read again: the last read's stand, less those
that have come to be words of their own meanwhile.

The walk is a learner's: sync, the indexer, a word marked, un-marked, a Generate, Surasura restarted, a sync again —
the figure asked of every surface at each step, ja + zh. Real sentences of tests/Test Resources/<lang>/
sentence_words.txt; the fake AnkiConnect of tests/test_anki_sync.py; the files in the test root.
"""
import os
import sqlite3
from types import SimpleNamespace
from unittest import mock

import pytest

from app import analyzer, anki_sync, anki_window
from app import token_index as ti
from app.path_utils import get_user_files_path
from tests.test_anki_sync import URL, FakeCollection
from tests.test_known_count import _recount, _resources_line, _write
from tests.test_services_automation import _make, _settings

FIELDS = ["Expression", "Sentence"]
# language -> the first cards, a later card (its word already taught by the first cards' sentences), a word to mark
CARDS = {
    "ja": ([("本", "彼は本を読んでいる。"), ("勘違い", "私は昨日駅で友達に会いました。")],
           ("友達", "ケンはロンドンに住んでいる。"), "冒険"),
    "zh": ([("夜市", "我昨天在商店买了一本书。")], ("商店", "你吃饭了吗？"), "小吃"),
}


def _collection(cards):
    anki = FakeCollection()
    for word, sentence in cards:
        anki.add(word, fields=[("Expression", word), ("Sentence", sentence)])
    return anki


def _sync(anki, language, auto=None):
    """Every known-words sync's one order (`sync_all`), its end told as the window's is."""
    with mock.patch("urllib.request.urlopen", anki):
        result, _signal = anki_sync.sync_all(language, URL, ["TheBank"], FIELDS, {})
    assert result.error is None
    if auto is not None:
        auto.anki_synced(result, language)
        assert auto.worker.idle(5)
    return result


def _path(language):
    return os.path.join(get_user_files_path(language), anki_sync.KNOWN_FILE)


def _surfaces(language, auto):
    """{surface: the known words it shows now}."""
    from app.qt.settings_ch_words import read_known_split
    from app.qt.settings_live import read_known
    from app.services import stats, word_lists
    folder = get_user_files_path(language)
    return {
        "the bar": auto.state().known,
        "Settings, its route": read_known(auto, language)[0],
        "Settings, Known words": read_known_split(language)[0],
        "Stats (its months, the milestones' road)": stats.known_over_time(
            stats._known_entries(folder, language), language, stats._figure_record(folder, language))["total"],
        "Your words": word_lists.read(word_lists.KNOWN, language).figure,
        "the Anki window": anki_window.known_view(language).total,
        "surasura-cli status, the diagnosis": anki_sync.count_known(language),
    }


def _one(language, auto):
    seen = _surfaces(language, auto)
    assert len(set(seen.values())) == 1, seen
    return next(iter(seen.values()))


def _truth(language):
    """The figure worked out here, from the file and the analyzer alone: the word rows, and every word a sentence row
    is read as that is no sentence and has the language in it (no spelling twins among these cards)."""
    _data, rows = anki_sync._read_known_file(language)
    words, sentences = anki_sync.figure_keys(rows, language)
    tokenizer = analyzer.JapaneseTokenizer() if language == "ja" else analyzer.ChineseTokenizer()
    analyzer.SANITIZE_JA = language == "ja"
    lemmas = {anki_sync._norm(w) for w in analyzer.load_known_words(_path(language), tokenizer)[1]}
    return len(words | {w for w in lemmas - sentences if anki_sync._has_target(w, language)
                        and not anki_sync._sentence_key(w, language)})


def _new_window(language):
    ti._FIGURE_KEPT.clear()                         # a new process holds nothing from the last one
    auto, _registry, _controller, _launches = _make(_settings(language, anki_auto_generate=False), lang=language)
    auto._read_known()
    return auto


@pytest.mark.parametrize("language", ["ja", "zh"])
def test_the_figure_is_one_number_at_every_step_on_every_surface(language, request):
    from app.services import word_marks
    first, later, marked = CARDS[language]
    for _word, sentence in first:
        _resources_line(request.getfixturevalue(f"{language}_resources_dir"), sentence)
    anki = _collection(first)
    auto = _new_window(language)

    _sync(anki, language, auto)                                   # the first sync: its sentences not read yet
    assert _one(language, auto) == len(first), "the cards' words; a sentence is never one"
    _recount(language, _path(language))
    auto.known_changed()                                          # the indexer's end (`shell`: on_indexed)
    assert auto.worker.idle(5)
    synced = _one(language, auto)
    assert synced == _truth(language) > len(first)

    _sync(anki, language, auto)                                   # nothing new in Anki: nothing moves (it went up)
    assert _one(language, auto) == synced

    assert word_marks.apply(language, [(marked, "known")]).done
    auto.known_changed()
    assert auto.worker.idle(5)
    assert _one(language, auto) == synced + 1, "a mark moves it by exactly one"
    assert word_marks.undo(language).done
    auto.known_changed()
    assert auto.worker.idle(5)
    assert _one(language, auto) == synced
    assert word_marks.apply(language, [(marked, "known")]).done

    _recount(language, _path(language))                           # a Generate reads the known words again ...
    auto._ended(SimpleNamespace(language=language, job=None), "current")      # ... and its end is told
    assert auto.worker.idle(5)
    assert _one(language, auto) == synced + 1 == _truth(language)

    auto.close()
    auto = _new_window(language)                                  # restarted
    assert _one(language, auto) == synced + 1

    anki.add(later[0], fields=[("Expression", later[0]), ("Sentence", later[1])])
    result = _sync(anki, language, auto)
    assert result.added == 2                                      # its word and its sentence, two rows ...
    assert _one(language, auto) == synced + 1, "... of a word a sentence had already made known: never counted twice"
    _recount(language, _path(language))
    auto.known_changed()
    assert auto.worker.idle(5)
    assert _one(language, auto) == _truth(language) > synced + 1, "and its sentence's words, once they are read"
    auto.close()


@pytest.mark.parametrize("language", ["ja", "zh"])
def test_a_generates_end_reads_the_bars_count_again(language):
    # Why: with *Generate when Anki adds known words* on, the Generate reads the new sentences and no indexer follows:
    # the bar kept the sync's count while Stats and Settings showed the new one.
    first, _later, _marked = CARDS[language]
    auto = _new_window(language)
    _sync(_collection(first), language, auto)
    before = auto.state().known
    _recount(language, _path(language))
    auto._ended(SimpleNamespace(language=language, job=None), "current")
    assert auto.worker.idle(5)
    assert auto.state().known == _truth(language) > before
    auto.close()


def _counted(language):
    first, _later, _marked = CARDS[language]
    path = _write(language, [row for pair in first for row in pair])
    _recount(language, path)
    total = anki_sync.count_known(language)
    assert total == _truth(language) > len(first)
    return path, total


@pytest.mark.parametrize("language", ["ja", "zh"])
def test_a_store_built_again_by_an_update_keeps_the_figure(language):
    # Why: an update that changes the token store builds it again, empty: until the indexer had read every known word
    # the count fell to the cards' words alone. The figure's one row outlives the build, and is read before it too.
    _path_, total = _counted(language)
    db = ti.store_path_for(language)
    conn = sqlite3.connect(db)
    conn.execute(f"PRAGMA user_version = {ti.SCHEMA_VERSION - 1}")
    conn.commit()
    conn.close()
    ti._FIGURE_KEPT.clear()
    assert anki_sync.count_known(language) == total, "the older store, before anything opened it to write"
    ti.open_store(language).close()                               # built again
    ti._FIGURE_KEPT.clear()
    assert anki_sync.count_known(language) == total
    store = ti.open_store(language)
    try:
        assert store.get_meta("known_sig") is None, "only the figure's row is kept"
    finally:
        store.close()


@pytest.mark.parametrize("language", ["ja", "zh"])
def test_a_store_that_cant_be_read_now_keeps_the_last_figure(language, monkeypatch):
    # Why: the row unread for a moment (the store held by a build) counted as "no sentence words".
    _path_, total = _counted(language)
    monkeypatch.setattr(ti, "read_meta_text", lambda *a, **k: None)
    figure = anki_sync.known_figure(language, anki_sync._read_known_file(language)[1])
    assert (figure.total, figure.fresh) == (total, False)


def test_known_from_anki_is_counted_from_the_file_never_added_on_top(monkeypatch, ja_resources_dir):
    # Why: a suspended + marked card's word a sentence had already made known was added to the total once more.
    path, total = _counted("ja")

    def signal(language, url, decks, fields, settings, known=None):
        data, words = known.read()
        known.write(dict(data, words=words + [{"dictForm": w, "knownStatus": "KNOWN", "hasCard": 1}
                                              for w in ("友達", "冒険")]))
        return {"marked": ["友達", "冒険"], "offered": 0}
    monkeypatch.setattr(anki_sync, "read_known_signal", signal)
    first, _later, _marked = CARDS["ja"]
    result = _sync(_collection(first), "ja")
    assert result.total_known == total + 1 == anki_sync.count_known("ja"), "冒険 is new; 友達 was known"
    _recount("ja", path)
    assert anki_sync.count_known("ja") == total + 1 == _truth("ja")


def test_a_list_unreadable_at_the_syncs_very_end_keeps_the_syncs_own_count(monkeypatch, ja_resources_dir):
    # Why: another program holding or half-writing the file just then made the bar say 0 known words.
    path, total = _counted("ja")

    def signal(language, url, decks, fields, settings, known=None):
        with open(path, "w", encoding="utf-8") as f:
            f.write('{"words": [{"dictForm": "友達"')
        return {"marked": ["友達"], "offered": 0}
    monkeypatch.setattr(anki_sync, "read_known_signal", signal)
    first, _later, _marked = CARDS["ja"]
    assert _sync(_collection(first), "ja").total_known == total


def test_restore_previous_says_the_backups_figure_as_the_count_says_todays(ja_resources_dir):
    # Why: "now" counted words and "then" rows, so putting back the very same list read as a gain of its sentences.
    from app.path_utils import backup_to_trash
    path, total = _counted("ja")
    name = os.path.basename(backup_to_trash(path))
    anki_sync._save_state("ja", {"last_sync": "2026-12-20T10:00:00", "last_backup": name})
    point = anki_window.restore_point("ja")
    assert (point.now, point.then) == (total, total)


def test_a_record_from_before_its_words_were_kept_still_counts_and_stats_agrees():
    # Why: the store of 3.0.28.4 holds how many sentence words there are, not which: it stands until the next read.
    from app.services import stats
    old = {"words": 3, "first": [["2026-12-01T10:00:00", 2], ["2026-12-02T10:00:00", 1]], "twins": []}
    assert anki_sync.taught(old, {"友達"}) == [("2026-12-01T10:00:00", 2), ("2026-12-02T10:00:00", 1)]
    new = dict(old, only=[["友達", "会う"], ["本"]])
    assert anki_sync.taught(new, {"友達", "駅"}) == [("2026-12-01T10:00:00", 1), ("2026-12-02T10:00:00", 1)]
    for broken in ({}, None, {"first": 5}, {"first": [["x"], [1, "y"], None]}, dict(old, only=[["友達"]]), dict(old, only=7)):
        assert isinstance(anki_sync.taught(broken, {"友達"}), list)
    odd = dict(old, only=[[["友達"], "会う"], [None, "本"]])     # (a member that is no word: never a sync stopped)
    assert [n for _created, n in anki_sync.taught(odd, {"友達"})] == [1, 1]
    rows = [{"dictForm": "友達", "knownStatus": "KNOWN", "created": "2026-12-03T10:00:00"},
            {"dictForm": "私は昨日駅で友達に会いました。", "knownStatus": "KNOWN", "created": "2026-12-01T10:00:00"}]
    assert stats.known_over_time(rows, "ja", new)["total"] == 1 + 2


# A learner's file as it stands after months: most words of its sentences are rows of their own by now, so there are more
# sentence rows than words only sentences teach, and (Japanese) one word written two ways.
GROWN = {
    "ja": (["私は昨日駅で友達に会いました。", "彼は本を読んでいる。", "三人の子供が公園で遊んでいた。",
            "ケンはロンドンに住んでいる。"], "友達", ("近づく", "近付く"), "冒険"),
    "zh": (["我昨天在商店买了一本书。", "你吃饭了吗？", "他把门关上了。"], "商店", (), "小吃"),
}


@pytest.mark.parametrize("language", ["ja", "zh"])
def test_the_bar_never_shows_the_rows_after_a_sync_and_the_words_after_a_mark(language, request):
    # Why: the reported pair. After a sync the bar showed every known row, sentences and spelling twins with them (the
    # higher number); a word marked known brought the words back (the lower one); the next sync, the rows again.
    from app.services import word_marks
    sentences, taught_only, twins, marked = GROWN[language]
    for sentence in sentences:
        _resources_line(request.getfixturevalue(f"{language}_resources_dir"), sentence)
    path = _write(language, sentences)
    analyzer.SANITIZE_JA = language == "ja"
    tokenizer = analyzer.JapaneseTokenizer() if language == "ja" else analyzer.ChineseTokenizer()
    lemmas = {anki_sync._norm(w) for w in analyzer.load_known_words(path, tokenizer)[1]} - set(sentences)
    path = _write(language, sorted(lemmas - {taught_only}) + list(twins))
    anki = _collection([(word, sentence) for word, sentence in zip(sorted(lemmas - {taught_only}), sentences)])
    auto = _new_window(language)
    _sync(anki, language, auto)
    _recount(language, path)

    def rows_and_words():
        rows = len(anki_sync._known_keys(anki_sync._read_known_file(language)[1]))
        return rows, anki_sync.count_known(language)
    rows, words = rows_and_words()
    assert rows - words == len(sentences) + (1 if twins else 0) - 1, "the two rules, apart as on a grown file"

    shown = []
    for step in ("sync", "mark", "sync"):
        if step == "mark":
            assert word_marks.apply(language, [(marked, "known")]).done
            auto.known_changed()
            assert auto.worker.idle(5)
        else:
            _sync(anki, language, auto)
        shown.append(auto.state().known)
    assert shown == [words, words + 1, words + 1], f"never the {rows} rows"
    assert _one(language, auto) == words + 1
    auto.close()


@pytest.mark.parametrize("language", ["ja", "zh"])
def test_replace_says_how_many_words_come_from_anki_never_its_sentences(language):
    # Why: "812 from Anki" counted KnownWord.json's rows: each card's word and its sentence, a sentence as a word.
    first, _later, _marked = CARDS[language]
    anki = _collection(first)
    with mock.patch("urllib.request.urlopen", anki):
        dry = anki_sync.replace(language, URL, ["TheBank"], FIELDS, dry_run=True)
        done = anki_sync.replace(language, URL, ["TheBank"], FIELDS, expect=anki_sync.confirmed(dry))
    assert dry.error is None and done.error is None and not done.changed
    assert dry.added == 2 * len(first), "two rows a card: its word and its sentence"
    assert dry.from_anki == dry.total_after == len(first)
    assert done.from_anki == done.total_known == anki_sync.count_known(language)
    assert anki_window.result_view(done)[1]["anki"] == len(first)
