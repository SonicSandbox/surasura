"""Connect's thin adapter on the library store (P2.1): what `place`, `finish`, the placing rules, the inbox and the
start-up notice need from `app/library_store.py` that its API doesn't name yet.

The store is Kura's. Who made a placement goes through its own `by=` (✅ G1.3-5: another program's placement counts
like yours, its name recorded). What leans on its internals until its API names them (L2.2): the mine line, the log's
last id and the pairings, read with the store's own queries (`_mine_ids`, `_log_seq`, the `pairings` table).

Light (02 §5): the standard library and the store only.
"""
import hashlib
import json
import logging
import os
import re
from collections import namedtuple

log = logging.getLogger(__name__)

READER = "connect"          # the placement log's reader for Connect (✅ G1.1-2: its watermark is set at switch-on)


def open_store(language, role="connect"):
    """The language's store, or None (no store yet, JSON mode, read-only)."""
    from app import library_store
    from app.path_utils import get_data_path, get_user_files_path
    return library_store.open_store(language, get_data_path(language), get_user_files_path(language), role=role)


def three_oh(store):
    """The 3.0 behaviour (New arrivals, one *Current* list, `finish`) is on: the store's `arrivals_on` switch."""
    return bool(store.meta().get("arrivals_on"))


def has_reader(store, name=READER):
    return f"reader:{name}" in store.meta()


def ensure_reader(store, name=READER):
    """Connect's watermark, set once — the first time anything runs with Connect on — so nothing placed before it is
    ever read (✅ G1.1-2). A no-op (and no write) once it exists."""
    if not has_reader(store, name):
        store.register_reader(name)


def switch_on(store, name=READER):
    """Connect switched on (again): its watermark at the log's end, so nothing placed while it was off is ever read
    (✅ G1.1-2, every switch-on). For the preview's switch (P3.1); a first switch-on is `ensure_reader`'s."""
    if not has_reader(store, name):
        store.register_reader(name)
    else:
        store.advance_reader(name, log_seq(store))


def mine_line(store, n=None):
    """The top N of Current's available items (`meta.mine_line`, default 20), in order. `n` (ONB-1, setup's *Your
    start*): the top `n` by the same rule, whatever the line is now — what a start would cover."""
    from app import library_store
    with store._reading():
        if n is None:
            n = store.meta().get("mine_line", library_store.MINE_LINE_DEFAULT)
        return store._mine_ids(int(n))


def is_manga(item):
    """Is this item (a `store.item` dict) a manga part (a `.mokuro` volume's, `path_utils.infer_source_type`)?"""
    from app.path_utils import infer_source_type
    return bool(item) and infer_source_type(item.get("rel_path") or "", declared=item.get("source_type")) == "manga"


def text_only(item):
    """Is this item (a `store.item` dict) a book or a text — nothing Anki Miner mines yet (alpha 4 M1; P4.1's K67)?
    Its file's type as the window reads it (`path_utils.infer_source_type`: its stamped type, else its extension)."""
    from app.path_utils import infer_source_type
    if not item:
        return False
    return infer_source_type(item.get("rel_path") or "", declared=item.get("source_type")) in ("epub", "manga", "text")


# A4M1-3 (lean taken, PROVISIONAL): a title's types whose items are listened to — audio, no video (the window's
# `view_rows.MEDIA_WORD` "audio"). Never guessed (`library_store.media_type_guess`): you or hato named it
AUDIO_TYPES = ("podcast", "audiobook")


def waits_for(item, media=None):
    """What Anki Miner can't mine yet, this item (a `store.item` dict) being one — the one rule for Connect's jobs, the
    gaps and the rows -> "manga" (a manga part: M3, Sonic's), "books" (a book or a text, by its file's own type:
    `text_only`), "audio" (an audiobook's own
    item, `source_type` 'audio': Hon's H-7; an item of a title whose type is a podcast's or an audiobook's, `media`:
    alpha 4 A4M1-3), else None. Whether Anki Miner mines that
    kind now is `anki_miner.mines`'s. An audio title's episode with a video beside it is still mined: Connect sets one
    aside only while it finds no video for it (`runner.Steps.waiting_items`, review A2-1)."""
    if item and item.get("source_type") == "audio":     # an audiobook's own item (Hon, H-7), whatever its title's type
        return "audio"
    if is_manga(item):                                   # a manga part waits for its own card making (M3), never
        return "manga"                                  # mined as a plain text
    if text_only(item):
        return "books"
    return "audio" if item and media in AUDIO_TYPES else None


def audiobook_file(store, item_id):
    """Z-16 (Michi-AB A1, PROVISIONAL): what an audiobook's own item (Hon, H-7) is cut from -> None for any other item;
    else (its path, n): its audiobook's one file and 1 while its transcript is its text (Hon a6, `audiobooks.TEXT`);
    None and the number of files when it is several (one transcript's times span them: it can't be cut, A5); (None, 0)
    when no transcript is its text (none yet, H-8's question open, paired with its book: the book is the content). Its
    record names its files: it is never looked for beside anything (its origin is its own first file)."""
    from app import audiobooks
    with store._reading():
        rows = store._audiobook_rows(item_id)
    if not rows:
        return None
    ab = rows[0][2].get("audiobook") or {}
    files = [f for f in ab.get("files") or () if isinstance(f, str) and f]
    if audiobooks.transcript_use(ab) != audiobooks.TEXT:
        return None, 0
    return (files[0] if len(files) == 1 else None), len(files)


def audiobook_files(store):
    """Z-16 (A1): every audio file an audiobook the library knows holds (its records' `files`, normalised) — a
    subtitle named like one of them is that file's own (one subtitle per audio file). One read of the records."""
    with store._reading():
        rows = store._audiobook_rows()
    return {os.path.normcase(os.path.abspath(f)) for _k, _i, r in rows
            for f in (r.get("audiobook") or {}).get("files") or () if isinstance(f, str) and f}


