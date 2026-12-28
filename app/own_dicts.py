"""The learner's own dictionaries, read for the journey (v3, SPEC §5.1 *Yours*, §5.2): Anki Miner's indexed
dictionaries (`~/.anki_miner/dicts/<id>/index.sqlite`) in the learner's chain order (`gui_config.json`'s
`dictionary_chain`, its enabled entries), the first hit a word's — as Anki Miner's MainDefinition takes it — and the
learner's own Kanjium pitch copy (`~/.anki_miner/pitch/kanjium-pitch/source.txt`), which fills the words unidic
doesn't know.

- **Read-only, always.** Each index is opened `mode=ro` (Charter S2) with `query_only`; nothing here writes into
  Anki Miner's folder.
- **A private format** (its `schema_version` 6: `entries(term, reading, content, score, sequence)`, `content` HTML;
  from Anki Miner 3.14.0 `schema_version` 7: `content` the same HTML raw-deflated against the index's own preset,
  table `content_dict` — its `storage.py` ContentCodec — inflated here with the standard library's zlib, as Anki
  Miner's reader does; 2026-12-04, a tester's journey lost every definition after *Reimport All*). Any read that
  fails — no folder, another schema, a locked or damaged file, a row that won't inflate — is no hit, quietly: the
  page falls back to English. Never raises.
- **The text never leaves the PC.** It goes into the learner's own page only, as plain text (never HTML: the page sets
  it as text, so a dictionary's markup never runs beside the door's token); Send report never carries it (SPEC §4).
- **Memoised** for the process by the chain and each dictionary's file stamp (`stamp`): a second render in one process
  looks up only words it hasn't seen. A render is a process of its own, so the page's answers are also kept on disk
  (`Memo`, JOURNEY-SPEED): in the local data folder, never in results/ (Send report takes results/).
"""
import html.parser
import json
import os
import pathlib
import re
import sqlite3
import zlib

TEXT_MAX = 1200                 # characters a definition keeps on the page
ROWS_MAX = 6                    # an entry's rows (its senses) read at most
# in `Memo`'s keys: bump when a definition's text or a Kanjium entry is read another way. 2: schema 7 read (a 3.0.22
# memo kept a reimported dictionary's every word as a clean miss under its new stamp: never served again). 3: furigana
# left out (OWN-RUBY)
FORMAT = 3
MEMO_DIR = "journey"            # `Memo`'s folder in the local data folder: own-<language>.json
REDIRECT = "⟶"                  # Anki Miner's redirect row: a negative sequence whose content holds the arrow
_BREAKS = frozenset(("br", "div", "li", "p", "tr", "ol", "ul", "dd", "dt"))
_RUBY = frozenset(("rt", "rp", "rtc"))         # a word's furigana, and the brackets for a browser that can't draw it


def home():
    """Anki Miner's folder, as Connect finds it (`app/connect/anki_miner.home`: ANKI_MINER_HOME, else ~/.anki_miner)."""
    from app.connect.anki_miner import home as anki_miner_home
    return anki_miner_home()


def chain(root=None):
    """[(dict_id, index path)] of the enabled dictionaries, in the learner's order; [] without Anki Miner."""
    root = root or home()
    try:
        with open(os.path.join(root, "gui_config.json"), encoding="utf-8") as handle:
            entries = json.load(handle).get("dictionary_chain") or []
    except (OSError, ValueError, AttributeError):
        return []
    out = []
    for entry in entries:
        if not isinstance(entry, dict) or not entry.get("enabled", True):
            continue
        dict_id = entry.get("dict_id")
        if isinstance(dict_id, str) and dict_id and os.sep not in dict_id and "/" not in dict_id and dict_id != "..":
            path = os.path.join(root, "dicts", dict_id, "index.sqlite")
            if os.path.isfile(path):
                out.append((dict_id, path))
    return out


