"""The journey v3 page (templates/journey/): the template's own rules, read from its source, and its self-checks run in
headless Edge on the fixture (SHAPE v1 from Test Resources, ja + zh) — the speed rows of SPEC §5.4, the redraw budgets
of its Redraw rule, the door's three cases (SPEC §3.5), a route not yet built, the rail contract (SPEC §1.1b) and an
empty library. The page is inert until J-CUT: nothing in the app loads it yet.

The Edge runs skip where Edge isn't installed. On GitHub a timing row that misses is a warning, not a failure: the
speed rows are measured on Sonic's desktop (`with-lock.sh timed`), and a shared runner's clock isn't that desk; every
other check fails the test there too.
"""
import json
import os
import re
import sys
import tempfile
import warnings

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import journey_page_fixture as fx  # noqa: E402
from journey_page_edge import find_edge  # noqa: E402

TEMPLATES = os.path.join(os.path.dirname(HERE), "templates", "journey")
PAGE = os.path.join(TEMPLATES, "page.html")
RAIL_JS = os.path.join(TEMPLATES, "rail-stepper.js")
RAIL_CSS = os.path.join(TEMPLATES, "rail-stepper.css")
TINY_RAIL = os.path.join(HERE, "journey_page_rail_tiny.js")

# SPEC §3.3: the frozen route names; the page sends each by this name and no other
ROUTES = ("hello", "state", "words/mark", "words/undo", "episode/prestudied", "episode/undo", "line/flag",
          "settings/set", "swap/queue", "card/make", "clip/cut", "word/audio", "episode/seen",     # + PRESTUDY-NEW
          "find/words", "find/lines",                                                              # + J-FIND
          "episode/cards",                                                                         # + PRESTUDY-SHOW
          "line/video",                                                                            # + VIDEO-FOUND
          "line/sound",                                                                            # + LINE-SOUND
          "lines/held",                                                                            # + ASK-WHY 2
          "study/cards")                                                                           # + UKAI-SCORE §8.4

# the one learning-side item the page may keep in the browser: its waiting queue (SPEC §3.2, §3.5), one per library
# and language. The view (where you are, List, Focus, what is open) is the page's own and no learning fact.
QUEUE_KEY = "surasura_door_queue_${LIB}"
VIEW_KEY = "surasura_journey_view_${LIB}"
# + "seen" (PRESTUDY-NEW, SPEC § 4): the words he stepped onto since this render, kept with its stamp so a page reopened
# with Surasura closed draws no dot again on a word already sent — the page's own memory; the fact is the store's
VIEW_FIELDS = {"id", "name", "wi", "list", "focus", "filter", "order", "open", "seen",
               "word",             # J-PLACE: the word he is on, beside its number (a place, no learning fact)
               "so", "st",         # JOURNEY-STUDY-ORDER: the study order the view was saved under, and its render
               "back"}             # J-FIND: the place the ↩ goes back to (an episode, a word's place, the filter)

TIMING = re.compile(r"≤ [\d.,]+ ?(ms|s|MB)\b|long task|JS heap")


def _read(path):
    with open(path, encoding="utf-8") as f:
        return f.read()


def _sources():
    return {p: _read(p) for p in (PAGE, RAIL_JS, RAIL_CSS)}


# ---- the template, read from its source ----

def test_page_template_has_each_mark_once_and_the_rail_goes_in_the_head():
    # the render makes its two replacements; a second mark would put the data or a rail in twice
    page = _read(PAGE)
    assert page.count(fx.DATA_MARK) == 1 and page.count(fx.RAIL_MARK) == 1
    assert page.index(fx.RAIL_MARK) < page.index("</head>") < page.index(fx.DATA_MARK)


def test_every_route_of_spec_3_3_is_sent_by_its_frozen_name():
    page = _read(PAGE)
    for route in ROUTES:
        assert f'"{route}"' in page, route
    # nothing is sent under a name outside the table (a renamed route would answer 404 from the door)
    sent = set(re.findall(r'(?:doorCall|write)\("([a-z/]+)"', page))
    assert sent and sent <= set(ROUTES), sent - set(ROUTES)


def test_no_network_but_the_door_on_127_0_0_1():
    for path, src in _sources().items():
        for url in re.findall(r"https?://[^\s\"'`<>)]+", src):
            # the door, Nadeshiko's search and ▶'s line in its YouTube video (UKAI-SCORE §8.1): a link the browser
            # opens on a click (CLAUDE.md §1), never fetched
            assert url.startswith(("http://127.0.0.1:", "https://nadeshiko.co/", "https://youtu.be/")), (path, url)
        for call in ("XMLHttpRequest", "WebSocket", "EventSource", "sendBeacon", "import(", "@import", "<link", "<iframe"):
            assert call not in src, (path, call)
    page = _read(PAGE)
    assert len(re.findall(r"\bfetch\(", page)) == 1 and "fetch(`http://127.0.0.1:${DOOR.port}/v1/${route}`" in page
    nadeshiko = [ln for ln in page.splitlines() if "nadeshiko.co" in ln]
    assert nadeshiko and all('<a class="ib" href="https://nadeshiko.co/' in ln for ln in nadeshiko)
    youtube = [ln for ln in page.splitlines() if "youtu" in ln and "https://" in ln]
    assert len(youtube) == 1 and '<a href="https://youtu.be/' in youtube[0] and 'target="_blank" rel="noopener noreferrer"' in youtube[0]
    csp = re.search(r'http-equiv="Content-Security-Policy" content="([^"]+)"', page).group(1)
    rules = dict((r.split(" ", 1) + [""])[:2] for r in (x.strip() for x in csp.split(";")) if r)
    assert rules["default-src"] == "'none'" and rules["connect-src"] == "http://127.0.0.1:*"
    assert all("http" not in v or "127.0.0.1" in v for v in rules.values()), rules


def test_local_storage_holds_only_the_waiting_queue_the_view_and_the_saved_look():
    page = _read(PAGE)
    keys = re.findall(r"localStorage\.setItem\((\w+),", page)
    # OLD_DONE: the carry-over's done-mark (below); SKEY: the ⚙'s settings as Surasura last said them, for a reload with it closed
    assert set(keys) == {"VIEW_KEY", "OLD_DONE", "SKEY"}, keys
    # the queue: each waiting press under its own name, never one list two tabs would both write
    assert re.findall(r"localStorage\.setItem\((?!\w+,)([^,]+),", page) == ["slot(q)"]
    assert 'const slot = (q) => thing(q) + (q.body.at || "");' in page and "const WKEY = `surasura_door_queue_words_${LANG}`;" in page
    assert "const thing = (q) => `${BY_WORD.includes(q.route) ? WKEY : QKEY} ${q.tag} `;" in page
    assert f"const QKEY = `{QUEUE_KEY}`;" in page and f"const VIEW_KEY = `{VIEW_KEY}`;" in page
    view = re.search(r"localStorage\.setItem\(VIEW_KEY, JSON\.stringify\(\{(.*?)\}\)\)", page).group(1)
    fields = set(re.findall(r"(\w+):", view))
    assert fields <= VIEW_FIELDS, fields - VIEW_FIELDS          # no mark, stone, flag or setting in the view
    for path in (RAIL_JS, RAIL_CSS):
        assert "localStorage" not in _read(path) and "sessionStorage" not in _read(path), path   # a rail keeps nothing


