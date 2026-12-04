"""AUTO-SAY (PROVISIONAL words): when Automatic moves the level to another band, the learner is told once.

Generate is where Automatic moves (`analyzer` → `library_store.record_auto_band`, which now also keeps the band it moved
from and that band's words now); `library_store.read_auto_move` reads that move back; *Needs you* says it once a move
(`services/needs._auto_entry`, its *OK* answering it for good).

What a wrong answer would cost a learner: a list that quietly grows from 812 words to 4,431 (or shrinks) with nothing
saying why; a notice on the very first pick, when nothing moved; a notice that never goes after *OK*, or one that never
comes back for the next move; a move to a rarer level described as fewer words; Connect's line ("your cards waiting
stay at your limit") said to a learner with Connect off.
"""
import json
import os
import shutil
from pathlib import Path
from unittest.mock import patch

import pytest

from app import analyzer, library_store as ls, word_selection
from app.services import needs as service
from tests.test_library_store_support import LANGUAGES, migrated, roots


# --- the store: the move is kept beside the band, read back once ------------------------------------------------- #

@pytest.mark.parametrize("language", LANGUAGES)
def test_a_move_from_a_remembered_band_is_kept_and_read_back(language):
    # Why: the window can only say "was 812" if Generate kept it; the band itself must read as before (the second
    # threshold, the re-plan's signature) and keep moving nothing else (bookkeeping: no version moves).
    store = migrated(language)
    data_dir, user_files_dir = roots(language)
    state = store.versions()["state_version"]
    assert ls.record_auto_band(language, data_dir, user_files_dir, "rare", 4431, was=("common", 812))
    assert ls.read_auto_band(language, data_dir) == "rare"
    move = ls.read_auto_move(language, data_dir)
    assert move["band"] == "rare" and move["words"] == 4431
    assert move["was"] == {"band": "common", "words": 812}
    assert isinstance(move["at"], str) and move["at"]
    assert store.versions()["state_version"] == state, "bookkeeping: no version moves"
    store.close()


@pytest.mark.parametrize("language", LANGUAGES)
def test_a_first_pick_or_a_same_band_record_is_no_move(language):
    # Why: Automatic switched on (or a library's first Generate) picks a band with nothing before it — saying "moved"
    # then would be wrong. A `was` naming the same band is no move either.
    store = migrated(language)
    data_dir, user_files_dir = roots(language)
    assert ls.read_auto_move(language, data_dir) is None, "nothing recorded yet"
    assert ls.record_auto_band(language, data_dir, user_files_dir, "uncommon", 1093)
    assert ls.read_auto_move(language, data_dir) is None, "a first pick: no move"
    assert ls.record_auto_band(language, data_dir, user_files_dir, "uncommon", 1093, was=("uncommon", 1093))
    assert ls.read_auto_move(language, data_dir) is None, "the same band: no move"
    assert ls.record_auto_band(language, data_dir, user_files_dir, "rare", 2210, was=(None, None))
    assert ls.read_auto_move(language, data_dir) is None, "nothing remembered before: no move"
    store.close()


@pytest.mark.parametrize("language", LANGUAGES)
def test_each_side_refuses_a_same_band_move_on_its_own(language):
    # Why: the record never writes a "move" to the band it is already on, and the read never says one from a row
    # that names the same band twice (a hand edit, an older writer) — each guard holds without the other.
    store = migrated(language)
    data_dir, user_files_dir = roots(language)
    assert ls.record_auto_band(language, data_dir, user_files_dir, "rare", 4431, was=("rare", 4431))
    assert "was" not in ls._auto_row(language, data_dir), "the record keeps no same-band move"
    store.bookkeeping({"auto_band": json.dumps({"band": "rare", "words": 4431, "at": "2026-12-03T20:30:00Z",
                                                "was": {"band": "rare", "words": 4431}})}, copy_carries=True)
    assert ls.read_auto_band(language, data_dir) == "rare"
    assert ls.read_auto_move(language, data_dir) is None, "the read says no same-band move"
    store.close()


