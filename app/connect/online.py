"""An online title's video, fetched to make its cards (Michi-YT, 3.0; Sonic 2026-11-07: "And YouTube should be taken
care of. Obviously it needs to download the video. I thought Anki miner had that in the API. … Once extracted the
video is deleted. And the play button opens it up.").

A YouTube title in the library is only its transcript (the downloader's `.txt` and its cue sidecar, `source_type`
"youtube"): there is no video on this computer to cut a card from. Connect now fetches it for the job that mines it:

- **Anki Miner's own `fetch`** (Z-8, 3.11.0 `cli/api/fetch.py`): one YouTube video and its captions into
  `<connect>/online/<run>/fetch-<n>/` — the one folder every fetched video lives in, nothing else ever there; never
  the library, never the user's folders. Its captions (`youtube_subtitle_source` "captions", not aligned) are the
  subtitle the job picks its words from and Anki Miner cuts from: they came down with that video, timed to it (the
  library's transcript keeps whole seconds only). Its quality is Anki Miner's own (`YOUTUBE_MAX_HEIGHT` 720, best
  audio); the card audio is the profile's own bitrate, never lowered here.
- **Captions no person wrote** (Michi-YT2, based on Mattias's #455: "I don't want YouTube's auto-generated subs. They
  are never good."): a video whose library transcript names YouTube's speech recognition or its machine translation
  in its header (`Captions: ja (native auto)`, `HEARD`) is fetched with `youtube_subtitle_source` "transcribe" —
  Anki Miner skips YouTube's captions and makes the subtitle from the video's audio with the speech model it has
  (`subtitle_source`). Never an "auto-translated" one (review r1 M1): its captions are translated from another spoken
  language (the downloader's `resolve_caption`), so the audio isn't the library's language — Anki Miner's own
  captions-and-dub rule (`auto_dub`) or its refusal stand, as before. Only one it has: Anki Miner's `fetch` refuses "transcribe" before downloading
  anything when it has none (3.11.0 / 3.12.0 `cli/api/fetch.py` `speech_problem`) and never downloads a model there,
  so `Steps.download` asks first (`anki_miner.speech_ready`) and, with none, takes YouTube's captions as before and
  says so once (`CAPTIONS_KEPT`). A person's captions, or a header naming no kind, are taken as before.
  **Only with a large speech model** (Michi-YT5, Sonic 2026-11-15, after Michi-YT4's measurement): in `LARGE_ONLY`'s
  languages a video is heard only while the profile's model is a large one (`anki_miner.listens_large`); with `small`,
  `medium` (PROVISIONAL) or a model not known it keeps YouTube's captions, saying nothing (`NOT_LARGE`).
- **yt-dlp:** the YouTube downloader's own binary (`modules/youtube_downloader/ytdlp_manager`, kept up to date by it)
  is put on Anki Miner's PATH for the call; one Anki Miner downloaded itself comes first (its resolver's order).
- **Gone after** (`drop`): as soon as Anki Miner has made the job's clips and pictures, and whenever the job stops
  short (your *Stop*, a failure, a wait, an update, Connect's exit: `runner._language`'s `finally`), and every
  leftover at Connect's start and end (`sweep`). A re-mine fetches it again.
- **Its troubles in plain words** (`Trouble`): the language's own (`standing`: the risk tick off, no yt-dlp, no room
  on the disk, an Anki Miner without `fetch`, YouTube offline or asking to prove you're no bot) once for the language;
  a video's own (private, removed, age-restricted, members only, live, too long, no captions in the language) once
  for its episode.
- **YouTube's bot check** (Yt-B, `app/youtube_hold.py`): a fetch takes its turn — one YouTube call at a time on the
  computer, the downloader's too, a little apart — and none is asked for while a hold runs; the first refusal ("not a
  bot", HTTP 429) holds every YouTube call for a day, said with when it ends.

Netflix and Disney+ (`BROWSER_SITES`, 鵜 Ukai's: only while its half is on, `door.ukai_on`) are never fetched nor
tried: their words are picked from the transcript's own cues and their lines recorded in the learner's browser by Ukai
(`connect.browser`, `runner._browser_clips`), never *No video*.

bilibili.tv (`SITES`) is told plainly, never fetched: Anki Miner's `fetch` takes YouTube links only (`files.py`
`_fetch_episode`), and bilibili.tv's picture and sound come apart, which only an ffmpeg joins — Surasura ships none
(PROVISIONAL, asked of the lead). ▶ keeps opening the page online (`play.online_link`).

**bilibili.com** (BILIBILI s2, Plan B — the lead 2026-12-08; `BILIBILI_COM`, the site `of` names from the title's link):
Anki Miner's `fetch` takes YouTube links only, so `fetch_bilibili` has the YouTube downloader's own yt-dlp fetch the one
video, signed in as the learner chose (`bilibili_cookies`), at most 720 high, its picture and sound joined by **Anki
Miner's own bundled ffmpeg** (`clips._binaries`: an Anki Miner with none — a source checkout — says it can't be made
yet, `BILIBILI_NO_FFMPEG`), with the subtitle the library's transcript came from, into the same `place(job_id)`, gone by
the same `drop` / `sweep`. Its yes is bilibili's own tick and a sign-in, never YouTube's tick; paced and held as
bilibili.com's (`youtube_hold`, `site=BILIBILI`). Anki Miner's API stays the later route if its `fetch` opens to it.

Standard library only; no Qt. The network call itself is Anki Miner's, or for bilibili.com the downloader's yt-dlp's
(CLAUDE.md §1, Module-driven: the network map's items).
"""
import html
import json
import logging
import os
import re
import shutil
import time

from app import youtube_hold
from app.connect import stopping

log = logging.getLogger("surasura-cli")

