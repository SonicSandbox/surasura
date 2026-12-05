"""UPDATE-SAYS (3.0.25): the update check says when it couldn't check, and finds the release another way.

A Send report (3.0.23, two starts after 3.0.24 was published) showed no offer and no trace of why: any failure of the
check — GitHub's API refusing (its 60 calls an hour per address), the network, a bad answer, or an exception in a step
only a built program takes — ended as "no update", in silence. What a wrong answer here would cost:
  * a learner stuck on an old version with no way to see why, or to try again but a restart;
  * a release taken from the download link without its signature checked (the fallback must fail closed as the API's
    way does: unsigned or tampered → FULL, told only, nothing installed);
  * a test spending the developer's GitHub quota — every "GitHub" here is a loopback server or a local release folder
    (the rehearsal switch's way), and `SURASURA_NO_UPDATE_CHECK` still means no request at all.

The GitHub stand-in is a real HTTP server on 127.0.0.1: the API's refusals come back as real HTTP answers with GitHub's
own rate-limit headers, through the checker's real urllib code — nothing between the checker and the socket is faked.
"""
import email.message
import json
import os
import socket
import threading
import time
import urllib.error
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import unquote

import pytest

from app import __version__
from app import ed25519
from app import update_checker as uc
from app import updater
from app.services import updates as U
from tests import services_helpers as h
from tests.test_services_updates import FakeSettings, _app_release, world  # noqa: F401  (world: the fixture)
from tests.test_update_format3 import SEED, release, rehearsal  # noqa: F401  (the signed 3.0.1 release folder)

REPO = "SonicSandbox/surasura"
# The real functions, kept before the `world` fixture stands in for them (a test that needs the real path puts them back)
REAL_GET_UPDATE_INFO = uc.get_update_info
REAL_CAN_AUTO_APPLY = updater.can_auto_apply


def _closed_port():
    """A loopback port nothing listens on (its connection refused: the network's "no answer")."""
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


class GitHub:
    """GitHub on loopback: the API's latest-release answer as `api` says (a status with its headers, bad JSON, or a
    slow answer), and the release folder `folder` behind the download links (`releases/latest/download/<name>`,
    `releases/download/v<version>/<name>`); None → every download 404s. Every request's path is kept, in order."""

    def __init__(self):
        self.api = ("status", 200, {})
        self.folder = None
        self.version = "3.0.1"
        self.paths = []
        github = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def do_GET(self):
                github.paths.append(unquote(self.path))
                github.answer(self)
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.base = f"http://127.0.0.1:{self.server.server_address[1]}"
        threading.Thread(target=self.server.serve_forever, name="test-github", daemon=True).start()

    def answer(self, request):
        path = unquote(request.path)
        if path.startswith("/repos/"):
            kind, value, headers = self.api
            if kind == "slow":
                time.sleep(value)
                kind, value = "status", 500
            if kind == "bad-json":
                return self._send(request, 200, b"<html>not a release</html>", {})
            if kind == "json":
                return self._send(request, 200, json.dumps(value).encode("utf-8"), {})
            return self._send(request, value, b'{"message": "API rate limit exceeded"}', headers)
        for prefix in (f"/{REPO}/releases/latest/download/", f"/{REPO}/releases/download/v{self.version}/"):
            name = path[len(prefix):] if path.startswith(prefix) else None
            if name and self.folder is not None and "/" not in name and (self.folder / name).is_file():
                return self._send(request, 200, (self.folder / name).read_bytes(), {})
        return self._send(request, 404, b"Not Found", {})

    @staticmethod
    def _send(request, status, body, headers):
        request.send_response(status)
        for key, value in headers.items():
            request.send_header(key, value)
        request.send_header("Content-Length", str(len(body)))
        request.end_headers()
        request.wfile.write(body)

    def asked(self, kind):
        return [p for p in self.paths if (p.startswith("/repos/") if kind == "api" else not p.startswith("/repos/"))]


