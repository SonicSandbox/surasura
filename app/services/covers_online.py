"""Covers from AniList (W3.2 Q7; the window's spec 01 §1.3 C1–C6: *The switch*, rows 1, 2 and 4, *What leaves the
machine, and nothing else*, *How it fetches*, *A wrong match*; RUNBOOK §1's *Covers* row, §4 Q7, §5a IK-7): a new
network call, specified there and named in `CLAUDE.md` §1. Qt-free, Tk-free, standard library only (`urllib.request`).

**Nothing leaves the machine unless `covers_download` is True** (settings.json, read only — never written here; asked
again before every request). What is sent, and nothing else: an AniList id (`id_in`, up to `BATCH` a query), or — only
when no id is known — a cleaned title (`clean_title`: no release group, episode, resolution, hash or path; asked again
without its season when that finds no sure answer, `search_text`); YouTube gets
a video id (`i.ytimg.com/vi/<id>/hqdefault.jpg`: a video already in the library, C5); a bilibili.com title (BILIBILI s2,
SCOPE P7) its video's thumbnail from bilibili's image server (`BILIBILI_IMAGES`, over https: `bilibili_image`), the
address yt-dlp gave the downloader, kept in the transcript's cue sidecar (`thumbnail`). Every request says
`User-Agent: Surasura/<version>` and sends no `Referer` (AniList's image server refuses some by it) and no cookie.
TMDB is skipped in 3.0's first cut (no key in source, CI or tests: the seam is `paste`'s *no_key*).

- **`Fetcher(language, writer)`**: `want(wants)` — the titles that arrived or first show (never a sweep of the
  library: the window asks for what it paints) — returns at once; its own thread (never the window's) fetches them:
  ids first, batched, then a title search — the cleaned name, then, when the gate takes none of its answers, the name
  without its season (`search_text`; `Fetcher._lookup`) — behind the confidence gate (`gate`: one candidate's romaji,
  English, native or synonym title, folded as one show (`episode_names.show_key`), equals the cleaned name's, and the
  season — and the year, when the name holds one — agrees; none: a TV show or film whose title is the name and a
  subtitle; none either: season 1's TV sequels walked to the season the name says, alpha 9 try (*Mushoku Tensei* S01 /
  S02); else nothing: the generated cover stays and *Change cover…* offers `candidates`). AniList's API is asked at most `PER_MINUTE` times a minute (its degraded limit), its images
  `IMAGES_PER_MINUTE`. Each image is written into the covers cache (`.part`, then renamed) and recorded
  `writer.set_cover(work, "anilist" | "youtube", ref=<id>, path="cache:<name>", auto=True)` — a background cover:
  never on the user's Undo stack — and only over no cover or an unlocked generated one (or its own source's after
  *Remove downloaded covers*): never over a locked, user or disk cover (the S5 rules; the store refuses a lock too).
  Offline or failed: nothing changes, a quiet retry `RETRY_S` later; never an error, never a dialog. Each round waits
  for its turn first (Haya-LD, `gentle.wait_turn("covers")`: background work, after the window and its heavier jobs).
- **`candidates(want)`** (a worker's call): the top `CANDIDATES` for *Change cover…* (`Candidate`: id, cover url,
  title, year, format); **`pick(want, candidate)`** fetches it and keeps it as the user's (`covers.keep_user_bytes`:
  `User Files/<lang>/covers/`, a dated backup of the user image it replaces, locked, on the Undo stack);
  **`paste(want, link)`** — *Paste a link*: AniList, TMDB or YouTube links only.
- **`video_cover(video_id)`** (a worker's call; Sonic 2026-11-02, Mado-Y2) — the YouTube window's picture of the
  video it downloads: the same request `_video` makes for a title's cover (its throttle, its headers, its cache — kept
  there as `video-<hash>`, recorded on no title), only with the switch on; a thumbnail already cached is used with no
  request, and `_video` uses the window's in turn.
- **`wide(want)`** (a worker's call; FIN-ART, 2027-01-02) — an opened title's wide picture, asked for that title alone,
  once: AniList's `bannerImage` by its id, or a YouTube video's larger frame (`maxresdefault.jpg`), kept in the cache as
  `banner-<hash>`; one that has none is remembered (`.none`, asked again after `NONE_DAYS`). `wide_kept(language, want)`:
  the file alone, nothing asked.
- **`remove_downloaded()`** — *Remove downloaded covers*: `Writer.forget_covers` (the records cleared, then the cache's
  files they named deleted: `drop_cached`) and the window's own (`video-*`, `banner-*`) deleted; the user's covers and the
  art beside their files stay; a book's cover comes back with the next disk scan (N5).
"""
import json
import os
import re
import threading
import time
import unicodedata
import urllib.error
import urllib.request
from collections import OrderedDict, deque, namedtuple
from urllib.parse import parse_qs, urlsplit

from app import path_utils
from app import tls
from app.episode_names import season_folder, show_key
from app.services import airing, covers
from app.services.covers import IMAGE_EXTS

ANILIST_API = "https://graphql.anilist.co"
YTIMG = "https://i.ytimg.com"
IMAGE_HOSTS = ("anilist.co",)       # where an AniList cover's image may come from (s4.anilist.co), and its subdomains
BILIBILI_IMAGES = ("hdslb.com",)    # (BILIBILI s2) bilibili's image server (i0.hdslb.com …): a bilibili.com thumbnail
BATCH = 50                          # ids a query (`id_in`)
PER_MINUTE = 30                     # AniList's API while degraded
IMAGES_PER_MINUTE = 60              # its image server (and YouTube's), gently
RETRY_S = 15 * 60                   # an offline or failed title is asked again this long after
TIMEOUT_S = 20
MAX_JSON = 2 << 20                  # bytes: an answer past this isn't AniList's
CANDIDATES = 5                      # *Change cover…*'s top candidates
SEARCH_PAGE = 10                    # a title search's answers the gate looks at
WAIT_S = 0.5
NONE_DAYS = 30                      # a title without a wide picture is asked again this long after
NOT_ANIME = ("drama", "youtube", "podcast", "audiobook", "book", "lightnovel", "manga", "text")
#   a title its user (or its files) say isn't anime: AniList is never asked its name (books online: not at first, C6)
_OPEN = (None, "generated")         # an unlocked cover a fetch may write over
_VIDEO_ID = re.compile(r"[A-Za-z0-9_-]{11}")        # a YouTube video's id (`downloader.video_id`'s)

