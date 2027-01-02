"""The settings service (W1.3; the window's spec 04 §4.2): what a window reads and changes in settings.json.

`get()` is a frozen copy of the settings as `settings_manager.load_settings()` reads them (the defaults filled in, a
saved value always winning), with the changes not yet written laid over it, so a window reading right after `set` sees
its own change. `set(changes)` writes only the keys it is given, onto the file as it is (`save_keys`' rule, CLAUDE.md §6):
the whole file is never rebuilt, so a key another program or window saved meanwhile is never reverted or dropped — and
a first save (no file yet) writes those keys alone, never every default.

Every change joins one pending dict, and the writer (`settings_manager.SettingsWriter`: off the caller's thread, under
the `settings` lock, atomic, retried while the lock is held, never dropped) gets a build that applies every pending
change to the file as it is when written — so a change 0.1 s after another is never lost, though the writer keeps only
its newest build. A key leaves the pending dict once a write carried it (a key set again meanwhile stays). Nothing here
waits on the caller's thread: `set` and `get` are safe on a window's (≤ 4 ms, measured in the tests); `reload` and
`flush` wait, so a window calls them from a worker.

Keys are top-level names (`theme`) or dotted paths into the `logic` block (`logic.selection.band`); a value replaces
what is at its key. `kind(key, language)` says whether a change is `analysis` (the journey goes stale), `report` (a
re-render) or `neither` (`app/settings_placement.py`).
"""
import copy
import threading
import time
from app import settings_manager
from app import settings_placement
from app.services import window_idle


def _refuse(self, *_args, **_kwargs):
    raise TypeError(f"the window's settings are read-only ({type(self).__name__}): change them with "
                    f"SettingsService.set, or thaw() a copy to work on")


class FrozenDict(dict):
    """A settings dict nobody can change (FROZEN-READS, 3.0.27): still a `dict`, so every reader that asks
    `isinstance(value, dict)` reads it as the file holds it (a mapping proxy failed that test and the reader took its
    fallback: *Keep up to 300* for a per-language cap), and `json.dumps` writes it. Every change raises TypeError;
    what a dict's own methods make from it (`copy()`, `|`, `dict(…)`) is a plain dict."""
    __slots__ = ()
    __setitem__ = __delitem__ = __ior__ = clear = pop = popitem = setdefault = update = _refuse

    def __reduce__(self):                       # pickle and deepcopy build it whole (its setitem refuses)
        return FrozenDict, (dict(self),)


class FrozenList(list):
    """A settings list nobody can change (FROZEN-READS): still a `list` for the readers that ask
    `isinstance(value, list)` (a tuple failed it), hashable as the tuple it replaces was. Every change raises
    TypeError; a slice, `+` or `list(…)` of it is a plain list."""
    __slots__ = ()
    __setitem__ = __delitem__ = __iadd__ = __imul__ = append = extend = insert = pop = remove = clear = sort = \
        reverse = _refuse

    def __hash__(self):
        return hash(tuple(self))

    def __reduce__(self):
        return FrozenList, (list(self),)


def freeze(value):
    """A read-only deep copy: dicts become `FrozenDict`s, lists (and tuples) `FrozenList`s."""
    if isinstance(value, dict):
        return FrozenDict({k: freeze(v) for k, v in value.items()})
    if isinstance(value, (list, tuple)):
        return FrozenList([freeze(v) for v in value])
    return value