@pytest.fixture
def github(monkeypatch, tmp_path):
    """The checker pointed at the loopback GitHub (its URLs only: the code that fetches is the real one), the app log in
    this test's own folder, and the production key replaced by the test key the release fixture signs with."""
    server = GitHub()
    monkeypatch.setattr(uc, "_LATEST_RELEASE_API", server.base + "/repos/{repo}/releases/latest")
    monkeypatch.setattr(uc, "_LATEST_DOWNLOAD", server.base + "/{repo}/releases/latest/download/{name}")
    monkeypatch.setattr(uc, "_RELEASE_ASSET", server.base + "/{repo}/releases/download/v{version}/{name}")
    monkeypatch.setattr(uc, "_RELEASE_TAG_PAGE", server.base + "/{repo}/releases/tag/v{version}")
    monkeypatch.setattr(uc, "PUBLIC_KEYS", (ed25519.public_key(SEED),))
    monkeypatch.delenv(uc.UPDATE_SOURCE_ENV, raising=False)
    monkeypatch.setenv("SURASURA_TEST_ROOT", str(tmp_path / "root"))
    yield server
    server.server.shutdown()
    server.server.server_close()


def app_log(tmp_path):
    path = tmp_path / "root" / "local" / "logs" / "app_debug_log.txt"
    return path.read_text(encoding="utf-8") if path.exists() else ""


RESET = int(time.time()) + 1800
RATE_LIMITED = ("status", 403, {"X-RateLimit-Limit": "60", "X-RateLimit-Remaining": "0", "X-RateLimit-Reset": str(RESET)})


# --- the download link: the release found when the API's answer fails ---------------------------------------------------

def test_a_rate_limited_api_finds_the_signed_release_by_its_download_link(github, release, tmp_path):
    """The Send report's likely case: GitHub's API refuses (403, 0 of 60 calls left). The release's own download link
    (not under that limit) gives update.json; its signature comes from the same release's tag; the package is read as
    the API's way reads it, so the in-place update is offered — and the app log names the refusal and its reset."""
    out, manifest = release()
    github.folder, github.api = out, RATE_LIMITED
    failure = []
    info = uc.get_update_info(failure=failure)
    assert info is not None and info.version == "3.0.1" and info.signed is True
    assert info.package == manifest["package"] and uc.classify_update("3.0.0", info) == "APP"
    assert failure == []                                    # found: nothing to say as a failure
    assert github.asked("api") == ["/repos/SonicSandbox/surasura/releases/latest"]       # once: never asked again
    assert github.asked("download") == [f"/{REPO}/releases/latest/download/update.json",
                                        f"/{REPO}/releases/download/v3.0.1/update.json.sig"]
    for part in manifest["package"]["parts"]:               # the parts by the release's tag, as GitHub serves them
        assert info.assets[part["asset"].lower()] == f"{github.base}/{REPO}/releases/download/v3.0.1/{part['asset']}"
    assert info.notes_url == f"{github.base}/{REPO}/releases/tag/v3.0.1"
    log = app_log(tmp_path)
    assert "HTTP 403" in log and "0 of 60 calls left" in log and f"resets at {uc._clock(RESET)}" in log
    assert "found v3.0.1 by the release's download link" in log


@pytest.mark.parametrize("api", [
    ("status", 429, {"Retry-After": "120"}),               # GitHub's secondary limit
    ("status", 500, {}),                                   # GitHub failing
    ("status", 502, {}),
    ("bad-json", None, {}),                                # an answer that isn't a release
    ("json", {"message": "Moved"}, {}),                    # JSON that names no release
    ("slow", 1.0, {}),                                     # a timeout (the check's is shortened below)
], ids=["429", "500", "502", "bad-json", "no-tag", "timeout"])
def test_every_kind_of_api_failure_falls_back_once_to_the_download_link(github, release, api):
    out, _ = release()
    github.folder, github.api = out, api
    info = uc.get_update_info(timeout=0.3)
    assert info is not None and info.version == "3.0.1" and info.signed is True
    assert uc.classify_update("3.0.0", info) == "APP"
    assert len(github.asked("api")) == 1 and github.asked("download")[0].endswith("/latest/download/update.json")