Q_IDS = ("query ($ids: [Int]) { Page(perPage: 50) { media(id_in: $ids) { id bannerImage coverImage { extraLarge large } } } }")
Q_SEARCH = ("query ($search: String) { Page(perPage: 10) { media(search: $search, type: ANIME) { id format episodes "
            "seasonYear startDate { year } title { romaji english native } synonyms relations { edges { relationType "
            "node { id format } } } coverImage { extraLarge large } } } }")

Want = namedtuple("Want", "id title anilist_id video_id kind media_type cover_source cover_ref cover_path cover_locked "
                         "rel_paths own_folders own_books own_away", defaults=((), (), (), False))
#   rel_paths: its files'; own_*: beside its originals (`covers.originals`) — the disk is looked at first (B2)
Candidate = namedtuple("Candidate", "id cover_url title year format")



def _user_agent():
    from app import __version__
    return f"Surasura/{__version__}"


def wants_from(items, works, own=None):
    """[Want] from the feed's rows (`Store.read_feed`'s `items` / `works`, the reader's copy): each work with its
    files' commonest source type (a video waiting for its subtitles is the store's `subtitle` from its take-in: a show
    that came in video-only, setup's scan or a look's, is asked like any show wherever it is — New arrivals, Current,
    Finished) and, for a YouTube title, its first video's id (the downloader's file name, "<title> [<id>]":
    `path_utils`' own reading of it), and its own folders and books (`own`: `covers.originals(...)`)."""
    kinds, videos, rels = {}, {}, {}
    own = own or {}
    for item in sorted(items, key=lambda r: (r.get("ord") or 0, r["id"])):
        w = item.get("work_id")
        if w is None:
            continue
        if item.get("rel_path"):
            rels.setdefault(w, []).append(item["rel_path"])
        kind = item.get("source_type")
        kinds.setdefault(w, {})[kind] = kinds.get(w, {}).get(kind, 0) + 1
        if kind == "youtube" and w not in videos and item.get("rel_path"):
            m = path_utils._YOUTUBE_ID_RE.search(os.path.splitext(item["rel_path"].rsplit("/", 1)[-1])[0])
            if m:
                videos[w] = m.group(1)
    out = []
    for w in (works.values() if isinstance(works, dict) else works):
        if w["id"] in kinds:
            counts = kinds[w["id"]]
            kind = max(counts, key=lambda k: (counts[k], k or ""))
            out.append(Want(w["id"], w.get("title") or "", w.get("anilist_id"), videos.get(w["id"]), kind,
                            w.get("media_type"), w.get("cover_source"), w.get("cover_ref"), w.get("cover_path"),
                            bool(w.get("cover_locked")), tuple(rels.get(w["id"], ())), *own.get(w["id"], ((), (), False))))
    return out


# --- the cleaned title, and the gate ------------------------------------------------------------------------------- #
_EXT = re.compile(r"(?i)(?:\.[a-z]{2,3})?\.(?:mkv|mp4|avi|webm|srt|ass|ssa|vtt|txt|epub)$")
_YEAR = re.compile(r"[(\[]\s*((?:19|20)\d{2})\s*[)\]]")
_BRACKETS = re.compile(r"\[[^\]]*\]|【[^】]*】|\{[^}]*\}")
_TECH = re.compile(r"(?i)\b(?:\d{3,4}p|[48]k|x26[45]|h\.?26[45]|hevc|avc|aac|flac|10-?bit|bd(?:rip)?|"
                   r"blu-?ray|web-?(?:dl|rip)|dvd(?:rip)?|hdtv|dual[- ]audio|multi-?subs?|[0-9a-f]{8})\b")
_PARENS = re.compile(r"\(([^)]*)\)")
_RANGE = re.compile(r"\s*(?:ep?\.?\s*)?\d{1,3}\s*[-~–]\s*\d{1,4}\s*", re.I)   # `(01-13)`: a release's episodes
_SXXEXX = re.compile(r"(?i)\bs(\d{1,2})\s?e\d{1,4}\b.*$")
_EPISODE = re.compile(r"(?i)(?:\s[-–—]\s*\d{1,4}(?:v\d)?\b|(?<!\S)(?:ep?\.?|episode|#)\s?\d{1,4}\b|第\s*\d+\s*[話回])"
                      r".*$")
_SEASONS = (re.compile(r"(?i)\b(?:season|series)\s*(\d{1,2})\b"), re.compile(r"(?i)\b(\d{1,2})(?:st|nd|rd|th)\s+season\b"),
            re.compile(r"(?i)\bs(\d{1,2})\b"), re.compile(r"第\s*([0-9一二三四五六七八九十]+)\s*[期季]"),
            re.compile(r"シーズン\s*([0-9]+)"))
_KANJI_NUMBERS = {c: i for i, c in enumerate("一二三四五六七八九十", 1)}
_PARTS = (re.compile(r"(?i)\b(?:part|cour)\s*(\d{1,2})\b"), re.compile(r"(?i)\b(\d{1,2})(?:st|nd|rd|th)\s+(?:part|cour)\b"),
          re.compile(r"第\s*([0-9一二三四五六七八九十]+)\s*クール"))
_SUBTITLE = re.compile(r":\s|\s[-–—]\s|~")      # where a title's subtitle starts (NFKC: ： is :, ～ is ~)
_TITLE_YEAR = re.compile(r"\(\s*((?:19|20)\d{2})\s*\)")
MAIN_FORMATS = ("TV", "TV_SHORT", "MOVIE")  # a name + subtitle is taken on these only: never a special, OVA or ONA
SEQUEL_FORMATS = ("TV", "TV_SHORT")         # the seasons a sequel walk counts
LONG_SEASON = 30                            # episodes: a season longer (a long-runner) is never walked past


def clean_title(raw):
    """(title, year) of a work's name as AniList may be asked it: its last path part only, without the file's
    extension, release group, hash, resolution, codec or episode (`[SubsPlease] Sousou no Frieren - 01 (1080p)
    [ABCD1234].mkv` → `Sousou no Frieren`), or a release's episode range and tag in brackets (`Overlord S1 (01-13)
    (Webrip)` → `Overlord S1`, FINISHED-ROWS); an `S02E05` becomes `Season 2`. `year`: one the name holds in brackets
    (`(2013)`), else None (never sent: the gate's)."""
    s = unicodedata.normalize("NFKC", str(raw or ""))
    s = re.split(r"[\\/]", s)[-1]
    s = _EXT.sub("", s).strip()
    m = _YEAR.search(s)
    year = int(m.group(1)) if m else None
    s = _YEAR.sub(" ", s)
    s = _BRACKETS.sub(" ", s)
    s = _PARENS.sub(lambda p: " " if _TECH.search(p.group(1)) or _RANGE.fullmatch(p.group(1)) or
                    not p.group(1).strip() else p.group(0), s)
    if "_" in s and " " not in s.strip("_"):
        s = s.replace("_", " ")
    if " " not in s.strip() and s.count(".") >= 2:
        s = s.replace(".", " ")
    m = _SXXEXX.search(s)
    if m:
        s = s[:m.start()] + f" Season {int(m.group(1))}"
    s = _EPISODE.sub("", s)
    s = _TECH.sub(" ", s)
    s = re.sub(r"\s+", " ", s).strip(" -_.~·|")
    return s, year


