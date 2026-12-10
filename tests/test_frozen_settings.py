"""The window's frozen settings read as the file holds them (FROZEN-READS, 3.0.27; `app/services/settings.py`'s
`freeze`, `FrozenDict`, `FrozenList`).

What a wrong answer would cost a learner: the window hands its readers a frozen copy of settings.json, and a reader
that asks `isinstance(value, dict)` (or `list`) of a mapping proxy (or a tuple) quietly took its fallback — *Needs you*
said "Keep up to 300" for a *Keep up to* set per language, *Spoilers* always read *Allowed*, *Sentences from* read
nothing. Each was a right reader handed a value that wasn't what the file holds. The guard here is on the container
itself: every one the settings service hands out is a `dict` or a `list`, so a reader written the plain way, now or
later, reads it right — and refuses every change, so nothing reads a value someone changed behind the service's back.

Real settings files under the test's own root (SURASURA_TEST_ROOT); real deck, folder and title names, ja and zh.
"""
import copy
import json
import pickle

import pytest

from app import settings_manager
from app.services import settings as service_module
from app.services.settings import FrozenDict, FrozenList, SettingsService
from tests import services_helpers as h

# Each language's own values, as Settings writes them (one value per language: D31) beside one shared by both.
HELD = {
    "ja": {"target_language": "ja",
           "connect_backlog_cap": {"ja": 120, "zh": 45},
           "connect_video_folders": {"ja": ["D:/アニメ/ぼっち・ざ・ろっく！", "D:/アニメ/葬送のフリーレン"],
                                     "zh": ["D:/影视/繁花"]},
           "anki_sync_decks": {"ja": ["日本語::Mining", "日本語::文法"], "zh": ["中文::生词"]},
           "known_from_anki": ["suspended", "marked"]},
    "zh": {"target_language": "zh",
           "connect_backlog_cap": {"ja": 120, "zh": 45},
           "connect_video_folders": {"ja": ["D:/アニメ/ぼっち・ざ・ろっく！"], "zh": ["D:/影视/繁花", "D:/影视/狂飙"]},
           "anki_sync_decks": {"ja": ["日本語::Mining"], "zh": ["中文::生词", "中文::成语"]},
           "known_from_anki": ["flag:1"]},
}
CAP = {"ja": 120, "zh": 45}

DICT_CHANGES = (("__setitem__", ("k", 1)), ("__delitem__", ("k",)), ("clear", ()), ("pop", ("k",)), ("popitem", ()),
                ("setdefault", ("k", 1)), ("update", ({"k": 1},)), ("__ior__", ({"k": 1},)))
LIST_CHANGES = (("__setitem__", (0, 1)), ("__delitem__", (0,)), ("__iadd__", ([1],)), ("__imul__", (2,)),
                ("append", (1,)), ("extend", ([1],)), ("insert", (0, 1)), ("pop", ()), ("remove", (1,)), ("clear", ()),
                ("sort", ()), ("reverse", ()))


def containers(value, path="settings"):
    """Every dict and list in a settings value, with where it sits."""
    if isinstance(value, dict):
        yield path, value
        for k, v in value.items():
            yield from containers(v, f"{path}.{k}")
    elif isinstance(value, (list, tuple)):
        yield path, value
        for i, v in enumerate(value):
            yield from containers(v, f"{path}[{i}]")


def service_for(language):
    h.write_settings(HELD[language])
    return SettingsService(delay=0.0)


@pytest.mark.parametrize("language", ["ja", "zh"])
def test_every_container_the_settings_service_hands_out_is_a_dict_or_a_list_and_refuses_changes(language):
    # The whole tree, the defaults filled in (load_settings) and a change not yet written laid over it — every
    # container a reader can be handed. A tuple or a mapping proxy anywhere is the bug class back.
    service = service_for(language)
    service.set({"logic.selection.band": "rare", "anki_sync_fields": {language: ["Expression", "Sentence"]}})
    frozen = service.get()
    before = json.dumps(frozen, ensure_ascii=False, sort_keys=True)
    seen = {"dict": 0, "list": 0}
    for path, c in containers(frozen):
        if isinstance(c, dict):
            assert type(c) is FrozenDict, f"{path} is a {type(c).__name__}, not a read-only dict"
            changes, seen["dict"] = DICT_CHANGES, seen["dict"] + 1
        else:
            assert type(c) is FrozenList, f"{path} is a {type(c).__name__}, not a read-only list"
            changes, seen["list"] = LIST_CHANGES, seen["list"] + 1
        for name, args in changes:
            with pytest.raises(TypeError):
                getattr(c, name)(*args)
    assert seen["dict"] > 10 and seen["list"] > 5, f"the walk reached too little of the settings: {seen}"
    assert json.dumps(frozen, ensure_ascii=False, sort_keys=True) == before, "a refused change left no trace"
    assert frozen["anki_sync_fields"][language] == ["Expression", "Sentence"], "the pending change is read"