def test_no_answer_from_the_api_falls_back_too(github, release, monkeypatch):
    """A URL error (nothing listening: the network's own refusal) on the API, the download link answering."""
    out, _ = release()
    github.folder = out
    monkeypatch.setattr(uc, "_LATEST_RELEASE_API", f"http://127.0.0.1:{_closed_port()}/repos/{{repo}}/releases/latest")
    info = uc.get_update_info(timeout=2)
    assert info is not None and info.signed is True and github.asked("api") == []


def test_both_failing_says_why_with_githubs_status_and_reset(github, tmp_path):
    """The API refused and the download link has nothing (404): None, and the failure names the API's refusal — its
    status, the calls left and when they reset — and the download link's answer, for the app log."""
    github.api = RATE_LIMITED
    failure = []
    assert uc.get_update_info(failure=failure) is None
    (said,) = failure
    assert said.why == "busy" and said.reset == RESET
    assert "HTTP 403" in said.detail and "the download link: HTTP 404" in said.detail
    assert len(github.asked("api")) == 1 and len(github.asked("download")) == 1         # once each, no retry loop
    assert "the release's download link failed too (HTTP 404" in app_log(tmp_path)


def test_offline_says_offline(github, monkeypatch):
    port = _closed_port()
    monkeypatch.setattr(uc, "_LATEST_RELEASE_API", f"http://127.0.0.1:{port}/repos/{{repo}}/releases/latest")
    monkeypatch.setattr(uc, "_LATEST_DOWNLOAD", f"http://127.0.0.1:{port}/{{repo}}/releases/latest/download/{{name}}")
    failure = []
    assert uc.get_update_info(timeout=2, failure=failure) is None
    assert failure[0].why == "offline" and failure[0].reset is None


def test_a_bad_manifest_by_the_download_link_is_a_failure_not_an_offer(github, tmp_path):
    (tmp_path / "bad").mkdir()
    (tmp_path / "bad" / "update.json").write_text('{"format": 2, "package": {}}', encoding="utf-8")     # no version
    github.folder, github.api = tmp_path / "bad", ("status", 500, {})
    failure = []
    assert uc.get_update_info(failure=failure) is None
    assert failure[0].why == "busy" and "names no version" in failure[0].detail


def test_a_tampered_manifest_by_the_download_link_is_told_only(github, release):
    """The signature rule unchanged: one byte changed after signing → unsigned → FULL (a manual download, nothing
    installed in place)."""
    out, _ = release()
    data = bytearray((out / "update.json").read_bytes())
    at = data.index(b'"sha256": "') + len(b'"sha256": "') + 3
    data[at] = ord("0") if data[at] != ord("0") else ord("1")
    (out / "update.json").write_bytes(bytes(data))
    github.folder, github.api = out, RATE_LIMITED
    info = uc.get_update_info()
    assert info.signed is False and info.package is None and uc.classify_update("3.0.0", info) == "FULL"


def test_the_production_key_alone_never_trusts_a_test_signed_release_by_the_download_link(github, release, monkeypatch):
    out, _ = release()
    github.folder, github.api = out, RATE_LIMITED
    monkeypatch.setattr(uc, "PUBLIC_KEYS", (bytes.fromhex("c3a26bfe345033b3ccf0f25009826f694a9319d7fcb80bdbbc716928e4664bdb"),))
    monkeypatch.setenv(uc.TEST_PUBKEY_ENV, ed25519.public_key(SEED).hex())     # read only in a rehearsal: not here
    info = uc.get_update_info()
    assert info.signed is False and uc.classify_update("3.0.0", info) == "FULL"


