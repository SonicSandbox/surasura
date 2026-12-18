"""Covers from disk (W3.2 S5; the window's spec 01 §1.3 rows 1 and 3, C6; RUNBOOK §1's *Covers* row, §5a IK-7, N4, N5):
a title's art found where its files are, recorded through the window's writer (`moves.Writer.set_cover`) — never the
store on the window's thread, never a network call. Qt-free, Tk-free, pandas-free (the import guard); nothing here
decodes an image for the screen (Q6 does, off the window's thread).

- **`scan(language, works, writer, cancel)`** (a worker, one work at a time; `cancel()` True stops between works) ->
  how many covers it handed to the writer — each once the writer's queue is empty (`Writer.idle`: a drop or a drag
  never waits behind the scan, G1), as a background cover (`auto`: never on the user's Undo stack, B1; never
  journalled). For each work (`works_from(items, works)`: the reader's / the feed's rows):
  1. art beside its files — `cover` · `poster` · `folder` (`.jpg` · `.jpeg` · `.png`, any case, in that order) in the
     folder holding its files, and one level up from a season folder (*Season 2*, *S02*, *第2期*, *第二季*, *シーズン2*);
     never in a tier's own folder (a loose file's art there would be every loose file's); then the same beside its
     originals (Hon a6: a folder read where it is keeps its art and its EPUB there, never copied in — `originals`).
     Read where it is: `set_cover(work, "file", ref=<its path in the data folder, else its absolute path>)`, no
     `cover_path` (the store's path is 'cache:' or 'user:' only; `image_path` resolves it);
  2. else an EPUB of its own — the one its parts were read from (an origin `<book>.epub#3`, whichever door: a look,
     Extract, + Add) — then one beside its files (the one its folder's source marker names first): the book's own
     cover — the OPF
     manifest's `cover-image` item, else its `<meta name="cover">` (an id, or a file), else the picture on its guide's
     cover page, else an image item named *cover*; the first that is a whole picture (`epub_cover`) — copied ONCE into
     the covers cache (`path_utils.get_covers_cache_path()`; its name a hash of the language, the work, the EPUB's
     path, size and time — never the user's path; a changed book is a new name): `set_cover(work, "file", ref=<the
     EPUB's path>, path="cache:<name>")`.
  **Never over the user's** (`cover_locked`) **nor any cover already set** but the generated one or a downloaded one
  (art on disk first, W3.2 L3 B2) — unless it is this same
  disk source (written again only when its record differs: the EPUB changed, or *Remove downloaded covers* cleared its
  cache path — so disk covers come back by themselves, N5), or a disk cover whose file is gone. A cloud placeholder (a
  OneDrive / iCloud online-only file: Windows' OFFLINE / RECALL_ON_OPEN / RECALL_ON_DATA_ACCESS attributes) is never
  read, so nothing downloads (N4); a broken or non-image file is passed over (the next candidate, else the generated
  cover stays). A store that can't be written reads nothing (E4).
- **`originals(store, work_ids=None)`** (a worker's read: the scan's, the online fetcher's) -> {work id: (its own
  folders, its own EPUBs, away)} from the store's live origin records: one read of the records, then one indexed key
  range per folder for another work's file. Own EPUBs: those its parts were read from. Own folders: those holding an
  original under a source folder being read (+ Add's, Extract's and a drop's files from elsewhere came from wherever:
  their folders are no work's), and one up from a season folder — never up into the source's own folder — only where
  no other work's file sits (a library folder's loose files, a shared *OVA* folder, have no one cover). An original under a source stopped (*Stop reading*)
  or not there (an unplugged drive: one check per source) gives nothing, and a cover already recorded beside it is
  kept until it is back (`away`). Nothing is ever written there.
- **`works_for(store, work_ids)`** (a worker's read) -> [Work] for those works only: the titles whose files arrived
  or changed while the window is open (Hon a7: `LibraryReader.subscribe_arrived` → the window's `qt.covers.look`),
  scanned as the open's scan scans the library. One path for every door — a folder read, + Add, Extract (its parts'
  `<epub>#<n>` origins name its EPUB wherever the user keeps it), a drop — and for books as for shows.
- **`keep_user_image(language, work_id, source_path, writer, current=None)`** (IK-7: *Choose an image…*): the user's image
  copied into `User Files/<lang>/covers/` (user data: travels with the library, never emptied with the cache), named by
  the work and the image's own hash, so a new pick is a new file and an Undo still finds the old one; the cover it
  replaces (`current`, the work's `cover_path`) gets a dated backup first (`path_utils.backup_to_trash`); recorded
  `set_cover(work, "user", path="user:<name>", locked=True)`.
- **`image_path(language, work)`**: the file a work's cover record names (cache, user covers, or art beside its files),
  or None (the generated cover). A disk cover read in place changes with its file: the decoder keys on its stat.
"""
import hashlib
import itertools
import json
import os
import posixpath
import zipfile
import zlib
from collections import namedtuple
from urllib.parse import unquote
from xml.etree import ElementTree

