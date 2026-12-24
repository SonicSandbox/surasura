"""What the journey's settings show is what is saved (J-SET-SMALL): the page in headless Edge with a stand-in door that
keeps state, as Surasura does — it hands the settings back only once settings.json changed since the render.

What a wrong answer would cost a learner: a row lit on a choice Surasura never took, a ⚙ left open that contradicts
Settings, a page back in Night after a reload because Surasura is closed, or a press made in one tab lost to another's.
"""
import os

import pytest

from tests import journey_page_fixture as fx
from tests.journey_page_edge import Edge, find_edge

LANGUAGES = ("ja", "zh")
pytestmark = pytest.mark.skipif(find_edge() is None, reason="no Edge here")

# `__app`: Surasura. saved: its settings · changed: settings.json written since the render · refuse: it takes no press ·
# closed · unread: its read-back fails · held: {route: a promise its answer waits for, already worked out}
DOOR = """window.__app = { saved: %s, changed: false, refuse: false, closed: false, held: {}, sets: [] };
  window.__J_FAKE_DOOR = async (route, body) => { const A = window.__app;
    if (A.closed) return { ok: false, offline: true, why: "closed" };
    let a = { ok: true, at: Date.now() };
    if (route === "hello") a.routes = ["state", "settings/set", "words/mark"];
    if (route === "state" && A.unread) return { ok: false, error: "busy" };
    if (route === "state") { a.marks = {}; if (A.changed) a.settings = JSON.parse(JSON.stringify(A.saved)); }
    if (route === "settings/set") { A.sets.push([body.key, body.value]);
      if (A.refuse) a = { ok: false, kind: "refused", error: "Surasura couldn't read that setting." };
      else { A.saved[body.key] = body.value; A.changed = true; a.saved = body.value; } }
    if (A.held[route]) await A.held[route];
    return a; };
  window.__rows = () => Object.fromEntries([...document.querySelectorAll("#set-sheet .srow")].map((r) =>
    [r.dataset.set, [...r.querySelectorAll(".seg .on")].map((b) => b.textContent).join("|") + (r.querySelector(".wt") ? " ⧗" : "")]));
  window.__press = (k, t) => [...document.querySelectorAll(`#set-sheet .srow[data-set="${k}"] [data-val]`)].find((b) => b.textContent === t).click();
  window.__settled = async () => { for (let i = 0; i < 20; i++) await new Promise((r) => setTimeout(r, 0)); };
"""
SAVED = """{ theme: "night", journey_word_size: "m", journey_pitch: "shown", journey_keys: "qwerty", source_display: "icon",
  journey_first_meeting: true, meaning_size: 100, "logic.context.max_contexts": 3 }"""


@pytest.fixture(scope="module")
def edge():
    """One browser for the file: every start and end of an Edge is slow on a busy PC."""
    with Edge() as e:
        yield e


@pytest.fixture
def opened(edge, tmp_path):
    """(the browser with nothing kept, write(lang, stamp) -> the address of a page written once)."""
    def write(lang, stamp="1763700000000"):
        path = os.path.join(str(tmp_path), f"{lang}-{stamp}.html")
        with open(path, "w", encoding="utf-8", newline="\n") as f:
            f.write(fx.assemble(fx.build(lang, 40, stamp=stamp)))
        return "file:///" + path.replace("\\", "/")
    blank = os.path.join(str(tmp_path), "blank.html")           # the last test's page is gone before its storage is
    with open(blank, "w", encoding="utf-8") as f:
        f.write("<title>blank</title>")
    assert edge.open("file:///" + blank.replace("\\", "/"), until="document.title === 'blank'", seconds=30)
    edge.evaluate("localStorage.clear(); sessionStorage.clear()")
    yield edge, write
    assert not edge.errors(), edge.errors()


def _open(e, url, door=True):
    assert e.open(url, seconds=30), e.errors()
    if door:
        e.evaluate(DOOR % SAVED)
        e.evaluate("(async () => { await window.__J.hello(); })()")