def test_no_release_yet_is_quiet_and_never_falls_back(github, tmp_path):
    """The API's 404 is "no release yet" (as before): no download-link request, no failure, nothing logged as one."""
    github.api = ("status", 404, {})
    failure = []
    assert uc.get_update_info(failure=failure) is None
    assert failure == [] and github.asked("download") == [] and "failed" not in app_log(tmp_path)


def test_a_manifests_asset_names_stay_one_path_segment_on_the_release(monkeypatch):
    """The manifest is not trusted until its signature is: an asset named with a path stays a name under the release's
    own download folder (quoted), never another path on the host."""
    manifest = {"version": "3.0.9", "format": 2,
                "package": {"parts": [{"name": "app", "asset": "../../../evil/part.zip"}]},
                "installer": {"asset": "Surasura setup.exe"}}
    monkeypatch.setattr(uc, "_http_text", lambda url, timeout=10: json.dumps(manifest))
    data, raw = uc._download_link_release(REPO, None)
    urls = {a["name"]: a["browser_download_url"] for a in data["assets"]}
    prefix = f"https://github.com/{REPO}/releases/download/v3.0.9/"
    assert all(url.startswith(prefix) and "/" not in url[len(prefix):] for url in urls.values())
    assert urls["../../../evil/part.zip"] == prefix + "..%2F..%2F..%2Fevil%2Fpart.zip"
    assert urls["Surasura setup.exe"] == prefix + "Surasura%20setup.exe"
    assert data["tag_name"] == "v3.0.9" and json.loads(raw) == manifest


def test_the_rehearsal_folder_is_the_fallbacks_local_fixture(release, rehearsal, monkeypatch, network_guard):
    """The rehearsal switch's way (SURASURA_UPDATE_SOURCE, never in a release build): the "API" read of the folder
    refused with GitHub's 403, the fallback reads update.json and its signature from the same folder (file:// URLs) —
    signed by the test key, the package in place — and never reaches GitHub."""
    out, manifest = release()
    rehearsal(out)

    def refused(folder):
        headers = email.message.Message()
        headers["X-RateLimit-Remaining"] = "0"
        headers["X-RateLimit-Reset"] = str(RESET)
        raise urllib.error.HTTPError("https://api.github.com/x", 403, "rate limit exceeded", headers, None)
    monkeypatch.setattr(uc, "_local_release", refused)
    info = uc.get_update_info()
    assert info.signed is True and info.package == manifest["package"] and uc.classify_update("3.0.0", info) == "APP"
    assert all(url.startswith("file:") for url in info.assets.values())
    assert network_guard.attempts == []


def test_describe_failure_reads_githubs_headers():
    headers = email.message.Message()
    for key, value in {"X-RateLimit-Limit": "60", "X-RateLimit-Remaining": "0", "X-RateLimit-Reset": str(RESET)}.items():
        headers[key] = value
    said = uc.describe_failure(urllib.error.HTTPError("u", 403, "rate limit exceeded", headers, None))
    assert (said.why, said.reset) == ("busy", RESET) and "0 of 60 calls left" in said.detail
    remaining = email.message.Message()
    remaining["X-RateLimit-Remaining"] = "12"
    remaining["X-RateLimit-Reset"] = str(RESET)
    assert uc.describe_failure(urllib.error.HTTPError("u", 403, "forbidden", remaining, None)).reset is None
    assert uc.describe_failure(urllib.error.URLError("getaddrinfo failed")).why == "offline"
    assert uc.describe_failure(TimeoutError("timed out")).why == "offline"
    assert uc.describe_failure(json.JSONDecodeError("x", "<html>", 0)).why == "error"


# --- the service: every outcome in the app log, a failed check on its state, *Check again* -------------------------------

def _failing(why="busy", reset=RESET, detail="HTTP 403 rate limit exceeded, 0 of 60 calls left"):
    def get(*args, failure=None, **kwargs):
        if failure is not None:
            failure.append(uc.CheckFailure(why, detail, reset))
        return None
    return get