@pytest.mark.parametrize("language", LANGUAGES)
def test_switching_automatic_off_forgets_the_move_too(language):
    # Why: the move lives in the band's own row, so `forget_auto_band` (Automatic off) takes it with it — switched on
    # again months later, an old move is never said.
    store = migrated(language)
    data_dir, user_files_dir = roots(language)
    assert ls.record_auto_band(language, data_dir, user_files_dir, "rare", 4431, was=("common", 812))
    assert ls.forget_auto_band(language, data_dir, user_files_dir)
    assert ls.read_auto_move(language, data_dir) is None
    store.close()


@pytest.mark.parametrize("language", LANGUAGES)
def test_no_store_means_no_move(language):
    # Why: JSON mode or a library never built — nothing to read, never an error.
    data_dir, _user_files_dir = roots(language)
    assert ls.read_auto_move(language, data_dir) is None
    assert not os.path.exists(ls.library_db_path(language, data_dir))


# --- Generate: the move it makes is the move it records ------------------------------------------------------------ #

SPREAD_BANDS_PPM = {"core": 2400, "common": 1200, "occasional": 750, "uncommon": 520,
                    "rare": 400, "very_rare": 290, "native": 1}       # (test_selection_integration's: a ladder on a
#                                                                       library this small)


@pytest.fixture
def library_env(project_root, request):
    """samples/<lang> as the sandbox's library, with no known words — as the app reads it."""
    language = request.param
    root = Path(os.environ["SURASURA_TEST_ROOT"])
    shutil.copytree(os.path.join(project_root, "samples", language), str(root / "data" / language))
    uf = root / "User Files" / language
    uf.mkdir(parents=True)
    (uf / "KnownWord.json").write_text(json.dumps({"words": []}), encoding="utf-8")
    (root / "results").mkdir()
    return root, language


def _select(root, **selection):
    from app import settings_manager
    (root / "settings.json").write_text(json.dumps({"logic": {"selection": selection}}), encoding="utf-8")
    analyzer.LOGIC["selection"] = settings_manager.load_settings()["logic"]["selection"]


def _generate(root, language):
    results = root / "results"
    with patch("app.analyzer.RESULTS_DIR", str(results)), \
         patch("app.analyzer.OUTPUT_CSV", str(results / "priority_learning_list.csv")), \
         patch("app.analyzer.OUTPUT_STATS", str(results / "file_statistics.txt")), \
         patch("app.analyzer.OUTPUT_PROGRESSIVE", str(results / "progressive_learning_list.csv")), \
         patch("sys.argv", ["analyzer.py", "--language", language]):
        analyzer.main()


@pytest.mark.parametrize("library_env", LANGUAGES, indirect=True)
def test_generate_records_the_band_it_moved_from_and_its_words(library_env):
    # Why: the notice's numbers are Generate's own — the band Automatic chose and the band it left, with that band's
    # words now (the old level fell under the line, so it holds fewer). A rerun that keeps the band records nothing
    # new, so the same move is never said twice. The line is past every band here, so Automatic takes the rarest.
    root, language = library_env
    _select(root, band="very_rare", bands_ppm=SPREAD_BANDS_PPM)
    _generate(root, language)                                   # the token store and the library store, built
    data_dir, user_files = str(root / "data" / language), str(root / "User Files" / language)
    assert ls.maintain(language, data_dir, user_files, from_folders=True) == ls.EXIT_DONE
    assert ls.record_auto_band(language, data_dir, user_files, "core", 10)
    assert ls.read_auto_move(language, data_dir) is None, "the remembered band alone is no move"
    _select(root, band="very_rare", bands_ppm=SPREAD_BANDS_PPM, auto=True, auto_max_words=10 ** 6)
    _generate(root, language)                                   # Core is under the line: Automatic moves on
    move = ls.read_auto_move(language, data_dir)
    assert move is not None, "a move from a remembered band is recorded"
    order = word_selection.BANDS_ORDER
    assert move["was"]["band"] == "core" and order.index(move["band"]) > order.index("core")
    assert ls.read_auto_band(language, data_dir) == move["band"]
    assert isinstance(move["was"]["words"], int) and 0 < move["was"]["words"] < move["words"],         "Core's own words now, fewer than the rarer level's"
    _generate(root, language)                                   # nothing changed: the same band, no new record
    assert ls.read_auto_move(language, data_dir) == move


