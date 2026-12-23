"""Bring 鵜 Ukai's learner build into vendor/ukai (DEV ONLY; UKAI-SETUP, 3.0.28).

Ukai (github.com/SonicSandbox/ukai, public, GPL-3.0-or-later) ships inside Surasura until the browsers' stores list
it: the learner loads this folder with *Load unpacked* (Tools › Ukai › *Set up*). What goes in is the store zip's own
file list, made by Ukai's own `tools/pack.js` `stage()` (no capture probe, the console switches off) — with ONE
difference: the manifest is kept whole, its `"key"` included, so an unpacked Ukai gets the pinned id Surasura accepts
(`app/services/ukai_pairing.DEV_ID`); the store zip strips it. And its version carries the build (UKAI-STALE): the
ukai commit's count as a fourth part (`stamp`: 0.2.0 → 0.2.0.431), so each vendoring is a higher version — Chrome sees
the change, and a Ukai still running an older build reloads itself when hello says this one (`ukai_build`).

    python scripts/vendor_ukai.py <ukai checkout> --commit <sha> [--node <node.exe>]

The checkout must be clean and at that commit (the record names it). Writes `vendor/ukai/` afresh and
`vendor/ukai.json` (the commit, the version, the id, each file's sha256); the same commit gives the same bytes.
Needs Node (pack.js is Ukai's); nothing here is needed to run Surasura.
"""
import argparse
import base64
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
VENDOR = os.path.join(ROOT, "vendor")
OUT = os.path.join(VENDOR, "ukai")
RECORD = os.path.join(VENDOR, "ukai.json")
REPO = "https://github.com/SonicSandbox/ukai"

# pack.js's stage() over the checkout, every file as base 64 (its manifest without "key": put back below)
STAGE_JS = ("const p = require(require('node:path').join(process.argv[1], 'tools', 'pack.js'));"
            "const out = {}; for (const [n, b] of p.stage(process.argv[1])) out[n] = b.toString('base64');"
            "process.stdout.write(JSON.stringify(out));")


def extension_id(key_b64):
    """Chrome's id for a manifest "key": the first 32 hex of the key's sha256, 0-f read as a-p."""
    digest = hashlib.sha256(base64.b64decode(key_b64)).hexdigest()[:32]
    return "".join(chr(ord("a") + int(c, 16)) for c in digest)


_VERSION = re.compile(rb'("version"\s*:\s*")(\d{1,5}(?:\.\d{1,5}){0,2})(")')
MAX_PART = 65535                    # Chrome's most for each of a version's (at most four) parts


def stamp(raw, build):
    """The manifest's bytes with its version's build part added (`"0.2.0"` → `"0.2.0.<build>"`), nothing else
    changed. Refused (SystemExit): no one version of one to three parts, or a build past Chrome's 65535."""
    found = _VERSION.findall(raw)
    if len(found) != 1 or isinstance(build, bool) or not isinstance(build, int) or not 0 <= build <= MAX_PART \
            or any(int(p) > MAX_PART for p in found[0][1].split(b".")):
        raise SystemExit(f"refused: can't stamp build {build!r} on the manifest's version")
    return _VERSION.sub(lambda m: m[1] + m[2] + b"." + str(build).encode() + m[3], raw, count=1)


def _git(checkout, *args):
    return subprocess.run(["git", "-C", checkout, *args], check=True, capture_output=True, text=True).stdout.strip()


def stage(checkout, node):
    """-> {name: bytes}: pack.js's files, the manifest as the checkout holds it (its key kept)."""
    done = subprocess.run([node, "-e", STAGE_JS, os.path.abspath(checkout)], check=True, capture_output=True)
    files = {name: base64.b64decode(data) for name, data in json.loads(done.stdout).items()}
    with open(os.path.join(checkout, "manifest.json"), "rb") as f:
        files["manifest.json"] = f.read()
    return files


def record(files, commit):
    manifest = json.loads(files["manifest.json"])
    return {"ukai": {"repo": REPO, "commit": commit, "version": manifest["version"],
                     "id": extension_id(manifest["key"])},
            "files": {name: hashlib.sha256(data).hexdigest() for name, data in sorted(files.items())}}


def write(files, rec, out=OUT, record_path=RECORD):
    """vendor/ukai afresh (built beside it, then put in its place) and the record."""
    bad = [n for n in files if any(part.startswith("_") for part in n.split("/"))]
    if bad:                          # Chrome refuses to load a folder holding a name that starts with "_"
        raise SystemExit(f"refused: {bad[0]} starts with '_'")
    tmp = out + ".new"
    shutil.rmtree(tmp, ignore_errors=True)
    for name, data in files.items():
        path = os.path.join(tmp, *name.split("/"))
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "wb") as f:
            f.write(data)
    shutil.rmtree(out, ignore_errors=True)
    os.replace(tmp, out)
    with open(record_path, "w", encoding="utf-8", newline="\n") as f:
        json.dump(rec, f, indent=1, sort_keys=True, ensure_ascii=False)
        f.write("\n")


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("checkout")
    ap.add_argument("--commit", required=True)
    ap.add_argument("--node", default="node")
    args = ap.parse_args(argv)
    head = _git(args.checkout, "rev-parse", "HEAD")
    if not head.startswith(args.commit):
        raise SystemExit(f"refused: the checkout is at {head[:12]}, not {args.commit}")
    if _git(args.checkout, "status", "--porcelain"):
        raise SystemExit("refused: the checkout has changes")
    if _git(args.checkout, "rev-parse", "--is-shallow-repository") != "false":     # (its count: a lower build)
        raise SystemExit("refused: a shallow clone (its commit count, the version's build, would be too low)")
    files = stage(args.checkout, args.node)
    files["manifest.json"] = stamp(files["manifest.json"], int(_git(args.checkout, "rev-list", "--count", "HEAD")))
    rec = record(files, head)
    write(files, rec)
    print(f"vendor/ukai: Ukai {rec['ukai']['version']} at {head[:12]}, {len(files)} files, id {rec['ukai']['id']}")


if __name__ == "__main__":
    sys.exit(main())
