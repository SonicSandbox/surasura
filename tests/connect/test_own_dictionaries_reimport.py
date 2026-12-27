"""After an update of Anki Miner (3.14 reads another dictionary index) the learner's own dictionaries need its window's
*Reimport All* once: told apart from its catalogue's, said before the update and where the cards wait, and the wait
ends by itself. Anki Miner's folders are only read."""
import json
import os
import sqlite3

import pytest

from app import own_dicts
from app.connect import actions, am_release, anki_miner, kick, runner, setup
from app.connect.ledger import Ledger
from app.services import anki_miner_setup as M
from app.services import needs as service
from tests.connect.fake_steps import FakeSteps
from tests.connect.test_setup import FEATURES_37, StandInAnki, _by_id, _settings, _synced_once

JA = {"jmdict-english": "JMdict [2026-11-15]", "kotowaza": "故事ことわざの辞典", "daijirin": "大辞林 第四版"}
WORDS = {"1": [["上層部", "ジョウソウブ"]], "2": [["一生懸命", "イッショウケンメイ"]]}
ZH = {"cc-cedict": "CC-CEDICT", "xiandai": "现代汉语词典"}


def _stale(*names):
    """Anki Miner's own words for them (3.15's `resource_staleness.format_stale_family_message`)."""
    joined = ", ".join(f"'{n}'" for n in names)
    return (f"Dictionar{'ies' if len(names) > 1 else 'y'} {joined} need{'' if len(names) > 1 else 's'} reimport after "
            "the app upgrade — Settings → Dictionaries → More → Reimport All")


def _failed(message, *names):
    return {n: {"name": n, "ok": False, "message": message} for n in names or ("dictionary", "resources")}


class Home:
    def __init__(self, root):
        self.root = root

    def dictionary(self, slot, name, index=6, sidecar=True):
        folder = self.root / "dicts" / slot
        folder.mkdir(parents=True, exist_ok=True)
        meta = {"schema_version": str(index), "source_name": name}
        (folder / "meta.json").unlink(missing_ok=True)
        if sidecar:
            (folder / "meta.json").write_text(json.dumps(meta, ensure_ascii=False), encoding="utf-8")
        else:
            conn = sqlite3.connect(folder / "index.sqlite")
            conn.execute("CREATE TABLE meta (key TEXT, value TEXT)")
            conn.executemany("INSERT INTO meta VALUES (?, ?)", meta.items())
            conn.commit()
            conn.close()

    def config(self, chain, off=(), file="gui_config.json", **more):
        entries = [{"kind": "indexed", "dict_id": i, "enabled": i not in off} for i in chain]
        path = self.root / file
        path.parent.mkdir(exist_ok=True)
        path.write_text(json.dumps(dict({"language": "ja", "active_profile_id": "p-main", "dictionary_chain": entries},
                                        **more), ensure_ascii=False), encoding="utf-8")

    def files(self):
        return {str(p): p.read_bytes() for p in self.root.rglob("*") if p.is_file()}


@pytest.fixture
def home(tmp_path, monkeypatch):
    root = tmp_path / "anki miner"
    root.mkdir()
    monkeypatch.setenv("ANKI_MINER_HOME", str(root))
    made = Home(root)
    for slot, name in {**JA, **ZH}.items():
        made.dictionary(slot, name)
    parked = [{"kind": "indexed", "dict_id": i, "enabled": True} for i in ZH]
    made.config(JA, language_stash={"zh": {"dictionary_chain": parked}})
    return made


@pytest.mark.parametrize("language, names, own", [
    ("ja", ["JMdict [2026-11-15]"], []),                                # the catalogue's alone: its setup rebuilds it
    ("ja", list(JA.values()), ["故事ことわざの辞典", "大辞林 第四版"]),
    ("zh", ["CC-CEDICT"], []),
    ("zh", list(ZH.values()), ["现代汉语词典"]),                          # the language its window isn't mining now
])
def test_the_learners_own_dictionaries_are_told_from_the_catalogues(home, language, names, own):
    before = home.files()
    waiting = own_dicts.to_reimport(_failed(_stale(*names)), language)
    assert [d["name"] for d in waiting.values()] == own
    assert home.files() == before, "read only"


