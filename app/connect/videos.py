"""Where Connect looks for an episode's video (P2.5 row 2.5.8; G1.3-12, the lean held: "the folders your paired videos
are in, plus any you add in Settings; checked when Connect starts; never downloads a cloud placeholder"; 06-edges E15).

- **The named video first:** hato's pairing names it; on disk → it (the runner's `_on_disk`: a cloud placeholder is
  never opened, RD-S1).
- **Else the index:** the folders the library's paired videos are in (that folder only) and the ones you add
  (`connect_video_folders`: a list, or `{lang: list}`; their subfolders too, 4 deep — both limits are defaults this
  step chose, not rulings; the source folders the store reads are indexed as these, SRC M1), each video file by its
  name — and by its size when the pairing gives one (`video_size`), so another file of the same name is never taken.
  Two on this computer that fit → *No video*: Connect never guesses (a cloud placeholder of the same name doesn't
  count: it is never taken).
  Without a pairing (a subtitle you added), a video named like the subtitle (`beside`'s names) anywhere in them.
- **Only what changed** (S19): the index is kept in `<local data>/connect/videos-<lang>.json`, each folder with its
  modified time; a folder whose time hasn't moved is never listed again (one `stat`). Built once a run, the first
  time a video is missing — never while every video is where its pairing says — and again when your folders change
  while the run waits (a videos kick: `runner.Steps._videos_again`, Michi-VF).
- **Kept as the window looks** (VIDEO-FOUND): ▶ reads this index as last saved, so the window refreshes it too, behind
  the scenes, after each look at the source folders and when *Videos kept elsewhere* changed (`source_looks.SourceLooks`,
  T2) — what the look listed is handed in (`refresh`'s `seen`), never listed or stat'ed a second time. Connect's own
  refresh stays: one place for the folders looked in (`places`), one file, written whole by either.
- **A share whose folder times don't move** (a NAS, a FAT drive; P3.1 row 3.1.7): a video still not found is looked
  for once more, once a run — the folders whose time didn't move listed again, at most RELIST_MAX entries in all (a
  folder with more than are left keeps what it had, and the rest goes on to the next); a second miss in the run lists
  nothing again.
- **Keyed by language** (D31): one index file per language, under local data (where a profile folder can sit above).
- **A paired video found away from its named path** (moved; found by name and size) is the paired one only when its
  `content_key` is the pairing's (09-hato-layer v2 §1.1: hato's `video_hash`, at most 128 KiB read); the named path on
  disk is trusted as it is, never read (P3.2 row 3.2.3).

A placeholder (a cloud file not downloaded) is indexed by name but never opened or taken: *No video* until it's on
this computer. Standard library only.
"""
import hashlib
import json
import logging
import os
import struct
import unicodedata

from app.connect import runner

log = logging.getLogger("surasura-cli")

INDEX_VERSION = 2               # 2: each folder keeps its own spelling (`path`)
DEPTH = 4                       # the folders you add: their subfolders this deep
RELIST_MAX = 2000               # a missing video's re-list (once a run): at most this many folder entries read
KEY_PART = 65536                # the content key: a file over 2 × this is read as its first and last KEY_PART bytes


def configured(loaded, lang):
    """The folders you added for `lang` (`connect_video_folders`: a list for every language, or `{lang: [...]}`)."""
    value = (loaded or {}).get("connect_video_folders") or []
    if isinstance(value, dict):
        value = value.get(lang) or []
    if isinstance(value, str):
        value = [value]
    return [str(v) for v in value if isinstance(v, str) and v.strip()]


def places(store, loaded):
    """The folders `store`'s language is looked in for videos -> (shallow: the ones its records' videos are in, alone;
    deep: the ones you added, `configured`; sources: the ones the store reads, SRC M1) — `Index.refresh`'s first three.
    One rule for Connect's runner and the window. One read of the records' video paths, no record parsed."""
    named = store.conn.execute("SELECT DISTINCT json_extract(pairing, '$.video_path') FROM pairings "
                               "WHERE json_valid(pairing)")
    shallow = sorted({os.path.dirname(v) for (v,) in named if isinstance(v, str) and v})
    return shallow, configured(loaded, store.language), [s["path"] for s in store.sources(counts=False)]


