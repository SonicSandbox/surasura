"""*Your word list* (WHITELIST, WL-1): the learner's own list of words for a language — one file,
`User Files/<lang>/word_list_<lang>_<name>.txt|.csv`, beside IgnoreList.txt — and how its entries are found among the
library's words. Generate selects by it (WL-2), Connect mines by it (WL-3), Settings shows it (WL-4).

- `path(lang)`: the language's list, or None. `add(src, lang)` / `remove(lang)`: the frequency lists' import
  (`app/frequency_lists.py`: copied in whole through a temporary file and one atomic replace; the list it replaces,
  and a removed one, go to `User Files/<lang>/.trash`, never purged). One list a language. Nothing here writes into
  the list itself.
- `read(path, lang, script)`: its entries, each line's word as the Ignore list reads a line
  (`analyzer._list_entries`: `#` comments and blank lines skipped, a Japanese line cut as a run cuts a term, Chinese
  in the library's script), in the file's own encoding (`path_utils.read_text`: a BOM, UTF-16, CP932 / GBK). A `.csv`
  gives its first column, its first row skipped when it holds no kana, kanji or hanzi (a header). 50 MB at most.
- `match(entries, names, lang)`: the library's (lemma, reading) keys the entries reach — the card ladder
  (`anki_match.lookup`) over `names` = {name: keys} (`anki_match.library_keys`), every reading of a spelling (流行:
  リュウコウ and ハヤリ). A Japanese hiragana entry that misses also tries the kanji word it is typed for (する ->
  為る, `kana_words`). One function, two sources: Generate passes its run's names, everything else the last run's map.
- `coverage(...)`: each entry in one of four cells — to learn here · you know · only in longer words · not in your
  library. An entry found only at the start of a longer word (一回 in 一回戦) is never matched, only shown.
- `keys(lang)`: `match` over the language's list and the last Generate's library map, kept until either changes;
  `live(lang)` the same keys with the spellings a card of them may carry (Connect's pick and its cap, WL-3).
- `line(lang)`: Settings' line for the list (WL-4) — its name, its size and the four cells over the last Generate's
  map with the Rarity slider's known test (`token_index.preview_lists`: tokenizer-free), kept until the list, the map,
  the known words' files or the script change (the list's kana aliases tokenized once a list, never per known word).

Qt-free. `path`, `add`, `remove`, `read` and `keys` read the disk (a window's worker calls them); `match` and
`coverage` are pure. Costs: a read is one pass over the file; `match` one dict lookup an entry; `coverage` adds one
binary search an entry over the names sorted once (never a scan of the names per entry); `keys` reads nothing again
until a file changes.
"""
import io
import json
import os
import re
import threading
import unicodedata
from bisect import bisect_left
from collections import namedtuple

from app import anki_match, frequency_lists, path_utils
from app.unicode_ranges import HAN, KANA

PREFIX = "word_list_"
EXTENSIONS = (".txt", ".csv")
MAX_BYTES = 50 * 1024 * 1024                  # a list bigger than this is refused, never read
LIBRARY_MAP = os.path.join("results", "library_frequency.json")

_WORD_RE = re.compile(f"[{HAN}{KANA}]")       # a CSV's first row with none of these is its header
_KANA_ONLY_RE = anki_match._KANA_ONLY_RE      # the card ladder's kana-only test (its fold's)

# The four cells of the coverage line, each a tuple of entries (sorted); `inside` holds (entry, a longer word).
Coverage = namedtuple("Coverage", "learn known inside missing")
# Settings' line (`line`): the list's own name, how many entries it holds, its `Coverage` (None while the last
# Generate's library map isn't this language's: no numbers to show until one is)
Line = namedtuple("Line", "name entries cells")
KNOWN_FILES = ("KnownWord.json", "IgnoreList.txt", "Blacklist.txt", "GraduatedList.txt")   # what `line`'s known reads
# The list as Connect reads it live (`live`): the matched keys, and the spellings a card of one of them may carry.
Live = namedtuple("Live", "keys spellings")
# The last Generate's library map as its counts' readers ask it (`library_map`), by the run's (lemma, reading).
LibraryMap = namedtuple("LibraryMap", "language counts floor first")


