# SPDX-License-Identifier: GPL-3.0-or-later
"""鵜 Ukai's YouTube links, the window's half (UKAI-S3; #474's `windows._youtube_links`, by mattias): the links
`youtube.route` handed to the window's thread, run by the YouTube downloader. A `qt_` file: the only part of the
module that reaches the window."""
import os


def run(shell, urls, release, auto=False, captions=None):
    """(The window's thread.) The links run as the downloader's window runs pasted ones (`fetch_links`), the
    transcripts into New arrivals as its own do (`youtube_arrivals`, which says how many arrived). Its progress in the
    bar as it goes (`BarLines`), and said when it ends with none new; `release()` once it ends (or fails to start).
    `auto` (UKAI-YT-AUTO): Ukai's automatic add of the video a tab opened — its record says so (`AUTO_ADDED`), each new
    item is kept as it landed (`LANDED`, the short-watch rule's), its first line is its own and a video in already
    says nothing. `captions` (UKAI-CAPTIONS, v11): the video's own page captions, checked (`captions.of`) — written as
    the downloader's transcript and landed as its run lands one, no yt-dlp run (`_from_page`); any failure there runs
    the link as before."""
    from app.qt import applog, windows
    from modules.ukai.youtube import AUTO_ADDED, LANDED, NO_LIBRARY, NONE_NEW, STARTED, STARTED_AUTO, BarLines

    def say(line):
        windows.say_in_bar(shell, line)
    try:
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

        def ended(created, problems):
            release()
            if not created and _kept_through_hold(urls, auto, writer.language, problems, say):
                return                              # (FRICTION-UKAI: kept, run by itself once the hold ends)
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

        def fetch():
            try:
                from modules.youtube_downloader import fetch_links
                if not auto:
                    say(STARTED.format(n=len(urls)))
                if not auto and len(urls) == 1 and _landed_kept(shell, writer, urls[0], ended):
                    return                          # (D3: the transcript the score fetched today, no second call)
                fetch_links(shell, list(urls), writer.language, BarLines(say), ended)
            except Exception as e:                  # the downloader gone or broken: logged, the app goes on
                release()
                applog.log("ukai", f"YouTube links: {e!r}")
        if captions is not None and _from_page(shell, writer, captions, release, ended, fetch):
            return                                  # (UKAI-CAPTIONS: the page's captions, no YouTube call)
        fetch()
    except Exception as e:                          # the downloader gone or broken: logged, the app goes on
        release()
        applog.log("ukai", f"YouTube links: {e!r}")


def _kept_through_hold(urls, auto, language, problems, say):
    """A run that met YouTube's bot-check hold (its line, `youtube_hold.is_words`; never a short wait, asked again by
    the downloader itself) and brought nothing in: its links kept for the hold's end (`held.py`), the bar's one short
    line instead of the hold's sentence. -> True when kept."""
    try:
        from app import youtube_hold
        from modules.ukai import held
        from modules.ukai.youtube import HELD_BAR
        if not any(youtube_hold.is_words(p) and not youtube_hold.soon(p) for p in problems or ()):
            return False
        until = youtube_hold.held()
        kept = held.default()
        if until is None or not kept.keep(urls, auto, language):
            return False
        kept.arm()
        say(HELD_BAR.format(when=youtube_hold._at(until)))
        return True
    except Exception:
        return False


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


def _from_page(shell, writer, caps, release, ended, fetch):
    """UKAI-CAPTIONS: the page's captions written where and as the downloader would write the video's transcript
    (`captions.place` / `transcript` / `write`), then landed as its run lands one (`ended([path], [])`: New arrivals,
    the automatic add's mark). A machine-captioned one whose hearing may run (`caps["hear"]`, the route's quick look)
    asks Anki Miner on a thread of its own (`hearing.Gate.wanted`: slow): wanted → held to be heard, as the
    downloader's run holds one (`Gate.hold`, then `hear_waiting`); else in at once with YouTube's captions. -> False
    when nothing could be made of them (logged): the caller runs the link as before."""
    import threading
    from app.qt import applog
    from modules.ukai import captions as page
    video, kind = caps["video"], "asr" if caps["asr"] else "manual"
    try:
        target = page.place(writer.opener.data_dir, caps)
        info, text, payload = page.transcript(caps, writer.language)
    except Exception as e:
        applog.log("ukai", f"youtube {video}: its page captions not used ({e!r}): downloaded instead")
        return False

    def written():
        try:
            page.write(target, text, payload)
        except Exception as e:                      # (a full disk, a file held open, text no file takes: the download)
            applog.log("ukai", f"youtube {video}: its page captions not written ({e!r}): downloaded instead")
            return False
        applog.log("ukai", f"youtube {video} from captions ({kind}), {len(payload['cues'])} lines")
        return True
    if not caps.get("hear"):
        if not written():
            return False
        ended([target], [])
        return True
    try:
        language, settings = writer.language, dict(shell.services.settings.get())
        after = _on_window(shell, lambda how: (ended([target], []) if how == "in" else fetch() if how == "fetch"
                                               else (release(), _hear(shell, language))))
    except Exception as e:
        applog.log("ukai", f"youtube {video}: hearing not asked ({e!r})")
        if not written():
            return False
        ended([target], [])
        return True

    def work():
        try:
            from modules.youtube_downloader import hearing
            gate = hearing.Gate(settings, language, hearing.PRESS)
            if gate.wanted():
                gate.hold(info, text, payload, target)
                applog.log("ukai", f"youtube {video} from captions (asr): held to be heard")
                return after("hear")
            if gate.said():
                applog.log("ukai", gate.said().strip())
        except Exception as e:                      # (never a reason not to bring the video in)
            applog.log("ukai", f"youtube {video}: hearing not asked ({e!r})")
        after("in" if written() else "fetch")
    threading.Thread(target=work, name="ukai-captions", daemon=True).start()
    return True


