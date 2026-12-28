"""Reading through Torii (app/torii.py): a local AnkiConnect-compatible service that answers with Anki shut.

What a wrong answer would cost, in order:
  * a card changed through it: this piece only reads. Every writer Surasura has is tried here, through the read's own
    route and with its address typed in by hand;
  * a developer's run or a look script reading the user's own collection: from source nothing finds a real torii.json;
  * another Anki profile's words marked known;
  * anything at all changed for a learner without it: the same requests, one file looked for, never on the window's thread.

No service runs here: a fake wire (`Wire`) answers for both addresses, over real Japanese and Chinese words.
"""
import ast
import json
import os
import re
import sys
import threading
import urllib.error
from types import SimpleNamespace
from unittest import mock

import pytest

from app import anki_connect, anki_sync, path_utils, tools_entry, torii
from app.services import automation as A
from tests import cli_helpers as h
from tests.cli_helpers import same_token_store_as_the_children  # noqa: F401  (autouse)
from tests.test_anki_sync import FakeCollection, _FakeResponse
from tests.test_services_automation import _make, _settings, _settle, live  # noqa: F401

PROJECT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ANKI = "http://127.0.0.1:18765"         # the learner's AnkiConnect: only the fake wire answers
PORT = 28771                            # Torii's here (never 8770: closed to every test)
TORII = f"http://127.0.0.1:{PORT}"
WORDS = {"ja": ["老婆", "図書館", "頬杖", "金平糖"], "zh": ["图书馆", "危险", "冒险", "准备"]}

pytestmark = pytest.mark.skipif(sys.platform != "win32", reason="Torii is a Windows program: find() is None elsewhere")


class Wire:
    """Both addresses behind `urlopen`: AnkiConnect's (`anki`: a collection, None = closed) and Torii's (`torii`, up only
    while `up`). `sent`: (port, action, the thread) of every request, a `multi`'s sub-actions too."""

    def __init__(self, torii_=None, anki=None, mode="shut", profile="Yuki"):
        self.anki, self.torii, self.mode, self.profile = anki, torii_, mode, profile
        self.up, self.sent = True, []

    def __call__(self, request, timeout=None):
        payload = json.loads(request.data.decode("utf-8"))
        port = int(request.full_url.rsplit(":", 1)[1])
        for one in [payload] + list((payload.get("params") or {}).get("actions") or []):
            self.sent.append((port, one["action"], threading.current_thread().name))
        behind = self.torii if port == PORT and self.up else self.anki if port != PORT else None
        if behind is None:
            raise urllib.error.URLError(ConnectionRefusedError(10061, "No connection could be made"))
        said = {"toriiStatus": {"torii": "0.1.0", "mode": self.mode}, "getActiveProfile": self.profile}
        if payload["action"] in said:
            body = {"result": said[payload["action"]], "error": None}
            return _FakeResponse(json.dumps(body).encode("utf-8"))
        return behind(request, timeout)

    def to(self, port):
        return [action for p, action, _t in self.sent if p == port]


def _collection(lang):
    fake = FakeCollection()
    for word in WORDS[lang][:3]:
        fake.add(word)
    fake.add(WORDS[lang][3], new=True)
    return fake


def _entry(folder=None, **changed):
    """torii.json as its set-up writes it, in the run's own shared tools folder; its program a file that is there."""
    folder = folder or tools_entry.tools_dir()
    os.makedirs(folder, exist_ok=True)
    cli = os.path.join(folder, "stand-in.exe")
    with open(cli, "wb"):
        pass
    entry = {"schema": 1, "tool": "torii", "name": "Torii", "version": "0.1.0", "protocol": 1, "cli": cli, "port": PORT,
             "url": TORII, "token_file": os.path.join(folder, "token"), "mark": "torii-" + "0" * 40}
    entry.update(changed)
    with open(os.path.join(folder, "torii.json"), "w", encoding="utf-8") as f:
        json.dump({k: v for k, v in entry.items() if v is not None}, f, ensure_ascii=False)
    return entry