def test_a_dictionary_with_no_sidecar_a_disabled_one_and_another_profiles_chain(home):
    home.dictionary("daijirin", "大辞林 第四版", sidecar=False)
    home.config(["jmdict-english", "daijirin", "kotowaza"], off=("kotowaza",), file="profiles/p-s.json")
    waiting = own_dicts.to_reimport(_failed(_stale("大辞林 第四版")), "ja", "p-s")
    assert waiting == {"daijirin": {"name": "大辞林 第四版", "index": 6}}
    assert "kotowaza" not in own_dicts.enabled("ja", "p-s") and "kotowaza" in own_dicts.enabled("ja", "p-main")


def test_a_named_dictionary_not_found_on_disk_is_its_windows_and_other_troubles_are_not(home):
    assert own_dicts.to_reimport(_failed(_stale("明鏡国語辞典")), "ja") == {"": None}
    assert own_dicts.to_reimport(_failed("No offline dictionary is enabled."), "ja") == {}
    assert own_dicts.to_reimport({}, "ja") == {}
    assert own_dicts.reimported({"": None}, "ja") is None, "never told as done"


def test_a_file_read_mid_write_or_a_slot_being_replaced_never_reads_as_done(home):
    waiting = own_dicts.to_reimport(_failed(_stale("故事ことわざの辞典")), "ja")
    settings = home.root / "gui_config.json"
    whole = settings.read_bytes()
    settings.write_bytes(whole[:40])
    assert own_dicts.reimported(waiting, "ja") is None
    settings.write_bytes(whole)
    (home.root / "dicts" / "kotowaza" / "meta.json").unlink()
    assert own_dicts.reimported(waiting, "ja") is None
    home.dictionary("kotowaza", "故事ことわざの辞典", index=7)
    assert own_dicts.reimported(waiting, "ja") is True


def test_two_dictionaries_of_one_name_wait_only_for_the_older_index(home):
    home.dictionary("kotowaza-2", "故事ことわざの辞典", index=7)
    home.config([*JA, "kotowaza-2"])
    waiting = own_dicts.to_reimport(_failed(_stale("故事ことわざの辞典")), "ja")
    assert set(waiting) == {"kotowaza"}


# --- the set-up check ----------------------------------------------------------------------------------------------- #
def _check(monkeypatch, miner, items, language="ja"):
    StandInAnki(monkeypatch)
    _synced_once(language)
    miner.plan(app="3.15.0", features=FEATURES_37, profiles=[{"id": "p-main", "name": "メイン", "active": True}],
               check={"ready": False, "items": [{"name": "anki", "ok": True, "message": None}] + list(items.values())})
    return _by_id(setup.checks(_settings(miner), language))["anki_miner_setup"]


def test_only_the_catalogues_left_stays_finish_its_setup_and_says_the_reason_once(monkeypatch, fake_miner, home):
    check = _check(monkeypatch, fake_miner, _failed(_stale("JMdict [2026-11-15]")))
    assert check["setup"] is True and check["do"] == setup.SETUP_DO and not check.get("reimport")
    assert check["say"].count(setup.STALE_WORDS) == 1 and "Reimport All" not in check["say"]


def test_the_learners_own_ask_for_reimport_all_and_never_for_finish_its_setup(monkeypatch, fake_miner, home):
    check = _check(monkeypatch, fake_miner, _failed(_stale(*JA.values())))
    assert check["reimport"] is True and not check.get("setup") and not check.get("update") and check["blocks"]
    assert check["say"] == setup.REIMPORT_SAY.format(named=": 故事ことわざの辞典 and 1 more")
    assert "Reimport All" in check["do"] and "nothing to open" not in check["do"]
    runs = []
    monkeypatch.setattr(anki_miner, "run_setup", lambda *a, **k: runs.append(a))
    monkeypatch.setattr(M, "_busy", lambda: False)
    result, said = M.finish_setup(_settings(fake_miner), "ja")
    assert result == M.SET_UP_REST and "Reimport All" in said and runs == [], "no download on a press"