# --- the file ----------------------------------------------------------------------------------------------------- #
def path(language):
    """The path of `language`'s list, or None when it has none. Two (an add that couldn't put the old one away): the
    newest is the list."""
    names = frequency_lists.listed(language, PREFIX, EXTENSIONS)
    if not names:
        return None
    where = frequency_lists.folder(language)
    found = [os.path.join(where, name) for name in names]
    return found[0] if len(found) == 1 else max(found, key=_mtime)


def _mtime(file):
    try:
        return os.path.getmtime(file)
    except OSError:
        return 0.0


def display_name(name, language):
    """The list's own name (`word_list_ja_TMW Debut Idol.txt` -> `TMW Debut Idol`). Pure."""
    return frequency_lists.display_name(name, language, PREFIX, EXTENSIONS)


def add(src, language):
    """Copy the list `src` (a .txt or .csv, at most 50 MB) in as `language`'s list. -> (name, kept): its name now,
    and where the lists it replaced went (`User Files/<lang>/.trash`; [] when there was none). Raises ValueError for
    another kind of file or one too big (nothing changed), `shutil.SameFileError` when `src` is that list already,
    OSError when it can't be added (the list there before left as it was). An older list that can't be put away just
    now (open in an editor) stays where it is: the new one is the list (`path`: the newest), and the next add or
    remove puts the other away."""
    if not os.path.basename(src).lower().endswith(EXTENSIONS):
        raise ValueError(f"{src} is not a .txt or .csv file")
    if os.path.getsize(src) > MAX_BYTES:
        raise ValueError(f"{src} is over {MAX_BYTES // (1024 * 1024)} MB")
    name, same = frequency_lists.add(src, language, PREFIX, EXTENSIONS)
    kept = [same] if same else []
    for other in frequency_lists.listed(language, PREFIX, EXTENSIONS):
        if other != name:                         # one list a language: the one it replaces goes to .trash
            try:
                kept.append(frequency_lists.remove(other, language, PREFIX, EXTENSIONS))
            except OSError:
                pass                              # the new list is in and is the list; this one waits (above)
    return name, kept


def remove(language):
    """Move `language`'s list into `User Files/<lang>/.trash`. -> where it went ([] when there was none). OSError
    when it can't be moved (left where it was)."""
    return [frequency_lists.remove(name, language, PREFIX, EXTENSIONS)
            for name in frequency_lists.listed(language, PREFIX, EXTENSIONS)]


def read(list_path, language, script="asis"):
    """The entries of the list at `list_path` (a frozenset of words; see the module's notes). `script`: the Chinese
    library's (`zh_script.effective`). Raises ValueError for a file over 50 MB, OSError when it can't be read."""
    if os.path.getsize(list_path) > MAX_BYTES:
        raise ValueError(f"{list_path} is over {MAX_BYTES // (1024 * 1024)} MB")
    text = unicodedata.normalize("NFC", path_utils.read_text(list_path, language))
    lines = _first_column(text) if list_path.lower().endswith(".csv") else text.splitlines()
    from app import analyzer
    return frozenset(analyzer._list_entries(lines, script, sanitize=language == "ja"))


def _first_column(text):
    """A CSV's first column, one a row (a quoted cell may hold a line end); a row of empty cells skipped; its first
    row left out when nothing in it is a word (a header)."""
    rows = [row for row in path_utils.list_reader(io.StringIO(text), header=False) if any(c.strip() for c in row)]
    if rows and not any(_WORD_RE.search(cell) for cell in rows[0]):
        rows = rows[1:]
    return [row[0] for row in rows]