SITES = ("youtube", "bilibili")         # the online items' `source_type`s Connect fetches or tells (`is_online`)
# Netflix and Disney+ (鵜 Ukai's, `modules/ukai`): never fetched — their video is DRM'd, and nothing here ever tries —
# their lines are recorded in the browser by Ukai instead (`connect.browser`); online titles only while Ukai's half is
# on (`door.ukai_on`): off, a Netflix item is the plain transcript it was before
BROWSER_SITES = ("netflix", "disneyplus")
KIND = "online-video"                   # Connect's *Needs you* kind for all of it (the language's, or a video's)
FOLDER = "online"                       # <connect>/online: every fetched video, and nothing else
FLOOR = 3 * 1024 ** 3                   # free bytes before a fetch: a 2-hour 720p video (Anki Miner's longest) fits
FETCH_TIMEOUT = 2 * 60 * 60.0           # one video, probed and downloaded (Anki Miner's own probe and download limits)
# … and its subtitle made from its audio after (review r1 S2): Anki Miner's longest video (2 h) heard by large-v3 on a
# CPU (about 1x real time: the 3.0 plan's AB/measure.md) on top
TRANSCRIBE_TIMEOUT = 2 * FETCH_TIMEOUT
UPDATE_EVERY = 2                        # polls (a second each) between two looks for an update staged

# The words (PROVISIONAL: lean A, asked of the lead) — the language's own trouble, once for it
NOT_TICKED = ("Its video is downloaded to make its cards once you tick “I understand the risks” in YouTube… "
              "(Add → YouTube…, or ⋯ in its window).")
NO_YTDLP = ("yt-dlp isn't on this computer, so its video can't be downloaded: open YouTube… and choose "
            "⋯ → Update yt-dlp.")
NO_ROOM = "There isn't room on the disk to download its video (about 3 GB free is needed)."
NO_FETCH = "This Anki Miner can't download videos: update it from Settings → Tools."
OFFLINE = "YouTube couldn't be reached (is this computer online?): Connect tries again at its next start."
BOT = ("YouTube asked to prove this computer isn't a bot, so its video wasn't downloaded: Connect tries again at its "
       "next start.")
# (HOLD-WHY s2) YouTube limited the whole session for up to an hour (`youtube_hold.LIMITED`), its end not noted; with
# it, `youtube_hold.words`. Either waits while Connect runs and is asked again once over (s3: `runner.download`)
LIMITED = youtube_hold.LIMITED_HEAD + " about an hour"
# … and a video's own, once for its episode
PRIVATE = "This video is private: its video can't be downloaded."
REMOVED = "This video isn't on YouTube any more (removed, or unavailable here)."
AGE = "YouTube asks to sign in for this video (age-restricted): its video can't be downloaded."
MEMBERS = "This video is for the channel's members only: its video can't be downloaded."
LIVE = "This is a live stream: there is no video to download yet."
NO_CAPTIONS = "This video has no captions in its language on YouTube, so its cards can't be timed."
NO_LINK = "Its video's page isn't known (the downloader kept no link), so its video can't be downloaded."
STALE = "yt-dlp needs updating to download this video: open YouTube… and choose ⋯ → Update yt-dlp."
NO_FFMPEG = "Anki Miner can't find ffmpeg, which it needs to download videos."
BILIBILI = "bilibili.tv videos can't be downloaded to make cards yet: ▶ opens its page."
FAILED = "Its video couldn't be downloaded ({why})."
# UKAI-FOLLOW (Sonic's yes 2026-12-17): YouTube's HTTP 403 on the download itself — one video and format at a time (the
# next video came down in the live run), so the video's own, tried again at the next start; yt-dlp's words go to the
# log (`_refused`), never to the learner (PROVISIONAL words)
FORBIDDEN = "⏳ YouTube refused its download for now: tried again at the next start."
# (HOLD-WHY) YouTube turned this one video away (HTTP 429, too many requests): it alone waits, every other video goes
# on; its end noted, `youtube_hold.video_words` (s3: asked again once it is over, while Connect runs)
TURNED_AWAY = youtube_hold.VIDEO_HEAD + " — again soon"
# (BILIBILI s2) a bilibili.com title (`of`'s site), fetched by the downloader's yt-dlp signed in — PROVISIONAL words
BILIBILI_COM = "bilibili.com"
SITE_CAPTIONS = "site"                  # `Steps.fetched_with` for it: the subtitle came with the video from its site
BILIBILI_NOT_TICKED = ("Its video is downloaded to make its cards once you tick “I understand the risks to my bilibili "
                       "account” in YouTube… (⋯ › bilibili.com sign-in).")
BILIBILI_NO_LOGIN = ("bilibili.com gives its videos' subtitles only to signed-in users: choose how Surasura signs in, in "
                     "YouTube… (⋯ › bilibili.com sign-in).")
BILIBILI_NO_FFMPEG = ("bilibili.com videos can't be downloaded to make cards with this Anki Miner yet (it has no ffmpeg "
                      "of its own to join their picture and sound): ▶ opens its page.")
BILIBILI_OFFLINE = "bilibili.com couldn't be reached (is this computer online?): Connect tries again at its next start."
BILIBILI_GONE = "This video isn't on bilibili.com any more (removed, private, or unavailable here)."
BILIBILI_NO_SUBTITLE = "This video has no subtitles in its language on bilibili.com, so its cards can't be timed."
BILIBILI_NOT_SIGNED_IN = ("bilibili.com: not signed in, so it gave no subtitles — sign in to bilibili.com in your browser "
                          "again (or export a new cookies.txt): Connect tries again at its next start.")
