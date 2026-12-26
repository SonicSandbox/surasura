# SPDX-License-Identifier: GPL-3.0-or-later
"""YouTube Transcript Downloader — optional, self-contained Surasura module.

Pulls clean .txt transcripts from YouTube into the active language's YouTube folder
(one folder a channel; bilibili.tv's into Processed). Lazy-imported behind a settings toggle;
the app runs normally if absent.

This package owns its own settings (SETTINGS_DEFAULTS) and its launch entry point
(open_downloader), so the core app only needs thin, generic hooks —
mirroring how the Immersion Architect module attaches.
"""

# Default settings contributed to the app when this module is present. The core
# settings_manager merges these in at load time, so a build without the module never
# sees or persists them. All default off — the feature is strictly opt-in.
SETTINGS_DEFAULTS = {
    "enable_youtube_transcripts": True,   # shows the transcript downloader button — ON by default when
                                          # the module is bundled (users can turn it off in Settings)
    # (`enable_youtube_preview` retired with the preview, PREVIEW-RETIRE 3.0.28: no default, so no window writes it
    # back; a settings.json that still holds it is ignored — `analyzer.settings_signature` keeps it out of the run)
    "youtube_risk_acknowledged": False,   # one-time acknowledgment for the downloader
    # (BILIBILI, 3.0.27) bilibili.com, signed in as the learner: a browser's name ("firefox") yt-dlp reads the sign-in
    # from, or a cookies.txt file's place ("" = none chosen) — never a cookie or a password; and its own tick
    "bilibili_cookies": "",
    "bilibili_risk_acknowledged": False,
    # (Michi-YT3, Sonic 2026-12-13: on by default) a YouTube video whose only captions are YouTube's automatic ones is
    # heard by Anki Miner's speech model before it comes in — only with the risk tick and a speech model Anki Miner
    # already has (for Japanese a large one); never downloads a model
    "youtube_hear_auto": True,
    # (LINE-SOUND, Sonic 2026-12-26) the journey's ▶ on a YouTube line: the video's own sound downloaded once and kept
    # (`line_sound.py`; at most 5 GB) — a title in NOW in the background, any other on the press; only with the risk tick
    "youtube_line_sound": True,
}


def open_downloader(host, language=None, on_complete=None):
    """Open (or focus) the YouTube transcript downloader window.

    Minimal host contract: `host` may be the MasterDashboardApp (main page) or any object exposing
    `.root` (e.g. the Content Manager). Pass `language` (a code like 'ja') to run host-agnostically —
    the GUI then reads/writes the risk-ack via settings_manager instead of the app. `on_complete`
    fires with the new transcripts after a successful download, so a host can route them (the
    Content Manager copies them into the active tier).

    On 3.0 `host` may be the main window (Qt): the window is `qt_window`'s, imported only here, following the main
    window's language — `language` is not used there (the Qt window always downloads for the main window's language,
    AD4-16); `on_complete(paths)` is where its created files go (W3.2's arrivals seam)."""
    if _qt_host(host):
        from modules.youtube_downloader import qt_window
        return qt_window.open(host, on_complete=on_complete)
    from tkinter import messagebox
    try:
        from modules.youtube_downloader.gui import YoutubeDownloaderGui
        parent = getattr(host, "root", host)
        win = getattr(host, "youtube_window", None)
        if win is None or not win.winfo_exists():
            # Only bind the GUI to the app when no explicit language is given (the main-page path);
            # a language-driven caller stays decoupled from the app object.
            app = host if language is None else None
            host.youtube_window = YoutubeDownloaderGui(
                parent, app=app, language=language, on_complete=on_complete)
        else:
            win.lift()
    except Exception as e:
        print(f"Error launching YouTube Downloader: {e}")
        messagebox.showerror("Error", f"Could not launch YouTube Downloader:\n{e}")


def risk_words():
    """(3.0, alpha 8) The downloader's risk tick, as setup's page 3 shows it: (label, tip) — the window's own words."""
    from modules.youtube_downloader import qt_strings
    return qt_strings.RISK, qt_strings.RISK_TIP


