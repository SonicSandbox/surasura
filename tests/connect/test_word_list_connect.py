"""Connect mines by *Your word list* when the learner chooses it (WHITELIST WL-3, SPEC § 4): the mode reads the
language's own choice (`settings_manager.picks`), the pick runs over every new word of the episode but only the list's
(`pick(allowed=)`, the list's keys read live by `word_list.live`), and the cap counts the list's spellings.

A word the learner adds to the list is mined at the next episode, though the last Generate's plan has no row for it
yet; a word taken off it stops at once, though the plan still lists it. With Level or Coverage % chosen, the pick is
today's, byte for byte.

The episodes are real: tests/Test Resources/ja/word_list/idol_episode.ja.srt (natural Japanese, written for these
tests, its words from the idol list beside it) and tests/Test Resources/zh/night_market.srt; the library maps are
WL-1's samples (`word_list/library_frequency.json`), copied where a Generate writes them.
"""
import contextlib
import os
import shutil
from types import SimpleNamespace

import pytest

from app import analyzer, anki_connect, settings_manager, word_list
from app.cli import verbs
from app.connect import library, pick, runner, shelf

RENSHUU, JIMUSHO, OUEN = ("練習", "レンシュウ"), ("事務所", "ジムショ"), ("応援", "オウエン")
GANBARU, STAGE = ("頑張る", "ガンバル"), ("ステージ", "ステージ")
SENPAI, ISHOU = ("先輩", "センパイ"), ("衣装", "イショウ")
# the idol list as the learner keeps it now: 頑張る taken off since the last Generate, 事務所 and 応援 added
JA_LIST = "# アイドルの単語\n練習\n事務所\n応援\nステージ\n"


@pytest.fixture(autouse=True)
def _clean():
    word_list._KEPT.clear()
    verbs._COUNTED.clear()
    yield
    word_list._KEPT.clear()
    verbs._COUNTED.clear()


@pytest.fixture
def ja_episode(ja_resources_dir):
    return os.path.join(ja_resources_dir, "word_list", "idol_episode.ja.srt")


@pytest.fixture
def zh_episode(zh_resources_dir):
    return os.path.join(zh_resources_dir, "night_market.srt")


def _map(resources, language):
    """The last Generate's library map, where a Generate writes it (results/library_frequency.json)."""
    dest = word_list.library_path()
    os.makedirs(os.path.dirname(dest), exist_ok=True)
    shutil.copyfile(os.path.join(resources, "word_list", "library_frequency.json"), dest)
    return dest


def _list(tmp_path, language, text, name="mine.txt"):
    """The learner's list for `language`, put in through the import (`word_list.add`)."""
    src = tmp_path / name
    src.write_text(text, encoding="utf-8")
    return word_list.add(str(src), language)


@pytest.fixture
def verb(monkeypatch):
    """`verbs.pick` as Connect's runner calls it (`words` None: the settings decide; the plan's list handed in), its
    results folder the one the library map is in; Anki closed, no card yet."""
    monkeypatch.setattr(verbs, "_results_dir", lambda: os.path.dirname(word_list.library_path()))
    monkeypatch.setattr(verbs, "require_set_up", lambda lang: None)
    monkeypatch.setattr(verbs, "_anki_miner_setup", lambda *a, **k: None)
    monkeypatch.setattr(pick, "carded", lambda *a, **k: (set(), "anki"))

    def run(file, listed, new, saved, lang="ja", words=None):
        monkeypatch.setattr(verbs, "settings", lambda: dict(saved, target_language=lang))
        monkeypatch.setattr(verbs, "_known_test", lambda *a: (lambda key: key not in new))
        verbs._COUNTED.clear()
        out = verbs.pick(SimpleNamespace(lang=lang, file=file, video=None, words=words, job="wl3", wait=0.0,
                                         made=set(), listed=listed, reading=None))
        return out
    return run