from app import path_utils
from app.episode_names import season_folder

ART_STEMS = ("cover", "poster", "folder")           # best first (01 §1.3 row 3)
ART_EXTS = (".jpg", ".jpeg", ".png")
EPUB_EXT = ".epub"
MAX_IMAGE = 25 << 20            # bytes: a cover past this isn't one (and is never read whole)
MAX_OPF = 4 << 20               # bytes: an EPUB's package file past this isn't read
COVER_TRIES = 8                 # a book's cover answers looked at, at most (a crafted book can't make a scan read it all)
IMAGE_EXTS = (".jpg", ".jpeg", ".png", ".gif", ".webp")
_MAGIC = (b"\xff\xd8\xff", b"\x89PNG\r\n\x1a\n", b"GIF87a", b"GIF89a", b"RIFF")    # what `image_ext` knows, by its start
_BROKEN = (OSError, KeyError, ValueError, RuntimeError, NotImplementedError, EOFError, zlib.error, zipfile.BadZipFile,
           ElementTree.ParseError)         # a broken book (a bad zip, its compression, its XML): no cover, never a crash
USER_COVERS = "covers"          # User Files/<lang>/covers/
_PLACEHOLDER = 0x1000 | 0x40000 | 0x400000      # OFFLINE · RECALL_ON_OPEN · RECALL_ON_DATA_ACCESS (a cloud file)
_REPLACEABLE = (None, "generated")              # a cover the scan may write over (unlocked)
PACE_S = 0.1                    # the scan asks `cancel` this often while it waits for the writer's queue to empty

Work = namedtuple("Work", "id rel_paths cover_source cover_ref cover_path cover_locked own_folders own_books own_away",
                  defaults=((), (), False))     # own_*: `originals` — the folders beside its originals, its EPUBs, away


def works_from(items, works, own=None):
    """[Work] from the feed's rows (`Store.read_feed`'s `items` / `works`, the reader's copy): each work with its
    files' paths (data-folder relative), in the order of the list, and its own folders and books (`own`:
    `originals(...)`)."""
    rels = {}
    for item in sorted(items, key=lambda r: (r.get("ord") or 0, r["id"])):
        if item.get("work_id") is not None and item.get("rel_path"):
            rels.setdefault(item["work_id"], []).append(item["rel_path"])
    own = own or {}
    out = []
    for w in (works.values() if isinstance(works, dict) else works):
        if w["id"] in rels or w["id"] in own:
            out.append(Work(w["id"], tuple(rels.get(w["id"], ())), w.get("cover_source"), w.get("cover_ref"),
                            w.get("cover_path"), bool(w.get("cover_locked")), *own.get(w["id"], ((), (), False))))
    return out


def rows_for(store, work_ids, chunk=500):
    """(items, works) — the feed's rows (dicts) of these works only, never the library's, read through `store` (this
    thread's handle) in one read transaction."""
    from app.library_store import FEED_ITEM_FIELDS, FEED_WORK_FIELDS
    ids = sorted({int(w) for w in work_ids if w is not None})
    items, works = [], []
    with store._reading():
        work_cols = store.feed_work_cols()
        item_cols = store.feed_item_cols()
        for at in range(0, len(ids), chunk):
            part = ids[at:at + chunk]
            marks = ", ".join("?" * len(part))
            works += [dict(zip(FEED_WORK_FIELDS, r)) for r in
                      store.conn.execute(f"SELECT {work_cols} FROM works WHERE id IN ({marks})", part)]
            items += [dict(zip(FEED_ITEM_FIELDS, r)) for r in
                      store.conn.execute(f"SELECT {item_cols} FROM items WHERE work_id IN ({marks})", part)]
    return items, works


