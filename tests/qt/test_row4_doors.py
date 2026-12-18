"""Row 4's doors on the Settings tab's list (W3.4; `app/qt/windows.py` `OPENERS`): Speech (Koe) and Video transcripts
(*Preview a video* retired with the YouTube preview, PREVIEW-RETIRE 3.0.28) — shown by the Tk dashboard's rules,
each opening its module's window lazily.

What a wrong answer would cost: Speech advertised to every user before they revealed it (the reveal gate: the line in
settings.json), or hidden once revealed (the documented reveal line is `"enable_koe": false`, and Tk showed *Speech
settingsâ€¦* for it: the key and the voice would be out of reach); the downloader shown with its switch off, or
hidden with it on; a door shown for a module the build doesn't have (a dead button); a door that reads a file on the
window's thread to decide.
"""
import pytest

pytest.importorskip("PyQt6")

from app.qt import windows  # noqa: E402

ROW4 = ("youtube-downloader", "koe")
# The modules live in the private repo, laid over this tree: a public checkout has none, and every door hides (the
# last test's case). The rules themselves are proven where the modules are. Koe is shelved (3.0.18): its door
# stays registered and hides, as a public checkout's does.
needs = {m: pytest.mark.skipif(not windows.module_present(m), reason=f"modules/{m} is not in this checkout")
         for m in ("youtube_downloader",)}


def _door(name):
    return next(op for op in windows.OPENERS if op.name == name)


@pytest.fixture(autouse=True)
def _modules_looked_for(monkeypatch):
    # The window looks for the modules once, on a worker, after it opened (`windows._FOUND`); these tests ask the rules
    # directly, so the look's answer is what this checkout holds.
    monkeypatch.setattr(windows, "_FOUND", {m: windows.module_present(m) for m in ("koe", "youtube_downloader")})


def test_row_4s_doors_are_registered_with_their_modules():
    assert [op.name for op in windows.OPENERS if op.name in ROW4] == list(ROW4)
    assert {_door(n).module for n in ROW4} == {"youtube_downloader", "koe"}
    assert all(_door(n).label and _door(n).tip for n in ROW4)
    assert "youtube-preview" not in {op.name for op in windows.OPENERS}      # retired (PREVIEW-RETIRE, 3.0.28)


@needs["youtube_downloader"]
@pytest.mark.parametrize("name, key", [("youtube-downloader", "enable_youtube_transcripts")])
def test_the_youtube_door_follows_its_switch(name, key):
    assert windows.available(_door(name), {key: True}, "zh") is True
    assert windows.available(_door(name), {key: False}, "ja") is False
    assert windows.available(_door(name), {}, "ja") is False


@pytest.mark.parametrize("name", ROW4)
def test_a_door_hides_when_its_module_is_absent(name, monkeypatch):
    monkeypatch.setattr(windows, "_FOUND", {"koe": False, "youtube_downloader": False})
    everything = {"enable_koe": True, "enable_youtube_transcripts": True}
    assert windows.available(_door(name), everything, "ja") is False