def _numbered(title, patterns):
    """(the title without the first of `patterns`' marks, its number or None)."""
    t = unicodedata.normalize("NFKC", title or "")
    for pattern in patterns:
        m = pattern.search(t)
        if m:
            n = m.group(1)
            number = _KANJI_NUMBERS.get(n) if n in _KANJI_NUMBERS else int(n) if n.isdigit() else None
            return t[:m.start()] + " " + t[m.end():], number
    return t, None


def _season(title):
    """(the title without its season, the season's number or None): `進撃の巨人 Season 2` → (`進撃の巨人`, 2)."""
    return _numbered(title, _SEASONS)


def _reading(title, years=True):
    """(base, season, part, year) of a title as the gate reads it: its season (`_season`), its part or cour (`Part 2`,
    `Cour 2`, `第2クール`: a season AniList splits in two) and a year in round brackets (`HUNTER×HUNTER (2011)`) taken
    off the base (`years`; else the year stays in it); each None when it says none."""
    t = unicodedata.normalize("NFKC", title or "")
    m = _TITLE_YEAR.search(t)
    year = int(m.group(1)) if m else None
    t, season = _season(_TITLE_YEAR.sub(" ", t) if years else t)
    t, part = _numbered(t, _PARTS)
    return t, season, part, year


def search_text(name):
    """A cleaned name without its season or part (`Mushoku Tensei Season 1` → `Mushoku Tensei`: AniList finds nothing
    for the first), asked when the name as it is finds no sure answer (`Fetcher._lookup`) — the gate then picks the
    season among the show's entries; the name itself when nothing is left."""
    base = re.sub(r"\s+", " ", _reading(name)[0]).strip(" -–—~._:|")
    return base or name


def _titles(media):
    t = media.get("title") or {}
    return [x for x in (t.get("romaji"), t.get("english"), t.get("native"), *(media.get("synonyms") or ())) if x]


def _year_of(media):
    return media.get("seasonYear") or (media.get("startDate") or {}).get("year")


def _passes(media, key, season, part, year, whole):
    """Whether one of `media`'s titles is the name (`key`, `season`, `part`, `year`): `whole` — the whole title, its
    season, part and bracketed year taken off; else the name followed by a subtitle (`: …`, ` - …`, `～…～`). Their
    seasons and parts agree (none said is the first); a bracketed year in a title counts only for a name of that
    year."""
    if year is not None and _year_of(media) != year:
        return False
    for title in _titles(media):
        base, s, p, y = _reading(title)
        if (s or 1) != (season or 1) or (p or 1) != (part or 1):
            continue
        if whole and y is not None and show_key(_reading(title, years=False)[0]) == key:
            return True                         # its year said as the name says it (`Hunter x Hunter 2011`)
        if y is not None and y != year:
            continue
        if whole and show_key(base) == key:
            return True
        if not whole and any(show_key(base[:m.start()]) == key for m in _SUBTITLE.finditer(base)):
            return True
    return False


def _later_part(media):
    """A season's later part or cour (`Part 2`, `Cour 2`, `第2クール`): AniList's second entry of one season."""
    return any((_reading(t)[2] or 1) > 1 for t in _titles(media))


def _sequel(media, base, season, year):
    """Season `season` (2 or more) as season 1's TV sequels walked through AniList's `relations` (SEQUEL, `TV` /
    `TV_SHORT`) among this search's answers: season 1 is the gate's answer for `base`; a later part of a season
    (`_later_part`) is that season still. None when a step has two sequels or none, or one not among the answers; when
    a season walked past has no episode count or more than `LONG_SEASON` (a long-runner, which file names split into
    seasons of their own: `Naruto` S02 is never `NARUTO: Shippuuden`); or, with a year, when the season isn't of it."""
    at = gate(base, media)
    if at is None or at.get("format") not in SEQUEL_FORMATS:
        return None
    by_id = {m.get("id"): m for m in media}
    number, length, seen = 1, at.get("episodes"), {at.get("id")}
    while True:
        edges = (at.get("relations") or {}).get("edges") or () if isinstance(at.get("relations"), dict) else ()
        nxt = [e["node"].get("id") for e in edges if isinstance(e, dict) and e.get("relationType") == "SEQUEL"
               and isinstance(e.get("node"), dict) and e["node"].get("format") in SEQUEL_FORMATS]
        if len(nxt) != 1 or nxt[0] not in by_id or nxt[0] in seen:
            return None
        at = by_id[nxt[0]]
        seen.add(nxt[0])
        count = at.get("episodes")
        if _later_part(at):                     # the same season's next cour: its episodes add up
            length = length + count if isinstance(length, int) and isinstance(count, int) else None
            continue
        if not isinstance(length, int) or length > LONG_SEASON:
            return None
        number, length = number + 1, count
        if number == season:
            return at if year is None or _year_of(at) == year else None


def folder_name(w, name):
    """FINISHED-ROWS (Sonic's Finished, 12-13: `Go-toubun no Hanayome - 01.mkv` in a source folder `5-toubun no
    Hanayome`, AniList's own romaji): (cleaned name, year) of the first folder a title's originals sit in alone
    (`covers.originals`' own folders — never a season folder: the show's is next to it), when it names another show
    than `name` (`show_key`) — the third name `Fetcher._search` asks, once; else None."""
    for folder in w.own_folders or ():
        base = os.path.basename(os.path.normpath(str(folder)))
        if not base or season_folder(base) is not None:
            continue
        other, year = clean_title(base)
        key = show_key(other)
        if key and key != show_key(name) and key != show_key(search_text(name)):
            return other, year
        return None
    return None