def book_timing(epub):
    """Kura-AB5 (11-20 report): the timed text beside the book `epub` (`audiobooks.book_timings`' rule: `<book>.srt` or
    `<book>.ja.srt` beside it, no video of that name) — its path on this computer — or None (none there, the folder
    unread). The paired audiobook's own timing when Hon found none (`audiobook_of_book`'s `book_timing`); read where
    it is, never copied. Read only."""
    from app import audiobooks
    from app.connect import runner
    if not isinstance(epub, str) or not epub:
        return None
    folder = os.path.dirname(os.path.abspath(epub))
    try:
        names = os.listdir(folder)
    except OSError:
        return None
    videos = [n for n in names if n.lower().endswith(runner.VIDEO_EXTENSIONS) and not runner.mac_copy(n)]
    got = audiobooks.book_timings(sorted(n for n in names if n.lower().endswith(".srt")), [os.path.basename(epub)],
                                  videos)
    return os.path.join(folder, sorted(got)[0]) if got else None


def audiobook_of_book(store, epub):
    """Michi-AB Stage B: the audiobook Hon paired with the book `epub` (its record's `book`, sure or answered, naming
    that EPUB) -> {item_id, key (the pair's answer key: the line-up's), files (in order), title (the book's, as the
    pairing named it), lineup (the store's mark: `none` / `kept`, or None), timing (Kura-AB3: its transcript's copy,
    `rel` in the library's data folder, while Hon found it this book's — `audiobooks.TIMING` — else None), book_timing
    (Kura-AB5: with no `timing`, the book's own `.srt` beside its EPUB, `book_timing` — its path, else None), seconds
    (its length, as its tags or frames said, or None)}; None when
    no audiobook reads it (or its record holds no file). The book's ONE reading (`Store.audiobook_readings`,
    AB-VOLUMES): its volumes paired with it (上 + 下) as one audiobook of their files in volume order, its key the
    reading's; else the first such item when two do. One read of the records."""
    from app import library_store
    want = library_store.path_key(os.path.abspath(epub)) if epub else None
    if not want:
        return None
    got = store.audiobook_readings().get(want)
    if got is None or not [f for f in got[1].get("files") or () if isinstance(f, str) and f]:
        return None
    return paired_audiobook(got[0], got[1], epub)


def paired_audiobook(item_id, ab, epub):
    """`audiobook_of_book`'s answer for the audiobook record `ab` (item `item_id`) paired with the book `epub` — also
    for a reader holding `paired_parts`' records (the journey's ▶ and ⇄: `runner.own_lineup`), so both read it alike.
    The record and the book's folder (`book_timing`, only with no `timing`); never the store."""
    from app import audiobooks
    book = ab.get("book") if isinstance(ab.get("book"), dict) else {}
    files = [f for f in ab.get("files") or () if isinstance(f, str) and f]
    mark = ab.get("lineup") if isinstance(ab.get("lineup"), dict) else {}
    key = book.get("key")
    rel = (ab.get("transcript") or {}).get("rel") if audiobooks.transcript_use(ab) == audiobooks.TIMING else None
    return {"item_id": item_id, "key": key if isinstance(key, str) and key else None, "files": files,
            "title": book.get("title") or ab.get("title") or os.path.splitext(os.path.basename(epub))[0],
            "lineup": mark.get("status") if mark.get("key") == key else None,
            "timing": rel if isinstance(rel, str) and rel else None, "seconds": ab.get("seconds"),
            "book_timing": None if isinstance(rel, str) and rel else book_timing(epub)}


def paired_books(store):
    """Kura-AB3 A2: every book an audiobook is paired with (its record's `book`, sure or answered) -> [(the EPUB's
    path, the audiobook's item id, the EPUB's sha256 or None)], each EPUB once (its one reading's item, as
    `audiobook_of_book`: AB-VOLUMES' first volume). One read of the records, one of each book's parts."""
    out = []
    for item_id, ab in sorted(store.audiobook_readings().values(), key=lambda x: x[0]):
        epub = os.path.abspath(ab["book"]["epub"])
        out.append((epub, item_id, (book_of(store, epub) or {}).get("sha256")))
    return out


def paired_parts(store):
    """Kyou-PB: every item that is a part of a book an audiobook is paired with (`paired_books`' records: sure or
    answered) -> {item id: (the book's path — its EPUB, or a split book's joined `.txt` —, the audiobook's item id,
    its record)}. The parts by the store's one rule for the items an audiobook reads (`Store._audiobook_parts`: the
    EPUB's live parts `<epub>#<n>`, a split book's picked parts, else the part the pairing named) — a book held as
    chapters has no item at its EPUB's own path. Each book once: its one reading (`Store.audiobook_readings`, as
    `audiobook_of_book` — AB-VOLUMES: its volumes as one record). One read of the records, one of each paired book's
    parts: never a read an item; no audiobook, no second read."""
    out = {}
    with store._reading():
        readings = store.audiobook_readings(store._audiobook_rows())
        for item_id, ab in sorted(readings.values(), key=lambda x: x[0]):
            epub = os.path.abspath(ab["book"]["epub"])
            for part in store._audiobook_parts(ab["book"]) - {item_id, *(ab.get("items") or ())}:
                out.setdefault(part, (epub, item_id, ab))
    return out


def split_book(store, item_id, language):
    """Kura-TX B1 (PROVISIONAL): the joined `.txt` of the book 2.x split into `.txt` parts that the item is a part of
    (`Store.split_book`'s rule, then `join_book`) -> its path, or None. Holds the store only for its read: call
    `join_book` yourself where the store is held for other reads (`runner.Steps.reading`, review S3)."""
    return join_book(store.split_book(item_id), language)