# AM-DICT: the dictionaries Anki Miner's own setup downloads (its catalogue's slots; 3.15's `jmdict-english`,
# `cc-cedict`): it rebuilds these alone — any other one enabled is the learner's own, which only its window re-imports
CATALOGUE = {"ja": frozenset(("jmdict-english",)), "zh": frozenset(("cc-cedict",))}
TITLES = {"ja": "jmdict", "zh": "cc-cedict"}     # how the titles of those begin
REIMPORT = "reimport after the app upgrade"     # Anki Miner's words for an index of another version (3.5 to 3.15)


def _json(path):
    try:
        with open(path, encoding="utf-8") as handle:
            data = json.load(handle)
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def _chain_of(language, profile, root):
    """(the settings of `language` in `profile` as gui_config.json holds them, its dictionary chain, the dictionaries'
    folder)."""
    config = _json(os.path.join(root, "gui_config.json"))
    if profile and profile != config.get("active_profile_id") and os.path.basename(str(profile)) == profile:
        config = _json(os.path.join(root, "profiles", f"{profile}.json")) or config
    if config.get("language") not in (None, language):
        stash = config.get("language_stash")
        parked = stash.get(language) if isinstance(stash, dict) else None
        config = dict(parked if isinstance(parked, dict) else {}, dicts_root=config.get("dicts_root"),
                      freqs_root=config.get("freqs_root"), pitch_root=config.get("pitch_root"))
    entries, dicts = config.get("dictionary_chain"), config.get("dicts_root")
    dicts = dicts if isinstance(dicts, str) and os.path.isabs(dicts) else os.path.join(root, "dicts")
    return config, entries if isinstance(entries, list) else [], dicts


def enabled(language, profile=None, root=None):
    """AM-DICT: {dict_id: {"name", "index" (its index's version, None unread), "own"}} of the dictionaries switched on
    for `language` in Anki Miner's `profile` (an id; None or its active one: gui_config.json, as `--api` reads it) that
    are on disk. Read only, from each one's `meta.json` (its index is opened, read-only, only without one: an open
    index would be in the way of a re-import). Never raises."""
    _config, entries, dicts = _chain_of(language, profile, root or home())
    out = {}
    for entry in entries if isinstance(entries, list) else ():
        dict_id = entry.get("dict_id") if isinstance(entry, dict) and entry.get("enabled", True) else None
        if not isinstance(dict_id, str) or os.path.basename(dict_id) != dict_id or dict_id in ("", ".", ".."):
            continue
        folder = os.path.join(dicts, dict_id)
        meta = _json(os.path.join(folder, "meta.json")) or _meta(os.path.join(folder, "index.sqlite"))
        if not meta:
            continue
        try:
            index = int(meta.get("schema_version"))
        except (TypeError, ValueError):
            index = None
        out[dict_id] = {"name": str(meta.get("source_name") or dict_id), "index": index,
                        "own": dict_id not in CATALOGUE.get(language, ())}
    return out


def _meta(path):
    """An index's own `meta` rows, or {}."""
    if not os.path.isfile(path):
        return {}
    try:
        conn = _open(path)
        try:
            return dict(conn.execute("SELECT key, value FROM meta").fetchall())
        finally:
            conn.close()
    except (sqlite3.Error, ValueError, OSError):
        return {}


def to_reimport(items, language, profile=None):
    """AM-DICT: the learner's own dictionaries Anki Miner says it can't read since its update (its `check`'s failed
    `items`, {name: item}) -> {dict_id: {"name", "index"}}, {} when only its catalogue's are left (its setup rebuilds
    those) or none is. Its words name them; which one is whose is read on disk. Named ones that can't be found there:
    {"": None}, the learner's own — its window re-imports every one, its setup might not."""
    said = "\n".join(str((items.get(name) or {}).get("message") or "") for name in ("dictionary", "resources"))
    lines = [line for line in said.split("\n") if REIMPORT in line and line.startswith("Dictionar")]
    if not lines:
        return {}
    named = {i: d for i, d in enabled(language, profile).items() if any(f"'{d['name']}'" in line for line in lines)}
    if not named:
        return {"": None}
    lowest = {}                     # two of one name: the one of the older index is the one its words mean
    for d in named.values():
        lowest[d["name"]] = min(lowest.get(d["name"], d["index"] or 0), d["index"] or 0)
    return {i: {"name": d["name"], "index": d["index"]} for i, d in named.items()
            if d["own"] and (d["index"] or 0) == lowest[d["name"]]}


