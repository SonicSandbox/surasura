# SPDX-License-Identifier: GPL-3.0-or-later
"""
Core transcript extraction for the Surasura YouTube Downloader.

Drives the managed yt-dlp binary (see ytdlp_manager) via its CLI, so the tool
keeps working as YouTube changes (one-click "Update yt-dlp"). Writes clean .txt
transcripts into the active language's Processed folder.

Grouping (3.0.12, Kura-PR2: a channel is a folder, so the library titles a channel's videos as one show):
  - a YouTube video, alone or with others -> "YouTube/<Channel>/" (the language folder's `YOUTUBE_FOLDER`)
  - a YouTube playlist                    -> "YouTube/<Channel>/<PlaylistTitle>/"
  - bilibili.tv (it names no uploader)    -> a season "Processed/<Show> (playlist)/", an episode straight into
    Processed, as before
  - bilibili.com (BILIBILI, 3.0.27)       -> "Bilibili/<Uploader>/", a collection or a multi-part video
    "Bilibili/<Uploader>/<Title>/" (the language folder's `BILIBILI_FOLDER`)

Caption resolution mirrors the original tool: manual -> native auto -> auto-
translation, for the chosen language.

bilibili.tv links work too, with no account (see site_of): same flow, SRT captions instead of
WebVTT, and files named "<Title> [bilibili-<id>]". bilibili.com links (BILIBILI, 3.0.27; Sonic 2026-12-08) are read
signed in as the learner — that site gives subtitles only to signed-in users — and only once they chose a sign-in
(`bilibili_cookies`: a browser yt-dlp reads it from, or a cookies.txt file) and ticked bilibili's own risk box; else
they are turned away before any call, saying how. Surasura keeps only the browser's name or the file's place: yt-dlp
reads the sign-in at each call, and neither is ever logged.
"""

import calendar
import contextlib
import os
import re
import glob
import json
import subprocess
import tempfile
import threading
import time
from urllib.parse import parse_qs, urlsplit

from app import youtube_hold

from . import ytdlp_manager

# Alpha 8 (Sonic's try: Download seemed to hang): a probe gets this long; a download that writes nothing new this long
# has stalled — its yt-dlp child is ended, what came in is kept, and the run says why.
PROBE_S = 120
STALL_S = 120
FIRST_S = 300           # … before its first file (a channel's listing comes first): this long
LIST_S = 30             # (Mado-Q) setup's read of a video's playlist, for its place: past it, the video alone

INVALID_FS = re.compile(r'[<>:"/\\|?*\x00-\x1f]')
TAG = re.compile(r'<[^>]+>')

# Friendly name -> caption spec (native codes best-first, translation prefix).
# 'ai' (BILIBILI): bilibili.com's own speech recognition, which yt-dlp files among the subtitles — read after the
# uploader's and YouTube's own, as automatic (Sonic's B4). bilibili's comments (`danmaku`) are in no list: never read.
LANGS = {
    'Japanese': {'native': ['ja', 'ja-orig'], 'prefix': 'ja', 'ai': ['ai-ja']},
    'Chinese':  {'native': ['zh-Hans', 'zh-Hant', 'zh', 'zh-CN', 'zh-TW', 'zh-HK', 'zh-orig'],
                 'prefix': 'zh-Hans', 'ai': ['ai-zh']},
    'English':  {'native': ['en', 'en-US', 'en-GB', 'en-orig'], 'prefix': 'en', 'ai': ['ai-en']},
}
DEFAULT_LANG = 'Japanese'

# app target_language code -> friendly LANGS key (used to default the dropdown).
LANG_BY_CODE = {'ja': 'Japanese', 'zh': 'Chinese', 'en': 'English'}

# --- Sites ---------------------------------------------------------------------------------------- #
# bilibili.tv (Bilibili's international site) needs no account: where a show is licensed for the
# viewer's region, its subtitles are plain text tracks, Chinese included. bilibili.com (the mainland
# site) only gives subtitles to signed-in users — measured: 0 of 20 popular videos without a login —
# so its links are read signed in, and turned away up front (saying how) until the learner has chosen a
# sign-in and ticked its box, instead of failing later as "no captions". The bilibili.tv pattern is
# yt-dlp's own, so both agree on what counts.
BILIBILI_TV_RE = re.compile(r'^https?://(?:www\.)?bili(?:bili\.tv|intl\.com)/', re.I)
# (s3) The host itself, however the link is written — no scheme (a pasted `www.…`), a sign-in part, a port, the query
# or fragment straight after it — so bilibili.com's gate can never be passed by a spelling; a lookalike host isn't it.
BILIBILI_COM_RE = re.compile(r'^(?:https?://)?(?:[^/?#@\s]*@)?(?:[\w-]+\.)*(?:bilibili\.com|b23\.tv)(?::\d+)?(?:[/?#]|$)',
                             re.I)


def site_of(url):
    """'bilibili' (bilibili.tv), 'bilibili.com' (the mainland site, read signed in) or 'youtube'."""
    url = (url or '').strip()
    if BILIBILI_TV_RE.match(url):
        return 'bilibili'
    if BILIBILI_COM_RE.match(url):
        return 'bilibili.com'
    return 'youtube'


# Alpha 8 (setup's YouTube): a link setup takes — YouTube's or bilibili.tv's own address; yt-dlp would try any page.
YOUTUBE_RE = re.compile(r'^https?://(?:(?:www|m|music)\.)?(?:youtube\.com|youtu\.be)/', re.I)


def is_supported(url):
    """A YouTube, bilibili.tv or bilibili.com link (bilibili.com's sign-in and tick are `extract`'s to ask)."""
    url = (url or '').strip()
    return bool(YOUTUBE_RE.match(url) or BILIBILI_TV_RE.match(url) or BILIBILI_COM_RE.match(url))


_LINK = re.compile(r'https?://[\w.~:/?#\[\]@!$&\'()*+,;=%-]+', re.I)


def link_in(text):
    """(BILIBILI) The link a pasted line holds: the line itself when it is one (or a bare `www.…`, which setup makes a
    link), else the first http(s) link in it — bilibili's Share button copies `【<title>】 https://b23.tv/…`."""
    line = (text or '').strip()
    if not line or re.match(r'^https?://', line, re.I) or not re.search(r'https?://', line, re.I):
        return line
    found = _LINK.search(line)
    return found.group(0) if found else line


# --- (BILIBILI) bilibili.com's sign-in: `bilibili_cookies` is a browser's name (yt-dlp reads its cookie store at the
# call: `--cookies-from-browser`) or a cookies.txt file's place (`--cookies`). Neither is a secret's content; the file's
# place is still never logged (Send report zips the log) — `_quiet` takes it out of every line yt-dlp says.
BROWSERS = ('firefox', 'chrome', 'edge', 'brave', 'chromium', 'opera', 'vivaldi', 'whale', 'safari')


def login_args(cookies):
    """yt-dlp's sign-in flags for `bilibili_cookies` ([] when none is chosen)."""
    value = str(cookies or '').strip()
    if not value:
        return []
    if value.lower() in BROWSERS:
        return ['--cookies-from-browser', value.lower()]
    return ['--cookies', value]


# PROVISIONAL (learner-visible): bilibili.com turned away before any call, and why
BILIBILI_NO_TICK = ("bilibili.com downloads sign in as you: tick “I understand the risks to my bilibili account” in "
                    "⋯ first — {url}")
BILIBILI_NO_LOGIN = ("bilibili.com gives subtitles only to signed-in users: choose how Surasura signs in (Firefox, or "
                     "a cookies.txt file) in ⋯ › bilibili.com sign-in — {url}")
BILIBILI_NOT_SIGNED_IN = ("bilibili.com: not signed in, so it gave no subtitles — sign in to bilibili.com in your browser "
                          "again (or export a new cookies.txt), then download again")
# yt-dlp's words when the sign-in itself can't be read -> what the learner is told (Anki Miner's three kinds, + the file)
_LOGIN_TROUBLES = (
    (('could not copy',), "your browser's sign-in can't be read while the browser is open: close it and download "
                          "again, or choose a cookies.txt file in ⋯"),
    (('decrypt', 'dpapi', 'app-bound'), "Windows can't decrypt that browser's sign-in: sign in to bilibili.com in "
                                        "Firefox, or choose a cookies.txt file in ⋯"),
    (('could not find firefox',), "no Firefox sign-in was found on this computer: sign in to bilibili.com in Firefox, "
                                  "or choose a cookies.txt file in ⋯"),
    (('cookies file', 'netscape', 'load cookies'), "your cookies.txt file can't be read: export it again from your "
                                                   "browser and choose it in ⋯"),
)
_NOT_SIGNED_IN = re.compile(r'available when logged in|only available (?:to|for) logged[- ]in|login required', re.I)


def _login_trouble(message):
    """The plain words for a sign-in yt-dlp couldn't read, or None."""
    text = str(message or '').lower()
    for needles, plain in _LOGIN_TROUBLES:
        if any(n in text for n in needles):
            return plain
    return None


def _quiet(text, cookies):
    """yt-dlp's words with the cookies file's place taken out (written either way round, or as Python's error text
    writes it: its repr, every backslash doubled)."""
    text = str(text or '')
    value = str(cookies or '').strip()
    if value and value.lower() not in BROWSERS:
        back = value.replace('/', '\\')
        for form in sorted({back.replace('\\', '\\\\'), value, value.replace('\\', '/'), back}, key=len, reverse=True):
            text = text.replace(form, 'your cookies.txt file')
    return text


def bilibili_access(settings):
    """(BILIBILI) The window's settings -> what `extract` asks bilibili.com with: {"cookies", "acknowledged"}."""
    settings = settings if hasattr(settings, 'get') else {}         # (the settings service's frozen mapping too)
    return {'cookies': str(settings.get('bilibili_cookies') or '').strip(),
            'acknowledged': settings.get('bilibili_risk_acknowledged') is True}


# What yt-dlp says, in plain words (alpha 8: the setup line and the window's last line): the first that matches.
_PLAIN = (
    (('getaddrinfo', 'Failed to resolve', 'Name or service not known', 'No route to host', 'Network is unreachable',
      'timed out', 'Connection refused', 'Connection reset', 'Unable to download webpage', 'Unable to download API'),
     "YouTube couldn't be reached: check your internet connection"),
    (('Private video', 'Video unavailable', 'This video is unavailable', 'has been removed', 'does not exist'),
     "the video is private or no longer there"),
    (('Sign in to confirm your age', 'age-restricted'), "the video is age-restricted: YouTube needs a sign-in"),
    (('Unsupported URL', 'is not a valid URL'), "that isn't a YouTube or bilibili.tv link"),
)


