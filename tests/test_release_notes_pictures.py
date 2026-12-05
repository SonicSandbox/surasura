"""The pictures a learner sees in the README, the Tutorial and the release notes (README-SHOTS, 2026-12-05).

What a wrong answer would cost: a release page that shows a screen the app no longer has. Every 3.0.x notes file
copied one picture line forward from the last, pinned to the v3.0.0 tag, so 3.0.22–3.0.24 showed the retired journey
page (and a 3.0.0-era still with an anime title). From 3.0.25 on, a notes file's pictures point at its own tag's
files (`…/surasura/v<version>/…`): the tag holds the stills as they were at that release, and a retake lands with the
next one. The README and the Tutorial name their pictures by path: each must exist, or the page shows a broken image.
Whether a picture shows today's window stays a person's check (the cut's row and Pre-build_check.md step 3).
"""
import os
import re

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RELEASES = os.path.join(ROOT, "docs", "releases")
FIRST = (3, 0, 25)                       # the first release under the rule; 3.0.0–3.0.24's files stay as published

# A picture or clip of this repo by a git ref: raw.githubusercontent.com/SonicSandbox/surasura/<ref>/…, or
# github.com/SonicSandbox/surasura/(raw|blob)/<ref>/… — the ref is what the rule checks.
REPO_FILE = re.compile(r"https://(?:raw\.githubusercontent\.com/SonicSandbox/surasura|"
                       r"github\.com/SonicSandbox/surasura/(?:raw|blob))/([^/\s\"')]+)/([^\s\"')]+)")
LOCAL_PICTURE = re.compile(r"!\[[^\]]*\]\(([^)\s]+)\)|<img[^>]*\bsrc=\"([^\"]+)\"")


def _version(name):
    m = re.fullmatch(r"RELEASE_v(\d+)\.(\d+)\.(\d+)\.md", name)
    return tuple(int(n) for n in m.groups()) if m else None


def wrong_refs(text, version):
    """[(ref, path)] for every link to this repo's files in `text` whose ref isn't the notes' own tag."""
    tag = "v" + ".".join(str(n) for n in version)
    return [(ref, path) for ref, path in REPO_FILE.findall(text) if ref != tag]


def _notes():
    for name in sorted(os.listdir(RELEASES)):
        v = _version(name)
        if v:
            with open(os.path.join(RELEASES, name), encoding="utf-8") as f:
                yield name, v, f.read()


def test_every_release_note_from_3_0_25_points_its_pictures_at_its_own_tag():
    # The rule itself: a notes file from 3.0.25 on links this repo's files only at its own tag.
    bad = {name: wrong_refs(text, v) for name, v, text in _notes() if v >= FIRST and wrong_refs(text, v)}
    assert not bad, f"notes linking another ref than their own tag (switch it to v<version>): {bad}"


def test_the_check_catches_the_3_0_24_pin_and_passes_a_notes_own_tag():
    # Real data: 3.0.24's published notes carried 3.0.0's journey still, the line the rule exists for.
    with open(os.path.join(RELEASES, "RELEASE_v3.0.24.md"), encoding="utf-8") as f:
        text = f.read()
    assert ("v3.0.0", "docs/assets/images/readme/journey.png") in wrong_refs(text, (3, 0, 24))
    own = text.replace("/surasura/v3.0.0/", "/surasura/v3.0.24/")
    assert wrong_refs(own, (3, 0, 24)) == []
    # A branch name is never a tag: 3.0-dev moves after the release, and so would its pictures.
    line = "![x](https://raw.githubusercontent.com/SonicSandbox/surasura/3.0-dev/docs/assets/images/readme/mine.png)"
    assert wrong_refs(line, (3, 0, 25)) == [("3.0-dev", "docs/assets/images/readme/mine.png")]
    # Both link shapes, and a quoted <img src> as the 2.3 notes write it.
    img = '<img src="https://github.com/SonicSandbox/surasura/raw/main/docs/assets/images/x.png" width=400>'
    assert wrong_refs(img, (3, 0, 25)) == [("main", "docs/assets/images/x.png")]
    # Empty notes: nothing to check, nothing wrong.
    assert wrong_refs("", (3, 0, 25)) == []


def test_every_picture_the_readme_and_the_tutorial_name_is_in_the_repo():
    # README.md and docs/Tutorial.md name their pictures by relative path: a renamed or missing file is a broken image
    # on GitHub's page (a retake keeps each file's name for this reason).
    missing = []
    for page in ("README.md", os.path.join("docs", "Tutorial.md")):
        with open(os.path.join(ROOT, page), encoding="utf-8") as f:
            text = f.read()
        here = os.path.dirname(os.path.join(ROOT, page))
        for a, b in LOCAL_PICTURE.findall(text):
            src = a or b
            if "://" in src:
                continue
            if not os.path.isfile(os.path.normpath(os.path.join(here, src))):
                missing.append((page, src))
    assert not missing, f"pictures named but not in the repo: {missing}"