def thaw(value):
    """A plain, changeable deep copy of a frozen value (for code that changes what it reads)."""
    if isinstance(value, dict):
        return {k: thaw(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [thaw(v) for v in value]
    return value


def _copy(value):
    """A copy of a settings value: JSON's containers copied all the way down, anything else as it is."""
    if isinstance(value, dict):
        return {k: _copy(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_copy(v) for v in value]
    return value


def put(settings, key, value):
    """Set `key` (top-level, or a dotted `logic.…` path) in a settings dict, making the dicts on the way."""
    parts = key.split(".") if key.startswith("logic.") else [key]
    node = settings
    for part in parts[:-1]:
        if not isinstance(node.get(part), dict):
            node[part] = {}
        node = node[part]
    node[parts[-1]] = _copy(value)


_GONE = object()                # nothing at that key
_READ = object()                # a change made on the learner's own settings, not on stand-ins (`_onto`)


def _at(settings, key):
    """What `settings` holds at `key` (as `put`'s), or `_GONE`."""
    node = settings
    for part in key.split(".") if key.startswith("logic.") else [key]:
        node = node.get(part, _GONE) if isinstance(node, dict) else _GONE
    return node


def _onto(held, seen, value):
    """`value`, picked while `seen` (a default) was shown because the file couldn't be read, laid on what the file
    turns out to hold: only what the pick changed — a circle paused then joins those the file holds paused, a folder
    added joins the learner's own."""
    if isinstance(held, dict) and isinstance(value, dict):
        seen = seen if isinstance(seen, dict) else {}
        out = {k: v for k, v in held.items() if k in value or k not in seen}
        for k, v in value.items():
            if k not in seen or seen[k] != v:
                out[k] = _onto(held.get(k, _GONE), seen.get(k, _GONE), v)
        return out
    if isinstance(held, list) and isinstance(value, list):
        seen = seen if isinstance(seen, list) else []
        return ([v for v in held if v in value or v not in seen]
                + [v for v in value if v not in seen and v not in held])
    return value


def _lay(settings, key, value, seen):
    put(settings, key, value if seen is _READ else _onto(_at(settings, key), seen, value))


def _update_onto(update, seen):
    """`update`, given while `seen` (the defaults) stood in for the file: what it changes in the file (it carries over
    what the file holds for the other language), with a list it replaces laid on the learner's own."""
    def later(settings):
        changed = copy.deepcopy(settings)
        update(changed)
        changed = _onto(settings, seen, changed)
        settings.clear()
        settings.update(changed)
    return later


def file_as_is():
    """settings.json as the file holds it — never the defaults: no file yet is `{}` (a first save writes only the keys
    it is given, never every default and every module's), and a file that can't be read as an object is kept beside
    it (`settings.json.unreadable`) before the save starts it again from `{}`, as the 2.x dashboard's save did. One that
    can't be opened, or whose copy can't be made, raises OSError (`settings_manager.file_as_is`): the writer tries
    again, the change still pending."""
    settings = settings_manager.file_as_is()
    return {} if settings is None else settings


READ_WAIT = 2.0         # s: a settings.json another program holds closed is tried again this long before a read gives up
SAY_AFTER = 3.0         # s: changes that can't be written for this long are said (`on_held`)


def _read(every=0.05):
    """`load_settings()`, a file that can't be opened tried again `every` s for READ_WAIT; still closed:
    `SettingsError`, never the defaults (a window's next change is built on what it reads). Contents that can't be read
    are the defaults."""
    until = time.monotonic() + READ_WAIT
    while True:
        try:
            return settings_manager.load_settings(strict=True)
        except settings_manager.SettingsError as e:
            if not isinstance(e.__cause__, OSError):
                return settings_manager.load_settings()
            if time.monotonic() >= until:
                raise
        time.sleep(every)


class SettingsService:
    """One per process (a window makes one at start). `on_error(e)` runs on the writer's worker when a write meets a
    held lock or a refused file (it is retried); `delay` is the writer's debounce. `writer`: a window's own
    `SettingsWriter` to write through (its `on_saved` still runs, after the service's). `load`: read the file now (a
    window that makes the service on its own thread passes False and calls `reload()` from a worker); a file another
    program holds closed as the window starts is waited for up to READ_WAIT, before the first paint. Closed still, the
    window opens on the defaults and knows it (`unread`, said at once by `held`): the file is read again until it
    opens, and the listeners then hear every key that differs. A change made meanwhile is laid on what the file holds
    (`_onto`), never the defaults' lists over the learner's."""

    def __init__(self, delay=0.25, on_error=None, wait=settings_manager.LOCK_WAIT, load=True, writer=None):
        self._lock = threading.Lock()
        self._landed_cond = threading.Condition(self._lock)
        self._pending = {}              # key -> (value, seq): the changes not yet written
        self._seen = {}                 # ... of those made while `unread`: key -> what stood there then (`_onto`)
        self._updates = []              # (seq, update(settings), the keys it names) not yet written
        self._seq = 0
        self._landed_upto = 0           # every change up to this seq is written and read back
        self._carried = {}              # id(the dict a build returned) -> ({key: seq}, upto, the updates' keys): what
        #                                 that write carries
        self._base = None               # load_settings() as of the last load or landed write
        self._frozen = None             # get()'s answer, rebuilt after a change
        self._subscribers = []
        self._held_subscribers = []
        self._failing_since = None      # when the first write that failed since the last landed one did
        self._held_said = False
        self._started_on = None         # the defaults held because the file couldn't be read yet (`unread`)
        self.started_unread = False     # ... they were, at the start: what was made from them then is asked again
        if writer is None:
            writer = settings_manager.SettingsWriter(delay=delay, on_saved=self._landed, on_error=on_error, wait=wait)
        else:
            theirs = writer.on_saved

            def landed(written):
                self._landed(written)
                if theirs is not None:
                    theirs(written)
            writer.on_saved = landed
        said = getattr(writer, "on_error", None)

        def failed(error):
            self._not_written()
            if said is not None:
                said(error)
        writer.on_error = failed
        self.writer = writer
        if load:
            try:
                self._base = _read()
            except settings_manager.SettingsError as e:
                print(f"Settings: {e}; starting with the defaults, the file left as it is")
                self._start_unread()

    def _start_unread(self):
        """The file is closed still: the defaults held until it is read, on a thread that only reads (a file that can
        be read again but not written is read all the same)."""
        with self._lock:
            if self._base is not None:
                return
            self._base = self._started_on = settings_manager.load_settings(waits=())    # (the window's thread)
            self._failing_since, self._held_said, self.started_unread = time.monotonic(), True, True
        window_idle.thread(self._read_late, name="settings-read", tier=window_idle.T1).start()

    def _read_late(self):
        while self.unread:
            with self._lock:
                upto = self._landed_upto
            try:
                base = _read(every=0.25)
            except settings_manager.SettingsError:
                continue                                          # (closed still: READ_WAIT went by)
            with self._lock:
                started_on = self._started_on
                if started_on is None or self._landed_upto != upto:      # (a write landed meanwhile: it is newer)
                    continue
                self._base, self._started_on, self._frozen = base, None, None
            self._tell(self._differing(started_on, base))

    @staticmethod
    def _differing(started_on, base):
        return {k for k in {*started_on, *base} if started_on.get(k, _GONE) != base.get(k, _GONE)}

    @property
    def unread(self):
        """True while the settings held are the defaults only because settings.json couldn't be read since the start:
        nothing may be decided from them (whether setup is finished, what runs by itself)."""
        return self._started_on is not None

    @property
    def held(self):
        """True while `on_held`'s listeners were last told True (a listener that came later asks)."""
        return self._held_said

    # --- reading ------------------------------------------------------------------------------------------------ #
    def get(self):
        """The settings now (frozen): the file as last read, with every change not yet written laid over it. A copy in
        memory once the file was read (at construction, or by `reload()` on a worker)."""
        with self._lock:
            return self._now()

    def _now(self):
        """(Holding `_lock`.) `get()`'s answer."""
        if self._frozen is None:
            base = copy.deepcopy(self._base) if self._base is not None else settings_manager.load_settings(waits=())
            for key, (value, _seq) in self._pending.items():
                _lay(base, key, value, self._seen.get(key, _READ))
            self._frozen = freeze(base)
        return self._frozen

    def reload(self):
        """Read settings.json again (at start, or after another program changed it). Reads the file: a worker's. One
        that stays closed changes nothing: the settings already held are the learner's, the defaults are not."""
        try:
            base = _read()
        except settings_manager.SettingsError:
            base = None
        with self._lock:
            if base is not None:
                self._base = base
                self._frozen = None
            nothing_yet = self._base is None
        if nothing_yet:
            self._start_unread()
        return self.get()

    def fresh(self):
        """settings.json read now (a plain dict), with the changes not yet written laid over it — never the copy in
        memory, so another program's save (順's `save_keys`) is seen at once. Reads the file: a worker's. The copy
        `get()` gives is left as it is."""
        with self._lock:
            pending = {key: (_copy(value), self._seen.get(key, _READ)) for key, (value, _seq) in self._pending.items()}
        # Taken before the read: a change that lands meanwhile is in the file read after it, or still pending here.
        try:
            settings = _read()
        except settings_manager.SettingsError:
            return thaw(self.get())
        for key, (value, seen) in pending.items():
            _lay(settings, key, value, seen)
        return settings

    def automation(self):
        """D29's switch (`logic.automation`) in the settings now, pending changes included: True unless it is off."""
        return settings_manager.automation(self.get())

    @staticmethod
    def kind(key, language):
        """`analysis` · `report` · `neither` for a change of `key` in `language` (app/settings_placement.py)."""
        return settings_placement.kind(key, language)

    def stales(self, keys, language):
        """True when changing any of `keys` makes `language`'s journey stale (an analysis or report setting)."""
        return any(self.kind(k, language) != "neither" for k in keys)

    # --- changing ----------------------------------------------------------------------------------------------- #
    def set(self, changes, update=None, now=False, keys=()):
        """Queue `changes` ({key: value}) for settings.json and return at once. `update(settings)`, when given, changes
        the file's dict in place after them, inside the lock — kept for the dashboard's migrations of 2.x keys (the Anki
        address; the update's old failure mark) and the per-language merges (the Anki window's decks). `keys`: the keys
        `update` changes, told to the listeners with `changes`' own when the write lands (unnamed, they hear none of
        them: the Settings *Decks* row and the backlog read never followed the Anki window's save, #SYQF6C). Safe on a
        window's thread. `now`: write them (and every change still
        pending) on this thread instead, holding the `settings` lock for the read and the write — a caller with no
        window (a test harness, a headless tool), never a window's thread."""
        if not changes and update is None:
            return
        keys = ((keys,) if isinstance(keys, str) else tuple(keys)) if update is not None else ()
        for key in list(changes) + list(keys):
            if not isinstance(key, str) or not key or (("." in key) and not key.startswith("logic.")):
                raise ValueError(f"not a settings key: {key!r}")
        with self._lock:
            if update is not None and self.unread:
                update = _update_onto(update, self._now())
            self._pend(changes)
            if update is not None:
                self._updates.append((self._seq, update, keys))
        if now:
            held = settings_manager._settings_lock(settings_manager.LOCK_WAIT)
            try:
                settings = self._build()
                if settings_manager.save_settings(settings) is not False:
                    self._landed(settings)
            finally:
                if held is not None:
                    held.release()
            return
        self.writer.submit(self._build)

    def _pend(self, changes):
        """(Holding `_lock`.) `changes` joined to those not yet written, each with what stood at its key while the file
        is unread (the first's, for one set again)."""
        shown = self._now() if self.unread else None
        self._seq += 1
        for key, value in changes.items():
            if shown is None:
                self._seen.pop(key, None)
            elif key not in self._pending:
                self._seen[key] = _at(shown, key)
            self._pending[key] = (_copy(value), self._seq)
        self._frozen = None

    def set_if(self, decide):
        """Compare and set in one step (UKAI-SYNC-2WAY: Ukai's change kept only when newer than the one held):
        `decide(settings)` gets the settings now (frozen, pending changes included) and returns the changes to queue
        ({} for none), and no other `set` comes between its read and the queue — a pick on the window meanwhile is
        either seen by it or queued after it. `decide` must be quick and never call this service. -> the changes."""
        with self._lock:
            changes = dict(decide(self._now()) or {})
            for key in changes:
                if not isinstance(key, str) or not key or (("." in key) and not key.startswith("logic.")):
                    raise ValueError(f"not a settings key: {key!r}")
            if changes:
                self._pend(changes)
        if changes:
            self.writer.submit(self._build)
        return changes

    def flush(self, timeout=None):
        """Wait until every change so far is written and read back (a worker's call, never a window's thread). True
        when it is."""
        deadline = None if timeout is None else time.monotonic() + timeout
        with self._lock:
            target = self._seq
        if not self.writer.flush(timeout):
            return False
        with self._landed_cond:
            while self._landed_upto < target:
                left = None if deadline is None else deadline - time.monotonic()
                if left is not None and left <= 0:
                    return False
                self._landed_cond.wait(left)
        return True

    def pending(self):
        with self._lock:
            return sorted(self._pending)

    def waiting(self):
        """True while a change given to `set` isn't in the file yet (*✓ Saved* waits for it). Safe on a window's thread."""
        with self._lock:
            return self._landed_upto < self._seq

    def subscribe(self, callback):
        """`callback(keys)` after each write lands, with the keys it wrote — on the writer's worker."""
        with self._lock:
            self._subscribers.append(callback)

    def on_held(self, callback):
        """`callback(True)` once the changes couldn't be written for SAY_AFTER (settings.json closed or its lock held
        by another program), `callback(False)` once they are — on the writer's worker."""
        with self._lock:
            self._held_subscribers.append(callback)

    def _tell_held(self, held):
        for callback in list(self._held_subscribers):
            try:
                callback(held)
            except Exception as e:                                # (as `_landed`'s listeners)
                print(f"Settings: a listener failed: {e}")

    # --- the writer's side (its worker, inside the `settings` lock) --------------------------------------------- #
    def _not_written(self):
        """A write failed; the writer tries it again."""
        now = time.monotonic()
        if self._failing_since is None:
            self._failing_since = now
        elif not self._held_said and now - self._failing_since >= SAY_AFTER:
            self._held_said = True
            self._tell_held(True)

    def _as_written(self, written):
        """(load_settings() after a write, True); the file closed again since: (the settings held, the keys that write
        carried laid over them, False)."""
        try:
            return _read(), True
        except settings_manager.SettingsError:
            pass
        with self._lock:
            carried, _upto, named = self._carried.get(id(written), ({}, None, ()))
            base = copy.deepcopy(self._base)
        if base is None:
            base = settings_manager.load_settings()
        for key in (*carried, *named):
            value = _at(written, key)
            if value is not _GONE:
                put(base, key, value)
        return base, False

    def _build(self):
        with self._lock:
            entries = {key: (_copy(value), seq, self._seen.get(key, _READ))
                       for key, (value, seq) in self._pending.items()}
            updates = list(self._updates)
            upto = self._seq
        settings = file_as_is()
        for key, (value, _seq, seen) in entries.items():
            _lay(settings, key, value, seen)
        for _seq, update, _keys in updates:
            update(settings)
        with self._lock:
            self._carried[id(settings)] = ({key: seq for key, (_v, seq, _seen) in entries.items()}, upto,
                                           {key for _s, _u, named in updates for key in named})
        return settings

    def _landed(self, written):
        base, read = self._as_written(written)                    # the file as written, the defaults filled in
        with self._lock:
            carried, upto, named = self._carried.pop(id(written), ({}, None, ()))
            for key, seq in carried.items():
                if key in self._pending and self._pending[key][1] == seq:
                    del self._pending[key]
                    self._seen.pop(key, None)
            if upto is not None:
                self._updates = [entry for entry in self._updates if entry[0] > upto]
                self._landed_upto = max(self._landed_upto, upto)
                # Builds never written (a write retried builds again) carry nothing newer: let them go.
                self._carried = {k: v for k, v in self._carried.items() if v[1] > self._landed_upto}
            started_on = self._started_on
            if read:
                self._started_on = None
            self._base = base
            self._frozen = None
            self._landed_cond.notify_all()
        keys = set(carried) | set(named)
        if read and started_on is not None:                       # the learner's settings, read at last
            keys |= self._differing(started_on, base)
        self._tell(keys)

    def _tell(self, keys):
        """The file was written, or read at last: the line taken back, then the listeners told `keys`."""
        self._failing_since = None
        if self._held_said and not self.unread:
            self._held_said = False
            self._tell_held(False)
        keys = sorted(keys)
        for callback in list(self._subscribers):
            try:
                callback(keys)
            except Exception as e:                                # a subscriber's fault never stops the writer
                print(f"Settings: a listener failed: {e}")