RATE_LIMITED = "YouTube is turning requests away for now (too many, or its bot check): try again later"
# (HOLD-WHY) one request YouTube turned away (HTTP 429), when its video's wait isn't known: that video's alone (s3:
# asked again by itself soon, `qt_window._again`)
VIDEO_BUSY = youtube_hold.VIDEO_HEAD + " — again soon"
BILIBILI_RATE_LIMITED = ("bilibili.com is turning requests away for now (too many, or its risk control): try again "
                         "later")                       # (s3, PROVISIONAL) its refusal with no hold kept (unwritable)


def plain_reason(message, youtube=True, site=None):
    """yt-dlp's error, in plain words where it is a known one; else its own first 200 characters. `youtube`: the call
    was YouTube's (a refusal is said as the hold it began, Yt-B); bilibili.tv's is said as it was. `site` (BILIBILI):
    whose hold a refusal began, when it was another held site's (`youtube_hold.BILIBILI`)."""
    text = str(message or '').strip()
    held_site = site or (youtube_hold.YOUTUBE if youtube else None)
    if held_site and youtube_hold.refused(text, held_site):
        until = youtube_hold.held(site=held_site)                           # (Yt-B) the hold, with its end
        if until:
            return youtube_hold.words(until, site=held_site)
        return BILIBILI_RATE_LIMITED if held_site == youtube_hold.BILIBILI else RATE_LIMITED
    if held_site == youtube_hold.YOUTUBE and youtube_hold.busy(text):     # (HOLD-WHY) one video's own wait
        found = _errors(text)
        until = youtube_hold.backed_off(found[0][0]) if found and found[0][0] else None
        return youtube_hold.video_words(until) if until else VIDEO_BUSY
    if _looks_rate_limited(text):                   # (bilibili.tv's, said as it was)
        return BILIBILI_RATE_LIMITED if held_site == youtube_hold.BILIBILI else RATE_LIMITED
    for needles, plain in _PLAIN:
        if any(n in text for n in needles):
            return plain
    errors = _errors(text)
    return (errors[0][1] if errors else text)[:200] or 'nothing readable'


SLOW = "YouTube didn't answer in {seconds} seconds"
TIMED_OUT = "one YouTube run went past {minutes} minutes and was ended: what came in is kept"


def transient(problem):
    """(Alpha 8, a playlist's rest) Is a run's plain-words problem one a later try may not meet — no connection, YouTube
    turning requests away or slow to answer, a stalled download or one past its time? (A private or deleted video, or
    no captions, stays so.)"""
    text = str(problem or '')
    return (text.endswith(_PLAIN[0][1]) or text.endswith(RATE_LIMITED) or youtube_hold.is_words(text) or
            youtube_hold.VIDEO_HEAD in text or
            any(words.split('{', 1)[0] in text for words in (STALLED, SLOW, TIMED_OUT)))


# YouTube's lists no one else can read or that never end: a Mix (RD…), Watch later, Liked, a channel's uploads (UL…,
# UU…: a channel is its first video only), the music app's own: their link's other videos are never fetched
_NOT_PLAYLISTS = ('RD', 'WL', 'LL', 'LM', 'UL', 'UU')     # UU…: a channel's "Play all" (its uploads), a channel


def playlist_link(url):
    """(Alpha 8, setup) The YouTube playlist a link names (`watch?v=…&list=PL…`, `playlist?list=PL…`) as its own
    page's address, or None: no list, a Mix or another list no one else can read (`_NOT_PLAYLISTS`), not YouTube."""
    url = (url or '').strip()
    if url and not re.match(r'^https?://', url, re.I):
        url = f"https://{url}"
    if not YOUTUBE_RE.match(url):
        return None
    listed = (parse_qs(urlsplit(url).query).get('list') or [''])[0].strip()
    if not re.fullmatch(r'[A-Za-z0-9_-]{10,}', listed) or listed.upper().startswith(_NOT_PLAYLISTS):
        return None
    return f"https://www.youtube.com/playlist?list={listed}"


# --------------------------------------------------------------------------- #
# Pure helpers (no network) — these are what the module tests exercise.
# --------------------------------------------------------------------------- #
def slug(name, limit=150):
    """Make a filesystem-safe name fragment from a title."""
    name = INVALID_FS.sub('', name or '').strip().rstrip('.')
    name = re.sub(r'\s+', ' ', name)
    return name[:limit].strip() or 'untitled'


# Names Windows keeps for its devices, with or without an extension: a folder of one can't be made (`CON`, `NUL.txt`)
RESERVED_FS = re.compile(r'^(con|prn|aux|nul|com[0-9]|lpt[0-9])(\..*)?$', re.I)


def folder_name(name, limit=80):
    """A channel's or a playlist's folder (Kura-PR2): `slug`'s name — a channel of only marks is "untitled" — and
    one Windows keeps for a device (`CON`, `COM1`…) with an underscore after it, so it can always be made, on any
    system (the library may move between them)."""
    out = slug(name, limit).rstrip('. ') or 'untitled'
    return f"{out}_" if RESERVED_FS.match(out) else out


def _fmt_date(yyyymmdd):
    if yyyymmdd and len(yyyymmdd) == 8 and yyyymmdd.isdigit():
        return f"{yyyymmdd[0:4]}-{yyyymmdd[4:6]}-{yyyymmdd[6:8]}"
    return yyyymmdd or ""


def _duration(info):
    s = info.get('duration_string')
    if s:
        return s
    d = info.get('duration')
    if not d:
        return ''
    d = int(d)
    h, m, sec = d // 3600, (d % 3600) // 60, d % 60
    return f'{h}:{m:02d}:{sec:02d}' if h else f'{m}:{sec:02d}'


def channel_of(info):
    return info.get('channel') or info.get('uploader') or 'Unknown'


def ts_seconds(stamp):
    """'00:12:03' / '12:03.400' -> whole seconds. None if it isn't a timestamp."""
    parts = str(stamp).strip().split('.')[0].split(':')
    try:
        nums = [int(p) for p in parts]
    except ValueError:
        return None
    while len(nums) < 3:
        nums.insert(0, 0)
    h, m, s = nums[-3:]
    return h * 3600 + m * 60 + s


def clean_vtt(raw, keep_timestamps=False):
    """Strip a WebVTT (or SRT) file down to clean text lines (dedupes auto-caption roll-up)."""
    return [line for line, _sec in clean_vtt_cues(raw, keep_timestamps)]


def clean_vtt_cues(raw, keep_timestamps=False):
    """As clean_vtt, but each line is paired with its start time in seconds (None if unknown).

    The times are what the report's source badge turns into a `youtu.be/...?t=` link. They're kept
    SEPARATE from the text so the transcript can stay one flowing paragraph — the timestamped
    display format puts one cue per line, and a line break is a hard sentence boundary in Japanese,
    so writing times inline visibly degrades the example sentences.

    Reads SRT too (bilibili.tv's format): its cue numbers are dropped like any bare number, and its
    '00:01:02,500' timestamps use a comma where WebVTT uses a dot."""
    return [(text, sec) for text, sec, _fine in caption_lines(raw, keep_timestamps)]


_STAMP_RE = re.compile(r'(?:(\d+):)?(\d+):(\d+)[.,](\d+)')
_WORD_STAMP_RE = re.compile(r'<(\d+:\d+:\d+\.\d+)>')


def _stamp_ms(stamp):
    """'00:12:03.400' / '12:03,400' -> milliseconds. None if it isn't a timestamp."""
    m = _STAMP_RE.search(stamp)
    if m is None:
        return None
    h, mins, secs, part = m.groups()
    return (int(h or 0) * 3600 + int(mins) * 60 + int(secs)) * 1000 + int(part[:3].ljust(3, '0'))


def _words_ms(line, text, start):
    """Where YouTube's automatic captions say each word of `line` (its `<00:00:01.200>` tags) -> [letters of `text`
    before the word, ms after `start`, ...], flat; [] with none, or a tag before the line's start."""
    marks, seen = [], 0
    for part in re.split(r'(<\d+:\d+:\d+\.\d+>)', line):
        tag = _WORD_STAMP_RE.fullmatch(part)
        if tag is None:
            seen += len(TAG.sub('', part))
            continue
        at = _stamp_ms(tag.group(1))
        if at < start or (marks and at < start + marks[-1]):
            return []
        if seen < len(text):
            marks += [seen, at - start]
    return marks


def caption_lines(raw, keep_timestamps=False):
    """`clean_vtt_cues`' lines, each with its finer times (LINE-SOUND: the journey's ▶ on a YouTube line) ->
    [(text, whole seconds, [start ms, end ms, words] or None)]: the cue's own start and end, and an automatic
    caption's word times (`_words_ms`)."""
    out, last, cur_ts = [], None, None
    cue_start, start_ms, end_ms = None, None, None
    for line in raw.splitlines():
        s = line.strip()
        if not s or s == 'WEBVTT':
            continue
        if s.startswith(('Kind:', 'Language:', 'NOTE')):
            continue
        if '-->' in s:
            cur_ts = s.split('-->')[0].strip().replace(',', '.').split('.')[0]
            cue_start = ts_seconds(cur_ts)
            start_ms, end_ms = (_stamp_ms(side) for side in s.split('-->', 1))
            continue
        tagged = s
        s = TAG.sub('', s).replace('&nbsp;', ' ').strip()
        if not s or s.isdigit():
            continue
        if s == last:
            continue
        last = s
        fine = [start_ms, end_ms, _words_ms(tagged, s, start_ms)] \
            if start_ms is not None and end_ms is not None and end_ms > start_ms else None
        if keep_timestamps and cur_ts:
            out.append((f'[{cur_ts}] {s}', cue_start, fine))
            cur_ts = None
        else:
            out.append((s, cue_start, fine))
    return out


def resolve_caption(info, spec):
    """Pick the best caption code + kind for the chosen language from an info dict.

    Returns (lang_code, kind) or (None, None). kind: manual / native auto / auto-translated.
    """
    subs = info.get('subtitles') or {}
    autos = info.get('automatic_captions') or {}
    # 1. manual (human) subtitles
    for c in spec['native']:
        if c in subs:
            return c, 'manual'
    # 2. native auto-generated
    for c in spec['native']:
        if c in autos:
            return c, 'native auto'
    # 2b. (BILIBILI) bilibili.com's own speech recognition (`ai-zh`), filed among its subtitles: automatic (Sonic's B4)
    for c in spec.get('ai', ()):
        if c in subs or c in autos:
            return c, 'native auto'
    # 3. auto-translation, preferring the video's original source language
    prefix = spec['prefix']
    orig = info.get('language')
    if orig:
        cand = f'{prefix}-{orig}'
        if cand in autos:
            return cand, 'auto-translated'
    trans = sorted(k for k in autos if k == prefix or k.startswith(prefix + '-'))
    if trans:
        return trans[0], 'auto-translated'
    return None, None