def kana_words(entries, language):
    """{hiragana entry: the kanji-spelled word it is typed for} (する -> 為る), as the Ignore list reads such a line
    (`analyzer._kana_line_words`); {} for Chinese. Builds a tokenizer only for a list holding such an entry."""
    if language != "ja":
        return {}
    from app import analyzer
    return analyzer._kana_line_words(entries)


# --- matching ----------------------------------------------------------------------------------------------------- #
def _name_of(entry, names, language, aliases):
    """The library name `entry` reaches by the card ladder, else through the word it is typed for; "" for none."""
    name = anki_match.lookup(entry, names, language)
    if not name and aliases:
        alias = aliases.get(entry)
        if alias:
            name = anki_match.lookup(alias, names, language)
    return name


def match(entries, names, language, aliases=None):
    """The (lemma, reading) keys of the library's words the list's `entries` reach: a frozenset. `names`: {name:
    keys} (`anki_match.library_keys`, or a run's own); `aliases`: `kana_words`. Pure."""
    found = set()
    for entry in entries:
        name = _name_of(entry, names, language, aliases)
        if name:
            found.update(names[name])
    return frozenset(found)


def run_names(spellings, language):
    """A run's own {name: keys} (Generate, WL-2) — the library map's names by its own walk
    (`anki_match._library_names`), so a Generate matches exactly as `keys` will read its map. `spellings`:
    {(lemma, reading): the spelling the content uses (`plan_rules.display_orth`)}. Pure."""
    words = {f"{lemma}|{reading}": [0, 0, 0, 0, 0, 0, spelling] for (lemma, reading), spelling in spellings.items()}
    names = {}
    anki_match._library_names(words, language, names)
    return names


def reach(entries, language, aliases=None):
    """Every name `entries` can reach by the card ladder (`anki_match.lookup`): each entry, the word a hiragana entry is
    typed for (`aliases`), and for Japanese a kana-only one folded to hiragana — a set. A word none of whose names
    `may_match` it is never matched; one that does may be (`match` decides). Pure."""
    found = set(entries)
    found.update((aliases or {}).values())
    if language == "ja":
        found.update([anki_match.fold_kana(name) for name in found if _KANA_ONLY_RE.match(name)])
    return found


def may_match(name, reached, language):
    """Can a word named `name` (its lemma, or a spelling it is met in) be reached by a list that reaches `reached`
    (`reach`)? The card ladder's two folds: a kana-only name is also its hiragana form."""
    if name in reached:
        return True
    return language == "ja" and bool(_KANA_ONLY_RE.match(name)) and anki_match.fold_kana(name) in reached


def coverage(entries, names, known, language, aliases=None, ordered=None):
    """The coverage line's four cells (`Coverage`), each entry in one:
    - `learn`: reaches a word of the library that isn't known (Generate lists it);
    - `known`: every word it reaches is known or ignored — or it reaches none and is itself a known word;
    - `inside`: reaches none, but a longer word of the library starts with it — (entry, the first such word);
    - `missing`: none of these (*Copy* puts them on the clipboard).
    `known((lemma, reading))`: the learner's known test (`app/cli/verbs._known_test`). `ordered`: `sorted(names)`,
    when the caller keeps it between calls. Pure."""
    ordered = sorted(names) if ordered is None else ordered
    learn, knows, inside, missing = [], [], [], []
    for entry in sorted(entries):
        name = _name_of(entry, names, language, aliases)
        if name:
            (learn if any(not known(key) for key in names[name]) else knows).append(entry)
            continue
        alias = aliases.get(entry) if aliases else None
        if known((entry, "")) or (alias and known((alias, ""))):
            knows.append(entry)                   # the library map holds no known word: known by its spelling
            continue
        longer = _longer(entry, ordered)
        if longer:
            inside.append((entry, longer))
        else:
            missing.append(entry)
    return Coverage(tuple(learn), tuple(knows), tuple(inside), tuple(missing))