def _hear(shell, language):
    try:
        from modules.youtube_downloader import hear_waiting
        hear_waiting(shell, language)
    except Exception as e:
        from app.qt import applog
        applog.log("ukai", f"YouTube hearing: {e!r}")


def _on_window(shell, fn):
    """`fn(value)` on the window's thread, called from any (`bridge.Relay`, its parent the window: gone with it)."""
    from app.qt import bridge
    relay = bridge.Relay(parent=shell)

    def said(value):
        relay.deleteLater()
        fn(value)
    relay.said.connect(said)
    return relay.call


def finished(shell, job):
    """(The window's thread; UKAI-WATCH-FIRST B.) Ukai saw him finish a video (`study.finished_route`'s `job`), written
    through the window's own presses (`win.moves`, the drag controller's tickets): a studied one — ✓ Done
    (`Writer.set_watched`) and *Study its cards first* (`Writer.pin`), the pin's change following the watch's (as a
    Finished choice rides its drop: the toast's one Undo and Ctrl+Z take both back), with 🃏 *Mine it too* on the toast
    when it has no card made or asked; one not studied — 🏁 Finished (`Writer.set_finished`, its cards kept: it has
    none), with Undo. The item stays where it is otherwise. Any failure is logged: the window goes on."""
    from app.qt import applog, drag
    from modules.ukai import study
    try:
        moves = getattr(shell, "moves", None)
        writer = getattr(moves, "writer", None)
        if moves is None or writer is None:
            applog.log("ukai", f"finished {job.get('item')}: no library to write in")
            return
        mine = getattr(getattr(writer, "opener", None), "data_dir", None)
        if job.get("data_dir") is not None and mine != job["data_dir"]:   # (another library opened meanwhile: its
            applog.log("ukai", f"finished {job.get('item')}: another library is open now")   # ids aren't this one's)
            return
        item, title = job["item"], job["title"]
        ids = [item]
        if job["kind"] == "watched":
            words = study.TO_FINISHED_CLOSED if job.get("closed") else study.TO_FINISHED
            moves._give(drag.Ticket(words.format(title=title), (), ids),
                        lambda t: writer.set_finished(ids, keep_cards=True, label=t))
            return
        words = study.FINISHED_CLOSED if job.get("closed") else study.FINISHED_DONE
        if not job.get("watch"):                        # (watched already: the pin alone)
            ticket = drag.Ticket(study.FINISHED_PIN.format(title=title), (), ids)
            _mine_button(ticket, writer, ids, job)
            moves._give(ticket, lambda t: writer.pin(ids, label=t))
            return
        if not job.get("pin"):                          # (pinned already: the watch alone)
            words = study.WATCHED_DONE
        first = drag.Ticket(words.format(title=title), (), ids)
        _mine_button(first, writer, ids, job)
        if moves._give(first, lambda t: writer.set_watched(ids, True, label=t)) is None or not job.get("pin"):
            return                                      # (refused: never the pin alone — the window says why)
        then = drag.Ticket(study.FINISHED_PIN.format(title=title), (), ids)
        then.follows, then.rides = first, True         # (the watch's Undo takes the pin back too)

        def pin(label):
            if first.change is None and first in moves.tickets:    # (the watch not saved yet: the pin waits for it)
                def given():
                    if label.undo_asked:
                        moves._settle_ticket(label)
                        return
                    if writer.pin(ids, label=label, follows=first.change) is None:
                        moves._settle_ticket(label)
                first.then = given
                return True
            return writer.pin(ids, label=label, follows=first.change)
        moves._give(then, pin, toast=False)
    except Exception as e:                              # (never out of the window's slot)
        applog.log("ukai", f"finished {job.get('item')}: {e!r}")


def _mine_button(ticket, writer, ids, job):
    """🃏 *Mine it too* on the finish's toast, only when it has no card made or asked (`Writer.ask_mining`, the
    finishing toast's own): else a pinned title with nothing to show."""
    from modules.ukai import study
    if job.get("mine"):
        ticket.buttons = ((study.MINE_TOO, study.MINE_TOO_TIP, lambda: writer.ask_mining(ids)),)