def join_book(got, language):
    """Kura-TX B1: a split book (`Store.split_book`'s answer, or None) -> its joined `.txt`'s path: the parts' library
    copies in order, each read as a Generate reads it (`path_utils.read_text`), a line between, written in UTF-8 in
    Connect's folder (the app's own file: the learner's files and the library's copies are only read), with its sidecar
    (`<joined>.json`: each part's item, copy, size, time and sha256, and their key — the sha256 of the parts' sha256s
    in order). Made again only when a part's copy changed (its size or time), a part came or went, or the file is
    gone; each through a temporary file, removed when it fails. None when `got` is None, or a copy can't be read or the
    file written now (the part is mined as a text, as before)."""
    from app.path_utils import get_data_path, read_text
    if got is None:
        return None
    path = got["path"]
    side = os.path.splitext(path)[0] + ".json"
    data_dir = get_data_path(language)
    parts, tmp = [], None
    try:
        for item, rel in zip(got["parts"], got["rels"]):
            st = os.stat(os.path.join(data_dir, *rel.replace("\\", "/").split("/")))
            parts.append({"item": item, "rel": rel, "size": st.st_size, "mtime_ns": st.st_mtime_ns})
        try:
            with open(side, encoding="utf-8") as f:
                kept = json.load(f)
        except (OSError, ValueError):
            kept = None
        if isinstance(kept, dict) and os.path.isfile(path) and \
                [{k: p.get(k) for k in ("item", "rel", "size", "mtime_ns")} for p in kept.get("parts") or ()] == parts:
            return path
        texts = []
        for p in parts:
            copy = os.path.join(data_dir, *p["rel"].replace("\\", "/").split("/"))
            with open(copy, "rb") as f:
                p["sha256"] = hashlib.sha256(f.read()).hexdigest()
            texts.append(read_text(copy, language).replace("\r\n", "\n").rstrip("\n"))
        key = hashlib.sha256("\n".join(p["sha256"] for p in parts).encode("ascii")).hexdigest()
        os.makedirs(os.path.dirname(path), exist_ok=True)
        for name, body in ((path, "\n".join(texts) + "\n"),
                           (side, json.dumps({"id": got["id"], "title": got["title"], "parts": parts, "sha256": key},
                                             ensure_ascii=False, indent=1, sort_keys=True))):
            tmp = f"{name}.{os.getpid()}.tmp"
            with open(tmp, "w", encoding="utf-8", newline="\n") as f:
                f.write(body)
            os.replace(tmp, name)
            tmp = None
    except (OSError, UnicodeError) as e:
        log.info("Connect: a split book's parts couldn't be joined now (%s): %s", got.get("title"), e)
        if tmp is not None:
            try:
                os.remove(tmp)                  # (Anki Miner holding the joined file: review N4)
            except OSError:
                pass
        return None
    return path


def book_of(store, epub):
    """Kura-AB2: the book `epub` as the library holds it -> {item (its first part's id: the one the book's question is
    asked by, so every part asks the same one), sha256 (the EPUB's, from its parts' records: the answer survives a
    move), title (its title's — its file's when the title holds another book too, `Store.library_books`' rule)}; None
    when no live part of it is in the library. One range read of the pairings. Kura-TX: a split book's joined `.txt`
    (`split_book`) — its first part and its title; no sha256 (review S1: its answers are kept by its path, which an
    edited part never moves — a learner's numbered notes, answered once, stay answered)."""
    from app import library_store
    if not epub:
        return None
    joined = store.joined_book(epub)
    if joined is not None:
        return {"item": joined["parts"][0], "sha256": None, "title": joined["title"]}
    lo = library_store.SOURCE_KEY + library_store.path_key(os.path.abspath(epub)) + "#"
    with store._reading():
        rows = store.conn.execute(
            f"SELECT p.item_id, p.pairing FROM pairings p JOIN items i ON i.id = p.item_id WHERE p.content_key >= ? "
            f"AND p.content_key < ? AND {library_store._LIVE_ORIGIN} ORDER BY p.item_id", (lo, lo[:-1] + "$")).fetchall()
        if not rows:
            return None
        title = store.conn.execute("SELECT w.title, w.id FROM items i JOIN works w ON w.id = i.work_id WHERE i.id = ?",
                                   (rows[0][0],)).fetchone()
        if title and store.conn.execute(
                f"SELECT 1 FROM pairings p JOIN items i ON i.id = p.item_id WHERE i.work_id = ? AND "
                f"{library_store._LIVE_ORIGIN} AND instr(p.content_key, '#') > 0 AND NOT (p.content_key >= ? AND "
                f"p.content_key < ?) AND lower(p.content_key) LIKE '%.epub#%' LIMIT 1",
                (title[1], lo, lo[:-1] + "$")).fetchone():
            title = None                        # two books in one title: this one named by its file
    try:
        sha = json.loads(rows[0][1]).get("sha256")
    except (ValueError, AttributeError):
        sha = None
    return {"item": rows[0][0], "sha256": sha if isinstance(sha, str) and sha else None,
            "title": (title[0] if title else None) or os.path.splitext(os.path.basename(epub))[0]}


def book_parts(store, epub):
    """{item id: chapter record} of every part of `epub` the store holds (its live origins `<epub>#<n>`, Hon's
    `chapter` key: `connect.reading.place`); a part from before the record (no `chapter`) is left out. One range read
    of the pairings, the store's own key order. A split book's joined `.txt` (Kura-TX): {} — no chapters, its cards
    stay on the part they were picked from."""
    from app import library_store
    if store.joined_book(epub) is not None:
        return {}
    lo = library_store.SOURCE_KEY + library_store.path_key(os.path.abspath(epub)) + "#"
    out = {}
    with store._reading():
        rows = store.conn.execute(
            f"SELECT p.item_id, p.pairing FROM pairings p WHERE p.content_key >= ? AND p.content_key < ? AND "
            f"{library_store._LIVE_ORIGIN}", (lo, lo[:-1] + "$")).fetchall()
    for item_id, text in rows:
        try:
            record = json.loads(text).get("chapter")
        except (ValueError, AttributeError):
            continue
        if isinstance(record, dict):
            out[item_id] = record
    return out


def media_of(store, item):
    """The type you (or hato) gave the title an item (a `store.item` dict) belongs to, or None — the stored column
    alone: a guess is never a podcast's or an audiobook's (`media_type_guess`), so `waits_for` reads the same at one
    row's read (review A2-11)."""
    work = (item or {}).get("work_id")
    if work is None:
        return None
    row = store.conn.execute("SELECT media_type FROM works WHERE id = ?", (work,)).fetchone()
    return row[0] if row else None


def ahead(store):
    """[item ids] still ahead of you, in the order you'll meet them: the top 20 (`mine_line`), then the rest of
    Current (NOW, then Soon) and Goal in the store's order, each available on disk and counting (`counting`) — never
    Finished, never New arrivals (not placed). The study order's *As I'll meet it* for Connect's cap (Kantan-MO; the
    walk the level raise used before 3.0.18)."""
    line = mine_line(store)
    seen, out = set(line), list(line)
    with store._reading():
        for tier in ("now", "soon", "goal"):
            for item_id in counting(store, tier):
                if item_id not in seen:
                    seen.add(item_id)
                    out.append(item_id)
    return out