def test_the_old_pages_ignores_are_the_one_thing_read_from_the_browser_and_go_through_the_ignore_route():
    # J-FIX (Sonic's answer to SPEC §9 item 1): nothing of the old journey page's is read from the browser but its
    # ignored words, once, sent through the ⊘ press's own route (no second writer); the old ✓ Completed marks are
    # dropped on purpose, and nothing of the learner's is deleted (the old key is read, never written or removed)
    page = _read(PAGE)
    assert "const OLD_IGNORES = `surasura_ignored_words_${LANG}`;" in page      # the old page's key, per language
    assert set(re.findall(r"localStorage\.getItem\((\w+)", page)) == {"k", "VIEW_KEY", "SKEY", "OLD_IGNORES", "OLD_DONE"}   # `k`: the queue's own
    assert len(re.findall(r"localStorage\.getItem\(k\)", page)) == 1 and 'const all = [...keptNames(QKEY + " "), ...keptNames(WKEY + " ")].map(read)' in page and "one = read(QKEY)" in page
    assert set(re.findall(r"localStorage\.removeItem\((\w+)", page)) == {"QKEY", "slot", "k"}
    assert "surasura_completed" not in page                                     # the old ✓ Completed marks: dropped
    carry = re.search(r"async function carryOldIgnores\(\) \{(.*?)\n\}", page, re.S).group(1)
    assert 'doorCall("words/mark"' in carry and 'mark: "ignore"' in carry
    from app.services import word_marks
    assert int(re.search(r"const OLD_BATCH = (\d+);", page).group(1)) <= word_marks.DOOR_MOST   # what one call takes


def test_the_stepper_rail_never_reads_a_chunk_or_calls_the_door():
    # SPEC §1.1b: a rail draws itself and calls page.go / page.prestudied; the page reads chunks and calls the door
    rail = _read(RAIL_JS)
    for word in ("doorCall", "fetch", "j-c", "gunzip", "DecompressionStream", "MARK", "QUEUE"):
        assert word not in rail, word


def test_the_page_colours_a_percent_by_the_windows_own_bands():
    # one owner for the % bands (app/services/view_rows.py): the page repeats its numbers, so a change there shows here
    from app.services import view_rows
    m = re.search(r"const LEARNED_AT = (\d+), HEADS_UP_BELOW = (\d+);", _read(PAGE))
    assert m and (int(m.group(1)), int(m.group(2))) == (view_rows.LEARNED_AT, view_rows.HEADS_UP_BELOW)
    # ... and Known sentences' (COMPREHENSION-1): one constant, view_rows.SENTENCE_BANDS
    m = re.search(r"const SENTENCE_BANDS = \[(\d+), (\d+)\];", _read(PAGE))
    assert m and (int(m.group(1)), int(m.group(2))) == view_rows.SENTENCE_BANDS



def test_the_page_writes_only_the_settings_keys_of_spec_1_4():
    # the app's own keys (J-SET-TABLE § 2, the same names as the data; *In Focus*, JOURNEY-FIX): the page never invents one
    keys = set(re.findall(r'\{ k: "\w+", key: "([\w.]+)"', _read(PAGE)))
    assert keys == {"logic.context.max_contexts", "journey_pitch", "journey_meanings", "source_display", "journey_word_size",
                    "journey_sentence_size", "theme", "journey_keys", "journey_first_meeting", "journey_focus_desk",
                    "meaning_size", "journey_word_worth"}, keys


def test_the_keys_sheet_says_shift_is_left_free_for_yomitan_in_plain_words():
    # (a tester on 3.0.20) "Shift is never taken: it is Yomitan's." read like stray text in the keys sheet: it says
    # plainly that the page leaves Shift free for Yomitan (the selftest still checks no key is bound to Shift)
    page = _read(PAGE)
    assert "Shift is left free for Yomitan" in page
    assert "Shift is never taken" not in page


def test_the_render_inlines_only_the_chosen_rail():
    parts = fx.build("ja", 12)
    tiny = fx.assemble(parts, rail_css=".tiny{}", rail_js=_read(TINY_RAIL))
    assert 'name: "tiny"' in tiny and 'name: "stepper"' not in tiny and "rs-words" not in tiny
    stepper = fx.assemble(parts)
    assert 'name: "stepper"' in stepper and 'name: "tiny"' not in stepper


def test_the_open_guard_lets_only_a_headless_browser_on_its_own_profile_through():
    # the Edge runs below start msedge headless on a throwaway profile: no window opens, so the guard lets that one
    # through; a browser with a window, or headless on the desktop's own profile, is still refused
    guard = sys.modules["open_guard"]
    edge = "C:\\Program Files (x86)\\Microsoft\\Edge\\Application\\msedge.exe"
    own = os.path.join(tempfile.gettempdir(), "j-page-edge-1")
    assert not guard.viewer([edge, "--headless=new", "--user-data-dir=" + own, "about:blank"])
    assert not guard.viewer(["chrome", "--headless", "--user-data-dir=" + own])
    assert guard.viewer([edge, "--headless=new", "--user-data-dir=", "file:///C:/journey.html"])        # no folder
    profile = os.path.join(os.environ.get("USERPROFILE") or "C:\\Users\\x", "Edge Profile")
    assert guard.viewer([edge, "--headless=new", "--user-data-dir=" + profile, "file:///C:/journey.html"])   # not a temp one
    assert guard.viewer([edge, "file:///C:/journey.html"])
    assert guard.viewer([edge, "--headless=new", "file:///C:/journey.html"])
    assert guard.viewer([edge, "--user-data-dir=H:\\tmp\\p", "file:///C:/journey.html"])
    assert guard.viewer(f'"{edge}" --app=file:///C:/journey.html')
    assert guard.viewer(["firefox", "--headless", "--user-data-dir=/tmp/p"])


# ---- the self-checks in headless Edge ----

needs_edge = pytest.mark.skipif(not find_edge(), reason="Edge isn't installed")

CASES = [
    ("ja", 2000, "", None),
    ("zh", 2000, "", None),
    ("ja", 20000, "", None),
    ("zh", 20000, "", None),
    ("ja", 2000, "door=none", None),                 # the page opened by hand
    ("zh", 2000, "door=off", None),                  # Surasura closed since
    ("ja", 2000, "notyet=line/flag,episode/prestudied,swap/queue,card/make", None),
    ("zh", 2000, "rail=contract", "tiny"),           # a second rail through the page API, page.html unchanged
]


@needs_edge
@pytest.mark.parametrize("lang,n,query,rail", CASES, ids=[f"{c[0]}-{c[1]}-{c[2] or 'door-on'}" for c in CASES])
def test_page_self_checks_in_headless_edge(tmp_path, lang, n, query, rail):
    import journey_page_run as runner
    kw = {"rail_css": ".tiny{display:flex;gap:6px;padding:8px}", "rail_js": _read(TINY_RAIL)} if rail else {}
    path = runner.page_file(str(tmp_path), lang, n, **kw)
    res, errs = runner.run(path, query)
    assert res, f"the self-checks gave no result: {errs}"
    assert not errs, errs
    if res.get("missed"):                              # a run retried for a timing row: which one, said in the summary
        warnings.warn(f"run {res['attempts']} was kept ({lang} {n} {query}); before it missed: {res['missed']}")
    fails = [(name, detail) for name, good, detail in res["out"] if not good]
    timing = [f for f in fails if TIMING.search(f[0])]
    other = [f for f in fails if f not in timing]
    assert not other, other
    if timing and os.environ.get("GITHUB_ACTIONS") == "true":
        warnings.warn(f"timing rows missed on a shared runner ({lang} {n} {query}): {timing}")
    else:
        assert not timing, timing
    assert res["total"] >= (25 if rail else 70)        # the groups ran (a crash ends them early, and says so)


@needs_edge
@pytest.mark.parametrize("lang,width", [("ja", 390), ("zh", 390), ("ja", 800), ("zh", 800)])
def test_page_at_a_phone_and_a_half_screen_width(tmp_path, lang, width):
    # 1280 is the runs above; here nothing is cut off, every press is reachable and 32 px, the meaning never away
    import journey_page_run as runner
    path = runner.page_file(str(tmp_path), lang, 2000)
    res, errs = runner.run(path, "only=layout,a11y", width=width)
    assert res and not errs, errs
    fails = [(name, detail) for name, good, detail in res["out"] if not good]
    assert not fails, fails
    assert any(name.startswith(f"{width} px") for name, _, _ in res["out"])