def reimported(waiting, language, profile=None):
    """Is every dictionary of `waiting` (`to_reimport`'s) of another index now? None: it can't be told here — none
    named, one switched off, gone, or being replaced just now, the settings unreadable — so Anki Miner is asked."""
    if not waiting or "" in waiting:
        return None
    now = enabled(language, profile)
    if any(i in now and now[i]["index"] == d["index"] for i, d in waiting.items()):
        return False
    return True if all(i in now and now[i]["index"] is not None for i in waiting) else None


def all_current(language, index=None):
    """Is every dictionary switched on for `language`, in the profile Connect mines with, of the index the installed
    Anki Miner reads (`index`)? False when it can't be told (none on disk, one unread, its version not known)."""
    from app.connect import am_release, setup
    index = index or am_release.index_of(am_release.installed())
    now = enabled(language, (setup.read_record().get("anki_miner") or {}).get("profile"))
    return bool(index and now) and all(d["index"] is not None and d["index"] >= index for d in now.values())


# What Anki Miner's `setup` puts in beside the dictionary (its catalogue in 3.13 to 3.15): the slots' names begin so
LISTS = {"ja": {"frequency_chain": ("jpdbv2-", "jiten"), "pitch_chain": ("kanjium-pitch",)},
         "zh": {"frequency_chain": ("opensubtitles-2024-word-frequency-chinese",), "pitch_chain": ()}}
_DATED = re.compile(r"\s*\[\s*\d{4}-\d{2}-\d{2}\s*\]\s*$")


def undated(name):
    """A dictionary's name without the edition's date Anki Miner puts after it."""
    return _DATED.sub("", name).strip()


def rebuild_keeps(language, profile=None, root=None):
    """Would Anki Miner's own `setup` rebuild the recommended dictionary of `language` and change nothing else? It moves
    it to the front and switches it on, switches on (or downloads) each list it recommends, and deletes another
    dictionary of the same dated title: so only when it stands first already and is on, those lists are there and on,
    and no such other one is on disk.
    Read only; anything unread is a no."""
    root = root or home()
    config, entries, dicts = _chain_of(language, profile, root)
    slots = CATALOGUE.get(language, ())
    if not entries or not isinstance(entries[0], dict) or entries[0].get("dict_id") not in slots \
            or not entries[0].get("enabled", True):
        return False
    for chain_, names in LISTS[language].items():
        listed = config.get(chain_)
        on = [str(e.get("source_id") or "") for e in (listed if isinstance(listed, list) else ())
              if isinstance(e, dict) and e.get("enabled", True)]
        kind = config.get("freqs_root" if chain_ == "frequency_chain" else "pitch_root")
        folder = kind if isinstance(kind, str) and os.path.isabs(kind) else os.path.join(
            root, "freqs" if chain_ == "frequency_chain" else "pitch")
        for name in names:
            if not any(i.startswith(name) and os.path.isfile(os.path.join(folder, i, "index.sqlite")) for i in on):
                return False
    slot = entries[0]["dict_id"]
    try:
        folders = [e.name for e in os.scandir(dicts) if e.is_dir()]
    except OSError:
        return False

    def title(name):
        meta = _json(os.path.join(dicts, name, "meta.json")) or _meta(os.path.join(dicts, name, "index.sqlite"))
        return str(meta.get("source_name") or "")
    base = undated(title(slot))
    return bool(base) and not any(_DATED.search(t) and undated(t) == base
                                  for t in map(title, (f for f in folders if f != slot)))


def to_rebuild(language, index, profile=None):
    """The names of the recommended dictionaries of `language` that an Anki Miner reading `index` can't read and its own
    `setup` rebuilds, a download each, changing nothing else (`rebuild_keeps`): the update's own press does that."""
    names = [d["name"] for d in enabled(language, profile).values()
             if not d["own"] and d["index"] is not None and d["index"] < index]
    return names if names and rebuild_keeps(language, profile) else []


