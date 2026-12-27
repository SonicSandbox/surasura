# SPDX-License-Identifier: GPL-3.0-or-later
"""鵜 Ukai's page captions (UKAI-CAPTIONS, Ukai's CONTRACT.md v11; spec TheForge `3.0/tracks/connect/work/ukai-captions/
SPEC.md` Part 1, Sonic's yes 2026-12-18): a YouTube video comes in from the caption track the learner's own player
loaded — sent by Ukai beside its watch link on *Send* or *Add YouTube videos I open* — written as **the exact file the
YouTube downloader would write** for it: its header (`build_text`), its cue sidecar (`build_sidecar`), its name
(`transcript_name`) in its channel's folder under the YouTube folder (`plan_buckets`' rule). No yt-dlp run, no hold, no
risk tick: Surasura makes no YouTube call for it. Everything after (New arrivals, the store, Generate, the cover by
its `[<id>]`, Connect) reads it as it reads a downloaded one. Qt-free; the window's half is `qt_youtube.run`.

- `of(body, video)` -> the checked captions (a `dict`) or None when the body has none; raises `youtube.Bad` (400).
- `usable(c, language)` -> why the door goes the downloader's way instead (a language that isn't the library's, a
  track too short to be the video's), or None. Every such case falls back to today's route, logged.
- `place(data_dir, c)` -> where the downloader would write it; `transcript(c, language)` -> (info, text, sidecar).
- `write(path, text, payload)` -> the transcript and its sidecar, each written whole then renamed.
"""
import json
import os
import re
import threading

SCHEMA = 1
MAX_TEXT = 300                          # a title's or a channel's characters (one printable line)
MIN_LINES = 3                           # fewer lines than this: not the video's text (the downloader decides)
LONG_S = 300                            # a video at least this long ...
MIN_SHARE = 0.10                        # ... whose lines end before this share of it: a partial track
KINDS = {False: "manual", True: "native auto"}  # the downloader's header kinds (`resolve_caption`)
_DATE = re.compile(r"(\d{4})-(\d{2})-(\d{2})")     # (`fullmatch`: never a trailing line break)
_BREAKS = "\t\n\v\f\r\x1c\x1d\x1e\x85\u2028\u2029"     # what `str.splitlines` breaks at: read as a space
_HALF = re.compile("[\ud800-\udfff]")                 # half a character (a cut emoji): no file can be written with it
# Why the captions weren't used (the log line's; never shown)
OTHER_LANGUAGE = "they aren't in the open library's language"
SHORT = "too few lines for the video"
PARTIAL = "they end too early in the video"


def _line(value, what):
    """A title or a channel: "" when absent, else one line of at most MAX_TEXT characters — a line break or a tab read
    as a space, a control character left out (a title's U+3000 or zero-width space stays, as yt-dlp keeps it)."""
    from modules.ukai.youtube import Bad
    if value is None:
        return ""
    if not isinstance(value, str):
        raise Bad(f"captions' {what} must be text")
    value = "".join(" " if ch in _BREAKS else ch for ch in _HALF.sub("", value)
                    if ch in _BREAKS or not (ord(ch) < 32 or 127 <= ord(ch) < 160)).strip()
    if len(value) > MAX_TEXT:
        raise Bad(f"captions' {what} must be at most {MAX_TEXT} characters")
    return value


def of(body, video):
    """`POST /v1/youtube`'s optional `captions` (v11) for the one watch link of `video` -> {"video", "language",
    "asr", "source", "title", "channel", "published", "seconds", "cues": [(start, end, text)]}, or None: the body has
    none (today's route). Raises `youtube.Bad`."""
    from modules.ukai import score
    from modules.ukai.youtube import Bad
    got = body.get("captions")
    if got is None:
        return None
    if not isinstance(got, dict) or got.get("schema") != SCHEMA:
        raise Bad(f"captions: schema {SCHEMA} only")
    if got.get("video") != video:
        raise Bad("captions must be the link's own video's")
    language = got.get("language")
    if language not in score.NAMES:
        raise Bad("captions' language must be ja or zh")
    if not isinstance(got.get("asr"), bool):
        raise Bad("captions' asr must be true or false")
    published = got.get("published")
    if published is not None and (not isinstance(published, str) or not _DATE.fullmatch(published)):
        raise Bad("captions' published must be YYYY-MM-DD")
    seconds = got.get("seconds")
    if seconds is not None:
        try:
            seconds = score._seconds(seconds)
        except score.Bad:
            raise Bad("captions' seconds must be the video's length") from None
    try:
        cues = score.cues_of(got.get("cues"))
    except score.Bad as e:
        raise Bad(f"captions: {e}") from None
    cues = [(start, end, _HALF.sub("", text)) for start, end, text in cues]
    return {"video": video, "language": language, "asr": got["asr"],
            "source": "player" if got.get("source") == "player" else "page",
            "title": _line(got.get("title"), "title"), "channel": _line(got.get("channel"), "channel"),
            "published": published, "seconds": seconds, "cues": cues}