# JOURNEY-NAMES: the screens the card names, as CSS px at each Windows scale (width / scale, height / scale), and a phone
SIZES = [(round(w / s), round(h / s), s) for w, h in ((1366, 768), (1920, 1080), (2560, 1440)) for s in (1.0, 1.25, 1.5)]
SIZES.append((390, 844, 3.0))
# the episodes measured: the first show's (its part the whole long name) and the second's (a long show, a short part)
NAMED_EPS = """(() => { const p = window.__J.page, out = [];
  for (const show of [0, 1]) for (let i = 0; i < p.count(); i++) { const e = p.ep(i); if (e.show === show && !e.watched && e.new > 0) { out.push(i); break; } }
  return out; })()"""


def _press_tab(e):
    for kind in ("keyDown", "keyUp"):
        e.call("Input.dispatchKeyEvent", type=kind, key="Tab", code="Tab", windowsVirtualKeyCode=9, nativeVirtualKeyCode=9)


@needs_edge
@pytest.mark.parametrize("lang,names", [("ja", "ja"), ("zh", "zh"), ("ja", "en")])
def test_a_long_name_cuts_in_its_own_box_at_every_width_and_scale(tmp_path, lang, names):
    # A long show or episode name ran on under the rail's › button and into the word pane (a tester's screenshot,
    # 3.0.18). Each header row that shows a name is measured at 1366, 1920 and 2560 at 100-150 % and a phone: the
    # name cuts with … inside its own box, nothing of the row is outside the row or its pane, the title ends before the
    # next button, and the full name is on hover and on keyboard focus (journey_page_names.js says what it measures)
    from journey_page_edge import Edge
    path = os.path.join(str(tmp_path), f"names-{lang}-{names}.html")
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        f.write(fx.assemble(fx.build(lang, 40, long_names=names), extra_js=_read(os.path.join(HERE, "journey_page_names.js"))))
    misses = []
    with Edge() as e:
        assert e.open("file:///" + path.replace("\\", "/"), seconds=30), e.errors()
        eps = e.evaluate(NAMED_EPS)
        assert len(eps) == 2, eps
        titles = [e.evaluate(f"window.__J.page.ep({i}).title") for i in eps]
        assert all(len(t) > 30 for t in titles), titles    # the fixture's long names reached the page
        for width, height, scale in SIZES:
            e.call("Emulation.setDeviceMetricsOverride", width=width, height=height, deviceScaleFactor=scale, mobile=False)
            for i in eps:
                misses += [f"{width}x{height} @{int(scale * 100)} %, episode {i}: {m}" for m in e.evaluate(f"window.__names({i})")]
        # keyboard focus: Tab (a real key, through DevTools) onto the rail's title shows the tip with the full name, and
        # the next Tab takes it away with the focus
        e.call("Emulation.setDeviceMetricsOverride", width=1280, height=800, deviceScaleFactor=1, mobile=False)
        for i, title in zip(eps, titles):
            e.evaluate(f"(async () => {{ const J = window.__J; J.go({i}, 0); await J.loadEp({i}); J.drawWord(); document.getElementById('b-set').focus(); return 1; }})()")
            on = False
            for _ in range(4):
                _press_tab(e)
                if e.evaluate("document.activeElement.classList.contains('rs-title')"):
                    on = True
                    break
            assert on, e.evaluate("document.activeElement.outerHTML.slice(0, 120)")
            tip = e.evaluate("window.__tipNow()")
            if title not in tip:
                misses.append(f"episode {i}: Tab onto the rail's title shows no tip with the full name ({tip!r})")
            _press_tab(e)
            if e.evaluate("window.__tipNow()") == tip:
                misses.append(f"episode {i}: the title's tip stays after the focus leaves it")
        errs = e.errors()
    assert not errs, errs
    assert not misses, "\n".join(misses[:40]) + f"\n({len(misses)} in all)"


# J-VIEW: the screens the anchor check runs at, as CSS px at each Windows scale, one so low that every box scrolls, and one so tall
# that List's end card is on screen from its last word
ANCHOR_SIZES = [(1366, 768, 1.0), (911, 512, 1.5), (683, 384, 2.0), (1280, 420, 1.0), (1920, 1200, 1.0)]


@needs_edge
@pytest.mark.parametrize("lang", ["ja", "zh"])
def test_a_pressed_fold_or_choice_stays_where_it_is_even_at_the_end_of_its_box(tmp_path, lang):
    # A fold closed near the end of its box left less to scroll, and the browser pulled everything (the pressed row with
    # it) down: 33-64 px. Its place is held now (`hold`), whatever is pressed; List opens at the word he is on, and the
    # word view at the word's top. journey_page_anchor.js says what it presses
    from journey_page_edge import Edge
    path = os.path.join(str(tmp_path), f"anchor-{lang}.html")
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        f.write(fx.assemble(fx.build(lang, 200, meaning_size=200), extra_js=_read(os.path.join(HERE, "journey_page_anchor.js"))))
    misses, ends = [], 0
    with Edge() as e:
        for width, height, scale in ANCHOR_SIZES:
            e.call("Emulation.setDeviceMetricsOverride", width=width, height=height, deviceScaleFactor=scale, mobile=False)
            assert e.open("file:///" + path.replace("\\", "/"), seconds=30), e.errors()
            got = e.evaluate("window.__anchor()")
            misses += [f"{width}x{height} @{int(scale * 100)} %: {m}" for m in got["miss"]]
            ends += got["ends"]
            assert not e.errors(), e.errors()
    assert not misses, "\n".join(misses)
    assert ends >= 8                                    # presses made at a box's very end (else nothing was tried there)


@needs_edge
def test_a_reload_in_list_opens_at_the_word_he_was_on(tmp_path):
    # The view kept the word and List, and the page opened at the list's top: the keys acted on a card 2,400 px down
    from journey_page_edge import Edge
    path = os.path.join(str(tmp_path), "reload.html")
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        f.write(fx.assemble(fx.build("ja", 40)))
    url = "file:///" + path.replace("\\", "/")
    with Edge() as e:
        assert e.open(url, seconds=30), e.errors()
        # The page writes its place a moment after the move: reloaded once it can be read there, never after a fixed time
        kept = e.evaluate("""(async () => { const J = window.__J; let E = 0; while (J.page.ep(E).watched || J.page.ep(E).new < 8) E++;
          J.go(E, 0); await J.loadEp(E); J.toggleList(); J.go(E, 6);
          const kept = () => JSON.parse(localStorage.getItem(Object.keys(localStorage).find((k) => k.startsWith("surasura_journey_view_"))) || "{}");
          for (const end = Date.now() + 30000; !(kept().list && kept().wi === 6) && Date.now() < end;) await new Promise((r) => setTimeout(r, 25));
          return kept(); })()""")
        assert kept.get("list") and kept.get("wi") == 6, kept
        assert e.open(url, seconds=30), e.errors()
        got = e.evaluate("""(async () => { await new Promise((r) => setTimeout(r, 200)); const J = window.__J, s = document.querySelector("#stage");
          const c = document.querySelector('.lc[data-k="6"]'); return { list: J.S.list, wi: J.S.wi, top: c ? c.getBoundingClientRect().top - s.getBoundingClientRect().top : null, h: s.clientHeight }; })()""")
        assert not e.errors(), e.errors()
    assert got["list"] and got["wi"] == 6 and got["top"] is not None and -1 <= got["top"] < got["h"] - 40, got