WORK_COLS = ("id", "cover_source", "cover_ref", "cover_path", "cover_locked")      # what `works_from` reads of a work


def works_all(store):
    """[Work] of the whole library (the open's disk scan), with their own folders and books (`originals`): only the
    columns `works_from` reads (items and works in one read transaction, as `rows_for`) — never the feed's whole
    rows."""
    with store._reading():
        items = [{"id": r[0], "ord": r[1], "work_id": r[2], "rel_path": r[3]} for r in store.conn.execute(
            "SELECT id, ord, work_id, rel_path FROM items WHERE work_id IS NOT NULL AND rel_path IS NOT NULL")]
        works = [dict(zip(WORK_COLS, r)) for r in store.conn.execute(f"SELECT {', '.join(WORK_COLS)} FROM works")]
    return works_from(items, works, originals(store))


def works_for(store, work_ids):
    """[Work] for these works only (Hon a7: the titles whose files arrived or changed mid-session), with their own
    folders and books (`originals`)."""
    items, works = rows_for(store, work_ids)
    return works_from(items, works, originals(store, work_ids))


# --- a work's originals (Hon a6: a folder read where it is) ------------------------------------------------------- #
def originals(store, work_ids=None):
    """{work id: (own folders, own books, away)} from the store's live origin records (`library_store._LIVE_ORIGIN`:
    no other version, no moved file; `work_ids`: those works only), read through `store` (this thread's handle). An
    origin is read by the innermost source folder that holds it and is read (the store's rule): a source's folders are
    checked once each, outside the read; `away` — an original under a source stopped or not there (an unplugged drive)
    — keeps a cover recorded beside it (`_replaceable`)."""
    from app.library_store import _EPUB_PART, _LIVE_ORIGIN, _folder_prefix
    with store._reading():
        roots = store.conn.execute("SELECT path, kind FROM roots WHERE kind IN ('source', 'source-off') AND "
                                   "path IS NOT NULL").fetchall()
    sources = [(_folder_prefix(p)[0], kind == "source" and os.path.isdir(p)) for p, kind in roots]
    tops = {prefix for prefix, _read in sources}
    origin = ("CASE WHEN json_valid(p.pairing) AND json_type(p.pairing) = 'object' THEN "
              "json_extract(p.pairing, '$.origin') END")
    sql = (f"SELECT i.work_id, p.content_key, {origin} FROM pairings p JOIN items i ON i.id = p.item_id WHERE "
           f"{_LIVE_ORIGIN} AND i.work_id IS NOT NULL")
    params = ()
    if work_ids is not None:
        sql += " AND i.work_id IN (SELECT value FROM json_each(?))"
        params = (json.dumps(sorted({int(w) for w in work_ids if w is not None})),)
    with store._reading():
        rows = store.conn.execute(sql + " ORDER BY i.ord, i.id, p.content_key", params).fetchall()
        books, folders, away = {}, {}, set()
        for work, key, path in rows:
            if not isinstance(path, str) or not os.path.isabs(path):
                continue
            held = [read for prefix, read in sources if key.startswith(prefix)]
            if held and not any(held):
                away.add(work)                      # stopped, or its folder not there: nothing read there
                continue
            if _EPUB_PART.search(path):
                book = path.rsplit("#", 1)[0]
                if book not in books.setdefault(work, []):
                    books[work].append(book)
            if held and os.path.dirname(path) not in folders.setdefault(work, []):
                folders[work].append(os.path.dirname(path))     # + Add's, Extract's, a drop's from elsewhere: none
        shared, out = {}, {}                        # shared: a folder's key range -> the works with a file directly in it
        for work in set(books) | set(folders) | away:
            own = []
            for path in folders.get(work, ()):
                up = os.path.dirname(path)
                for at in (path, up if season_folder(os.path.basename(path)) is not None and up != path else None):
                    if at is None or at in own:
                        continue
                    span = _folder_prefix(at)
                    if at is up and span[0] in tops:
                        break                       # never up into a source's own folder (a tier's, in the library)
                    if span not in shared:
                        shared[span] = _works_in(store, *span)
                    if not shared[span] <= {work}:
                        break                       # another title's files here: no one's, nor the folder above
                    own.append(at)
            out[work] = (tuple(own), tuple(books.get(work, ())), work in away)
    return out