@pytest.fixture
def logged(world, monkeypatch, tmp_path):
    """The service's app log lines, read from the real log file of this test's own root."""
    monkeypatch.setenv("SURASURA_TEST_ROOT", str(tmp_path / "root"))
    return lambda: [line.split("] ", 1)[1] for line in app_log(tmp_path).splitlines() if "] updates: " in line]


def test_every_outcome_of_the_check_is_in_the_app_log(world, logged, monkeypatch):
    svc = world.service(FakeSettings())
    world.offered(svc)
    world.release = _app_release(version=__version__)
    svc.check(now=True)
    world.release = None
    svc.check(now=True)
    world.release = _app_release(version="98.0")
    skipping = world.service(FakeSettings({"skipped_version": "98.0"}))
    skipping.check(now=True)
    monkeypatch.setattr(uc, "get_update_info", _failing())
    svc.check(now=True)
    assert logged() == [
        "updates: v99.0 on offer (APP)",
        f"updates: up to date (v{__version__}; the latest is v{__version__})",
        f"updates: up to date (v{__version__}; no release found)",
        f"updates: v98.0 not offered (skipped; this is v{__version__})",
        "updates: couldn't check for updates (busy: HTTP 403 rate limit exceeded, 0 of 60 calls left)",
    ]


def test_a_failed_check_is_on_the_state_and_a_good_one_clears_it(world, logged, monkeypatch):
    """Settings' version row reads `check_failed`: set (why, when, GitHub's reset) and sent when the check couldn't
    check; sent again only when it changes — a found release or an up-to-date answer clears it."""
    svc = world.service(FakeSettings())
    heard = []
    svc.subscribe(heard.append)
    monkeypatch.setattr(uc, "get_update_info", _failing())
    before = time.time()
    svc.check(now=True)
    failed = svc.state().check_failed
    assert failed.why == "busy" and failed.reset == RESET and before <= failed.at <= time.time()
    assert svc.state().state == U.NONE and heard[-1].check_failed == failed      # told: no bar state, no dialog
    monkeypatch.setattr(uc, "get_update_info", lambda *a, **k: None)              # up to date (no release)
    svc.check(now=True)
    assert svc.state().check_failed is None and heard[-1].check_failed is None
    count = len(heard)
    svc.check(now=True)                                                           # nothing changed: nothing sent
    assert len(heard) == count
    monkeypatch.setattr(uc, "get_update_info", _failing(why="offline", reset=None))
    svc.check(now=True)
    monkeypatch.setattr(uc, "get_update_info", lambda *a, **k: world.release)
    svc.check(now=True)
    assert svc.state().state == U.AVAILABLE and svc.state().check_failed is None


@pytest.mark.parametrize("step", ["installed_shape", "is_installed", "package_files", "failed_version"])
def test_a_step_only_a_built_program_takes_failing_still_offers_the_release_as_a_download(world, logged, monkeypatch,
                                                                                          step):
    """An exception in a frozen-only step after the release was read (the program's install shape, whether it is
    installed, the package's paths, the failed version's file) never hides the release: it is offered as a manual
    download (fail closed: FULL), and the log names the step."""
    monkeypatch.setattr(updater, "can_auto_apply", REAL_CAN_AUTO_APPLY)     # the real path, not the world's stand-in
    info = uc.UpdateInfo(version="99.0", format=2, signed=True, notes_url="https://example.invalid/notes",
                         package={"parts": [{"name": "app", "asset": "app.zip", "sha256": "a" * 64, "size": 1}],
                                  "files": [{"path": "Surasura.exe", "sha256": "b" * 64, "size": 1, "part": "app"}],
                                  "install_shape": "0123456789abcdef"})
    monkeypatch.setattr(uc, "get_update_info", lambda *a, **k: info)
    monkeypatch.setattr(updater, "is_installed", lambda: True)

    def broken(*args, **kwargs):
        raise OSError(f"{step} broke on this PC")
    if step == "installed_shape":
        monkeypatch.setattr(uc, "installed_shape", broken)
    else:
        monkeypatch.setattr(updater, step, broken)
    svc = world.service(FakeSettings())
    svc.check(now=True)
    assert svc.state().state == U.AVAILABLE and svc.state().cls == "FULL" and svc.state().version == "99.0"
    assert svc.state().check_failed is None
    (line,) = [entry for entry in logged() if "a step on this PC" in entry]
    assert f"for v99.0 (OSError: {step} broke on this PC; in broken:" in line and line.endswith("): FULL")
    assert logged()[-1] == "updates: v99.0 on offer (FULL)"


