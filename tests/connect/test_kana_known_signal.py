"""KANA-KNOWN through Connect's signal: a kana card marked known by *Count as known in Anki* (suspend + mark) keeps its
sentence, as a studied one the known-words sync reads does.

Why: a studied Japanese card written in kana alone counts for the word its own sentence shows it to be (かなう in
腕力では兄にかないません is 敵う, never the 適う its letters read alone): the sync keeps each such card's sentence beside
KnownWord.json (`anki_sync._keep_sentences`) and `analyzer.load_known_words` reads the card there. While Connect is on,
the sync counts no suspended card and never a new one (`counted_suspended`: "Connect's signal reads every suspended
card itself"), so a never-studied kana card suspended and marked reaches the known words through the signal alone
(`known_signal._mark`) — which kept no sentence: the list, the journey and the % still showed 敵う unknown while the
learner had said "I know this card".

What a wrong answer costs: a word the learner marked known stays on their list (or another word, a homophone, is read
known in its place). Real Japanese sentences; Anki faked at the app.anki_connect functions the signal calls (never live
Anki); KnownWord.json, its side file and the record in the per-test root (conftest).
"""
import json
import os

import pytest

from app import analyzer, anki_sync
from app import token_index as ti
from app.connect import known_signal
from app.path_utils import get_user_files_path
from tests.connect.test_fix_b_signal_word_only import URL, FakeAnki

SETTINGS = {"connect_enabled": True, "known_from_anki": ["suspended", "marked"]}
KANAU = "腕力では兄に<b>かないません</b>。"          # 'I can't match my brother for strength': 敵う
MAKU = "庭に水を<b>まく</b>。"                       # 'sprinkle water on the garden': 撒く (まく alone is 膜)
FIELDS = ["Word", "Sentence"]


@pytest.fixture(autouse=True)
def _ja():
    analyzer.SANITIZE_JA = True                     # as every run sets it before the known words are read
    yield


@pytest.fixture(scope="module")
def tok():
    return analyzer.JapaneseTokenizer()


@pytest.fixture
def anki(monkeypatch):
    return FakeAnki(monkeypatch)


def _known(language="ja", words=("溜め息",)):
    """KnownWord.json with the learner's own known words, as the sync writes it."""
    folder = get_user_files_path(language)
    os.makedirs(folder, exist_ok=True)
    anki_sync._atomic_write_json(anki_sync._known_path(language), anki_sync._fresh_file(
        [anki_sync._entry(w, 900 + i, language, "2026-12-01T10:00:00") for i, w in enumerate(words)]))
    return anki_sync._known_path(language)


def _kept(language="ja"):
    path = os.path.join(get_user_files_path(language), ti.KANA_SENTENCES_FILE)
    if not os.path.exists(path):
        return None
    with open(path, encoding="utf-8") as f:
        return json.load(f)["notes"]


def _baseline(anki, language="ja"):
    anki.found = []
    known_signal.read(language, URL, ["DevTest"], FIELDS, SETTINGS)    # the first read: nothing signalled yet


def test_a_new_kana_card_suspended_and_marked_counts_for_the_word_its_sentence_shows(anki, tok):
    # why: the card was never studied (the sync never reads it); the signal alone marks it known, and must keep its
    # sentence so the known words read 敵う, not かなう alone (適う)
    path = _known()
    _baseline(anki)
    anki.add(201, 11, "かなう", KANAU)
    anki.add(202, 12, "冒険", "冒険の<b>準備</b>をする。")      # a kanji card: no sentence needed
    anki.found = [201, 202]
    out = known_signal.read("ja", URL, ["DevTest"], FIELDS, SETTINGS)
    assert out["marked"] == ["かなう", "冒険"]
    assert _kept() == {"11": ["かなう", KANAU]}, "the kana card's sentence kept, the kanji card's not"
    tuples, lemmas = analyzer.load_known_words(path, tok)
    assert ("敵う", "カナウ") in tuples and "敵う" in lemmas, "the word its sentence shows"
    assert not {"叶う", "適う"} & lemmas, "never a homophone"


def test_the_one_time_offer_accepted_keeps_the_kana_cards_sentence_too(anki, tok):
    # why: the first read only offers the cards already signalled; *Mark them known* marks them later, from the
    # record — the sentence read at the offer must reach the known words the same way
    path = _known()
    anki.add(201, 11, "かなう", KANAU)
    anki.found = [201]
    first = known_signal.read("ja", URL, ["DevTest"], FIELDS, SETTINGS)
    assert first["marked"] == [] and first["offered"] == 1 and _kept() is None, "an offer marks nothing yet"
    assert known_signal.accept_offer("ja", URL) == ["かなう"]
    assert _kept() == {"11": ["かなう", KANAU]}
    assert "敵う" in analyzer.load_known_words(path, tok)[1]