def _words(out):
    return [(w["word"], w["reading"]) for w in out["words"]]


# --- 1. the mode: per language, the list read first ------------------------------------------------------------------ #
def test_the_mode_is_word_list_only_for_a_language_whose_words_the_list_chooses(tmp_path):
    # why: the choice is per language (Sonic's Q7): Japanese by its list, Chinese by its level — each language's
    # Connect follows its own; and the list beats *Cards for every new word* (his 4: that row goes quiet)
    _list(tmp_path, "ja", JA_LIST)
    saved = {"strategy": "freq", "strategy_by_language": {"ja": "list"}, "connect_every_word": True}
    assert settings_manager.mine_mode(saved, "ja") == "word_list"
    assert settings_manager.mine_mode(saved, "zh") == "unknown"            # its level, every new word on
    assert settings_manager.mine_mode(dict(saved, connect_every_word=False), "zh") == "list"


def test_word_list_chosen_in_a_language_with_no_list_mines_by_its_level(tmp_path):
    # why: `picks` reads "freq" without the language's file — no list mode with nothing to read (§ 2.3)
    saved = {"strategy": "list"}
    assert settings_manager.mine_mode(saved, "zh") == "list"
    assert settings_manager.mine_mode(dict(saved, connect_every_word=True), "zh") == "unknown"


def test_the_mode_with_no_language_or_no_settings_reads_as_before(tmp_path):
    # why: a caller with no language (or none of the settings) keeps today's two modes
    _list(tmp_path, "ja", JA_LIST)
    assert settings_manager.mine_mode({"strategy": "list"}) == "list"
    assert settings_manager.mine_mode(None, "ja") == "list"


# --- 2. the pick: the list's words, read live ------------------------------------------------------------------------ #
def test_an_added_word_is_mined_and_a_removed_one_is_not(verb, ja_episode, ja_resources_dir, tmp_path):
    # why: SPEC § 4 — the plan (the last Generate's) has rows for 練習, 頑張る and ステージ; since then the learner took
    # 頑張る off the list and added 事務所 and 応援. The next episode mines the list as it is now: 事務所 and 応援
    # through the library map (no row yet), never 頑張る; 先輩 and 衣装, new but on no list, are never sent
    _map(ja_resources_dir, "ja")
    _list(tmp_path, "ja", JA_LIST)
    new = {RENSHUU, JIMUSHO, OUEN, GANBARU, STAGE, SENPAI, ISHOU}
    out = verb(ja_episode, {RENSHUU: 0, GANBARU: 1, STAGE: 2}, new, {"strategy": "list"})
    assert _words(out) == [RENSHUU, STAGE, JIMUSHO, OUEN]     # the rows in their place, then the added by first met
    assert out["mode"] == "word_list"
    assert all(w["listed"] is (w["word"] in ("練習", "ステージ")) for w in out["words"])


def test_with_the_list_off_the_pick_is_todays_byte_for_byte(verb, ja_episode, ja_resources_dir, tmp_path):
    # why: Level chosen (a list file still there): exactly the pick before WL-3 — the plan's rows, 頑張る included,
    # the same output as `--words list` names it
    _map(ja_resources_dir, "ja")
    _list(tmp_path, "ja", JA_LIST)
    new = {RENSHUU, JIMUSHO, OUEN, GANBARU, STAGE, SENPAI, ISHOU}
    listed = {RENSHUU: 0, GANBARU: 1, STAGE: 2}
    out = verb(ja_episode, listed, new, {"strategy": "freq"})
    assert out == verb(ja_episode, listed, new, {"strategy": "freq"}, words="list")
    assert _words(out) == [RENSHUU, GANBARU, STAGE] and out["mode"] == "list"