def _js(e, body):
    return e.evaluate("(async () => { const J = window.__J, A = window.__app; " + body + " })()")


# --- a change made in the app, the ⚙ left open -------------------------------------------------------------------------- #
@pytest.mark.parametrize("lang", LANGUAGES)
def test_the_cog_left_open_follows_a_change_made_in_the_app(opened, lang):
    e, write = opened
    _open(e, write(lang))
    got = _js(e, """J.openSettings(); const before = __rows();
      Object.assign(A.saved, { theme: "light", journey_word_size: "l", journey_pitch: "hidden", journey_first_meeting: false, journey_keys: "dvorak" }); A.changed = true;
      await J.hello(); return { before, rows: __rows(), look: document.documentElement.dataset.theme, known: J.KEYS().known, sets: A.sets };""")
    assert got["before"]["theme"] == "Night" and got["before"]["word_size"] == "M"
    rows = got["rows"]
    assert (rows["theme"], rows["word_size"], rows["pitch"], rows["first_meeting"], rows["keys"]) == ("Light", "L", "Hidden · press F", "Hidden", "Dvorak")
    assert got["look"] == "light" and got["known"] == "'", "the page itself is on what is saved, the keys too"
    assert got["sets"] == [], "a change read back is never written again"


def test_a_change_read_back_never_moves_a_row_whose_press_is_on_its_way(opened):
    e, write = opened
    _open(e, write("ja"))
    got = _js(e, """J.openSettings(); let go; A.held["settings/set"] = new Promise((r) => { go = r; });
      const was = { ...A.saved }; __press("theme", "Light"); const pressed = __rows().theme;
      A.saved = { ...was, journey_word_size: "l" }; A.changed = true; await J.readState(); const read = __rows();
      A.saved.theme = "light"; go(); await __settled(); return { pressed, read, end: __rows() };""")
    assert got["pressed"].startswith("Light") and got["read"]["theme"].startswith("Light") and got["read"]["word_size"] == "L"
    assert got["end"]["theme"] == "Light"


def test_an_answer_worked_out_before_a_press_was_taken_never_puts_the_old_choice_back(opened):
    e, write = opened
    _open(e, write("ja"))
    got = _js(e, """J.openSettings(); A.changed = true; let go; A.held.state = new Promise((r) => { go = r; });
      const read = J.readState(); await __settled(); __press("theme", "Light"); await __settled(); go(); await read;
      return [__rows().theme, document.documentElement.dataset.theme];""")
    assert got == ["Light", "light"]


# --- a refused press ------------------------------------------------------------------------------------------------------- #
@pytest.mark.parametrize("lang", LANGUAGES)
def test_a_refused_press_goes_back_to_what_is_saved(opened, lang):
    # settings.json unchanged since the render: the door's read-back says nothing of the settings
    e, write = opened
    _open(e, write(lang))
    got = _js(e, """J.openSettings(); A.refuse = true; const was = __rows();
      __press("theme", "Light"); __press("pitch", "Hidden · press F"); __press("keys", "Dvorak"); await __settled();
      return { was, rows: __rows(), look: document.documentElement.dataset.theme, known: J.KEYS().known, said: document.querySelector("#toast span").textContent };""")
    assert got["rows"] == got["was"] and got["look"] == "night" and got["known"] == "q"
    assert "couldn't read" in got["said"]


def test_a_refused_press_goes_back_to_the_last_press_that_was_taken(opened):
    # two quick presses: the first is taken, the second refused before the first's answer is drawn
    e, write = opened
    _open(e, write("ja"))
    got = _js(e, """J.openSettings(); let go; A.held["settings/set"] = new Promise((r) => { go = r; });
      __press("word_size", "L"); A.refuse = true; __press("word_size", "S"); A.held.state = new Promise(() => {}); go(); await __settled();
      return [__rows().word_size, document.documentElement.style.getPropertyValue("--wsz")];""")
    assert got == ["L", "62px"]