def after_update(index, own=True):
    """The names of the learner's own dictionaries (`own` False: its catalogue's), in every library's language, that an
    Anki Miner reading `index` won't read until they are re-imported. For its active profile and the one Connect mines with."""
    from app.connect import setup
    profile = (setup.read_record().get("anki_miner") or {}).get("profile")
    names = {}
    for language in CATALOGUE:
        for of in dict.fromkeys((profile, None)):
            for dict_id, d in enabled(language, of).items():
                if d["own"] == own and d["index"] is not None and d["index"] < index:
                    names[dict_id] = d["name"]
    return list(names.values())


def setup_deletes(language, version, profile=None, root=None):
    """Would Anki Miner's `setup`, on whatever profile, delete a dictionary of the learner's? The folder is one for all
    profiles: once it has put in the recommended dictionary of `language`, it deletes every other one of the same dated
    title. Never when the recommended one is there and of the index Anki Miner `version` reads (nothing is put in). Read
    only."""
    from app.connect import am_release
    _config, _entries, dicts = _chain_of(language, profile, root or home())
    index = am_release.index_of(version)

    def meta(name):
        return _json(os.path.join(dicts, name, "meta.json")) or _meta(os.path.join(dicts, name, "index.sqlite"))
    try:
        folders = [e.name for e in os.scandir(dicts) if e.is_dir()]
    except FileNotFoundError:
        return False
    except OSError:
        return True
    for slot in CATALOGUE.get(language, ()):
        here = meta(slot) if slot in folders else {}
        try:
            if index and int(here.get("schema_version")) >= index:
                continue
        except (TypeError, ValueError):
            pass
        base = _DATED.sub("", str(here.get("source_name") or "")).strip().casefold()
        for title in (str(meta(name).get("source_name") or "") for name in folders if name != slot):
            other = _DATED.sub("", title).strip().casefold()
            if _DATED.search(title) and (other == base or other.startswith(TITLES[language])):
                return True
    return False


def stamp(links):
    """The memo key: each dictionary's id, file time and size, in chain order."""
    out = []
    for dict_id, path in links:
        try:
            st = os.stat(path)
            out.append((dict_id, st.st_mtime_ns, st.st_size))
        except OSError:
            out.append((dict_id, None, None))
    return tuple(out)


class _Text(html.parser.HTMLParser):
    """The text without its furigana (OWN-RUBY: 友人, never 友人ゆうじん). An `<rt>` ends at its own end tag, the next
    `<rt>` / `<rp>` or its `</ruby>`; one that never ends there keeps its text: nothing after it is ever lost."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.parts = []
        self.ruby = None                # where the open `<rt>` / `<rp>` began in `parts`

    def _ruby_ends(self):
        if self.ruby is not None:
            del self.parts[self.ruby:]
            self.ruby = None

    def _mark(self, tag):
        if tag in _BREAKS - {"br"} or tag == "ruby":
            self.ruby = None            # (it never ended: its text stays)
        if tag in _BREAKS:
            self.parts.append("\n")

    def handle_starttag(self, tag, attrs):
        if tag in _RUBY:
            self._ruby_ends()
            self.ruby = len(self.parts)
        else:
            self._mark(tag)

    def handle_endtag(self, tag):
        if tag in _RUBY or tag == "ruby":
            self._ruby_ends()
        else:
            self._mark(tag)

    def handle_data(self, data):
        self.parts.append(data)


def to_text(content):
    """A stored definition (HTML, or a Yomitan JSON list of strings) -> plain text, its line breaks kept."""
    if not isinstance(content, str):
        return ""
    stripped = content.strip()
    if stripped.startswith("["):
        try:
            items = json.loads(stripped)
            if isinstance(items, list) and all(isinstance(i, str) for i in items):
                return "\n".join(i.strip() for i in items if i.strip())
        except ValueError:
            pass
    parser = _Text()
    try:
        parser.feed(content)
        parser.close()
    except Exception:
        return ""
    lines = [" ".join(line.split()) for line in "".join(parser.parts).split("\n")]
    return "\n".join(line for line in lines if line)


_TO_HIRA = {c: c - 0x60 for c in range(ord("ァ"), ord("ヶ") + 1)}


def _hira(text):
    return (text or "").translate(_TO_HIRA)


def _title(conn, dict_id, strict=False):
    """The dictionary's shown name (its `source_name`, else its id); `strict`: a failed read raises (`lookup` keeps no
    answer made from it)."""
    try:
        row = conn.execute("SELECT value FROM meta WHERE key = 'source_name'").fetchone()
        return row[0] if row and row[0] else dict_id
    except sqlite3.Error:
        if strict:
            raise
        return dict_id


class _Index(sqlite3.Connection):
    """A dictionary's read-only connection, carrying its schema-7 preset (`preset`: None for a schema-6 index)."""
    preset = None


