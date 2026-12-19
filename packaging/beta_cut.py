"""The light beta cut and the preview feed (BETA-CHANNEL, 2026-12-18): the steps a 🧪 test version and a 🔥 preview take,
each a plain function over a `run` seam (git / gh), so every refusal is tested without a repository or GitHub.

A beta is a landed train's tested tree, published as a GitHub pre-release; it never runs the tests again and takes no
test slot. Its steps, in order (the private wrapper chains them, with the machine's paths, the keystore and the lock):

- `prove`  — the beta's base is on origin/3.0-dev, its tree is the train's tested head's (`git diff --quiet`), that
             head's GitHub checks all passed, and the beta commit adds only the release's three files (`ALLOWED`).
- `guard`  — the data formats (`app/data_formats.py`) of the beta's tree against the newest stable tag's, read as
             text: a **data** number moved stops the cut (an older Surasura couldn't write the library again) unless
             the lead names why (`data_change_ok`, after Sonic's yes); a **cache** number moved is a note (↩ Back
             costs one re-read).
- (the build: `build_release.sh beta`, and the built check — the wrapper's)
- `publish` — the pre-release (`--prerelease --latest=false`) on the beta commit, then read back: update.json and its
             signature as built, and `releases/latest` unchanged.
- `flip`   — only on Sonic's word: refused without `PROMOTE: n/n PASS` for that exact commit, or while the tag's commit
             isn't on origin/main (his release PR); the same release made the latest, its assets unchanged (no rebuild).

Previews: `preview_version` (`<newest published>.<n>`: above the stable it builds on, below the next beta) and
`preview_notes` (its *What's new*: `app/assets/whats_new/<version>.json`, written for the build only, each line
with a *Show me* — the feature guide's own file and checks; Sonic, 2026-12-18, OPEN 62 d) and `write_feed` (the folder
both PCs sync: the new release written whole beside the old, then swapped in, update.json last; the old one kept in
`older/<version>/`).

Usage: python packaging/beta_cut.py <step> ... (`--help`). Exit 0 done, 3 refused (the reason on its last line)."""
import argparse
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys

_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)

from app import data_formats  # noqa: E402

GH_REPO = "SonicSandbox/surasura"
DEV_BRANCH = "origin/3.0-dev"
MAIN_BRANCH = "origin/main"
GREEN = ("success", "skipped", "neutral")
VERSION_RE = re.compile(r"\d+(\.\d+){2,3}")
FEED_KEEP = ("older", ".incoming", "Turn previews on here.cmd", "Turn previews off here.cmd")
ON_CMD = ('@echo off\r\nrem Surasura previews on this PC (BETA-CHANNEL): Surasura reads this folder at its next start.\r\n'
          'setx SURASURA_PREVIEW_FEED "%~dp0."\r\necho Previews are on. Restart Surasura.\r\npause\r\n')
OFF_CMD = ('@echo off\r\nrem Surasura previews off on this PC (BETA-CHANNEL).\r\n'
           'reg delete HKCU\\Environment /v SURASURA_PREVIEW_FEED /f\r\necho Previews are off. Restart Surasura.\r\n'
           'pause\r\n')


class Stop(Exception):
    """A step refused: the cut stops here, the reason its message."""


def run(cmd, cwd=None):
    """The real seam: `cmd` (a list, never a shell line) -> (exit code, stdout). Secrets never travel here: a key goes
    to the build through its environment (`package_app.SIGNING_KEY_ENV`)."""
    p = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True, encoding="utf-8", errors="replace")
    return p.returncode, p.stdout


def _ok(runner, cmd, cwd, why):
    code, out = runner(cmd, cwd)
    if code != 0:
        raise Stop(why)
    return out


def allowed(version):
    """The only files a beta commit may change over its tested base: the version and its two notes."""
    return {"app/__init__.py", f"docs/releases/RELEASE_v{version}.md", f"app/assets/whats_new/{version}.json"}


def version_in(text):
    found = re.findall(r'^__version__ = "([^"]+)"', text or "", re.M)
    return found[-1] if found else ""                 # (Python binds the last assignment)


