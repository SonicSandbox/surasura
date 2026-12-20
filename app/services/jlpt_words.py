"""The Stats page's JLPT words (STATS-BUILD, Sonic's picks of 2026-12-19: 1B, 3A + 3B; TheForge
tracks/window/work/stats-r2/README.md): what the panel beside the grid shows for the word the pointer rests on, read
for that one word on a worker — its meaning (the journey's, `journey_render.Meanings`: the shipped JMdict) and a few of
the learner's own lines (the one sentence picker, `connect/sentences.choose`: its first line is the line a card would
take) —, ⛏'s ask for a card (the journey's *Add now*: `swap.make_card`, Connect woken), and the grid's first groups
(3B: the first two shows the study order meets the coming-up words in). Qt-free; it decides nothing another piece
owns: the picker picks, Swap and Connect make the card, `word_marks` writes ✓ (the shell's `mark_words`)."""
import os
from collections import namedtuple

LINES = 3                   # the learner's lines the panel shows at most (the picker's best first)
MEANINGS = 3                # glosses of the first sense, joined by " · "
GROUPS = 2                  # 3B: the first shows by name; the rest after them (Sonic: "the first two places")

# One of the learner's lines: its text, the word's span in it (start, end; None: not found), the file's shown name
Line = namedtuple("Line", "text span source")
# What the panel shows under the word: its meaning ("" = none) and its lines ([] = none)
Look = namedtuple("Look", "meaning lines")


def mark_span(text, pattern, least=2):
    """(start, end) of `pattern` in `text`, found at render (the tables keep the line, not its token places): each
    piece of `pattern` between 〜 (its first reading: 〜ことにする, the part before a ／ or a bracket) found in order
    by its longest leading part of `least` characters or more (grammar: two — ことにした holds ことにし; a word: one,
    買う in 買った: 買っ); None when a piece isn't found. A word is a pattern of one piece. Pure."""
    plain = pattern.split("／")[0].split("/")[0].split("（")[0].split("(")[0]
    pieces = [piece.strip(" ・") for piece in plain.split("〜") if piece.strip(" ・")]
    at, start, end = 0, None, None
    for piece in pieces:
        found = None
        for size in range(len(piece), min(least, len(piece)) - 1, -1):
            i = text.find(piece[:size], at)
            if i >= 0:
                found = (i, i + size)
                rest, after = piece[size:], text[i + size:i + size + 1]
                # a verb said in another form: its stem's kana is the mark's too — する / くる's (ことにし|た), a
                # godan ending's (てしまっ|た); never after a lone る (an ichidan stem ends before it: てみ|た)
                if after and "\u3041" <= after <= "\u3096" and (len(rest) == 2 and rest in ("する", "くる")
                                                                 or len(rest) == 1 and rest in "うくぐすつぬぶむ"):
                    found = (i, i + size + 1)
                break
        if found is None:
            return None
        start = found[0] if start is None else start
        at = end = found[1]
    return (start, end) if start is not None else None


def source_name(path):
    """A file as the journey names it (`static_html_generator.shown_name`: *Show · Ep 3*), from its name alone."""
    from app.static_html_generator import shown_name
    return shown_name(os.path.basename(path or "")) if path else ""


def meaning(lemma, reading, spelling="", language="ja"):
    """The word's meaning as the journey shows it (the shipped table looked up as the journey's page does: its lemma,
    reading and spelling; its first sense: up to MEANINGS glosses joined by " · "), "" when the table has none.
    ≈ 20–25 ms a word warm (one block decoded; ~120 ms the first, its import): a worker's."""
    from app.journey_render import Meanings
    table = Meanings(language)
    table.prepare([(lemma, reading, spelling)])
    senses = table.of(lemma, reading, spelling) or []
    glosses = senses[0][1] if senses else []
    # DEF-SIZE hook: the panel's meaning font × journey_settings.meaning_scale(settings) once DEF-SIZE lands
    return " · ".join(g for g in glosses[:MEANINGS] if g)


def word_span(text, lemma, spelling=""):
    """The word's span in one of its lines: its spelling's, else its lemma's (いい is 良い's spelling), each by its
    longest leading part (`mark_span`, one character at least: 買う in 買った). None: not found."""
    for form in dict.fromkeys(f for f in (spelling, lemma) if f):
        span = mark_span(text, form, least=1)
        if span is not None:
            return span
    return None


