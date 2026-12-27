"""The recommended dictionaries ready again in the press that updates Anki Miner, and what stands on *Needs you* after:
rebuilt by Anki Miner's own setup, once, only where that leaves the learner's own order and switches as they are; a
finished one's line goes whatever Anki shows; another Anki profile's decks are never taken for Connect's."""
import pytest

from app import own_dicts
from app.connect import anki_miner, runner, setup
from app.connect.ledger import Ledger
from app.services import anki_miner_setup as M
from tests.connect.fake_steps import FakeSteps
from tests.connect.test_own_dictionaries_reimport import JA, WORDS, ZH, _failed, _stale, home  # noqa: F401  (home)
from tests.connect.test_setup import FEATURES_37, StandInAnki, _by_id, _settings, _synced_once

NO_DECK = "The deck '日本語::Mining' does not exist in Anki."


@pytest.fixture
def other_profile(monkeypatch, fake_miner, home):  # noqa: F811
    """Connect works in 日本語; Anki is open on 中文, which has neither its deck nor its note type."""
    monkeypatch.setattr(M, "_busy", lambda: False)
    anki = StandInAnki(monkeypatch, profile="日本語")
    _synced_once()
    setup.keep_profile("日本語")
    anki.profile = "中文"

    def plan(items):
        fake_miner.plan(app="3.15.0", features=FEATURES_37, profiles=[{"id": "p-main", "name": "メイン", "active": True}],
                        check={"ready": False, "items": [{"name": "anki", "ok": True, "message": None}]
                               + list(items.values())})
        return _settings(fake_miner)
    return plan


def test_another_profile_open_its_missing_deck_is_never_asked_about(monkeypatch, other_profile):
    settings = other_profile(_failed(NO_DECK, "deck"))
    wrote = []
    monkeypatch.setattr(M, "_write_settings", lambda *a: wrote.append(a) or {"answer": None, "settings": {}, "said": ""})
    check = _by_id(setup.checks(settings, "ja"))["anki_miner_setup"]
    assert check["state"] == "waiting" and not check.get("setup") and "日本語" in check["say"]
    result, said = M.finish_setup(settings, "ja")
    assert wrote == [], "no deck of the other profile is offered or written"
    assert result == M.SET_UP_REST and "日本語" in said and "中文" in said, said


# --- a finished re-import's line ------------------------------------------------------------------------------------- #
@pytest.mark.parametrize("why", ["Anki isn't open.", 'Waiting for Anki\'s profile "日本語": "中文" is open.'])
@pytest.mark.parametrize("asked_this_run", [True, False])
def test_a_finished_reimport_goes_while_anki_is_closed_or_on_another_profile(home, tmp_path, monkeypatch,  # noqa: F811
                                                                            why, asked_this_run):
    """Done is done, in the Connect that asked and in one started since."""
    from app.connect import am_release
    monkeypatch.setattr(am_release, "installed", lambda: "3.15.0")
    waiting = {"kotowaza": {"name": JA["kotowaza"], "index": 6}}
    with Ledger(str(tmp_path / "ledger.sqlite")) as ledger:
        ledger.need("ja", runner.REIMPORT_NEED, setup.REIMPORT_NEED, standing=True)
        steps = FakeSteps(str(tmp_path), {"line": {"ja": [1]}, "queue": {"ja": [1]}, "words": WORDS, "blocked": why})
        if asked_this_run:
            steps.reimports = {"ja": (setup.REIMPORT_NEED, (waiting, "p-main"))}
        runner.run({}, ["ja"], steps=steps, ledger=ledger, sleep=lambda _s: None, looks=1)
        assert [n["kind"] for n in ledger.needs("ja", listed=False)] == [runner.REIMPORT_NEED], "not done: it stays"
        for slot, name in JA.items():
            home.dictionary(slot, name, index=7)
        runner.run({}, ["ja"], steps=steps, ledger=ledger, sleep=lambda _s: None, looks=1)
        assert ledger.needs("ja", listed=False) == []
        assert ledger.jobs("ja")[0]["reason"] == why, "the episode waits for Anki alone now"


# --- the update's press makes the recommended ones ready ------------------------------------------------------------- #
LISTS = {"frequency_chain": ["jpdbv2-u32d5", "jiten"], "pitch_chain": ["kanjium-pitch"]}


def _lists(home, off=(), missing=()):  # noqa: F811
    for chain, folder in (("frequency_chain", "freqs"), ("pitch_chain", "pitch")):
        for slot in LISTS[chain]:
            if slot not in missing:
                (home.root / folder / slot).mkdir(parents=True, exist_ok=True)
                (home.root / folder / slot / "index.sqlite").write_bytes(b"")
    return {chain: [{"source_id": s, "enabled": s not in off} for s in slots] for chain, slots in LISTS.items()}


@pytest.mark.parametrize("why, chain, off, missing, twin, keeps", [
    ("only the recommended one", ["jmdict-english"], (), (), None, True),
    ("their own behind it", list(JA), (), (), None, True),
    ("their own first: setup would move JMdict before it", ["daijirin", "jmdict-english"], (), (), None, False),
    ("a list switched off would be switched on", ["jmdict-english"], ("jiten",), (), None, False),
    ("a list never taken would be downloaded", ["jmdict-english"], (), ("jiten",), None, False),
    ("an older JMdict of their own would be deleted", ["jmdict-english"], (), (), "JMdict [2024-03-01]", False),
    ("another of its family stays", ["jmdict-english"], (), (), "JMnedict [2024-03-01]", True)])