# --- 1. prove ---------------------------------------------------------------------------------------------------- #
def prove(repo, base, train_head, beta, version, runner=run, gh_repo=GH_REPO):
    """The beta commit `beta` is `base` + the release's files only, `base` is on origin/3.0-dev with the tree of the
    train's tested head `train_head`, and that head's checks on GitHub all passed. -> the record's lines; Stop."""
    if not VERSION_RE.fullmatch(version or ""):
        raise Stop(f"{version!r} is not a version")
    _ok(runner, ["git", "merge-base", "--is-ancestor", base, DEV_BRANCH], repo, f"{base} is not on {DEV_BRANCH}")
    _ok(runner, ["git", "diff", "--quiet", train_head, base, "--"], repo,
        f"{base}'s tree is not the train's tested head {train_head}'s")
    out = _ok(runner, ["gh", "api", f"repos/{gh_repo}/commits/{train_head}/check-runs?per_page=100"], repo,
              f"GitHub's checks on {train_head} couldn't be read")
    try:
        answer = json.loads(out)
        runs = answer.get("check_runs") or []
        total = int(answer.get("total_count", len(runs)))
    except (ValueError, AttributeError, TypeError):
        raise Stop(f"GitHub's checks on {train_head} aren't an answer")
    if total > len(runs):                             # (one page of 100: a head with more is never judged on part)
        raise Stop(f"{train_head} has {total} checks, more than one page read ({len(runs)})")
    if not runs:
        raise Stop(f"{train_head} has no checks on GitHub")
    red = [r.get("name") for r in runs if r.get("status") != "completed" or r.get("conclusion") not in GREEN]
    if red:
        raise Stop(f"{train_head}'s checks not all green: {', '.join(map(str, red[:5]))}")
    _ok(runner, ["git", "merge-base", "--is-ancestor", base, beta], repo, f"the beta commit {beta} isn't on {base}")
    changed = [n for n in _ok(runner, ["git", "diff", "--name-only", "--no-renames", base, beta, "--"], repo,
                              "the beta commit's files couldn't be listed").splitlines() if n.strip()]
    extra = sorted(set(changed) - allowed(version))
    if extra:
        raise Stop(f"the beta commit changes more than the release's files: {', '.join(extra[:5])}")
    stamped = version_in(_ok(runner, ["git", "show", f"{beta}:app/__init__.py"], repo, "app/__init__.py unreadable"))
    if stamped != version:
        raise Stop(f"the beta commit's version is {stamped!r}, not {version}")
    return [f"prove: base {base} on {DEV_BRANCH}, tree = train head {train_head} ({len(runs)} checks green)",
            f"prove: beta {beta} = base + {', '.join(sorted(changed)) or 'nothing'}"]


# --- 2. guard ---------------------------------------------------------------------------------------------------- #
def numbers_at(repo, rev, runner=run):
    """The data formats in the tree at `rev`, read as text (`git show`), never imported."""
    def read(path):
        code, out = runner(["git", "show", f"{rev}:{path}"], repo)
        return out if code == 0 else None
    return data_formats.from_source(read)


def guard(repo, beta, stable_tag, data_change_ok="", runner=run):
    """The beta's formats against the newest stable's: a data number moved stops the cut unless `data_change_ok`
    names why; a cache number moved is noted. -> the record's lines; Stop."""
    new, old = numbers_at(repo, beta, runner), numbers_at(repo, stable_tag, runner)
    if not new:
        raise Stop(f"no data format found in {beta}'s tree")
    if not old:
        raise Stop(f"no data format read from {stable_tag} (is the tag there?)")
    data = data_formats.moved(new, old, data_formats.DATA)
    cache = data_formats.moved(new, old, data_formats.CACHE)
    words = lambda moved: ", ".join(f"{n} {a} → {b}" for n, a, b in moved)  # noqa: E731
    lines = [f"guard: {beta} against {stable_tag}: data {words(data) or 'unchanged'}; cache {words(cache) or 'unchanged'}"]
    if data and not (data_change_ok or "").strip():
        raise Stop(f"the beta moves a data format ({words(data)}): an older Surasura couldn't write it again "
                   "(--data-change-ok \"<why>\" after Sonic's yes)")
    if data:
        lines.append(f"guard: data change accepted: {data_change_ok.strip()}")
    if cache:
        lines.append("guard: NOTE a cache number moved: ↩ Back costs one re-read")
    return lines


# --- 3. publish -------------------------------------------------------------------------------------------------- #
def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def release_assets(dist, version):
    """The release's files in `dist`, as build_release.sh's SHA256SUMS.txt names them (update.json.sig required)."""
    with open(os.path.join(dist, "SHA256SUMS.txt"), "r", encoding="utf-8") as f:
        names = [line.split(None, 1)[1].lstrip("*").strip() for line in f if line.strip()]
    if "update.json" not in names or "update.json.sig" not in names:
        raise Stop("the build has no signed update.json (update.json + update.json.sig)")
    with open(os.path.join(dist, "update.json"), "r", encoding="utf-8") as f:
        built = json.load(f).get("version")
    if built != version:
        raise Stop(f"the build's update.json is {built!r}, not {version}")
    return [os.path.join(dist, n) for n in names]