def test_a_kana_word_known_already_still_keeps_this_cards_sentence_and_the_next_sync_stays_a_delta(anki, monkeypatch):
    # why: かなう known before as a bare term (another source) reads as 適う; the card the learner marks says which
    # word it is. KnownWord.json is not written (append-only: nothing new), yet the side file moves the known
    # signature — the sync's recorded signature follows it, so the next sync is a delta, never a full read of Anki
    _known(words=("かなう",))
    state = {"url": URL, "decks": ["DevTest"], "fields": FIELDS, "include_suspended": False,
             "reading": anki_sync.READING_VERSION, "note_ids": [],
             "known_sig": ti.known_signature(anki_sync._known_path("ja"))}
    anki_sync._save_state("ja", state)
    before = open(anki_sync._known_path("ja"), "rb").read()
    _baseline(anki)
    anki.add(201, 11, "かなう", KANAU)
    anki.found = [201]
    known_signal.read("ja", URL, ["DevTest"], FIELDS, SETTINGS)
    assert _kept() == {"11": ["かなう", KANAU]}
    assert open(anki_sync._known_path("ja"), "rb").read() == before, "append-only: no entry written twice"
    assert anki_sync.load_state("ja")["known_sig"] == ti.known_signature(anki_sync._known_path("ja"))


def test_a_side_file_that_cant_be_read_is_never_written_over_and_the_word_is_still_marked(anki):
    # why: the side file holds every studied kana card's sentence; one this signal can't read must stay as it is
    # (the sync reads it again in full), and the mark itself never fails for it
    _known()
    side = os.path.join(get_user_files_path("ja"), ti.KANA_SENTENCES_FILE)
    with open(side, "w", encoding="utf-8") as f:
        f.write('{"version": 1, "notes": {"7": ["まく", ')               # cut short
    damaged = open(side, "rb").read()
    _baseline(anki)
    anki.add(201, 11, "かなう", KANAU)
    anki.found = [201]
    out = known_signal.read("ja", URL, ["DevTest"], FIELDS, SETTINGS)
    assert out["marked"] == ["かなう"]
    assert open(side, "rb").read() == damaged


def test_a_sentence_that_cant_be_written_marks_nothing_and_the_next_read_marks_and_keeps_both(anki, monkeypatch, tok):
    # why: the card is marked and seen in one read; a sentence lost then is lost for good (the sync never reads a
    # suspended card while Connect is on). So the side file's write failing (a full disk, a file held) fails the read
    # as KnownWord.json's own write would: nothing marked, nothing seen — the next read marks the card and keeps its
    # sentence together
    path = _known()
    before = open(path, "rb").read()
    _baseline(anki)
    seen = known_signal.load("ja").get("seen")
    anki.add(201, 11, "かなう", KANAU)
    anki.found = [201]
    real = anki_sync._atomic_write_json

    def held(target, *a, **k):
        if os.path.basename(target) == ti.KANA_SENTENCES_FILE:
            raise PermissionError(13, "The process cannot access the file because it is being used by another process")
        return real(target, *a, **k)
    monkeypatch.setattr(anki_sync, "_atomic_write_json", held)
    with pytest.raises(OSError):
        known_signal.read("ja", URL, ["DevTest"], FIELDS, SETTINGS)
    assert open(path, "rb").read() == before and _kept() is None, "nothing marked, nothing kept"
    assert known_signal.load("ja").get("seen") == seen, "the card is not seen: the next read finds it again"
    monkeypatch.setattr(anki_sync, "_atomic_write_json", real)
    out = known_signal.read("ja", URL, ["DevTest"], FIELDS, SETTINGS)
    assert out["marked"] == ["かなう"] and _kept() == {"11": ["かなう", KANAU]}
    assert ("敵う", "カナウ") in analyzer.load_known_words(path, tok)[0]


def test_other_kana_cards_kept_by_the_sync_stay_and_a_one_kana_card_keeps_none(anki):
    # why: the signal adds its card beside the sync's, never in place of them; a one-kana word (か) is no such card
    _known()
    side = os.path.join(get_user_files_path("ja"), ti.KANA_SENTENCES_FILE)
    anki_sync._atomic_write_json(side, {"version": 1, "notes": {"7": ["まく", MAKU]}}, indent=None)
    _baseline(anki)
    anki.add(201, 11, "かなう", KANAU)
    anki.add(203, 13, "か", "本当<b>か</b>？")
    anki.found = [201, 203]
    known_signal.read("ja", URL, ["DevTest"], FIELDS, SETTINGS)
    assert _kept() == {"7": ["まく", MAKU], "11": ["かなう", KANAU]}


def test_chinese_keeps_no_sentences(anki, zh_resources_dir):
    # why: the rule is Japanese only; a Chinese signal writes no side file
    _known(language="zh", words=("冒险",))
    anki.found = []
    known_signal.read("zh", URL, ["DevTest"], FIELDS, SETTINGS)
    anki.add(201, 11, "认真", "他学习很<b>认真</b>。")
    anki.found = [201]
    assert known_signal.read("zh", URL, ["DevTest"], FIELDS, SETTINGS)["marked"] == ["认真"]
    assert _kept("zh") is None
