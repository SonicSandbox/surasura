"""Anki Miner in the setup wizard (W3.5 part 3; P1.5 04-onboarding §2–3): the page's look, and the install route.

- `look(settings, language)` (a worker: it asks Anki and runs Anki Miner's `--api` reads) — Connect's own setup checks
  (`connect.setup.checks(settings, language, keep=False)`: the wizard's look never writes the setup record) as the
  page shows them -> `{"state", "version", "dots", "fix"}`:
  - `state`: `missing` (not installed, or not where the setting says) · `too-old` (older than 3.5.0: no `--api`) ·
    `needs-setup` (installed, its profile or its own setup not finished, or it couldn't be asked) · `ready` (no
    Anki Miner check needs you, and its own setup is finished — or waits only for Anki to open);
  - `version`: what Anki Miner answered, else its installer's (`anki_miner.installed_version`), else None;
  - `dots`: four `(name, state, tip)` — *Anki* (open, its profile) · *AnkiWeb* · *Anki Miner* (installed, its version) ·
    *Its setup* (its profile, its own `check`); a dot is `ok`, `warn` (only you can fix it) or `off` (closed, waiting
    by itself, not checked yet), the worst of its checks; the tip names the state in words and Connect's sentence
    (status is never colour alone);
  - `fix`: Connect's own `{"say", "do", "update"}` for the first of those checks only you can fix (one that stops
    Connect first), else None; `update` when updating Anki Miner is the fix it leads with. The known-words sync is page 2's, never this page's fix.
  Never raises: a look that fails is every dot off and the state from whether Anki Miner is found.

- `install(on_progress, cancel, on_end, confirm=None) -> str` — **G1.3-2 option b**, the in-Surasura install.
  Blocking: the caller runs it on a worker, never the window's thread. **The network call** (CLAUDE.md §1: an
  existing core touchpoint's kind, Sonic's yes 2026-10-15 as relayed by the W3.5 lead; the §1 line is the lead's):
  Anki Miner's official installer from its own GitHub releases, checked by GitHub's sha256, only when the learner
  presses Install and says yes. `DOWNLOAD_ENABLED` (True as shipped) is the one switch: False opens Anki Miner's
  approved release's page in the browser (`am_release.approved_page`; 2.x opened `setup.RELEASES`) -> `"opened-releases"`, `_fetch` never called.
  On: Windows only · never while Anki Miner runs or a Connect run holds its lock (`"busy"`, nothing opened) ·
  `confirm()` once, **before any byte**: no `confirm` handed in -> the releases page, nothing fetched; False ->
  `"declined"`, nothing fetched or opened · the release of `0xzerolight/anki_miner` Surasura has approved
  (`am_release.APPROVED`, alpha 4 M5: the version its drill passed at; never GitHub's latest — his installer refuses
  a downgrade, so a newer one you installed stays) · exactly one
  `*-Windows-x86_64-Setup.exe` asset, its size under `SIZE_CAP`, GitHub's `sha256:` digest present and the one
  approved with it (`am_release.APPROVED_SHA256`) · streamed into a staging folder under local data
  (`path_utils.get_local_data_path()`), only from GitHub's hosts (`HOSTS`, https; a redirect elsewhere is refused),
  with `on_progress(done, total)`, `cancel` looked at every chunk and the cap counted as it comes · the digest and
  size must match · his installer opened as he made it (`updater.launch_installer`: visible, his licence page, his
  folder choice; never silent, never rehosted) and waited for · `"installer-closed"`, staging cleaned. Off Windows, a
  missing asset or digest, a mismatch, a cap hit, a foreign host, a cancel, Windows blocking the file, or any other
  failure -> the releases page (`"opened-releases"`), staging cleaned: never a half file left. `on_end(result)` is
  told once, at every end (the page checks again).
- `install_as_job(registry, on_progress, cancel, on_end, confirm=None)` — `install`, listed in the window's job
  registry as an `anki-miner-install` job (W AD-5 / IK-11) from the learner's yes until the route ends: the bottom bar
  shows it and its progress, its Cancel (and the quit's) sets `cancel`. Nothing is listed before the yes, nor when the
  route ends without one.

Every byte from the network goes through ONE function, `_fetch`. Standard library only; no Tk, no Qt.
"""
import fnmatch
import hashlib
import json
import logging
import os
import shutil
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import webbrowser

from app.connect import am_release, anki_miner
from app.connect.settings_values import STAR_URL  # noqa: F401  (Anki Miner's GitHub page, one spelling: the wizard's)
from app.connect.setup import RELEASES  # noqa: F401  (2.x's page; the fallback opens the approved release's, alpha 4 M5)

DOWNLOAD_ENABLED = True         # the download (Sonic's yes, 2026-10-15); False = the releases page, as 2.x

ASSET_PATTERN = "*-Windows-x86_64-Setup.exe"
# GitHub's own hosts: the API, the release's download link and the asset stores it redirects to. Nothing else.
HOSTS = frozenset({"api.github.com", "github.com", "objects.githubusercontent.com",
                   "release-assets.githubusercontent.com", "github-releases.githubusercontent.com"})
SIZE_CAP = 400 * 1024 * 1024    # 3.6.0's installer is 179.6 MB: about twice that, and no more
JSON_CAP = 1024 * 1024          # GitHub's release answer: 1 MB, far above a release's, and no more
# The installer's link: Anki Miner's own release downloads (owner and repository compared as GitHub does, by case)
DOWNLOAD_PATH = f"/{am_release.REPO}/releases/download/".lower()
TIMEOUT_S = 30                  # urllib's per-socket wait
CHUNK = 1 << 16
STAGING = "anki-miner-install"  # under local data; emptied before, after and on every failure
MINER_EXE = "AnkiMiner.exe"

OPENED_RELEASES, INSTALLER_CLOSED, BUSY, DECLINED = "opened-releases", "installer-closed", "busy", "declined"
CANCELLED = "cancelled"         # the learner's own Cancel: nothing more opens (no releases page: IK-13, W AD-6)

# What the page shows (the wizard's strings module may word them again; the states are these)
DOT_NAMES = ("Anki", "AnkiWeb", "Anki Miner", "Its setup")
_DOT_CHECKS = (("anki", "anki_profile"), ("ankiweb",), ("anki_miner", "anki_miner_version"),
               ("anki_miner_profile", "anki_miner_setup"))
STATE_WORDS = {"ok": "Ready", "warn": "Needs you", "off": "Not now"}
NOT_CHECKED_TIP = "It couldn't be checked."
OK, WARN, OFF = "ok", "warn", "off"
_RANK = {OK: 0, OFF: 1, WARN: 2}
_MINER_CHECKS = ("anki_miner", "anki_miner_version", "anki_miner_profile", "anki_miner_setup")

open_url = None                 # the browser: webbrowser.open, looked up when used (a test hands in its own)
_ONE_INSTALL = threading.Lock()  # held for an install's whole route: one at a time, and the look never cleans under it


class _Refused(Exception):
    """The download route stops here: the releases page instead."""


# --------------------------------------------------------------------------- #
# The look
# --------------------------------------------------------------------------- #
def _dot_state(check_state):
    if check_state == "ok":
        return OK
    if check_state == "needs-you":
        return WARN
    return OFF                  # waiting (it waits by itself), not-checked, skipped


def _tip(name, state, say):
    return f"{name}: {STATE_WORDS[state]}. {say}" if say else f"{name}: {STATE_WORDS[state]}."


def _version(found):
    from app.connect import anki_miner
    app_version = (found or {}).get("app")
    if isinstance(app_version, str) and app_version.strip():
        return app_version.strip()
    try:
        return anki_miner.installed_version()
    except Exception:
        return None