def _drive_gone(path):
    """Is the drive or share holding `path` not there (a share that doesn't answer, a drive unplugged)? One stat."""
    drive = os.path.splitdrive(os.path.abspath(path))[0]
    return bool(drive) and not os.path.exists(drive + os.sep)


def index_path(lang):
    from app.connect import ledger
    return os.path.join(ledger.folder(), f"videos-{lang}.json")


def _load(path):
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
        if isinstance(data, dict) and data.get("version") == INDEX_VERSION and isinstance(data.get("dirs"), dict):
            return data
    except (OSError, ValueError):
        pass
    return {"version": INDEX_VERSION, "dirs": {}}


class _Full(Exception):
    """The re-list's cap reached inside a folder: that folder keeps what it had."""


def _list(folder, limit=None, skip=False):
    """(videos {name lower: [name, size]}, subfolders [path], entries read) of one folder (names and sizes: nothing
    is opened); None when it can't be read (gone, offline). Raises _Full past `limit` entries. `skip` (a source
    folder's own, SRC B3; never a folder you added: the batch 1 intent review): a subfolder a source's look skips is not
    listed (`library_store.skip_dir`: dot folders, the recycle bins, a folder link or junction), so a trashed copy is
    no second match and a link is never followed."""
    from app.library_store import skip_dir
    videos, subs, seen = {}, [], 0
    try:
        with os.scandir(folder) as found:
            for entry in found:
                seen += 1
                if limit is not None and seen > limit:
                    raise _Full()
                try:
                    if entry.is_dir(follow_symlinks=False):
                        if not (skip and skip_dir(entry.name, entry)):
                            subs.append(entry.path)
                        continue
                    if not runner.video_name(entry.name):
                        continue
                    st = entry.stat(follow_symlinks=False)
                except OSError:
                    continue
                if not runner.video_file(entry.name, st.st_size):
                    continue                    # a small `.ts`: TypeScript (the look's rule, `runner.video_file`)
                # a cloud placeholder is indexed too (its download moves no folder's time) but never opened:
                # `find` takes a file only once it is on this computer
                videos[entry.name.lower()] = [entry.name, st.st_size]
    except OSError:
        return None
    return videos, sorted(subs), seen


