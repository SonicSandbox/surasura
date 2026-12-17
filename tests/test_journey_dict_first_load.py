"""The journey page's meaning pane on a fresh open (JOURNEY-DICT-FIRST-LOAD): a learner who left the meaning shown sees
it filled the next time the page opens, by itself — not only after pressing the meaning key twice (hide, then show).

The view (what is open) comes back from the browser, but the pane's dictionaries (meanings, and Yours) were fetched only
on the meaning key's show: a page opened with the pane already shown stayed at "Opening…" (no redraw once the meanings
arrived; Yours never fetched). Run in headless Edge on the fixture (real ja + zh words from Test Resources), the flow a
learner walks: open, show the meaning with its key, open the page again.
"""
import os
import sys

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import journey_page_fixture as fx  # noqa: E402
from journey_page_edge import find_edge  # noqa: E402

needs_edge = pytest.mark.skipif(not find_edge(), reason="Edge isn't installed")

PANE = "document.getElementById('meaning').innerHTML"
OPENING = "document.getElementById('meaning').textContent.includes('Opening')"
SAVED_OPEN = """(() => { const k = Object.keys(localStorage).find((x) => x.startsWith('surasura_journey_view_'));
  try { return !!(k && JSON.parse(localStorage.getItem(k)).open.meaning); } catch (e) { return false; } })()"""


def _press(e, key):
    # a real key through DevTools, as the learner presses it (the page's keydown handler, not doAction)
    code = "Key" + key.upper()
    vk = ord(key.upper())
    e.call("Input.dispatchKeyEvent", type="keyDown", key=key, code=code, text=key, windowsVirtualKeyCode=vk, nativeVirtualKeyCode=vk)
    e.call("Input.dispatchKeyEvent", type="keyUp", key=key, code=code, windowsVirtualKeyCode=vk, nativeVirtualKeyCode=vk)


@needs_edge
@pytest.mark.parametrize("lang,meanings", [("ja", "en"), ("zh", "en"), ("ja", "yours_en"), ("zh", "yours_en"), ("ja", "yours")])
def test_the_meaning_left_shown_fills_on_the_next_open_without_hiding_and_showing_it(tmp_path, lang, meanings):
    from journey_page_edge import Edge
    path = os.path.join(str(tmp_path), f"dict-{lang}-{meanings}.html")
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        f.write(fx.assemble(fx.build(lang, 40, meanings=meanings)))
    url = "file:///" + path.replace("\\", "/")
    with Edge() as e:
        assert e.open(url, seconds=30), e.errors()
        assert e.evaluate("!window.__J.S.open.meaning")              # a first-ever open: the pane starts hidden
        assert e.open_wait("window.__J.blobNow('meanings') !== null")  # the idle step done: the key alone shows it
        _press(e, e.evaluate("window.__J.KEYS().meaning"))
        assert e.open_wait(f"!({OPENING}) && ({PANE}) !== ''"), e.evaluate(PANE)
        assert e.open_wait(SAVED_OPEN), "the shown pane was never saved to the view"
        # the next open: the view comes back with the pane shown, and its dictionaries must follow by themselves
        assert e.open(url, seconds=30), e.errors()
        assert e.evaluate("window.__J.S.open.meaning")
        filled = e.open_wait(f"!({OPENING}) && ({PANE}) !== ''", seconds=8)
        first = e.evaluate(PANE)
        assert filled, f"the meaning pane stays on {first!r}"
        # and it is what hide-then-show draws (the workaround he used): the same words, the same tab
        key = e.evaluate("window.__J.KEYS().meaning")
        _press(e, key)
        _press(e, key)
        assert e.open_wait(f"!({OPENING}) && ({PANE}) !== ''"), e.evaluate(PANE)
        assert e.evaluate(PANE) == first
        if meanings == "en":
            # English shows no Yours tab: its dictionaries are never decoded; the setting turned to Yours, then
            # English while the pane is shown: they come, and the Yours tab fills without the key
            assert e.evaluate("window.__J.blobNow('yours') === null")
            e.evaluate("window.__J.setSetting('meanings', 'yours_en'), 1")
            assert e.open_wait(f"!({OPENING}) && document.querySelector('#meaning [data-mtab=\"yours\"].on') !== null"), e.evaluate(PANE)
        errs = e.errors()
    assert not errs, errs
