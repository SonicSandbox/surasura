"""`surasura-cli phone` (app/cli/phone_verb.py): the results file by hand, and the listener without the window. It
isn't there until the phone is (`app.piyo_phone.available`)."""
import io
import json
import threading

import pytest

from app import practice_rounds as pr
from app.cli import __main__ as cli
from app.cli import phone_verb
from app.piyo_phone import PREVIEW, server
from tests.test_piyo_phone_results import _file, _keep, _played


@pytest.fixture(autouse=True)
def preview(monkeypatch):
    monkeypatch.setenv(PREVIEW, "1")


def _run(*argv):
    out = io.StringIO()
    code = cli.main(["phone", *argv], out=out)
    return code, [json.loads(line) for line in out.getvalue().splitlines()]


def _results(tmp_path, content):
    path = tmp_path / "from the phone.piyoresults"
    path.write_text(content if isinstance(content, str) else json.dumps(content, ensure_ascii=False), encoding="utf-8")
    return str(path)


def test_a_results_file_comes_in_and_says_how_many_rounds(tmp_path):
    round_id = _keep()
    path = _results(tmp_path, _file(_played(round_id), "not a round"))
    code, (answer,) = _run("import", path)
    assert code == 0 and answer["received"] == 1 and len(answer["problems"]) == 1
    assert len(pr.load("ja", round_id)["results"]) == 3
    assert _run("import", path)[1][0]["received"] == 1 and len(pr.load("ja", round_id)["results"]) == 3


@pytest.mark.parametrize("content", ["", "not json", "[]", '{"format": "other"}'])
def test_another_file_is_a_failure_in_words(tmp_path, content):
    code, (answer,) = _run("import", _results(tmp_path, content))
    assert code == 1 and answer["type"] == "error" and "results file" in answer["message"]


def test_a_file_that_is_not_there_is_a_failure_in_words(tmp_path):
    assert _run("import", str(tmp_path / "no.piyoresults"))[0] == 1


def test_hidden_it_refuses_and_reads_nothing(tmp_path, monkeypatch):
    monkeypatch.delenv(PREVIEW)
    round_id = _keep()
    assert _run("import", _results(tmp_path, _file(_played(round_id))))[0] != 0
    assert not pr.load("ja", round_id).get("results")
    assert cli.VERBS["phone"][2] is False                       # nor in --help


def test_serve_shows_a_link_and_ends_when_its_caller_goes(monkeypatch):
    monkeypatch.setattr(phone_verb, "HOST", "127.0.0.1")
    monkeypatch.setattr(server, "local_address", lambda: "192.168.20.100")
    monkeypatch.setattr(server, "PORTS", (0,))
    waited = threading.Event()
    monkeypatch.setattr(phone_verb, "_until_done", lambda: waited.set())
    code, lines = _run("serve", "--progress")
    assert code == 0 and waited.is_set()
    assert lines[0]["type"] == "progress" and lines[0]["step"].startswith("piyo-link:192.168.20.100:")


def test_serve_without_a_network_says_so(monkeypatch):
    monkeypatch.setattr(server, "local_address", lambda: None)
    assert _run("serve")[0] == 1