def _off(settings):
    """A look that failed: every dot off, the state from whether Anki Miner is found at all."""
    try:
        from app.connect import anki_miner
        state = "missing" if anki_miner.find(settings) is None else "needs-setup"
    except Exception:
        state = "missing"
    return {"state": state, "version": None, "fix": None,
            "dots": [(name, OFF, _tip(name, OFF, NOT_CHECKED_TIP)) for name in DOT_NAMES]}


def look(settings, language):
    """The page's state, its four dots and its one fix (module docstring). Never raises. First, an installer left in
    staging by a quit while it was open (AD-8: its `_clean` never ran) is emptied — never while an install runs."""
    if _ONE_INSTALL.acquire(blocking=False):
        try:
            _clean()
        finally:
            _ONE_INSTALL.release()
    try:
        from app.connect import anki_miner, setup
        result = setup.checks(settings, language, keep=False)
        by_id = {c.get("id"): c for c in result.get("checks") or () if isinstance(c, dict)}
        dots = []
        for name, ids in zip(DOT_NAMES, _DOT_CHECKS):
            worst = None
            for id_ in ids:
                check = by_id.get(id_)
                if check is None:
                    continue
                if worst is None or _RANK[_dot_state(check.get("state"))] > _RANK[_dot_state(worst.get("state"))]:
                    worst = check
            state = _dot_state(worst.get("state")) if worst else OFF
            dots.append((name, state, _tip(name, state, worst.get("say") if worst else NOT_CHECKED_TIP)))
        version = _version(result.get("anki_miner"))
        miner = [by_id.get(i) or {} for i in _MINER_CHECKS]
        if miner[0].get("state") != "ok":
            state = "missing"
        elif anki_miner.too_old(version) or (miner[1].get("state") == "needs-you"
                                             and miner[1].get("do") == f"Update Anki Miner ({setup.RELEASES})"):
            state = "too-old"
        elif not any(c.get("state") == "needs-you" for c in miner) and miner[3].get("state") in ("ok", "waiting"):
            state = "ready"
        else:
            state = "needs-setup"
        mine = [by_id[i] for ids in _DOT_CHECKS for i in ids if i in by_id]
        yours = [c for c in mine if c.get("state") == "needs-you"]
        first = next((c for c in yours if c.get("blocks")), None) or (yours[0] if yours else None)
        fix = ({"say": first.get("say"), "do": first.get("do"), "update": bool(first.get("update")),
                "setup": bool(first.get("setup"))} if first else None)
        if first and first.get("reimport"):     # AM-DICT: the learner's own dictionaries, its window's to do
            fix["reimport"] = True
        if fix and fix["setup"] and language in _FAILED:  # round 2 R2-6: it ran and didn't finish this session
            fix.update(setup=False, do=SETUP_DO_FAILED)
        return {"state": state, "version": version, "dots": dots, "fix": fix}
    except Exception:
        return _off(settings)


# --------------------------------------------------------------------------- #
# The install route (option b)
# --------------------------------------------------------------------------- #
def _github(url):
    try:
        parts = urllib.parse.urlsplit(str(url))
    except (TypeError, ValueError):
        return False
    return parts.scheme == "https" and (parts.hostname or "").lower() in HOSTS and not parts.username \
        and parts.port in (None, 443)


def _own_release(url):
    """Is `url` a download from Anki Miner's own releases (`https://github.com/0xzerolight/anki_miner/releases/
    download/…`)? A GitHub host alone is not enough (AD-7): another account's release, a fork, a dot segment out of
    the path are never fetched. Its redirects to GitHub's asset hosts stay `_GitHubOnly`'s."""
    if not _github(url):
        return False
    parts = urllib.parse.urlsplit(str(url))
    path = urllib.parse.unquote(parts.path)
    return (parts.hostname or "").lower() == "github.com" and path.lower().startswith(DOWNLOAD_PATH) \
        and "\\" not in path and not any(segment in (".", "..") for segment in path.split("/"))


class _GitHubOnly(urllib.request.HTTPRedirectHandler):
    """Follows a redirect only to another of GitHub's hosts."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if not _github(newurl):
            raise urllib.error.HTTPError(newurl, code, "a redirect away from GitHub's hosts", headers, fp)
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def _fetch(url, as_json=False):
    """THE network function: every byte of this route comes through here, redirects followed only within GitHub's
    hosts. `as_json`: GitHub's release answer (the dict) — it names the installer and its sha256, so it is the trust
    anchor and comes the download's way too (AD-6): its final address checked, read up to `JSON_CAP`; else the open
    response (a context manager: `read(n)`, `geturl()`, `headers`)."""
    if not DOWNLOAD_ENABLED:
        raise _Refused("the download isn't enabled")
    if not _github(url):
        raise _Refused(f"not one of GitHub's hosts: {url}")
    from app import update_checker
    headers = {"User-Agent": update_checker._USER_AGENT}
    if as_json:
        headers["Accept"] = "application/vnd.github+json"
    opener = urllib.request.build_opener(_GitHubOnly())
    response = opener.open(urllib.request.Request(url, headers=headers), timeout=TIMEOUT_S)
    if not as_json:
        return response
    with response:
        if not _github(response.geturl()):
            raise _Refused(f"the release answer came from outside GitHub's hosts: {response.geturl()}")
        body = response.read(JSON_CAP + 1)
    if len(body) > JSON_CAP:
        raise _Refused("the release answer is larger than any release's")
    return json.loads(body.decode("utf-8"))


def staging_folder():
    from app import path_utils
    return os.path.join(path_utils.get_local_data_path(), STAGING)


def _clean():
    try:
        shutil.rmtree(staging_folder(), ignore_errors=True)
    except Exception:
        pass


def _stopped(cancel):
    if cancel is None:
        return False
    try:
        return bool(cancel.is_set() if hasattr(cancel, "is_set") else cancel())
    except Exception:
        return False


def _miner_running():
    """Is Anki Miner's program running now (its window, or a run of its own)? One look at the process list."""
    from app import updater
    return any(str(exe).lower() == MINER_EXE.lower() for _pid, _parent, exe in updater._snapshot())


def _busy():
    """Anki Miner running, or a Connect run holding its lock -> True. A look that can't be made counts as busy."""
    try:
        from app.connect import status
        return bool(status.running() or _miner_running())
    except Exception:
        return True


def _asset(release):
    """The release's one Windows installer -> (version, name, url, size, sha256), else _Refused."""
    if not isinstance(release, dict):
        raise _Refused("no release answer")
    found = [a for a in release.get("assets") or () if isinstance(a, dict)
             and fnmatch.fnmatchcase(str(a.get("name") or ""), ASSET_PATTERN)]
    if len(found) != 1:
        raise _Refused(f"{len(found)} Windows installers in the release")
    asset = found[0]
    name, url, size, digest = asset.get("name"), asset.get("browser_download_url"), asset.get("size"), \
        str(asset.get("digest") or "")
    if os.path.basename(name.replace("\\", "/")) != name or name in (".", ".."):
        raise _Refused(f"an installer name that isn't a plain file name: {name!r}")
    if not _own_release(url):
        raise _Refused(f"the installer isn't one of Anki Miner's own release downloads: {url}")
    if not isinstance(size, int) or isinstance(size, bool) or not 0 < size <= SIZE_CAP:
        raise _Refused(f"the installer's size is {size!r}")
    algorithm, _, hexdigest = digest.partition(":")
    hexdigest = hexdigest.lower()
    if algorithm.lower() != "sha256" or len(hexdigest) != 64 or any(c not in "0123456789abcdef" for c in hexdigest):
        raise _Refused("GitHub gives no sha256 for the installer")
    version = str(release.get("tag_name") or "").strip().lstrip("vV") or None
    return version, name, url, size, hexdigest