def counting(store, tier):
    """[item ids] of `tier` in the store's order, available on disk, that count — W-1's one rule
    (`library_store.counts_sql` with the library's `keep_watched`): a watched one while it's off has nothing left to
    mine, as the mine line itself (`Store._mine_ids`)."""
    from app import library_store
    with store._reading():
        rule = library_store.counts_sql(store._keep_watched())
        return [r[0] for r in store.conn.execute(
            f"SELECT id FROM items WHERE tier = ? AND availability = 'available' AND {rule} ORDER BY ord, id",
            (tier,))]


def counts(store, item):
    """Does this item (a `store.item` dict) count (W-1's `library_store.counts`, the library's `keep_watched`)?"""
    from app import library_store
    return library_store.counts(item.get("tier"), item.get("watched"), store._keep_watched())


def log_seq(store):
    """The placement log's last id (a reader caught up to it has read everything)."""
    with store._reading():
        return store._log_seq()


def mined_at(store, item_id):
    item = store.item(item_id)
    return None if item is None else item.get("mined_at")


def show_title(store, item_id):
    """The title of the show (its work) an item belongs to, or None (laptop round 8 #50: the cards' show tags)."""
    with store._reading():
        row = store.conn.execute("SELECT w.title FROM items i JOIN works w ON w.id = i.work_id WHERE i.id = ?",
                                 (item_id,)).fetchone()
    return row[0] if row and row[0] else None


def source(store, item_id):
    """TAGS-118: (the show's name, its place) a card cut from item `item_id` names in its source tags
    (`runfile.card_tags`): its work's title (`show_title`), else its file's name; the place as `part_of` gives it
    (None: a book, a channel's video, a special) — or None when the store has no such item (no tag, never a wrong one).
    Decision 15's rule (Swap's first-episode tag, FS-1), now one for mining, Swap and the rename."""
    item = store.item(int(item_id))
    if item is None:
        return None
    rel = item.get("rel_path")
    name = show_title(store, int(item_id)) or os.path.splitext(os.path.basename(str(rel or "")))[0]
    return name, part_of(store, int(item_id), rel)


# a download site's own words in a file's name, `(z-library.sk, 1lib.sk, …`, and all after them: no part of a title
_SITE = re.compile(r"\s*[(\[（【]\s*(?:www\.)?[\w-]+\.(?:sk|org|com|net|rs|is|to|cc|io|se|li)\b.*$", re.I | re.S)


def book_part(store, item_id):
    """What a message calls a book's part -> *Title · Part 40* (its title alone when it names no part), or None for any
    other item. The work's title, never the file's raw name; the part its record's (`<epub>#40`), else its file's own
    number (a book split into texts)."""
    item = store.item(int(item_id))
    if item is None or waits_for(item) != "books":
        return None
    rel = str(item.get("rel_path") or "")
    title = show_title(store, int(item_id)) or os.path.splitext(os.path.basename(rel))[0]
    title = _SITE.sub("", title).strip() or title
    origin = re.search(r"\.(?:epub|mokuro)#(\d+)$", str((pairing_of(store, int(item_id)) or {}).get("origin") or ""), re.I)
    number = int(origin.group(1)) if origin else (part_of(store, int(item_id), rel) or (None, None))[1]
    return f"{title} · Part {number:g}" if number is not None else title


def part_of(store, item_id, rel_path):
    """Michi-EO: an item's place in its show, (season, episode), or None (it names none: a channel's single video, a
    special). Its record's (hato's, the browser's `show`; none named is the first season), else its file's name as
    the one reading reads it (`episode_names.identity`, its folder giving a season: `Season 01/…`) — a folder's K4
    number first."""
    from app import episode_names, library_store
    record = store._show_record(item_id) or {}
    found = library_store._episode(record)
    if found is not None:
        return found if found[1] == found[1] else None          # (a NaN a record wrote is no place)
    rel = str(rel_path or "")
    folder = rel.rsplit("/", 2)[-2] if rel.count("/") >= 1 else None
    name = episode_names.identity(rel, folder_name=folder)
    number = record.get("episode") if record.get("producer") == library_store.SOURCE_PRODUCER else None
    if isinstance(number, bool) or not isinstance(number, (int, float)):
        number = name.episode
    if number is None or name.special or number != number:
        return None
    return (name.season if isinstance(name.season, int) else 1, number)


def _show_of(title):
    """Michi-EO: a title's show, as one key — `episode_names.show_key` of the title without a season written at its end
    (`Show S2`, `Show 2nd Season`: the store keeps a record's other season as another title, `_work_by_record`); ""
    when no letter or digit is left."""
    from app import episode_names
    return episode_names.show_key(episode_names._season(str(title or ""))[0])


def parts_before(store, item_id, cache=None):
    """Michi-EO (Sonic 2026-11-17: a show is one unit): the parts of `item_id`'s show before it — the items in Current
    (NOW, Soon) of its title and of its show's other seasons' titles (`_show_of`) that count, are there and aren't
    mined, whose `part_of` comes before its own (an earlier season is an earlier part) -> [item ids], the first part
    first. [] when the item isn't one of them or names no part (a title with no episode numbers keeps Current's
    order). `cache` ({"works": {work id: show}, ("show", show): {item id: part}}): every title read once a look,
    however many parts are queued in it."""
    from app import library_store
    cache = {} if cache is None else cache
    with store._reading():
        row = store.conn.execute("SELECT i.work_id, w.title FROM items i LEFT JOIN works w ON w.id = i.work_id "
                                 "WHERE i.id = ?", (item_id,)).fetchone()
        if row is None or row[0] is None:
            return []
        key = _show_of(row[1])
        show = ("show", key or row[0])                      # (no letter left: its own title alone)
        if show not in cache:
            if "works" not in cache:
                cache["works"] = {w: _show_of(t) for w, t in store.conn.execute("SELECT id, title FROM works")}
            works = [w for w, s in cache["works"].items() if key and s == key] or [row[0]]
            rule = library_store.counts_sql(store._keep_watched())
            cache[show] = {i: part_of(store, i, rel) for i, rel in store.conn.execute(
                f"SELECT id, rel_path FROM items WHERE work_id IN ({','.join('?' * len(works))}) AND "
                f"tier IN ('now', 'soon') AND availability = 'available' AND mined_at IS NULL AND {rule}", works)}
    parts = cache[show]
    mine = parts.get(item_id)
    if mine is None:
        return []
    return [i for p, i in sorted((p, i) for i, p in parts.items() if p is not None and p < mine)]