@needs_edge
@pytest.mark.parametrize("lang", ["ja", "zh"])
def test_a_sentence_and_an_ask_kept_while_surasura_is_closed_are_still_there_after_a_reload(tmp_path, lang):
    # ASK-MOVE-2: the page's queue is all that holds them until Surasura is open: lit again, waiting, on their own lines
    from journey_page_edge import Edge
    path = os.path.join(str(tmp_path), "kept.html")
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        f.write(fx.assemble(fx.build(lang, 40)))
    url = "file:///" + path.replace("\\", "/")
    find = """const J = window.__J, two = []; for (let i = 0; i < J.page.count() && two.length < 2; i++) { if (J.page.ep(i).watched) continue; await J.loadEp(i);
      (J.seq(i) || []).forEach((id, wi) => { const w = J.wordNow(id); if (two.length < 2 && !two.some((t) => t.w === w[0]) && !(w[6] & 8) && [0, 1].every((k) => w[9][k] && J.lineItem(J.srcOf(id, w[9][k][1])) != null)) two.push({ i, wi, w: w[0] }); }); }
      const wait = (ms) => new Promise((r) => setTimeout(r, ms));
      const look = async (t) => { await J.go(t.i, t.wi); await wait(60); return [...document.querySelectorAll("#stage .cm.ask")].map((c) => c.closest(".ln").dataset.li + " " + c.dataset.tip); };"""
    with Edge() as e:
        assert e.open(url, seconds=30), e.errors()
        before = e.evaluate("(async () => {" + find + """ await J.go(two[0].i, two[0].wi); await wait(60);
          document.querySelector('#stage .ln[data-li="1"] .tx').click(); await wait(60);
          await J.go(two[1].i, two[1].wi); await wait(60); await J.pickLine(1); await wait(60); return [await look(two[0]), await look(two[1])]; })()""")
        assert e.open(url, seconds=30), e.errors()
        after = e.evaluate("(async () => {" + find + """ return [await look(two[0]), await look(two[1])]; })()""")
        routes = e.evaluate("window.__J.QUEUE().map((q) => q.route)")
        assert not e.errors(), e.errors()
    assert after == before and routes == ["line/choose", "card/make"], (before, after, routes)
    assert after[0][0].startswith("1 ☆ Your sentence") and after[1][0].startswith("1 ☆ Card asked"), after


FINISH = """(async () => { const J = window.__J, H = J.page.head; let E = -1;
  for (let i = 0; i < J.page.count() && E < 0; i++) { const e = J.page.ep(i); if (!e.watched && e.new >= 3) E = i; }
  H.eps[E][6] = 95.6; H.eps[E][13] = %s; H.eps[E][12] = %s;
  J.go(E, 0); await J.loadEp(E); J.go(E, J.seq(E).length); J.rail().update("all");
  const g = document.querySelector("#stage .end .gline"), a = g && g.querySelector(".gb .a");
  return { rail: document.querySelector("#rail .rs-head .pc").textContent, line: g ? g.textContent.trim() : null, tip: g ? g.dataset.tip : "",
    bar: g ? g.querySelector(".gb .n").style.width : null, start: a ? a.style.width : null,
    railbar: (document.querySelector("#rail .rs-gb .gb .n") || { style: { width: null } }).style.width }; })()"""
GROWN = '[94.2, 61, "2026-10-02", %d, null, null, null, 57]'
FINISH_CASES = {
    # the score, [sentences %, one word away], the snapshot -> the rail's %, the finish line
    "sentences-words-kept": ("sentences", "[74.1, 31]", GROWN % 1, "74%", "74% of its sentences known · ✓ +4 words learned since Oct 2"),
    "sentences-from-its-add": ("sentences", "[74.1, 31]", GROWN % 0, "74%", "74% of its sentences known · ✓ +4 words learned since you added it"),
    "sentences-no-snapshot": ("sentences", "[74.1, 31]", "null", "74%", "74% of its sentences known"),
    "sentences-not-counted": ("sentences", "null", GROWN % 1, "", None),
    "words-from-a-day": ("words", "[74.1, 31]", GROWN % 1, "96%", "94% → 96% of its words known · ✓ +4 words learned since Oct 2"),
    "words-from-its-add": ("words", "[74.1, 31]", GROWN % 0, "96%", "94% → 96% of its words known · ✓ +4 words learned since you added it"),
    "words-none-learned": ("words", "[74.1, 31]", '[95.6, 57, "2026-10-02", 1, null, null, null, 61]', "96%", "96% → 96% of its words known"),
    "words-no-start": ("words", "[74.1, 31]", "null", "96%", "96% of its words known"),
}


@needs_edge
@pytest.mark.parametrize("lang", ["ja", "zh"])
def test_the_finish_card_and_the_rail_say_one_measure(tmp_path, lang):
    # The rail said 74 % (its sentences) and the finish card 94 -> 96 % (its words): two measures, neither named, and
    # "since snapshots began" is no learner's phrase. One screen, one measure, named; a start never recorded for it is
    # never borrowed from the other: today's figure stands alone (the store keeps the words' start only)
    from journey_page_edge import Edge
    misses = []
    with Edge() as e:
        for score in ("sentences", "words"):
            path = os.path.join(str(tmp_path), f"finish-{lang}-{score}.html")
            with open(path, "w", encoding="utf-8", newline="\n") as f:
                f.write(fx.assemble(fx.build(lang, 40, known_score=score)))
            for name, (of, ks, grown, rail, line) in FINISH_CASES.items():
                if of != score:
                    continue
                assert e.open("file:///" + path.replace("\\", "/"), seconds=30), e.errors()
                got = e.evaluate(FINISH % (ks, grown))
                if (got["rail"], got["line"]) != (rail, line):
                    misses.append((name, got))
                if line and got["bar"] != ("74.1%" if score == "sentences" else "95.6%"):
                    misses.append((name, "bar", got))
                if line and (got["start"] is not None) != ("→" in line):       # a start drawn only where one was kept
                    misses.append((name, "start", got))
                if score == "sentences" and got["railbar"] != (got["bar"] if line else None):
                    misses.append((name, "the rail's bar", got))
                if name == "sentences-words-kept" and "94% → 96% of its words known" not in got["tip"]:
                    misses.append((name, "the words' figures, named, in the hover", got))
            assert not e.errors(), e.errors()
    assert not misses, misses


@needs_edge
@pytest.mark.parametrize("lang", ["ja", "zh"])
def test_n_new_is_what_is_left_in_every_place_that_says_it(tmp_path, lang):
    # Three words marked Known or Ignored, and the rail and the picker still said 14 new beside the end card's 11 still
    # to learn: one fact, one count (`tally`) in every place, live with a mark, its Undo and the marks read back, never
    # back up when a chunk is let go or a filter is on. journey_page_left.js counts it again from the words given here
    from journey_page_edge import Edge
    parts = fx.build(lang, 200)
    every = [w[0] for c in parts["chunks"] for w in c["w"]]
    words = [every[e[8]:e[8] + e[7]] for e in parts["head"]["eps"]]
    path = os.path.join(str(tmp_path), f"left-{lang}.html")
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        f.write(fx.assemble(parts, extra_js=_read(os.path.join(HERE, "journey_page_left.js"))))
    with Edge() as e:
        assert e.open("file:///" + path.replace("\\", "/"), seconds=30), e.errors()
        got = e.evaluate(f"window.__left({json.dumps(words, ensure_ascii=False)})")
        assert not e.errors(), e.errors()
    assert not got["miss"], "\n".join(got["miss"])
    assert got["n"] >= 30                               # figures read (else nothing was looked at)