@pytest.fixture
def started(monkeypatch):
    """Its name in Windows and its start, stood in for: `running` says whether it runs, `starts` counts the starts."""
    state = SimpleNamespace(running=True, starts=0, wire=None)

    def start(_entry):
        state.starts += 1
        state.running = True
    monkeypatch.setattr(torii, "runs", lambda entry: state.running)
    monkeypatch.setattr(torii, "start", start)
    monkeypatch.setattr(torii, "LOOK_S", 0.0)
    return state


def _library(lang="ja", profile="Yuki"):
    """A library synced once with Anki open, on the profile `profile`."""
    h.seed_library(lang, templates=False)
    h.write_settings(target_language=lang, anki_connect_url=ANKI, anki_sync_decks={lang: ["TheBank"]},
                     anki_sync_fields={lang: []})
    state = {"last_sync": "2026-10-01T10:00:00"}
    if profile:
        state["profile"] = profile
    anki_sync._save_state(lang, state)


def _known(lang="ja"):
    with open(anki_sync._known_path(lang), encoding="utf-8") as f:
        data = json.load(f)
    return {w["dictForm"] for w in (data if isinstance(data, list) else data["words"])}


# --- where it is looked for: never a real one from a developer's run ------------------------------------------------ #
@pytest.fixture
def real(monkeypatch, tmp_path):
    """The machine's own shared tools folder, moved to a folder that holds a torii.json."""
    monkeypatch.setattr(path_utils, "_local_base", lambda: str(tmp_path / "ユーザー"))
    _entry(path_utils.tools_root())
    return path_utils.tools_root()


def _installed(monkeypatch, name=path_utils.DATA_NAME):
    monkeypatch.setattr(path_utils, "is_frozen", lambda: True)
    monkeypatch.setattr(path_utils, "data_name", lambda: name)


def test_a_look_script_from_source_never_finds_the_real_one(monkeypatch, real):
    """A script that starts the app from source, with no test root and no folder of its own."""
    monkeypatch.delenv("SURASURA_TEST_ROOT")
    monkeypatch.delenv("PYTEST_CURRENT_TEST", raising=False)
    assert torii.find() is None
    monkeypatch.setenv("HOUSEKI_TOOLS_DIR", real)               # named by hand: still the real one
    assert torii.find() is None
    monkeypatch.setenv("HOUSEKI_TOOLS_DIR", os.path.join(real, "..", "TOOLS", "."))
    assert torii.find() is None


def test_a_test_build_and_a_run_with_closed_ports_never_find_the_real_one(monkeypatch, real):
    monkeypatch.delenv("SURASURA_TEST_ROOT")
    monkeypatch.delenv("PYTEST_CURRENT_TEST", raising=False)
    _installed(monkeypatch, "Surasura-test")
    assert torii.find() is None
    _installed(monkeypatch)
    assert torii.find()["port"] == PORT, "the installed Surasura does"
    monkeypatch.setenv(anki_connect.CLOSED_ENV, "8765,8770")    # a bench ticket that starts the installed one
    assert torii.find() is None


def test_a_folder_of_its_own_is_found_and_a_closed_port_stays_closed(monkeypatch, real):
    entry = _entry()                                            # under SURASURA_TEST_ROOT
    assert torii.find() == {"port": PORT, "cli": entry["cli"], "mark": entry["mark"], "version": "0.1.0"}
    monkeypatch.setenv(anki_connect.CLOSED_ENV, f"8765, {PORT}")
    assert torii.find() is None


@pytest.mark.parametrize("changed", [
    {"protocol": 0}, {"protocol": "1"}, {"port": "8770"}, {"port": 0}, {"port": 65536}, {"port": True}, {"mark": ""},
    {"mark": None}, {"cli": r"C:\無い\torii.exe"}, {"cli": None}, {"protocol": None}])
def test_an_entry_that_cant_be_used_is_no_torii(changed):
    _entry(**changed)
    assert torii.find() is None