def made_words_all(store):
    """Every word Connect has made a card for in this language's library, whatever the episode (N15, the store's
    `made_words`, keyed by the lemma; G1.3-4: a word made once is never made again automatically, even when its card
    was deleted) — empty while the table holds nothing (2.x: written from P2.4 on). Never a word whose card the
    learner corrected to a longer one (`edited_away`: 棘's card, now 毒棘's)."""
    if not store.conn.execute("SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'made_words'").fetchone():
        return set()
    return {row[0] for row in store.conn.execute("SELECT DISTINCT word FROM made_words")} - edited_away(store)


def edited_away(store):
    """`deleted.edited_away`: the made words with no card left, each corrected to a longer word -> a set
    (none without a store)."""
    if store is None:
        return set()
    if not store.conn.execute("SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'made_words'").fetchone():
        return set()
    from app.connect import deleted
    return deleted.edited_away(store)


def made_items_all(store):
    """`made_words_all` with where each was made -> {lemma: {item id, …}} (NOTHING-WHY: a word of an episode carded
    from another one says which), one read."""
    if not store.conn.execute("SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'made_words'").fetchone():
        return {}
    out = {}
    for word, item_id in store.conn.execute("SELECT word, item_id FROM made_words"):
        out.setdefault(word, set()).add(item_id)
    for word in edited_away(store):
        out.pop(word, None)
    return out


def pairings(store):
    """{item_id: [record, …]} for every paired item (the record as hato wrote it)."""
    out = {}
    for item_id, text in store.conn.execute("SELECT item_id, pairing FROM pairings"):
        try:
            out.setdefault(item_id, []).append(json.loads(text))
        except ValueError:
            continue
    return out


ShowVideos = namedtuple("ShowVideos", "title known items")
#   #809: a show's title, the videos its episodes' records name, and its episodes' item ids (the ones it answers for)


def show_videos(store, item_id):
    """#809: `ShowVideos(title, known, items)` for item `item_id`'s show (its work) — every pairing record of its
    episodes with a `video_path` (hato's, a *Link…*, a source folder's video beside): the folders a show's videos are
    known to be in. Two reads through the store's indexes (`items_work`, `pairings_item`). ("", (), ()) when the store
    has no such item."""
    with store._reading():
        row = store.conn.execute("SELECT w.title, i.work_id FROM items i LEFT JOIN works w ON w.id = i.work_id "
                                 "WHERE i.id = ?", (item_id,)).fetchone()
        if row is None or row[1] is None:
            return ShowVideos("", (), ())
        items, paths = [], []
        for i, p in store.conn.execute(
                "SELECT i.id, CASE WHEN json_valid(p.pairing) THEN json_extract(p.pairing, '$.video_path') END "
                "FROM items i LEFT JOIN pairings p ON p.item_id = i.id WHERE i.work_id = ?", (row[1],)):
            items.append(i)
            if isinstance(p, str) and p and os.path.isabs(p):
                paths.append(p)
    return ShowVideos(row[0] or "", tuple(dict.fromkeys(paths)), tuple(dict.fromkeys(items)))


def pairing_of(store, item_id):
    """The item's newest pairing record (hato's, as written), or None. A source folder's origin row (`src:…`, SRC B1)
    only when the item has no other — it never shadows hato's video path, ids and episode numbers — and read without
    the origin's size, time and sha256, which a re-copy rewrites: the pairing's version (`fit_check.version`) stays.
    Among origin rows, one naming a video first, then the oldest: an origin attached later (a moved original, the same
    bytes found again) never drops the video nor moves the version — but an origin whose original moved (D5: its
    record marked `moved_to`, `library_store._MOVED_ROW`) after every live one: the episode is read where it is now
    (its pairing's version moves once, so its fit is checked once at the new place). Never another version of the
    item's episode (LM1b: an origin flagged `version`, `library_store._VERSION_ROW`)."""
    from app import library_store
    origin = library_store._ORIGIN_ROW
    video_last = (f"CASE WHEN {origin} AND json_valid(p.pairing) THEN json_extract(p.pairing, '$.video_path') IS NULL "
                  "ELSE 1 END")
    row = store.conn.execute(f"SELECT content_key, pairing FROM pairings p WHERE item_id = ? AND NOT "
                             f"{library_store._VERSION_ROW} ORDER BY {origin}, {library_store._MOVED_ROW}, "
                             f"{video_last}, CASE WHEN {origin} THEN 0 ELSE paired_at END DESC, "
                             f"CASE WHEN {origin} THEN 0 ELSE rowid END DESC, paired_at, rowid LIMIT 1",
                             (item_id,)).fetchone()
    try:
        record = json.loads(row[1]) if row else None
    except ValueError:
        return None
    if isinstance(record, dict) and row[0].startswith(library_store.SOURCE_KEY):
        record = {k: v for k, v in record.items() if k not in library_store.SOURCE_STATS}
    return record


def heard(store, item_id):
    """Hato-SP: is one of the item's live origins — its own files, never another version of its episode (LM1b) nor
    one whose original moved (D5) — a subtitle whose name says it was made from its video's audio
    (`<video>.ja.from-audio.srt`, `episode_names.from_audio`)? hato's *Subtitles from the audio* writes that name, as
    Surasura's own copy beside a video does. An item waiting on its video and filled by such a file later keeps the
    video's origin row beside the subtitle's: every live origin is read, never only the one `pairing_of` returns."""
    from app import library_store
    from app.episode_names import from_audio
    rows = store.conn.execute(f"SELECT pairing FROM pairings p WHERE item_id = ? AND {library_store._ORIGIN_ROW} AND "
                              f"NOT {library_store._VERSION_ROW} AND NOT {library_store._MOVED_ROW}", (item_id,))
    for (text,) in rows:
        try:
            origin = json.loads(text).get("origin")
        except (ValueError, AttributeError):
            continue
        if isinstance(origin, str) and from_audio(origin):
            return True
    return False


# D5 / MV-2 (PROVISIONAL): what the store knows of an episode's move, read beside its pairing — the store's alone, no
# disk (`runner.moved_video` / `runner.video_left` look at the disk after, outside the store's reads). `root`: the path
# of the source folder its origin was read from (its record's `root`), None for any other record; `was`: (path, size)
# of each video its origins marked `moved_to` named (size None when unrecorded), the newest origin first — a mark is never trusted alone (Kura's MV-A5: the same
# bytes found elsewhere while the original was only briefly away), so while the live record's video is gone, one
# still on disk there is the episode's
Moved = namedtuple("Moved", "root was")
NOT_MOVED = Moved(None, ())