PITCH_EPS = 6         # the fixture's first episodes: every word with a pitch on them (yōon, っ, long readings)
PITCH_SIZES = [(1366, 768, 1.0), (1280, 720, 1.5), (390, 844, 3.0)]
PITCH_HIDDEN_THEN_F = """(() => { const J = window.__J; J.setSetting('pitch', 'hidden');
  const k = document.querySelector('[data-r="reading"] .mo'), r = document.createRange();
  let top = null; if (k) { r.selectNodeContents(k); top = r.getBoundingClientRect().top; }
  const hidden = !document.querySelector('[data-r="reading"] svg.pitch');
  J.doAction('pitch'); const m = window.__pitch(); J.setSetting('pitch', 'shown'); return [top, hidden, m]; })()"""


@needs_edge
def test_the_pitch_graph_sits_on_its_kana_with_room_under_the_word_at_every_size(tmp_path):
    # (a tester on 3.0.20) the pitch graph ran into the big word above it and drifted off its kana: it stepped a fixed
    # 19 px a mora while the reading's font set each kana at 12-17 px (a ゃゅょ pair at ~25), so by いっしょうけんめい's
    # last mora a point stood 24 px right of its kana, and the graph's top sat 4 px inside the word's box. Measured in
    # headless Edge (journey_page_pitch.js), as positions: every point stands over its own kana (the text's box in its slot), the graph clears
    # the word and sits on its reading, and the reading stays where it is when F shows a hidden graph (no jump) — at
    # three screens, each word size, pitch shown and hidden-then-F
    from journey_page_edge import Edge
    path = os.path.join(str(tmp_path), "pitch-ja.html")
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        f.write(fx.assemble(fx.build("ja", 40), extra_js=_read(os.path.join(HERE, "journey_page_pitch.js"))))
    misses, seen, yoon = [], 0, 0
    with Edge() as e:
        assert e.open("file:///" + path.replace("\\", "/"), seconds=60), e.errors()
        for width, height, scale in PITCH_SIZES:
            e.call("Emulation.setDeviceMetricsOverride", width=width, height=height, deviceScaleFactor=scale, mobile=False)
            for size in ("s", "m", "l"):
                for ep in range(PITCH_EPS):
                    e.evaluate(f"(async () => {{ const J = window.__J; J.setSetting('word_size', '{size}'); "
                               f"J.setSetting('pitch', 'shown'); J.go({ep}, 0); await J.loadEp({ep}); return 1; }})()")
                    for wi in range(e.evaluate(f"(window.__J.seq({ep}) || []).length")):
                        has, m = e.evaluate(f"(() => {{ const J = window.__J; J.go({ep}, {wi}); J.drawWord(); "
                                            f"const w = J.wordNow(J.curWordId()); "
                                            f"return [w[8] != null && !!(w[3] || w[2]), window.__pitch()]; }})()")
                        if not m:
                            if has:                                   # a pitch and a reading: its graph
                                misses.append(f"{width}x{height} @{int(scale * 100)} %, size {size}, episode {ep} "
                                              f"word {wi}: no graph")
                            continue
                        where = f"{width}x{height} @{int(scale * 100)} %, size {size}, {m['text']}"
                        seen += 1
                        yoon += any(len(mo["ch"]) > 1 for mo in m["morae"])
                        assert len(m["pts"]) == len(m["morae"]), where
                        for (x, _y), mo in zip(m["pts"], m["morae"]):
                            ink = (mo["inkL"] + mo["inkR"]) / 2
                            if not mo["inkL"] <= x <= mo["inkR"] or abs(x - ink) > 3:
                                misses.append(f"{where}: the point over {mo['ch']} at {x:.1f}, "
                                              f"its kana {mo['inkL']:.1f}-{mo['inkR']:.1f}")
                        room = m["svg"]["top"] - m["word"]["bottom"]
                        if room < 4:
                            misses.append(f"{where}: the graph's top {room:.1f} px under the word")
                        sit = m["morae"][0]["top"] - m["svg"]["bottom"]
                        if not -2 <= sit <= 6:
                            misses.append(f"{where}: the graph {sit:.1f} px over its reading")
                        top, hidden, again = e.evaluate(PITCH_HIDDEN_THEN_F)
                        if not hidden or top is None or abs(top - m["morae"][0]["top"]) > 0.5 or not again or again["pts"] != m["pts"]:
                            misses.append(f"{where}: hidden then F moves the reading or its graph "
                                          f"({top} vs {m['morae'][0]['top']})")
        errs = e.errors()
    assert not errs, errs
    assert seen >= 30 and yoon, (seen, yoon)              # the fixture's pitch words reached the page, ゃゅょ ones too
    assert not misses, "\n".join(misses[:40]) + f"\n({len(misses)} in all)"


CHIP_SIZES = [(1366, 768, 1.0), (1024, 640, 1.5), (683, 384, 2.0)]   # wide, between the breakpoints, narrow (1366 at 200 %)
CHIP_MEASURE = """(() => {
  const out = [];
  for (const chip of document.querySelectorAll('#stage .prechip')) {
    const c = chip.getBoundingClientRect(), card = chip.closest('.end').getBoundingClientRect();
    const svg = chip.querySelector('svg').getBoundingClientRect();
    const t = [...chip.childNodes].find((n) => n.nodeType === 3), r = document.createRange();
    r.selectNodeContents(t);
    const lines = new Set([...r.getClientRects()].map((x) => Math.round(x.top))).size, tb = r.getBoundingClientRect();
    out.push({ text: t.textContent, cls: chip.className, lines, chip: [c.left, c.top, c.right, c.bottom],
               card: [card.left, card.right], svg: [svg.left, svg.top, svg.right, svg.bottom],
               txt: [tb.left, tb.top, tb.right, tb.bottom], over: chip.scrollWidth - chip.clientWidth });
  }
  return out; })()"""