def _download(url, path, size, sha256, on_progress, cancel):
    """Stream the installer to `path`; _Refused on a foreign host, a cap hit, a cancel or a mismatch."""
    digest, done = hashlib.sha256(), 0
    with _fetch(url) as response:
        if not _github(response.geturl()):
            raise _Refused(f"the download came from outside GitHub's hosts: {response.geturl()}")
        try:
            total = int(response.headers.get("Content-Length") or 0)
        except (TypeError, ValueError):
            total = 0
        if total > SIZE_CAP or (total and total != size):
            raise _Refused(f"the download is {total} bytes, not {size}")
        with open(path, "wb") as out:
            while True:
                if _stopped(cancel):
                    raise _Refused("cancelled")
                chunk = response.read(CHUNK)
                if not chunk:
                    break
                done += len(chunk)
                if done > size or done > SIZE_CAP:
                    raise _Refused("the download is larger than the release says")
                out.write(chunk)
                digest.update(chunk)
                if on_progress:
                    try:
                        on_progress(done, size)
                    except Exception:
                        pass
    if done != size or digest.hexdigest() != sha256:
        raise _Refused("the installer's sha256 doesn't match GitHub's")


def _sha256_of(path):
    digest = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(CHUNK), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _launch(path):
    """His installer, opened as he made it (Surasura's own installer hand-off): the started process."""
    from app import updater
    return updater.launch_installer({"path": path, "args": []})


def _releases():
    try:
        (open_url or webbrowser.open)(am_release.approved_page())     # alpha 4 M5: the approved release's page
    except Exception:
        pass
    return OPENED_RELEASES


def release_api():
    """GitHub's answer for the approved release's tag (alpha 4 M5: never `releases/latest`)."""
    return f"https://api.github.com/repos/{am_release.REPO}/releases/tags/v{am_release.APPROVED}"


def _approved(asset):
    """The approved release's installer (alpha 4 M5): its version and its sha256 the ones Surasura approved, else
    _Refused (the releases page opens instead)."""
    version, _name, _url, _size, sha256 = asset
    if version != am_release.APPROVED or sha256 != am_release.APPROVED_SHA256.lower():
        raise _Refused(f"Anki Miner {version} isn't the approved {am_release.APPROVED}, or its installer changed")
    return asset


def _route(on_progress, cancel, confirm):
    if not DOWNLOAD_ENABLED or sys.platform != "win32":
        return _releases()
    if _busy():
        return BUSY
    if confirm is None:             # no one said yes: nothing is fetched
        return _releases()
    if not confirm():               # the one confirm, before any byte
        return DECLINED
    try:
        _version, name, url, size, sha256 = _approved(_asset(_fetch(release_api(), as_json=True)))
        _clean()
        folder = staging_folder()
        os.makedirs(folder, exist_ok=True)
        path = os.path.join(folder, name)
        _download(url, path, size, sha256, on_progress, cancel)
        if _busy():                 # Anki Miner or Connect started while it downloaded
            _clean()
            return BUSY
        if _sha256_of(path) != sha256:      # the file opened is the file checked (AD-9), not only the stream
            raise _Refused("the installer on disk changed after its check")
        process = _launch(path)
        process.wait()              # his installer's own window; its Finish page starts his setup wizard
        _clean()
        return INSTALLER_CLOSED
    except Exception:               # _Refused, the network, the disk, Windows blocking the file (WinError 225)
        _clean()
        if _stopped(cancel):        # the learner stopped it: the page says so, no browser opens behind the window
            return CANCELLED
        return _releases()


JOB_KIND = "anki-miner-install"     # its kind in the window's registry (`jobs.RESOURCES`)
JOB_LABEL = "Getting Anki Miner"   # the bottom bar's words while it downloads and its installer is open
JOB_FELL_BACK = "Anki Miner's download didn't finish: its page opened in your browser"


def install_as_job(registry, on_progress, cancel, on_end, confirm=None):
    """`install` as an `anki-miner-install` job in `registry` from the learner's yes until the route ends (the job's
    cancel sets `cancel`; the quit cancels it) -> `install`'s result. No registry, or no `confirm`: `install` alone."""
    if registry is None or confirm is None:
        return install(on_progress, cancel, on_end, confirm)
    from app.connect import setup
    job = []

    def asked():
        yes = confirm()
        if yes:
            setup.HELD.set()        # its press follows the update, once: Connect started now would hold it up
            job.append(registry.record(JOB_KIND, JOB_LABEL, cancel=lambda _job: cancel.set(), on_quit="cancel"))
        return yes

    def progress(done, total):
        on_progress(done, total)
        if job:
            job[0].progress(JOB_LABEL, done, total)
    result = BUSY
    try:
        result = install(progress, cancel, on_end, confirm=asked)
    finally:
        if result != INSTALLER_CLOSED:
            setup.HELD.clear()
        if job:
            fell_back = result == OPENED_RELEASES      # the download failed: its page opened in the browser
            job[0].finish(ok=not fell_back, message=JOB_FELL_BACK if fell_back else None,
                          cancelled=result == CANCELLED)
    return result


def install(on_progress, cancel, on_end, confirm=None):
    """The in-Surasura install route (module docstring) -> "opened-releases" · "installer-closed" · "busy" ·
    "declined" · "cancelled". Blocking: run it on a worker. `on_end(result)` is told once, at the end. Never raises. One at a time
    in the process (AD-9: the wizard closed mid-install, then *Set up again*): a second one is `"busy"`."""
    if not _ONE_INSTALL.acquire(blocking=False):
        result = BUSY
    else:
        try:
            result = _route(on_progress, cancel, confirm)
        except Exception:
            _clean()
            result = _releases()
        finally:
            _ONE_INSTALL.release()
    if on_end:
        try:
            on_end(result)
        except Exception:
            pass
    return result


# --------------------------------------------------------------------------- #
# Anki Miner's own setup, run by Surasura (A4M1-2, lean taken — PROVISIONAL)
# --------------------------------------------------------------------------- #
SETUP_JOB_KIND = "anki-miner-setup"         # its kind in the window's registry (`jobs.RESOURCES`)
SETUP_JOB_LABEL = "Finishing Anki Miner's setup"
SETUP_STAGING = anki_miner.SETUP_STAGING     # under local data: its files while it runs, emptied after (A2-6 reads it)
SET_UP, SETUP_FAILED, SET_UP_REST, ASK = "set-up", "failed", "rest", "ask"
_FAILED = set()             # round 2 R2-6: the languages whose setup didn't finish this session (never offered again)
SETUP_REFUSED = ("Anki Miner hasn't mined this language yet in the profile Connect uses, so its own setup can't "
                 "start it")
# A4M1-2b: Anki has no note type Anki Miner can make Surasura's cards with (none has a Sentence field)
NO_NOTE_TYPE = ("Anki has no note type Anki Miner can make your cards with: one with a Sentence field, like Lapis. "
                "Add one to Anki, then press Finish its setup again.")
