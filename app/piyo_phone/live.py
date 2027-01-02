"""A round played live from the phone (sync.md, `/v0/live`): Piyo as on the PC, each turn one run of the learner's own
Claude Code going on in the same session, with Surasura's practice tools and no others. Surasura reads each Japanese
line aloud, and answers for what a run may forget:

- The round is on disk after its first turn. Each turn starts Surasura's tools afresh, so a round not saved in the turn
  that started it would be unknown in the next (`_keep`).
- Every round is closed once: on `end`, after SILENCE_S without a word, or when a new one starts. Claude gets a last turn
  to save what is left and sum up; the round is then marked as ended here, whatever became of that turn, at the learner's
  last message. A stop (the switch off, Surasura closing) marks it without asking.
- A round the learner never answered is removed: kept, it would count as a round and as a day practised.

`tests/test_piyo_phone_live.py`.
"""
import json
import logging
import os
import re
import secrets
import shutil
import threading
import time
from datetime import datetime

from app import piyo_phone
from app import practice_rounds as pr
from app.piyo_phone import Refused, claude_run, packs, rules, voices
from app.services import window_idle

LANGUAGE = "ja"
TOOLS = ("practice_start", "save_round", "check_text", "reviews", "words", "rounds")
TURN_S = 180                        # a turn and its voices: the phone waits 185
VOICE_S = 40                        # a voice this long without a new line (started cold: about 30): the text goes alone
LINE_S = 10                         # no line is begun this close to the end of that
CLOSE_S = 180                       # the closing turn
SILENCE_S = 15 * 60
LOOK_S = 20
TEXT_CHARS, LINE_CHARS = 4000, 2000
REMEMBERED = 20                     # closed rounds still known: the phone hears that theirs has ended
NO_ANSWER = "Claude Code gave no answer. Try again."
ANSWERING = "Claude Code is still answering."
NOT_JAPANESE = "Live rounds are only for Japanese so far."
STOPPING = "Surasura is closing."
_NAME = re.compile(r"l[0-9a-f]{12}\Z")

log = logging.getLogger(__name__)


class _Kept:
    """One practice round begun in a live one (Claude may start another in the same talk)."""

    def __init__(self, start):
        self.start, self.said = start, 0        # what its first save holds (None: not seen); the learner's messages in it
        self.until = None                       # when the next one began: it was over then


class _Round:
    def __init__(self, folder, model, program, now):
        self.id, self.model = secrets.token_hex(6), model
        self.folder = os.path.join(folder, f"live-{self.id}")       # (what the run's own files are named by)
        self.where = os.path.join(folder, "live")                   # (the same for every round: `Profile.where`)
        self.run, self.session = claude_run.Run(program=program), None
        self.turn = threading.Lock()            # one turn at a time, the closing one too
        self.began = self.last = self.heard = now       # last: anything at all; heard: the learner's last word
        self.kept = {}                          # round id -> _Kept, in the order they began
        self.asked = self.told = None           # the id of the learner's last message; (that id, its answer)
        self.closing = self.hurry = self.closed = False     # asked to close; without asking Claude; done

    @property
    def audio(self):
        return self.folder + ".audio"