def test_an_older_press_taken_after_the_newest_was_refused_is_what_the_row_shows(opened):
    e, write = opened
    _open(e, write("ja"))
    got = _js(e, """J.openSettings(); let go; A.held["settings/set"] = new Promise((r) => { go = r; }); __press("word_size", "L");
      delete A.held["settings/set"]; A.refuse = true; A.held.state = new Promise(() => {}); __press("word_size", "S"); await __settled(); const refused = __rows().word_size;
      go(); await __settled(); return [refused, __rows().word_size];""")
    assert got == ["M", "L"]


def test_a_press_kept_while_closed_and_refused_later_goes_back_too(opened):
    e, write = opened
    _open(e, write("ja"))
    got = _js(e, """J.openSettings(); A.closed = true; J.setDoor("off"); __press("theme", "Light"); await __settled(); const kept = __rows().theme;
      A.closed = false; A.refuse = true; await J.hello(); const after = [__rows().theme, document.documentElement.dataset.theme, J.QUEUE().length, document.querySelector("#toast span").textContent];
      A.refuse = false; A.closed = true; J.setDoor("off"); __press("theme", "Light"); A.closed = false; await J.hello();
      return { kept, after, taken: __rows().theme };""")
    assert got["kept"] == "Light ⧗" and got["after"] == ["Night", "night", 0, "Surasura couldn't read that setting."]
    assert got["taken"] == "Light", "taken at the next hello: the ⧗ goes with it"


def test_a_refused_key_goes_back_in_the_open_keys_sheet(opened):
    e, write = opened
    _open(e, write("ja"))
    got = _js(e, """J.openKeys(); const key = () => document.querySelector('[data-bind="known"]').textContent, was = key(); A.refuse = true;
      document.querySelector('[data-preset="dvorak"]').click(); const pressed = key(); await __settled(); return [was, pressed, key()];""")
    assert got == ["Q", "'", "Q"]


# --- Surasura closed, the page reloaded -------------------------------------------------------------------------------------- #
LOOK = """[document.documentElement.dataset.theme, document.documentElement.style.getPropertyValue("--wsz"), J.KEYS().known]"""


@pytest.mark.parametrize("lang", LANGUAGES)
@pytest.mark.parametrize("where", ["page", "app"])
def test_a_saved_look_shows_at_once_after_a_reload_with_surasura_closed(opened, lang, where):
    e, write = opened
    url = write(lang)
    _open(e, url)
    if where == "page":
        _js(e, """J.openSettings(); __press("theme", "Light"); __press("word_size", "L"); __press("keys", "Dvorak"); await __settled();""")
    else:
        _js(e, """Object.assign(A.saved, { theme: "light", journey_word_size: "l", journey_keys: "dvorak" }); A.changed = true; await J.hello();""")
    _open(e, url, door=False)                               # Surasura closed: nothing answers
    got = _js(e, "J.openSettings(); return { look: " + LOOK + ", rows: Object.fromEntries([...document.querySelectorAll('#set-sheet .srow')].map((r) => [r.dataset.set, r.querySelector('.seg .on').textContent])), waits: Object.keys(J.SET_WAIT) };")
    assert got["look"] == ["light", "62px", "'"]
    assert got["rows"]["theme"] == "Light" and got["rows"]["word_size"] == "L" and got["waits"] == []


def test_a_page_made_since_shows_its_own_settings_never_the_older_kept_ones(opened):
    e, write = opened
    _open(e, write("ja"))
    _js(e, """J.openSettings(); __press("theme", "Light"); await __settled();""")
    _open(e, write("ja", stamp="4102444800000"), door=False)      # a Generate after the press: its head is newer
    assert _js(e, "return " + LOOK) == ["night", "52px", "q"]