# A4M1-2b: Surasura's own Anki Miner profile when the one Connect mines with is the one Anki Miner's window uses (its
# settings-import never changes that one): the first of these names free, or not the window's
OWN_PROFILES = ("Surasura", "Surasura (Connect)")
NO_OWN_PROFILE = "Anki Miner's window uses every profile Surasura could set up for itself"
NOT_SAVED = "Surasura couldn't save which Anki Miner profile it mines with: press Finish its setup again."
ANKI_CLOSED_REST = "Anki closed before Surasura could set where your cards go: open Anki, then press Finish its setup again."
# What the done line adds (the wizard's "set-up" line): what Surasura set, said once (intent review: never out of sight)
SAID_WHERE = " New {language} cards go in “{deck}”, made with “{note}”."
SAID_DECK = " New {language} cards go in “{deck}”."
SAID_NOTE = " New {language} cards are made with “{note}”."
SAID_PROFILE = " Surasura made its own Anki Miner profile, “{name}”, a copy of yours, and makes cards with it."
SAID_SWITCHED = " Surasura makes cards with Anki Miner's profile “{name}” from now on."
LANGUAGE_NAMES = {"ja": "Japanese", "zh": "Chinese"}
SETUP_STILL = "it ran, but Anki Miner still says: {say}"
# A5F2: what Surasura set itself instead of sending you to Anki Miner's window: its AnkiConnect address, the profile
# your setting names
SAID_ADDRESS = " Anki Miner now uses Surasura's AnkiConnect address ({url})."
SAID_MADE = " Surasura made the Anki Miner profile “{name}”, a copy of yours, and makes cards with it."
SAID_MADE_UNSEEN = " Surasura made the Anki Miner profile “{name}”, but can't find it there yet."
# A5F4: what a write changed besides the deck and note type, said (intent keeper #7–#8): the fields of a note type
# Anki Miner has no preset for, a card-type mark it has no field for, pitch written in romaji, the dictionaries
SAID_FIELDS = (" “{note}” isn't a card Anki Miner knows, so Surasura matched its fields by name: the word goes in "
               "“{word}”, the sentence in “{sentence}”.")
SAID_CARD_TYPE = " Anki Miner won't mark which kind of card each one is: “{note}” has no field for that."
SAID_PITCH = " Pitch categories are written in romaji, as “{note}” reads them."
SAID_DICTS = " Anki Miner's {language} dictionaries are in (its profile “{name}”)."
SAID_DICTS_CURRENT = " Anki Miner's {language} dictionaries are in (the profile its window uses)."
SAID_DICTS_SHORT = " Anki Miner's {language} dictionaries are in."     # the profile already said in the same line
# The note types Anki Miner fills completely (3.12.0 `services/note_presets.py`): their fields need no saying
from app.connect.miner_settings import MAPPED, PRESETS  # noqa: E402  (standard library only)
# Zh-C: a Chinese note type the learner mapped field by field (`miner_settings.MAPPED`), said as theirs
SAID_MAPPED = " “{note}” is filled as you chose: the word in “{word}”, the sentence in “{sentence}”."
BACKFILL_NOT_SAVED = (" Surasura couldn't name “{note}” Chinese for Anki Backfill: set it in Backfill's Fields "
                      "window.")
SETUP_DO_FAILED = "Its setup didn't finish here: Surasura offers it again the next time you open Surasura"
# Choice 86 (Sonic, 2026-11-09): the new deck of Surasura's own, made in Anki when it is taken (`_make_deck`)
MAKE_DECK_VERB = "Finish its setup (a new deck)"
SAID_DECK_MADE = " Surasura made the deck “{deck}” in Anki."
SAID_DECK_KNOWN = " Its cards count as words you know."
DECK_KNOWN_NOT_SAVED = (" Surasura couldn't add it to the decks it reads your known words from: add it in Settings → "
                        "Known words.")


def _make_deck(settings, language, deck, save):
    """Choice 86: the new deck the learner took (`miner_settings.new_deck`) made in Anki when Anki lacks it
    (AnkiConnect's `createDeck`; the one Anki writer lock held from the read of Anki's decks), and joined to the
    language's known-words decks when it has one (its mined cards count as words you know, as the course deck's do;
    none chosen: the learner's choice not to read Anki for known words is kept) — merged onto the file as it is when
    written (`update=`, the known page's rule, AD-4: another language's decks saved meanwhile kept) -> {"settings",
    "said"}. Raises `anki_connect.AnkiError` (Anki closed) or `locks.Busy` (another writer); a known-words list that
    couldn't be saved (the `save_keys` fallback; the window's service only queues) is said, the deck still taken."""
    from app import anki_connect
    url = anki_connect.address(settings)
    said = ""
    with anki_connect.writer(MAKE_DECK_VERB, wait=10.0):
        if deck not in anki_connect.deck_names(url):
            anki_connect.invoke("createDeck", url, deck=deck)
            said = SAID_DECK_MADE.format(deck=deck)
    known = [str(d) for d in ((settings or {}).get("anki_sync_decks") or {}).get(language) or () if str(d).strip()]
    if known and deck not in known:

        def join(file):
            per_language = dict(file.get("anki_sync_decks") or {})
            had = [str(d) for d in per_language.get(language) or ()]
            if had and deck not in had:
                per_language[language] = had + [deck]
                file["anki_sync_decks"] = per_language
        try:
            save({}, update=join, keys=("anki_sync_decks",))     # heard: the Decks row, the backlog's read (#SYQF6C)
            per_language = dict((settings or {}).get("anki_sync_decks") or {}, **{language: known + [deck]})
            settings = dict(settings or {}, anki_sync_decks=per_language)
            said += SAID_DECK_KNOWN
        except Exception:                       # its cards still go there; the next press tries the list again
            said += DECK_KNOWN_NOT_SAVED
    return {"settings": settings, "said": said}


def _backfill_language(note, language, save, settings):
    """Zh-C: the note type Chinese cards are made with, named Chinese in Backfill's note languages
    (`junban_backfill_note_languages`) when it names none for it — Backfill tells a note type's language by its kana,
    so a Chinese one is never filled until it is named — merged onto settings.json as it is when written; one the
    learner set is never changed. Never a Japanese preset (Lapis, Kiku, Senren) nor a note type whose notes are mostly
    kana (`AnkiReads.mostly_kana`; Anki unread: not named) — a Japanese note type named Chinese would stop Backfill
    filling every Japanese card of it (review MUST). -> "" (nothing to say), or a line when it couldn't be saved."""
    from app import anki_connect
    from app.connect import miner_settings
    if note.strip().casefold() in miner_settings.JA_PRESETS:
        return ""
    try:
        if miner_settings.AnkiReads(anki_connect.address(settings)).mostly_kana(note):
            return ""
    except Exception:                   # Anki unread: Backfill keeps telling it by its kana
        return ""

    def name(file):
        saved = file.get("junban_backfill_note_languages")
        saved = dict(saved) if isinstance(saved, dict) else {}
        if note not in saved:
            saved[note] = language
            file["junban_backfill_note_languages"] = saved
    try:
        save({}, update=name, keys=("junban_backfill_note_languages",))
        return ""
    except Exception:                   # its cards are still made; Backfill's own window sets it
        return BACKFILL_NOT_SAVED.format(note=note)