class Live:
    """`settings()` the settings now. `program` is the tests' stand-in for Claude Code, `now` their clock."""

    def __init__(self, settings, program=None, now=datetime.now):
        self._settings, self._program, self._now = settings, program, now
        self._lock = threading.RLock()
        self._rounds, self._current, self._watch = {}, None, None
        self._closed = self._tidied = False

    # --- what the phone asks -------------------------------------------------------------------------------------- #
    def start(self, asked):
        """A new round, played from its first turn; the one before it is closed -> the phone's answer. Refused when it
        can't be."""
        settings = self._settings()
        why = piyo_phone.OFF if not piyo_phone.uses_claude(settings) else \
            claude_run.MISSING if not (self._program or claude_run.find()) else \
            NOT_JAPANESE if settings.get("target_language", LANGUAGE) != LANGUAGE else None
        if why:
            raise Refused(503, why)
        asked = asked if isinstance(asked, dict) else {}
        model = asked.get("model") or claude_run.MODEL
        try:
            prompt = rules.live_prompt(asked)
        except ValueError as e:
            raise Refused(400, e) from None
        if model not in claude_run.MODELS:
            raise Refused(400, "That model isn't one Surasura can use.")
        with self._lock:
            if self._closed:
                raise Refused(503, STOPPING)
            if not piyo_phone.uses_claude(self._settings()):        # (turned off since)
                raise Refused(503, piyo_phone.OFF)
            self._tidy()
            new = _Round(self._folder(), model, self._program, self._now())
            os.makedirs(new.where, exist_ok=True)
            old, self._current = self._current, new
            self._rounds[new.id] = new
            for known in [r for r in self._rounds.values() if r.closed][:-REMEMBERED]:
                del self._rounds[known.id]
            if self._watch is None or not self._watch.is_alive():
                self._watch = window_idle.thread(self._look, name="piyo-phone-live", tier=window_idle.T2)
                self._watch.start()
        if old is not None:
            self._close_soon(old)
        return self._play(new, prompt)

    def say(self, session, text, id=None):
        """The learner's message -> the phone's answer, or None for a round Surasura doesn't know. The same `id` again is
        the same message, sent by a phone that never got the answer: it gets that one, and Claude isn't asked twice."""
        round_ = self._rounds.get(session)
        if round_ is None:
            return None
        if not isinstance(text, str) or not text.strip() or len(text) > TEXT_CHARS:
            raise Refused(400, f"A message has 1 to {TEXT_CHARS} characters.")
        return self._play(round_, text.strip(), said=True, id=id if isinstance(id, str) and id else None)

    def end(self, session):
        """The learner is done: answered at once; a turn under way is let finish, then the round is closed."""
        round_ = self._rounds.get(session)
        if round_ is None:
            return None
        if not round_.closing:
            round_.heard = self._now()
            self._close_soon(round_)
        return _answer(round_, ended=True)

    def audio(self, name):
        """The file of a line read aloud, or None."""
        if _NAME.match(name):
            for round_ in list(self._rounds.values()):
                path = os.path.join(round_.audio, f"{name}.mp3")
                if os.path.isfile(path):
                    return path
        return None

    # --- a turn --------------------------------------------------------------------------------------------------- #
    def _play(self, round_, text, said=False, id=None):
        again = id is not None and id == round_.asked
        if not round_.turn.acquire(timeout=TURN_S if again and not round_.closing else 0):
            if again and round_.told and round_.told[0] == id:
                return round_.told[1]
            if round_.closing:
                return _answer(round_, ended=True)
            raise Refused(409, ANSWERING)
        try:
            if again and round_.told and round_.told[0] == id:
                return round_.told[1]
            answer = self._turn(round_, text, said, id, again)
            round_.told = (id, answer)
            return answer
        finally:
            round_.turn.release()

    def _turn(self, round_, text, said, id, again):
        """(Under the round's `turn`.) The turn played -> the phone's answer."""
        if round_.closing:
            return _answer(round_, ended=True)
        until, first = time.monotonic() + TURN_S, not said
        if said:
            round_.asked = id
            round_.last = round_.heard = self._now()
            for kept in list(round_.kept.values())[-1:]:
                kept.said += not again
        answer = self._ask(round_, text, TURN_S)
        round_.last = self._now()
        self._keep(round_, answer.calls)
        if round_.closing or answer.ended:          # (too long: closed with what was saved)
            self._close_soon(round_, hurry=answer.ended)
            return _answer(round_, ended=True)
        if answer.failed or not answer.whole.strip():
            if first or answer.limit:
                self._close_soon(round_, hurry=True)
            if answer.limit and not first:          # (said in the round, which can't go on)
                return _answer(round_, [{"text": answer.text, "audio": None}], ended=True)
            raise Refused(503 if answer.limit or answer.text == claude_run.MISSING else 502,
                          answer.text if answer.failed and answer.text else NO_ANSWER)
        return _answer(round_, self._lines(round_, answer.whole, text if said else None, until))

    def _ask(self, round_, text, seconds):
        try:
            answer = round_.run.turn(text, round_.folder, round_.session, seconds,
                                     claude_run.Profile(TOOLS, model=round_.model, where=round_.where))
        except (OSError, ValueError) as e:              # (Claude Code gone since, a file that can't be written)
            log.warning("a live turn didn't start: %s", e)
            missing = isinstance(e, FileNotFoundError) and str(e) == claude_run.MISSING
            return claude_run.Answer(round_.session, claude_run.MISSING if missing else "", False, False, True)
        round_.session = answer.session or round_.session
        return answer

    def _lines(self, round_, reply, learner, until):
        """The reply's lines for the phone, each Japanese one with its voice; the learner's own words said back to
        them have none."""
        lines = [line.strip()[:LINE_CHARS] for line in reply.splitlines() if line.strip()]
        own = spoken(learner) if learner else None
        aloud = [s for s in dict.fromkeys(map(spoken, lines)) if s and s != own]
        found = self._read(round_, aloud, until)
        return [{"text": line, "audio": found.get(spoken(line))} for line in lines]

    def _read(self, round_, texts, until):
        """{text: the name of its mp3} of those read before `until` (monotonic). On a thread of its own: a voice being
        started, or one slow line, holds the answer VOICE_S at most; the voice then reads no more of it."""
        found, over, late, moved = {}, threading.Event(), threading.Event(), [time.monotonic()]

        def work():
            try:
                os.makedirs(round_.audio, exist_ok=True)
                with voices.Voice(self._settings()) as voice:
                    for text in texts:
                        wait = voice.rest()
                        if round_.closing or late.is_set() or time.monotonic() + wait + LINE_S > until:
                            break
                        moved[0] = time.monotonic() + wait
                        time.sleep(wait)
                        if voices.usable(text):         # (why it can't be read)
                            continue
                        name = "l" + secrets.token_hex(6)
                        voices.to_mp3(voice.speak(text), os.path.join(round_.audio, f"{name}.mp3"))
                        found[text], moved[0] = name, time.monotonic()
            except Exception as e:                      # taken by another run, or none here: the lines are still shown
                log.info("a live line wasn't read aloud: %s", e)
            finally:
                over.set()
        if texts and until - time.monotonic() > LINE_S:
            window_idle.thread(work, name="piyo-phone-voice", tier=window_idle.T2).start()
            while not over.wait(0.1) and not round_.closing and time.monotonic() < min(until, moved[0] + VOICE_S):
                pass
            late.set()
        return dict(found)

    # --- the practice rounds in it -------------------------------------------------------------------------------- #
    def _keep(self, round_, calls):
        """The practice rounds a turn began or saved, remembered; one begun and not saved is saved here."""
        for name, given, told in calls:
            if name == "practice_start" and pr._ID.match(str(told.get("round_id") or "")):
                words = [w for w in told.get("round_words") or [] if isinstance(w, dict)]
                start = {"round": told.get("round") if isinstance(told.get("round"), dict) else {}, "words": words}
                if told["round_id"] not in round_.kept:
                    self._over(round_)
                round_.kept.setdefault(told["round_id"], _Kept(start))
            elif name == "save_round" and pr._ID.match(str(given.get("round_id") or "")) and told.get("saved"):
                round_.kept.setdefault(given["round_id"], _Kept(None))
        if not pr.keeps(self._settings()):
            return
        for round_id, kept in round_.kept.items():
            try:
                if kept.start and pr._read(pr._path(LANGUAGE, round_id), LANGUAGE) is None:
                    pr.save(LANGUAGE, round_id, start=kept.start)
            except Exception as e:                      # (tried again after the next turn)
                log.warning("a live round wasn't saved: %s", e)

    def _over(self, round_):
        """The practice round before a new one ends where that began. The message that asked for the new one was no
        answer in it: with nothing else said and nothing kept, it was never played."""
        for round_id, kept in list(round_.kept.items())[-1:]:
            kept.until, data = round_.heard, _data(round_id)
            if kept.said == 1 and (data is None or _untouched(data, round_.began)):
                kept.said = 0

    def _open(self, round_):
        """The rounds Claude has something left to save in: answered in and not ended."""
        found = []
        for round_id, kept in round_.kept.items():
            data = _data(round_id)
            if data and kept.said and not data.get("ended"):
                found.append(round_id)
        return found

    def _mark(self, round_):
        """Each round in it ended, at the learner's last message at the latest; one never answered is removed, or left
        as it was when it is older than this."""
        from app import anki_sync
        from app.cli import contract
        for round_id, kept in round_.kept.items():
            for attempt in range(3):
                try:
                    with contract.take_lock("practice", "ending a live practice round", wait=5.0):
                        data, path = pr._read(pr._path(LANGUAGE, round_id), LANGUAGE), pr._path(LANGUAGE, round_id)
                        if data is None:
                            break
                        started = pr._when(data.get("started"))
                        if not kept.said and started is not None and started < round_.began.replace(microsecond=0):
                            break                       # an older round, looked at and not played: as it was
                        if not kept.said and _untouched(data, round_.began):
                            view = pr.session_path(LANGUAGE, data)
                            os.remove(path)
                            if os.path.exists(view):
                                os.remove(view)
                            break
                        last = kept.until or round_.heard
                        last = max(last, started or last).replace(microsecond=0)
                        if _no_later(data, last):
                            anki_sync._atomic_write_json(path, data)
                            pr._write_session_file(LANGUAGE, data)
                    break
                except Exception as e:                  # held open by another program, or the lock busy
                    log.warning("a live round wasn't ended (%s): %s", round_id, e)
                    time.sleep(0.5)

    # --- closing -------------------------------------------------------------------------------------------------- #
    def _close_soon(self, round_, hurry=False):
        """Closed on a thread of its own, once the turn under way is over: nobody waits for a round being summed up."""
        with self._lock:
            round_.hurry = round_.hurry or hurry
            if round_.closing:
                return
            round_.closing = True
            if self._current is round_:
                self._current = None
        window_idle.thread(self._close, args=(round_,), name="piyo-phone-live-end", tier=window_idle.T2).start()

    def _close(self, round_, wait=-1):
        if not round_.turn.acquire(timeout=wait):
            log.warning("a live round is still being answered: closed when it is")
            window_idle.thread(self._close, args=(round_,), name="piyo-phone-live-end", tier=window_idle.T2).start()
            return
        try:
            if round_.closed:
                return
            self._keep(round_, ())                      # (one that couldn't be saved before)
            left = self._open(round_) if round_.session and not round_.hurry else []
            if left:
                self._keep(round_, self._ask(round_, rules.LIVE_CLOSE.format(rounds=", ".join(left)), CLOSE_S).calls)
            self._mark(round_)
            round_.closed = True
            claude_run.clean(round_.folder)
            shutil.rmtree(round_.audio, ignore_errors=True)
        finally:
            round_.turn.release()

    def sweep(self):
        """Closes a round nobody has said anything in for SILENCE_S -> whether any is still open."""
        for round_ in list(self._rounds.values()):
            if not round_.closing and not round_.turn.locked() and \
                    (self._now() - round_.last).total_seconds() >= SILENCE_S:
                self._close_soon(round_)
        return any(not r.closed for r in list(self._rounds.values()))

    def _look(self):
        while True:
            time.sleep(LOOK_S)
            with self._lock:
                if not self.sweep():
                    self._watch = None
                    return

    def stop(self, wait=8.0):
        """Every round ended now, without asking Claude, and what it runs stopped."""
        with self._lock:
            these, self._current = [r for r in self._rounds.values() if not r.closed], None
            for round_ in these:
                round_.hurry = round_.closing = True
                round_.run.stop()
        until = time.monotonic() + wait
        for round_ in these:
            self._close(round_, max(0.0, until - time.monotonic()))

    def close(self):
        with self._lock:
            self._closed = True
        self.stop()

    def _folder(self):
        return os.path.join(packs.folder(LANGUAGE), "making")

    def _tidy(self):
        """What an earlier Surasura left when it ended without warning; once."""
        if not self._tidied:
            self._tidied = True
            for name in os.listdir(self._folder()) if os.path.isdir(self._folder()) else ():
                if name.startswith("live-"):
                    path = os.path.join(self._folder(), name)
                    if os.path.isdir(path):
                        shutil.rmtree(path, ignore_errors=True)
                    else:
                        try:
                            os.remove(path)
                        except OSError:             # held open, or gone since: a leftover never stops a round
                            pass