def moved_of(store, item_id, record, roots=None):
    """The item's `Moved` (above) for its pairing `record` (`pairing_of`'s). `roots` ({source id: its path}, a caller's
    own across many items: ▶'s looks): the sources read once, the first time a record names one."""
    from app import library_store
    root = None
    if isinstance(record, dict) and record.get("producer") == library_store.SOURCE_PRODUCER and \
            record.get("root") is not None:
        roots = {} if roots is None else roots
        if not roots:
            roots.update((s["id"], s["path"]) for s in store.sources(all=True, counts=False))
            roots.setdefault(None, None)            # (read: never again for a library with no sources)
        root = roots.get(record["root"])
    was = moved_videos(store, item_id)
    return Moved(root, was) if root or was else NOT_MOVED


def moved_videos(store, item_id):
    """`Moved.was` alone (no sources read): what Connect's video lookup needs (`runner.Steps.video`)."""
    from app import library_store
    was = []
    marked = (f"SELECT pairing FROM pairings p WHERE item_id = ? AND {library_store._ORIGIN_ROW} AND "
              f"{library_store._MOVED_ROW} AND NOT {library_store._VERSION_ROW} ORDER BY rowid DESC")
    for (text,) in store.conn.execute(marked, (item_id,)):
        try:
            record = json.loads(text)
            path, size = record.get("video_path"), record.get("video_size")
        except (ValueError, AttributeError):        # a malformed record, or one that isn't an object: no video
            continue
        if isinstance(path, str) and path and path not in [p for p, _s in was]:
            was.append((path, size if isinstance(size, int) and size > 0 else None))
    return tuple(was)


# --------------------------------------------------------------------------- #
# P4.1 row 4.1.3: asked mining (C2 — *Mine now*, *Mine this*, *Mine it too* are all the store's `ask_mining`)
# --------------------------------------------------------------------------- #
def asks(store):
    """{item_id: (mine_asked, mined_at)} of every item with an ask, read-only (`store.conn`, as `pairings`)."""
    return asks_in(store.conn)


def asks_in(conn):
    """`asks` on any connection to the store (the window's look opens it read-only), or None when it can't be read
    (locked, damaged, a store before the column): unknown, never "no asks" — read as none, every asked job would be
    dropped as undone (adversary AD-6)."""
    import sqlite3
    try:
        rows = conn.execute("SELECT id, mine_asked, mined_at FROM items WHERE mine_asked IS NOT NULL").fetchall()
    except sqlite3.Error:
        return None
    return {item_id: (asked_at, mined) for item_id, asked_at, mined in rows}


def unanswered(found):
    """[(item_id, asked_at)] of `asks` no receipt answers (the item's `mined_at` older than the ask, or none: C3 —
    a receipt at or after the ask answers it), the newest ask first."""
    from app.connect.ledger import stamp_key
    out = [(i, a) for i, (a, mined) in (found or {}).items() if mined is None or stamp_key(mined) < stamp_key(a)]
    return sorted(out, key=lambda p: (stamp_key(p[1]), p[0]), reverse=True)


def asked(store):
    """[(item_id, asked_at)]: the asks with no receipt newer than them, the newest first (RUNBOOK 4.1.3)."""
    return unanswered(asks(store))


def made_notes(store):
    """{note id: the list's word Connect made that note's card for}, over every item — alpha 4 M3: the row a card
    Connect made belongs on, whatever its front reads as (ヒトリ's card, mined as ひとり). The store's record read
    once, by the shelf's reader (`shelf.made_notes`); empty while it holds nothing."""
    from app.connect import shelf
    with store._reading():
        return {note: word for note, (_item, word) in shelf.made_notes(store).items() if word}


def made_notes_of(language):
    """`made_notes` of `language`'s library, read-only (Junban's placement and the report's "In Anki" label, one
    reader) — {} with no store or on any error: both then place every card by its word, as before."""
    try:
        from app import library_store
        from app.path_utils import get_data_path, get_user_files_path
        store = library_store.open_store(language, get_data_path(language), get_user_files_path(language),
                                         role="reader")
        if store is None:
            return {}
        with store:
            return made_notes(store)
    except Exception:
        return {}


def made_fingerprint(language):
    """F-6: what the report's "In Anki" label reads of Connect's record (`made_notes_of`), in short — [rows, the last
    made, the note ids' length] of `language`'s `made_words`; None with no store or no record (never raises). Its part
    of the render signature: a card Connect made, or one whose card was deleted, re-renders the report."""
    try:
        from app import library_store
        from app.path_utils import get_data_path, get_user_files_path
        store = library_store.open_store(language, get_data_path(language), get_user_files_path(language),
                                         role="reader")
        if store is None:
            return None
        with store:
            with store._reading():
                if not store.conn.execute("SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'made_words'"
                                          ).fetchone():
                    return None
                rows, last, ids = store.conn.execute("SELECT COUNT(*), MAX(made_at), TOTAL(LENGTH(note_ids)) "
                                                     "FROM made_words").fetchone()
        return [rows, last, ids] if rows else None
    except Exception:
        return None


def made_words_for(store, job):
    """The words a job's pick counts as made (never sent): every word Connect ever made (G1.3-4) — but for a job an
    ask made (*Mine this*, *Mine it too*, kind `asked`), only the words whose card the store still holds a note for:
    a word whose card you deleted is made again only when you ask (N15; *Mine now* moves a job first and makes
    nothing again, IK S1)."""
    from app.connect.ledger import ASKED
    if (job or {}).get("kind") != ASKED:
        return made_words_all(store)
    if not store.conn.execute("SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'made_words'").fetchone():
        return set()
    return {row[0] for row in store.conn.execute("SELECT DISTINCT word FROM made_words WHERE note_ids NOT IN "
                                                 "('[]', '')")} - edited_away(store)


def store_id(store):
    """The store's identity (a new one when the library is set up again): a job is kept with it (P2.1 adversary
    #12)."""
    return store.meta().get("store_id")