TOO_LONG = "it took over 2 hours"
# Michi-YT2: Anki Miner's `youtube_subtitle_source` — YouTube's captions (a person's first), or its own speech model
# on the video's audio (`subtitle_source`)
CAPTIONS, TRANSCRIBE = "captions", "transcribe"
NO_SPEECH = "Anki Miner has no speech model to make this video's subtitles from its audio."
NOT_HEARD = "Anki Miner couldn't make this video's subtitles from its audio."     # (no speech heard, or its sound)
# The caption kinds whose video is heard instead (`subtitle_source`): YouTube's own speech recognition, in the video's
# own language — one of `analyzer.AUTO_CAPTIONS`, never its machine translation
HEARD = frozenset(("native auto",))
# Michi-YT5: the languages heard only with a large speech model (Japanese: measured against a person's captions —
# small about level with YouTube's, large-v3's family clearly better); Chinese is heard with any model, as in 3.0.11
# (PROVISIONAL: unmeasured)
LARGE_ONLY = frozenset(("ja",))
# … and `Steps.fetched_with`'s word for a video whose captions were kept for that (the model a small one, or not
# known): fetched with CAPTIONS, never the no-model note
NOT_LARGE = "not-large"
# Michi-YT3: `Steps.fetched_with`'s word for a title heard at arrival (`of`'s `heard`): fetched with CAPTIONS, its
# subtitle the heard words kept in its sidecar (`heard_srt`) — never transcribed again, no speech model needed
HEARD_TEXT = "heard-text"
# … said once (its own *Needs you* note, never a wait: the cards are made from YouTube's captions meanwhile;
# PROVISIONAL words)
CAPTIONS_KEPT_KIND = "online-captions"
CAPTIONS_KEPT = ("Cards from YouTube videos whose only captions are YouTube's automatic ones are made from those "
                 "captions for now: Anki Miner has no speech model to make better subtitles from the audio. Once it "
                 "has one, the next videos get subtitles made from their audio.")
# The language's troubles no other video gets past this run (`Steps.download`): asking each would only wait them out
HELD = (OFFLINE, BOT, LIMITED, NO_ROOM)

# What Anki Miner (and the yt-dlp lines it passes on) says -> the words above. First match wins; `standing` the
# language's trouble (`Trouble.standing`)
_SAYS = (
    (re.compile(r"age[- ]restrict|confirm your age|inappropriate for some users", re.I), AGE, False),
    (youtube_hold.REFUSED, BOT, True),             # (Yt-B: said as the hold, `fetch`)
    (youtube_hold.LIMITED, LIMITED, True),         # (HOLD-WHY s2: the session's limit, every call's hold; before BUSY)
    (youtube_hold.BUSY, TURNED_AWAY, False),       # (HOLD-WHY: HTTP 429 is the video's own wait, `fetch`)
    (re.compile(r"update yt.?dlp|downloadable format|requested format", re.I), STALE, True),
    (re.compile(r"ffmpeg", re.I), NO_FFMPEG, True),
    (re.compile(r"speech model|speech engine", re.I), NO_SPEECH, True),    # (Michi-YT2: "transcribe" refused)
    (re.compile(r"transcri|recogni[sz]ed no speech", re.I), NOT_HEARD, False),     # (… or it heard nothing)
    (re.compile(r"private video|video is private|\bprivate\b", re.I), PRIVATE, False),
    (re.compile(r"members[- ]only|join this channel|channel members", re.I), MEMBERS, False),
    (re.compile(r"live stream|is live|premieres? in|live event", re.I), LIVE, False),
    (re.compile(r"no (?:\w+ )?(?:captions|subtitles)|captions only|has no captions", re.I), NO_CAPTIONS, False),
    (re.compile(r"unavailable|removed|deleted|terminated|no longer available|does not exist|not available",
                re.I), REMOVED, False),
    (re.compile(r"HTTP Error 403", re.I), FORBIDDEN, False),     # (after the lasting reasons, before offline)
    (re.compile(r"getaddrinfo|network is unreachable|timed out|connection|resolve host|offline|errno 110|"
                r"unable to download webpage", re.I), OFFLINE, True),
)


class Trouble(Exception):
    """A fetch that didn't give a video: `say` (plain words), `standing` (the language's trouble, once for it; else
    the video's own)."""

    def __init__(self, say, standing=False):
        super().__init__(say)
        self.say, self.standing = say, standing


def is_online(item):
    """Is this item (a `store.item` dict) an online title's episode — its file a downloaded transcript, or one Ukai
    sent while its half is on?"""
    if not item:
        return False
    kind = item.get("source_type")
    if kind in BROWSER_SITES:
        from app import door
        return door.ukai_on()
    return kind in SITES


def of(language, item, pairing=None):
    """What a job needs of an online item -> {"site", "url" (or None: no link kept), "names": [the transcript's folder,
    its name], "captions": the kind its transcript's header names (`analyzer.caption_kind`: "manual", "native auto",
    "auto-translated"), or None, "heard": its words heard at arrival (Michi-YT3: its sidecar's `heard` block, `heard_srt`)}
    — the names its cards' Source carries (`runfile.episode(names=)`), so 順's one source-name rule ties them to the
    transcript as it ties any card to its file; None for any other item. Never writes."""
    if not is_online(item):
        return None
    from app.services import play
    rel = str(item.get("rel_path") or "").replace("\\", "/")
    url, _why = play.online_link(language, rel, pairing)
    folder, name = os.path.basename(os.path.dirname(rel)), os.path.splitext(os.path.basename(rel))[0]
    site = item["source_type"]
    if site == "bilibili" and url and _site_of(url) == BILIBILI_COM:    # (BILIBILI s2: one source type, two sites)
        site = BILIBILI_COM
    return {"site": site, "url": url, "names": [folder or name, name], "captions": _caption_kind(language, rel),
            "heard": site == "youtube" and _heard_cues(language, rel) is not None}


def _heard_cues(language, rel):
    """(Michi-YT3) The heard cues [[start ms, end ms, text]] a transcript's sidecar keeps (`hearing.py`'s `heard` block),
    or None (no sidecar, no block, or one that isn't whole)."""
    from app.path_utils import SIDECAR_SUFFIX, get_data_path
    path = os.path.splitext(os.path.join(get_data_path(language), *rel.split("/")))[0] + SIDECAR_SUFFIX
    try:
        with open(path, encoding="utf-8") as f:
            heard = (json.load(f) or {}).get("heard")
    except (OSError, ValueError, AttributeError):
        return None
    cues = heard.get("cues") if isinstance(heard, dict) else None
    if not isinstance(cues, list) or not cues or not all(
            isinstance(c, list) and len(c) == 3 and isinstance(c[0], int) and isinstance(c[1], int)
            and isinstance(c[2], str) and 0 <= c[0] <= c[1] for c in cues):
        return None
    return cues