def _answer(round_, messages=(), ended=False):
    return {"session": round_.id, "messages": list(messages), **({"ended": True} if ended else {})}


def _data(round_id):
    try:
        return pr._read(pr._path(LANGUAGE, round_id), LANGUAGE)
    except (OSError, ValueError):
        return None


def _no_later(data, last):
    """The round ended at `last`, and nothing in it later (Claude sums a round up long after a silence, maybe the next
    day: a day nobody practised) -> whether that changed it."""
    at, before = last.isoformat(timespec="seconds"), json.dumps(data, sort_keys=True)
    for held, key in [(data, "ended"), (data, "saved")] + [
            (x, "at") for k in ("lines", "notes", "results") for x in data.get(k) or [] if isinstance(x, dict)]:
        when = pr._when(held.get(key))
        if when is not None and when > last or key == "ended" and when is None:
            held[key] = at
    return json.dumps(data, sort_keys=True) != before


def _untouched(data, began):
    """Whether a round holds nothing of the learner's and was made in this live round (never one done again)."""
    started = pr._when(data.get("started"))
    return started is not None and started >= began.replace(microsecond=0) and not any(
        data.get(key) for key in ("lines", "notes", "results", "ended", "session", "phone"))


def spoken(line):
    """The Japanese a line says, without a 【speaker】 before it or a word's reading （in kana） after it; None when most of it isn't Japanese."""
    text = re.sub(r"^【[^】]*】", "", line).strip()
    text = re.sub(r"(?<=[\u3040-\u309f\u4e00-\u9fff々])[（(][\u3040-\u30ffー・ ]+[）)]", "", text)
    letters = [ch for ch in text if ch.isalnum()]
    japanese = [ch for ch in letters if "\u3040" <= ch <= "\u30ff" or "\u4e00" <= ch <= "\u9fff" or ch == "々"]
    return text if letters and len(japanese) * 2 >= len(letters) else None