def gate(name, media, year=None):
    """The one AniList answer (`media`: the search's) that is this title, or None. A candidate passes when one of its
    titles, its season and part taken off and folded as one show (`show_key`), equals the cleaned name's, their seasons
    and parts agree (none said is the first), and — when the name holds a year — its year is that year. None passing:
    one whose title is the name followed by a subtitle (`Mushoku Tensei: Isekai Ittara Honki Dasu` for `Mushoku
    Tensei`), a TV show, a short or a film only (`MAIN_FORMATS`); none of those either, and the name says a season past
    the first: season 1's TV sequels walked to it (`_sequel`). Two or more passing at a step: none (a wrong cover, and
    a wrong airing answer, is worse than the generated one)."""
    base, season, part, _year = _reading(name)
    key = show_key(base)
    if not key:
        return None
    media = [m for m in media or () if isinstance(m, dict)]
    hits = [m for m in media if _passes(m, key, season, part, year, whole=True)]
    if not hits:
        hits = [m for m in media if m.get("format") in MAIN_FORMATS and _passes(m, key, season, part, year, whole=False)]
    if not hits and (season or 1) > 1 and part is None:
        found = _sequel(media, base, season, year)
        hits = [found] if found is not None else []
    return hits[0] if len(hits) == 1 else None


def _cover_url(media):
    image = (media or {}).get("coverImage") or {}
    return image.get("extraLarge") or image.get("large")


# --- links (*Paste a link*) ---------------------------------------------------------------------------------------- #
def parse_link(text):
    """('anilist', id) · ('tmdb', 'tv:<id>' | 'movie:<id>') · ('youtube', <video id>), or None: any other text."""
    raw = str(text or "").strip()
    try:
        parts = urlsplit(raw if "://" in raw else "https://" + raw)
    except ValueError:
        return None
    host = (parts.hostname or "").lower()
    host = host[4:] if host.startswith("www.") else host
    path = [p for p in parts.path.split("/") if p]
    if host == "anilist.co" and len(path) >= 2 and path[0] in ("anime", "manga") and path[1].isdigit():
        return "anilist", int(path[1])
    if host == "themoviedb.org" and len(path) >= 2 and path[0] in ("tv", "movie"):
        number = path[1].split("-", 1)[0]
        return ("tmdb", f"{path[0]}:{number}") if number.isdigit() else None
    vid = None
    if host in ("youtube.com", "m.youtube.com", "music.youtube.com"):
        if path[:1] == ["watch"]:
            vid = (parse_qs(parts.query).get("v") or [None])[0]
        elif len(path) >= 2 and path[0] in ("shorts", "embed", "live", "v"):
            vid = path[1]
    elif host == "youtu.be" and path:
        vid = path[0]
    return ("youtube", vid) if vid and re.fullmatch(r"[A-Za-z0-9_-]{11}", vid) else None


# --- the cache ------------------------------------------------------------------------------------------------------ #
def _cache_name(language, source, ref, ext):
    return f"{source}-{covers._digest('online', language, source, ref)[:24]}{ext}"


def drop_cached(paths):
    """(The writer's thread, after `Store.forget_downloaded_covers`.) The covers cache's files the records named
    ('cache:<name>'), and any `.part` left beside them, deleted -> how many. Nothing outside the cache."""
    folder = path_utils.get_covers_cache_path()
    n = 0
    for path in paths or ():
        target = covers._named(folder, str(path or "")[len("cache:"):]) if str(path or "").startswith("cache:") else None
        if target is None:
            continue
        for p in (target, target + ".part"):
            try:
                os.remove(p)
                n += p == target
            except OSError:
                pass
    return n


def wide_kept(language, w):
    """(A worker.) The cache's file of a title's wide picture (`Fetcher.wide`), or None."""
    source, ref = _wide_ref(w)
    return ref and _wide_file(language, source, ref, IMAGE_EXTS)


def _wide_ref(w):
    """What a title's wide picture is asked by: ("anilist", its id) · ("youtube", its video's) · (None, None)."""
    number = w.anilist_id or (w.cover_ref if w.cover_source == "anilist" else None)
    if str(number or "").isdigit():
        return "anilist", str(number)
    return ("youtube", w.video_id) if _VIDEO_ID.fullmatch(str(w.video_id or "")) else (None, None)


def _wide_file(language, source, ref, exts):
    folder = path_utils.get_covers_cache_path()
    for ext in exts:
        path = os.path.join(folder, _cache_name(language, "banner", f"{source}:{ref}", ext))
        if os.path.isfile(path):
            return path
    return None


def drop_window_pictures():
    """(*Remove downloaded covers*, on its worker.) The YouTube window's thumbnails (`video-*`, `Fetcher.video_cover`) and
    the opened titles' wide pictures (`banner-*`, `Fetcher.wide`) deleted from the covers cache, with any `.part` beside
    them -> how many. A title's cover that took one is cleared
    with the others first (`drop_cached`); another library's is asked again (S3 / S4)."""
    folder = path_utils.get_covers_cache_path()
    n = 0
    try:
        names = os.listdir(folder)
    except OSError:
        return 0
    for name in names:
        if name.startswith(("video-", "banner-")):
            try:
                os.remove(os.path.join(folder, name))
                n += not name.endswith(".part")
            except OSError:
                pass
    return n


# --- the pace ------------------------------------------------------------------------------------------------------ #
class Throttle:
    """At most `per_minute` requests in any 60 s: `wait()` before each (sleeps, through `sleep`, until the oldest of
    the minute leaves it — outside the lock, so a waiter never holds the others). `reserve`: the minute's last slots,
    kept for the user's own asks (`first`: *Find it online…*, a pick, *Paste a link* go ahead of the background queue,
    never behind it for a minute). Any thread."""

    def __init__(self, per_minute, clock=time.monotonic, sleep=time.sleep, reserve=0):
        self.per_minute = per_minute
        self.clock = clock
        self.sleep = sleep
        self.reserve = reserve
        self.turns = 0                      # the wait loop's turns (tests: a stopped wait ends, never spins)
        self._at = deque()
        self._lock = threading.Lock()

    def wait(self, go=None, first=False):
        """A slot taken -> True; or False once `go()` (asked after every sleep) says no — switched off, stopped:
        nothing may be sent."""
        limit = self.per_minute if first else max(1, self.per_minute - self.reserve)
        while True:
            self.turns += 1
            with self._lock:
                now = self.clock()
                while self._at and now - self._at[0] >= 60:
                    self._at.popleft()
                if len(self._at) < limit:
                    self._at.append(now)
                    return True
                pause = 60 - (now - self._at[len(self._at) - limit])
            self.sleep(pause)
            if go is not None and not go():
                return False