def build_text(info, body, language, kind):
    """Plain-text output: a light header followed by the transcript."""
    title = info.get('title') or 'Untitled'
    channel = channel_of(info)
    url = info.get('webpage_url') or info.get('original_url') or ''
    published = _fmt_date(info.get('upload_date', ''))
    dur = _duration(info)
    header = [
        title,
        f'{channel} | {published} | {dur}',
        f'Captions: {language} ({kind})',
        url,
        '',
        '-' * 60,
        '',
    ]
    return '\n'.join(header) + body + '\n'


def transcript_name(info, site, channel_first):
    """A transcript's file name, "<channel> - <title> [<id>].txt" (`channel_first`; bilibili.tv names no uploader):
    the one rule for the downloader's runs and Ukai's page captions (UKAI-CAPTIONS, `modules/ukai/captions.py`)."""
    vid = info.get('id', '')
    title = info.get('title') or info.get('id') or 'unknown'
    # A distinct token, not a bare number: "[20240101]" and fansub CRCs are bracketed
    # digits too. It is what tells the app this is a bilibili.tv transcript.
    token = f"[bilibili-{vid}]" if site in ('bilibili', 'bilibili.com') else f"[{vid}]"
    stem = f"{title} {token}".strip()
    if channel_first and site != 'bilibili':   # bilibili.tv names no uploader to prefix
        stem = f"{slug(channel_of(info), 60)} - {stem}"
    out_stem = slug(stem)
    if not out_stem.endswith(token):
        # Too long, and slug() cut from the END — through the id. Shorten the title
        # instead: the id is how the app knows this file (the "already in your library"
        # check, cue backfill, the source badge), and without it two long titles from
        # one channel could share a name and the second overwrite the first.
        head = slug(stem[:-len(token)].rstrip(), 150 - len(token) - 1)
        out_stem = f"{head} {token}"
    return out_stem + '.txt'


# Written beside each transcript so the report can turn a sentence into a "jump to this moment"
# link. Not content (the analyzer only reads .txt/.md/.srt/.ass), so it is inert everywhere else.
# The suffix lives in the core so the report can read a sidecar without importing this module.
from app.path_utils import SIDECAR_SUFFIX


def sidecar_path(txt_path):
    """The cue sidecar that belongs to a transcript: 'foo.txt' -> 'foo.surasura.json'."""
    return os.path.splitext(txt_path)[0] + SIDECAR_SUFFIX


def build_sidecar(info, cues, place=None, fine=None):
    """Cue payload for a transcript. `cues` is [(text, seconds), ...] from clean_vtt_cues. `place` (Mado-Q): a
    playlist's video's {"id": the list, "index": its place in the list's learning order} — the library reads it to
    put the list's videos in its order (`series_places`). `fine` (LINE-SOUND): each of `cues`' finer times
    (`caption_lines`), kept beside them as `times` for the journey's ▶ (`app.line_sounds`)."""
    payload = {
        'video_id': info.get('id', ''),
        # Without the '#…' fragment: yt-dlp tags an episode reached through a bilibili.tv season
        # with '#__youtubedl_smuggle=…', which is plumbing, not part of the page's address.
        'url': (info.get('webpage_url') or info.get('original_url') or '').split('#', 1)[0],
        'title': info.get('title') or '',
        # Only timed lines are useful for jumping; an untimed one can't be linked to.
        'cues': [[text, sec] for text, sec in cues if sec is not None],
    }
    if fine and any(fine):
        payload['times'] = [f for (_text, sec), f in zip(cues, fine) if sec is not None]
    if place:
        payload['playlist'] = dict(place)
    # (BILIBILI-P7) a bilibili.com video's thumbnail address, its title's cover (`covers_online._bilibili`, which
    # asks bilibili's image server only); a YouTube one's is built from its id, bilibili.tv's isn't asked
    if isinstance(info.get('thumbnail'), str) and site_of(payload['url']) == 'bilibili.com':
        payload['thumbnail'] = info['thumbnail']
    return payload


def write_sidecar(txt_path, info, cues, place=None, fine=None):
    """Write the cue sidecar next to a transcript. Best-effort — a failure must never lose the
    transcript itself, which is the thing the user actually asked for."""
    try:
        payload = build_sidecar(info, cues, place, fine)
        if not payload['cues'] and not payload['video_id']:
            return False
        with open(sidecar_path(txt_path), 'w', encoding='utf-8') as f:
            json.dump(payload, f, ensure_ascii=False)
        return True
    except Exception:
        return False


def sublang_patterns(spec):
    """yt-dlp --sub-langs value covering native codes + translations for the language."""
    pats = list(spec['native'])
    pats.append(spec['prefix'] + '.*')
    return ','.join(pats)


def youtube_dir(processed_dir):
    """The language folder's YouTube folder, beside `processed_dir` (its Processed): `library_store.YOUTUBE_FOLDER`,
    the name's one place."""
    from app.library_store import YOUTUBE_FOLDER
    return os.path.join(os.path.dirname(os.path.abspath(processed_dir)), YOUTUBE_FOLDER)


def bilibili_dir(processed_dir):
    """(BILIBILI) The language folder's bilibili.com folder, beside `processed_dir`: `library_store.BILIBILI_FOLDER`."""
    from app.library_store import BILIBILI_FOLDER
    return os.path.join(os.path.dirname(os.path.abspath(processed_dir)), BILIBILI_FOLDER)


def plan_buckets(probe_results, processed_dir):
    """Turn probe results into download buckets: list of (urls, target_dir).

    `probe_results` is a list of (url, info_dict) where info_dict is the flat JSON
    yt-dlp returned (or None to skip). Pure function — easy to unit-test. A YouTube video goes into its channel's
    folder under the YouTube folder beside `processed_dir` (`youtube_dir`), a playlist into a folder of its own inside
    its channel's; one that names no channel (no `channel`, no `uploader`) loose in the YouTube folder — the library
    titles it by its name, never one "Unknown" title for every such video; bilibili.tv's into `processed_dir` as before;
    bilibili.com's (BILIBILI) as YouTube's, in the bilibili.com folder beside it (`bilibili_dir`), by uploader.
    """
    homes = {'youtube': youtube_dir(processed_dir), 'bilibili.com': bilibili_dir(processed_dir)}
    playlists, loose, singletons = [], [], []
    for url, info in probe_results:
        if not info:
            continue
        # bilibili.tv names no uploader at all, so it has no channel to group by or prefix with: a
        # season is simply "<Show> (playlist)" and a loose episode goes straight into Processed.
        site = site_of(url)
        bilibili = site == 'bilibili'
        if info.get('_type') == 'playlist' or info.get('entries') is not None:
            ptitle = info.get('title') or 'Playlist'
            if bilibili:
                target = os.path.join(processed_dir, slug(f"{ptitle} (playlist)"))
            else:
                named = info.get('channel') or info.get('uploader')
                target = os.path.join(homes[site], *([folder_name(named)] if named else []), folder_name(ptitle, 150))
            playlists.append((url, target))
        elif bilibili:
            singletons.append(url)
        else:
            loose.append((url, site, info.get('channel') or info.get('uploader')))

    buckets = [([url], target) for url, target in playlists]

    by_channel = {}
    for url, site, ch in loose:
        by_channel.setdefault((site, ch), []).append(url)

    for (site, ch), ch_urls in by_channel.items():  # one folder a channel, however many of its videos
        buckets.append((ch_urls, os.path.join(homes[site], folder_name(ch)) if ch else homes[site]))
    if singletons:
        buckets.append((singletons, processed_dir))
    return buckets


# --------------------------------------------------------------------------- #
# yt-dlp CLI driving (network) — thin wrappers around the managed binary.
# --------------------------------------------------------------------------- #
_STOP = threading.local()


@contextlib.contextmanager
def stopping(should_stop):
    """Within it, this thread's yt-dlp children end as soon as `should_stop()` turns true (3.0: a cancelled job, a
    closed window, the app's quit) — a playlist's one call can take half an hour. Outside it (2.x, Tk) nothing asks."""
    before = getattr(_STOP, "check", None)
    _STOP.check = should_stop
    try:
        yield
    finally:
        _STOP.check = before


def _stopping_now():
    return getattr(_STOP, "check", None)


class Held(Exception):
    """(Yt-B) YouTube's bot check holds every YouTube call (`app.youtube_hold`): no call made. Its str: the words.
    (BILIBILI: bilibili.com's refusal holds every bilibili.com call the same way.)"""


_YOUTUBE_ARG = re.compile(r'(?:^|[/.])(?:youtube(?:-nocookie)?\.com|youtu\.be)(?::\d+)?/|^ytsearch\d*:', re.I)
_BILIBILI_COM_ARG = re.compile(r'(?:^|[/.@])(?:bilibili\.com|b23\.tv)(?::\d+)?(?:[/?#]|$)', re.I)   # (as site_of)


_PATH_FLAGS = ('-o', '--output', '--download-archive', '--cookies', '--config-locations',   # (their values: paths
               '--load-info-json', '--ffmpeg-location', '--cookies-from-browser')                               # ... or a browser)


def _reaches(args, pattern):
    """Does this yt-dlp call ask the site `pattern` names — one of its links the site's (a flag's value never counts)?"""
    return any(not a.startswith('-') and (i == 0 or args[i - 1] not in _PATH_FLAGS) and pattern.search(a)
               for i, a in enumerate(args))


def _reaches_youtube(args):
    """(Yt-B) Does this yt-dlp call ask YouTube — one of its links YouTube's (a path given to a flag never counts)?"""
    return _reaches(args, _YOUTUBE_ARG)


def _held_site(args):
    """The held site this call asks (`youtube_hold.YOUTUBE` / `.BILIBILI`), or None (bilibili.tv: never held)."""
    if _reaches_youtube(args):
        return youtube_hold.YOUTUBE
    return youtube_hold.BILIBILI if _reaches(args, _BILIBILI_COM_ARG) else None