def latest_tag(runner=run, gh_repo=GH_REPO):
    code, out = runner(["gh", "api", f"repos/{gh_repo}/releases/latest", "--jq", ".tag_name"], None)
    if code != 0 or not out.strip():
        raise Stop("releases/latest couldn't be read")
    return out.strip()


def publish(repo, dist, version, beta, notes, scratch, runner=run, gh_repo=GH_REPO, remote="github"):
    """The beta as a pre-release, never the latest: its branch `beta/<version>` pushed (never main), the release made
    on the beta commit with every asset, then read back. -> the record's lines; Stop."""
    files = release_assets(dist, version)
    before = latest_tag(runner, gh_repo)
    if before == f"v{version}":
        raise Stop(f"v{version} is already the latest release")
    _ok(runner, ["git", "push", remote, f"{beta}:refs/heads/beta/{version}"], repo, f"beta/{version} wasn't pushed")
    _ok(runner, ["gh", "release", "create", f"v{version}", "--repo", gh_repo, "--target", beta, "--prerelease",
                 "--latest=false", "--title", f"Surasura {version} (test version)", "--notes-file", notes, *files],
        repo, f"the pre-release v{version} wasn't made")
    os.makedirs(scratch, exist_ok=True)
    for name in ("update.json", "update.json.sig"):
        got = os.path.join(scratch, name)
        if os.path.exists(got):
            os.remove(got)
    _ok(runner, ["gh", "release", "download", f"v{version}", "--repo", gh_repo, "-p", "update.json", "-p",
                 "update.json.sig", "-D", scratch], repo, "update.json couldn't be read back")
    for name in ("update.json", "update.json.sig"):
        if sha256(os.path.join(scratch, name)) != sha256(os.path.join(dist, name)):
            raise Stop(f"the published {name} is not the one built")
    after = latest_tag(runner, gh_repo)
    if after != before:
        raise Stop(f"releases/latest moved: {before} → {after} (a pre-release must never be the latest)")
    return [f"publish: v{version} pre-release on {beta} ({len(files)} assets); update.json + .sig read back = built; "
            f"latest still {before or '(none)'}"]


# --- 5. the promote check's record and the flip ------------------------------------------------------------------ #
def promote_record(sha, results):
    """promote.txt's text: `sha` named, each check's line, then `PROMOTE: n/n PASS` (or FAIL)."""
    passed = sum(1 for _name, ok, _line in results if ok)
    lines = [f"commit {sha}"] + [f"{'PASS' if ok else 'FAIL'} {name}: {line}" for name, ok, line in results]
    verdict = "PASS" if results and passed == len(results) else "FAIL"
    return "\n".join(lines + [f"PROMOTE: {passed}/{len(results)} {verdict}"]) + "\n"


def promote_ok(text, sha):
    """Does promote.txt pass, for exactly the commit `sha`?"""
    lines = [line.strip() for line in (text or "").splitlines() if line.strip()]
    if len(lines) < 3 or lines[0] != f"commit {sha}" or any(line.startswith("commit ") for line in lines[1:]):
        return False
    m = re.fullmatch(r"PROMOTE: (\d+)/(\d+) PASS", lines[-1])
    checks = lines[1:-1]                              # (every line between: a check, each PASS, as many as it counts)
    return (bool(m) and m.group(1) == m.group(2) == str(len(checks))
            and all(line.startswith("PASS ") for line in checks))


def _assets(runner, version, gh_repo):
    code, out = runner(["gh", "api", f"repos/{gh_repo}/releases/tags/v{version}"], None)
    if code != 0:
        raise Stop(f"the release v{version} couldn't be read")
    release = json.loads(out)
    return release, sorted((a.get("name"), a.get("size"), a.get("digest")) for a in release.get("assets") or ())