class _Failed(Exception):
    """A request that didn't answer (offline, refused, a server's error, an answer that isn't one): retried later."""


class _NotThere(_Failed):
    """A picture its server hasn't (404): not asked again soon."""


class LookupFailed(Exception):
    """`candidates`' search didn't answer (offline, refused, a server's error): never told as "nothing found"."""


class _Redirects(urllib.request.HTTPRedirectHandler):
    """A redirect followed only where the request itself may go (the request's `allowed`): never another host, never
    plain http."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        allowed = getattr(req, "allowed", None)
        if allowed is None or not allowed(newurl):
            return None                             # urllib raises the 3xx as an HTTPError: a failed request
        new = super().redirect_request(req, fp, code, msg, headers, newurl)
        if new is not None:
            new.allowed = allowed
        return new


_opener = None              # made at the first request (its certificates take ~0.1 s to read), kept for the rest


def _open(request, allowed):
    """`request` sent (TIMEOUT_S), its redirects checked by `allowed(url)`."""
    global _opener
    if _opener is None:
        _opener = tls.opener(_Redirects())
    request.allowed = allowed
    return _opener.open(request, timeout=TIMEOUT_S)


# --- the fetcher ---------------------------------------------------------------------------------------------------- #
class Fetcher:
    def __init__(self, language, writer, settings=None, api=ANILIST_API, ytimg=YTIMG, image_hosts=IMAGE_HOSTS,
                 per_minute=PER_MINUTE, images_per_minute=IMAGES_PER_MINUTE, retry_s=RETRY_S, clock=time.monotonic,
                 sleep=None, background=True, data_dir=None, bilibili_hosts=BILIBILI_IMAGES):
        self.language = language
        self.data_dir = data_dir            # the library's data folder (None: `path_utils`' for the language)
        self.writer = writer
        self.settings = settings            # a function giving settings.json's values (None: `load_settings`)
        self.api = api
        self.ytimg = ytimg
        self.image_hosts = tuple(image_hosts)
        self.bilibili_hosts = tuple(bilibili_hosts)
        self.retry_s = retry_s
        self.clock = clock
        self.background = background        # False (tests): no thread — the caller runs `run_once()` itself
        self._wake = threading.Event()
        nap = sleep or self._nap
        self.api_gate = Throttle(per_minute, clock, nap, reserve=per_minute // 6)
        self.image_gate = Throttle(images_per_minute, clock, nap, reserve=images_per_minute // 6)
        self._cond = threading.Condition()
        self._queue = OrderedDict()         # work id -> Want, in the order asked
        self._later = {}                    # work id -> (when, Want): failed, asked again then
        self._done = set()                  # asked this session: fetched, no match, nothing to ask
        self._stop = False
        self._thread = None
        # 3.0.1 item 5: whether a show near its end is still airing — asked through this fetcher's own `_post` (its
        # throttle: one AniList budget; its headers; its switch), made and stopped with it (`app/services/airing.py`)
        self.airing = airing.Airing(language, self._post, self.on, background=background, find=self._match)

    # --- the window's side (any thread; returns at once) ----------------------------------------------------------- #
    def on(self):
        """Whether `covers_download` is True now (settings.json, read each time: the switch turned off stops the next
        request)."""
        try:
            if self.settings is not None:
                values = self.settings()
            else:
                from app import settings_manager
                values = settings_manager.load_settings()
            return (values or {}).get("covers_download") is True
        except Exception:
            return False

    def want(self, wants):
        """The titles that arrived or first show: each one this session hasn't asked, whose cover a fetch may give
        (`fetchable`), queued for the thread. -> how many queued (0 with the switch off: nothing is kept)."""
        if not self.on():
            return 0
        n = 0
        with self._cond:
            for w in wants:
                if w.id in self._done or w.id in self._queue or w.id in self._later or not fetchable(w):
                    continue
                self._queue[w.id] = w
                n += 1
            if n:
                self._start()
                self._cond.notify_all()
        return n

    def stop(self, timeout=5):
        with self._cond:
            self._stop = True
            self._cond.notify_all()
        self._wake.set()
        self.airing.stop(timeout=0)
        if self._thread is not None and self._thread is not threading.current_thread():
            self._thread.join(timeout)

    def remove_downloaded(self):
        """*Remove downloaded covers*: the writer clears the fetched records and deletes their files (`forget_covers`);
        what this session fetched may be fetched again (the switch still on); AniList's kept airing answers go too
        (3.0.1 item 5, A7). -> the command's number, or None."""
        with self._cond:
            self._done.clear()
            self._later.clear()
        self.airing.clear()
        number = self.writer.forget_covers()
        if number is not None:
            drop_window_pictures()
        return number

    def _start(self):
        if self.background and self._thread is None and not self._stop:
            self._thread = threading.Thread(target=self._run, name=f"covers-online-{self.language}", daemon=True)
            self._thread.start()

    def _nap(self, seconds):
        """The throttle's sleep: ended at once by `stop()` (the throttle then asks `_go`, and stops: never a loop on the
        set event)."""
        self._wake.wait(max(0.0, seconds))

    # --- the thread -------------------------------------------------------------------------------------------------- #
    def _run(self):
        while True:
            with self._cond:
                while not self._stop and not self._queue and not self._due():
                    soonest = min((t for t, _w in self._later.values()), default=None)
                    if soonest is None:
                        self._cond.wait()               # nothing queued: asleep until `want` or `stop` (S19)
                    else:
                        self._cond.wait(max(0.01, min(WAIT_S * 20, soonest - self.clock())))
                if self._stop:
                    return
            from app.services import gentle         # Haya-LD: a round waits for its turn (background work)
            gentle.wait_turn("covers", lambda: self._stop, self._nap)
            if self._stop:
                return
            gentle.working("covers", True)          # REST-TURN: its turn between two of Connect's episodes lasts its round
            try:
                self.run_once()
            except Exception as e:                  # the thread never dies of an error
                print(f"Covers online: a round failed: {e!r}")
            finally:
                gentle.working("covers", False)

    def _due(self):
        now = self.clock()
        return any(t <= now for t, _w in self._later.values())

    def run_once(self):
        """One round: the queued titles and the retries that are due — ids in batches, then videos, then title
        searches. -> how many covers were handed to the writer."""
        with self._cond:
            now = self.clock()
            for wid, (t, w) in list(self._later.items()):
                if t <= now and wid not in self._queue:
                    del self._later[wid]
                    self._queue[wid] = w
            todo = list(self._queue.values())
            self._queue.clear()
        if not todo:
            return 0
        if not self.on():
            return 0                                # switched off: nothing asked, nothing kept (a later want asks)
        if not self.writer.can_write():
            for w in todo:
                self._failed(w)
            return 0
        todo = [w for w in todo if not self._on_disk(w)]
        landed = 0
        ids = [w for w in todo if w.anilist_id]
        for at in range(0, len(ids), BATCH):
            landed += self._by_ids(ids[at:at + BATCH])
        for w in todo:
            if not w.anilist_id and w.video_id:
                landed += self._video(w)
            elif not w.anilist_id and w.kind == "bilibili":
                landed += self._bilibili(w)
            elif not w.anilist_id:
                landed += self._search(w)
        return landed

    def _on_disk(self, w):
        """(B2, D-1 *disk art first*) The art beside its files (`covers._scan_one`), looked at before AniList is asked:
        a title that arrived mid-session, which the open's scan never saw. True: recorded from disk, nothing asked."""
        if not (w.rel_paths or w.own_folders or w.own_books) or not covers._my_turn(self.writer, lambda: self._stop):
            return False
        work = covers.Work(w.id, tuple(w.rel_paths), w.cover_source, w.cover_ref, w.cover_path, w.cover_locked,
                           tuple(w.own_folders), tuple(w.own_books), w.own_away)
        try:
            found = covers._scan_one(self.language, self.data_dir or path_utils.get_data_path(self.language), work,
                                     self.writer)
        except Exception as e:                      # one title's trouble: asked online as before
            print(f"Covers online: work {w.id}'s folder couldn't be read: {e!r}")
            return False
        if found:
            self._finished(w)
        return found

    def _go(self):
        return not self._stop and self.on()

    def _failed(self, w):
        if not self._go():
            return                                  # switched off or stopped: dropped (a later `want` asks again)
        with self._cond:
            self._later[w.id] = (self.clock() + self.retry_s, w)

    def _finished(self, w):
        with self._cond:
            self._done.add(w.id)

    def _by_ids(self, chunk):
        if not self._go():
            return 0
        try:
            data = self._post({"ids": [int(w.anilist_id) for w in chunk]}, Q_IDS)
        except _Failed:
            for w in chunk:
                self._failed(w)
            return 0
        urls = {m.get("id"): _cover_url(m) for m in (data.get("Page") or {}).get("media") or () if isinstance(m, dict)}
        landed = 0
        for w in chunk:
            url = urls.get(int(w.anilist_id))
            if not url:
                self._finished(w)                   # AniList has no cover for it: the generated one stays
                continue
            landed += self._land(w, "anilist", str(w.anilist_id), url)
        return landed

    def _search(self, w):
        name, year = clean_title(w.title)
        if not name:
            self._finished(w)
            return 0
        if not self._go():
            return 0
        try:
            match = self._lookup(name, year)
            other = folder_name(w, name) if match is None else None
            if other is not None:                   # FINISHED-ROWS: its source folder's own name, asked once
                match = self._lookup(*other)
        except _Failed:
            self._failed(w)
            return 0
        if match is None or not _cover_url(match):
            self._finished(w)                       # no sure match: *Change cover…* offers the candidates
            return 0
        return self._land(w, "anilist", str(match["id"]), _cover_url(match))

    def _video(self, w):
        if not self._go():
            return 0
        cached = self._cached_video(w.video_id)     # the YouTube window's picture of it (`video_cover`): no request
        if cached is not None and "cache:" + cached != w.cover_path:
            return self._record(w, "youtube", w.video_id, cached)
        return self._land(w, "youtube", w.video_id, f"{self.ytimg}/vi/{w.video_id}/hqdefault.jpg")

    def _bilibili(self, w):
        """(BILIBILI s2, P7) A bilibili.com title's cover: its first video's thumbnail, the address its cue sidecar
        kept, from bilibili's image server only (`_image` refuses any other); none kept: nothing asked."""
        if not self._go():
            return 0
        found = bilibili_video(w)
        url = found and _sidecar_thumbnail(self.data_dir or path_utils.get_data_path(self.language), found[0])
        url = url and bilibili_image(url)
        host = (urlsplit(url or "").hostname or "").lower()
        if not url or not any(host == h or host.endswith("." + h) for h in self.bilibili_hosts if h):
            self._finished(w)
            return 0                                # (an address off bilibili's image server: never asked)
        return self._land(w, "bilibili", found[1], url)

    def _cached_video(self, video_id):
        """The covers cache's file of a YouTube video's thumbnail in this language — the name `_land` gives it — or
        None."""
        folder = path_utils.get_covers_cache_path()
        for source in ("youtube", "video"):         # a title's cover of it, then the window's (`video_cover`)
            for ext in (".jpg", ".png", ".webp", ".gif"):
                name = _cache_name(self.language, source, video_id, ext)
                if os.path.isfile(os.path.join(folder, name)):
                    return name
        return None

    def _land(self, w, source, ref, url):
        """The image at `url` into the cache, recorded as a background cover once the writer's queue is empty."""
        if not self._go():
            return 0                                # switched off (or stopped) inside a batch: no image more
        try:
            data, ext = self._image(url)
        except _Failed:
            self._failed(w)
            return 0
        name = _cache_name(self.language, source, ref, ext)
        if "cache:" + name == w.cover_path:         # its file went (S4): a new name, so the record — and the row — moves
            name = _cache_name(self.language, source, f"{ref}@{time.time_ns()}", ext)
        if not covers._write_whole(os.path.join(path_utils.get_covers_cache_path(), name), data):
            self._failed(w)
            return 0
        return self._record(w, source, ref, name)

    def _record(self, w, source, ref, name):
        """The cache's file `name` recorded as the title's background cover once the writer's queue is empty."""
        if not covers._my_turn(self.writer, lambda: self._stop):
            return 0
        self._finished(w)
        return 1 if self.writer.set_cover(w.id, source, ref=ref, path="cache:" + name, auto=True) is not None else 0

    # --- the YouTube window's picture (Sonic 2026-11-02, Mado-Y2) ---------------------------------------------------- #
    def video_cover(self, video_id):
        """(A worker's call: waits for its answer.) The thumbnail of the YouTube video the window downloads, as a
        'cache:<name>' path — the file already in the cache (fetched for the window, or a title's cover) with no
        request; else fetched as `_video` fetches a title's (`i.ytimg.com/vi/<id>/hqdefault.jpg`: its throttle — the
        background's share, never the slots kept for the user's own asks —, its headers) and kept in the cache as
        `video-<hash>` (recorded nowhere; *Remove downloaded covers* deletes it). None, quietly: `covers_download` off
        or the fetcher stopped (nothing sent, the cache not read), not a video's id, offline or failed."""
        if not _VIDEO_ID.fullmatch(str(video_id or "")) or not self._go():
            return None
        cached = self._cached_video(video_id)
        if cached is not None:
            return "cache:" + cached
        try:
            data, ext = self._image(f"{self.ytimg}/vi/{video_id}/hqdefault.jpg")
        except _Failed:
            return None
        name = _cache_name(self.language, "video", video_id, ext)
        if not covers._write_whole(os.path.join(path_utils.get_covers_cache_path(), name), data):
            return None
        return "cache:" + name

    # --- an opened title's wide picture (FIN-ART) --------------------------------------------------------------------- #
    def wide(self, w):
        """(A worker's call: waits for its answer.) The file of a title's wide picture: kept, or asked now, the way
        `video_cover` asks. None, quietly: it has none (remembered), nothing to ask by, `covers_download` off, offline."""
        source, ref = _wide_ref(w)
        if ref is None or not self._go():
            return None
        kept = _wide_file(self.language, source, ref, IMAGE_EXTS)
        none = _wide_file(self.language, source, ref, (".none",))
        if kept is not None or none is not None and time.time() - os.path.getmtime(none) < NONE_DAYS * 86400:
            return kept
        try:
            if source == "youtube":
                url = f"{self.ytimg}/vi/{ref}/maxresdefault.jpg"
            else:
                media = (self._post({"ids": [int(ref)]}, Q_IDS).get("Page") or {}).get("media") or ()
                url = next((m.get("bannerImage") for m in media if isinstance(m, dict) and m.get("id") == int(ref)), None)
            data, ext = self._image(url) if url else (b"", ".none")
        except _NotThere:
            data, ext = b"", ".none"
        except _Failed:
            return None
        path = os.path.join(path_utils.get_covers_cache_path(), _cache_name(self.language, "banner", f"{source}:{ref}", ext))
        return path if covers._write_whole(path, data) and data else None

    # --- requests ---------------------------------------------------------------------------------------------------- #
    def _find(self, name, first=False):
        data = self._post({"search": name}, Q_SEARCH, first)
        return [m for m in (data.get("Page") or {}).get("media") or () if isinstance(m, dict)]

    def _lookup(self, name, year, first=False):
        """The gate's one answer for a cleaned name, or None: AniList asked the name as it is (a season's own title can
        sit past a franchise's first page without it), then — only when the gate takes none of those answers and the
        name says a season or part — the name without it (`search_text`: AniList finds nothing for `Mushoku Tensei
        Season 1`). Raises when AniList didn't answer (`_post`)."""
        match = gate(name, self._find(name, first), year)
        text = search_text(name)
        if match is None and text != name:
            match = gate(name, self._find(text, first), year)
        return match

    def _match(self, title):
        """(Airing's thread; Sonic 2026-11-02, item 2) A title's AniList id by its cleaned name — the covers' own search
        and gate (`_lookup`) — or None: no name to ask by, or no one sure answer. Raises when AniList didn't answer."""
        name, year = clean_title(title)
        if not name:
            return None
        match = self._lookup(name, year)
        return match.get("id") if match is not None and isinstance(match.get("id"), int) else None

    def _post(self, variables, query, first=False):
        """AniList's answer's `data` for `query` with `variables` (the only values sent: ids, or a cleaned title).
        `first`: the user's own ask (ahead of the background queue). The switch asked again after the throttle's wait."""
        if not self.api_gate.wait(self._go, first) or not self._go():
            raise _Failed()
        body = json.dumps({"query": query, "variables": variables}, ensure_ascii=False).encode("utf-8")
        request = urllib.request.Request(self.api, data=body, method="POST", headers={
            "User-Agent": _user_agent(), "Content-Type": "application/json", "Accept": "application/json"})
        try:
            with _open(request, self._allowed) as r:
                raw = r.read(MAX_JSON + 1)
            if len(raw) > MAX_JSON:
                raise ValueError("too long")
            out = json.loads(raw.decode("utf-8"))
            data = out.get("data") if isinstance(out, dict) else None
            if not isinstance(data, dict):
                raise ValueError("no data")
            return data
        except (OSError, ValueError, urllib.error.URLError) as e:   # offline, refused, 4xx / 5xx, not an answer
            print(f"Covers online: AniList didn't answer ({type(e).__name__})")
            raise _Failed() from e

    def _allowed(self, url):
        """Whether a request (or a redirect) may go to `url`: AniList's API or image hosts, or YouTube's thumbnails —
        over https (plain http only to this machine: the tests' fake server)."""
        parts = urlsplit(url or "")
        host = (parts.hostname or "").lower()
        hosts = self.image_hosts + self.bilibili_hosts + tuple((urlsplit(u).hostname or "").lower()
                                                               for u in (self.ytimg, self.api))
        scheme_ok = parts.scheme == "https" or (parts.scheme == "http" and host == "127.0.0.1")
        return scheme_ok and any(host == h or host.endswith("." + h) for h in hosts if h)

    def _image(self, url, first=False):
        """(bytes, ext) of the image at `url` — an AniList image host's or YouTube's, nowhere else (nor redirected
        anywhere else)."""
        if not self._allowed(url):
            raise _Failed()
        if not self.image_gate.wait(self._go, first) or not self._go():
            raise _Failed()
        request = urllib.request.Request(url, headers={"User-Agent": _user_agent()})   # no Referer, no cookie
        try:
            with _open(request, self._allowed) as r:
                data = r.read(covers.MAX_IMAGE + 1)
        except (OSError, ValueError, urllib.error.URLError) as e:
            if getattr(e, "code", None) == 404:
                raise _NotThere() from e
            print(f"Covers online: an image didn't come ({type(e).__name__})")
            raise _Failed() from e
        ext = covers.image_ext(data) if len(data) <= covers.MAX_IMAGE else None
        if ext is None:
            raise _Failed()
        return data, ext

    # --- *Change cover…* (a worker's calls: each waits for its answer) ------------------------------------------------ #
    def candidates(self, want, n=CANDIDATES):
        """The top `n` AniList answers for the title's cleaned name ([Candidate], AniList's order); [] when AniList
        found nothing (or the name cleans to nothing to search by); None when nothing was asked — `covers_download` off
        or the fetcher stopped, before or during the search. Raises `LookupFailed` when the search didn't answer
        (offline, a server's error): a press that asked says so, never "nothing found"."""
        name, _year = clean_title(want.title)
        if not self._go():
            return None
        if not name:
            return []
        try:
            media = self._find(name, first=True)
            if not media and search_text(name) != name:     # nothing for `… Season 1`: the show's entries
                media = self._find(search_text(name), first=True)
        except _Failed as e:
            if not self._go():                      # switched off or stopped while it waited: nothing was asked
                return None
            raise LookupFailed() from e
        out = []
        for m in media:
            url = _cover_url(m)
            if url:
                t = m.get("title") or {}
                out.append(Candidate(m.get("id"), url, t.get("native") or t.get("romaji") or t.get("english") or "",
                                     _year_of(m), m.get("format")))
        return out[:n]

    def pick(self, want, candidate, writer=None):
        """A candidate chosen: its image fetched and kept as the user's (locked, on the Undo stack). -> the record's
        path ('user:<name>'), or None (switched off, offline, not an image, a store that can't take it)."""
        writer = writer or self.writer
        if not self._go() or not writer.can_write():
            return None
        try:
            data, _ext = self._image(candidate.cover_url, first=True)
        except _Failed:
            return None
        return covers.keep_user_bytes(self.language, want.id, data, writer, current=want.cover_path,
                                      source="anilist", ref=str(candidate.id))

    def refused(self, link):
        """What `paste` would answer at once, asking nothing: 'not_a_link', 'off', 'no_key' — or None (it would fetch).
        The window answers these at the press, with no pending (an instant answer needs none)."""
        found = parse_link(link)
        if found is None:
            return "not_a_link"
        if not self._go():
            return "off"
        if found[0] == "tmdb":
            return "no_key"                         # the seam: TMDB comes with its key (01 §1.3 *Duties*)
        return None

    def paste(self, want, link, writer=None):
        """*Paste a link*: an AniList, TMDB or YouTube link's cover kept as the user's. -> (path, None), or (None, why):
        'not_a_link' (any other text), 'off' (`covers_download` off), 'no_key' (TMDB: no key in 3.0's first cut),
        'failed' (offline, nothing there, a store that can't take it)."""
        why = self.refused(link)
        if why is not None:
            return None, why
        kind, ref = parse_link(link)
        writer = writer or self.writer
        if not writer.can_write():
            return None, "failed"
        if kind == "anilist":
            try:
                media = (self._post({"ids": [ref]}, Q_IDS, first=True).get("Page") or {}).get("media") or ()
            except _Failed:
                return None, "failed"
            url = next((_cover_url(m) for m in media if isinstance(m, dict) and m.get("id") == ref), None)
        else:
            url = f"{self.ytimg}/vi/{ref}/hqdefault.jpg"
        if not url:
            return None, "failed"
        try:
            data, _ext = self._image(url, first=True)
        except _Failed:
            return None, "failed"
        path = covers.keep_user_bytes(self.language, want.id, data, writer, current=want.cover_path,
                                      source=kind, ref=str(ref))
        return (path, None) if path else (None, "failed")