def test_the_list_beats_cards_for_every_new_word(verb, ja_episode, ja_resources_dir, tmp_path):
    # why: his 4 — with the list deciding, *Cards for every new word* is not read: 先輩 and 衣装 stay out
    _map(ja_resources_dir, "ja")
    _list(tmp_path, "ja", JA_LIST)
    new = {RENSHUU, JIMUSHO, OUEN, GANBARU, STAGE, SENPAI, ISHOU}
    out = verb(ja_episode, {RENSHUU: 0}, new, {"strategy": "list", "connect_every_word": True})
    assert SENPAI not in _words(out) and ISHOU not in _words(out) and set(_words(out)) == {RENSHUU, JIMUSHO, OUEN,
                                                                                           STAGE}


def test_a_known_word_on_the_list_is_never_sent(verb, ja_episode, ja_resources_dir, tmp_path):
    # why: the list says what's worth learning, never that you don't know it — 事務所 known: no card
    _map(ja_resources_dir, "ja")
    _list(tmp_path, "ja", JA_LIST)
    out = verb(ja_episode, {RENSHUU: 0}, {RENSHUU, OUEN, STAGE}, {"strategy": "list"})
    assert JIMUSHO not in _words(out)


def test_chinese_mines_its_own_list_in_its_script(verb, zh_episode, zh_resources_dir, tmp_path):
    # why: per language, and Chinese in the library's script — the list is written in traditional (牛肉麵, 排隊), the
    # library read in simplified; the plan has rows for 夜市 and 台北, the list now holds 牛肉麵 and 珍珠奶茶 but no 台北
    _map(zh_resources_dir, "zh")
    _list(tmp_path, "zh", "# 夜市\n夜市\n牛肉麵\n珍珠奶茶\n")
    new = {("夜市", ""), ("台北", ""), ("牛肉面", ""), ("珍珠奶茶", ""), ("老板", ""), ("排队", "")}
    out = verb(zh_episode, {("夜市", ""): 0, ("台北", ""): 1}, new,
               {"strategy_by_language": {"zh": "list"}, "zh_script": "s"}, lang="zh")
    assert _words(out) == [("夜市", ""), ("牛肉面", ""), ("珍珠奶茶", "")]


def test_a_map_of_another_language_mines_the_last_generates_list(verb, ja_episode, zh_resources_dir, tmp_path):
    # why: results/ hold the Chinese run (the learner Generated Chinese since): the Japanese list can't be matched
    # live just now, so the pick takes the plan's rows — the list as the last Japanese Generate read it — never
    # nothing (the episode would be mined with no cards) and never every new word
    _map(zh_resources_dir, "zh")
    _list(tmp_path, "ja", JA_LIST)
    new = {RENSHUU, JIMUSHO, OUEN, GANBARU, STAGE, SENPAI, ISHOU}
    out = verb(ja_episode, {RENSHUU: 0, STAGE: 1}, new, {"strategy": "list"})
    assert _words(out) == [RENSHUU, STAGE] and out["mode"] == "list"


def test_an_empty_list_mines_nothing(verb, ja_episode, ja_resources_dir, tmp_path):
    # why: every word taken off (only its comment left): nothing is worth a card, even what the plan still lists
    _map(ja_resources_dir, "ja")
    _list(tmp_path, "ja", "# アイドルの単語\n")
    new = {RENSHUU, JIMUSHO, OUEN, GANBARU, STAGE, SENPAI, ISHOU}
    out = verb(ja_episode, {RENSHUU: 0, STAGE: 1}, new, {"strategy": "list"})
    assert _words(out) == []


def test_a_swap_takes_its_word_whatever_the_list_holds(monkeypatch, verb, ja_episode, ja_resources_dir, tmp_path):
    # why: Swap is the learner's own press on a card they have — its one word, on the list or not (pick's `swap`)
    _map(ja_resources_dir, "ja")
    _list(tmp_path, "ja", JA_LIST)
    monkeypatch.setattr(verbs, "_swap_spec", lambda job, lang: {"word": "先輩", "reading": "", "avoid": []})
    out = verb(ja_episode, {RENSHUU: 0}, {RENSHUU, SENPAI}, {"strategy": "list"})
    assert _words(out) == [SENPAI] and out["mode"] == "unknown"        # (Swap's, not the list's)