def _works_in(store, lo, hi):
    """The works with a live origin directly in the folder whose key range is [lo, hi) (`library_store._folder_prefix`):
    one indexed range read of the records' keys, never the rest."""
    from app.library_store import _MOVED_ROW, _VERSION_ROW
    return {r[0] for r in store.conn.execute(
        f"SELECT DISTINCT i.work_id FROM pairings p JOIN items i ON i.id = p.item_id WHERE p.content_key >= ? AND "
        f"p.content_key < ? AND instr(substr(p.content_key, ?), '/') = 0 AND NOT {_VERSION_ROW} AND NOT {_MOVED_ROW} "
        f"AND i.work_id IS NOT NULL", (lo, hi, len(lo) + 1))}


# --- what an image is (no decoder: its header and its end) ------------------------------------------------------- #
def image_ext(data):
    """'.jpg' · '.png' · '.gif' · '.webp' for bytes that hold a whole image of that kind (its header, its size, its
    end), else None: a renamed text file, a truncated download."""
    if not data or len(data) < 24:
        return None
    if data[:3] == b"\xff\xd8\xff":
        return ".jpg" if _jpeg_size(data) and data.rfind(b"\xff\xd9") > 2 else None
    if data[:8] == b"\x89PNG\r\n\x1a\n":
        w, h = int.from_bytes(data[16:20], "big"), int.from_bytes(data[20:24], "big")
        return ".png" if data[12:16] == b"IHDR" and w and h and b"IEND" in data[-64:] else None
    if data[:6] in (b"GIF87a", b"GIF89a"):
        w, h = int.from_bytes(data[6:8], "little"), int.from_bytes(data[8:10], "little")
        return ".gif" if w and h and data.rstrip(b"\x00")[-1:] == b";" else None
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return ".webp" if int.from_bytes(data[4:8], "little") + 8 <= len(data) else None
    return None


def _jpeg_size(data):
    """(width, height) from a JPEG's frame header, or None (no frame, a cut stream)."""
    i, n = 2, len(data)
    while i + 4 <= n:
        if data[i] != 0xFF:
            return None
        marker = data[i + 1]
        if marker == 0xFF:                          # fill bytes
            i += 1
            continue
        if marker in (0xD8, 0x01) or 0xD0 <= marker <= 0xD7:
            i += 2
            continue
        length = int.from_bytes(data[i + 2:i + 4], "big")
        if length < 2:
            return None
        if marker in (0xC0, 0xC1, 0xC2, 0xC3, 0xC5, 0xC6, 0xC7, 0xC9, 0xCA, 0xCB, 0xCD, 0xCE, 0xCF):
            if i + 9 > n:
                return None
            h, w = int.from_bytes(data[i + 5:i + 7], "big"), int.from_bytes(data[i + 7:i + 9], "big")
            return (w, h) if w and h else None
        if marker == 0xDA:                          # the scan before any frame: not a picture
            return None
        i += 2 + length
    return None


def on_disk(path):
    """A file really on this computer: there, and not a cloud placeholder (whose read would download it, N4)."""
    try:
        st = os.stat(path)
    except OSError:
        return False
    return os.path.isfile(path) and not (getattr(st, "st_file_attributes", 0) & _PLACEHOLDER)


def _read_image(path):
    """(bytes, ext) of an image file on disk, or None: a placeholder (never read), too big, broken, not an image."""
    if not on_disk(path):
        return None
    try:
        if os.path.getsize(path) > MAX_IMAGE:
            return None
        with open(path, "rb") as f:
            data = f.read()
    except OSError:
        return None
    ext = image_ext(data)
    return (data, ext) if ext else None