def _write_settings(found, settings, language, items, folder, chosen, save):
    """A4M1-2b (lean taken — PROVISIONAL): the deck, note type and fields `check` says are wrong (`items`), and the
    language when the profile Connect mines with never mined it (its own `setup` refuses that), written with Anki
    Miner's `settings-import` (Z-3) — into that profile when it isn't the one Anki Miner's window uses, else into
    Surasura's own (`OWN_PROFILES`: made as a copy of the window's, or the one made before), whose name is then saved as
    `connect_anki_miner_profile` through `save` (Connect mines with it from then on: `choose_profile`). The values come
    from Surasura's own settings and Anki (`miner_settings.plan`); what they can't tell is asked, while the language and
    the dictionaries go on. -> {"profile": the one its `setup` runs under, "settings": `settings` with the name saved,
    "answer": None | ("ask", asked) | ("rest", why) — said once the rest is done — | ("failed", why) — said at once —,
    "said": what the done line adds}."""
    from app import anki_connect, locks, torii
    from app.connect import anki_miner, miner_settings
    path, profile = found["path"], found.get("profile")
    out = {"profile": profile, "profile_name": found.get("profile_name"), "settings": settings, "answer": None,
           "said": ""}
    wrong = set(items) & anki_miner.SETTINGS_ITEMS
    address = "anki" in items           # A5F2: Anki Miner can't reach the Anki Surasura reaches: Surasura's address
    export = anki_miner.settings_export(path, language, os.path.join(folder, "export.json"), profile)
    unused = export.get("configured") is False
    if not wrong and not unused and not address:
        return out
    if address and torii.at(anki_connect.address(settings)):    # (never given Torii's: Anki Miner would write there)
        out["answer"] = ("failed", torii.ONLY_READS)
        return out
    values = {"ankiconnect_url": anki_connect.address(settings)} if address else {}
    if wrong:
        try:
            if "deck" in wrong and (chosen or {}).get("deck") == miner_settings.new_deck(language):
                made = _make_deck(settings, language, chosen["deck"], save)     # choice 86: made on the pick's press
                out["settings"] = settings = made["settings"]
                out["said"] += made["said"]
            what, planned = miner_settings.plan(settings, language, export.get("settings") or {}, wrong,
                                                miner_settings.AnkiReads(anki_connect.address(settings)), chosen)
        # Anki closed meanwhile: the language and dictionaries go on, the deck is said to be still to set (intent
        # review #4: never "finished")
        except anki_connect.AnkiError:
            what, planned = SET_UP_REST, ANKI_CLOSED_REST
        except locks.Busy as busy:              # choice 86: another writer holds Anki — the deck waits for the next press
            what, planned = SET_UP_REST, anki_connect.busy_message(busy)    # (asked again: the new deck first, the
                                                                            # only pick that takes the lock)
        if what == ASK:
            asked = dict(planned)
            values.update(asked.pop("values", None) or {})  # the deck already chosen: written, never asked again
            out["answer"] = (ASK, asked)
        elif what == SET_UP_REST:
            out["answer"] = (SET_UP_REST, planned)
        else:
            values.update(planned)
    if not values and not unused:
        return out
    if not _import(path, profile, settings, language, values, folder, save, out):
        return out
    deck, note = values.get("anki_deck_name"), values.get("anki_note_type")
    language_name = LANGUAGE_NAMES.get(language, language)
    said = ""
    if deck and note:
        said = SAID_WHERE.format(language=language_name, deck=deck, note=note)
    elif deck:
        said = SAID_DECK.format(language=language_name, deck=deck)
    elif note:
        said = SAID_NOTE.format(language=language_name, note=note)
    mapped = values.get("anki_fields") or {}
    before = str((export.get("settings") or {}).get("anki_note_type") or "")
    own = note and note.strip().casefold() not in PRESETS and mapped.get("word") and mapped.get("sentence")
    if own and language in MAPPED:          # Zh-C: the learner's own map, said as theirs
        said += SAID_MAPPED.format(note=note, word=mapped["word"], sentence=mapped["sentence"])
    elif own and note != before:
        said += SAID_FIELDS.format(note=note, word=mapped["word"], sentence=mapped["sentence"])
    if note and language in MAPPED:         # Zh-C: Backfill fills a Chinese note type only once it is named Chinese
        out["said"] += _backfill_language(note, language, save, settings)
    if values.get("card_type") == "":
        said += SAID_CARD_TYPE.format(note=note)
    if values.get("pitch_category_format") == "romaji":
        said += SAID_PITCH.format(note=note)
    if address:
        said += SAID_ADDRESS.format(url=values["ankiconnect_url"])
    out["said"] = said + out["said"]
    return out


def _import(path, profile, settings, language, values, folder, save, out):
    """`values` written with Anki Miner's `settings-import` (Z-3) into `profile`, the one Connect mines with, when it
    isn't the one Anki Miner's window uses, else into Surasura's own (`OWN_PROFILES`), whose name is then saved through
    `save` — `_write_settings`' write, and 66 a's card type (`set_card_type`): one writer. Fills `out` ("profile",
    "profile_name", "settings", "said", "answer") as `_write_settings` says. -> True once written — `out["answer"]` may
    still say SET_UP_REST / NOT_SAVED (written, its profile's name not saved); False when `out["answer"]` says why not
    (no profile of its own free, a value refused). Other AnkiMinerErrors raise."""
    from app.connect import anki_miner
    kept = anki_miner.kept_look_ups(path, anki_miner.stamp(path))     # AM-START: the pair the press's look just read
    listed = kept[1] if kept else anki_miner.profiles(path)
    active = next((entry.get("id") for entry in listed if entry.get("active")), None)
    try:
        if profile is not None and profile != active:
            anki_miner.settings_import(path, language, values, folder, profile=profile)
        else:
            # the window's own (or none marked): Surasura's own profile, a free name or one made before
            own = next(((n, anki_miner.profile_id(listed, n)) for n in OWN_PROFILES
                        if anki_miner.profile_id(listed, n) != active or active is None), None)
            if own is None:
                out["answer"] = (SETUP_FAILED, NO_OWN_PROFILE)
                return False
            name, there = own
            out["profile_name"] = name
            if there is None:
                profile = anki_miner.settings_import(path, language, values, folder, name=name).get("profile")
                out["said"] += SAID_PROFILE.format(name=name)
            else:
                profile = there
                anki_miner.settings_import(path, language, values, folder, profile=profile)
            out["profile"] = profile
            if name != (str((settings or {}).get("connect_anki_miner_profile") or "").strip()
                        or anki_miner.DEFAULT_PROFILE):
                try:
                    save({"connect_anki_miner_profile": name})
                    out["settings"] = dict(settings or {}, connect_anki_miner_profile=name)
                    if there is not None:   # one made before, now the one Connect mines with: said (intent keeper)
                        out["said"] += SAID_SWITCHED.format(name=name)
                except Exception:       # review round 2: its setup still runs there; the next press saves it again
                    out["answer"] = (SET_UP_REST, NOT_SAVED)
    except anki_miner.AnkiMinerError as e:
        if e.kind != "refused":             # busy, a crash: the caller's words
            raise
        out["answer"] = (SETUP_FAILED, e.message)   # its own words: a value or a name it refused (never SETUP_REFUSED)
        return False
    return True


# 66 a (Sonic 12-19, OPEN 66): the card Anki Miner makes — its profile's `card_type`, the audio card or the sentence
# card (`fields.AUDIO_CARD` / `SENTENCE_CARD`) — chosen on Settings › Card. Read from the profile Connect mines with
# (`anki_miner.choose_profile`, as a run reads it) and written with `_import`, *Finish its setup*'s own write: never Anki
# Miner's window, never a second writer. A run's own `card_type` (BOOK-CARD's sentence card for a line with no sound,
# `runfile.config`) and Card sound's flip to the audio card once a card has sound follow it as before. Its files sit
# in Connect's folder, never in SETUP_STAGING (a file moved there reads as a setup running, `setting_up`)
CARD_TYPE_FOLDER = "card-type"
CARD_SET, MISSING = "set", "missing"


def card_types():
    from app.connect import fields
    return fields.AUDIO_CARD, fields.SENTENCE_CARD