@pytest.mark.parametrize("body", [b"", b"[]", b"{", "{\"port\": 1}".encode("utf-16"), b"null"])
def test_a_broken_file_is_no_torii(body):
    _entry()
    with open(os.path.join(tools_entry.tools_dir(), "torii.json"), "wb") as f:
        f.write(body)
    assert torii.find() is None


# --- may it be read now ---------------------------------------------------------------------------------------------- #
CLOSED = {"ok": False, "closed": True}


def test_it_is_started_once_and_read_when_anki_is_shut(started):
    _library()
    _entry()
    started.running = False
    with mock.patch("urllib.request.urlopen", Wire(_collection("ja"))):
        assert torii.ready(CLOSED, "ja") == PORT
    assert started.starts == 1


@pytest.mark.parametrize("report", [{"ok": True}, {"ok": False, "timed_out": True, "closed": False}, {}, None,
                                    {"ok": False, "error": "Anki did not grant access"}])
def test_it_is_not_looked_for_unless_anki_is_closed(started, report):
    _library()
    _entry()
    with mock.patch.object(torii, "find", side_effect=AssertionError("looked for")):
        assert torii.ready(report, "ja") is None


@pytest.mark.parametrize("trouble, closed", [
    (ConnectionRefusedError(10061, "refused"), True), (TimeoutError("timed out"), False)])
def test_the_probe_tells_a_closed_anki_from_a_busy_one(trouble, closed):
    """A busy Anki has the collection open: Torii is not even looked for."""
    with mock.patch("urllib.request.urlopen", side_effect=urllib.error.URLError(trouble)):
        assert anki_connect.probe(ANKI)["closed"] is closed


@pytest.mark.parametrize("mode", ["open", "waiting", "blocked", None])
def test_a_torii_that_cant_read_now_is_as_none(started, mode):
    _library()
    _entry()
    with mock.patch("urllib.request.urlopen", Wire(_collection("ja"), mode=mode)):
        assert torii.ready(CLOSED, "ja") is None


@pytest.mark.parametrize("kept", ["Haru", "yuki", None])
def test_another_profiles_collection_is_never_read(started, kept):
    """The words of someone else's profile would be marked known. None kept: the next sync with Anki open keeps it."""
    _library(profile=kept)
    _entry()
    wire = Wire(_collection("ja"))
    with mock.patch("urllib.request.urlopen", wire):
        assert torii.ready(CLOSED, "ja") is None
    assert "findNotes" not in wire.to(PORT)


def test_one_that_never_comes_up_is_given_up(started, monkeypatch):
    _library()
    _entry()
    monkeypatch.setattr(torii, "START_S", 0.05)
    monkeypatch.setattr(torii, "start", lambda entry: setattr(started, "starts", started.starts + 1))
    started.running = False
    assert torii.ready(CLOSED, "ja") is None and started.starts == 1
    monkeypatch.setattr(torii, "start", mock.Mock(side_effect=OSError(5, "Access is denied")))
    assert torii.ready(CLOSED, "ja") is None


def test_its_start_is_its_program_without_a_window(monkeypatch):
    entry, said = _entry(), []
    monkeypatch.setattr(torii.subprocess, "Popen", lambda args, **k: said.append((args, k)))
    monkeypatch.setenv("_PYI_ARCHIVE_FILE", "x")
    torii.start(entry)
    (args, options), = said
    assert args == [entry["cli"], "serve"] and options["creationflags"] & torii.subprocess.CREATE_NO_WINDOW
    assert options["creationflags"] & torii.subprocess.BELOW_NORMAL_PRIORITY_CLASS, "a background sync's child"
    assert not [k for k in options["env"] if k.startswith(("_PYI", "_MEI", "PYTHON"))], "never this program's runtime"