def _run_ytdlp(args, timeout=1800, tick=None, below=False):
    """One yt-dlp call. A YouTube one (Yt-B, `_reaches_youtube`): one at a time on the computer and a little apart
    (`youtube_hold.turn`; the tick's stall clock starts once its turn came), never made while a hold runs (Held), and
    ended at its bot check ("not a bot" on an ERROR line: `--ignore-errors` would ask for every video left) or its
    session limit ("rate-limited by YouTube for up to an hour"), which holds every YouTube call (`youtube_hold.hold`); a request YouTube turned away (HTTP 429, too many: HOLD-WHY) holds
    only its video (`youtube_hold.back_off`), the call going on. A bilibili.com one (BILIBILI) the same, on bilibili.com's own turn and hold (HTTP
    412 or 429). `below`: the child below normal priority (a sound fetched in the background)."""
    cmd = [ytdlp_manager.get_ytdlp_path()] + args
    extra = {} if tick is None else {"tick": tick}
    if below:
        extra["below"] = True
    site = _held_site(args)
    if site is None:
        return ytdlp_manager.run(cmd, timeout, should_stop=_stopping_now(), **extra)
    refused = youtube_hold.refused if site == youtube_hold.YOUTUBE else \
        (lambda text: youtube_hold.refused(text, site))
    try:
        with youtube_hold.turn(_stopping_now(), on_wait=getattr(tick, 'waiting', None), site=site):
            until = youtube_hold.held(site=site)
            if until:
                raise Held(youtube_hold.words(until, site=site))
            getattr(tick, 'restart', lambda: None)()
            res = ytdlp_manager.run(cmd, timeout, should_stop=_stopping_now(), stop_on=refused, **extra)
            said = getattr(res, 'stderr', '')
            if refused(said):
                cookies = args[args.index('--cookies') + 1] if '--cookies' in args[:-1] else None
                try:                                # (HOLD-WHY) its lines kept with the hold, never the cookies' place
                    youtube_hold.hold(site=site, said=_quiet(said, cookies))
                except OSError as e:                # the record unwritable: this run still stops; said in the log
                    print(f"{site}: the hold couldn't be noted: {e!r}")
            elif site == youtube_hold.YOUTUBE and youtube_hold.busy(said):
                _back_off(args, said)
            return res
    except youtube_hold.Stopped:
        raise ytdlp_manager.Stopped() from None


def _back_off(args, said):
    """(HOLD-WHY) A YouTube call some of whose requests YouTube turned away (`youtube_hold.busy`): each video an ERROR
    line names with those words waits on its own; a line naming none (a caption file's download) is the call's one
    video's, when it names one (a playlist's: none — its videos come back as the playlist's rest)."""
    named = {vid for vid, message in _errors(said) if vid and video_id(f'https://youtu.be/{vid}')
             and youtube_hold.BUSY.search(message)}
    if not named:
        links = {video_id(a) for a in args if not a.startswith('-') and _YOUTUBE_ARG.search(a)}
        named = links if len(links) == 1 and None not in links and not any('list=' in a for a in args) else set()
    for vid in sorted(named):
        try:
            youtube_hold.back_off(vid, said=said)
        except OSError as e:                        # unwritable: only this video's wait is lost
            print(f"youtube: video {vid}'s wait couldn't be noted: {e!r}")


# (Yt-B) yt-dlp's own pacing (its `-t sleep` preset's request and caption waits): between a YouTube call's page
# requests, and before each video's captions when one call reads several
SLEEP_REQUESTS = ['--sleep-requests', '0.75']
SLEEP_CAPTIONS = ['--sleep-subtitles', '5']


def _held(log, summary, site=youtube_hold.YOUTUBE):
    """(Yt-B) Does YouTube's bot check hold every YouTube call now? Said once a run (`summary['held']`). `site`
    (BILIBILI): bilibili.com's hold instead (`summary['held:bilibili.com']`)."""
    until = youtube_hold.held(site=site)
    if until is None:
        return False
    key = 'held' if site == youtube_hold.YOUTUBE else f'held:{site}'
    if not summary.get(key):
        summary[key] = True
        log(f"  ! {youtube_hold.words(until, site=site)}")
    return True


class Stalled(Exception):
    """A download that wrote nothing new for STALL_S seconds: its yt-dlp child was ended (alpha 8)."""


STALLED = "YouTube stopped answering for {minutes} minutes, so the download was stopped: what came in is kept"


def _watch(tmp, total, log, clock=time.monotonic):
    """The tick of one download call (alpha 8: a playlist's call said nothing for many minutes and looked hung): each
    video read — its info.json written into `tmp` — said as `n of total` (when there are several); nothing new written
    for STALL_S seconds (FIRST_S before the first file) raises Stalled."""
    state = {"files": 0, "videos": 0, "since": clock()}

    def restart():                                  # (Yt-B) the call's own start: after a wait for its turn
        state["since"] = clock()

    def tick():
        try:
            names = os.listdir(tmp)
        except OSError:
            return
        now = clock()
        if len(names) != state["files"]:
            state["files"], state["since"] = len(names), now
        elif now - state["since"] >= (STALL_S if state["files"] else FIRST_S):
            raise Stalled()
        videos = min(total, sum(1 for n in names if n.endswith('.info.json')))
        if videos > state["videos"]:
            state["videos"] = videos
            if total > 1:
                log(f"  … {videos} of {total} videos read")
    tick.restart = restart
    tick.waiting = lambda verb: log(f"  … waiting for {verb} to finish first (one YouTube download at a time)")
    return tick


def _saying(log):
    """(Yt-B) A tick that only says a wait for the turn: a probe's (it has no progress of its own)."""
    def tick():
        return None
    tick.waiting = lambda verb: log(f"  … waiting for {verb} to finish first (one YouTube download at a time)")
    return tick


def _why(url, text, login=None):
    """yt-dlp's trouble reading `url`, in plain words: bilibili.com's (BILIBILI) a sign-in that can't be read said as
    such, and the cookies file's place never said (`_quiet`)."""
    site = site_of(url)
    if site != 'bilibili.com':
        return plain_reason(text, site == 'youtube')
    text = _quiet(text, login)
    errors = _errors(text)
    message = errors[0][1] if errors else text
    return _login_trouble(message) or plain_reason(message, False, youtube_hold.BILIBILI)


def _probe(url, log, single=False, timeout=PROBE_S, login=None):
    """Fast metadata probe (flat playlist) — returns parsed JSON or None. `single` (setup's first video): a link that
    names a video is read as that video, never its playlist. `login` (BILIBILI): `bilibili_cookies`, for a
    bilibili.com link only."""
    try:
        # (Mado-Q) each playlist entry's rough date ("3 weeks ago"), which tells its order: `series_order`
        site = site_of(url)
        paced = site in ('youtube', 'bilibili.com')
        res = _run_ytdlp(['-J', '--flat-playlist', '--no-warnings', '--extractor-args', 'youtubetab:approximate_date']
                         + (SLEEP_REQUESTS if paced else []) + (login_args(login) if site == 'bilibili.com' else [])
                         + (['--no-playlist'] if single else []) + [url],
                         timeout=timeout, tick=_saying(log))
    except Held as e:
        log(f"  ! {e}")
        return None
    except subprocess.TimeoutExpired:
        log(f"  ! could not read {url}: {SLOW.format(seconds=timeout)}")
        return None
    except ytdlp_manager.Stopped:
        log("Stopped.")
        return None
    except Exception as e:
        log(f"  ! could not read {url}: {_why(url, e, login)}")
        return None
    if not res.stdout:
        log(f"  ! could not read {url}: {_why(url, res.stderr, login)}")
        return None
    try:
        info = json.loads(res.stdout)
    except Exception as e:
        log(f"  ! could not parse {url}: {e}")
        return None
    if not info:
        # yt-dlp prints 'null' when it couldn't read the link at all (a region-locked bilibili.tv
        # episode, a private video). Say why, instead of the run ending in "No videos found".
        if site_of(url) == 'bilibili.com':
            log(f"  – could not read {url}: {_why(url, res.stderr, login)}")
            return None
        errors = _errors(res.stderr)
        message = errors[0][1] if errors else ''
        plain = _refusal(message) if site_of(url) == 'bilibili' else None
        log(f"  – could not read {url}: {plain or plain_reason(message, site_of(url) == 'youtube')}")
        return None
    return info


def _subtitle_args(site, spec):
    """yt-dlp caption flags for one site.

    YouTube serves WebVTT natively. bilibili.tv serves SRT (yt-dlp builds it from Bilibili's JSON);
    converting that to VTT would need ffmpeg, which users don't have, so it is written as SRT and
    read by clean_vtt_cues, which understands both. bilibili.tv has no auto-captions to ask for.
    bilibili.com (BILIBILI) the same, SRT: the uploader's tracks and bilibili's own `ai-<code>`, which yt-dlp files
    among the subtitles — each by its name, never a pattern, so its comments (`danmaku`) are never asked for."""
    if site == 'bilibili.com':
        return ['--write-subs', '--sub-langs', ','.join(spec['native'] + spec.get('ai', [])),
                '--sub-format', 'srt/best']
    langs = ['--sub-langs', sublang_patterns(spec)]
    if site == 'bilibili':
        return ['--write-subs'] + langs + ['--sub-format', 'srt/best']
    return ['--write-subs', '--write-auto-subs'] + langs + [
        '--sub-format', 'vtt/best', '--convert-subs', 'vtt']


# What yt-dlp says when bilibili.tv refuses an episode, and what the learner is told instead. The
# region lock is the everyday one: each show is licensed per country, so the same link works for one
# learner and not another.
_BILIBILI_REFUSALS = (
    ('geo restriction', 'not available in your region (bilibili.tv licenses each show per country)'),
    ('registered users', 'for bilibili.tv members only'),
    # When bilibili.tv's playback API refuses a video with a code yt-dlp doesn't know (10004002,
    # seen live on uploads, 2026-09-18), yt-dlp 2026.07.04 and 2026.08.19 both crash with exactly
    # this instead of reporting it. The site gave no reason, so none is invented here.
    ("'NoneType' object is not subscriptable", "bilibili.tv didn't return this video"),
)
# yt-dlp names the video only in SOME errors, and tags most with the extractor: a region lock
# arrives as "ERROR: [BiliIntl] This video is not available from your location due to geo
# restriction", the crash above as a bare "ERROR: 'NoneType' object is not subscriptable".
_YTDLP_ERROR_RE = re.compile(r'^ERROR: (?:\[[^\]]+\] )?(?:([^\s:]+): )?(.+)$')


def _errors(stderr):
    """[(video id or None, message)] for every ERROR line yt-dlp printed."""
    out = []
    for line in (stderr or '').splitlines():
        match = _YTDLP_ERROR_RE.match(line.strip())
        if match:
            out.append(match.groups())
    return out


def _refusal(message):
    """The plain-words reason for a bilibili.tv refusal, or None for any other error."""
    for needle, plain in _BILIBILI_REFUSALS:
        if needle in message:
            return plain
    return None