# --- Needs you: the card, its words and its answer ------------------------------------------------------------------ #

def _move(band="rare", words=4431, was="common", was_words=812, at="2026-12-03T20:30:00Z"):
    return {"band": band, "words": words, "at": at, "was": {"band": was, "words": was_words}}


def _card(**kw):
    out = service.entries(None, **kw)
    return next((e for e in out if e.kind == service.AUTO_MOVED), None)


def test_a_move_to_a_rarer_level_says_its_new_size_and_the_old_one():
    # Why: Sonic's words, PROVISIONAL — the level by its friendly name, the list's size now and before.
    e = _card(auto_move=_move())
    assert e.title == "Automatic moved to Rare: 4,431 words on your list (was 812)."
    assert e.say == "More words per episode."
    assert e.actions == ("auto_ok", "auto_level") and e.unseen
    assert e.key == f"{service.AUTO_MOVED}:2026-12-03T20:30:00Z"


def test_with_connect_on_a_rarer_level_names_the_limit_cards_wait_at():
    # Why: Connect's raise mines the newly listed words under *Keep up to* (connect/level.py): the learner is told
    # the cards don't flood in. No limit (0) says that instead of "at your limit (Keep up to 0)".
    assert _card(auto_move=_move(), cards_on=True, cap=300).say == \
        "More words per episode; your cards waiting stay at your limit (Keep up to 300)."
    assert _card(auto_move=_move(), cards_on=True, cap=1500).say.endswith("(Keep up to 1,500).")
    assert _card(auto_move=_move(), cards_on=True, cap=0).say == \
        "More words per episode; Keep up to has no limit, so each one can get a card."
    assert _card(auto_move=_move(), cards_on=False, cap=300).say == "More words per episode."


def test_a_move_back_to_a_commoner_level_says_so_too():
    # Why: both directions (Sonic) — new content can grow a commoner band past the second threshold; the words that
    # left keep their cards (N38: lowering mines nothing and deletes nothing).
    back = _move(band="uncommon", words=1180, was="rare", was_words=4431)
    e = _card(auto_move=back)
    assert e.title == "Automatic moved to Uncommon: 1,180 words on your list (was 4,431)."
    assert e.say == "Fewer words per episode."
    assert _card(auto_move=back, cards_on=True, cap=300).say == \
        "Fewer words per episode; the words that left keep their cards."
    assert e.data["rarer"] is False and _card(auto_move=_move()).data["rarer"] is True


def test_a_move_whose_old_size_is_unknown_names_the_old_level_instead():
    # Why: a band the settings' ladder no longer has can't be counted; the card still says where it moved from.
    e = _card(auto_move=_move(band="very_rare", words=6100, was="common", was_words=None))
    assert e.title == "Automatic moved to Very Rare: 6,100 words on your list (was Common)."
    assert e.data["rarer"] is True


def test_ok_answers_one_move_and_the_next_move_asks_again():
    # Why: told once a move — *OK* records the move's own key; another move (a new time) is a new card.
    first = _card(auto_move=_move())
    assert _card(auto_move=_move(), answered={first.key}) is None
    assert _card(auto_move=_move(at="2026-11-28T09:00:00Z"), answered={first.key}) is not None
    assert service.answer_keys(first) == [first.key]
    assert _card(auto_move=_move(), seen={first.key}).unseen is False


def test_no_move_or_a_record_it_cant_say_makes_no_card():
    # Why: a hand-edited or partial row never breaks the page.
    assert _card() is None
    assert _card(auto_move={"band": "rare", "words": 10, "at": "x"}) is None
    assert _card(auto_move=_move(was="rare")) is None
    assert _card(auto_move=dict(_move(), words="many")) is None


def test_the_card_has_no_later_menu():
    # Why: its *OK* already ends it; *Not now* / *Stop asking* would say the same thing twice.
    assert service.AUTO_MOVED in service.NO_LATER and service.AUTO_MOVED in service.KINDS