# --- the reads --------------------------------------------------------------------------------------------------------- #
@pytest.mark.parametrize("lang", ["ja", "zh"])
def test_the_windows_sync_reads_the_studied_and_the_waiting_cards_with_anki_closed(live, started, lang):  # noqa: F811
    _library(lang)
    _entry()
    wire = Wire(_collection(lang))
    with mock.patch("urllib.request.urlopen", wire):
        auto, registry, _c, _l = _make(_settings(lang, anki_connect_url=ANKI, anki_auto_generate=False,
                                                 anki_sync_decks={lang: ["TheBank"]}, anki_sync_fields={lang: []}), lang)
        auto.activated()
        _settle(auto, registry)
    state = auto.state()
    auto.close()
    assert set(WORDS[lang][:3]) <= _known(lang) and WORDS[lang][3] not in _known(lang)
    assert anki_sync.count_backlog(lang) == 1
    assert set(wire.to(18765)) == {"requestPermission"}, "Anki is asked first, once a look, and nothing more"
    assert state.sync == A.CLOSED and state.read_at[0] == lang and state.known == anki_sync.count_known(lang)
    assert anki_sync.load_state(lang)["url"] == ANKI, "the learner's own address: the next sync stays a small one"


def test_a_sync_with_anki_open_takes_the_as_of_away(live, started):  # noqa: F811
    _library()
    _entry()
    wire = Wire(_collection("ja"))
    with mock.patch("urllib.request.urlopen", wire):
        auto, registry, _c, _l = _make(_settings(anki_connect_url=ANKI, anki_auto_generate=False,
                                                 anki_sync_decks={"ja": ["TheBank"]}, anki_sync_fields={"ja": []}))
        auto.started()
        auto.activated()
        _settle(auto, registry)
        assert auto.state().read_at is not None
        wire.anki, wire.sent = _collection("ja"), []
        auto.sync_now()
        _settle(auto, registry)
        assert auto.state().sync == A.SYNCED and auto.state().read_at is None
        assert wire.to(PORT) == [], "Anki open: nothing goes to Torii"
        auto.close()


def test_a_sync_that_read_nothing_takes_the_as_of_away(live, started):  # noqa: F811
    """Read through it once, then it is taken off the computer: the next sync waits for Anki, so the bar's Anki says the
    sync waits again (`shell`: by `read_at`), and the words read stay."""
    _library()
    entry = _entry()
    wire = Wire(_collection("ja"))
    with mock.patch("urllib.request.urlopen", wire):
        auto, registry, _c, _l = _make(_settings(anki_connect_url=ANKI, anki_auto_generate=False,
                                                 anki_sync_decks={"ja": ["TheBank"]}, anki_sync_fields={"ja": []}))
        auto.activated()
        _settle(auto, registry)
        assert auto.state().read_at is not None
        known = auto.state().known
        os.remove(os.path.join(os.path.dirname(entry["cli"]), "torii.json"))
        auto.sync_now()
        _settle(auto, registry)
        state = auto.state()
        auto.close()
    assert (state.sync, state.read_at, state.known) == (A.CLOSED, None, known)


def test_a_torii_that_goes_away_midway_is_anki_closed_and_no_failure(live, started, monkeypatch):  # noqa: F811
    _library()
    _entry()
    wire = Wire(_collection("ja"))
    find = anki_connect.find_notes

    def gone(url, query):
        wire.up = False
        return find(url, query)
    monkeypatch.setattr(anki_connect, "find_notes", gone)
    before = _known()
    with mock.patch("urllib.request.urlopen", wire):
        auto, registry, _c, _l = _make(_settings(anki_connect_url=ANKI, anki_sync_decks={"ja": ["TheBank"]}))
        auto.activated()
        _settle(auto, registry)
    job, = [v for v in registry.snapshot() if v.kind == "anki-sync"]
    auto.close()
    assert auto.state().sync == A.CLOSED and auto.state().read_at is None and job.state == "done", job
    assert _known() == before


def test_a_known_words_file_that_cant_be_written_is_said_and_never_called_a_closed_anki(live, started, monkeypatch):  # noqa: F811
    """Torii answers, the sync fails on this computer's side: the bar says so, as with Anki open."""
    _library()
    _entry()

    def locked(*_a, **_k):
        raise PermissionError(13, "ファイルは使用中です")
    monkeypatch.setattr(anki_sync, "_sync", locked)
    with mock.patch("urllib.request.urlopen", Wire(_collection("ja"))):
        auto, registry, _c, _l = _make(_settings(anki_connect_url=ANKI, anki_sync_decks={"ja": ["TheBank"]}))
        auto.activated()
        _settle(auto, registry)
    state = auto.state()
    auto.close()
    assert state.sync == A.FAILED and "ファイルは使用中です" in state.message and state.read_at is None