def flip(repo, version, promote_path, runner=run, gh_repo=GH_REPO):
    """The beta v<version> becomes the stable release — only on Sonic's word (the wrapper asks for it): refused
    without a passing promote check for the tag's own commit, or while that commit isn't on origin/main. The same
    release, its assets unchanged. -> the record's lines; Stop."""
    sha = _ok(runner, ["git", "rev-list", "-n", "1", f"v{version}"], repo, f"no tag v{version}").strip()
    try:
        with open(promote_path, "r", encoding="utf-8") as f:
            text = f.read()
    except OSError:
        text = ""
    if not promote_ok(text, sha):
        raise Stop(f"no passing promote check for v{version} at {sha} ({promote_path})")
    _ok(runner, ["git", "merge-base", "--is-ancestor", sha, MAIN_BRANCH], repo,
        f"v{version}'s commit {sha} is not on {MAIN_BRANCH}: Sonic's release PR merges first")
    release, before = _assets(runner, version, gh_repo)
    if not release.get("prerelease"):
        raise Stop(f"v{version} is not a pre-release")
    _ok(runner, ["gh", "release", "edit", f"v{version}", "--repo", gh_repo, "--prerelease=false", "--latest"], repo,
        f"v{version} couldn't be made the latest")
    if latest_tag(runner, gh_repo) != f"v{version}":
        raise Stop(f"releases/latest is not v{version} after the flip")
    _release, after = _assets(runner, version, gh_repo)
    if after != before:
        raise Stop(f"v{version}'s assets changed in the flip")
    return [f"flip: v{version} ({sha}) is the latest; {len(after)} assets unchanged"]


# --- 🔥 previews --------------------------------------------------------------------------------------------------- #
def preview_version(published, taken=()):
    """`<published>.<n>` for the next preview built on the newest published version: n one above any taken."""
    if not re.fullmatch(r"\d+\.\d+\.\d+", published or ""):
        raise Stop(f"{published!r} is not a published version")
    n = 0
    for version in taken:
        m = re.fullmatch(re.escape(published) + r"\.(\d+)", str(version))
        if m:
            n = max(n, int(m.group(1)))
    return f"{published}.{n + 1}"


def preview_notes(repo, version, items, date):
    """A 🔥 preview's *What's new* (`items`: the feature guide's items, a list) as the guide's own notes file in `repo`
    for the build only (`app/assets/whats_new/<version>.json`; build_release.sh's preview mode removes it again).
    Refused: a version that isn't a preview's (`<x.y.z>.<n>`), a file already there, an item without a `where` (each
    line leads somewhere: *Show me*), or anything the guide's own check names (its anchors checked for real: the
    help cards, the Settings catalog). -> the path."""
    from app.services import guide, help_cards
    from app.qt import settings_catalog
    if not re.fullmatch(r"\d+\.\d+\.\d+\.\d+", version or ""):
        raise Stop(f"{version!r} is not a preview's version (<published>.<n>)")
    if not isinstance(items, list) or not items:
        raise Stop("a preview's What's new has no items")
    data = {"version": version, "date": date, "items": items}
    try:
        found = guide.problems(data, has_card=help_cards.available, locate=settings_catalog.locate)
    except Exception as e:                            # (an id that isn't text, say: refused, never a traceback)
        raise Stop(f"the preview's What's new can't be checked: {type(e).__name__}: {e}")
    found += [f"item {i.get('id') or n + 1}: no where — each line of a preview's What's new has its Show me"
              for n, i in enumerate(items) if isinstance(i, dict) and not i.get("where")]
    if found:
        raise Stop("the preview's What's new: " + "; ".join(found))
    path = os.path.join(repo, guide.FOLDER, f"{version}.json")
    if os.path.exists(path):
        raise Stop(f"{os.path.relpath(path, repo)} is there already")
    tmp = path + ".part"
    try:
        with open(tmp, "w", encoding="utf-8", newline="\n") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
            f.write("\n")
        os.replace(tmp, path)                         # (whole or not there: never a stub the next try stops on)
    except (OSError, ValueError) as e:
        try:
            os.remove(tmp)
        except OSError:
            pass
        raise Stop(f"the preview's What's new couldn't be written: {e}")
    return path


def feed_versions(feed):
    """The versions the feed has held: its current one and `older/`'s."""
    out = []
    try:
        with open(os.path.join(feed, "update.json"), "r", encoding="utf-8") as f:
            out.append(str(json.load(f).get("version", "")))
    except (OSError, ValueError):
        pass
    try:
        out.extend(os.listdir(os.path.join(feed, "older")))
    except OSError:
        pass
    return out


def _feed_files(dist):
    """update.json's own files in `dist`: the signature, the parts, the installer (never anything else)."""
    with open(os.path.join(dist, "update.json"), "r", encoding="utf-8") as f:
        manifest = json.load(f)
    names = ["update.json.sig"]
    names += [p["asset"] for p in (manifest.get("package") or {}).get("parts") or ()]
    installer = (manifest.get("installer") or {}).get("asset")
    if installer:
        names.append(installer)
    return str(manifest.get("version", "")), [os.path.basename(n) for n in names]