def _open(path):
    """The index opened read-only, its preset read once (schema 7's `content_dict`; none there: a schema-6 index)."""
    conn = sqlite3.connect(pathlib.Path(path).as_uri() + "?mode=ro", uri=True, timeout=0.5, factory=_Index)
    try:
        conn.execute("PRAGMA query_only=1")
        if conn.execute("SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'content_dict'").fetchone():
            row = conn.execute("SELECT data FROM content_dict").fetchone()
            data = row[0] if row is not None else None
            conn.preset = bytes(data) if isinstance(data, (bytes, memoryview)) else b""    # (a BLOB, as 3.14 writes it)
    except BaseException:
        conn.close()
        raise
    return conn


def _content(conn, value):
    """A stored definition as text: schema 6's as it is, schema 7's inflated against the index's preset (raw deflate,
    as Anki Miner's ContentCodec); anything else is no text. Raises zlib.error / UnicodeDecodeError on a row that won't
    inflate (a failed read)."""
    if isinstance(value, str):
        return value
    if not isinstance(value, (bytes, memoryview)):
        return ""
    inflate = zlib.decompressobj(-15, conn.preset or b"")
    text = inflate.decompress(bytes(value)) + inflate.flush()
    if not inflate.eof:             # cut short: zlib hands back what it could, never an error by itself
        raise zlib.error("a definition's stored bytes end before their stream does")
    return text.decode("utf-8")


def _entry(conn, word, reading):
    """The definition of `word` in one dictionary: the rows of its best entry (its term, the reading first, then
    Anki Miner's score and sequence), a redirect row followed one hop; "" when it has none. Schema 7 (`_content`): the
    first row is inflated before the redirect check (its arrow is inside), then only the rows kept — a sense never
    shown neither costs an inflate nor, damaged, hides the word."""
    rows = conn.execute("SELECT content, sequence, reading FROM entries WHERE term = ? "
                        "ORDER BY (reading = ?) DESC, score DESC, sequence, id LIMIT ?",
                        (word, reading, ROWS_MAX)).fetchall()
    if not rows:
        return ""
    first = rows[0]
    if first[1] is not None and first[1] < 0 and REDIRECT in _content(conn, first[0]):
        rows = conn.execute("SELECT content, sequence, reading FROM entries WHERE sequence = ? "
                            "ORDER BY score DESC, id LIMIT ?", (-first[1], ROWS_MAX)).fetchall()
        if not rows:
            return ""
        first = rows[0]
    kept = [r[0] for r in rows if r[1] == first[1] and r[2] == first[2]]
    text = "\n".join(t for t in (to_text(_content(conn, c)) for c in kept) if t)
    return text if len(text) <= TEXT_MAX else text[:TEXT_MAX].rstrip() + "…"


_MEMO = {}                      # {(root, stamp): {(word, reading): (title, text) | None}}


def memo_path(language):
    """`Memo`'s file for a language's page: `<local data>/journey/own-<language>.json` (raises where there's none)."""
    from app.path_utils import get_local_data_path
    return os.path.join(get_local_data_path(), MEMO_DIR, f"own-{language}.json")