def _report_refusals(stderr, log, summary, site='bilibili', login=None):
    """Tell the learner about every episode yt-dlp refused (bilibili.tv's in its own words). A refused one writes no
    info.json, so without this it would vanish from the run without a word. yt-dlp doesn't name the
    episode in a refusal, so those are counted per reason. bilibili.com's (BILIBILI): a sign-in yt-dlp couldn't read,
    and bilibili's "only available when logged in" (a warning: its videos just come without subtitles), said once a
    run; the cookies file's place never said."""
    refused = {}
    if site == 'bilibili.com':
        stderr = _quiet(stderr, login)
        if _NOT_SIGNED_IN.search(stderr) and not summary.get('not_signed_in'):
            summary['not_signed_in'] = True
            log(f"  ! {BILIBILI_NOT_SIGNED_IN}")
    for vid, message in _errors(stderr):
        plain = _refusal(message) if site == 'bilibili' else None
        if site == 'bilibili.com':
            trouble = _login_trouble(message)
            if trouble:
                if not summary.get('login_trouble'):
                    summary['login_trouble'] = True
                    log(f"  ! {trouble}")
                summary['errors'] += 1
                continue
            log(f"  ! {f'video {vid}: ' if vid else ''}{plain_reason(message, False, youtube_hold.BILIBILI)}")
            summary['errors'] += 1
            continue
        if plain:
            refused[plain] = refused.get(plain, 0) + 1
            summary['no_transcript'] += 1
        else:
            what = 'episode' if site == 'bilibili' else 'video'
            log(f"  ! {f'{what} {vid}: ' if vid else ''}{plain_reason(message, site != 'bilibili')}")
            summary['errors'] += 1
    for plain, count in refused.items():
        log(f"  – {count} episode{'s' if count > 1 else ''}: {plain}")


def _subtitle_file(tmp, vid, code):
    """The caption file yt-dlp wrote for a video: the chosen language first, then any it wrote."""
    for ext in ('vtt', 'srt'):
        path = os.path.join(tmp, f"{vid}.{code}.{ext}")
        if os.path.isfile(path):
            return path
    cand = glob.glob(os.path.join(tmp, f"{vid}.*.vtt")) + glob.glob(os.path.join(tmp, f"{vid}.*.srt"))
    return cand[0] if cand else None


# --- (BILIBILI s2, Plan B: the lead 2026-12-08) one bilibili.com video for Connect's cards --------------------------- #
# Anki Miner's API `fetch` takes YouTube links only, so a bilibili.com title's video is fetched here, signed in as this
# module's other bilibili.com calls are, paced and held by the same turn (`_run_ytdlp`): bilibili serves picture and
# sound apart, joined by the ffmpeg the caller names (Anki Miner's own bundled one; Surasura ships none), at most
# VIDEO_HEIGHT high (Anki Miner's own cap), with the subtitle `resolve_caption` picks — the one the library's transcript
# was read from — never the comments. Only into the folder the caller names (Connect's job folder).
VIDEO_HEIGHT = 720
VIDEO_FORMAT = f'bv*[height<={VIDEO_HEIGHT}]+ba/b[height<={VIDEO_HEIGHT}]'
FETCH_S = 2 * 60 * 60                   # one video, read and downloaded (as Connect's YouTube fetch)
_NOT_MEDIA = ('.json', '.srt', '.vtt', '.ass', '.xml', '.part', '.ytdl', '.tmp', '.temp')
# Unfetched's kinds: the caller's words for each
HELD, LOGIN, NOT_SIGNED_IN, NO_SUBTITLE, OFFLINE, GONE, TOO_LONG, FAILED = (
    'held', 'login', 'not-signed-in', 'no-subtitle', 'offline', 'gone', 'too-long', 'failed')


class Unfetched(Exception):
    """`fetch_video` brought no video: `kind` (one of HELD … FAILED) and `say` — the hold's or the sign-in's own plain
    words, else yt-dlp's (the cookies file's place taken out), or ''."""

    def __init__(self, kind, say=''):
        super().__init__(say or kind)
        self.kind, self.say = kind, say


def _expected_bytes(info):
    """The bytes a video's chosen streams come to (yt-dlp's sizes, exact or estimated) -> int, 0 when it names none."""
    parts = info.get('requested_formats') or [info]
    return sum(int(p.get('filesize') or p.get('filesize_approx') or 0) for p in parts if isinstance(p, dict))


def _fetch_tick(here, on_progress):
    """The download's percent from the files growing in `here` (the info JSON, written first, says how many bytes to
    expect), told as it changes; None when no one asks. A few names a look, the info JSON read once."""
    if on_progress is None:
        return None
    state = {'total': None, 'said': None}

    def tick():
        try:
            names = os.listdir(here)
        except OSError:
            return
        if state['total'] is None:
            name = next((n for n in names if n.endswith('.info.json')), None)
            if name is None:
                return
            try:
                with open(os.path.join(here, name), encoding='utf-8') as f:
                    state['total'] = _expected_bytes(json.load(f))
            except (OSError, ValueError):
                return                                      # (still being written: the next look)
        if not state['total']:
            return
        got = 0
        for n in names:
            low = n.lower()
            if low.endswith(('.part', '.ytdl')) or not low.endswith(_NOT_MEDIA):
                try:
                    got += os.path.getsize(os.path.join(here, n))
                except OSError:
                    pass
        percent = max(0, min(99, int(100 * got / state['total'])))
        if percent != state['said']:
            state['said'] = percent
            on_progress(percent)
    return tick


def _video_in(here, vid):
    """The joined video yt-dlp wrote for `vid` (`<id>.<ext>`), or None — never one stream of a join that failed
    (`<id>.f<format>.<ext>`), a part, or a subtitle."""
    for name in sorted(os.listdir(here)) if vid and os.path.isdir(here) else ():
        stem, ext = os.path.splitext(name)
        if stem == vid and ext and not name.lower().endswith(_NOT_MEDIA):
            return os.path.join(here, name)
    return None


def fetch_video(url, here, language, login, ffmpeg, on_progress=None, should_stop=None, timeout=FETCH_S):
    """(BILIBILI s2) One bilibili.com video and its subtitle into `here`, signed in with `login` (`bilibili_cookies`),
    joined by the ffmpeg at `ffmpeg` -> (video, subtitle), both inside `here`. `language`: the app's code ('zh', 'ja').
    `on_progress(percent)` as it downloads. Raises Unfetched (its kind), or ytdlp_manager.Stopped (`should_stop()`
    true: the child ended within a poll). The cookies file's place is never in what it raises."""
    spec = LANGS[LANG_BY_CODE.get(language, DEFAULT_LANG)]
    os.makedirs(here, exist_ok=True)
    args = (['--no-playlist', '-f', VIDEO_FORMAT, '--merge-output-format', 'mkv', '--ffmpeg-location', ffmpeg,
             '--write-info-json', '--no-write-playlist-metafiles', '--quiet',
             '-o', os.path.join(here.replace('%', '%%'), '%(id)s.%(ext)s')]
            + _subtitle_args('bilibili.com', spec) + SLEEP_REQUESTS + login_args(login) + [url])
    try:
        with stopping(should_stop):
            res = _run_ytdlp(args, timeout=timeout, tick=_fetch_tick(here, on_progress))
    except Held as e:
        raise Unfetched(HELD, str(e)) from None
    except subprocess.TimeoutExpired:
        raise Unfetched(TOO_LONG) from None
    said = _quiet(getattr(res, 'stderr', ''), login)
    info = {}
    for name in os.listdir(here) if os.path.isdir(here) else ():     # (gone with a drop meanwhile: nothing came)
        if name.endswith('.info.json'):
            try:
                with open(os.path.join(here, name), encoding='utf-8') as f:
                    info = json.load(f)
            except (OSError, ValueError):
                pass
            break
    video = _video_in(here, info.get('id') if isinstance(info, dict) else None)
    if video is None:
        errors = _errors(said)
        message = errors[0][1] if errors else ''
        until = youtube_hold.held(site=youtube_hold.BILIBILI)
        if until and youtube_hold.refused(said, youtube_hold.BILIBILI):
            raise Unfetched(HELD, youtube_hold.words(until, site=youtube_hold.BILIBILI))
        trouble = _login_trouble(message)
        if trouble:
            raise Unfetched(LOGIN, trouble)
        for kind, (needles, _plain) in ((OFFLINE, _PLAIN[0]), (GONE, _PLAIN[1])):
            if any(n in message for n in needles):
                raise Unfetched(kind, message)
        raise Unfetched(FAILED, message[:200])
    code, _kind = resolve_caption(info, spec)
    subtitle = _subtitle_file(here, info.get('id'), code) if code else None
    if subtitle is None:
        raise Unfetched(NOT_SIGNED_IN if _NOT_SIGNED_IN.search(said) else NO_SUBTITLE)
    return video, subtitle


# --- (Michi-YT3) one YouTube video's sound, to hear its words before it comes in (`hearing.py`) ------------------- #
# The sound only, in the library's language (YouTube's ~50–70 kbps Opus, else its best sound in that language): an
# untagged track or only another language's (an auto-dub) is never downloaded — Anki Miner would hear the wrong words
# (Michi-YT4's measurement, finding 1). Paced and held as every YouTube call (`_run_ytdlp`); deleted once heard.
SOUND_FORMAT = "ba[abr<=80][language~='^{code}(-|$)']/ba[language~='^{code}(-|$)']"
SOUND_S = 30 * 60                       # one video's sound (2–16 MB measured): far past it, something is wrong
NO_SOUND = 'no-sound'                   # Unfetched's kind: no sound track in the library's language
_NO_FORMAT = ('requested format is not available', 'no video formats found')


# (LINE-SOUND) The sound the journey's ▶ plays: the same, else a track that names no language (YouTube tags one only where
# a video has several: 3 of 3 Chinese videos named none, 2026-12-26) — never one tagged with another language, a dub.
# PLAY_AGAIN: once more in another format when YouTube turned the first one's download away (HTTP 403: seen on 139,
# never on that video's 140).
PLAY_FORMAT = SOUND_FORMAT + "/ba[abr<=80][language~=?'^{code}(-|$)']/ba[language~=?'^{code}(-|$)']"
PLAY_AGAIN = "ba[abr>80][language~=?'^{code}(-|$)']/ba[language~=?'^{code}(-|$)']"
_FORBIDDEN = 'HTTP Error 403'