def test_only_what_surasura_said_since_a_page_was_made_goes_over_it(opened):
    # a tab from before the Generate, its read-back failing: its press is news, its old theme isn't
    e, write = opened
    url = write("ja")
    _open(e, url)
    _js(e, "A.changed = true; await J.hello();")                 # Surasura said them all, before the page below was made
    e.evaluate("(() => { const now = Date.now; Date.now = () => now() + 1e12; })()")           # (pressed after the page below was made)
    # (a focus asks again, in its own time under load: that read-back fails too, or Night would be Surasura's newest word)
    _js(e, """A.unread = true; dispatchEvent(new Event("focus")); await __settled(); J.openSettings(); __press("word_size", "L"); await __settled();""")
    made = fx.build("ja", 40, stamp="2000000000000")
    made["head"]["settings"]["theme"] = "light"
    path = url[len("file:///"):].replace(".html", "-new.html")
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        f.write(fx.assemble(made))
    _open(e, "file:///" + path, door=False)
    assert _js(e, "return " + LOOK)[:2] == ["light", "62px"]


@pytest.mark.parametrize("kept", ['"x"', "[]", "7", "{", '{"theme":"light"}', '{"theme":["light"]}', '{"theme":["light","soon"]}',
                                  '{"theme":[null,1e15],"journey_first_meeting":["false",1e15],"no_such":[1,1e15]}'])
def test_a_broken_kept_look_opens_the_page_as_made(opened, kept):
    e, write = opened
    url = write("ja")
    _open(e, url, door=False)
    e.evaluate("for (const k of Object.keys(localStorage)) if (k.startsWith('surasura_journey_set_')) localStorage.removeItem(k); "
               "localStorage.setItem('surasura_journey_set_' + (window.__J.page.head.library || 'nolib') + '_ja', " + repr(kept) + ")")
    _open(e, url, door=False)
    assert _js(e, "return [..." + LOOK + ", J.SET.first_meeting]") == ["night", "52px", "q", True]


# --- two tabs, Surasura closed ------------------------------------------------------------------------------------------------ #
def test_a_press_kept_in_another_tab_is_still_there_after_this_tabs_own(opened):
    e, write = opened
    url = write("ja")
    find = "const KEY = Object.keys(localStorage).find((k) => k.startsWith('surasura_door_queue_')); "
    _open(e, url, door=False)
    other = _js(e, "J.setSetting('theme', 'light'); J.setSetting('word_size', 's'); " + find + "return [KEY, localStorage.getItem(KEY)];")
    e.evaluate("localStorage.clear()")
    _open(e, url, door=False)                               # this tab: open before the other's presses
    e.evaluate(f"localStorage.setItem({other[0]!r}, {other[1]!r})")
    got = _js(e, "J.setSetting('pitch', 'hidden'); J.setSetting('word_size', 'l'); " + find + "return JSON.parse(localStorage.getItem(KEY)).map((q) => [q.body.key, q.body.value]);")
    want = [["theme", "light"], ["journey_pitch", "hidden"], ["journey_word_size", "l"]]
    assert sorted(got) == sorted(want), "the other tab's press kept, the newer of two on one setting alone"
    _open(e, url, door=False)
    assert _js(e, "return [J.SET.theme, J.SET.pitch, J.SET.word_size]") == ["light", "hidden", "l"]
    # sent: this tab's own go, and nothing of theirs comes back
    e.evaluate(DOOR % SAVED)
    assert _js(e, "await J.hello(); " + find + "return [A.sets.length, KEY || null];") == [3, None]


def test_a_press_taken_now_ends_an_older_one_another_tab_left_waiting(opened):
    e, write = opened
    url = write("ja")
    find = "const KEY = Object.keys(localStorage).find((k) => k.startsWith('surasura_door_queue_')); "
    _open(e, url, door=False)
    other = _js(e, "J.setSetting('theme', 'light'); J.setSetting('pitch', 'hidden'); " + find + "return [KEY, localStorage.getItem(KEY)];")
    e.evaluate("localStorage.clear()")
    _open(e, url)
    e.evaluate(f"localStorage.setItem({other[0]!r}, {other[1]!r})")
    got = _js(e, "J.setSetting('theme', 'night'); await __settled(); " + find + "return JSON.parse(localStorage.getItem(KEY)).map((q) => q.body.key);")
    assert got == ["journey_pitch"], "never sent later over the newer choice; the other press still waits"