# --- 3. the list's spellings, kept ------------------------------------------------------------------------------------ #
def test_the_lists_spellings_hold_its_entries_the_maps_names_and_the_kana_fold(ja_resources_dir, tmp_path):
    # why: a card's word is what Anki Miner or you wrote: the entry (お伽話; 宇宙, in no episode yet, for your own
    # card), the library's name of a matched word (御伽話), or katakana folded (a card's きらきら reaches キラキラ,
    # どらま the list's ドラマ, in no episode yet); never a word off the list (夢)
    _map(ja_resources_dir, "ja")
    _list(tmp_path, "ja", "お伽話\nキラキラ\n練習\n宇宙\nドラマ\n")
    got = word_list.live("ja")
    assert {("御伽話", "オトギバナシ"), ("キラキラ", "キラキラ"), RENSHUU} <= got.keys
    assert {"お伽話", "御伽話", "きらきら", "キラキラ", "練習", "宇宙", "どらま"} <= got.spellings
    assert "夢" not in got.spellings
    assert word_list.live("ja") is got                                  # kept while the files are the same


def test_live_is_none_while_the_map_holds_none_of_the_languages_words(zh_resources_dir, tmp_path):
    _map(zh_resources_dir, "zh")
    _list(tmp_path, "ja", JA_LIST)
    assert word_list.live("ja") is None and word_list.keys("ja") == frozenset()
    assert word_list.live("zh") is None                                 # no Chinese list


# --- 4. the cap: the list's spellings ------------------------------------------------------------------------------- #
def _steps(monkeypatch, notes, made, plan, **saved):
    """`runner.Steps` over a stubbed Anki and store: `made` {note: (item, word)} Connect's cards, `plan` the last
    Generate's list (Word, Reading) in order."""
    steps = runner.Steps(dict({"connect_enabled": True, "anki_sync_decks": {"ja": ["日本語::Mining"]}}, **saved))
    steps._open = lambda _lang: contextlib.nullcontext(SimpleNamespace(item=lambda _i: None))
    monkeypatch.setattr(shelf, "made_notes", lambda store: dict(made))
    monkeypatch.setattr(shelf, "pinned_items", lambda store: set())
    monkeypatch.setattr(library, "ahead", lambda store: [])
    monkeypatch.setattr(anki_connect, "find_notes", lambda url, query: list(notes))
    monkeypatch.setattr(anki_connect, "notes_info", lambda url, ids: [])
    steps._plan_now = lambda _lang: None
    steps._list_order = lambda _lang: {k: i for i, k in enumerate(plan)}
    monkeypatch.setattr(verbs, "_results_language", lambda: "none")
    steps.cap = lambda _lang: 3
    return steps


def test_the_cap_counts_an_added_words_card_at_once_and_a_removed_ones_not(monkeypatch, ja_resources_dir, tmp_path):
    # why: SPEC § 4's cap row — Connect's cards for 事務所 and 応援 (added since the last Generate) wait as listed ones;
    # the card for 頑張る (taken off) no longer holds the cap; 先輩's never did, *Cards for every new word* on or not
    _map(ja_resources_dir, "ja")
    _list(tmp_path, "ja", JA_LIST)
    made = {1: (7, "事務所"), 2: (7, "頑張る"), 3: (7, "先輩"), 4: (7, "練習"), 5: (7, "応援")}
    steps = _steps(monkeypatch, [1, 2, 3, 4, 5], made, [RENSHUU, GANBARU], strategy="list", connect_every_word=True)
    assert steps.waiting_count("ja") == 3