@needs_edge
def test_the_end_cards_pre_studied_chip_fits_its_words_on_one_line_at_every_width_and_state(tmp_path):
    # (a tester on 3.0.21) the end card's chip read "Pre- / studied · / un-mark" on three lines, spilling out of its
    # pill: its stone's SVG had no size inside the chip (only `.st svg` is 20 px), so it grew and the words were
    # squeezed into what was left. Measured in headless Edge, as positions: the chip's words on one line, inside the
    # pill, right of a 20 px stone; nothing overflows the pill and the pill stays inside its card — at three widths,
    # the word view's end card and the list's, every stone (rock, mined, nothing new, cut) × on / off × the ⧗ and the
    # spinner of a waiting press
    from journey_page_edge import Edge
    path = os.path.join(str(tmp_path), "chip-ja.html")
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        f.write(fx.assemble(fx.build("ja", 40)))
    misses, seen, texts = [], 0, set()
    with Edge() as e:
        assert e.open("file:///" + path.replace("\\", "/"), seconds=60), e.errors()
        # one episode of each stone the fixture has: rock (no cards), raw (mined), nothing (nothing new), cut (finished)
        eps = e.evaluate("""(() => { const J = window.__J, EPS = J.page.head.eps, got = {};
          for (let i = 0; i < EPS.length; i++) if (EPS[i][0] != null && !(EPS[i][9] in got)) got[EPS[i][9]] = i;
          return got; })()""")
        assert {"rock", "raw", "nothing", "cut"} <= set(eps), eps
        for width, height, scale in CHIP_SIZES:
            e.call("Emulation.setDeviceMetricsOverride", width=width, height=height, deviceScaleFactor=scale, mobile=False)
            for stone, ep in sorted(eps.items()):
                for on in ((True,) if stone == "cut" else (True, False)):   # a finished one shows its chip only on
                    for wait in ("", "wait", "queued"):
                        for view in ("word", "list"):
                            m = e.evaluate(f"""(async () => {{ const J = window.__J; await J.loadEp({ep});
                              if (J.S.list !== ({'true' if view == 'list' else 'false'})) J.toggleList();
                              J.go({ep}, (J.seq({ep}) || []).length); J.drawWord();
                              J.PRE.set({ep}, {{ on: {'true' if on else 'false'}, by: '{'end' if on else 'off'}',
                                               wait: '{wait}' || undefined }});
                              J.drawWord(); return {CHIP_MEASURE}; }})()""")
                            where = f"{width}x{height} @{int(scale * 100)} %, {stone}, {'on' if on else 'off'}, " \
                                    f"wait '{wait}', {view} view"
                            if not m:
                                misses.append(f"{where}: no chip")
                                continue
                            for ch in m:
                                seen += 1
                                texts.add(ch["text"])
                                cls = set(ch["cls"].split())   # the state set reached the chip drawn
                                if ("on" in cls) != on or (wait and wait not in cls) or (not wait and cls & {"wait", "queued"}):
                                    misses.append(f"{where}: the chip drawn as '{ch['cls']}'")
                                (cl, ct, cr, cb), (sl, st, sr, sb), (tl, tt, tr, tb) = ch["chip"], ch["svg"], ch["txt"]
                                if ch["lines"] != 1:
                                    misses.append(f"{where}: '{ch['text']}' on {ch['lines']} lines")
                                if not (cl < sl and sr <= tl and tr < cr and ct <= tt and tb <= cb and ct <= st and sb <= cb):
                                    misses.append(f"{where}: '{ch['text']}' outside its pill: chip {ch['chip']}, "
                                                  f"stone {ch['svg']}, words {ch['txt']}")
                                if not 14 <= sr - sl <= 24:
                                    misses.append(f"{where}: the stone {sr - sl:.1f} px wide")
                                if ch["over"] > 0:
                                    misses.append(f"{where}: the pill's contents overflow it by {ch['over']} px")
                                if not (ch["card"][0] <= cl and cr <= ch["card"][1]):
                                    misses.append(f"{where}: the pill {ch['chip']} outside its card {ch['card']}")
        errs = e.errors()
    assert not errs, errs
    assert texts == {"✧ Pre-studied", "Not pre-studied · mark it"}, texts   # FIX-PRESTUDY: un-marking is ⋯'s alone
    assert seen >= 3 * (3 * 2 + 1) * 3 * 2, seen
    assert not misses, "\n".join(misses[:40]) + f"\n({len(misses)} in all)"


def test_a_hand_edited_first_meeting_switch_reaches_the_page_as_shown():
    # settings.json edited by hand ("false", 0): J-SET's reader takes it as no switch, the default (Shown); the page
    # reads the head's value only when it is a switch (the Edge case below with a "false" head)
    from app import journey_render as jr
    assert jr.page_settings({"journey_first_meeting": "false"})["first_meeting"] is True
    assert jr.page_settings({"journey_first_meeting": 0})["first_meeting"] is True
    assert jr.page_settings({"journey_first_meeting": False})["first_meeting"] is False
    assert jr.page_settings({})["first_meeting"] is True


# (lang, sentences per word, the head's first_meeting, the kinds of word each case must reach). Every sixth fixture
# word's first line is from another episode (Only i+1's case), so the first meeting is second or not shown at all.
MEET_CASES = [
    ("ja", 3, None, {"first", "later", "none", "card", "cardx"}),
    ("zh", 3, None, {"first", "later", "none", "card", "cardx"}),
    ("ja", 1, "false", {"only", "none"}),             # one line a word, and a hand-edited head value
    ("zh", 1, "false", {"only", "none"}),
]


@needs_edge
@pytest.mark.parametrize("lang,sentences,head,kinds", MEET_CASES, ids=[f"{c[0]}-{c[1]}" for c in MEET_CASES])
def test_the_first_meeting_line_shows_unmarked_and_its_switch_redraws_only_those_lines(tmp_path, lang, sentences, head, kinds):
    # Sonic's ruling: the first-meeting sentence is its own line, shown by default, hideable — with no mark of its own
    # (12-11: "Why have the pin at all?"). The page finds the line already shown whose source is the word's own episode
    # and adds, drops or moves no other: the checks work out each word's expected lines from its own data, count what
    # each press of the switch redrew, and see ☆ (the card to be made) on a card-less word's first line shown
    import journey_page_run as runner
    parts = fx.build(lang, 200, sentences=sentences, first_meeting=head)
    path = runner.page_file(str(tmp_path), lang, 200, parts=parts)
    res, errs = runner.run(path, "only=meet")
    assert res and not errs, errs
    fails = [(name, detail) for name, good, detail in res["out"] if not good]
    assert not fails, fails
    reached = next(name for name, _g, _d in res["out"] if name.startswith("the kinds of word checked"))
    assert kinds <= set(reached.split(": ", 1)[1].split()), reached


# DEF-SIZE (Sonic 2026-12-19: the meanings were too small to read): (lang, the head's meaning_size as a render or a
# hand-edited file left it). A value the page doesn't offer reads 100 %; the group then walks the steps from there.
MSIZE_CASES = [("ja", None), ("zh", None), ("ja", 130), ("zh", 175), ("ja", "huge"), ("zh", 120)]


@needs_edge
@pytest.mark.parametrize("lang,head", MSIZE_CASES, ids=[f"{c[0]}-{c[1]}" for c in MSIZE_CASES])
def test_the_meanings_alone_grow_and_shrink_at_once_from_a_minus_a_plus_ctrl_keys_and_the_gear(tmp_path, lang, head):
    # The self-checks' `msize` group: A− / A+ on the Meaning card a step each (90 % … 200 %, greyed at the ends, one
    # settings/set write a press, nothing past an end), Ctrl + / − / 0 only on the card (elsewhere the browser's zoom),
    # English, Yours, the pane's lines and the kanji hover scaled, the word and its sentences never, the ⚙'s row too
    import journey_page_run as runner
    parts = fx.build(lang, 200, meaning_size=head)
    path = runner.page_file(str(tmp_path), lang, 200, parts=parts)
    res, errs = runner.run(path, "only=msize")
    assert res and not errs, errs
    fails = [(name, detail) for name, good, detail in res["out"] if not good]
    assert not fails, fails
    assert res["total"] >= 24                           # the group ran to its end


@needs_edge
@pytest.mark.parametrize("lang", ["ja", "zh"])
def test_the_old_pages_ignores_are_carried_once_and_only_those_surasura_lacks(tmp_path, lang):
    # J-FIX: a learner's ignores kept only by the old journey page must not vanish at the update. The self-checks'
    # `carry` group: only the old words Surasura has neither Known nor Ignored, through ⊘'s route, in batches of the
    # route's most, once; nothing while Surasura is closed; an empty or malformed key sends nothing; 5,000 old words
    # in a few calls with no long task; one line with Undo; the old key never touched
    import journey_page_run as runner
    path = runner.page_file(str(tmp_path), lang, 2000)
    res, errs = runner.run(path, "only=carry")
    assert res and not errs, errs
    fails = [(name, detail) for name, good, detail in res["out"] if not good]
    assert not fails, fails
    assert res["total"] >= 15                           # the group ran to its end


@needs_edge
@pytest.mark.parametrize("lang", ["ja", "zh"])
def test_a_mark_answered_busy_is_sent_again_by_itself_on_a_slowing_timer(tmp_path, lang):
    # RR-5ZAX2G (a 3.0.27 Send report): an end card's pre-studied mark met a busy library (the window's upkeep, a
    # Generate) and waited ⧗ in the page's queue, sent again only at the next focus or press — so the window never
    # showed the episode pre-studied and Connect, mining only pre-studied episodes, never mined it. The self-checks'
    # `busy` group: a retry set at once, slower while still busy, the mark sent when the library is free, none left
    import journey_page_run as runner
    path = runner.page_file(str(tmp_path), lang, 2000)
    res, errs = runner.run(path, "only=busy")
    assert res and not errs, errs
    fails = [(name, detail) for name, good, detail in res["out"] if not good]
    assert not fails, fails
    assert res["total"] >= 8                            # the group ran to its end