def _stamp(ms):
    return f"{ms // 3600000:02d}:{ms // 60000 % 60:02d}:{ms // 1000 % 60:02d},{ms % 1000:03d}"


def heard_srt(language, rel, job_id):
    """(Michi-YT3) A heard title's subtitle: its sidecar's heard cues written as SubRip into the job's own folder
    (`place`, gone with it) -> its path, or None (no whole `heard` block: YT2's path, as before)."""
    cues = _heard_cues(language, rel)
    if cues is None:
        return None
    here = place(job_id)
    os.makedirs(here, exist_ok=True)
    out = os.path.join(here, "heard.srt")
    with open(out, "w", encoding="utf-8", newline="\n") as f:
        for n, (start, end, text) in enumerate(cues, 1):
            f.write(f"{n}\n{_stamp(start)} --> {_stamp(end)}\n{text}\n\n")
    return out


SOON_MS, LATE_MS = 2000, 10000          # a line starts this much before / after its transcript's second: that one is whole,
#                                         and its line may hold the sentence further in (Anki Miner cuts its own lines)
SAME = 0.85                             # the same sentence written otherwise: this share of the line's sounds heard there (or
GAP = 1                                 # all but GAP of a short one's: 思ってる), in order, never more than GAP of them together
#                                         missing or put in — and none of a word of its own: 手 heard 目, 一碗 heard 两碗 is
#                                         another sentence (PROVISIONAL)
_CONTENT = frozenset(("名詞", "代名詞", "動詞", "形容詞", "形状詞", "副詞"))
_JA_FILLERS = frozenset(("まあ", "彼の"))     # by lemma, beside UniDic's interjections: まあ, and あの where it reads "that"
_ZH_FILLERS = frozenset(("那个", *"嗯呃额啊哦噢喔唔哎唉诶欸"))     # said in thinking or in answer: a page leaves them out
_ZH_SMALL = frozenset("的得地了着过吗呢吧嘛呀啦儿他她它")          # written one for the other, or dropped, in the same sentence


def _number(digits, language):
    """A number's digits as a person writes them out (1回 is 一回, 20 is 二十): another spelling. Over four, one by one."""
    if len(digits) > 4 or digits.startswith(("0", "０")):
        return "".join("〇一二三四五六七八九"[int(d)] for d in digits)
    return "".join(("" if d == "1" and unit and (unit == "十" or language == "ja") else "〇一二三四五六七八九"[int(d)]) + unit
                   for d, unit in zip(str(int(digits)), ("千", "百", "十", "")[-len(digits):]) if d != "0")


def _sounds(text, language, tokenizer, line=None):
    """`text` as it sounds -> [(a sound, its word, whether that word is one of content)], a character each: Japanese by its
    kana as said (を is オ, 東京 トーキョー), Chinese by its characters; no marks, no spaces. `line`: the words of the line
    it is held against: a filler or an interjection that line hasn't (えっと, うん; 嗯, 那个) is left out."""
    from app.connect import sentences
    text = re.sub(r"\d+", lambda m: _number(m.group(), language), text)
    if language == "zh":
        pieces = [(p, p, p in _ZH_FILLERS, p not in _ZH_SMALL) for p in re.findall("那个|.", text)]
    else:
        pieces = [(getattr(f, "pron", None) or node.surface, f.lemma or node.surface,
                   f.pos1 == "感動詞" or f.lemma in _JA_FILLERS,
                   f.pos1 in _CONTENT and f.lemma != "居る")         # (思っている is 思ってる)
                  for node in tokenizer.tagger(text) for f in (node.feature,)]
    return [(sound, word, content and not filler) for said, word, filler, content in pieces
            if line is None or not filler or word in line for sound in sentences.norm_line(said).casefold()]


def _one_script(text, language):
    """Chinese in Simplified, to compare: Anki Miner may hear a title in the other script than its page's."""
    from app import zh_script
    return zh_script.convert(str(text or ""), "s") if language == "zh" else str(text or "")


def heard_at(read, language, line, at_ms, tokenizer):
    """ONLINE-LINE: when an online title's video says the line pressed -> (start, end) in ms, or None: it says something
    else there. `read`: the captions that came down with it (`cues.read`), which may cut the line into other cues;
    `at_ms`: its transcript's second. The cues there whose text is the line's; none (Anki Miner heard the video itself:
    another spelling, a filler the page left out), those that sound most like it (`_sounds`: SAME, GAP), no word of
    content missing, put in or changed."""
    import difflib
    from app.connect import sentences
    line = _one_script(" ".join(str(line or "").split()), language)
    near = sorted((c.start, c.end, _one_script(c.text, language)) for c in read if (c.text or "").strip() and c.end > c.start)
    first = sorted((n for n, c in enumerate(near) if (c[0] >= at_ms - SOON_MS or c[1] > at_ms) and c[0] <= at_ms + LATE_MS),
                   key=lambda n: abs(near[n][0] - at_ms))

    def runs(n, says, size):
        """The cues from `n` on, one more at a time, until they say half as much again as the line -> (the last, what
        they say)."""
        held = says(n)[:0]
        for last in range(n, len(near)):
            held = held + says(last)
            yield last, held
            if len(held) > 1.5 * size:
                return

    def when(n, last):
        return near[n][0], max(end for _start, end, _text in near[n:last + 1])
    want, texts = sentences.norm_line(line), {}

    def text_of(n):
        if n not in texts:
            texts[n] = sentences.norm_line(near[n][2])
        return texts[n]
    found = []
    for n in first if want else ():
        for last, held in runs(n, text_of, len(want) + len(text_of(n))):
            if 0 <= held.find(want) < len(text_of(n)):      # (it starts in the first of them)
                found.append((len(held) > 2 * len(want), when(n, last)))    # (うん。 its own cue's before one inside another)
                break
    if found:
        return min(found, key=lambda f: f[0])[1]            # (the nearest first: `first`'s order)
    said = _sounds(line, language, tokenizer)
    words, heard = {word for _sound, word, _content in said}, "".join(sound for sound, _word, _content in said)
    sounds, best = {}, None

    def sounds_of(n):
        if n not in sounds:
            sounds[n] = _sounds(near[n][2], language, tokenizer, words)
        return sounds[n]
    for n in first if said else ():
        for last, held in runs(n, sounds_of, len(said)):
            blocks = difflib.SequenceMatcher(None, heard, "".join(h[0] for h in held), autojunk=False).get_matching_blocks()
            missing, added = [said[:blocks[0].a]], []           # (what is before and after it there is its neighbours')
            for a, b in zip(blocks, blocks[1:]):
                missing.append(said[a.a + a.size:b.a])
                added.append(held[a.b + a.size:b.b] if b.size else [])
            there = {word for _sound, word, _content in held}
            same = len(said) - sum(map(len, missing))
            if same < min(SAME * len(said), len(said) - GAP if len(said) > 3 else len(said)) or max(map(len, missing + added)) > GAP \
                    or any(content and word not in there for part in missing for _sound, word, content in part) \
                    or any(content and word not in words for part in added for _sound, word, content in part):
                continue
            rank = (same / (len(said) + len(held)), -abs(near[n][0] - at_ms))
            if best is None or rank > best[0]:
                best = rank, when(n, last)
    return best and best[1]