def test_with_the_list_off_the_cap_counts_as_before(monkeypatch, ja_resources_dir, tmp_path):
    # why: Level chosen: the plan's words count (頑張る, 練習), the list file unread
    _map(ja_resources_dir, "ja")
    _list(tmp_path, "ja", JA_LIST)
    made = {1: (7, "事務所"), 2: (7, "頑張る"), 3: (7, "先輩"), 4: (7, "練習")}
    steps = _steps(monkeypatch, [1, 2, 3, 4], made, [RENSHUU, GANBARU], strategy="freq")
    assert steps.waiting_count("ja") == 2
    assert steps._listed_keys("ja", steps.loaded).get("頑張る") is True
    steps = _steps(monkeypatch, [1, 2, 3, 4], made, [RENSHUU, GANBARU], strategy="freq", connect_every_word=True)
    assert steps.waiting_count("ja") == 4


def test_an_emptied_list_leaves_the_cap_to_the_plans_words(monkeypatch, ja_resources_dir, tmp_path):
    # why: every word taken off: the pick sends nothing, and the cap counts as before WL-3 (the plan's 頑張る, 練習) —
    # never every waiting note, your backlog from before Connect included, as when there is no list at all
    _map(ja_resources_dir, "ja")
    _list(tmp_path, "ja", "# アイドルの単語\n")
    made = {1: (7, "事務所"), 2: (7, "頑張る"), 3: (7, "先輩"), 4: (7, "練習")}
    steps = _steps(monkeypatch, [1, 2, 3, 4], made, [RENSHUU, GANBARU], strategy="list")
    assert steps.waiting_count("ja") == 2


def test_a_list_that_cant_be_read_mines_the_plans_rows(monkeypatch, verb, ja_episode, ja_resources_dir, tmp_path):
    # why: the list gone mid-pick or over 50 MB (`word_list.read` raises): the list as the last Generate read it —
    # never every new word of the episode
    _map(ja_resources_dir, "ja")
    _list(tmp_path, "ja", JA_LIST)

    def unreadable(*_a, **_k):
        raise OSError("held by another program")
    monkeypatch.setattr(word_list, "read", unreadable)
    new = {RENSHUU, JIMUSHO, OUEN, GANBARU, STAGE, SENPAI, ISHOU}
    out = verb(ja_episode, {RENSHUU: 0, GANBARU: 1}, new, {"strategy": "list"})
    assert _words(out) == [RENSHUU, GANBARU] and out["mode"] == "list"


def test_a_level_job_keeps_to_the_list_and_says_list(monkeypatch, verb, ja_episode, ja_resources_dir, tmp_path):
    # why: a level job (Top-up) names its newly listed words; one taken off the list since is not sent, and the
    # pick says the mode it ran (`list`, the job's own)
    _map(ja_resources_dir, "ja")
    _list(tmp_path, "ja", JA_LIST)
    monkeypatch.setattr(verbs, "_level_job", lambda job, lang: {"kind": "level", "words": [GANBARU, RENSHUU]})
    new = {RENSHUU, JIMUSHO, OUEN, GANBARU, STAGE, SENPAI, ISHOU}
    out = verb(ja_episode, {RENSHUU: 0, GANBARU: 1, STAGE: 2}, new, {"strategy": "list"})
    assert _words(out) == [RENSHUU] and out["mode"] == "list"


def test_the_cap_keeps_the_plans_keys_when_the_list_cant_be_read(monkeypatch, ja_resources_dir, tmp_path):
    _map(ja_resources_dir, "ja")
    _list(tmp_path, "ja", JA_LIST)

    def unreadable(*_a, **_k):
        raise ValueError("over 50 MB")
    monkeypatch.setattr(word_list, "read", unreadable)
    made = {1: (7, "事務所"), 2: (7, "頑張る"), 3: (7, "先輩"), 4: (7, "練習")}
    steps = _steps(monkeypatch, [1, 2, 3, 4], made, [RENSHUU, GANBARU], strategy="list")
    assert steps.waiting_count("ja") == 2 and steps._listed_keys("ja", steps.loaded).get("頑張る") is True