# --------------------------------------------------------------------------- #
# P2.4: Connect's one store write per batch (S-R-6, G1.1-10)
# --------------------------------------------------------------------------- #
def record_batch(store, item_id, made, mined_at, batch=None, moved=()):
    """A batch's receipt (N8, `mined_at`) and its made-words record (N15: `{word: [note id, …]}`) in **one short
    write**, as role `connect`'s command: the made-words table made inside the write before its rows (Kura's N15 note:
    `ADDED_TABLES_SQL`, no schema step), then the receipt joins the same transaction. A word recorded again gains its
    new note ids (G1.3-4: never made again automatically, whatever became of its card). Raises the store's `StoreBusy`
    when the window holds the write lock past the store's 5 s (the caller tries again later), `StoreReadOnly` when it
    can't be written. A word written moves `state_version` (P2.4 row 11, L3.3: a level job's batch has no receipt to
    move it, and the copy and the window read the step); a word whose note ids are all recorded already is not
    written again, and a level job's batch with nothing new takes no write at all (S19). The store rings its bell
    after the commit (L3.2, `_writing`): nothing to ring here. `moved` (FS-1, the full Swap): notes whose sentence is
    now this item's line (a card rewritten in place) — taken out of every other item's made words in the same write,
    each row kept (its word stays made, G1.3-4; no receipt changes): one note, one item. A row that gains only moved
    notes keeps its `made_at` (no card was made: an Undo's move back never dates the word to now)."""
    from app import library_store
    moved = {int(n) for n in moved or ()}
    if mined_at is None and not moved and _recorded(store, item_id, made):
        return                                  # a level job's batch with nothing new: no write lock taken (S19)
    at = mined_at or library_store._now()
    with store._command("receipt", by=READER) as cmd:
        for sql in library_store.ADDED_TABLES_SQL:
            store.conn.execute(sql)
        for word, note_ids in (made or {}).items():
            row = store.conn.execute("SELECT note_ids, made_at FROM made_words WHERE item_id = ? AND word = ?",
                                     (item_id, word)).fetchone()
            had = list(json.loads(row[0])) if row else []
            ids = had + [n for n in note_ids if n not in had]
            if row is not None and ids == had:
                continue                        # nothing new for this word: its row as it is
            when = row[1] if row is not None and row[1] and {int(n) for n in ids if n not in had} <= moved else at
            store.conn.execute("INSERT OR REPLACE INTO made_words (item_id, word, note_ids, made_at, batch) "
                               "VALUES (?, ?, ?, ?, ?)", (item_id, word, json.dumps(ids), when, batch))
            cmd.touch()
        if moved:
            for other, word, ids in store.conn.execute("SELECT item_id, word, note_ids FROM made_words WHERE item_id "
                                                       "!= ?", (item_id,)).fetchall():
                had = library_store._json_list(ids)
                left = [n for n in had if not (str(n).lstrip("-").isdigit() and int(n) in moved)]
                if left != had:
                    store.conn.execute("UPDATE made_words SET note_ids = ? WHERE item_id = ? AND word = ?",
                                       (json.dumps(left), other, word))
                    cmd.touch()
        if mined_at is not None:                # a level job's batch keeps the item's first receipt
            store.receipt(item_id, mined_at)


def _recorded(store, item_id, made):
    """Is every word of `made` recorded for the item with all its note ids already (nothing to write)? Read outside
    the write lock (adversary L3.3 wiring #6)."""
    if not made:
        return True
    if not store.conn.execute("SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'made_words'").fetchone():
        return False
    with store._reading():
        for word, note_ids in made.items():
            row = store.conn.execute("SELECT note_ids FROM made_words WHERE item_id = ? AND word = ?",
                                     (item_id, word)).fetchone()
            if row is None or any(n not in json.loads(row[0]) for n in note_ids):
                return False
    return True


# --------------------------------------------------------------------------- #
# P2.4 Part B: cards deleted in Anki (Sonic, *restart, the backlog's size*)
# --------------------------------------------------------------------------- #
def note_ids(store):
    """Every note id the store holds: the learner's own (`anki_links`, from the known-words sync and the window) and
    Connect's (`made_words`) -> a set."""
    out = {row[0] for row in store.conn.execute("SELECT DISTINCT note_id FROM anki_links")}
    if store.conn.execute("SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'made_words'").fetchone():
        for (ids,) in store.conn.execute("SELECT note_ids FROM made_words"):
            try:
                out.update(int(n) for n in json.loads(ids))
            except (ValueError, TypeError):
                continue
    return out


def notes_gone(store, gone):
    """Tell the store these notes are gone from Anki: it takes them out of what reads *in Anki* (`anki_links`, the
    note ids in `made_words`, 3.0's `made_lines`) and keeps the made word (G1.3-4: never made again unless you ask).
    The store's half is Kura's (`Store.notes_gone`, L3.3, P2.4 row 2.4.14) -> the note ids it took out (nothing gone:
    the store isn't asked)."""
    if not gone:
        return []
    return store.notes_gone(sorted(gone), by=READER)


def unmake(store, item_id, note_ids, words=(), one_by_one=()):
    """*Undo this batch* (P2.5 row 2.5.5, ✅ P2.5-1): the undone notes out of the item's made words, in one short write
    as role `connect`'s command — a word left with no note is free again (its row goes: Connect may make it again),
    and so is one of `words` (the undone notes' words) whose row the deleted-card check already emptied; the item's
    receipt cleared when none of its made words is left -> the words freed. Nothing to change → nothing written
    (S19). `one_by_one` (MINED-BY-PRESS): notes that are no mining of the item (⇄, *Add now*): left alone, they keep
    no receipt."""
    from app import library_store
    gone = {int(n) for n in note_ids or ()}
    undone = set(words or ())
    if not gone or not store.conn.execute("SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'made_words'"
                                          ).fetchone():
        return []

    def changes():
        out = {}
        for word, ids in store.conn.execute("SELECT word, note_ids FROM made_words WHERE item_id = ?", (item_id,)):
            try:
                had = [int(n) for n in json.loads(ids)]
            except (ValueError, TypeError):
                continue
            left = [n for n in had if n not in gone]
            if left != had or (not left and word in undone):
                out[word] = left
        return out

    with store._reading():
        if not changes():                   # nothing to change: no write lock taken (S19)
            return []
    with store._command("receipt", by=READER) as cmd:
        changed = changes()                 # read again under the write lock: a write meanwhile is never undone
        if not changed:
            return []
        for word, left in changed.items():
            if left:
                store.conn.execute("UPDATE made_words SET note_ids = ? WHERE item_id = ? AND word = ?",
                                   (json.dumps(left), item_id, word))
            else:
                store.conn.execute("DELETE FROM made_words WHERE item_id = ? AND word = ?", (item_id, word))
        cmd.touch()
        # the receipt goes once none of the item's cards is left in Anki (a word you deleted by hand keeps its
        # empty row — never made again, G1.3-4 — and holds nothing of the item in Anki)
        left = {int(n) for (ids,) in store.conn.execute("SELECT note_ids FROM made_words WHERE item_id = ?", (item_id,))
                for n in library_store._json_list(ids)}
        if left <= set(one_by_one):
            store.receipt(item_id, None)
    return sorted(w for w, left in changed.items() if not left)