def line_alone(subtitle, line, at, folder):
    """ONLINE-LINE: the subtitle Anki Miner is handed for a pressed line -> a file in `folder`, named as `subtitle`,
    that says `line` alone from `at[0]` to `at[1]` (`heard_at`): the card's text is the line picked (as
    `lineup.lines_only`, CARD-DRILL). Raises OSError."""
    os.makedirs(folder, exist_ok=True)
    out = os.path.join(folder, os.path.splitext(os.path.basename(subtitle))[0] + ".srt")
    with open(out, "w", encoding="utf-8", newline="\n") as f:
        f.write(f"1\n{_stamp(at[0])} --> {_stamp(at[1])}\n{' '.join(str(line).split())}\n")
    return out


ASKS = (NOT_TICKED, BILIBILI_NOT_TICKED, BILIBILI_NO_LOGIN)      # what `_asks` says


def _asks(site, settings):
    """What a title's site still asks of the learner before a download — its tick, its sign-in — in words, or None."""
    if site != BILIBILI_COM:
        return None if settings.get("youtube_risk_acknowledged") is True else NOT_TICKED
    if settings.get("bilibili_risk_acknowledged") is not True:
        return BILIBILI_NOT_TICKED
    return None if str(settings.get("bilibili_cookies") or "").strip() else BILIBILI_NO_LOGIN


def still(why, settings):
    """KNOWN-SMALL: a kept reason `why` as it stands now (`settings`: a function giving them, asked only for a tick's or a
    sign-in's): itself, the next thing its site asks, or None once nothing is asked any more. Any other reason: itself."""
    if why == NOT_TICKED:
        return _asks("youtube", settings())
    if why in (BILIBILI_NOT_TICKED, BILIBILI_NO_LOGIN):
        return _asks(BILIBILI_COM, settings())
    return why


def let_go(why, settings):
    """KNOWN-STALE: is `why` a tick's or a sign-in's reason, and nothing more asked by its site as `settings` stand?"""
    return why in ASKS and still(why, lambda: settings) is None


def pressed_waits(settings):
    """KNOWN-STALE: does a card pressed on the journey (⇄, *Add now*) wait only for a tick or a sign-in given now? Its
    job's reason once it has one, else the press's own (`swap.say_why`). Never raises: a ledger that can't be read
    starts nothing (Connect's next start tries the press)."""
    from app.connect import ledger, swap
    try:
        return any(let_go(row["job_reason"] if row["job_state"] in ledger.OPEN else
                          row["why"] if row["state"] == swap.ASKED else None, settings)
                   for lang in ("ja", "zh") for row in swap.journey_asks(lang))
    except Exception:
        log.info("Whether a press waits for the tick just given couldn't be read", exc_info=True)
        return False


def not_now(web, settings):
    """ONLINE-LINE: why a title's video can't be downloaded just now, known without asking its site — its tick, its
    sign-in, a hold after a refusal — in the words Connect's own job says (`Steps.download`), or None."""
    asks = _asks(web.get("site"), settings)
    if asks:
        return asks
    if web.get("site") == BILIBILI_COM:
        until = youtube_hold.held(site=youtube_hold.BILIBILI)
        return youtube_hold.words(until, site=youtube_hold.BILIBILI) if until else None
    until = youtube_hold.held()
    if until:
        return youtube_hold.words(until)
    video = _video_of(web.get("url"))
    waits = youtube_hold.backed_off(video) if video else None
    return youtube_hold.video_words(waits) if waits else None


def _site_of(url):
    """The downloader's name for a link's site (`downloader.site_of`), or None when the module is absent."""
    try:
        from modules.youtube_downloader import downloader
    except Exception:
        return None
    return downloader.site_of(url)


HEAD = 4096                             # bytes of a transcript read for its header (six short lines)


def _caption_kind(language, rel):
    """The caption kind the transcript at `rel` (in the language's data folder) names in its header — its first HEAD
    bytes, decoded by the one rule (`path_utils.decode_text`) — or None (no such header; gone or unreadable)."""
    from app import analyzer
    from app.path_utils import decode_text, get_data_path
    try:
        with open(os.path.join(get_data_path(language), *rel.split("/")), "rb") as f:
            raw = f.read(HEAD)
    except (OSError, ValueError):
        return None
    return analyzer.caption_kind(decode_text(raw, language, head=len(raw) == HEAD))


def subtitle_source(web):
    """Anki Miner's `youtube_subtitle_source` for a video (`of`'s) -> TRANSCRIBE when the library's transcript of it
    came from YouTube's own speech recognition (`HEARD`); else CAPTIONS (a person's captions, a machine translation —
    its audio in another language —, or a transcript that names none)."""
    return TRANSCRIBE if (web or {}).get("captions") in HEARD else CAPTIONS