class Index:
    """One language's video index, refreshed at most once (`refresh`) and saved only when a folder changed."""

    def __init__(self, lang, path=None):
        self.path = path or index_path(lang)
        self.data = _load(self.path)
        self.listed = 0             # folders listed again this refresh (the rest: one stat each)
        self.roots = None           # the last refresh's folders (shallow, deep, sources): what a re-list walks
        self.relisted = False       # the re-list ran (once a run: this index lives one run)
        self._named_of = {}         # #809: a show's folders named like it, by its show key (again at a refresh)
        self._places_of = {}        # #809: a folder's videos by the SxxEyy they write (again at a refresh)

    def refresh(self, shallow, deep, budget=None, sources=(), seen=None, rest=True, away=(), step=None):
        """Every folder of `shallow` (alone) and `deep` (with subfolders, DEPTH deep), listed again only when its
        modified time moved; folders no longer looked at are dropped from the file. `budget` (a missing video's
        re-list): the folders whose time didn't move are listed again too, at most `budget` entries kept in all — a
        folder with more entries than are left keeps what it had, and what's left goes on to the folders after it.
        `sources` (SRC M1): the folders the store reads, walked as `deep` ones but by a source's skip rule (`_list`'s
        `skip`, marked `"skip"` on their entries) — except inside a folder of `deep`, which is listed as before.
        The window's (VIDEO-FOUND): `seen` {folder key: (modified time, its videos, its subfolders — both None for a
        folder found as it was)}: what a source's look just read, taken as it is, the folder never asked again. `rest`
        False (a watch's look of one folder): a folder in neither is kept as last listed, unasked; one never listed is.
        `away`: folders known not to answer: they and all under them kept, unasked; so is a drive or share found gone
        here (`_drive_gone`), asked once. `step()`: called before each folder (a worker's pause)."""
        seen = seen or {}
        away = [os.path.normcase(os.path.abspath(f)) for f in away]
        gone = {}                   # {a drive or share: not there?}: asked once a refresh, at its first failed stat
        self.roots = (list(shallow), list(deep), list(sources))
        self._named_of, self._places_of = {}, {}
        old, new = self.data["dirs"], {}
        self.listed = 0
        left = budget
        own = [os.path.normcase(os.path.abspath(f)) for f in deep]
        theirs = [os.path.normcase(os.path.abspath(f)) for f in sources]
        under = lambda folder, tops: any(folder == t or folder.startswith(t.rstrip(os.sep) + os.sep)  # noqa: E731
                                         for t in tops)
        todo = [(os.path.abspath(f), 0, False) for f in shallow] + \
            [(os.path.abspath(f), 0, True) for f in list(deep) + list(sources)]
        reached = {}                # folder -> the shallowest depth it was walked at with its subfolders
        while todo:
            where, depth, recurse = todo.pop()
            folder = os.path.normcase(where)        # the key; `where` keeps the folder's own spelling for its paths
            if folder in new and (not recurse or reached.get(folder, DEPTH + 1) <= depth):
                continue            # done already (an added folder inside another is walked from its own top too)
            if recurse:
                reached[folder] = depth
            had = old.get(folder)
            skip = bool(theirs) and under(folder, theirs) and not under(folder, own)
            if step is not None:
                step()
            read = seen.get(folder)
            drive = os.path.splitdrive(folder)[0]
            if read is not None:
                mtime = read[0]
            elif gone.get(drive) or under(folder, away):
                mtime = None
            elif had and not rest and bool(had.get("skip")) == skip:
                mtime = had.get("mtime_ns")
            else:
                try:
                    mtime = os.stat(where).st_mtime_ns
                except OSError:
                    mtime = None
                    if drive not in gone:
                        gone[drive] = _drive_gone(where)
            fed = skip and left is None and read is not None and read[1] is not None    # the look's own listing: taken
            again = fed or bool(left) and mtime is not None     # (the re-list, under its cap: whatever its time says)
            if had and (mtime is None or (had.get("mtime_ns") == mtime and bool(had.get("skip")) == skip)) \
                    and not again:
                entry = dict(had)           # unchanged, or offline now: kept as listed (never listed again for it)
            elif mtime is None:
                continue                    # never listed and not there: looked at again next run
            else:
                try:
                    if fed:
                        got = (read[1], sorted(read[2]), 0)     # (listed by the same skip rule)
                    else:
                        got = _list(where, left, skip=True) if skip else _list(where, left)
                except _Full:
                    got = None              # over what's left of the cap: it keeps what it had, the rest goes on
                if got is not None and left is not None:
                    left -= got[2]
                if got is None:
                    if not had:
                        continue
                    entry = dict(had)       # can't be read just now: kept as it was
                else:
                    self.listed += 1
                    entry = {"mtime_ns": mtime, "path": where, "videos": got[0], "subs": got[1]}
                    if skip:
                        entry["skip"] = True
            entry["deep"] = bool(recurse) or bool((new.get(folder) or {}).get("deep"))
            new[folder] = entry
            if recurse and depth < DEPTH:
                todo += [(os.path.abspath(s), depth + 1, True) for s in entry.get("subs") or ()]
        changed = new != old
        self.data["dirs"] = new
        if changed:
            self._save()
        return changed

    def _save(self):
        """Written whole (a temp file, then replaced); a folder that can't be written keeps the old file: the index
        is only a cache, so the lookup goes on with what this run listed."""
        try:
            os.makedirs(os.path.dirname(self.path), exist_ok=True)
            tmp = f"{self.path}.{os.getpid()}.tmp"      # (Connect and the window may both write it)
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(self.data, f, ensure_ascii=False)
            os.replace(tmp, self.path)
        except OSError:
            log.warning("Connect's video index couldn't be saved (%s); it's listed again next run", self.path)

    def find(self, names, size=None, on_disk=None, of=(), title=None):
        """The one indexed video (on disk now) with one of `names` (and `size`, when given) -> its path; None when
        there's none, or more than one — Connect never guesses (E5's rule; intent keeper P2.5 #6). None the first
        time this run: the folders are listed again (`refresh`'s re-list, RELIST_MAX entries) and looked in once
        more. `on_disk(path)`: "on disk now" as the caller asks it (the window's ▶: never a stat in a folder its
        round couldn't reach — a share offline, row 55's fix round A-5); `runner._on_disk` unless given. `of`: the
        subtitle's paths `names` were read from (its own, its original's), `title()` its show's title — a video surely of another season is never
        one of them (VIDEO-SEASON: `S1/Show - 10.mkv` for `S2/Show - 10.srt`, `episode_names.seasons_apart`)."""
        found = self._find(names, size, on_disk, of, title)
        if found is None and not self.relisted and self.roots is not None:
            self.relisted = True
            shallow, deep, sources = self.roots
            self.refresh(shallow, deep, budget=RELIST_MAX, sources=sources)
            found = self._find(names, size, on_disk, of, title)
        return found

    def _find(self, names, size, on_disk=None, of=(), title=None):
        from app.episode_names import seasons_apart
        wanted = [n.lower() for n in names if n]
        found = set()
        for folder in sorted(self.data["dirs"]):
            entry = self.data["dirs"][folder]
            videos = entry.get("videos") or {}
            for name in wanted:
                hit = videos.get(name)
                if hit:
                    path = os.path.join(entry.get("path") or folder, hit[0])
                    # the size as it is now (a copy still growing or a file replaced in place moves no folder's time)
                    if (on_disk or runner._on_disk)(path) and (size is None or _size(path) == size) \
                            and not (of and seasons_apart(of, path, title)):
                        found.add(path)
        return found.pop() if len(found) == 1 else None

    def episode(self, subtitle, origin=None, title="", known=(), on_disk=None):
        """#809 (PROVISIONAL, the lead's technical rule): a video named otherwise than the subtitle but for the same
        episode, when the subtitle's name writes it as `SxxEyy` (`episode_names.season_episode`: a Netflix subtitle
        and a fansub's video share nothing else) -> (its path or None, how many fit). Looked for only in the show's
        own folders: the subtitle's and its original's (`origin`), the folders of the videos its show's records
        name (`known`, `connect.library.show_videos`), and the indexed folders named like the show (`title`; a
        season folder's: its parent's name) — each alone, never their subfolders. The one video there with the same
        season, episodes, part and special is the episode's; two or more -> None (Connect never guesses). Never
        across shows: the one found is taken only when its folder is named like the show, or its name's show is the
        subtitle's, its original's or a known video's (`identity`'s key) — a folder of downloads, a source folder
        or hato's drop folder may hold every show, so the subtitle's own folder alone says nothing. The subtitle's
        name is read first, then its original's (a copy renamed). VIDEO-SEASON: the season is the show's
        (`episode_names.season_of`: `S02/Show II.S01E10` is season 2's), on both sides; in doubt nothing is taken."""
        from app.episode_names import identity, season_episode
        want = season_episode(subtitle, origin, title)
        if want is None and season_episode(subtitle) is None and isinstance(origin, str) and origin:
            want = season_episode(origin, subtitle, title)      # the original writes it (its copy renamed)
        if want is None:
            return None, 0
        named = {_key(where): where for where in self._named(title)}
        places = dict(named)        # folder key -> its spelling: the show's own folders, each looked in once
        for path in (subtitle, origin, *known):
            if isinstance(path, str) and os.path.isabs(path):
                where = os.path.dirname(os.path.abspath(path))
                places.setdefault(_key(where), where)
        found = {}
        for key, where in places.items():
            for path in self._episodes(where).get(want, ()):
                if (on_disk or runner._on_disk)(path):
                    found.setdefault(_key(path), (path, key))
        if len(found) != 1:
            return None, len(found)
        path, key = next(iter(found.values()))
        if key not in named:
            shows = {identity(p).key[0] for p in (subtitle, origin, *known) if isinstance(p, str) and p} - {""}
            if identity(path).key[0] not in shows:
                return None, 1      # nothing says it is this show's (another show's lone episode): never taken
        return path, 1

    def _named(self, title):
        """The indexed folders named as the show is (the folder's name — or its parent's, for a season folder — is
        the title by `episode_names.show_key`, a season said at either's end aside: `Re Zero S4/` for `Re:Zero`; never
        a name that only holds it, `Dark Matter/` for `Dark`) — every folder's name read once an index for a title."""
        want = _show(title)
        if len(want) < 3 and not (len(want) == 2 and not want.isascii()):
            return []                   # too short to tell one show from another (needs' `_telling`)
        kept = self._named_of
        if want not in kept:
            from app.episode_names import season_folder
            out = []
            for key, entry in self.data["dirs"].items():
                where = (entry.get("path") if isinstance(entry, dict) else None) or key
                name = os.path.basename(where.rstrip("\\/"))
                if season_folder(name) is not None:
                    name = os.path.basename(os.path.dirname(where.rstrip("\\/")))
                if _show(name) == want:
                    out.append(where)
            kept[want] = out
        return kept[want]

    def _episodes(self, folder):
        """{(season, episodes, part, special): [path]} of the videos in `folder` that write `SxxEyy` — the index's
        entry, or (a folder it doesn't hold: the library's own copy of a show) one listing — read once an index; a
        folder that can't be listed now is not kept (looked at again next time)."""
        from app.episode_names import season_episode
        key = _key(folder)
        kept = self._places_of.get(key)
        if kept is None:
            entry = self.data["dirs"].get(os.path.normcase(folder))
            if isinstance(entry, dict):
                where, videos = entry.get("path") or folder, entry.get("videos") or {}
            else:
                got = _list(folder)
                if got is None:
                    return {}
                where, videos = folder, got[0]
            kept = {}
            for name, _size_ in videos.values():
                place = season_episode(os.path.join(where, name), title="")
                if place is not None:
                    kept.setdefault(place, []).append(os.path.join(where, name))
            self._places_of[key] = kept
        return kept