def fetchable(want):
    """Whether a fetch may give this title a cover: no cover yet (or the generated one, unlocked), or its own online
    record whose cached file *Remove downloaded covers* took; never a locked, user or disk cover — and something to ask
    by: an AniList id, a YouTube video's id, or a name AniList may know (not a book, not bilibili, not a title its user
    calls something other than anime)."""
    if want.cover_locked:
        return False
    if want.cover_source not in _OPEN and not (want.cover_source in ("anilist", "youtube", "bilibili")
                                               and _gone(want.cover_path)):
        return False
    if want.anilist_id or want.video_id:
        return True
    if want.kind == "bilibili":                     # (BILIBILI s2) a bilibili.com video's thumbnail; never bilibili.tv's
        return bilibili_video(want) is not None
    return want.kind == "subtitle" and by_title(want.title, want.media_type)


def bilibili_video(want):
    """(BILIBILI s2) A bilibili.com title's first video -> (its transcript's rel path, its id `BV…`), or None (a
    bilibili.tv title — its id all digits —, or none named by the downloader's `[bilibili-<id>]`)."""
    for rel in want.rel_paths or ():
        m = path_utils._BILIBILI_ID_RE.search(os.path.splitext(str(rel).rsplit("/", 1)[-1])[0])
        if m and m.group(1).startswith("BV"):
            return rel, m.group(1)
    return None