@needs_edge
@pytest.mark.parametrize("lang", ["ja", "zh"])
def test_an_empty_library_opens_on_its_empty_state(tmp_path, lang):
    # no episodes at all: the page says what to do, the rail says so too, and nothing throws
    from journey_page_edge import Edge
    path = os.path.join(str(tmp_path), f"empty-{lang}.html")
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        f.write(fx.assemble(fx.build(lang, 0)))
    with Edge() as e:
        opened = e.open("file:///" + path.replace("\\", "/"), until="window.__J", seconds=30)
        first = e.open_wait("window.__J.TIMES.firstWord", 10) if opened else False
        # the start runs on after the first word: hello answers (here: no door) and redraws the marks, so wait for it
        heard = e.open_wait("window.__J.D.heard", 10) if first else False
        assert opened and first and heard, (opened, first, heard, e.errors())
        # the first-meeting switch with no word to mark: its row is there, the press redraws nothing that throws
        e.evaluate("window.__J.openSettings(), window.__J.setSetting('first_meeting', false), window.__J.closeLayer()")
        switched = e.evaluate("window.__J.SET.first_meeting")
        stage = e.evaluate("document.getElementById('stage').textContent")
        rail = e.evaluate("document.getElementById('rail').textContent")
        errs = e.errors()
    assert not errs, errs
    assert switched is False
    assert "Generate" in stage and "Generate" in rail, (stage, rail)


@needs_edge
@pytest.mark.parametrize("lang,score", [("ja", "sentences"), ("zh", "words")])
def test_the_score_setting_picks_the_bands_and_the_growth_line_keeps_the_words(tmp_path, lang, score):
    # COMPREHENSION-1: the head's known_score colours an episode's % by Known sentences' bands (80 / 60); the growth
    # line still shows the words' %, so it keeps the words' bands (97 / 93) in either mode
    import journey_page_run as runner
    path = runner.page_file(str(tmp_path), lang, 40, parts=fx.build(lang, 40, known_score=score))
    res, errs = runner.run(path, "only=score")
    assert res and not errs, errs
    fails = [(name, detail) for name, good, detail in res["out"] if not good]
    assert not fails and len(res["out"]) >= 3, (fails, res["out"])



# ---- ▶ Study this now (UKAI-SCORE §8): one title's page, the head's `scope` (SHAPE 1.3) ----

STUDY_SRT = os.path.join(HERE, "Test Resources", "ja", "placed_episode.srt")
STUDY_WORDS = [("文化祭", "ブンカサイ"), ("看板", "カンバン"), ("授業", "ジュギョウ"), ("大砲", "タイホウ")]
STUDY_VIDEO = "dQw4w9WgXcQ"
# every route the page may meet, so a hidden control is hidden by the page's own rule, not by a route missing
STUDY_ROUTES = ["words/mark", "words/undo", "episode/prestudied", "episode/undo", "line/flag", "settings/set",
                "swap/queue", "card/make", "clip/cut", "word/audio", "episode/seen", "study/cards"]
# a door that answers every press and keeps what it was sent (the page calls it in place of fetch)
FAKE_DOOR = """window.__calls = []; window.__J_FAKE_DOOR = async (route, body) => { window.__calls.push([route, body]);
  if (route === 'hello') return { ok: true, v: 1, routes: %s, library: null };
  if (route === 'state') return { ok: true, at: Date.now() };
  if (route === 'study/cards') return window.__J_REFUSE ? { ok: false, kind: 'busy', error: window.__J_REFUSE }
    : { ok: true, item: 41, placed: body.place !== false, tier: body.place === false ? 'arrivals' : 'now', at: Date.now() / 1000 };
  if (route === 'words/mark') return { ok: true, at: Date.now(), marks: {} };
  return { ok: true, at: Date.now() }; }"""


class _NoPitch:
    def of(self, word, reading="", pinyin=""):
        return None


def study_page(folder, site="youtube", in_library=False, scope=True, exact=True, pitch=None):
    """▶'s page as the arrivals worker makes it (`Worker.study`): `study_rows` over the real subtitle's own cues (the
    lines and their times), `journey_render.build`, the head's `scope` — written as `modules.ukai.study.write` writes
    it, into the journey's own template. `scope=False`: the same page with no scope (a 1.2 page)."""
    from app import arrivals_worker, cues, journey_render
    from app import static_html_generator as gen
    lines = cues.read(STUDY_SRT, "ja", clues=False)
    title = "文化祭の準備" if site != "youtube" else "【日常vlog】文化祭の準備、手伝ってくれない？"
    est = {"words": STUDY_WORDS, "uses": [3, 2, 1, 1]}
    rows = arrivals_worker.study_rows(est, {"spc": {}}, type("View", (), {"index": {}})(), None, lines, title)
    out = journey_render.build("ja", rows, [{"File": title, "Path": title}],
                               [{"Word": w, "Reading": r} for w, r in STUDY_WORDS], settings={},
                               pitch=pitch or _NoPitch())
    times = {f'{r["Word"]}\t{r["Reading"]}': r.pop("_times") for r in rows}
    if scope:
        out.head["scope"] = {"kind": "study", "site": site, "site_name": {"youtube": "YouTube", "netflix": "Netflix"}[site],
                             "video": STUDY_VIDEO if site == "youtube" else "81234567", "title": title,
                             "url": f"https://www.youtube.com/watch?v={STUDY_VIDEO}" if site == "youtube" else None,
                             "in_library": in_library, "item": 41 if in_library else None, "words": len(rows),
                             "new": len(rows), "pct": 91.4, "known": 320, "counted": 350, "ks": None, "exact": exact,
                             "times": times}
        out.head["minor"] = journey_render.SHAPE_SCOPE
    template = gen.journey_template()
    at = template.index(journey_render.MARKER)
    path = os.path.join(folder, f"study-{site}-{'in' if in_library else 'out'}{'' if scope else '-plain'}.html")
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        f.write(template[:at] + "".join(journey_render.elements(out)) + template[at + len(journey_render.MARKER):])
    return path, times


# what the page shows of the library-only controls, the banner and the first word's lines
STUDY_READ = """(() => { const q = (s) => document.querySelectorAll(s).length, b = document.getElementById('scope');
  return { banner: b ? b.innerText : null, cards: (document.querySelector('[data-scope]') || {}).textContent || null,
    stones: q('.st, [data-stone], [data-pre]'), prechip: q('[data-prechip]'), swap: q('[data-act="pick"]'),
    flags: q('[data-flag]'), known: q('[data-act="known"]'), ignore: q('[data-act="ignore"]'),
    lat: [...document.querySelectorAll('#stage .lat')].map((e) => e.textContent),
    links: [...document.querySelectorAll('#stage .lat a')].map((a) => [a.getAttribute('href'), a.target, a.rel]),
    word: window.__J.wordNow(window.__J.curWordId())[0], canPre: window.__J.page.canPre(0) }; })()"""


def _study_open(e, path):
    assert e.open("file:///" + path.replace("\\", "/"), seconds=30), e.errors()
    before = e.evaluate(STUDY_READ)                         # no door yet: 🃏 waits for hello to list its route
    e.evaluate(FAKE_DOOR % json.dumps(STUDY_ROUTES))
    e.evaluate("window.__J.hello()")
    return before, e.evaluate(STUDY_READ)