# --- where a work's art is --------------------------------------------------------------------------------------- #
def _full(data_dir, rel):
    return os.path.join(data_dir, *rel.split("/"))


def _folders(rel_paths):
    """The folders a work's art may be in: each folder holding its files (in the list's order), then the show folder
    above a season folder; never a tier's own folder or the data folder."""
    out = {}                                     # a dict: in the list's order, each folder looked up once
    for rel in rel_paths:
        parts = rel.split("/")[:-1]
        if len(parts) < 2:
            continue
        for at in (parts, parts[:-1] if len(parts) >= 3 and season_folder(parts[-1]) is not None else None):
            if at:
                out.setdefault("/".join(at))
    return list(out)


def _listing(data_dir, folder, listings=None):
    """{lower-cased name: name} of a folder: data-folder relative, or absolute (`data_dir` None) — kept in `listings`
    when given (the scan's: a folder is listed once however many of its works look in it; one that couldn't be listed
    is tried again by the next)."""
    key = (data_dir is None, folder)
    if listings is not None and key in listings:
        return listings[key]
    try:
        names = sorted(os.listdir(folder if data_dir is None else _full(data_dir, folder)))
    except OSError:
        return {}
    by_lower = {}
    for name in names:
        by_lower.setdefault(name.lower(), name)
    if listings is not None:
        listings[key] = by_lower
    return by_lower


def art_beside(data_dir, rel_paths, own_folders=(), listings=None, folders=None):
    """The art files beside a work's files, best first: data-folder relative paths, then absolute ones beside its
    originals (`own_folders`) — by name: not read yet. `folders`: `_folders(rel_paths)` when the caller has it."""
    out = []
    for folder in _folders(rel_paths) if folders is None else folders:
        names = _listing(data_dir, folder, listings)
        out += [f"{folder}/{names[s + e]}" for s in ART_STEMS for e in ART_EXTS if s + e in names]
    for folder in own_folders:
        names = _listing(None, folder, listings)
        out += [os.path.join(folder, names[s + e]) for s in ART_STEMS for e in ART_EXTS if s + e in names]
    return out


def _ref_path(data_dir, ref):
    """The file a disk ref names: data-folder relative, or absolute (beside an original, an original EPUB)."""
    return ref if os.path.isabs(ref) else _full(data_dir, ref)


def epubs_beside(data_dir, rel_paths, listings=None, folders=None):
    """The EPUBs beside a work's files: the one its folder's source marker names first (the book its parts came from),
    then by name — the marker read only when it has two or more to choose between."""
    out = []
    for folder in _folders(rel_paths) if folders is None else folders:
        names = _listing(data_dir, folder, listings)
        books = [n for low, n in sorted(names.items()) if low.endswith(EPUB_EXT)]
        if len(books) > 1:
            origin = str(path_utils.read_source_marker(_full(data_dir, folder)).get("origin") or "").lower()
            books.sort(key=lambda n: n.lower() != origin)
        out += [f"{folder}/{n}" for n in books]
    return out


def epub_cover(path):
    """An EPUB's own cover, read from the book as it is (the zip's package file, not the whole book): (bytes, ext), or
    None — no cover, a placeholder (never read), a broken book or image. The book's answers (`_cover_members`) are
    tried best first, at most `COVER_TRIES`, each looked at by its first bytes before it is read whole."""
    if not on_disk(path):
        return None
    try:
        with zipfile.ZipFile(path) as z:
            for name in itertools.islice(_cover_members(z), COVER_TRIES):
                got = _member_image(z, name)
                if got is not None:
                    return got
    except _BROKEN:
        return None
    return None


def _member_image(z, name):
    """(bytes, ext) of the zip member `name` when it holds a whole picture, else None (not there, too big, broken)."""
    try:
        info = z.getinfo(name)
        if info.file_size > MAX_IMAGE:
            return None
        with z.open(info) as f:
            head = f.read(16)
            if not head.startswith(_MAGIC):
                return None                         # not a picture: never decompressed whole
            data = head + f.read()
    except _BROKEN:
        return None
    ext = image_ext(data)
    return (data, ext) if ext else None


def _local(tag):
    return tag.rsplit("}", 1)[-1] if isinstance(tag, str) else ""


