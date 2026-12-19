# SPDX-License-Identifier: GPL-3.0-or-later
"""鵜 Ukai's YouTube links, the window's half (UKAI-S3; #474's `windows._youtube_links`, by mattias): the links
`youtube.route` handed to the window's thread, run by the YouTube downloader. A `qt_` file: the only part of the
module that reaches the window."""
import os


def run(shell, urls, release, auto=False):
    """(The window's thread.) The links run as the downloader's window runs pasted ones (`fetch_links`), the
    transcripts into New arrivals as its own do (`youtube_arrivals`, which says how many arrived). Its progress in the
    bar as it goes (`BarLines`), and said when it ends with none new; `release()` once it ends (or fails to start).
    `auto` (UKAI-YT-AUTO): Ukai's automatic add of the video a tab opened — its record says so (`AUTO_ADDED`), each new
    item is kept as it landed (`LANDED`, the short-watch rule's), its first line is its own and a video in already
    says nothing."""
    from app.qt import applog, windows
    from modules.ukai.youtube import AUTO_ADDED, LANDED, NO_LIBRARY, NONE_NEW, STARTED, STARTED_AUTO, BarLines

    def say(line):
        windows.say_in_bar(shell, line)
    try:
        from modules.youtube_downloader import fetch_links
        writer = shell.services.writer
        if writer is None:                          # (the library closed since the route's look)
            release()
            say(NO_LIBRARY)
            return
        if auto:
            arrived = windows.youtube_arrivals(shell, mark=AUTO_ADDED, landed=LANDED.told(writer.language))
            say(STARTED_AUTO)
        else:
            arrived = windows.youtube_arrivals(shell)
            say(STARTED.format(n=len(urls)))

        def ended(created, problems):
            release()
            if problems:
                say(problems[0])
            if created:
                try:
                    arrived(created)
                except RuntimeError as e:           # (the library switched meanwhile: they wait in Processed)
                    say(str(e))
                except Exception as e:              # (never out of the window's slot: logged, they wait there)
                    applog.log("ukai", f"YouTube links' transcripts: {e!r}")
            elif not problems and not auto:         # (a video he opened again: in already, nothing to say)
                say(NONE_NEW)
        if not auto and len(urls) == 1 and _landed_kept(shell, writer, urls[0], ended):
            return                                  # (D3: the transcript the score fetched today, no second call)
        fetch_links(shell, list(urls), writer.language, BarLines(say), ended)
    except Exception as e:                          # the downloader gone or broken: logged, the app goes on
        release()
        applog.log("ukai", f"YouTube links: {e!r}")


def _landed_kept(shell, writer, url, ended):
    """UKAI-SCORE D3 (Sonic: yes): his Send of a video the score fetched today lands that transcript (`score.land_kept`)
    instead of fetching it again: score + Send = one YouTube call. -> True when it did (`ended` told as a run's)."""
    try:
        from modules.ukai import score
        from modules.ukai.youtube import watch_id
        video = watch_id(url)
        if video is None or getattr(writer.opener, "data_dir", None) is None:
            return False
        path = score.land_kept(video, os.path.join(writer.opener.data_dir, "Processed"),
                               shell.services.settings.get())
    except Exception:
        return False
    if path is None:
        return False
    ended([path], [])
    return True