def fetch_sound(url, here, language, video_id, should_stop=None, timeout=SOUND_S, form=SOUND_FORMAT, below=False,
                info=False):
    """(Michi-YT3) The sound of one YouTube video (`video_id`) in the library's language (`language`: the app's code)
    into `here` -> its path. Raises Unfetched (HELD, OFFLINE, GONE, NO_SOUND, TOO_LONG, FAILED), or
    ytdlp_manager.Stopped (`should_stop()` true: the child ended within a poll). `form`: which of its sounds; `below`:
    below normal priority; `info`: its info JSON beside it (`fetch_captions` reads it)."""
    os.makedirs(here, exist_ok=True)
    args = (['--no-playlist', '-f', form.format(code=re.escape(language)), '--no-write-playlist-metafiles',
             '--quiet', '--no-warnings', '-o', os.path.join(here.replace('%', '%%'), '%(id)s.%(ext)s')]
            + (['--write-info-json'] if info else []) + SLEEP_REQUESTS + [url])
    try:
        with stopping(should_stop):
            res = _run_ytdlp(args, timeout=timeout, **({'below': True} if below else {}))
    except Held as e:
        raise Unfetched(HELD, str(e)) from None
    except subprocess.TimeoutExpired:
        raise Unfetched(TOO_LONG) from None
    sound = _video_in(here, video_id)
    if sound is not None:
        return sound
    said = str(getattr(res, 'stderr', '') or '')
    errors = _errors(said)
    message = errors[0][1] if errors else said.strip()[:200]
    until = youtube_hold.held()
    if until and youtube_hold.refused(said):
        raise Unfetched(HELD, youtube_hold.words(until))
    if any(n in message.lower() for n in _NO_FORMAT):
        raise Unfetched(NO_SOUND, message)
    for kind, (needles, _plain) in ((OFFLINE, _PLAIN[0]), (GONE, _PLAIN[1])):
        if any(n in message for n in needles):
            raise Unfetched(kind, message)
    raise Unfetched(FAILED, message[:200])


def fetch_play_sound(url, here, language, video_id, should_stop=None, below=False):
    """(LINE-SOUND) The sound the journey's ▶ plays, with its info JSON beside it -> its path. As `fetch_sound`, in
    PLAY_FORMAT; turned away for its format alone (HTTP 403), once more in another one."""
    ask = dict(should_stop=should_stop, below=below, info=True)
    try:
        return fetch_sound(url, here, language, video_id, form=PLAY_FORMAT, **ask)
    except Unfetched as u:
        if u.kind != FAILED or _FORBIDDEN not in u.say:
            raise
    return fetch_sound(url, here, language, video_id, form=PLAY_AGAIN, **ask)


CAPTIONS_S = 120                        # one caption track, its address known


def fetch_captions(here, video_id, language, should_stop=None, below=False):
    """(LINE-SOUND) The one caption track a transcript of this video is read from (`resolve_caption`), for its finer
    times, by the info JSON `fetch_play_sound` left in `here` (the video's page is not read again) ->
    `caption_lines`' lines; [] when it can't be had — the sound is what counts. One track, on a call of its own: every
    Chinese one asked at once was turned away (HTTP 429), and the sound with it. Raises ytdlp_manager.Stopped."""
    path = os.path.join(here, f'{video_id}.info.json')
    try:
        with open(path, encoding='utf-8') as f:
            info = json.load(f)
        code, _kind = resolve_caption(info, LANGS[LANG_BY_CODE[language]])
        if not code:
            return []
        with stopping(should_stop):
            _run_ytdlp(['--skip-download', '--write-subs', '--write-auto-subs', '--sub-langs', f'^{re.escape(code)}$',
                        '--sub-format', 'vtt', '--quiet', '--no-warnings', '-o',
                        os.path.join(here.replace('%', '%%'), '%(id)s.%(ext)s'), '--load-info-json', path, url_of(video_id)],
                       timeout=CAPTIONS_S, **({'below': True} if below else {}))
        with open(os.path.join(here, f'{video_id}.{code}.vtt'), encoding='utf-8', errors='replace') as f:
            return caption_lines(f.read())
    except ytdlp_manager.Stopped:
        raise
    except Exception as e:                  # (held meanwhile, turned away, no such track: the whole seconds serve)
        print(f"YouTube: {video_id}'s caption times couldn't be read: {type(e).__name__}")
        return []


def url_of(video_id):
    return f'https://www.youtube.com/watch?v={video_id}'


def _download_bucket(urls, target_dir, spec, lang, keep_ts, channel_first, log, summary, should_stop=None,
                     counts=None, single=False, skip=None, written=None, places=None, reverse=(), login=None,
                     hearing=None):
    """Download captions for a bucket into target_dir, writing clean .txt files. `should_stop()` true (the window
    that asked closed) skips the bucket's yt-dlp calls not yet started. `counts`: the videos behind each link (a
    playlist's, from its probe), for the progress lines. `single` (setup's first videos): each link is its one video,
    never its playlist (`--no-playlist`: a `watch?v=…&list=…` link is otherwise the whole list). `skip` (a
    playlist's rest): the video ids never read — handed to yt-dlp as a download archive, which it checks before it
    reads a video (one request saved per video already in). `written(path)`: told of each transcript as it is written
    (a playlist's rest records it at once: a crash after it never leaves it out of the library). `places`: {video id:
    its playlist place} (`series_places`), written into its sidecar; `reverse`: the playlist links read newest first
    (`series_reversed`), fetched from their end (`--playlist-reverse`): a run stopped half-way keeps the series' start.
    `login` (BILIBILI): `bilibili_cookies`, on the bilibili.com call only. `hearing` (Michi-YT3, `hearing.Gate`): a
    YouTube video whose captions are YouTube's own speech recognition (`native auto`; never a machine translation,
    never bilibili's) is held to be heard while it is wanted — its transcript waits in the hearing queue, not here."""
    made, up = [], os.path.abspath(target_dir)      # the folders this call makes (a channel's and its playlist's)
    while not os.path.isdir(up) and os.path.dirname(up) != up:
        made.append(up)
        up = os.path.dirname(up)
    os.makedirs(target_dir, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='surasura_yt_') as tmp, \
            tempfile.TemporaryDirectory(prefix='surasura_yt_have_') as have:
        archive = []
        if skip:                                         # beside the run's folder: its files are what the tick counts
            archive = ['--download-archive', os.path.join(have, 'have.txt')]
            with open(archive[1], 'w', encoding='utf-8') as f:
                f.write(''.join(f"youtube {vid}\n" for vid in sorted(skip)))
        # One yt-dlp call per site: their caption flags differ (see _subtitle_args).
        by_site = {}
        for url in urls:
            by_site.setdefault(site_of(url), []).append(url)
        for site, site_urls in by_site.items():
            if should_stop is not None and should_stop():
                break
            youtube, signed = site == 'youtube', site == 'bilibili.com'
            paced = youtube or signed                       # (BILIBILI) bilibili.com paced and held as YouTube is
            if paced and _held(log, summary, site):
                continue
            total = sum((counts or {}).get(u, 1) for u in site_urls)
            pace = (SLEEP_REQUESTS + (SLEEP_CAPTIONS if total > 1 else [])) if paced else []
            args = ['--skip-download'] + _subtitle_args(site, spec) + pace + [
                '--write-info-json', '--no-write-playlist-metafiles',   # (a playlist's own info.json was a video read)
                '--ignore-errors'] + ([] if signed else ['--no-warnings']) + [   # (bilibili.com's "logged in" heard)
                '--quiet', '-o', os.path.join(tmp, '%(id)s.%(ext)s'),
            ] + (login_args(login) if signed else []) + (['--no-playlist'] if single else []) + archive + (
                ['--playlist-reverse'] if site_urls and set(site_urls) <= set(reverse) else []) + list(site_urls)
            limit = max(1800, 600 + 15 * total) if paced else 1800       # (Yt-B: ~8-13 s a video with the waits)
            try:
                res = _run_ytdlp(args, timeout=limit, tick=_watch(tmp, total, log))
            except Held as e:                               # (a hold another program began a moment ago)
                key = 'held' if youtube else f'held:{site}'
                if not _held(log, summary, site) and not summary.get(key):
                    summary[key] = True
                    log(f"  ! {e}")
                continue
            except Stalled:
                log(f"  ! {STALLED.format(minutes=STALL_S // 60)}")
                summary['errors'] += 1
                continue
            except subprocess.TimeoutExpired:               # (a playlist of hundreds: what came in is kept)
                log(f"  ! {TIMED_OUT.format(minutes=limit // 60)}")
                summary['errors'] += 1
                continue
            except ytdlp_manager.Stopped:                   # (A8B-11) asked to stop: said as a stop, never an error
                log("Stopped.")
                break
            except Exception as e:
                log(f"  ! download error: {_quiet(e, login) if signed else e}")
                summary['errors'] += 1
                continue
            # Every site's errors are said (alpha 8: a YouTube video yt-dlp refused vanished from the run unsaid)
            _report_refusals(getattr(res, 'stderr', ''), log, summary, site, login)
            if paced and youtube_hold.held(site=site):      # (Yt-B) its refusal said the hold: not again this run
                summary['held' if youtube else f'held:{site}'] = True

        for info_path in sorted(glob.glob(os.path.join(tmp, '*.info.json'))):
            try:
                with open(info_path, encoding='utf-8') as f:
                    info = json.load(f)
            except Exception:
                continue
            if info.get('_type') == 'playlist':
                continue
            title = info.get('title') or info.get('id') or 'unknown'
            vid = info.get('id', '')
            site = site_of(info.get('webpage_url') or info.get('original_url') or '')
            bilibili = site in ('bilibili', 'bilibili.com')     # (BILIBILI) both sites: one sentence a cue, `[bilibili-…]`
            code, kind = resolve_caption(info, spec)
            if not code:
                log(f"  – no {lang} captions: {title}")
                summary['no_transcript'] += 1
                continue
            sub_path = _subtitle_file(tmp, vid, code)
            if not sub_path:
                log(f"  – captions unavailable: {title}")
                summary['no_transcript'] += 1
                continue
            try:
                with open(sub_path, encoding='utf-8', errors='replace') as f:
                    timed = caption_lines(f.read(), keep_ts)
                cues, fine = [(text, sec) for text, sec, _fine in timed], [f for _text, _sec, f in timed]
                lines = [text for text, _sec in cues]
                if keep_ts:
                    body = '\n'.join(lines)
                elif bilibili:
                    # bilibili.tv subtitles are one sentence per cue and, in Chinese, carry no
                    # punctuation at all: joined with spaces they became one endless "sentence".
                    # Close each cue exactly as the analyzer closes a cue in an .srt file.
                    from app.analyzer import close_cue
                    body = ''.join(close_cue(line) for line in lines)
                else:
                    body = ' '.join(lines)
                if not body.strip():
                    log(f"  – empty transcript: {title}")
                    summary['no_transcript'] += 1
                    continue
                out_name = transcript_name(info, site, channel_first)
                out_path = os.path.join(target_dir, out_name)
                if hearing is not None and site == 'youtube' and kind == 'native auto' and hearing.wanted():
                    hearing.hold(info, build_text(info, body, lang, kind),
                                 build_sidecar(info, cues, (places or {}).get(vid), fine), out_path)
                    summary['waiting'] = summary.get('waiting', 0) + 1
                    log(f"  [waits] (hearing) {out_name}")
                    continue
                with open(out_path, 'w', encoding='utf-8') as f:
                    f.write(build_text(info, body, lang, kind))
                # Cue times, so the report can link a sentence to its moment in the video.
                write_sidecar(out_path, info, cues, (places or {}).get(vid), fine if site == 'youtube' else None)
                if written is not None:
                    written(out_path)
                summary['written'] += 1
                log(f"  [ok] ({kind}) {out_name}")
            except Exception as e:
                log(f"  ! failed on {title}: {e}")
                summary['errors'] += 1

    # A folder made for this bucket that stayed empty (every episode region-locked, a playlist with
    # no captions) would be picked up as "new" and land in the library as an empty group. rmdir only
    # ever removes an EMPTY directory, and only one this call created (the playlist's, then its channel's).
    for folder in made:
        try:
            os.rmdir(folder)
        except OSError:
            break


