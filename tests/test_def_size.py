"""*Meaning size* (DEF-SIZE, Sonic 2026-12-19: the journey's meanings were too small for his eyes; PROVISIONAL): one key,
`meaning_size`, in the journey's one settings table (`journey_settings`), read by every place that shows a word's
meaning — the journey page's Meaning pane and kanji hover, Settings' picture, and next the Stats page's word card.

What a wrong answer would cost: anyone who never touches it seeing a different page (the default must be today's
size); a hand-edited or garbage value crashing a reader or blowing the meanings up past the column; the page's A− / A+
writing a value Settings can't light, or one export / import loses; a second key for the same thing.
"""
import json
import math
import os
import types

import pytest

from app import path_utils, settings_manager, settings_placement
from app.qt import settings_catalog as catalog
from app.qt import settings_strings as S
from app.services import journey_settings as J
from app.services import settings_io

KEY = J.MEANING_SIZE
RESOURCES = os.path.join(os.path.dirname(os.path.abspath(__file__)), "Test Resources", "settings")


def _fixture(name):
    with open(os.path.join(RESOURCES, name), encoding="utf-8") as f:
        return json.load(f)


def _install(settings):
    path = path_utils.get_settings_path()
    with open(path, "w", encoding="utf-8") as f:
        json.dump(settings, f, ensure_ascii=False, indent=4)
    return path


# --- the key: one, in the journey's table, today's size by default ------------------------------------------------ #
def test_the_meaning_size_is_one_key_in_the_journeys_table_and_its_default_is_todays_size():
    # 100 % for a fresh profile and an old settings.json alike: nothing changes for anyone who never touches it
    assert KEY == "meaning_size" and KEY in J.KEYS and KEY in J.LOOKS      # a look: applied in the page, no re-render
    assert settings_manager.DEFAULT_SETTINGS[KEY] == 100
    assert J.page_value({}, KEY) == 100 and J.page_value(settings_manager.DEFAULT_SETTINGS, KEY) == 100
    assert J.meaning_scale({}) == 1.0
    assert J.MEANING_SIZES == (90, 100, 115, 130, 150, 175, 200)        # ~90–200 %, in steps A− / A+ walk
    assert settings_placement.PLACED[KEY] == "neither"                 # never a run's or a render's
    from app import analyzer
    for language in ("ja", "zh"):                                      # no run signs it: a pick never re-analyses
        assert analyzer.settings_signature({KEY: 175}, language) == analyzer.settings_signature({}, language)
        assert analyzer._journey_fingerprint(language, {KEY: 175}) == analyzer._journey_fingerprint(language, {})
    from app import journey_render
    assert journey_render.HEAD_SETTINGS["meaning_size"] == KEY         # the page reads it from its head by this name
    # one key for "definition size": no twin under another name
    assert not {"journey_meaning_size", "definition_size", "journey_definition_size"} & set(
        settings_manager.DEFAULT_SETTINGS)


@pytest.mark.parametrize("settings_file", ["settings_ja_before_journey_v3.json", "settings_zh_before_journey_v3.json"])
def test_an_older_settings_file_reads_todays_size(settings_file):
    # ja + zh: a learner's settings.json from before the key reads 100 % (no write on load)
    old = _fixture(settings_file)
    assert KEY not in old
    assert J.page_value(old, KEY) == 100 and J.meaning_scale(old) == 1.0


# --- the clamp: a hand-edited number snapped into the steps; anything else the default ---------------------------- #
@pytest.mark.parametrize("held, reads", [
    (90, 90), (100, 100), (115, 115), (200, 200),                     # a step as it is
    (150.0, 150),                                                       # a float a hand edit wrote
    (120, 115), (123, 130), (107, 100), (108, 115),                     # between steps: the nearest (a tie: the smaller)
    (95, 90), (140, 130), (122.5, 115),                                 # the ties themselves
    (400, 200), (201, 200), (1e9, 200),                                 # past the top: the top
    (10 ** 400, 200), (-10 ** 400, 90),                                 # a 400-digit hand edit (json reads an int): no raise
    (89, 90), (10, 90), (0, 90), (-50, 90),                             # under the bottom: the bottom
])
def test_a_hand_edited_number_is_clamped_to_the_ends_and_snapped_to_the_nearest_step(held, reads):
    assert J.page_value({KEY: held}, KEY) == reads
    assert J.meaning_scale({KEY: held}) == reads / 100
    assert catalog._one({KEY: held}, KEY, "ja") == reads                # Settings lights the step the page reads


@pytest.mark.parametrize("garbage", [None, True, False, "150", "big", "", [], {}, [150], {"size": 150},
                                     float("nan"), float("inf"), float("-inf")])
def test_a_missing_or_garbage_value_falls_back_to_todays_size(garbage):
    assert J.page_value({KEY: garbage}, KEY) == 100
    assert J.meaning_scale({KEY: garbage}) == 1.0
    assert catalog._one({KEY: garbage}, KEY, "zh") == 100