class Memo:
    """What the last page asked of the learner's own Anki Miner data — each word's first hit in the chain (or none: most
    words, each a query per dictionary) and its Kanjium entry (or none) — so a render, a process of its own, asks the
    dictionaries and scans the copy only for the words it hasn't seen (JOURNEY-SPEED: 0.14 s + 0.04 s a render at
    20,000 files, every render). Kept on this PC only: the local data folder, which Send report and *Make a zip* never
    take (results/, where `journey_render.WordMemo` lives, they do — so that memo never holds this). Each half is kept
    only while its key holds — the chain's `stamp` (+ `FORMAT`); the copy's path, size and time — and pruned at `save`
    to the words this page asked (a half the page didn't ask is kept whole). A missing or unreadable memo is an empty
    one: the page is the same, only slower."""

    def __init__(self, path):
        self.path, self.dirty = path, False
        self.keys, self.halves = {"d": None, "k": None}, {"d": {}, "k": {}}
        self._asked = {"d": None, "k": None}             # None: the half wasn't asked (kept whole at `save`)
        try:
            with open(path, encoding="utf-8") as f:
                data = json.load(f)
            for half in ("d", "k"):
                if data.get("v") == FORMAT and isinstance(data.get(half), dict) and isinstance(data.get(half + "_key"), str):
                    self.keys[half], self.halves[half] = data[half + "_key"], data[half]
        except Exception:
            pass
        self._held = {half: len(held) for half, held in self.halves.items()}

    def held(self, half, key, names):
        """{name: its answer} for the names the memo holds under `key` (marked asked, so `save` keeps them)."""
        asked = self._asked[half] = self._asked[half] if self._asked[half] is not None else set()
        asked.update(names)
        if key is None or key != self.keys[half]:
            return {}
        held = self.halves[half]
        return {name: held[name] for name in names if name in held}

    def add(self, half, key, found):
        """Keep `found` ({name: answer}) under `key`; another key than the memo's drops the half's old answers first."""
        if key is None:
            return
        if key != self.keys[half]:
            self.keys[half], self.halves[half], self.dirty = key, {}, True
        held = self.halves[half]
        for name, answer in found.items():
            if name not in held or held[name] != answer:
                held[name] = answer
                self.dirty = True

    def save(self):
        """Write the memo, pruned to this page's words, when anything was added or dropped. Best-effort, never raises."""
        kept = {half: held if self._asked[half] is None else {k: v for k, v in held.items() if k in self._asked[half]}
                for half, held in self.halves.items()}
        if not self.dirty and all(len(kept[half]) == self._held[half] for half in kept):
            return
        tmp = f"{self.path}.{os.getpid()}.tmp"
        try:
            os.makedirs(os.path.dirname(self.path), exist_ok=True)
            with open(tmp, "w", encoding="utf-8") as f:
                f.write(json.dumps({"v": FORMAT, "d_key": self.keys["d"], "d": kept["d"],
                                    "k_key": self.keys["k"], "k": kept["k"]}, ensure_ascii=False, separators=(",", ":")))
            os.replace(tmp, self.path)
        except Exception:
            try:
                os.remove(tmp)
            except OSError:
                pass


def _answer(value):
    """A memo's answer for a word: (title, text), or None for no hit; anything else (a damaged memo) is not held."""
    if value is None:
        return None
    if isinstance(value, list) and len(value) == 2 and all(isinstance(v, str) for v in value):
        return tuple(value)
    raise ValueError