def shown_type(kind, default=True):
    """CARD-BUILD (Sonic 12-19): the card type Settings › Card lights for the profile's `kind` (`card_type`'s "type"):
    its own, or — none set ("") — Surasura's default, the audio card (`fields.DEFAULT_CARD`: what a Connect run then
    makes, `fields.with_note_fields`), unless `default` is False (`card_type`'s "default": the run can't make it) — ""
    then, no option lit. Nothing is written for it: the profile's own type always wins."""
    from app.connect import fields
    if kind == "":
        return fields.DEFAULT_CARD if default else ""
    return kind


def _makes_default(settings, got):
    """CARD-BUILD: whether a Connect run under this export's profile (`got`, holding no card type) makes Surasura's
    default — its mark map names the audio card's mark (`fields._default_marks`) and Anki's note type holds that field,
    as the run itself asks (`fields.with_note_fields`; Anki Miner's default map names `IsAudioCard` for any note type).
    Anki not answering: True (the run asks again before it mines). One loopback request, 2 s at most (a worker)."""
    from app import anki_connect
    from app.connect import fields
    roles = got.get("anki_fields")
    mapped = {str(r): str(f) for r, f in roles.items() if isinstance(f, str) and f.strip()} \
        if isinstance(roles, dict) else {}
    marks = fields._default_marks(got, mapped)
    note_type = got.get("anki_note_type")
    if not marks or not isinstance(note_type, str) or not note_type.strip():
        return False
    if os.environ.get("SURASURA_NO_ANKI_SYNC"):
        return True
    try:
        model_fields = anki_connect.invoke("modelFieldNames", anki_connect.address(settings), modelName=note_type,
                                           timeout=2)
    except anki_connect.AnkiError:
        return True
    return isinstance(model_fields, list) and marks[0] in model_fields


def _card_type_folder():
    from app.cli.verbs import _connect_folder
    folder = os.path.join(_connect_folder(), CARD_TYPE_FOLDER)
    os.makedirs(folder, exist_ok=True)
    return folder


def _connect_profile(settings):
    """(Anki Miner's path, its `version` answer, the id of the profile Connect mines with), or None when it isn't
    found. Raises AnkiMinerError (`choose_profile`'s needs-you, busy …)."""
    path = anki_miner.find(settings)
    if path is None:
        return None
    kept = anki_miner.kept_look_ups(path, anki_miner.stamp(path))
    info, listed = kept if kept else (anki_miner.version(path), anki_miner.profiles(path))
    name = str((settings or {}).get("connect_anki_miner_profile") or "").strip() or anki_miner.DEFAULT_PROFILE
    return path, info, anki_miner.choose_profile(info, listed, name)


def card_type(settings, language):
    """66 a: {"type": the profile's `card_type` ("" for none), "both": its mark map names both the audio card's and the
    sentence card's field} for `language` under the profile Connect mines with — or None (no Anki Miner, or it couldn't
    be read); with no type, also "default": a run makes Surasura's audio card (`_makes_default`, CARD-BUILD). Blocking
    (a worker); never raises. The export is removed once read (it may hold a key)."""
    try:
        found = _connect_profile(settings)
        if found is None:
            return None
        path, info, profile = found
        out = os.path.join(_card_type_folder(), f"export-{language}.{os.getpid()}.{threading.get_ident()}.json")
        try:
            export = anki_miner.settings_export(path, language, out, profile,
                                                no_keys="settings-export-no-keys" in ((info or {}).get("features") or ()))
        finally:
            try:
                os.remove(out)
            except OSError:
                pass
        got = export.get("settings") if isinstance(export, dict) else None
        if not isinstance(got, dict):
            return None
        marks = got.get("card_type_marker_fields")
        both = isinstance(marks, dict) and all(isinstance(marks.get(kind), str) and marks[kind].strip()
                                               for kind in card_types())
        kind = str(got.get("card_type") or "")
        if kind:
            return {"type": kind, "both": both}
        return {"type": kind, "both": both, "default": _makes_default(settings, got)}
    except Exception:               # not read: the chapter shows no choice
        return None


def set_card_type(settings, language, kind, save=None):
    """66 a: the card Anki Miner makes, `kind` (one of `card_types`), written into the profile Connect mines with
    (`_import`: Surasura's own when that is the window's; `save` as `finish_setup`'s). Blocking (a worker). -> (result,
    detail): CARD_SET (detail: what else it set, said — a profile made or switched — or None) · BUSY (Anki Miner running,
    a Connect run, an install or a setup) · MISSING · SETUP_FAILED / SET_UP_REST with the words to say."""
    if kind not in card_types():
        raise ValueError(f"not a card type: {kind!r}")
    if not _ONE_INSTALL.acquire(blocking=False):
        return BUSY, None
    try:
        if _busy():
            return BUSY, None
        found = _connect_profile(settings)
        if found is None:
            return MISSING, None
        path, _info, profile = found
        if save is None:
            from app import settings_manager
            save = lambda changes, update=None, keys=(): settings_manager.save_keys(changes, update=update,  # noqa: E731
                                                                                    strict=True)
        out = {"profile": profile, "profile_name": None, "settings": settings, "answer": None, "said": ""}
        written = _import(path, profile, settings, language, {"card_type": kind}, _card_type_folder(), save, out)
        if not written or out["answer"] is not None:
            return out["answer"]
        return CARD_SET, out["said"].strip() or None
    except anki_miner.AnkiMinerError as e:     # the profile's look or its write: busy, or Anki Miner's own words
        return (BUSY, None) if e.kind == "busy" else (SETUP_FAILED, e.message)
    except Exception as e:          # never raises: the chapter says it didn't change
        return SETUP_FAILED, str(e)
    finally:
        _ONE_INSTALL.release()


def finish_setup(settings, language, on_progress=None, chosen=None, save=None):
    """*Finish its setup* (Sonic 2026-10-27: "I honestly don't want to ever have to open anki miner. Ever."): for
    `language`, when its check says only what Surasura can set is missing (`setup.checks`' `anki_miner_setup` marked
    `setup`): the deck, note type and fields — and the language itself — written into Anki Miner's profile with its
    own `settings-import` (Z-3, `_write_settings`; `chosen`: {"deck", "note_type"} the learner picked in Surasura's
    window after an "ask"; `save(changes, update=, keys=)`: how Surasura's own profile name and the decks are saved —
    the window's settings service (`keys`: what an update changes, for its listeners), else
    `settings_manager.save_keys`), then Anki Miner's own `setup` (Z-11, `anki_miner.run_setup`) under the profile
    Connect mines with. Its downloads are Anki Miner's, from its own catalogue, as its setup wizard's would be — Surasura
    fetches nothing. Blocking (a worker); never stopped part-way (`run_setup`). `on_progress(stage, stages, item)` as
    its progress file moves. -> (result, detail): "set-up" (detail: what it set, or None) · "busy" (Anki Miner running,
    a Connect run, an install or another setup) · "failed" with Anki Miner's words · "rest" (still missing what Surasura can't set, named) · "ask"
    with `miner_settings.plan`'s choices (the rest done meanwhile) · "ready" (nothing to set up: its check found nothing
    missing) · "missing". A5F2: the profile Connect's setting names, made first when Anki Miner lacks it (`setup`'s
    `anki_miner_profile` marked `make`); its AnkiConnect address set when it can't reach the Anki Surasura reaches —
    then, what that hid (the deck, note type, fields) set in a second pass of the same press."""
    if not _ONE_INSTALL.acquire(blocking=False):
        return BUSY, None
    made = ""                       # the profile made this press: said on every way out (review)
    try:
        if _busy():
            return BUSY, None
        from app.connect import setup
        result = setup.checks(settings, language, keep=False)
        wanted = ({c.get("id"): c for c in result.get("checks") or () if isinstance(c, dict)}
                  .get("anki_miner_profile") or {}).get("make")
        if wanted and (result.get("anki_miner") or {}).get("path"):
            answer = _make_profile(result["anki_miner"]["path"], language, wanted)
            if answer is not None:
                return answer
            made = SAID_MADE.format(name=wanted)
            result = setup.checks(settings, language, keep=False)
            still = {c.get("id"): c for c in result.get("checks") or () if isinstance(c, dict)}.get(
                "anki_miner_profile") or {}
            if still.get("state") != "ok":      # review: made, yet Connect still can't find it — never "set up"
                return SETUP_FAILED, " ".join(filter(None, (still.get("say") or "",
                                                            SAID_MADE_UNSEEN.format(name=wanted).strip())))
        answer = _finish(settings, language, result, on_progress, chosen, save, made)
        if answer[0] == "ready" and made:   # the profile was all it lacked — when its setup check says so (DevTest
            left = {c.get("id"): c for c in result.get("checks") or () if isinstance(c, dict)}.get(   # drill run 2)
                "anki_miner_setup") or {}
            if left.get("state") in ("ok", "waiting"):
                return SET_UP, made.strip()
            return SET_UP_REST, " ".join(filter(None, (left.get("say") or "", made.strip())))
        return answer
    except Exception as e:          # never raises: the page says it didn't finish
        return SETUP_FAILED, " ".join(filter(None, (str(e), made.strip())))
    finally:
        _ONE_INSTALL.release()