def _key(path):
    """A path compared as the file system does (case) and as a Mac's or a zip's name is written (NFD = NFC, A24)."""
    return unicodedata.normalize("NFC", os.path.normcase(path))


def _show(name):
    """#809: a title or a folder's name as one show key, a season said at its end aside (`connect.library._show_of`'s
    reading: `episode_names.show_key` of the name without its season)."""
    from app.episode_names import _season, show_key
    return show_key(_season(str(name or ""))[0])


def _size(path):
    try:
        return os.stat(path).st_size
    except OSError:
        return None


def content_key(path):
    """The video's identity as hato keys it (09-hato-layer v2 §1.1, hato's `video_hash`): "v1-" + sha256 of the size
    as 8 bytes little-endian, then the whole file when it is 2 × KEY_PART bytes or less, else its first and last
    KEY_PART bytes. None when it can't be read, or its size or modified time moved while it was read (a file being
    copied or replaced is not the paired video)."""
    try:
        before = os.stat(path)
        body = _key_body(path, before.st_size)
        after = os.stat(path)
    except OSError:
        return None
    if body is None or (after.st_size, after.st_mtime_ns) != (before.st_size, before.st_mtime_ns):
        return None
    return "v1-" + hashlib.sha256(struct.pack("<Q", before.st_size) + body).hexdigest()


def _key_body(path, size):
    """The bytes the key reads from a file of `size` bytes, or None when fewer are there."""
    with open(path, "rb") as f:
        if size <= 2 * KEY_PART:
            body = f.read(size + 1)                 # one more: a file grown since the stat is caught here too
            return body if len(body) == size else None
        head = f.read(KEY_PART)
        f.seek(size - KEY_PART)
        tail = f.read(KEY_PART)
    return head + tail if len(head) == len(tail) == KEY_PART else None


def names_for(subtitle):
    """The video names a subtitle without a pairing goes with (`Show - 05.mkv` for `Show - 05.ja.srt`): its stem and its
    stem without the marks LM1a's rule reads (`episode_names.video_stems`), each in NFC and NFD."""
    from app.episode_names import video_stems
    return [s + ext for s in video_stems(subtitle) for ext in runner.VIDEO_EXTENSIONS]