def lines(language, key, spelling="", top=LINES):
    """[`Line`] — the learner's lines that hold the word `key` (lemma, reading), the one picker's choice, best first
    (`sentences.choose`; [] when it finds none). A worker's: it reads the token store and the sentence table
    (≈ 10 ms a word warm; under a second the first, its imports)."""
    from app.connect import sentences
    got = sentences.choose(language, [tuple(key)], top=top).get(tuple(key)) or []
    out = []
    for choice in got[:top]:
        text = (choice.text or "").strip()
        if text:
            out.append(Line(text, word_span(text, key[0], spelling), source_name(choice.file)))
    return out


def look(language, key, spelling, with_lines=True):
    """(A worker.) The panel's read for one word — `key` (lemma, reading), `spelling` the list's: `Look`. A word not
    in the library (`with_lines` False) is its meaning alone: it has no line to show."""
    try:
        found = meaning(key[0], key[1], spelling, language)
    except Exception as e:                  # never the panel's fault: it shows the word without a meaning
        print(f"Warning: the word's meaning wasn't read: {e}")
        found = ""
    got = []
    if with_lines and key is not None:
        try:
            got = lines(language, key, spelling)
        except Exception as e:
            print(f"Warning: the word's lines weren't read: {e}")
    return Look(found, got)


def ask_card(language, lemma, reading, settings):
    """(A worker: ⛏.) A card asked for the word, as the journey's *Add now* asks one (`swap.make_card`, BY_ADD_NOW;
    the word's ask still open is the answer: two presses make one ask), Swap picking its line; Connect started when it
    isn't running (`kick.kick`, as the door's `_start_connect`). -> `make_card`'s answer ({"id", "state", "why"})."""
    from app.connect import swap
    got = swap.make_card(language, lemma, reading, by=swap.BY_ADD_NOW, open_ask=True)
    if got.get("state") != swap.DROPPED:
        try:
            from app.connect import kick
            kick.kick(settings)
        except Exception as e:              # (its next start reads the ask)
            print(f"Warning: Connect wasn't started for the card: {e}")
    return got


def can_mine(settings):
    """Is ⛏ drawn: Connect may make cards by itself (`settings_manager.connect_on`)."""
    from app import settings_manager
    try:
        return settings_manager.connect_on(settings or {})
    except Exception:
        return False


_TIERS = frozenset({"highpriority", "lowpriority", "goalcontent", "current", "soon", "goal", "finished", "processed"})


def show_of(row):
    """The show a file's row path (`Source Path`: from the data folder) is in: its name's show
    (`episode_names.identity`, its folder as the season folder), else its folder's name, else the file's stem."""
    from app.episode_names import identity
    parts = row.replace("\\", "/").split("/")
    folder = parts[-2] if len(parts) > 1 else None
    try:
        show = (identity(parts[-1], folder_name=folder).show or "").strip()
    except Exception:
        show = ""
    if show:
        return show
    if folder and folder.lower() not in _TIERS:
        return folder
    return os.path.splitext(parts[-1])[0]


def place_shows(results_dir):
    """(A worker.) {study place: its show} for the last Japanese Generate's counted files (`jlpt.clear_places`: the
    clear lines' head only), {} before one."""
    from app import jlpt
    return {place: show_of(row) for place, row in jlpt.clear_places(results_dir).items()}


def groups(cells, shows, first=GROUPS):
    """3B: the coming-up cells (in the grid's order: the study order's first meeting first) as [(show, [cell, …]),
    …] — the first `first` shows by name, each holding every cell first met in it, then (None, the rest) in their
    order. `cells` with `.first` (a study place or None); `shows` {place: show}. Every cell exactly once; [] when there
    are none; one group of all (None) when no place has a show. Pure."""
    named, order = {}, []
    for cell in cells:
        show = shows.get(cell.first) if cell.first is not None else None
        if show and show not in named and len(order) < first:
            named[show] = []
            order.append(show)
    rest = []
    for cell in cells:
        show = shows.get(cell.first) if cell.first is not None else None
        (named[show] if show in named else rest).append(cell)
    out = [(show, named[show]) for show in order]
    if rest:
        out.append((None, rest))
    return out