def _member(base, href):
    """The zip member an href names from the member `base` (the package file, a page) — relative to it, or from the
    book's top when it starts with '/' — or None: one climbing out of the book."""
    href = unquote(href.split("#", 1)[0]).replace("\\", "/")
    member = posixpath.normpath(href.lstrip("/") if href.startswith("/") else
                                posixpath.join(posixpath.dirname(base), href))
    return None if member.startswith("../") or member in (".", "..") else member


def _page_picture(z, page):
    """The picture a cover page shows (EPUB 2's guide): its first `<img src>` or SVG `<image href>`, as a zip member —
    or None (no such page, too big, not XML, broken, no picture)."""
    try:
        if z.getinfo(page).file_size > MAX_OPF:
            return None
        root = ElementTree.fromstring(z.read(page))
    except _BROKEN:
        return None
    for e in root.iter():
        if _local(e.tag) == "img":
            href = e.get("src")
        elif _local(e.tag) == "image":              # SVG's: xlink:href (SVG 1.1) or href (SVG 2)
            href = next((v for k, v in e.attrib.items() if _local(k) == "href"), None)
        else:
            continue
        if href:
            return _member(page, href)
    return None


def _cover_members(z):
    """(A generator.) The zip members that may hold the book's cover, best first, each once: the manifest's
    `cover-image` item (EPUB 3), its `<meta name="cover">` item (EPUB 2: by its id, or the file some tools name
    there), the guide's cover (EPUB 2's `<reference type="cover">`: a picture, or the page showing one — read only when
    the answers before it gave none), else an image item whose id or file is named *cover*. (Each is kept by itself,
    never `a or b`: an ElementTree item has no children, so it is falsy — 3.0.0 passed over every item it found.)"""
    container = ElementTree.fromstring(z.read("META-INF/container.xml"))
    opf = next((e.get("full-path") for e in container.iter() if _local(e.tag) == "rootfile" and e.get("full-path")),
               None)
    if opf is None or z.getinfo(opf).file_size > MAX_OPF:
        return
    package = ElementTree.fromstring(z.read(opf))
    images = [e for e in package.iter() if _local(e.tag) == "item" and e.get("href")
              and (e.get("media-type") or "").startswith("image/")]
    pictures = {_member(opf, e.get("href")) for e in images}
    meta = next((e.get("content") for e in package.iter()
                 if _local(e.tag) == "meta" and e.get("name") == "cover" and e.get("content")), None)
    seen = {None}

    def fresh(members):
        for member in members:
            if member not in seen:
                seen.add(member)
                yield member
    yield from fresh(_member(opf, e.get("href")) for e in images
                     if "cover-image" in (e.get("properties") or "").split())
    yield from fresh(_member(opf, e.get("href")) for e in images if meta is not None and meta in (e.get("id"),
                                                                                                  e.get("href")))
    for ref in package.iter():
        if _local(ref.tag) == "reference" and (ref.get("type") or "").lower() == "cover" and ref.get("href"):
            page = _member(opf, ref.get("href"))
            if page is not None:
                yield from fresh([page if page in pictures or page.lower().endswith(IMAGE_EXTS)
                                  else _page_picture(z, page)])
    yield from fresh(_member(opf, e.get("href")) for e in images if "cover" in (e.get("id") or "").lower()
                     or "cover" in posixpath.basename(e.get("href")).lower())


# --- the cache and the user's covers ----------------------------------------------------------------------------- #
def _digest(*parts):
    return hashlib.sha256("\x1f".join(str(p) for p in parts).encode("utf-8")).hexdigest()


def _cache_stem(language, work_id, source, size, mtime_ns):
    return _digest("epub-2", language, work_id, source, size, mtime_ns)[:32]   # -2 (3.0.2): every book's cover
    #   read once again, its package's own answers first (3.0.0 could have kept a back cover named *cover*)


def _cached(stem):
    """The cache's file for `stem` (any image kind), or None."""
    folder = path_utils.get_covers_cache_path()
    for ext in (".jpg", ".png", ".gif", ".webp"):
        if os.path.isfile(os.path.join(folder, stem + ext)):
            return stem + ext
    return None