def write_feed(feed, dist, notes):
    """The preview in `dist` into the feed folder: copied whole into `.incoming` and checked, the feed's current
    release moved to `older/<its version>/`, then the new files moved in, update.json last (a PC reading meanwhile
    finds no update.json, or one whose parts are all there). The two *Turn previews on / off here.cmd* written once.
    -> the version."""
    version, names = _feed_files(dist)
    incoming = os.path.join(feed, ".incoming")
    shutil.rmtree(incoming, ignore_errors=True)
    os.makedirs(incoming)
    for name in names + ["update.json"]:
        src = os.path.join(dist, name)
        if not os.path.isfile(src):
            raise Stop(f"the build has no {name}")
        shutil.copyfile(src, os.path.join(incoming, name))
        if sha256(src) != sha256(os.path.join(incoming, name)):
            raise Stop(f"the copy of {name} didn't match")
    with open(os.path.join(incoming, "NOTES.md"), "w", encoding="utf-8") as f:
        f.write(notes)
    old = [v for v in feed_versions(feed)[:1] if v]
    if os.path.isfile(os.path.join(feed, "update.json")):
        base = dest = os.path.join(feed, "older", old[0] if old else "unknown")
        n = 1
        while os.path.exists(dest):                   # (the same version built again: older/<v>-1, -2 …)
            dest = f"{base}-{n}"
            n += 1
        os.makedirs(dest)
        os.replace(os.path.join(feed, "update.json"), os.path.join(dest, "update.json"))
        for name in os.listdir(feed):
            if name not in FEED_KEEP and os.path.isfile(os.path.join(feed, name)):
                os.replace(os.path.join(feed, name), os.path.join(dest, name))
    for name in sorted(os.listdir(incoming), key=lambda n: n == "update.json"):
        os.replace(os.path.join(incoming, name), os.path.join(feed, name))
    os.rmdir(incoming)
    for name, text in (("Turn previews on here.cmd", ON_CMD), ("Turn previews off here.cmd", OFF_CMD)):
        path = os.path.join(feed, name)
        if not os.path.exists(path):
            with open(path, "w", encoding="utf-8", newline="") as f:
                f.write(text)
    return version


# --- the command line -------------------------------------------------------------------------------------------- #
def main(argv=None, runner=run):
    ap = argparse.ArgumentParser(prog="beta_cut.py", description=__doc__.split("\n\n")[0])
    sub = ap.add_subparsers(dest="step", required=True)
    p = sub.add_parser("prove")
    for name in ("--repo", "--base", "--train-head", "--beta", "--version"):
        p.add_argument(name, required=True)
    p = sub.add_parser("guard")
    for name in ("--repo", "--beta", "--stable-tag"):
        p.add_argument(name, required=True)
    p.add_argument("--data-change-ok", default="")
    p = sub.add_parser("publish")
    for name in ("--repo", "--dist", "--version", "--beta", "--notes", "--scratch"):
        p.add_argument(name, required=True)
    p.add_argument("--remote", default="github")
    p = sub.add_parser("flip")
    for name in ("--repo", "--version", "--promote"):
        p.add_argument(name, required=True)
    p = sub.add_parser("preview-version")
    p.add_argument("--published", required=True)
    p.add_argument("--feed", default="")
    p = sub.add_parser("preview-notes")
    for name in ("--repo", "--version", "--items", "--date"):
        p.add_argument(name, required=True)
    p = sub.add_parser("feed")
    for name in ("--feed", "--dist", "--notes"):
        p.add_argument(name, required=True)
    a = ap.parse_args(argv)
    try:
        if a.step == "prove":
            lines = prove(a.repo, a.base, a.train_head, a.beta, a.version, runner)
        elif a.step == "guard":
            lines = guard(a.repo, a.beta, a.stable_tag, a.data_change_ok, runner)
        elif a.step == "publish":
            lines = publish(a.repo, a.dist, a.version, a.beta, a.notes, a.scratch, runner, remote=a.remote)
        elif a.step == "flip":
            lines = flip(a.repo, a.version, a.promote, runner)
        elif a.step == "preview-version":
            lines = [preview_version(a.published, feed_versions(a.feed) if a.feed else ())]
        elif a.step == "preview-notes":
            try:
                with open(a.items, "r", encoding="utf-8") as f:
                    items = json.load(f)
            except (OSError, ValueError) as e:
                raise Stop(f"the preview's What's new can't be read: {e}")
            lines = [f"notes: {preview_notes(a.repo, a.version, items, a.date)}"]
        else:
            with open(a.notes, "r", encoding="utf-8") as f:
                lines = [f"feed: v{write_feed(a.feed, a.dist, f.read())} in {a.feed}"]
    except Stop as e:
        print(f"STOP: {e}")
        return 3
    print("\n".join(lines))
    return 0


if __name__ == "__main__":
    sys.exit(main())