def _longer(entry, ordered):
    """The first of the sorted `ordered` names that starts with `entry` and is longer, or None: a binary search for
    where `entry` would stand, then a look at the name there (every name starting with it sorts right after it)."""
    at = bisect_left(ordered, entry)
    while at < len(ordered) and ordered[at] == entry:
        at += 1
    if at < len(ordered) and ordered[at].startswith(entry):
        return ordered[at]
    return None


# --- the language's matched keys, kept --------------------------------------------------------------------------- #
_KEPT = {}                                    # language -> (stamp, `Live` or None)
_LOCK = threading.Lock()


def library_path():
    """`results/library_frequency.json`: the last Generate's map of every word in the library (one language's)."""
    return path_utils.get_user_file(LIBRARY_MAP)


def _stamp(file):
    try:
        info = os.stat(file)
    except OSError:
        return None
    return file, info.st_mtime_ns, info.st_size


_MAP = None                                   # (the library map's stamp, its `LibraryMap`): results/ holds one


def library_map(path=None):
    """What the last Generate's library map (`path`, else `library_path()`) says of each word — `LibraryMap`: the
    language it was written for ("" when it names none), {key: uses}, the list's cut-off (None: none written) and {key:
    its first file's number} — or None: no map, or one that can't be read now. Parsed once a Generate, one copy kept by
    the file's stamp for every reader (`analyzer.library_counts`, `jlpt.first_files`): a parse is one call that holds
    the interpreter's lock, so one a word rested on stopped the window. A failed read is never kept. Read it, never
    change it."""
    global _MAP
    path = path or library_path()
    stamp = _stamp(path)                      # (before the read: a Generate during it is read again next time)
    held = _MAP                               # one pair, replaced whole: two threads safe
    if held is not None and held[0] == stamp:
        return held[1]
    try:
        with open(path, encoding="utf-8") as handle:
            data = json.load(handle)
        settings, words = data.get("settings") or {}, data.get("words") or {}
        floor, language = settings.get("min_count"), settings.get("language", "")
        counts, first = {}, {}
        for name, entry in words.items():
            lemma, sep, reading = name.partition("|")
            key, numbers = (lemma, reading), entry if isinstance(entry, list) else ()
            counts[key] = numbers[0] if numbers else 0
            if sep and len(numbers) > 4 and type(numbers[4]) is int:
                first[key] = numbers[4]
    except (OSError, ValueError, AttributeError, TypeError):
        return None
    if not isinstance(floor, (int, float)) or isinstance(floor, bool):
        floor = None
    found = LibraryMap(language, counts, floor, first)
    _MAP = (stamp, found)
    return found


def _script(language, settings):
    if language != "zh":
        return "asis"
    from app import settings_manager, zh_script
    settings = settings_manager.load_settings() if settings is None else settings
    return zh_script.effective(language, settings.get("zh_script"))


def keys(language, settings=None):
    """The (lemma, reading) keys `language`'s list reaches in the last Generate's library map: a frozenset, empty with
    no list or no map of this language. Worked out again only when the list, the map or the Chinese script changed.
    `settings`: the caller's, already loaded (None reads them for Chinese). Raises as `read` raises."""
    got = live(language, settings)
    return got.keys if got is not None else frozenset()


def live(language, settings=None):
    """The list as Connect reads it while it mines (WL-3): `Live(keys, spellings)` — `keys` as `keys` gives them, and
    `spellings` every name a card of the list's words may carry (the cap's, `anki_match.lookup`): the list's own
    entries, each name of the map that reaches a matched key, and for Japanese a kana-only one folded to hiragana.
    None with no list, or while the map holds none of `language`'s words (no Generate of it yet, another language's,
    or not readable just now). Kept as `keys` is kept; the spellings cost one walk of the map's names. Raises as
    `read` raises."""
    list_path = path(language)
    if list_path is None:
        return None
    library = library_path()
    script = _script(language, settings)
    stamp = (_stamp(list_path), _stamp(library), script)
    with _LOCK:
        held = _KEPT.get(language)
        if held is not None and held[0] == stamp:
            return held[1]
    entries = read(list_path, language, script)
    names = anki_match.library_keys(library, language)
    aliases = kana_words(entries, language)
    found = match(entries, names, language, aliases)
    got = None
    if names:
        spelt = set(entries)
        spelt.update(name for name, reached in names.items() if not found.isdisjoint(reached))
        got = Live(found, frozenset(reach(spelt, language, aliases)))
    if names or stamp[1] is None or _opens(library):     # a map that couldn't be opened just now (a virus scan
        with _LOCK:                                       # holding it) is asked again, never kept until the next
            _KEPT[language] = (stamp, got)                # Generate; another language's map is kept (read once)
    return got