def test_a_read_for_the_language_just_left_keeps_its_own_as_of(live, started):  # noqa: F811
    """The language switched while it read: `read_at` names the language it is of, so neither count borrows the other's."""
    auto, _registry, _c, _l = _make(_settings("zh"), "zh")
    try:
        auto.sync.ended(anki_sync.SyncResult(added=1, total_known=4), "ja", port=PORT)
        assert auto.state().read_at[0] == "ja" and auto.state().sync == A.CLOSED
        auto.sync.ended(anki_sync.SyncResult(added=0, total_known=4), "ja")
        assert auto.state().read_at is None and auto.state().sync == A.SYNCED
    finally:
        auto.close()


def test_generates_own_read_of_the_waiting_cards(live, started):  # noqa: F811
    _library()
    _entry()
    wire = Wire(_collection("ja"))
    with mock.patch("urllib.request.urlopen", wire):
        auto, registry, _c, _l = _make(_settings(anki_connect_url=ANKI, anki_sync_decks={"ja": ["TheBank"]},
                                                 anki_sync_fields={"ja": []}))
        assert auto.sync.backlog() is None
        _settle(auto, registry)
        auto.close()
    assert anki_sync.count_backlog("ja") == 1 and wire.to(18765) == ["requestPermission"]


def test_the_command_lines_sync_and_backlog(live, started):  # noqa: F811
    _library()
    _entry()
    wire = Wire(_collection("ja"))
    with mock.patch("urllib.request.urlopen", wire):
        code, line = h.call("known-sync")
        assert code == 0 and line["backlog"] == 1 and set(WORDS["ja"][:3]) <= _known(), line
        os.remove(anki_sync._backlog_path("ja"))
        from app.cli import verbs
        verbs._backlog_read(verbs.settings(), "ja")
    assert anki_sync.count_backlog("ja") == 1


def test_the_command_line_says_anki_is_closed_when_it_goes_away_midway(live, started, monkeypatch):  # noqa: F811
    _library()
    _entry()
    wire, find = Wire(_collection("ja")), anki_connect.find_notes

    def gone(url, query):
        wire.up = False
        return find(url, query)
    monkeypatch.setattr(anki_connect, "find_notes", gone)
    before = _known()
    with mock.patch("urllib.request.urlopen", wire):
        code, line = h.call("known-sync")
    assert code != 0 and line["code"] == "anki-closed" and _known() == before, line


def test_connects_own_sync_still_waits_for_anki(live, started):  # noqa: F811
    """Connect goes on to write: it is told Anki is closed, as before (`through=False`)."""
    from app.cli import verbs
    from app.cli.contract import CliError
    _library()
    _entry()
    wire = Wire(_collection("ja"))
    with mock.patch("urllib.request.urlopen", wire), pytest.raises(CliError) as said:
        verbs.known_sync(SimpleNamespace(lang="ja", wait=1.0, full=False, force=False, through=False))
    assert said.value.code == "anki-closed" and wire.to(PORT) == []
    with open(os.path.join(PROJECT, "app", "connect", "runner.py"), encoding="utf-8") as f:
        assert "full=False, force=False, through=False)" in f.read()