def test_what_surasura_sets_itself_comes_first_without_the_catalogues_download(monkeypatch, fake_miner, home):
    items = dict(_failed(_stale(*JA.values())), **_failed("no deck chosen", "deck"))
    check = _check(monkeypatch, fake_miner, items)
    assert check["setup"] is True and check["items"] == ["deck"] and check["do"] == setup.SETTINGS_DO


# --- before a batch, and Connect's wait ------------------------------------------------------------------------------ #
def _preflight(monkeypatch, items):
    monkeypatch.setattr(anki_miner, "check", lambda *a, **k: {"ready": not items, "items": list(items.values())})
    return anki_miner.preflight("AnkiMiner.exe", "ja", "", known=({"app": "3.15.0", "features": []}, "p-main"))


def test_a_batch_is_refused_as_a_reimport_only_for_the_learners_own(monkeypatch, home):
    with pytest.raises(anki_miner.AnkiMinerError) as e:
        _preflight(monkeypatch, _failed(_stale(*JA.values())))
    assert (e.value.kind, e.value.message) == ("reimport", setup.REIMPORT_NEED)
    need = runner._miner_wait_or_needs(e.value)
    assert need.kind == runner.REIMPORT_NEED and need.whole and set(need.waiting[0]) == {"kotowaza", "daijirin"}
    with pytest.raises(anki_miner.AnkiMinerError) as e:
        _preflight(monkeypatch, _failed(_stale("JMdict [2026-11-15]")))
    assert e.value.kind == "setup" and "Reimport All" not in e.value.message


def test_the_wait_ends_by_itself_once_they_are_reimported(home, tmp_path):
    """Connect looks again while it runs (never parked for its next start), picks nothing while the dictionaries are
    as they were, and the line goes the moment they are done."""
    waiting = {i: {"name": JA[i], "index": 6} for i in ("kotowaza", "daijirin")}
    need = runner.Needs(runner.REIMPORT_NEED, setup.REIMPORT_NEED, whole=True)
    need.waiting = (waiting, "p-main")
    tries, looks, gone = [], [], []

    class Steps(FakeSteps):
        def mine(self, lang, job, picked, words, attempt):
            tries.append(job["item_id"])
            if own_dicts.reimported(waiting, "ja", "p-main") is not True:
                raise need
            gone.append(ledger.needs("ja", listed=False) == [])
            return super().mine(lang, job, picked, words, attempt)

    with Ledger(str(tmp_path / "ledger.sqlite")) as ledger:
        def sleep(_seconds):
            looks.append((len(tries), [n["kind"] for n in ledger.needs("ja")]))
            if len(looks) in (3, 4):
                slot = ("kotowaza", "daijirin")[len(looks) - 3]
                home.dictionary(slot, JA[slot], index=7)
        steps = Steps(str(tmp_path), {"line": {"ja": [1, 2]}, "queue": {"ja": [1, 2]}, "words": WORDS})
        runner.run({}, ["ja"], steps=steps, ledger=ledger, sleep=sleep, looks=6)
        assert looks[:4] == [(1, [runner.REIMPORT_NEED])] * 4, "asked once, then only looked at, one of two done too"
        assert gone and all(gone), "the line goes as they are done, not only once a card is made"
        assert [j["state"] for j in ledger.jobs("ja")] == ["done", "done"], "both episodes, the first one tried too"


# --- *Finish its setup*: the episodes that waited go on -------------------------------------------------------------- #
SETUP_SAY = "Anki Miner's setup isn't finished — dictionary: to be built again after its update"


def _waits_on_setup(ledger):
    ledger.need("ja", actions.SETUP_NEED, SETUP_SAY)
    for item, resume, reason in ((1, None, SETUP_SAY), (2, "mining", SETUP_SAY), (3, None, "Anki isn't open.")):
        ledger.set_state(ledger.queue("ja", item, "line", None), "waiting", reason=reason, resume=resume)