@pytest.mark.parametrize("language", ["ja", "zh"])
def test_a_frozen_copy_writes_and_thaws_as_the_file_holds_it(language):
    # json.dumps (a report, a child's settings), thaw (code that changes its copy), pickle / deepcopy (a worker's
    # argument): each sees the file's values, and thaw's copy is plain all the way down.
    service = service_for(language)
    frozen = service.get()
    assert json.loads(json.dumps(frozen, ensure_ascii=False)) == settings_manager.load_settings()
    plain = service_module.thaw(frozen)
    assert plain == frozen
    for path, c in containers(plain):
        assert type(c) in (dict, list), f"thaw left {path} a {type(c).__name__}"
    plain["connect_backlog_cap"][language] = 7                     # thaw's copy is the caller's to change
    assert frozen["connect_backlog_cap"][language] == CAP[language]
    for again in (pickle.loads(pickle.dumps(frozen)), copy.deepcopy(frozen), copy.copy(frozen)):
        assert again == frozen and type(again) is FrozenDict
        assert type(again["anki_sync_decks"][language]) is FrozenList
    shown = frozen["connect_video_folders"][language]
    assert hash(shown) == hash(tuple(shown)), "hashable as the tuple it replaces"
    assert type(shown + ["D:/x"]) is list and type(dict(frozen)) is dict, "what's made from it is plain"


@pytest.mark.parametrize("language", ["ja", "zh"])
def test_a_frozen_value_set_back_is_written_plain(language):
    # A window that hands a value it read straight back to `set` (Settings' revert, an import's keep) writes it.
    service = service_for(language)
    service.set({"connect_video_folders": service.get()["connect_video_folders"]})
    assert service.flush(10)
    assert h.read_settings()["connect_video_folders"] == HELD[language]["connect_video_folders"]


@pytest.mark.parametrize("language", ["ja", "zh"])
def test_keep_up_to_per_language_reads_its_own_number_from_the_frozen_copy(language):
    # The AUTO-SAY line's read (`needs._cap` → `settings_values.cap_of`) and Settings' write (`cap_value`): read
    # through the window's frozen copy, each language's own cap — never 300, never the other language's dropped.
    from app.connect import settings_values
    frozen = service_for(language).get()
    assert settings_values.cap_of(frozen["connect_backlog_cap"], language) == CAP[language]
    other = "zh" if language == "ja" else "ja"
    assert settings_values.cap_value(frozen["connect_backlog_cap"], language, 80) == {language: 80, other: CAP[other]}
    pytest.importorskip("PyQt6")
    from app.qt import needs
    assert needs._cap(frozen, language) == CAP[language]


@pytest.mark.parametrize("language", ["ja", "zh"])
def test_a_list_that_holds_dicts_and_lists_is_frozen_all_the_way_down(language):
    # No default setting nests a dict or a list inside a list today, but settings.json is the learner's to edit and a
    # module's to extend: a list of {deck, fields} handed out with its inner dicts changeable would let one reader
    # change what every other reader sees. freeze() walks lists as deep as dicts.
    held = {"ja": [{"deck": "日本語::Mining", "fields": ["Expression", "Sentence"]}, [["ぼっち", "ぼっち・ざ・ろっく！"]]],
            "zh": [{"deck": "中文::生词", "fields": ["Hanzi", "Sentence"]}, [["繁花", "繁花 第1集"]]]}[language]
    frozen = service_module.freeze({"nested": held})
    for path, c in containers(frozen):
        assert type(c) in (FrozenDict, FrozenList), f"{path} is a {type(c).__name__}, not read-only"
    with pytest.raises(TypeError):
        frozen["nested"][0]["fields"].append("Audio")
    with pytest.raises(TypeError):
        frozen["nested"][1][0].append("x")
    assert service_module.thaw(frozen) == {"nested": held}