# --- without it: nothing changes --------------------------------------------------------------------------------------- #
def test_without_it_the_same_requests_and_one_file_looked_for_off_the_windows_thread(live, monkeypatch):  # noqa: F811
    """A count, never a time: Anki closed, every read asks AnkiConnect once as before; torii.json is looked for once a
    read, on no thread but the job's."""
    _library()
    looks, folder = [], os.path.normcase(tools_entry.tools_dir())
    real_open = open

    def watched(path, *a, **k):
        if os.path.normcase(str(path)).startswith(folder):
            looks.append((os.path.basename(str(path)), threading.current_thread() is threading.main_thread()))
        return real_open(path, *a, **k)
    monkeypatch.setattr("builtins.open", watched)
    monkeypatch.setattr(torii, "runs", mock.Mock(side_effect=AssertionError("asked for its name")))
    monkeypatch.setattr(torii, "start", mock.Mock(side_effect=AssertionError("started")))
    wire, before = Wire(), _known()
    with mock.patch("urllib.request.urlopen", wire):
        auto, registry, _c, _l = _make(_settings(anki_connect_url=ANKI, anki_sync_decks={"ja": ["TheBank"]}))
        auto.activated()
        _settle(auto, registry)
        assert wire.to(18765) == ["requestPermission"] and looks == [("torii.json", False)]
        assert auto.sync.backlog() is None
        _settle(auto, registry)
        assert wire.to(18765) == ["requestPermission"] * 2 and looks == [("torii.json", False)] * 2
        state = auto.state()
        auto.close()
        assert (state.sync, state.message, state.read_at) == (A.CLOSED, "Anki is closed", None) and _known() == before
        code, line = h.call("known-sync")
        assert code == 3 or line["code"] == "anki-closed", line


def test_with_anki_open_no_file_is_looked_for_at_all(live, monkeypatch):  # noqa: F811
    _library()
    monkeypatch.setattr(torii, "find", mock.Mock(side_effect=AssertionError("looked for")))
    wire = Wire(anki=_collection("ja"))
    with mock.patch("urllib.request.urlopen", wire):
        auto, registry, _c, _l = _make(_settings(anki_connect_url=ANKI, anki_auto_generate=False,
                                                 anki_sync_decks={"ja": ["TheBank"]}, anki_sync_fields={"ja": []}))
        auto.activated()
        _settle(auto, registry)
        assert auto.state().sync == A.SYNCED and set(WORDS["ja"][:3]) <= _known()
        auto.close()


# --- no write, whatever is pressed ---------------------------------------------------------------------------------------- #
def _writers():
    """Every way Surasura writes Anki, by name -> call(url): the plan's list, each through its own code."""
    from app.connect import decks, sentence_audio, swap, tidy, undo
    from modules.junban import ankiconnect as junban
    notes, sw, td = sentence_audio.AnkiConnectNotes, swap.AnkiSwap, tidy.AnkiConnectTidy
    return {
        "junban flags": lambda u: junban.set_flags(u, [(1, 3)]),
        "junban suspend": lambda u: junban.suspend(u, [1]),
        "junban unsuspend": lambda u: junban.unsuspend(u, [1]),
        "junban positions": lambda u: junban.set_due(u, [(1, 5)]),
        "junban fields": lambda u: junban.update_notes(u, {1: {"Hint": "図書館"}}),
        "junban tags": lambda u: junban.add_tags(u, [1], "surasura"),
        "junban tags off": lambda u: junban.remove_tags(u, [1], "surasura"),
        "swap new card": lambda u: sw(u).add_note({"deckName": "TheBank"}),
        "swap tags": lambda u: sw(u).add_tags([1], "t"),
        "swap tags off": lambda u: sw(u).remove_tags([1], "t"),
        "swap suspend": lambda u: sw(u).suspend([1]),
        "swap unsuspend": lambda u: sw(u).unsuspend([1]),
        "swap flag": lambda u: sw(u).set_flag([1], 3),
        "card sound file": lambda u: notes(u).store("a.mp3", "AAAA"),
        "card sound field": lambda u: notes(u).update(1, {"SentenceAudio": "[sound:a.mp3]"}),
        "card sound tag": lambda u: notes(u).tag([1], "t"),
        "card sound delete": lambda u: notes(u).delete_media("a.mp3"),
        "connect undo": lambda u: undo.AnkiConnectUndo(u).delete_notes([1]),
        "connect undo file": lambda u: undo.AnkiConnectUndo(u).delete_media("a.mp3"),
        "connect deck": lambda u: decks._change(u, [1], "TheBank"),
        "tidy move": lambda u: td(u).change_deck([1], "TheBank"),
        "tidy delete deck": lambda u: td(u).delete_deck("x"),
        "tidy export": lambda u: anki_connect.invoke("exportPackage", u, deck="x", path="x.apkg"),
        "tidy import": lambda u: anki_connect.invoke("importPackage", u, path="x.apkg"),
        "connect's name tags": lambda u: anki_connect.invoke("addTags", u, notes=[1], tags="t"),
        "connect's cards without media": lambda u: anki_connect.invoke("deleteNotes", u, notes=[1]),
        "known signal undo": lambda u: anki_connect.invoke("unsuspend", u, cards=[1]),
        "a new deck": lambda u: anki_connect.invoke("createDeck", u, deck="図書館"),
        "AnkiWeb": lambda u: anki_connect.sync(u),
        "deck options": lambda u: anki_connect.save_deck_config(u, {"id": 1}),
    }