def _write_whole(path, data):
    """`data` to `path` whole: written beside it as `.part`, then renamed (a crash leaves no half image under its
    name). False when it couldn't be written."""
    part = path + ".part"
    try:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(part, "wb") as f:
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
        os.replace(part, path)
        return True
    except OSError:
        try:
            os.remove(part)
        except OSError:
            pass
        return False


def _named(folder, name):
    """`folder/name` for a bare file name, else None (a record never names a path outside its folder)."""
    if not name or "/" in name or "\\" in name or name in (".", ".."):
        return None
    return os.path.join(folder, name)


def image_path(language, work, data_dir=None):
    """The file `work`'s cover record names: 'cache:<name>' in the covers cache, 'user:<name>' in
    `User Files/<lang>/covers/`, or (source 'file', no path) the art beside its files; None for the generated cover."""
    path = work.cover_path or ""
    if path.startswith("cache:"):
        return _named(path_utils.get_covers_cache_path(), path[len("cache:"):])
    if path.startswith("user:"):
        return _named(os.path.join(path_utils.get_user_files_path(language), USER_COVERS), path[len("user:"):])
    ref = work.cover_ref or ""
    if work.cover_source == "file" and ref.lower().endswith(ART_EXTS):
        from app.library_store import library_rel
        rel = library_rel(data_dir or path_utils.get_data_path(language), ref)
        if rel:
            return _full(data_dir or path_utils.get_data_path(language), rel)
        return os.path.normpath(ref) if os.path.isabs(ref) else None     # beside an original, read where it is
    return None


_ONLINE = ("anilist", "tmdb", "youtube", "bilibili")


def _may_write(work):
    """Never over the user's lock (the user's own image is always locked): over none, the generated one, a disk cover,
    or a downloaded one — art beside the files comes first, even before a cover found by an id (W3.2 L3 B2, the
    lean D-1 *disk art first*)."""
    return not work.cover_locked and work.cover_source in _REPLACEABLE + ("file",) + _ONLINE


def _replaceable(language, data_dir, work, ref):
    """Whether the scan may write `ref`'s cover over `work`'s (`_may_write`): the generated one, this same disk source,
    or another disk cover whose file is gone."""
    if not _may_write(work):
        return False
    if work.cover_source in _REPLACEABLE + _ONLINE or work.cover_ref == ref:
        return True
    if work.own_away and work.cover_source == "file" and os.path.isabs(work.cover_ref or ""):
        return False                                # beside an original whose drive is away: kept till it is back
    there = image_path(language, work, data_dir)
    return there is None or not os.path.exists(there)   # a placeholder counts as there (never read)


# --- the scan -------------------------------------------------------------------------------------------------- #
def scan(language, works, writer, cancel=None, data_dir=None, progress=None):
    """(A worker.) Each work's cover from disk, one work at a time -> how many covers it handed to the writer (new or
    changed records; one already recorded isn't counted again). `progress(done, total)` after each work (setup's load
    screen)."""
    if not writer.can_write():
        return 0                                    # E4: nothing read for a store that can't take it
    data_dir = data_dir or path_utils.get_data_path(language)
    found = 0
    works = list(works)
    listings = {}                                   # each folder listed once this scan (a show's seasons share one)
    for done, work in enumerate(works, 1):
        if progress is not None and done > 1:
            progress(done - 1, len(works))
        if cancel is not None and cancel():
            break
        if not _my_turn(writer, cancel):
            break
        try:
            found += 1 if _scan_one(language, data_dir, work, writer, listings) else 0
        except Exception as e:                      # one title's trouble never stops the rest
            print(f"Covers: work {work.id} skipped: {e!r}")
    if progress is not None and works:
        progress(len(works), len(works))
    return found


def _my_turn(writer, cancel):
    """(S4, G1) The scan's pace: the next cover is handed on only once nothing is queued — its last one landed, and
    whatever the user gave meanwhile (a drop, a drag's hold, a busy store) went first. False when cancelled."""
    while not writer.idle(PACE_S):
        if cancel is not None and cancel():
            return False
    return True