# Matches the id at the end of a stem, tolerating the `_<timestamp>` suffixes Graduate/Demote append
# on a name collision. Kept in step with app.path_utils._YOUTUBE_ID_RE.
VIDEO_ID_RE = re.compile(r'\[([A-Za-z0-9_-]{11})\][\s_()\-.\d]*$')


def ids_in(root):
    """(Alpha 8, a playlist's rest) The YouTube video ids of the transcripts anywhere under `root` (their names end
    with the id, `VIDEO_ID_RE`): the videos brought in already."""
    found = set()
    for _folder, _dirs, names in os.walk(root):
        for name in names:
            if name.lower().endswith('.txt'):
                match = VIDEO_ID_RE.search(os.path.splitext(name)[0])
                if match:
                    found.add(match.group(1))
    return found


def find_transcripts_missing_cues(root):
    """Transcripts under `root` that carry a [videoID] but have no cue sidecar yet.

    Returns [(txt_path, video_id), ...]. These are the ones a backfill can repair — anything
    downloaded before sidecars existed."""
    found = []
    for folder, _dirs, names in os.walk(root):
        for name in names:
            if not name.lower().endswith('.txt'):
                continue
            match = VIDEO_ID_RE.search(os.path.splitext(name)[0])
            if not match:
                continue
            path = os.path.join(folder, name)
            if not os.path.exists(sidecar_path(path)):
                found.append((path, match.group(1)))
    return sorted(found)


# Backfill pacing. A library can hold hundreds of transcripts, and hammering YouTube with
# back-to-back requests earns a 429 (or a "confirm you're not a bot" wall) that poisons the rest of
# the run. These are deliberately conservative: a backfill is a background chore, not something
# anyone waits on.
BATCH_SIZE = 20            # videos per batch
BATCH_PAUSE = 20.0         # seconds of rest between batches
REQUEST_PAUSE = 1.5        # seconds between individual videos
MAX_CONSECUTIVE_ERRORS = 5  # give up rather than keep hammering a wall

# yt-dlp surfaces throttling in its stderr: these mean "stop", not "try the next one" — YouTube's bot check or a
# request it turned away (`youtube_hold.refused` / `busy`; Yt-B: "Sign in to confirm your age" is a video's age check,
# never YouTube turning the computer away). Only the bot check holds every call (HOLD-WHY).
def _looks_rate_limited(text):
    return youtube_hold.refused(text) or youtube_hold.busy(text)


def backfill_cues(root, lang=DEFAULT_LANG, log=print, should_stop=None, sleep=time.sleep):
    """Re-fetch cue times for transcripts downloaded before sidecars existed.

    `root` should be the LANGUAGE data folder, not just Processed: a transcript is copied into a
    tier when it's added to the library, and it's that copy the analyzer reads — so it's the copy
    that needs the sidecar sitting beside it.

    Only the CAPTIONS are fetched — the transcript on disk is never rewritten, so a backfill can
    never alter content you have already analyzed.

    Paced in batches (see BATCH_SIZE) and stopped early if YouTube starts throttling. Safe to run
    again afterwards: a transcript that already has its sidecar is skipped, so a run that stops
    part-way simply resumes where it left off."""
    targets = find_transcripts_missing_cues(root)
    summary = {'written': 0, 'no_transcript': 0, 'errors': 0, 'remaining': 0, 'stopped': False}
    if not targets:
        log("Every transcript already has its cue times — nothing to backfill.")
        return summary

    spec = LANGS.get(lang, LANGS[DEFAULT_LANG])
    total = len(targets)
    log(f"Backfilling cue times for {total} transcript(s), "
        f"{BATCH_SIZE} at a time …\n")
    consecutive_errors = 0

    for done, (txt_path, vid) in enumerate(targets):
        if should_stop is not None and should_stop():
            summary['stopped'] = True
            summary['remaining'] = total - done
            log(f"\nStopped — {summary['remaining']} left. Run it again to pick up where this left off.")
            return summary
        if _held(log, summary):                      # (Yt-B) YouTube's bot check: no video asked for until it ends
            summary['stopped'] = True
            summary['remaining'] = total - done
            return summary
        if done and done % BATCH_SIZE == 0:
            log(f"  … {done}/{total} done, pausing {BATCH_PAUSE:.0f}s to stay under YouTube's limits")
            sleep(BATCH_PAUSE)
        elif done:
            sleep(REQUEST_PAUSE)

        name = os.path.basename(txt_path)
        with tempfile.TemporaryDirectory(prefix='surasura_yt_bf_') as tmp:
            args = [
                '--skip-download', '--write-subs', '--write-auto-subs',
                '--sub-langs', sublang_patterns(spec), '--sub-format', 'vtt/best',
                '--convert-subs', 'vtt', '--write-info-json',
                '--ignore-errors', '--no-warnings', '--quiet',
                '-o', os.path.join(tmp, '%(id)s.%(ext)s'),
                f'https://www.youtube.com/watch?v={vid}',
            ]
            try:
                res = _run_ytdlp(args, timeout=300)
            except Held as e:
                if not _held(log, summary):
                    log(f"  ! {e}")
                summary['stopped'] = True
                summary['remaining'] = total - done
                return summary
            except Exception as e:
                log(f"  ! {name}: {e}")
                summary['errors'] += 1
                consecutive_errors += 1
                if consecutive_errors >= MAX_CONSECUTIVE_ERRORS:
                    summary['stopped'] = True
                    summary['remaining'] = total - done - 1
                    log(f"\nStopped after {MAX_CONSECUTIVE_ERRORS} failures in a row — something is "
                        f"wrong (offline, or YouTube is refusing). {summary['remaining']} left; "
                        f"run it again later and it will resume.")
                    return summary
                continue

            # Being throttled means every remaining request will fail too — and keep digging the
            # hole. Stop and let the user come back later; finished files are already saved.
            if _looks_rate_limited(getattr(res, 'stderr', '') or ''):
                summary['stopped'] = True
                summary['remaining'] = total - done
                until = youtube_hold.held()
                log(f"\n{youtube_hold.words(until) if until else 'YouTube is rate-limiting us.'} "
                    f"Stopped with {summary['remaining']} left; everything done so far is saved.")
                return summary
            consecutive_errors = 0

            info = {}
            info_files = glob.glob(os.path.join(tmp, '*.info.json'))
            if info_files:
                try:
                    with open(info_files[0], encoding='utf-8') as f:
                        info = json.load(f)
                except Exception:
                    info = {}
            info.setdefault('id', vid)

            vtt_files = glob.glob(os.path.join(tmp, f'{vid}.*.vtt')) or glob.glob(
                os.path.join(tmp, '*.vtt'))
            if not vtt_files:
                log(f"  – no captions available: {name}")
                summary['no_transcript'] += 1
                continue
            try:
                with open(vtt_files[0], encoding='utf-8', errors='replace') as f:
                    cues = clean_vtt_cues(f.read())
                if write_sidecar(txt_path, info, cues):
                    summary['written'] += 1
                    log(f"  [ok] {name}")
                else:
                    summary['no_transcript'] += 1
                    log(f"  – no usable cue times: {name}")
            except Exception as e:
                log(f"  ! {name}: {e}")
                summary['errors'] += 1

    log(f"\nDone — {summary['written']} updated, "
        f"{summary['no_transcript']} without usable times, {summary['errors']} error(s).")
    return summary


_GONE = ('[Private video]', '[Deleted video]')        # what a flat playlist names an entry it can't show


def _when(entry):
    """A playlist entry's date as a number (its timestamp, else its upload day), or None."""
    for key in ('timestamp', 'release_timestamp'):
        value = entry.get(key)
        if isinstance(value, (int, float)) and not isinstance(value, bool):
            return value
    day = str(entry.get('upload_date') or '')
    try:
        return calendar.timegm(time.strptime(day, '%Y%m%d'))
    except ValueError:
        return None


# An episode's number in its title: "#12", "第12話", "Ep 12", "Episode 12", "Part 12", "Vol. 12"
_EPISODE_NO = re.compile(r'(?:#|第|\b(?:ep|episode|part|vol)\.?\s*)\s*(\d{1,4})', re.I)


def _number(entry):
    found = _EPISODE_NO.search(str(entry.get('title') or ''))
    return int(found.group(1)) if found else None


def _falling(values):
    """Do `values` (Nones skipped) fall at least two neighbours to one (only neighbours that differ count)? None when
    no two differ: no evidence."""
    values = [v for v in values if v is not None]
    rising = sum(b > a for a, b in zip(values, values[1:]))
    falling = sum(b < a for a, b in zip(values, values[1:]))
    return None if not (rising or falling) else falling > 2 * rising


def series_reversed(info):
    """(Mado-Q) Is a playlist listed newest first — its entries' dates running newest → oldest at least two neighbours
    to one (yt-dlp's rough dates, `approximate_date`: only neighbours whose dates differ count)? When the dates tell
    nothing (none, or all in one rough bucket: "2 years ago"), the episode numbers in the titles (#12, 第12話, Ep 12)
    vote the same way. No evidence, or no clear majority: no (the maker's order stands). PROVISIONAL."""
    entries = [e for e in (info or {}).get('entries') or () if e]
    by_date = _falling(_when(e) for e in entries)
    return by_date if by_date is not None else bool(_falling(_number(e) for e in entries))


def series_order(info, reverse=None):
    """(Mado-Q, alpha 8 — Sonic: "i want it in the order … their first video") A playlist's entries in learning order,
    its first video first: as the list gives them, unless their dates run mostly newest to oldest — a list YouTube shows
    newest at the top (a podcast adding each episode on top, a channel's uploads) — then turned over. Dates are
    yt-dlp's rough ones (`approximate_date`: "3 weeks ago"); `series_reversed` decides. A channel's uploads read the same
    way start at its oldest. `reverse`: the direction decided already (`list_direction`), else read from the dates.
    PROVISIONAL."""
    entries = [e for e in (info or {}).get('entries') or () if e]
    return entries[::-1] if (series_reversed(info) if reverse is None else reverse) else entries