WRITERS = ["junban flags", "junban suspend", "junban unsuspend", "junban positions", "junban fields", "junban tags",
           "junban tags off", "swap new card", "swap tags", "swap tags off", "swap suspend", "swap unsuspend", "swap flag",
           "card sound file", "card sound field", "card sound tag", "card sound delete", "connect undo",
           "connect undo file", "connect deck", "tidy move", "tidy delete deck", "tidy export", "tidy import",
           "connect's name tags", "connect's cards without media", "known signal undo", "a new deck", "AnkiWeb",
           "deck options"]


def test_the_list_of_writers_is_whole():
    assert WRITERS == list(_writers())


@pytest.mark.parametrize("name", WRITERS)
def test_no_writer_reaches_it(name):
    """Holding the write lock, as each does: through the read's route, and with Torii's address typed in by hand. The
    same call to AnkiConnect goes out, so the refusal is Torii's and not a call that would never have been sent."""
    _entry()
    call, wire = _writers()[name], Wire(FakeCollection(), anki=FakeCollection())
    with mock.patch("urllib.request.urlopen", wire), anki_connect.writer("a test"):
        for url, port in ((ANKI, PORT), (TORII, None)):
            try:
                with anki_connect.through(port):
                    call(url)
            except anki_connect.AnkiError as e:
                assert e.kind == "refused" or "refused" in str(e) or "Torii" in str(e) or "while Anki is closed" in str(e), e
        writes = [a for a in wire.to(PORT) if a not in anki_connect.READ_ACTIONS and a != "multi"]
        assert writes == [] and wire.to(18765) == []
        try:
            call(ANKI)
        except anki_connect.AnkiError:
            pass
        assert [a for a in wire.to(18765) if a not in anki_connect.READ_ACTIONS], "the call does write"


@pytest.mark.parametrize("changed", [{"cli": "C:/消えた/torii.exe"}, {"protocol": 0}, {"mark": ""}],
                         ids=["its-program-gone", "an-older-entry", "no-name"])
def test_its_address_is_known_from_an_entry_that_cant_be_used(changed):
    """Nothing is read through such an entry, but a service still answering on its port is Torii all the same."""
    _entry(**changed)
    assert torii.find() is None and torii.at(TORII) and not torii.at(ANKI)
    wire = Wire(FakeCollection(), anki=FakeCollection())
    with mock.patch("urllib.request.urlopen", wire), anki_connect.writer("a test"), \
            pytest.raises(anki_connect.AnkiError) as said:
        anki_connect.invoke("addTags", TORII, notes=[1], tags="図書館")
    assert said.value.kind == "refused" and wire.sent == []


def _source(folders=("app", "modules")):
    for top in folders:
        for folder, dirs, files in os.walk(os.path.join(PROJECT, top)):
            dirs[:] = [d for d in dirs if d not in ("tests", "__pycache__", "node_modules")]
            for name in files:
                if name.endswith(".py"):
                    path = os.path.join(folder, name)
                    with open(path, encoding="utf-8") as f:
                        yield os.path.relpath(path, PROJECT).replace(os.sep, "/"), f.read()