def _scan_one(language, data_dir, work, writer, listings=None):
    if not _may_write(work):
        return False                                # nothing read for a title the disk can't give a cover
    folders = _folders(work.rel_paths)
    for ref in art_beside(data_dir, work.rel_paths, work.own_folders, listings, folders):
        if (work.cover_source, work.cover_ref, work.cover_path) == ("file", ref, None):
            return False                            # recorded: read where it is, a change shows by itself
        if not _replaceable(language, data_dir, work, ref):
            return False
        if _read_image(_ref_path(data_dir, ref)) is not None:
            return writer.set_cover(work.id, "file", ref=ref, auto=True) is not None
    for ref in tuple(work.own_books) + tuple(epubs_beside(data_dir, work.rel_paths, listings, folders)):
        recorded = _epub_record(language, data_dir, work, ref, path=_ref_path(data_dir, ref))
        if recorded is False:
            return False
        if recorded is not None:
            return writer.set_cover(work.id, "file", ref=ref, path=recorded, auto=True) is not None
    return False


def _epub_record(language, data_dir, work, ref, path=None):
    """The 'cache:<name>' for the EPUB at `ref` (copied into the cache once), None when it gives no cover, False when
    there's nothing to write (recorded already, or a cover the scan mustn't replace)."""
    full = path or _full(data_dir, ref)
    if not on_disk(full):
        return None
    st = os.stat(full)
    stem = _cache_stem(language, work.id, ref, st.st_size, st.st_mtime_ns)
    have = _cached(stem)
    if have is not None and (work.cover_source, work.cover_ref, work.cover_path) == ("file", ref, "cache:" + have):
        return False
    if not _replaceable(language, data_dir, work, ref):
        return False
    if have is None:
        got = epub_cover(full)
        if got is None:
            return None
        have = stem + got[1]
        if not _write_whole(os.path.join(path_utils.get_covers_cache_path(), have), got[0]):
            return None
    return "cache:" + have


# --- the user's own image (IK-7) ---------------------------------------------------------------------------------- #
def keep_user_image(language, work_id, source_path, writer, current=None):
    """*Choose an image…*: the image at `source_path` (anywhere; the user picked it) copied into
    `User Files/<lang>/covers/`, named by the work and its own bytes; the user's cover it replaces (`current`: the
    work's `cover_path`, 'user:<name>') backed up dated first (`path_utils.backup_to_trash`: a backup that fails
    records nothing); recorded `set_cover(work_id, "user", path="user:<name>", locked=True)`. -> the record's path, or
    None (not an image, a store that can't be written, a backup or copy that failed)."""
    if not writer.can_write():
        return None
    try:
        with open(source_path, "rb") as f:
            data = f.read(MAX_IMAGE + 1)
    except OSError:
        return None
    return keep_user_bytes(language, work_id, data, writer, current)


def keep_user_bytes(language, work_id, data, writer, current=None, source="user", ref=None, locked=True, auto=False):
    """`keep_user_image` for an image already in hand (W3.2 Q7: a candidate picked, a pasted link's image): recorded
    `set_cover(work_id, source, ref=ref, path="user:<name>", locked=True)` — the user's pick, on the Undo stack.
    `locked` False and `auto` (鵜 Ukai's artwork, `modules/ukai/subtitles.keep_cover`; #474, by mattias): nobody's
    choice, off the Undo stack, and *Change cover…* still replaces it."""
    ext = image_ext(data) if len(data) <= MAX_IMAGE else None
    if ext is None:
        return None
    folder = os.path.join(path_utils.get_user_files_path(language), USER_COVERS)
    name = f"{_digest('work', language, work_id)[:12]}-{hashlib.sha256(data).hexdigest()[:16]}{ext}"
    target = os.path.join(folder, name)
    old = _named(folder, current[len("user:"):]) if str(current or "").startswith("user:") else None
    if old is not None and os.path.normcase(old) != os.path.normcase(target) and os.path.isfile(old):
        try:
            path_utils.backup_to_trash(old)        # kept where it is too: an Undo of this pick shows it again
        except OSError:
            return None
    if not os.path.isfile(target) and not _write_whole(target, data):
        return None
    if writer.set_cover(work_id, source, ref=ref, path="user:" + name, locked=locked,
                        **({"auto": True} if auto else {})) is None:
        return None
    return "user:" + name