def can_hear(miner, language, profile, ready, export=None):
    """Michi-YT3: the one hearing gate — Connect's fetch (`Steps._subtitle_source`) and the YouTube downloader's
    arrival (`hearing.wanted`) both ask it, so the two never disagree. Can Anki Miner at `miner` hear `language` under
    `profile` now? `ready()`: its speech-model check (True / False / None; Connect's run-kept one, the downloader's
    `no_subs.speech_ready`) — one it has, never a download; `export()`: the profile's settings export (or None), read
    only for a `LARGE_ONLY` language. -> TRANSCRIBE (it hears it), CAPTIONS (no speech model, or it couldn't be asked:
    never a wait) or NOT_LARGE (a `LARGE_ONLY` language, its model not a large one: `anki_miner.listens_large`)."""
    from app.connect import anki_miner
    try:
        heard = ready()
    except anki_miner.AnkiMinerError as e:
        log.info("Anki Miner's speech model couldn't be asked about (%s): YouTube's captions", e.message)
        heard = False
    if not heard:
        return CAPTIONS
    if language in LARGE_ONLY and not anki_miner.listens_large(miner, language, profile,
                                                                export() if callable(export) else export):
        return NOT_LARGE
    return TRANSCRIBE


def folder():
    """<local data>/connect/online — every video Connect fetched, while its job runs."""
    from app.cli.verbs import _connect_folder           # Connect's one folder (the data roots' count: one place)
    return os.path.join(_connect_folder(), FOLDER)


def run_id(job_id):
    return f"v{int(job_id)}"


def place(job_id):
    """The job's own folder inside `folder()`: Anki Miner's run folder for its fetch (`<run_id>/fetch-<n>/`)."""
    return os.path.join(folder(), run_id(job_id))


def _remove(path, tries=10, pause=0.2):
    """`path` (a folder, or a file: a killed fetch's own file) gone -> True; tried again a few times while a just-ended
    program still holds a file (Windows: yt-dlp's or ffmpeg's handle lets go a moment after it is ended) -> False when
    it stays (the next sweep takes it)."""
    for n in range(tries):
        if not os.path.lexists(path):
            return True
        if os.path.isdir(path) and not os.path.islink(path):
            shutil.rmtree(path, ignore_errors=True)
        else:
            try:
                os.remove(path)
            except OSError:
                pass
        if not os.path.lexists(path):
            return True
        if n + 1 < tries:
            time.sleep(pause)
    log.warning("Connect couldn't remove a downloaded video's folder yet (%s): its next start does", path)
    return False


def drop(job_id):
    """The job's fetched video and captions gone -> True (none there counts). Never raises."""
    try:
        return _remove(place(job_id))
    except Exception:
        log.exception("Connect couldn't remove job %s's downloaded video", job_id)
        return False


def sweep():
    """Every fetched video left (a Connect killed mid-job, a folder a held file kept) gone -> how many were there.
    Connect's own, at its start and its end: one Connect runs at a time (its lock), so none is in use then. Never
    raises."""
    try:
        here = folder()
        names = os.listdir(here) if os.path.isdir(here) else []
        for name in names:
            _remove(os.path.join(here, name), tries=3)
        if names:
            log.info("Connect removed %d downloaded video folder(s) left from before", len(names))
        return len(names)
    except Exception:
        log.exception("Connect couldn't look for downloaded videos left from before")
        return 0


def room(path=None, need=FLOOR):
    """Is there room for a video on the drive of `path` (default `folder()`'s nearest folder that is there)?"""
    path = path or folder()
    while path and not os.path.isdir(path):
        parent = os.path.dirname(path)
        if parent == path:
            break
        path = parent
    try:
        return shutil.disk_usage(path).free >= need
    except OSError:
        return True                         # can't tell: the fetch itself says when the disk is full


def ytdlp_folder():
    """The folder of the YouTube downloader's own yt-dlp, when it is there (the module installed and its binary
    downloaded) -> its path, or None. The module's absence is no error (CLAUDE.md §2's modularity rule)."""
    try:
        from modules.youtube_downloader import ytdlp_manager
    except Exception:
        return None
    try:
        path = ytdlp_manager.get_ytdlp_path()
        return os.path.dirname(path) if os.path.isfile(path) else None
    except Exception:
        return None


def child_env(base=None):
    """Anki Miner's environment for a fetch: the downloader's yt-dlp folder first on PATH (Anki Miner's own yt-dlp,
    when it has one, still comes first: its resolver reads its own copy before PATH) -> a dict, or None when there is
    no yt-dlp of Surasura's to add (the call keeps Connect's own environment)."""
    found = ytdlp_folder()
    if not found:
        return None
    env = dict(os.environ if base is None else base)
    env["PATH"] = found + os.pathsep + env.get("PATH", "")
    return env


def plain(message, transient=False):
    """Anki Miner's words for a failed fetch -> (plain words, standing)."""
    text = str(message or "")
    for pattern, say, standing in _SAYS:
        if pattern.search(text):
            return say, standing
    if transient:
        return OFFLINE, True
    short = text.strip().splitlines()[-1].strip() if text.strip() else "no reason given"
    return FAILED.format(why=short[:200]), False