def links_asking(urls, settings):
    """(BILIBILI s3) What setup's pasted links still ask before they are fetched — each link only its own site's:
    "youtube" (a YouTube or bilibili.tv link: YouTube's tick, setup's own switch) and "bilibili.com" (a bilibili.com
    link while bilibili's tick or a sign-in is missing: both set in the downloader's ⋯ › bilibili.com sign-in). -> a
    set."""
    import re
    from modules.youtube_downloader import downloader
    sites = set()
    for url in urls:
        link = downloader.link_in(url)
        sites.add(downloader.site_of(link if re.match(r'^https?://', link, re.I) else f"https://{link}"))
    asking = {"youtube"} if sites - {"bilibili.com"} else set()
    access = downloader.bilibili_access(settings)
    if "bilibili.com" in sites and not (access["acknowledged"] and access["cookies"]):
        asking.add("bilibili.com")
    return asking


def fetch_first(shell, urls, language, said, ended):
    """(3.0, alpha 8) Setup's *YouTube*: each link's first video brought in, in the background (`qt_window.fetch_first`:
    `said(line)`, then `ended(created, problems)`, on the window's thread). -> the job."""
    from modules.youtube_downloader import qt_window
    return qt_window.fetch_first(shell, urls, language, said, ended)


def fetch_links(shell, urls, language, said, ended):
    """鵜 Ukai's YouTube links, downloaded as if pasted in the window (`qt_window.fetch_links`)."""
    from modules.youtube_downloader import qt_window
    return qt_window.fetch_links(shell, urls, language, said, ended)


def fetch_transcript(url, lang, folder, extract=None, ensure=None):
    """(A worker; 鵜 Ukai's score, UKAI-SCORE §1.2 rung 3.) One YouTube video's caption text fetched into `folder` —
    no video, no audio: yt-dlp made ready, then the downloader's own `extract` (paced and held by YouTube's bot check,
    `app/youtube_hold.py`, like every YouTube run). The retired preview's `fetch_here`, re-homed (PREVIEW-RETIRE).
    -> (the .txt paths, sorted; why there are none or None): why is "no-ytdlp", "held" (YouTube's hold is set: its
    words are `youtube_hold.words`) or "no-captions"."""
    import glob
    import os
    from modules.youtube_downloader import downloader as core
    from modules.youtube_downloader import ytdlp_manager
    extract = extract or core.extract
    ensure = ensure or ytdlp_manager.ensure_available
    quiet = lambda *_a: None                                    # noqa: E731  (the score says nothing in the bar)
    if not ensure(quiet):
        return [], "no-ytdlp"
    processed = os.path.join(folder, "Processed")
    os.makedirs(processed, exist_ok=True)
    extract([url], processed, lang=core.LANG_BY_CODE.get(lang, core.DEFAULT_LANG), channel_first=True, log=quiet)
    txts = sorted(glob.glob(os.path.join(folder, "**", "*.txt"), recursive=True))
    if txts:
        return txts, None
    from app import youtube_hold
    return [], "held" if youtube_hold.held(site=youtube_hold.YOUTUBE) else "no-captions"


from modules.youtube_downloader.qt_strings import STOPPED  # noqa: E402  (3.0, alpha 8: a run's stop line, words only)


def hear_waiting(shell, language):
    """(Michi-YT3) The videos waiting to be heard, heard in the background (`qt_window.hear_waiting`). -> the job."""
    from modules.youtube_downloader import qt_window
    return qt_window.hear_waiting(shell, language)


def hearing_waiting(language):
    """(Michi-YT3, a worker at the window's start) Leftovers swept; are videos waiting to be heard?"""
    from modules.youtube_downloader import qt_window
    return qt_window.hearing_waiting(language)


def playlist_link(url):
    """(3.0, alpha 8) The YouTube playlist a pasted link names, as its page's address, or None (`downloader`'s)."""
    from modules.youtube_downloader import downloader
    return downloader.playlist_link(url)


def rest_waiting(language):
    """(3.0, alpha 8; a worker) Whether a playlist's rest, or transcripts not handed over yet, wait for this language."""
    import os
    from modules.youtube_downloader import downloader_view
    return os.path.exists(downloader_view.rest_path(language))


def bring_in_rest(shell, language, playlists=()):
    """(3.0, alpha 8) The rest of each playlist setup brought one video of, and of any an earlier run left unfinished,
    in the background (`qt_window.bring_in_rest`)."""
    from modules.youtube_downloader import qt_window
    return qt_window.bring_in_rest(shell, language, playlists)


def _qt_host(host):
    """The 3.0 main window (it carries the window's services and its bridge), not a Tk host (which has a `root`)."""
    return not hasattr(host, "root") and hasattr(host, "services") and hasattr(host, "bridge")