@needs_edge
def test_a_study_page_for_a_title_outside_the_library_shows_its_banner_and_hides_the_library_controls(tmp_path):
    # §8.1: the banner says what the page is (the title, its site, not in your library, the estimate's numbers); the
    # stone, pre-studied, ⇄ and ⚑ belong to a library episode and are hidden even with every route built; ✓ Known and
    # Ignore work (their press reaches the door's words/mark); each line says its time in this video and links to it
    from journey_page_edge import Edge
    path, times = study_page(str(tmp_path))
    with Edge(1920, 1080) as e:
        before, seen = _study_open(e, path)
        e.evaluate("window.__J.markWord('known')")
        marked = e.open_wait("window.__calls.some((c) => c[0] === 'words/mark')", 10)
        errs = e.errors()
    assert not errs, errs
    assert before["cards"] is None                         # hello not heard: no + Add yet
    assert "Study now · 【日常vlog】文化祭の準備、手伝ってくれない？" in seen["banner"], seen
    assert "YouTube · not in your library · 4 new · 91% known" in seen["banner"], seen
    assert seen["cards"] == "+ Add to my library", seen     # (UKAI-WATCH-FIRST A: 🃏 Make its cards retired, call 2)
    assert (seen["stones"], seen["prechip"], seen["swap"], seen["flags"], seen["canPre"]) == (0, 0, 0, 0, False), seen
    assert seen["known"] == 1 and seen["ignore"] == 1, seen
    assert marked, "✓ Known never reached the door"
    # the first word's lines, each with its own time from this video (the srt's cue starts) and its link at that second
    word = seen["word"]
    key = next(k for k in times if k.startswith(word + "\t"))
    assert len(seen["lat"]) == len(times[key]) >= 2, (seen, times)
    for shown, link, at in zip(seen["lat"], seen["links"], times[key]):
        assert shown.startswith(f"From this video, {int(at) // 60:02d}:{int(at) % 60:02d}"), (shown, at)
        assert link == [f"https://youtu.be/{STUDY_VIDEO}?t={int(at)}", "_blank", "noopener noreferrer"], link


# the page's state and a line's id as ⇄ / Add now would send it (`lineItem` / `lineId` over the page's one episode)
LINE_IDS = """(() => { const J = window.__J;
  return JSON.stringify([J.OUTSIDE, J.SWAP_SHOWN, J.lineItem([0, 0, 0]), J.lineId(['x', 0, 12.5], [0, 0, 0])]); })()"""


@needs_edge
def test_add_to_my_library_turns_the_study_page_in_library_in_place(tmp_path):
    # UKAI-WATCH-FIRST A: + Add reacts at once (⏳ Adding…, disabled), sends study/cards with place false (land only),
    # and on the answer — no reload — the page is in-library: its banner says where it went, ⇄ / Add now and ⚑ appear,
    # its lines are keyed by the item (`<item>:<ms>`, so an Add now reaches that item's file), the stone and
    # pre-studied stay hidden (never read for this title); *Put it first in NOW* is the second press (place unset)
    from journey_page_edge import Edge
    path, _times = study_page(str(tmp_path))
    with Edge(1920, 1080) as e:
        _before, _seen = _study_open(e, path)
        e.evaluate("window.__J_SLOW = new Promise((r) => { window.__J_GO = r; }); const f = window.__J_FAKE_DOOR;"
                   "window.__J_FAKE_DOOR = async (route, body) => { if (route === 'study/cards') await window.__J_SLOW;"
                   " return f(route, body); }")
        e.evaluate("document.querySelector('[data-scope]').click()")
        pending = e.evaluate("(() => { const b = document.querySelector('[data-scope]');"
                             " return [b.textContent, b.disabled]; })()")
        e.evaluate("window.__J_GO()")
        added = e.open_wait("document.querySelector('#scope .done')", 10)
        after = e.evaluate(STUDY_READ)
        ids = json.loads(e.evaluate(LINE_IDS))
        e.evaluate("document.querySelector('[data-scope=\"cards\"]').click()")
        first = e.open_wait("[...document.querySelectorAll('#scope .done')].some((d) => d.textContent.includes('First'))", 10)
        banner = e.evaluate("document.getElementById('scope').innerText")
        sent = e.evaluate("JSON.stringify(window.__calls.filter((c) => c[0] === 'study/cards'))")
        errs = e.errors()
    assert not errs, errs
    assert pending == ["⏳ Adding…", True], pending
    assert added and "✓ In your library · 🆕 New arrivals" in after["banner"], after
    assert after["cards"] == "Put it first in NOW", after
    assert after["swap"] == 1 and after["flags"] >= 1, after
    assert (after["stones"], after["prechip"], after["canPre"]) == (0, 0, False), after
    assert ids == [False, True, 41, "41:12500"], ids        # the page's one episode is the item now: `<item>:<ms>`
    assert first and "✓ First in NOW · cards coming" in banner, banner
    assert json.loads(sent) == [["study/cards", {"site": "youtube", "video": STUDY_VIDEO, "place": False}],
                                ["study/cards", {"site": "youtube", "video": STUDY_VIDEO}]], sent


@needs_edge
def test_a_refused_add_gives_the_button_back_with_the_routes_words(tmp_path):
    # UKAI-WATCH-FIRST A: refused (no tick, the hold, no library…) — the page stays outside, the button comes back
    from journey_page_edge import Edge
    path, _times = study_page(str(tmp_path))
    with Edge(1920, 1080) as e:
        _before, _seen = _study_open(e, path)
        e.evaluate("window.__J_REFUSE = 'YouTube says wait'")
        e.evaluate("document.querySelector('[data-scope]').click()")
        back = e.open_wait("(document.querySelector('[data-scope]') || {}).textContent === '+ Add to my library'"
                           " && !document.querySelector('[data-scope]').disabled", 10)
        after = e.evaluate(STUDY_READ)
        toast = e.evaluate("document.body.innerText.includes('YouTube says wait')")
        errs = e.errors()
    assert not errs, errs
    assert back and toast, after
    assert (after["swap"], after["flags"]) == (0, 0), after


@needs_edge
def test_a_study_page_for_a_title_in_the_library_keeps_the_stone_swap_and_flag(tmp_path):
    # §8.6: a title already in the library is the same page "as if first", its library controls kept; 🃏 reads
    # *Put it first in NOW*; a stale plan's numbers carry ~
    from journey_page_edge import Edge
    path, _times = study_page(str(tmp_path), in_library=True, exact=False)
    with Edge(1920, 1080) as e:
        _before, seen = _study_open(e, path)
        errs = e.errors()
    assert not errs, errs
    assert "YouTube · In your journey · ~4 new · ~91% known" in seen["banner"], seen
    assert seen["cards"] == "Put it first in NOW", seen
    assert seen["stones"] >= 1 and seen["swap"] == 1 and seen["flags"] >= 1, seen


@needs_edge
def test_a_netflix_study_page_shows_the_time_without_a_link(tmp_path):
    # §8.1: Netflix / Disney+ have no link to a second, only the time
    from journey_page_edge import Edge
    path, _times = study_page(str(tmp_path), site="netflix")
    with Edge(1920, 1080) as e:
        _before, seen = _study_open(e, path)
        errs = e.errors()
    assert not errs, errs
    assert "Netflix · not in your library" in seen["banner"], seen
    assert seen["lat"] and all(t.startswith("From this video, ") for t in seen["lat"]) and seen["links"] == [], seen


@needs_edge
def test_the_same_page_without_a_scope_draws_as_before(tmp_path):
    # a head without `scope` (every journey page): no banner, no times, the stone, ⇄ and ⚑ as ever
    from journey_page_edge import Edge
    path, _times = study_page(str(tmp_path), scope=False)
    with Edge(1920, 1080) as e:
        _before, seen = _study_open(e, path)
        errs = e.errors()
    assert not errs, errs
    assert seen["banner"] is None and seen["cards"] is None and seen["lat"] == [], seen
    assert seen["stones"] >= 1 and seen["swap"] == 1 and seen["flags"] >= 1, seen