def test_meaning_scale_never_raises_on_settings_that_are_not_a_mapping():
    for settings in (None, [], "settings", 3):
        assert J.meaning_scale(settings) == 1.0


# --- the door: the page's A− / A+ and its ⚙ write only the steps -------------------------------------------------- #
class _Service:
    def __init__(self, settings=None):
        self.sets, self._settings = [], settings or {}

    def set(self, changes, update=None, now=False, keys=()):
        self.sets.append(dict(changes))

    def get(self):
        return self._settings


def _app(service):
    return types.SimpleNamespace(services=types.SimpleNamespace(settings=service))


def test_the_pages_press_writes_its_step_through_the_windows_settings():
    service = _Service()
    for step in J.MEANING_SIZES:
        assert J.door_route({"key": KEY, "value": step}, _app(service)) == {"saved": step}
    assert service.sets == [{KEY: step} for step in J.MEANING_SIZES]


@pytest.mark.parametrize("value", [120, 115.0, 250, 0, True, "115", None, [115], float("nan")])
def test_the_door_refuses_a_value_that_is_not_a_step_and_writes_nothing(value):
    from app import door
    service = _Service()
    with pytest.raises(door.RouteError) as raised:
        J.door_route({"key": KEY, "value": value}, _app(service))
    assert raised.value.kind == "refused" and service.sets == []


def test_the_read_back_carries_the_meaning_size_as_the_page_reads_it():
    # the page catches up with a change made in Settings (or by hand) at its next state: snapped, never garbage
    app = types.SimpleNamespace(services=types.SimpleNamespace(settings=_Service({KEY: 130})))
    assert J.door_state("ja", None, app)[KEY] == 130
    app = types.SimpleNamespace(services=types.SimpleNamespace(settings=_Service({KEY: "huge"})))
    assert J.door_state("zh", None, app)[KEY] == 100


# --- Settings: one row in the Journey page chapter, its steps' words ---------------------------------------------- #
def test_settings_has_one_row_for_it_beside_word_and_sentence_size_with_each_step_named():
    row = catalog.ROW["journey_meaning_size"]
    # a menu (as *Sentences per word*'s ten steps): seven steps side by side are wider than the chapter's column beside
    # its picture, and the chapter would stack (test_settings_slab_layout)
    assert row.section == "journey" and row.kind == "select" and row.keys == (KEY,) and not row.adv
    assert tuple(row.options) == J.MEANING_SIZES
    ids = [r.id for r in catalog.rows("journey") if not r.adv and r.id not in catalog.PICTURES]
    assert ids.index("journey_meaning_size") == ids.index("journey_sentence_size") + 1
    assert [label for _v, label, _l in catalog.options(row, {}, "ja")] == [f"{n} %" for n in J.MEANING_SIZES]
    assert sorted(S.OPTIONS["journey_meaning_size"]) == list(J.MEANING_SIZES)
    assert [r.id for r in catalog.ROWS if KEY in r.keys] == ["journey_meaning_size"]    # placed once
    for word in ("meaning size", "definition", "bigger"):                # the search finds it by what he'd type
        assert "journey_meaning_size" in catalog.find(word, {}, "ja"), word


@pytest.mark.parametrize("language", ["ja", "zh"])
def test_a_pick_in_settings_writes_only_the_meaning_size_and_reset_puts_back_100(language):
    row = catalog.ROW["journey_meaning_size"]
    changes, update = catalog.change(row, {}, language, 150)
    assert changes == {KEY: 150} and update is None
    assert catalog.reset_changes(catalog.rows("journey"), {KEY: 150}, language).get(KEY) == 100


# --- export / import carry it (settings_io: the whole file, never merged) ----------------------------------------- #
@pytest.mark.parametrize("settings_file", ["settings_ja_before_journey_v3.json", "settings_zh_before_journey_v3.json"])
def test_export_and_import_carry_the_meaning_size(tmp_path, settings_file):
    data = _fixture(settings_file)
    data[KEY] = 175
    _install(data)
    out = tmp_path / "設定.json"
    assert settings_io.export(out).ok
    exported = json.loads(out.read_text(encoding="utf-8"))
    assert exported["settings"][KEY] == 175
    plan = settings_io.read(out, isdir=lambda p: True)
    assert plan.settings[KEY] == 175 and J.page_value(plan.settings, KEY) == 175


def test_an_imported_garbage_meaning_size_reads_todays_size_and_never_breaks_the_import(tmp_path):
    data = _fixture("settings_ja_before_journey_v3.json")
    data[KEY] = "enormous"
    _install(data)
    out = tmp_path / "settings.json"
    assert settings_io.export(out).ok
    plan = settings_io.read(out, isdir=lambda p: True)
    assert J.page_value(plan.settings, KEY) == 100 and not math.isnan(J.meaning_scale(plan.settings))