def test_a_broken_step_never_offers_a_skipped_or_older_release(world, logged, monkeypatch):
    monkeypatch.setattr(updater, "failed_version", lambda *a: (_ for _ in ()).throw(OSError("unreadable")))
    world.release = _app_release(version="98.0")
    svc = world.service(FakeSettings({"skipped_version": "98.0"}))
    svc.check(now=True)
    assert svc.state().state == U.NONE
    world.release = _app_release(version="0.1")
    svc.check(now=True)
    assert svc.state().state == U.NONE


def test_check_again_answers_found_none_failed_and_off(world, logged, monkeypatch):
    svc = world.service(FakeSettings())
    monkeypatch.setattr(uc, "get_update_info", _failing())
    assert svc.check_again() == "failed" and svc.state().check_failed is not None
    monkeypatch.setattr(uc, "get_update_info", lambda *a, **k: None)
    assert svc.check_again() == "none" and svc.state().check_failed is None
    monkeypatch.setattr(uc, "get_update_info", lambda *a, **k: world.release)
    assert svc.check_again() == "found" and svc.state().state == U.AVAILABLE
    off = world.service(FakeSettings({"update_check_enabled": False}))
    assert off.check_again() == "off"


def test_check_again_sends_no_request_under_the_test_switch(world, monkeypatch):
    """`SURASURA_NO_UPDATE_CHECK` still means no request: not at start, not from *Check again*."""
    asked = []
    monkeypatch.setattr(uc, "get_update_info", lambda *a, **k: asked.append(1))
    monkeypatch.setenv("SURASURA_NO_UPDATE_CHECK", "1")
    svc = world.service(FakeSettings())
    assert svc.check_again() == "off" and svc.check(now=True) is False and asked == []


def test_check_again_while_the_starts_check_runs_gives_its_answer(world, monkeypatch):
    """The press during the start's check starts no second request: it waits for that one and answers with it."""
    gate, asked = threading.Event(), []
    monkeypatch.setattr(uc, "get_update_info", lambda *a, **k: asked.append(1) or (gate.wait(10) and world.release))
    svc = world.service(FakeSettings())
    assert svc.check()
    assert h.until(lambda: asked, seconds=5)
    answers = []
    pressed = threading.Thread(target=lambda: answers.append(svc.check_again()), name="update-test-press")
    pressed.start()
    time.sleep(0.1)
    assert answers == []
    gate.set()
    pressed.join(10)
    assert answers == ["found"] and asked == [1]


def test_the_real_check_end_to_end_logs_githubs_refusal_and_offers_the_release(world, github, release, tmp_path,
                                                                               monkeypatch):
    """The service over the real checker (the loopback GitHub refusing with 403): the release offered by the download
    link, and the app log holds the refusal, the fallback and the offer — what a Send report now shows."""
    monkeypatch.setattr(uc, "get_update_info", REAL_GET_UPDATE_INFO)
    monkeypatch.setattr(U, "__version__", "3.0.0")
    out, _ = release()
    github.folder, github.api = out, RATE_LIMITED
    svc = world.service(FakeSettings())
    assert svc.check_again() == "found"
    assert svc.state().state == U.AVAILABLE and svc.state().version == "3.0.1"
    log = app_log(tmp_path)
    assert "update check: GitHub's release answer failed (HTTP 403" in log
    assert "updates: v3.0.1 on offer (APP)" in log


