"""A mark made by hand is kept until it is written (MARKS-HOLD): the window paints a ✓ at its press and writes it on a
worker, and that write may wait — a known-words sync holds the known words' file while Anki answers. Closed meanwhile,
Surasura lost it and said nothing.

    asked(language, marks, instead=None)   a press's marks [(word, mark)], held here from the press on -> its number
                                           (None: nothing to hold). In memory only: the window's thread asks.
                                           `instead`: the number of an ask this one replaces (its marks keep
                                           their place; no marks: it is let go)
    answered(number, landed)               its write landed — or was refused: the window took the ✓ back and said why
    keep()                                 every ask not answered yet, written to `window_marks_<lang>.json` in the local
                                           data folder: when a write has to wait (a crash then loses none), at the quit
    window_gone()                          no answer reaches the window from here on: a refused ask stays kept
    close()                                the quit's last `keep`; this process leaves the file alone after it, and
                                           writes no mark kept in it (`over`): the next start may read it
    write_kept()                           what an earlier Surasura kept, written now (`word_marks.apply`) -> done, or
                                           not yet (another program holds the known words: asked again)

**Written once, in the order pressed, never over a later mark.** Each kept mark holds what its word was on disk when it
was kept (`was`; none when that couldn't be read). At the next start a word that already is what was pressed has landed
(the process ended between the write and the file's), and one that is neither that nor what it was has been marked since
by something else: both are let go. So is a word this Surasura marked since it started (`word_marks.changed_here`): it
leaves the file too, for a start after this one. The check and the write are under one hold of the known words' lock.

An *Undo* isn't kept: it paints nothing before its write. Nor are the journey page's marks: the page keeps its own until
they are answered (`word_marks.door_route`). Qt-free; every call but `asked` and `window_gone` may read or write files.
"""
import itertools
import json
import os
import threading

from app.services import window_idle             # (the marks' own modules are imported where files are met: a window makes
#                                                  this before its first paint)
LANGUAGES = ("ja", "zh")
VERSION = 1
RETRY_S = 5.0                       # what is kept is asked again this often while another program holds the known words


def path(language):
    from app import path_utils
    return os.path.join(path_utils.get_local_data_path(), f"window_marks_{language}.json")


def _key(word):
    from app.services import word_marks
    return word_marks._norm(word)