def _states(ledger):
    return {j["item_id"]: (j["state"], j["resume"], j["reason"]) for j in ledger.jobs("ja")}


@pytest.mark.parametrize("done", [True, False])
def test_a_finished_setup_lets_every_episode_that_waited_on_it_go_on(tmp_path, done):
    """Only those; one part-way keeps its step (never its cards made again); the line stays while something is left."""
    path = str(tmp_path / "ledger.sqlite")
    with Ledger(path) as ledger:
        _waits_on_setup(ledger)
    assert actions.setup_finished("ja", done=done, path=path) == 2
    with Ledger(path) as ledger:
        assert _states(ledger) == {1: ("queued", None, None), 2: ("waiting", "mining", None),
                                   3: ("waiting", None, "Anki isn't open.")}
        assert [n["kind"] for n in ledger.needs("ja")] == ([] if done else [actions.SETUP_NEED])
        parked = {j["id"]: None for j in ledger.jobs("ja")}

        class Kicked(FakeSteps):
            def kicked(self):
                return True
        runner._woken(Kicked(str(tmp_path), {}), ledger, parked)
        assert [ledger.job_by_id(j)["item_id"] for j in parked] == [3], "a running Connect tries them at this kick"
    assert actions.setup_finished("zh", path=path) == 0 and actions.setup_finished("ja", path=path + "none") == 0


@pytest.mark.parametrize("result, waited, kicked, done", [
    ("set-up", 2, 1, True), ("ready", 2, 1, True), ("rest", 2, 1, False), ("set-up", 0, 0, True),
    ("failed", 2, 0, None), ("busy", 2, 0, None), ("ask", 2, 0, None)])
def test_connect_is_woken_only_by_a_setup_that_ended_with_episodes_waiting(monkeypatch, result, waited, kicked, done):
    kicks, asked = [], []
    monkeypatch.setattr(kick, "kick", kicks.append)
    monkeypatch.setattr(actions, "setup_finished", lambda language, done: asked.append((language, done)) or waited)
    monkeypatch.setattr(M, "finish_setup", lambda *a, **k: (result, None))
    monkeypatch.setattr(M, "_FAILED", set())
    assert M.finish_setup_as_job(None, {"a": 1}, "ja") == (result, None)
    assert len(kicks) == kicked and asked == ([] if done is None else [("ja", done)])


# --- where it is said ------------------------------------------------------------------------------------------------ #
def test_needs_you_opens_anki_miner_for_it():
    record = {"jobs": [], "gaps": [], "needs": [{"id": 4, "kind": runner.REIMPORT_NEED, "say": setup.REIMPORT_NEED,
                                                 "item": None, "at": "2026-12-26T18:00:00", "seen_at": None}]}
    entry = next(e for e in service.entries(None, connect=record) if e.data.get("connect"))
    assert entry.title == setup.REIMPORT_NEED and entry.actions == ("open_miner", "dismiss")


@pytest.mark.parametrize("approved, names", [("3.13.0", []), ("3.15.0", ["故事ことわざの辞典", "大辞林 第四版", "现代汉语词典"])])
def test_the_update_names_what_it_leaves_to_reimport_before_it(monkeypatch, home, approved, names):
    monkeypatch.setattr(am_release, "APPROVED", approved)
    assert am_release.reimports() == names
    assert len(am_release.reimports(own=False)) == (2 if names else 0), "its own two: Finish its setup's"
    from app.qt import wizard_strings as W
    body = W.install_body(am_release.reimports())
    assert (body == W.INSTALL_ASK_BODY) is not bool(names) and ("(3)" in body) is bool(names)
    for slot, name in {**JA, **ZH}.items():
        home.dictionary(slot, name, index=7)
    assert am_release.reimports() == [], "done once: never asked again"


def test_no_anki_miner_folder_asks_nothing(monkeypatch, tmp_path):
    monkeypatch.setenv("ANKI_MINER_HOME", os.path.join(str(tmp_path), "none"))
    monkeypatch.setattr(am_release, "APPROVED", "3.15.0")
    assert am_release.reimports() == [] and own_dicts.enabled("ja") == {}