def _make_profile(path, language, name):
    """A5F2: the Anki Miner profile Surasura's setting names (`connect_anki_miner_profile`), made with Anki Miner's
    own `settings-import` as a copy of the profile its window uses, mining `language` -> None when made, else the
    press's answer ("busy", or "failed" with its words)."""
    from app import path_utils
    from app.connect import anki_miner
    folder = os.path.join(path_utils.get_local_data_path(), SETUP_STAGING)
    try:
        os.makedirs(folder, exist_ok=True)
        anki_miner.settings_import(path, language, {}, folder, name=name)
        return None
    except anki_miner.AnkiMinerError as e:
        return (BUSY, None) if e.kind == "busy" else (SETUP_FAILED, e.message)
    finally:
        shutil.rmtree(folder, ignore_errors=True)


def _finish(settings, language, result, on_progress, chosen, save, said_before="", again_ok=True):
    """One pass of `finish_setup` from `setup.checks`' `result` (the lock held) -> (result, detail). `said_before`:
    what this press set already (a profile made, the first pass's address), said with the end."""
    from app.connect import anki_miner, setup
    found = result.get("anki_miner") or {}
    by_id = {c.get("id"): c for c in result.get("checks") or () if isinstance(c, dict)}
    if not found.get("path"):
        return "missing", said_before.strip() or None
    check = by_id.get("anki_miner_setup") or {}
    if check.get("reimport"):       # AM-DICT: only its window re-imports the learner's own dictionaries
        return SET_UP_REST, " ".join(filter(None, (f"{check.get('say')} {check.get('do')}.", said_before.strip())))
    profile = by_id.get("anki_profile") or {}
    elsewhere = bool(result.get("open_profile")) and profile.get("state") == "waiting"
    if not check.get("setup"):
        if elsewhere and check.get("state") == "waiting":     # Anki is open on another profile: never "finished"
            return SET_UP_REST, " ".join(filter(None, (f"{profile.get('say')} {profile.get('do')}.", said_before.strip())))
        return "ready", None
    items = set(check.get("items") or anki_miner.SETUP_ITEMS)
    from app import path_utils
    folder = os.path.join(path_utils.get_local_data_path(), SETUP_STAGING)
    os.makedirs(folder, exist_ok=True)
    progress = os.path.join(folder, "progress.json")

    def poll():
        if on_progress is None:
            return
        try:
            with open(progress, encoding="utf-8") as f:
                state = json.load(f)
        except (OSError, ValueError):
            return
        on_progress(state.get("stage") or 0, state.get("stages") or 0, state.get("item"))
    if save is None:
        from app import settings_manager
        # no window, so no listener: `keys` (what an update names for the service's listeners) isn't save_keys'
        save = lambda changes, update=None, keys=(): settings_manager.save_keys(changes, update=update,  # noqa: E731
                                                                                strict=True)
    wrote = {"said": said_before}       # what this press set so far: said on every way out (review)
    try:
        wrote = _write_settings(found, settings, language, items, folder, chosen, save)
        answer, settings = wrote["answer"], wrote["settings"]
        wrote["said"] = said_before + wrote["said"]
        if answer is not None and answer[0] == SETUP_FAILED:
            return answer[0], " ".join(filter(None, (answer[1], wrote["said"].strip())))
        if items & anki_miner.SETUP_ITEMS:
            anki_miner.run_setup(found["path"], language, wrote["profile"], progress, on_poll=poll)
            language_name = LANGUAGE_NAMES.get(language, language)     # A5F4: where its setup switched them on
            if any(w in wrote["said"] for w in ("Anki Miner profile", "profile “")):   # said already in this line
                wrote["said"] += SAID_DICTS_SHORT.format(language=language_name)
            elif wrote.get("profile_name"):
                wrote["said"] += SAID_DICTS.format(language=language_name, name=wrote["profile_name"])
            else:
                wrote["said"] += SAID_DICTS_CURRENT.format(language=language_name)
        if answer is not None:          # the deck or note type to choose: asked once the rest is done
            said = wrote["said"].strip()                # what this press set is said with it (review round 2)
            if answer[0] == ASK and not answer[1].get("deck") and not answer[1].get("note_type"):
                answer = (SET_UP_REST, NO_NOTE_TYPE)    # nothing Anki Miner can fill to offer: said, never a loop
            if answer[0] == ASK:
                return ASK, dict(answer[1], said=said)
            return answer[0], " ".join(filter(None, (answer[1], said)))
    except anki_miner.AnkiMinerError as e:
        set_ = wrote["said"].strip()    # review: what this press set already is said on every way out
        if e.kind == "busy":
            return BUSY, set_ or None
        if e.kind == "refused":         # review A2-5: a language this Anki Miner profile never mined
            return SETUP_FAILED, " ".join(filter(None, (SETUP_REFUSED, set_)))
        return SETUP_FAILED, " ".join(filter(None, (e.message, set_)))
    finally:
        shutil.rmtree(folder, ignore_errors=True)
    # review A2-3: finished is what its check says now — a resource its setup never reinstalls (one you imported
    # yourself) still missing is named, never "finished"
    again = setup.checks(settings, language, keep=False)
    left = {c.get("id"): c for c in again.get("checks") or () if isinstance(c, dict)}.get("anki_miner_setup") or {}
    said = wrote["said"].strip()        # what it set, said on every way out (intent keeper, alpha 5)
    if left.get("setup") and again_ok and "anki" in items and set(left.get("items") or ()) - items:
        # A5F2: Anki Miner reaches Anki now, and its check names what Anki's being out of reach hid (the deck…):
        # set in the same press
        return _finish(settings, language, again, on_progress, chosen, save, wrote["said"], again_ok=False)
    if left.get("setup"):
        return SETUP_FAILED, " ".join(filter(None, (SETUP_STILL.format(say=left.get("say") or ""), said)))
    if left.get("state") == "needs-you":           # round 2 R2-7: its dictionaries in, a deck still to choose
        do = f"{left.get('do')}." if left.get("reimport") else ""       # AM-DICT: the one thing left, said whole
        return SET_UP_REST, " ".join(filter(None, (left.get("say") or "", do, said)))
    return SET_UP, said or None