def fetch(exe, profile, language, job_id, url, on_progress=None, should_end=None, env=None, source=CAPTIONS):
    """Anki Miner's `fetch` of one YouTube video for job `job_id` -> (video, subtitle): both inside `place(job_id)`.
    Raises Trouble (plain words), `stopping.Stopped` (the job's *Stop* — the program ended within a second —, or
    `should_end()` true, asked every UPDATE_EVERY polls: an update staged, ended within a few seconds, its folder left for the caller's `drop`), and AnkiMinerError for a call
    with no verdict (absent, crashed, timeout). `on_progress(percent)`: the download's own percent, as it goes;
    `on_progress(percent, TRANSCRIBE)` while Anki Miner makes the subtitle from the audio after it. `source`: Anki
    Miner's `youtube_subtitle_source` — CAPTIONS (YouTube's, a person's first), or TRANSCRIBE (its speech model on the
    video's audio: `subtitle_source`; refused with NO_SPEECH when it has none, before anything downloads)."""
    from app.connect import anki_miner
    until = youtube_hold.held()
    if until:                               # (Yt-B) YouTube's bot check holds every YouTube call: nothing asked
        raise Trouble(youtube_hold.words(until), standing=True)
    video = _video_of(url)
    waits = youtube_hold.backed_off(video) if video else None
    if waits:                               # (HOLD-WHY) turned away a moment ago: it alone waits
        raise Trouble(youtube_hold.video_words(waits))
    if not room():
        raise Trouble(NO_ROOM, standing=True)
    rid = run_id(job_id)
    here = folder()
    os.makedirs(here, exist_ok=True)
    data = {"schema": 1, "run_dir": here, "language": language,
            "episodes": [{"run_id": rid, "youtube_url": url, "youtube_subtitle_source": source,
                          "youtube_align_captions": False}]}
    if profile:
        data["profile"] = profile
    path = os.path.join(here, f"fetch-{rid}.json")
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False)
    polls = [0]

    def poll():
        polls[0] += 1
        if should_end is not None and polls[0] % UPDATE_EVERY == 0 and should_end():
            return stopping.END
        if on_progress is not None:
            progress = anki_miner.read_progress(here, rid)
            if progress and progress.get("stage") in (2, 3) and progress.get("total"):
                percent = max(0, min(99, int(100 * progress["done"] / progress["total"])))
                if progress["stage"] == 2:
                    on_progress(percent)
                elif source == TRANSCRIBE:  # (Michi-YT2) its subtitle made from the audio, after the download
                    on_progress(percent, TRANSCRIBE)
        return None

    def given_up():
        return stopping.pressed() or (should_end is not None and should_end())
    try:
        with youtube_hold.turn(given_up, "Connect's video"):   # (Yt-B) one YouTube call at a time, a little apart
            until = youtube_hold.held()
            if until:                       # (begun by another program while this one waited its turn)
                raise Trouble(youtube_hold.words(until), standing=True)
            verdict = anki_miner.api(exe, ["fetch", path], on_poll=poll, look_up=True,
                                     timeout=TRANSCRIBE_TIMEOUT if source == TRANSCRIBE else FETCH_TIMEOUT,
                                     env=env if env is not None else child_env())
            said = _failure(verdict, rid)
            try:
                if youtube_hold.refused(said):
                    youtube_hold.hold(said=said)    # (HOLD-WHY) Anki Miner's own line kept with the hold
                elif video and youtube_hold.busy(said):
                    youtube_hold.back_off(video, said=said)     # (HOLD-WHY) this video alone waits
            except OSError as e:            # the record unwritable: this run still stops fetching (`HELD`)
                log.warning("YouTube: the hold couldn't be noted: %r", e)
    except youtube_hold.Stopped:
        raise stopping.Stopped() from None
    finally:
        try:
            os.remove(path)
        except OSError:
            pass
    try:
        return _verdict(verdict, rid, language)
    except Trouble as t:
        until = youtube_hold.held()
        if t.say in (BOT, LIMITED) and until:   # the bot check said as the hold it began, with when it ends
            raise Trouble(youtube_hold.words(until), standing=True) from None
        waits = youtube_hold.backed_off(video) if t.say == TURNED_AWAY and video else None
        if waits:                           # (HOLD-WHY s3) the video's own wait, with when it is asked again
            raise Trouble(youtube_hold.video_words(waits)) from None
        raise


def _video_of(url):
    """The YouTube video a link names (`watch?v=…`, `youtu.be/…`, `/shorts/…`), or None."""
    found = re.search(r"(?:[?&]v=|youtu\.be/|/shorts/|/embed/)([A-Za-z0-9_-]{11})(?![A-Za-z0-9_-])", str(url or ""))
    return found.group(1) if found else None


def _failure(verdict, rid):
    """What a fetch's failure says (the whole call's, or the run's) -> its text; "" for a run that made its files."""
    run = next((r for r in verdict.get("runs") or () if isinstance(r, dict) and r.get("run_id") == rid), None)
    if run is None:
        return f"{verdict.get('error') or ''} {verdict.get('message') or ''}"
    return "" if run.get("ok") else f"{run.get('error') or ''} {run.get('message') or ''}"


def _verdict(verdict, rid, language):
    """Anki Miner's answer to a fetch -> (video, subtitle), or raises its Trouble / `stopping.Stopped`."""
    run = next((r for r in verdict.get("runs") or () if isinstance(r, dict) and r.get("run_id") == rid), None)
    if run is None:                         # the whole call refused: no yt-dlp or ffmpeg, a link it doesn't take
        code, message = verdict.get("error"), verdict.get("message") or ""
        if code == "SETUP_ERROR" and re.search(r"yt.?dlp", message, re.I):
            raise Trouble(NO_YTDLP, standing=True)
        raise Trouble(plain(message or code)[0], standing=True)    # the whole call: the language's (review S3)
    if not run.get("ok"):
        code, message = run.get("error"), run.get("message") or ""
        if code == "CANCELLED":
            raise stopping.Stopped()
        if code == "SETUP_ERROR" and re.search(r"yt.?dlp", message, re.I):
            raise Trouble(NO_YTDLP, standing=True)
        if code == "SETUP_ERROR":
            raise Trouble(plain(message or code)[0], standing=True)
        return _refused(code, message, bool(run.get("failure_is_transient")))
    return _made(rid, run, language)


def _refused(code, message, transient):
    """A fetch run's refusal or failure -> raises its Trouble. Anki Miner's own words are logged as they came (the
    learner reads only the plain ones)."""
    log.info("Anki Miner's fetch failed (%s%s): %s", code, ", transient" if transient else "", str(message)[-2000:])
    if code == "YOUTUBE_REFUSED" and re.search(r"captions", message, re.I) and not re.search(r"age", message, re.I):
        raise Trouble(NO_CAPTIONS)
    if code == "YOUTUBE_REFUSED" and re.search(r"max duration|exceeds", message, re.I):
        raise Trouble(FAILED.format(why=message.strip().rstrip(".")))
    raise Trouble(*plain(message or code, transient))