def made_rows(store, note_ids):
    """Tidy's backup of the library's record of `note_ids` (Kyou-SH2), read only -> {"words": [[item, word, note ids,
    made_at, batch], …] (every made-words row holding one of them, whole), "receipts": {item: mined_at} (those rows'
    items), "lines": [[note id, item, start_ms, end_ms, line_fp, made_at], …]} — what `remake` puts back."""
    wanted = {int(n) for n in note_ids or ()}
    out = {"words": [], "receipts": {}, "lines": []}
    if not wanted or not store._has_table("made_words"):
        return out
    with store._reading():
        for item_id, word, ids, made_at, batch in store.conn.execute(
                "SELECT item_id, word, note_ids, made_at, batch FROM made_words"):
            try:
                held = [int(n) for n in json.loads(ids)]
            except (ValueError, TypeError):
                continue
            if wanted & set(held):
                out["words"].append([item_id, word, held, made_at, batch])
        for item_id in sorted({r[0] for r in out["words"]}):
            row = store.conn.execute("SELECT mined_at FROM items WHERE id = ?", (item_id,)).fetchone()
            out["receipts"][str(item_id)] = row[0] if row else None
        if store._has_table("made_lines"):
            marks = sorted(wanted)
            for at in range(0, len(marks), 500):
                chunk = marks[at:at + 500]
                out["lines"] += [list(r) for r in store.conn.execute(
                    "SELECT note_id, item_id, start_ms, end_ms, line_fp, made_at FROM made_lines WHERE note_id IN "
                    f"({','.join('?' * len(chunk))})", chunk)]
    return out


def word_notes(store, words):
    """Tidy's Undo (Kyou-SH3, F5): the notes the made-words record holds now for each of `words`, whatever the
    episode, read only -> {word: [note id, …]} (a word with no row: absent)."""
    wanted = set(words or ())
    out = {}
    if not wanted or not store._has_table("made_words"):
        return out
    with store._reading():
        for word, ids in store.conn.execute("SELECT word, note_ids FROM made_words"):
            if word not in wanted:
                continue
            try:
                out.setdefault(word, []).extend(int(n) for n in json.loads(ids))
            except (ValueError, TypeError):
                continue
    return out


def remake(store, made, id_map):
    """Tidy's Undo (Kyou-SH2): `made_rows`' record put back for the notes in Anki again (`id_map` {old note id: its id
    now}), in one short write as role `connect`'s command — each made-words row gains those notes again (a row gone is
    written back as it was, made again meanwhile it keeps its own notes too), a receipt the tidy cleared comes back,
    the notes' lines too. Nothing to change → nothing written (S19)."""
    from app import library_store
    back = {int(k): int(v) for k, v in (id_map or {}).items()}
    if not back:
        return
    with store._command("receipt", by=READER) as cmd:
        for sql in library_store.ADDED_TABLES_SQL:
            store.conn.execute(sql)
        for item_id, word, ids, made_at, batch in made.get("words") or ():
            mine = [back[int(n)] for n in ids if int(n) in back]
            if not mine:
                continue
            row = store.conn.execute("SELECT note_ids FROM made_words WHERE item_id = ? AND word = ?",
                                     (item_id, word)).fetchone()
            if row is None:
                store.conn.execute("INSERT INTO made_words (item_id, word, note_ids, made_at, batch) VALUES "
                                   "(?, ?, ?, ?, ?)", (item_id, word, json.dumps(mine), made_at, batch))
            else:
                had = [int(n) for n in json.loads(row[0] or "[]")]
                ids_now = had + [n for n in mine if n not in had]
                if ids_now == had:
                    continue
                store.conn.execute("UPDATE made_words SET note_ids = ? WHERE item_id = ? AND word = ?",
                                   (json.dumps(ids_now), item_id, word))
            cmd.touch()
        for item_id, mined_at in (made.get("receipts") or {}).items():
            row = store.conn.execute("SELECT mined_at FROM items WHERE id = ?", (int(item_id),)).fetchone()
            if mined_at and row is not None and row[0] is None:
                store.receipt(int(item_id), mined_at)
        if store._has_table("made_lines"):
            for note_id, item_id, start_ms, end_ms, line_fp, made_at in made.get("lines") or ():
                if int(note_id) in back:
                    store.conn.execute("INSERT OR IGNORE INTO made_lines (note_id, item_id, start_ms, end_ms, line_fp, "
                                       "made_at) VALUES (?, ?, ?, ?, ?, ?)",
                                       (back[int(note_id)], item_id, start_ms, end_ms, line_fp, made_at))


def place(store, item_id, tier, before_id=None, after_id=None, source="user", explicit=None, exact=False):
    """Move one item (a drag), its events logged as `source`'s (explicit as the store's `move` decides, unless
    `explicit` says). Returns the store's Change, or None for a no-op. A place named exactly (`exact`: a program's
    `place --position`, `--position 1` the very top) or by an anchor is exactly that place; else (`place --to current`
    with no position) an episode joins its show in episode order (`Store._into_show`, Kura-EO). A placing rule's
    target is the store's `place_by_rule` (Kura-SO)."""
    return store.move([item_id], tier, before_id=before_id, after_id=after_id, by=source, explicit=explicit,
                      in_order=not exact and before_id is None and after_id is None)


def finish(store, item_id, source="user", explicit=None):
    """Move one item to *Finished* (the store's `graduated` tier), its event logged as `source`'s. Never touches known
    words or Anki: the store's `set_tier` moves no file and writes nothing else (✅ Q2-5, Q2-6)."""
    return store.set_tier([item_id], "graduated", by=source, explicit=explicit)