REBUILD_LABEL = "Making Anki Miner's dictionaries ready"
REBUILD_WAITS = "Close Anki Miner: its dictionaries are made ready then"
REBUILD_OWN_WAITS = "Press Reimport All in Anki Miner, then close it"     # its window builds every one
REBUILD_CUT = "Anki Miner stopped part-way"
REBUILT = "rebuilt"                 # `rebuild`: they are ready again (or its window made them so)
REBUILD_LOOK_S, REBUILD_WAIT_S = 2.0, 60 * 60


def to_rebuild(settings, languages=("ja", "zh")):
    """The languages whose recommended dictionary the installed Anki Miner can't read since its update, where its own
    `setup` rebuilds it and changes nothing else (`own_dicts.rebuild_keeps`) -> (path, profile id, [languages])."""
    from app import own_dicts
    found = _connect_profile(settings)
    index = am_release.index_of(am_release.installed())
    if found is None or not index:
        return None, None, []
    path, _info, profile = found
    return path, profile, [lang for lang in languages if own_dicts.to_rebuild(lang, index, profile)]


def begin_rebuild(settings):
    """Right after Anki Miner's installer closed (a worker): are its recommended dictionaries to be made ready now? No:
    the follower goes on as ever (`setup.HELD` let go). Yes: the caller runs `rebuild_after_update` on a thread."""
    from app.connect import setup
    todo = False
    try:
        todo = bool(to_rebuild(settings)[2])
    except Exception:                   # what can't be told now stays *Finish its setup*'s
        logging.getLogger(__name__).warning("Anki Miner's dictionaries couldn't be looked at", exc_info=True)
    finally:
        if not todo:
            setup.HELD.clear()
    return todo


def rebuild_waits():
    """What the rebuild waits for now, as its job and the bar say it (its window open: the installer's last page opens
    it; a Connect run alone: nothing for the learner to close), or None. Never raises."""
    if not _busy():
        return None
    try:
        if not _miner_running():
            return REBUILD_LABEL
    except Exception:                   # the look that can't be made (`_busy`)
        pass
    return REBUILD_OWN_WAITS if am_release.reimports() else REBUILD_WAITS


def rebuild_after_update(registry, settings, language, sleep=time.sleep):
    """The rest of an update's press, on a thread of its own (it may outlive the window): `rebuild`, then the update
    followed — the checks again, Connect kicked, so the waiting cards go on or *Needs you* says what is left. ->
    `rebuild`'s answer. Never raises."""
    from app.connect import setup
    try:
        return rebuild(registry, settings, sleep)
    finally:
        setup.HELD.clear()
        setup.follow_install(settings, language, force=True)


def rebuild(registry, settings, sleep=time.sleep):
    """In the press that updated Anki Miner: its own `setup` downloads and imports the recommended dictionaries its new
    version can't read (`to_rebuild`) — never the learner's own, their order, a deck or a note type. Its window open
    (the installer's last page opens it): waited for, REBUILD_WAIT_S at most, and looked at again after, so what the
    window rebuilt is never downloaded twice. -> (REBUILT | BUSY | CANCELLED | SETUP_FAILED, Anki Miner's words or
    None). Blocking; never raises. What failed stays *Finish its setup*'s."""
    try:
        waits_for = rebuild_waits()
        if waits_for:
            cancel, until = threading.Event(), time.monotonic() + REBUILD_WAIT_S
            waits = registry.record(SETUP_JOB_KIND, waits_for,
                                    cancel=lambda _job: cancel.set(), on_quit="detach") if registry is not None else None
            try:
                while _busy():
                    if cancel.is_set() or time.monotonic() > until:
                        return (CANCELLED if cancel.is_set() else BUSY), None
                    sleep(REBUILD_LOOK_S)
            finally:
                if waits is not None:
                    waits.finish(cancelled=cancel.is_set())
        job = registry.record(SETUP_JOB_KIND, REBUILD_LABEL, on_quit="detach") if registry is not None else None
        answer = (SETUP_FAILED, None)
        try:
            answer = _rebuild(settings)
        except anki_miner.AnkiMinerError as e:
            if e.kind in ("crashed", "timeout"):        # ended part-way: the next press goes on from what came
                logging.getLogger(__name__).warning("Anki Miner's setup was cut short: %s", e.message)
            elif e.code is not None:                    # Anki Miner's own words: never the learner's line
                logging.getLogger(__name__).warning("Anki Miner's setup refused: %s", e.message)
            answer = (BUSY, None) if e.kind == "busy" else (SETUP_FAILED, REBUILD_CUT if e.kind in (
                "crashed", "timeout") else None if e.code is not None else e.message.rstrip("."))
        finally:
            if job is not None:
                job.finish(ok=answer[0] == REBUILT, message=answer[1])
        return answer
    except Exception:
        logging.getLogger(__name__).warning("Anki Miner's dictionaries couldn't be made ready", exc_info=True)
        return SETUP_FAILED, None


def _rebuild(settings):
    if not _ONE_INSTALL.acquire(blocking=False):
        return BUSY, None
    folder, done = anki_miner.setup_folder(), []
    try:
        path, profile, languages = to_rebuild(settings)     # again: its window may have rebuilt them meanwhile
        os.makedirs(folder, exist_ok=True)
        progress = os.path.join(folder, anki_miner.PROGRESS)
        for language in languages:
            anki_miner.run_setup(path, language, profile, progress)
            done.append(language)
        return REBUILT, None
    finally:
        for language in done:           # once every one is through: Connect woken between two would hold up the next
            _go_on(settings, language, SET_UP)
        shutil.rmtree(folder, ignore_errors=True)
        _ONE_INSTALL.release()


def finish_setup_as_job(registry, settings, language, on_progress=None, chosen=None, save=None):
    """`finish_setup` as an `anki-miner-setup` job in `registry` while it runs: the bottom bar shows it and its stage;
    no Cancel (it can't be stopped part-way). The quit never waits for it: Anki Miner finishes by itself
    (`run_setup`, review A2-4). No registry: alone."""
    if registry is None:
        answer = finish_setup(settings, language, on_progress, chosen, save)
        _go_on(settings, language, answer[0])
        return answer
    job = registry.record(SETUP_JOB_KIND, SETUP_JOB_LABEL, on_quit="detach")

    def progress(stage, stages, item):
        if on_progress is not None:
            on_progress(stage, stages, item)
        job.progress(SETUP_JOB_LABEL, stage, stages)
    answer = (SETUP_FAILED, None)
    try:
        answer = finish_setup(settings, language, progress, chosen, save)
        if answer[0] == SETUP_FAILED:
            _FAILED.add(language)
    finally:
        job.finish(ok=answer[0] in (SET_UP, "ready"), message=answer[1] if answer[0] == SETUP_FAILED else None)
    _go_on(settings, language, answer[0])
    return answer


def _go_on(settings, language, result):
    """AM-DICT: the episodes that waited on this setup go on now, whichever *Finish its setup* was pressed
    (`actions.setup_finished`), Connect kicked only when some did. Never raises: the setup's own answer stands."""
    if result not in (SET_UP, "ready", SET_UP_REST):
        return
    try:
        from app.connect import actions, kick
        if actions.setup_finished(language, done=result != SET_UP_REST):
            kick.kick(settings or {})
    except Exception:
        logging.getLogger(__name__).warning("The episodes waiting on Anki Miner's setup go on at Connect's next start",
                                            exc_info=True)