def _made(rid, run, language="ja"):
    """The files a run's `fetch-<n>.json` names -> (video, subtitle), each a file inside the job's folder (a caption
    file in WebVTT copied to SubRip beside it, the cue reader's)."""
    own = os.path.join(folder(), rid)
    name = os.path.basename(str(run.get("file") or ""))
    try:
        with open(os.path.join(own, name), encoding="utf-8-sig") as f:
            record = json.load(f)
    except (OSError, ValueError):
        raise Trouble(FAILED.format(why="Anki Miner's answer couldn't be read")) from None
    video, subtitle = (record.get(k) if isinstance(record, dict) else None for k in ("video_file", "subtitle_file"))
    for path in (video, subtitle):
        if not isinstance(path, str) or not _inside(path, own) or not os.path.isfile(path):
            raise Trouble(FAILED.format(why="its files aren't where Anki Miner said"))
    if subtitle.lower().endswith(".vtt"):
        subtitle = as_srt(subtitle, language)
    return video, subtitle


ENDS_EVERY = 10                         # (BILIBILI s2) yt-dlp's polls (0.2 s each) between two looks for an update


def fetch_bilibili(language, job_id, url, login, ffmpeg, on_progress=None, should_end=None):
    """(BILIBILI s2, Plan B) One bilibili.com video and its subtitle for job `job_id`, by the YouTube downloader's own
    yt-dlp signed in with `login` (`bilibili_cookies`), joined by the ffmpeg in folder `ffmpeg` (Anki Miner's bundled
    one) -> (video, subtitle): both inside `place(job_id)`. Raises Trouble (plain words; the language's `standing`, else
    the video's own), `stopping.Stopped` (the job's *Stop*, or `should_end()` true — asked every ENDS_EVERY polls —:
    the child ended within a poll, its folder left for the caller's `drop`)."""
    until = youtube_hold.held(site=youtube_hold.BILIBILI)
    if until:                               # bilibili.com's own hold (its 412): nothing asked
        raise Trouble(youtube_hold.words(until, site=youtube_hold.BILIBILI), standing=True)
    if not room():
        raise Trouble(NO_ROOM, standing=True)
    try:
        from modules.youtube_downloader import downloader, ytdlp_manager
    except Exception:
        raise Trouble(NO_YTDLP, standing=True) from None
    if ytdlp_folder() is None:
        raise Trouble(NO_YTDLP, standing=True)
    polls = [0]

    def given_up():
        if stopping.pressed():
            return True
        polls[0] += 1
        return should_end is not None and polls[0] % ENDS_EVERY == 0 and bool(should_end())
    try:
        video, subtitle = downloader.fetch_video(url, place(job_id), language, login, ffmpeg,
                                                 on_progress=on_progress, should_stop=given_up)
    except ytdlp_manager.Stopped:
        raise stopping.Stopped() from None
    except downloader.Unfetched as u:
        raise Trouble(*_unfetched(downloader, u)) from None
    if subtitle.lower().endswith(".vtt"):
        subtitle = as_srt(subtitle, language)
    return video, subtitle


def _unfetched(downloader, u):
    """The downloader's `Unfetched` -> (plain words, standing)."""
    standing = {downloader.HELD: True, downloader.LOGIN: True, downloader.NOT_SIGNED_IN: True,
                downloader.OFFLINE: True}.get(u.kind, False)
    say = {downloader.LOGIN: f"bilibili.com: {u.say}", downloader.NOT_SIGNED_IN: BILIBILI_NOT_SIGNED_IN,
           downloader.NO_SUBTITLE: BILIBILI_NO_SUBTITLE, downloader.OFFLINE: BILIBILI_OFFLINE,
           downloader.GONE: BILIBILI_GONE, downloader.TOO_LONG: FAILED.format(why=TOO_LONG)}.get(u.kind)
    if u.kind == downloader.HELD:
        say = u.say
    return say or FAILED.format(why=(u.say or "no reason given").strip()[:200]), standing


def _inside(path, here):
    p, f = os.path.normcase(os.path.realpath(path)), os.path.normcase(os.path.realpath(here))
    return p.startswith(f + os.sep)


_VTT_TIME = re.compile(r"^\s*((?:\d+:)?\d{1,2}:\d{2}[.,]\d{1,3})\s*-->\s*((?:\d+:)?\d{1,2}:\d{2}[.,]\d{1,3})")
_TAG = re.compile(r"<[^>]*>")


def _srt_time(stamp):
    parts = stamp.replace(",", ".").split(":")
    if len(parts) == 2:
        parts.insert(0, "0")
    h, m, s = parts
    sec, _dot, frac = s.partition(".")
    return f"{int(h):02d}:{int(m):02d}:{int(sec):02d},{(frac + '000')[:3]}"


def as_srt(vtt, language="ja"):
    """A WebVTT caption file written beside itself as SubRip (`<stem>.srt`): each cue's times and its lines, tags and
    cue settings off, numbered from 1; NOTE / STYLE blocks and the header left out -> the .srt's path."""
    from app.path_utils import read_text
    blocks, cue = [], None
    for line in read_text(vtt, language).splitlines():
        m = _VTT_TIME.match(line)
        if m:
            cue = [_srt_time(m.group(1)), _srt_time(m.group(2)), []]
            blocks.append(cue)
        elif not line.strip():
            cue = None
        elif cue is not None:
            text = html.unescape(_TAG.sub("", line)).strip()
            if text:
                cue[2].append(text)
    out = os.path.splitext(vtt)[0] + ".srt"
    with open(out, "w", encoding="utf-8", newline="\n") as f:
        n = 0
        for start, end, lines in blocks:
            if lines:
                n += 1
                f.write(f"{n}\n{start} --> {end}\n" + "\n".join(lines) + "\n\n")
    return out