def test_the_rebuild_runs_by_itself_only_where_it_changes_nothing_of_theirs(home, why, chain, off,  # noqa: F811
                                                                            missing, twin, keeps):
    home.config(chain, **_lists(home, off, missing))
    if twin:
        home.dictionary("jmdict-2024", twin)
    before = home.files()
    assert own_dicts.rebuild_keeps("ja") is keeps, why
    assert home.files() == before, "read only"


@pytest.fixture
def updated(monkeypatch, home):  # noqa: F811
    """Anki Miner 3.15 just installed over 3.13's dictionaries; its `setup` stood in for: it rebuilds the slot."""
    zh = {"dictionary_chain": [{"kind": "indexed", "dict_id": i, "enabled": True} for i in ("cc-cedict", "xiandai")]}
    home.config(JA, language_stash={"zh": zh}, **_lists(home))      # (zh: its frequency list was never taken)
    got = {"runs": [], "follow": [], "busy": False}
    slots = {"ja": "jmdict-english", "zh": "cc-cedict"}

    def run_setup(path, language, profile, progress, on_poll=None):
        got["runs"].append((language, profile))
        if got.get("fails"):
            raise anki_miner.AnkiMinerError("failed", got["fails"])
        home.dictionary(slots[language], {**JA, **ZH}[slots[language]], index=7)
    from app.connect import am_release
    monkeypatch.setattr(anki_miner, "run_setup", run_setup)
    monkeypatch.setattr(am_release, "installed", lambda: "3.15.0")
    monkeypatch.setattr(M, "_connect_profile", lambda settings: ("AnkiMiner.exe", {}, "p-main"))
    monkeypatch.setattr(M, "_busy", lambda: got["busy"])
    monkeypatch.setattr(M, "_go_on", lambda *a: None)
    monkeypatch.setattr(setup, "follow_install", lambda settings, language, force=False, kick=True:
                        got["follow"].append((setup.HELD.is_set(), kick)))
    setup.HELD.set()
    yield got
    setup.HELD.clear()


def test_the_recommended_one_is_ready_in_the_same_press_and_their_own_untouched(updated, home):  # noqa: F811
    from app.services.jobs import JobRegistry
    own = {p: b for p, b in home.files().items() if "jmdict-english" not in p}
    registry = JobRegistry()
    assert M.begin_rebuild({}) is True and setup.HELD.is_set(), "Connect isn't started under it"
    assert setup.follow_in_background({}, "ja", "3.15.0") is None
    assert M.rebuild_after_update(registry, {}, "ja") == (M.REBUILT, None)
    assert updated["runs"] == [("ja", "p-main")], "Chinese would gain a list: left to its press"
    assert {p: b for p, b in home.files().items() if "jmdict-english" not in p} == own
    assert updated["follow"] == [(False, True)], "then Connect goes on, once"
    assert [j.state for j in registry.snapshot()] == ["done"]
    setup.HELD.set()
    assert M.begin_rebuild({}) is False and not setup.HELD.is_set(), "done once: a second update rebuilds nothing"


def test_its_window_open_is_waited_for_and_what_it_rebuilt_is_not_downloaded_again(updated, home):  # noqa: F811
    from app.services.jobs import JobRegistry
    updated["busy"], registry, bar = True, JobRegistry(), []

    def looked(_seconds):
        bar.append([j.label for j in registry.live()])
        if len(bar) == 3:
            for slot, name in JA.items():
                home.dictionary(slot, name, index=7)        # (Reimport All, pressed there)
            updated["busy"] = False
    assert M.rebuild_after_update(registry, {}, "ja", sleep=looked) == (M.REBUILT, None)
    assert updated["runs"] == [] and bar == [[M.REBUILD_OWN_WAITS]] * 3


def test_stopped_or_offline_the_old_state_stands_and_connect_goes_on_to_say_it(updated):
    from app.services.jobs import JobRegistry
    registry = JobRegistry()
    updated["busy"] = True
    answer = M.rebuild_after_update(registry, {}, "ja", sleep=lambda _s: registry.cancel(registry.live()[0].id))
    assert answer == (M.CANCELLED, None) and updated["runs"] == []
    updated.update(busy=False, fails="Anki Miner's setup didn't finish — JMdict: no internet")
    assert M.rebuild_after_update(registry, {}, "ja") == (M.SETUP_FAILED, updated["fails"])
    assert updated["follow"] == [(False, True)] * 2 and "ja" not in M._FAILED, "Finish its setup is still offered"


@pytest.mark.parametrize("result", [M.CANCELLED, M.BUSY, M.OPENED_RELEASES])
def test_an_install_that_didnt_finish_lets_the_follower_go(monkeypatch, result):
    from app.services.jobs import JobRegistry
    monkeypatch.setattr(M, "install", lambda p, c, e, confirm: confirm() and setup.HELD.is_set() and result)
    assert M.install_as_job(JobRegistry(), None, None, None, confirm=lambda: True) == result
    assert not setup.HELD.is_set()