def lookup(words, root=None, memo=None):
    """{(word, reading): (dictionary title, text)} for each (word, reading) a dictionary of the chain holds — the first
    in chain order (MainDefinition's first hit). Words no dictionary holds are left out; without Anki Miner, {}.
    `memo`: a `Memo` — the words it holds under this chain's stamp are not looked up again, and the rest are kept in it
    (a word whose look met a failed read is never kept: the next render asks again)."""
    links = chain(root)
    if not links:
        return {}
    root = root or home()
    stamped = stamp(links)
    found_ = _MEMO.setdefault((root, stamped), {})
    key = None
    if memo is not None and all(size is not None for _id, _time, size in stamped):    # an unreadable file: no key
        key = json.dumps([FORMAT, TEXT_MAX, ROWS_MAX, root, stamped], ensure_ascii=False)
    if memo is not None:
        names = {"\t".join(w): w for w in dict.fromkeys(words)}
        for name, value in memo.held("d", key, list(names)).items():
            if names[name] not in found_:
                try:
                    found_[names[name]] = _answer(value)
                except ValueError:
                    pass                                # a damaged answer: looked up again
    wanted = [w for w in dict.fromkeys(words) if w not in found_]
    sure = {}
    open_ = {}
    try:
        for word, reading in wanted:
            found, clean = None, True
            for dict_id, path in links:
                conn = open_.get(dict_id)
                if conn is None:
                    try:
                        conn = open_[dict_id] = _open(path)
                    except (sqlite3.Error, ValueError, OSError):  # a relative or odd path too: no hit
                        open_[dict_id] = False
                        clean = False
                        continue
                if conn is False:
                    clean = False
                    continue
                try:
                    text = _entry(conn, word, _hira(reading))
                except (sqlite3.Error, zlib.error, UnicodeDecodeError):  # a row that won't inflate: a failed read
                    clean = False
                    continue
                if text:
                    try:
                        found = (_title(conn, dict_id, strict=True), text)
                    except sqlite3.Error:
                        found, clean = (dict_id, text), False     # the page shows it; the memo never keeps it
                    break
            found_[(word, reading)] = found
            if clean:
                sure["\t".join((word, reading))] = list(found) if found else None
    finally:
        for conn in open_.values():
            if conn:
                conn.close()
    if memo is not None:
        memo.add("d", key, sure)
    return {key: found_[key] for key in dict.fromkeys(words) if found_.get(key)}


def kanjium_path(root=None):
    """The learner's own Kanjium copy (Anki Miner's `pitch` download), or None when there is none."""
    path = os.path.join(root or home(), "pitch", "kanjium-pitch", "source.txt")
    return path if os.path.isfile(path) else None


def _entry_of(value):
    """A memo's Kanjium answer: {reading: positions}, or None for a word the copy hasn't; anything else is not held."""
    if value is None or (isinstance(value, dict) and value
                         and all(isinstance(k, str) and isinstance(v, str) for k, v in value.items())):
        return value
    raise ValueError


def kanjium(root=None, words=None, memo=None):
    """The learner's own Kanjium copy -> {word: {hiragana reading: "0,2"}} ({} without one), only for `words` when
    given (a page asks for the words unidic doesn't know). Read as it is (`word \\t reading \\t positions`), never
    written. `memo`: a `Memo` (with `words`) — the words it holds for this copy (its path, size and time) are not read
    again, and the copy is scanned only when a word is left (each word's answer, or none, then kept in it)."""
    path = kanjium_path(root)
    if path is None:
        return {}
    out, key = {}, None
    if memo is not None and words is not None:
        try:
            st = os.stat(path)
            key = json.dumps([FORMAT, path, st.st_mtime_ns, st.st_size], ensure_ascii=False)
        except OSError:
            pass
        left = set(words)
        for word, value in memo.held("k", key, list(left)).items():
            try:
                entry = _entry_of(value)
            except ValueError:
                continue                        # a damaged answer: read again
            left.discard(word)
            if entry:
                out[word] = entry
        if not left:
            return out
        words = left
    found = {}
    try:
        with open(path, encoding="utf-8-sig", errors="replace") as handle:
            for line in handle:
                word, _tab, rest = line.partition("\t")
                if not word or (words is not None and word not in words):
                    continue
                parts = rest.rstrip("\r\n").split("\t")
                if len(parts) >= 2 and parts[1]:
                    found.setdefault(word, {}).setdefault(_hira(parts[0] or word), parts[1].strip())
    except OSError:
        return out                              # the memo's answers only (none kept from a failed read)
    if memo is not None and words is not None:
        memo.add("k", key, {word: found.get(word) for word in words})
    out.update(found)
    return out
