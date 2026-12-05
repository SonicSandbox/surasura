"""The pictures a learner sees in the README, the Tutorial and the release notes (README-SHOTS, 2026-12-05).

What a wrong answer would cost: a release page that shows a screen the app no longer has. Every 3.0.x notes file
copied one picture line forward from the last, pinned to the v3.0.0 tag, so 3.0.22–3.0.24 showed the retired journey
page (an older still). From 3.0.25 on, a notes file's pictures point at its own tag's files (`…/surasura/v<version>/…`):
the tag holds the stills as they were at that release, and a retake lands with the next one; a relative picture shows
nothing on the release page, so a notes file names none. The README and the Tutorial name their pictures by path: each
must exist, or the page shows a broken image. Whether a picture shows today's window stays a person's check at every
release.
"""
import os
import re
from urllib.parse import unquote

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RELEASES = os.path.join(ROOT, "docs", "releases")
FIRST = (3, 0, 25)                       # the first release under the rule; 3.0.0–3.0.24's files stay as published

# Any file of this repo by a git ref (a picture, a clip, a doc): raw.githubusercontent.com/SonicSandbox/surasura/<ref>/…
# or github.com/SonicSandbox/surasura/(raw|blob)/<ref>/…, the ref also written refs/tags/<ref> or refs/heads/<ref>. The
# ref is what the rule checks. GitHub reads the owner and the repo in any case.
REPO_FILE = re.compile(r"https?://(?:raw\.githubusercontent\.com/SonicSandbox/surasura|"
                       r"github\.com/SonicSandbox/surasura/(?:raw|blob))/(?:refs/(?:tags|heads)/)?"
                       r"([^/\s\"'<>)]+)/([^\s\"'<>)?#]+)", re.I)
# A picture: ![alt](path "title") / ![alt](<path>), or <img src="path"> / <img src='path'>.
LOCAL_PICTURE = re.compile(r"!\[[^\]]*\]\(<?([^)\s>]+)>?[^)]*\)|<img[^>]*?\bsrc\s*=\s*[\"']([^\"']+)[\"']", re.I)


def _version(name):
    """RELEASE_v3.0.25.md -> (3, 0, 25); a pre-release's file (RELEASE_v3.0.25-beta.md) is its release's."""
    m = re.fullmatch(r"RELEASE_v(\d+)\.(\d+)\.(\d+)(?:-[\w.]+)?\.md", name)
    return tuple(int(n) for n in m.groups()) if m else None


def wrong_refs(text, version):
    """[(ref, path)] for every link to this repo's files in `text` whose ref isn't the notes' own tag, and
    [("relative", path)] for every picture named by a relative path."""
    tag = "v" + ".".join(str(n) for n in version)
    wrong = [(ref, path) for ref, path in REPO_FILE.findall(text) if ref != tag]
    return wrong + [("relative", a or b) for a, b in LOCAL_PICTURE.findall(text) if "://" not in (a or b)]


def _notes(folder=RELEASES):
    for name in sorted(os.listdir(folder)):
        v = _version(name)
        if v:
            with open(os.path.join(folder, name), encoding="utf-8") as f:
                yield name, v, f.read()


def _broken(folder=RELEASES):
    """{notes file: its wrong links} for every notes file under the rule (FIRST on)."""
    return {name: wrong_refs(text, v) for name, v, text in _notes(folder) if v >= FIRST and wrong_refs(text, v)}


def _missing(root=ROOT, pages=("README.md", os.path.join("docs", "Tutorial.md"))):
    """[(page, src)] for every relative picture a page names that isn't a file."""
    missing = []
    for page in pages:
        with open(os.path.join(root, page), encoding="utf-8") as f:
            text = f.read()
        here = os.path.dirname(os.path.join(root, page))
        for a, b in LOCAL_PICTURE.findall(text):
            src = a or b
            if "://" in src:
                continue
            if not os.path.isfile(os.path.normpath(os.path.join(here, unquote(src)))):
                missing.append((page, src))
    return missing


def test_every_release_note_from_3_0_25_points_its_pictures_at_its_own_tag():
    # The rule itself: a notes file from 3.0.25 on links this repo's files only at its own tag.
    bad = _broken()
    assert not bad, f"notes linking another ref than their own tag, or a relative picture (use v<version>): {bad}"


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
    # The other shapes a link takes: refs/tags/, http, the owner in another case, a single-quoted <IMG>, a query.
    tagged = "![x](https://raw.githubusercontent.com/SonicSandbox/surasura/refs/tags/v3.0.25/docs/a.png)"
    assert wrong_refs(tagged, (3, 0, 25)) == []
    loose = "<IMG src='http://raw.githubusercontent.com/sonicsandbox/surasura/main/docs/a.png?raw=true'>"
    assert wrong_refs(loose, (3, 0, 25)) == [("main", "docs/a.png")]
    # A relative picture shows nothing on a release page.
    assert wrong_refs("![x](docs/assets/images/readme/mine.png)", (3, 0, 25)) == [
        ("relative", "docs/assets/images/readme/mine.png")]
    # A pre-release's notes file is its release's: checked from 3.0.25 on too; other names are not notes.
    assert _version("RELEASE_v3.0.25-beta.md") == (3, 0, 25) and _version("RELEASE_v3.1.0.md") == (3, 1, 0)
    assert _version("RELEASE_NOTES.md") is None
    # Empty notes: nothing to check, nothing wrong.
    assert wrong_refs("", (3, 0, 25)) == []


def test_the_rule_starts_at_3_0_25_and_leaves_the_published_notes_as_they_are(tmp_path):
    # No 3.0.25 notes file exists yet: a folder with one shows the rule bites there and not on 3.0.24's (as published).
    pin = "![x](https://raw.githubusercontent.com/SonicSandbox/surasura/v3.0.24/docs/assets/images/readme/journey.png)\n"
    (tmp_path / "RELEASE_v3.0.24.md").write_text(pin.replace("v3.0.24", "v3.0.0"), encoding="utf-8")
    (tmp_path / "RELEASE_v3.0.25.md").write_text(pin, encoding="utf-8")
    (tmp_path / "RELEASE_v3.0.26-beta.md").write_text(pin.replace("v3.0.24", "v3.0.26"), encoding="utf-8")
    assert _broken(str(tmp_path)) == {"RELEASE_v3.0.25.md": [("v3.0.24", "docs/assets/images/readme/journey.png")]}


def test_every_picture_the_readme_and_the_tutorial_name_is_in_the_repo():
    # README.md and docs/Tutorial.md name their pictures by relative path: a renamed or missing file is a broken image
    # on GitHub's page (a retake keeps each file's name for this reason).
    missing = _missing()
    assert not missing, f"pictures named but not in the repo: {missing}"


def test_a_picture_path_with_a_space_or_japanese_is_found_and_a_missing_one_is_named(tmp_path):
    # GitHub resolves a %20 in a picture's path to the file's space; a CRLF page, a Japanese file name, and an empty
    # page (nothing named, nothing missing) are read the same way.
    (tmp_path / "img").mkdir()
    (tmp_path / "img" / "the journey.png").write_bytes(b"\x89PNG")
    (tmp_path / "img" / "旅.png").write_bytes(b"\x89PNG")
    (tmp_path / "README.md").write_text("![a](img/the%20journey.png)\r\n<img src='img/旅.png'>\r\n![b](img/gone.png)\r\n",
                                        encoding="utf-8")
    (tmp_path / "EMPTY.md").write_text("", encoding="utf-8")
    assert _missing(str(tmp_path), ("README.md", "EMPTY.md")) == [("README.md", "img/gone.png")]