class HandMarks:
    def __init__(self, follow=None, log=print):
        self.follow = follow or (lambda language: None)     # (language) after kept marks were written: as after a mark
        self.log = log
        self._ids = itertools.count(1)              # an ask's number, and each mark's place in the order pressed
        self._lock = threading.Lock()               # the memory's
        self._file_lock = threading.Lock()          # one read or write of the files at a time; never taken inside _lock
        self._asks = {}                             # number -> (language, [(place, word, mark)])
        self._landed = {}                           # (language, the word as its file keys it) -> its last place written
        self._kept = {}                             # language -> an earlier Surasura's entries, once read
        self._on_disk = set()                       # the languages whose file holds asks of ours
        self._gone = self._closed = False
        self.over = threading.Event()               # set by `close`: what isn't written is the next start's
        self._worker = None

    # --- the window's side ------------------------------------------------------------------------------------- #
    def asked(self, language, marks, instead=None):
        marks = [tuple(m) for m in marks]
        with self._lock:
            _language, before = self._asks.pop(instead, (language, ()))
            places = {(word, mark): place for place, word, mark in before}
            number = None
            if marks:
                number = next(self._ids)
                self._asks[number] = (language, [(places.get(m) or next(self._ids),) + m for m in marks])
            on_disk = language in self._on_disk
        if on_disk:                                 # a write waits, its marks on disk: this press beside them
            self._work(self.keep)
        return number

    def window_gone(self):
        self._gone = True

    # --- the workers' side --------------------------------------------------------------------------------------- #
    def answered(self, number, landed=True):
        with self._lock:
            if number not in self._asks or (self._gone and not landed):
                return
            language, marks = self._asks.pop(number)
            for place, word, _mark in marks if landed else ():
                key = (language, _key(word))                    # (an older press of it still waiting is no news now)
                self._landed[key] = max(place, self._landed.get(key, 0))
            on_disk = language in self._on_disk or self._kept.get(language)     # (an earlier mark of it goes too)
        if on_disk:
            self._write(language)

    def keep(self):
        with self._lock:
            languages = ({language for language, _marks in self._asks.values()} | self._on_disk
                         | {language for language in LANGUAGES if self._kept.get(language)})
        for language in sorted(languages):
            self._write(language)

    def close(self):
        self.over.set()
        self.keep()
        with self._file_lock:
            self._closed = True

    def start(self):
        """(Any thread; returns at once.) What an earlier Surasura kept, written on a worker, asked again while another
        program holds the known words."""
        if any(os.path.exists(path(language)) for language in LANGUAGES):
            from app.services.automation import Worker      # (its own: it may wait long, and a `keep` never behind it)
            Worker("kept-marks-start", tier=window_idle.T1).put(self._until_written)

    def _until_written(self):
        while not self.over.is_set() and not self.write_kept():
            self.over.wait(RETRY_S)

    def _work(self, call):
        with self._lock:
            if self._worker is None:
                from app.services.automation import Worker
                self._worker = Worker("kept-marks", tier=window_idle.T1)
            worker = self._worker
        worker.put(call)

    # --- the files ------------------------------------------------------------------------------------------------ #
    def _read(self, language):
        """(Under _file_lock.) An earlier Surasura's entries, read once. OSError: there, and can't be read now."""
        from app.services import word_marks
        if language not in self._kept:
            entries = []
            try:
                with open(path(language), encoding="utf-8") as f:
                    entries = json.load(f)["marks"]
                entries = [e for e in entries if isinstance(e, dict) and isinstance(e.get("word"), str)
                           and (e.get("mark") is None or e.get("mark") in word_marks.MARKS)]
            except FileNotFoundError:
                pass
            except (ValueError, KeyError, TypeError) as e:
                self.log(f"the marks kept for this start can't be read, and are left aside: {e!r}")
                os.replace(path(language), path(language) + ".unreadable")
            self._kept[language] = entries
        return self._kept[language]

    def _write(self, language):
        """`language`'s file as it stands now: what an earlier Surasura kept, then the asks not answered."""
        from app import anki_sync
        from app.services import word_marks
        with self._file_lock:
            if self._closed:
                return
            try:
                here = word_marks.changed_here(language)            # (marked since the start: the later mark stands)
                kept = [e for e in self._read(language) if _key(e["word"]) not in here]
                with self._lock:
                    asks = sorted((m for of, marks in self._asks.values() if of == language for m in marks
                                   if m[0] > self._landed.get((language, _key(m[1])), 0)), key=lambda m: m[0])
                was = {}
                if asks:
                    known = anki_sync.KnownFile(language)               # (one parse)
                    if word_marks.unreadable(language, known) is None:
                        was = word_marks.states(language, [word for _place, word, _mark in asks], known)
                entries = kept + [{"word": word, "mark": mark, **({"was": was[word]} if word in was else {})}
                                  for _place, word, mark in asks]
                if entries:
                    anki_sync._atomic_write_json(path(language), {"version": VERSION, "marks": entries})
                elif os.path.exists(path(language)):
                    os.remove(path(language))
                with self._lock:
                    (self._on_disk.add if asks else self._on_disk.discard)(language)
            except Exception as e:                  # never the quit's, nor the write's that waits, to stop on
                self.log(f"the marks waiting to be written couldn't be kept: {e!r}")

    def write_kept(self):
        """-> True when nothing is left to ask again (marks a file won't take wait for the next start)."""
        done = [self._write_kept(language) for language in LANGUAGES]
        return all(done)

    def _write_kept(self, language):
        from app import anki_sync
        from app.services import word_marks
        with self._file_lock:
            try:
                entries = list(self._read(language))
            except OSError as e:
                self.log(f"the marks kept for this start can't be read yet: {e!r}")
                return False
        if not entries:
            return True
        held, refused = anki_sync.hold_known_words(language, word_marks.VERB, cancel=self.over)
        if refused is not None:
            return False
        try:
            error = word_marks.unreadable(language)
            result = None
            if error is None:
                result = word_marks.apply(language, self._still_wanted(language, entries), undoable=False)
                error = result.error
        finally:
            if held is not None:
                held.release()
        if error is not None:
            self.log(f"{len(entries)} mark(s) from before the last close wait for the next start: {error}")
            return True
        with self._file_lock:
            self._kept[language] = []
        self._write(language)
        self.log(f"{len(result.done)} of {len(entries)} mark(s) from before the last close written ({language})")
        if result.done:
            self.follow(language)
        return True

    @staticmethod
    def _still_wanted(language, entries):
        """(The known words held.) Of `entries`, [(word, its last mark)] still to be written (the module's rule)."""
        from app.services import word_marks
        words = {}                                  # the word as the files key it -> its entries, in the order pressed
        for e in entries:
            words.setdefault(_key(e["word"]), []).append(e)
        now = word_marks.states(language, [of[-1]["word"] for of in words.values()])
        here = word_marks.changed_here(language)
        out = []
        for key, of in words.items():
            word, mark = of[-1]["word"], of[-1].get("mark")
            before = {of[-1].get("was")} | {e.get("mark") for e in of[:-1]}    # (an earlier press may have landed)
            if "learning" in before or (mark == "ignore" and "known" in before):
                before.add(None)                    # (a word known by its hand's mark alone: its entry goes, no mark left
                #                                     — for ⊘, before the Ignore list has it)
            if key not in here and now[word] != mark and (now[word] in before or "was" not in of[-1]):
                out.append((word, mark))
        return out