def _sidecar_thumbnail(data_dir, rel):
    """The thumbnail address the downloader kept in a transcript's cue sidecar, or None."""
    try:
        with open(os.path.splitext(os.path.join(data_dir, *str(rel).split("/")))[0] + path_utils.SIDECAR_SUFFIX,
                  encoding="utf-8") as f:
            url = json.load(f).get("thumbnail")
    except (OSError, ValueError, AttributeError, RecursionError):
        return None
    if not isinstance(url, str) or not url.startswith(("https://", "http://")) or any(c <= " " for c in url):
        return None
    return url


def bilibili_image(url):
    """bilibili's image server asked over https (yt-dlp gives its thumbnails as http://i0.hdslb.com/…); any other
    address as it is, for the gate (`Fetcher._allowed`) to refuse."""
    parts = urlsplit(url or "")
    host = (parts.hostname or "").lower()
    if parts.scheme == "http" and any(host == h or host.endswith("." + h) for h in BILIBILI_IMAGES):
        return "https://" + url[len("http://"):]
    return url


def by_title(title, media_type):
    """Whether AniList may be asked a title by its name: a name it cleans to, of a title not called something other
    than anime (`NOT_ANIME`) — the covers' rule, and the airing asks' for a show with no id (`airing.title_of`)."""
    return media_type not in NOT_ANIME and bool(clean_title(title)[0])


def _gone(path):
    """No cached file: no path, or a 'cache:' one whose file went (another library's *Remove*, an Undo to an old
    record: S3 / S4)."""
    if not path:
        return True
    if not str(path).startswith("cache:"):
        return False
    target = covers._named(path_utils.get_covers_cache_path(), str(path)[len("cache:"):])
    return target is not None and not os.path.exists(target)


# --- W3.2 L3: the window's asks ------------------------------------------------------------------------------------- #
def wants_for(store, work_ids, chunk=500):
    """[Want] for these works only (the titles the window paints or that arrived — never the library), read through
    `store` (this thread's handle) in one read transaction: their rows and their files' source types."""
    items, works = covers.rows_for(store, work_ids, chunk)
    return wants_from(items, works, covers.originals(store, work_ids))
# --- end W3.2 L3