_LINES = {}                                   # language -> (stamp, Line)
_PARTS = {}                                   # language -> {"list": (stamp, entries, aliases), "map": (stamp, names,
#                                               sorted names)}: `line`'s inputs, each kept until its own file moves


def line(language, settings=None):
    """*Your word list*'s line in Settings (WL-4): a `Line` — the list's name, its entries' count and the four cells
    (`coverage`) over the last Generate's library map, None in place of the cells while that map isn't this language's
    — or None when the language has no list. Known as the Rarity slider counts it (`_known`). Worked out again only when
    the list, the map, the known words' files (`KNOWN_FILES`) or the Chinese script changed. `settings`: the caller's,
    already loaded. Raises as `read` raises. Reads the disk: a worker's call."""
    list_path = path(language)
    if list_path is None:
        return None
    folder = frequency_lists.folder(language)
    library = library_path()
    script = _script(language, settings)
    stamp = (_stamp(list_path), _stamp(library), script) + tuple(_stamp(os.path.join(folder, n)) for n in KNOWN_FILES)
    with _LOCK:
        held = _LINES.get(language)
        if held is not None and held[0] == stamp:
            return held[1]
    # the list's entries and kana aliases (a tokenizer for a Japanese list with kana lines) and the map's names sorted
    # each kept by its own file's stamp: a word marked known works out the cells again, never these
    parts = _PARTS.setdefault(language, {})
    list_key, map_key = (stamp[0], script), (stamp[1], script)
    if parts.get("list", (None,))[0] != list_key:
        entries = read(list_path, language, script)
        parts["list"] = (list_key, entries, kana_words(entries, language))
    if parts.get("map", (None,))[0] != map_key:
        names = anki_match.library_keys(library, language)
        parts["map"] = (map_key, names, sorted(names) if names else [])
    _key, entries, aliases = parts["list"]
    _key, names, ordered = parts["map"]
    cells = None
    if names:
        cells = coverage(entries, names, _known(language, folder, script, settings), language, aliases, ordered)
    found = Line(display_name(os.path.basename(list_path), language), len(entries), cells)
    with _LOCK:
        _LINES[language] = (stamp, found)
    return found


def _known(language, folder, script, settings):
    """`known((lemma, reading))` as the Rarity slider counts a word known (`token_index.preview_lists`: the token
    store's known cache when it matches KnownWord.json, else that file's terms by their kept readings; the Ignore,
    Blacklist and Graduated lists; KnownWord.json's ignored entries) — tokenizer-free, so the window's process can ask
    it."""
    from app import token_index
    if os.path.exists(token_index.store_path_for(language)):
        store = token_index.open_store(language)
        try:
            lists = token_index.preview_lists(store, language, folder, script, settings)
        finally:
            store.close()
        tuples, lemmas, ignore = lists["known_tuples"], lists["known_lemmas"], lists["ignore_set"]
    else:                                     # no store yet: never one made by a look
        tuples, lemmas = None, token_index.preview_known_approx(folder, language, script)
        ignore = token_index.preview_ignore_set(folder, language, script)
    tuples, lemmas, ignore = tuples or frozenset(), lemmas or frozenset(), ignore or frozenset()
    return lambda key: key in tuples or key[0] in lemmas or key[0] in ignore


def _opens(file):
    try:
        with open(file, "rb"):
            return True
    except OSError:
        return False