def test_every_action_the_source_names_is_a_read_or_refused():
    """The list above is by hand: a writer added later is in the source, so its action is tried here as well."""
    named = set()
    for _path, text in _source():
        named |= set(re.findall(r"""invoke\(\s*["'](\w+)["']""", text))
        named |= set(re.findall(r"""["']action["']:\s*["'](\w+)["']""", text))
    writes = sorted(named - anki_connect.READ_ACTIONS - {"multi"})
    assert {"addNote", "updateNoteFields", "deleteNotes", "changeDeck"} <= set(writes), writes
    wire = Wire(FakeCollection())
    with mock.patch("urllib.request.urlopen", wire), anki_connect.writer("a test"), anki_connect.through(PORT):
        for action in writes:
            for name, params in ((action, {}), ("multi", {"actions": [{"action": "findNotes"}, {"action": action}]}),
                                 ("multi", {"actions": [{"action": "multi", "params": {"actions": [{"action": action}]}}]})):
                with pytest.raises(anki_connect.AnkiError) as said:
                    anki_connect._send(name, ANKI, 5, params)
                assert said.value.kind == "refused", (name, action)
    assert wire.sent == []


def test_anki_has_one_way_out():
    """The refusal stands in `anki_connect._send`: no other file opens a connection to this computer for Anki."""
    posts = [path for path, text in _source() if '"version": API_VERSION' in text or "AnkiConnect-User" in text]
    assert posts == ["app/anki_connect.py"]
    with open(os.path.join(PROJECT, "app", "anki_connect.py"), encoding="utf-8") as f:
        text = f.read()
    assert text.count("urllib.request.urlopen(") == 1


def test_the_route_is_the_threads_own_and_ends_with_its_block():
    _entry()
    wire, seen = Wire(FakeCollection(), anki=FakeCollection()), []
    with mock.patch("urllib.request.urlopen", wire):
        with anki_connect.through(PORT):
            other = threading.Thread(target=lambda: seen.append(anki_connect.find_notes(ANKI, "deck:x")))
            other.start()
            other.join()
            assert wire.to(18765) == ["findNotes"] and wire.to(PORT) == []
            with anki_connect.through(None):
                anki_connect.find_notes(ANKI, "deck:x")
            assert wire.to(PORT) == ["findNotes"]
        with pytest.raises(ValueError):
            with anki_connect.through(PORT):
                raise ValueError
        anki_connect.find_notes(ANKI, "deck:x")
    assert wire.to(18765) == ["findNotes"] * 2


def test_anki_miner_is_never_sent_there(tmp_path):
    """Anki Miner writes its cards itself, past `_send`: a batch is refused before the lock, and its set-up is never
    given Torii's address."""
    from app.connect import anki_miner
    from app.services import anki_miner_setup
    _entry()
    with mock.patch.object(anki_miner, "_mine_held", side_effect=AssertionError("mined")), \
            pytest.raises(anki_miner.AnkiMinerError) as said:
        anki_miner.mine_batch("anki-miner", "ja", 1, None, None, [], None, None, str(tmp_path), TORII)
    assert said.value.kind == "refused" and str(said.value) == torii.ONLY_READS
    with mock.patch.object(anki_miner, "settings_export", return_value={"configured": True, "settings": {}}), \
            mock.patch.object(anki_miner_setup, "_import", side_effect=AssertionError("written")):
        out = anki_miner_setup._write_settings({"path": "anki-miner", "profile": "p"}, {"anki_connect_url": TORII}, "ja",
                                               {"anki": {}}, str(tmp_path), None, None)
    assert out["answer"] == ("failed", torii.ONLY_READS)


def test_nothing_imports_ankis_engine_or_the_service_itself():
    """Its own code and Anki's engine carry another licence and never run inside Surasura: HTTP only."""
    for path, text in _source():
        if "anki" not in text and "torii" not in text:
            continue
        for node in ast.walk(ast.parse(text)):
            names = [a.name for a in node.names] if isinstance(node, ast.Import) else \
                [node.module or ""] if isinstance(node, ast.ImportFrom) and not node.level else []
            assert not {n.split(".")[0] for n in names} & {"anki", "aqt", "torii", "torii_client"}, path