# --- the review's cases (register UPDATE-SAYS: F1, S1, S3, S6) -----------------------------------------------------------

@pytest.mark.parametrize("headers", [
    {"X-RateLimit-Remaining": "0", "X-RateLimit-Reset": "nan"},
    {"X-RateLimit-Remaining": "0", "X-RateLimit-Reset": "inf"},
    {"X-RateLimit-Remaining": "0", "X-RateLimit-Reset": "-5"},
    {"X-RateLimit-Remaining": "0", "X-RateLimit-Reset": "1e300"},
    {"Retry-After": "nan"},
    {"Retry-After": "soon"},
], ids=["nan", "inf", "negative", "huge", "retry-nan", "retry-words"])
def test_a_reset_time_no_clock_can_show_is_left_out_never_raised(headers):
    """A proxy's (or GitHub's) odd header never breaks the check: the refusal is still "busy", with no reset."""
    message = email.message.Message()
    for key, value in headers.items():
        message[key] = value
    said = uc.describe_failure(urllib.error.HTTPError("u", 403, "rate limit exceeded", message, None))
    assert said.why == "busy" and said.reset is None and "resets at" not in said.detail


def test_odd_reset_headers_from_github_still_fall_back(github, release):
    out, _ = release()
    github.folder, github.api = out, ("status", 403, {"X-RateLimit-Remaining": "0", "X-RateLimit-Reset": "nan"})
    info = uc.get_update_info()
    assert info is not None and info.signed is True


def test_check_again_past_its_wait_says_still_waiting_and_never_asks_twice(world, monkeypatch):
    gate, asked = threading.Event(), []
    monkeypatch.setattr(uc, "get_update_info", lambda *a, **k: asked.append(1) or (gate.wait(10) and None))
    monkeypatch.setattr(U, "CHECK_WAIT", 0.2)
    svc = world.service(FakeSettings())
    assert svc.check()
    assert h.until(lambda: asked, seconds=5)
    assert svc.check_again() == "waiting" and asked == [1]
    gate.set()
    assert h.until(lambda: not svc._checking, seconds=5)
    assert svc.check_again() == "none" and asked == [1, 1]


def test_a_check_that_breaks_unforeseen_is_a_failed_check_and_the_next_one_runs(world, logged, monkeypatch):
    """A fault outside every expected one (here the version compare itself) never leaves the check stuck (HR-14): it
    is a failed check (`error`), logged, and the next check runs."""
    svc = world.service(FakeSettings())
    world.release = _app_release(version="99.0")
    with monkeypatch.context() as patched:
        patched.setattr(uc, "parse_version", lambda v: (_ for _ in ()).throw(RuntimeError("unforeseen")))
        patched.setattr(updater, "can_auto_apply", lambda info=None: (_ for _ in ()).throw(OSError("x")))
        assert svc.check_again() == "failed"
    assert svc.state().check_failed.why == "error" and not svc._checking
    assert any("the check broke (RuntimeError: unforeseen)" in line for line in logged())
    world.release = None
    assert svc.check_again() == "none" and svc.state().check_failed is None


def test_check_again_waiting_on_the_starts_check_answers_only_once_the_window_has_its_state(world, monkeypatch):
    """The press's answer ("found": the sheet opens) comes after the offer's state was delivered, never before — so the
    window's sheet has the release to show."""
    gate, order = threading.Event(), []
    monkeypatch.setattr(uc, "get_update_info", lambda *a, **k: gate.wait(10) and world.release)
    svc = world.service(FakeSettings())
    svc.subscribe(lambda state: (time.sleep(0.2), order.append(("state", state.state))))
    assert svc.check()
    answers = []
    pressed = threading.Thread(target=lambda: answers.append(svc.check_again()), name="update-test-press")
    pressed.start()
    time.sleep(0.1)
    gate.set()
    pressed.join(10)
    order.append(("answer", answers[0]))
    assert order == [("state", U.AVAILABLE), ("answer", "found")]