def usable(c, language):
    """Why these captions aren't written (the downloader's route instead), or None."""
    if c["language"] != language:
        return OTHER_LANGUAGE
    if len(_cleaned(c)) < MIN_LINES:              # (the lines the file would hold: a bare number or a repeat isn't one)
        return SHORT
    if c["seconds"] and c["seconds"] >= LONG_S and max(end for _s, end, _t in c["cues"]) < MIN_SHARE * c["seconds"]:
        return PARTIAL
    return None


def info_of(c):
    """The yt-dlp info the downloader would hold for the video (only what its writers read): id, title, channel,
    upload date, length, address."""
    info = {"id": c["video"], "webpage_url": f"https://www.youtube.com/watch?v={c['video']}"}
    if c["title"]:
        info["title"] = c["title"]
    if c["channel"]:
        info["channel"] = c["channel"]
    if c["published"]:
        info["upload_date"] = c["published"].replace("-", "")
    if c["seconds"]:
        info["duration"] = int(c["seconds"])
    return info


def place(data_dir, c):
    """The transcript's path: the YouTube folder beside `data_dir`'s Processed, its channel's folder (`folder_name`;
    none named: the YouTube folder itself, as `plan_buckets`), the downloader's name for Ukai's links' runs
    (`transcript_name`, channel first: `qt_window.fetch_links`)."""
    from modules.youtube_downloader import downloader as core
    home = core.youtube_dir(os.path.join(data_dir, "Processed"))
    info = info_of(c)
    folder = os.path.join(home, core.folder_name(info["channel"])) if info.get("channel") else home
    return os.path.join(folder, core.transcript_name(info, "youtube", True))


def _stamp(seconds):
    ms = int(round(seconds * 1000))
    return "%02d:%02d:%02d.%03d" % (ms // 3600000, ms // 60000 % 60, ms // 1000 % 60, ms % 1000)


def _cleaned(c):
    """The lines as the downloader reads a caption file (`caption_lines`): [(text, start second, its finer times)]."""
    from modules.youtube_downloader import downloader as core
    vtt = "WEBVTT\n\n" + "".join(f"{_stamp(start)} --> {_stamp(end)}\n{text}\n\n" for start, end, text in c["cues"])
    return core.caption_lines(vtt, False)


def transcript(c, language):
    """-> (info, text, sidecar payload): the downloader's own `build_text` / `build_sidecar` over the lines read as it
    reads a caption file (`caption_lines`: tags out, a line repeated at once kept once, its start in whole seconds, its
    finer times beside them for the journey's ▶), its body one flowing paragraph (`' '.join`, its run for Ukai's
    links: no timestamps)."""
    from modules.youtube_downloader import downloader as core
    lines = _cleaned(c)
    cues, fine = [(text, sec) for text, sec, _f in lines], [f for _t, _s, f in lines]
    info = info_of(c)
    lang = core.LANG_BY_CODE.get(language, core.DEFAULT_LANG)
    body = " ".join(text for text, _sec in cues)
    return info, core.build_text(info, body, lang, KINDS[c["asr"]]), core.build_sidecar(info, cues, None, fine)


def write(path, text, payload):
    """The transcript and its sidecar at `path`, each written whole then renamed (the sidecar first: the library never
    reads a transcript whose times are missing)."""
    from app.path_utils import SIDECAR_SUFFIX
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tag = f".{os.getpid()}-{threading.get_ident()}.tmp"
    side = os.path.splitext(path)[0] + SIDECAR_SUFFIX
    for target, data in ((side, json.dumps(payload, ensure_ascii=False)), (path, text)):
        try:
            with open(target + tag, "w", encoding="utf-8") as f:
                f.write(data)
            os.replace(target + tag, target)
        except BaseException:
            try:
                os.remove(target + tag)
            except OSError:
                pass
            raise
    return path