def series_places(info, reverse=None):
    """(Mado-Q) {video id: {"id": the list's id, "index": its place in `series_order`, the first 1}} of a probed
    playlist ({} for a video or a list without an id): what each transcript's sidecar keeps, and the library orders by."""
    list_id = str((info or {}).get('id') or '').strip()
    if not list_id or info.get('entries') is None:
        return {}
    return {e['id']: {'id': list_id, 'index': n} for n, e in enumerate(series_order(info, reverse), 1) if e.get('id')}


def places_in(root, list_id, ids):
    """(Mado-Q; read only) {video id: index} the transcripts under `root` keep for list `list_id` (their sidecars'
    `playlist`): the places earlier runs gave this list's videos. Only the sidecars of `ids` (the list's videos, by the
    id in their names) are opened — a sidecar carries every cue."""
    found = {}
    for folder, _dirs, names in os.walk(root):
        for name in names:
            vid = VIDEO_ID_RE.search(name[:-len(SIDECAR_SUFFIX)]) if name.endswith(SIDECAR_SUFFIX) else None
            if vid is None or vid.group(1) not in ids:
                continue
            try:
                with open(os.path.join(folder, name), encoding='utf-8') as f:
                    place = json.load(f).get('playlist')
            except (OSError, ValueError, AttributeError):
                continue
            if isinstance(place, dict) and place.get('id') == list_id and type(place.get('index')) is int:
                found[vid.group(1)] = place['index']
    return found


def list_direction(info, known):
    """(Mado-Q, A8Q-4) Is this list read turned over? The way its earlier videos' places (`known`, `places_in`) were
    counted, when they tell — the rough dates of an old list age into one bucket ("2 years ago"), and a later run must
    count as the first did — else its dates (`series_reversed`)."""
    if known:
        agree = {rev: sum(1 for vid, p in series_places(info, rev).items() if known.get(vid) == p['index'])
                 for rev in (False, True)}
        if agree[False] != agree[True]:
            return agree[True] > agree[False]
    return series_reversed(info)


def video_id(url):
    """The video a YouTube link names (`watch?v=…`, `youtu.be/…`), or None."""
    parts = urlsplit((url or '').strip())
    if parts.netloc.lower().endswith('youtu.be'):
        found = parts.path.strip('/').split('/')[0]
    else:
        found = (parse_qs(parts.query).get('v') or [''])[0]
    return found if re.fullmatch(r'[A-Za-z0-9_-]{11}', found or '') else None


def _probe_first(url, log, login=None):
    """(Setup) A link naming a video in a playlist (`watch?v=X&list=…`) is read as its playlist, so X's place in it is
    known (Mado-Q) — quietly, and for LIST_S seconds at most: when the list can't be read in time or doesn't hold X, X
    alone is read as before (A8B-1)."""
    vid = video_id(url)
    if not vid or playlist_link(url) is None:
        return _probe(url, log, single=True, **({'login': login} if login else {}))
    quiet = []
    info = _probe(url, quiet.append, timeout=LIST_S)
    if "Stopped." in quiet:
        log("Stopped.")
        return None
    if info and any(e and e.get('id') == vid for e in info.get('entries') or ()):
        return info
    return _probe(url, log, single=True)


def first_video(url, info, reverse=None):
    """(Alpha 8, setup) The one video a probed link brings in: a video's own link -> it; a playlist's -> the video
    the link names (`watch?v=X&list=…`: X, A8B-L1), else the list's first in learning order (`series_order`) -> (url,
    info), or None (an empty playlist)."""
    if not info or (info.get('_type') != 'playlist' and info.get('entries') is None):
        return (url, info) if info else None
    named = video_id(url)
    entries = series_order(info, reverse)
    for entry in sorted(entries, key=lambda e: e.get('id') != named) if named else entries:
        if entry.get('title') in _GONE:
            continue
        link = entry.get('url') or entry.get('webpage_url')
        if not link and entry.get('id') and site_of(url) == 'youtube':
            link = f"https://www.youtube.com/watch?v={entry['id']}"
        if link:
            return link, dict(entry, _type='url')
    return None


def extract(urls, processed_dir, lang=DEFAULT_LANG, keep_timestamps=False,
            channel_first=True, log=print, should_stop=None, first_only=False, new_only=False, written=None,
            bilibili=None, hearing=None):
    """Download transcripts for the given URLs into processed_dir (grouped). `should_stop()` true (the window that
    asked closed, 3.0) ends the run between lookups and between downloads: what finished stays. `first_only` (alpha
    8, setup): each link brings in one video — its own, or its playlist's first in learning order (`first_video`) —
    and a link that isn't YouTube's or bilibili.tv's is turned away. A playlist's videos keep their place in it
    (`series_places`, in each sidecar: the library puts them in its order, Mado-Q). The smallest download goes first (a single video never waits behind a playlist).
    `new_only` (alpha 8, a playlist's rest after setup's first video): a video already anywhere in the language's data
    folder — `processed_dir`'s parent: the tiers, Library, Graduated, Processed and the trash (its id in a transcript's
    name, `ids_in`) — is never read again: a run stopped half-way goes on where it stopped, and a video the learner
    removed never comes back. `written(path)`: each transcript as it is written. `bilibili` (BILIBILI): the learner's
    {"cookies", "acknowledged"} (`bilibili_access`) — a bilibili.com link is read only with both, signed in; None (a
    caller that never asks, Tk's) turns every bilibili.com link away. A line of bilibili's Share text is its link.
    `hearing` (Michi-YT3, `hearing.Gate`): machine-captioned YouTube videos held to be heard (`_download_bucket`); the
    videos waiting there count as in already for `new_only`."""
    stopped = (lambda: False) if should_stop is None else should_stop
    urls = [link_in(u) for u in urls if u and u.strip()]
    if first_only:                  # (setup's bare `www.…` made a link before the gate, so bilibili.com's is asked too)
        urls = [u if re.match(r'^https?://', u, re.I) else f"https://{u}" for u in urls]
    summary = {'written': 0, 'no_transcript': 0, 'errors': 0}
    # Turned away before anything is fetched: bilibili.com only gives subtitles to signed-in users, and signs in as
    # the learner only with their tick (their account) and the sign-in they chose.
    access = bilibili if isinstance(bilibili, dict) else {}
    login = str(access.get('cookies') or '').strip()
    for url in [u for u in urls if site_of(u) == 'bilibili.com']:
        if access.get('acknowledged') is not True:
            log(f"  ! {BILIBILI_NO_TICK.format(url=url)}")
            summary['errors'] += 1
        elif not login:
            log(f"  ! {BILIBILI_NO_LOGIN.format(url=url)}")
            summary['errors'] += 1
    if access.get('acknowledged') is not True or not login:
        urls = [u for u in urls if site_of(u) != 'bilibili.com']
    if first_only:
        for url in [u for u in urls if not is_supported(u)]:
            log(f"  ! not a YouTube or bilibili link: {url}")
            summary['errors'] += 1
        urls = [u for u in urls if is_supported(u)]
    if not urls:
        if not summary['errors']:
            log("Nothing to do — paste at least one YouTube or bilibili link.")
        return summary

    spec = LANGS.get(lang, LANGS[DEFAULT_LANG])
    log(f"Looking up {len(urls)} item(s) — language: {lang} …\n")

    probe_results = []
    for u in urls:
        if stopped():
            log("Stopped.")
            return summary
        site = site_of(u)
        held_site = {'youtube': youtube_hold.YOUTUBE, 'bilibili.com': youtube_hold.BILIBILI}.get(site)
        if held_site and _held(log, summary, held_site):        # (Yt-B) said once; bilibili.tv links go on
            continue
        waits = youtube_hold.backed_off(video_id(u)) if site == 'youtube' and 'list=' not in u else None
        if waits:                                   # (HOLD-WHY) turned away a moment ago: it alone waits
            log(f"  ! video {video_id(u)}: {youtube_hold.video_words(waits)}")
            summary['errors'] += 1
            continue
        signed = {'login': login} if site == 'bilibili.com' else {}    # (asked of bilibili.com's calls only)
        probe_results.append((u, _probe_first(u, log, **signed) if first_only else _probe(u, log, **signed)))
        if held_site and youtube_hold.held(site=held_site):     # (its refusal said the hold: not again this run)
            summary['held' if site == 'youtube' else f'held:{held_site}'] = True
    places, turned = {}, {}                         # (Mado-Q) each playlist video's place, kept in its sidecar
    root = os.path.dirname(os.path.abspath(processed_dir))
    for u, info in probe_results:
        if info and info.get('entries') is not None and str(info.get('id') or '').strip():
            ids = {e.get('id') for e in info['entries'] if e and e.get('id')}
            turned[u] = list_direction(info, places_in(root, str(info['id']).strip(), ids))
            for vid, place in series_places(info, turned[u]).items():
                places.setdefault(vid, place)          # (A8Q-8) a video in two lists keeps its first list's place
    reverse = {u for u, rev in turned.items() if rev}
    if first_only:
        probe_results = [found for found in (first_video(u, info, turned.get(u)) for u, info in probe_results)
                         if found]
    have = ids_in(os.path.dirname(os.path.abspath(processed_dir))) if new_only else set()
    if new_only and hearing is not None:            # (Michi-YT3) waiting to be heard: in already, never read again
        have |= hearing.waiting_ids()
    counts = {u: len([e for e in info.get('entries') or () if not e or e.get('id') not in have]) or 1
              for u, info in probe_results if info}
    buckets = plan_buckets(probe_results, processed_dir)
    if not buckets:
        log("No videos found.")
        return summary
    if have and all(info.get('entries') is not None and info['entries']
                    and all(e and e.get('id') in have for e in info['entries'])
                    for _u, info in probe_results if info):
        log("\nDone — every video is in already.")
        return summary
    buckets.sort(key=lambda b: sum(counts.get(u, 1) for u in b[0]))

    for bucket_urls, target_dir in buckets:
        if stopped():
            log("Stopped.")
            return summary
        _download_bucket(bucket_urls, target_dir, spec, lang,
                         keep_timestamps, channel_first, log, summary, should_stop, counts=counts, single=first_only,
                         skip=have, written=written, places=places, reverse=reverse, hearing=hearing,
                         **({'login': login} if any(site_of(u) == 'bilibili.com' for u in bucket_urls) else {}))
    said = hearing.said() if hearing is not None else None
    if said:
        log(said)

    log(f"\nDone — {summary['written']} written, "
        + (f"{summary['waiting']} waiting to be heard, " if summary.get('waiting') else "")
        + f"{summary['no_transcript']} without {lang} captions, "
        f"{summary['errors']} error(s).")
    return summary
