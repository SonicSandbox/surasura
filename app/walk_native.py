"""The walk's compiled half (`native/walk`, Rust): a batch of the token store's rows unpacked and laid as arrays, called
through ctypes. `library()` is None where it isn't there — a checkout nobody built it in, another kind of PC, a file
that won't load, SURASURA_WALK_NATIVE=0 — and `walk_core` then does the same in Python: the same files, later.

Built by scripts/build_walk.py into app/native/ (never in the repository)."""
import ctypes
import os
import sys

VERSION = 1                     # the interface's (`walk_version`): another build's library is left alone
_P, _N, _L = ctypes.c_void_p, ctypes.c_size_t, ctypes.c_int64
_held = []


class Batch(ctypes.Structure):
    _fields_ = [(name, _L) for name in ("sentences", "tokens", "bytes", "made_bytes")] + [
        (name, _P) for name in ("base", "starts", "file_of", "ids", "raw", "text_at", "codes", "totals", "kept",
                                "made")]


def path():
    name = {"win32": "surasura_walk.dll", "darwin": "libsurasura_walk.dylib"}.get(sys.platform, "libsurasura_walk.so")
    return os.path.join(os.path.dirname(os.path.abspath(__file__)), "native", name)


def library():
    """The library, its functions typed, or None. Looked for once a process."""
    if not _held:
        _held.append(None)
        if os.environ.get("SURASURA_WALK_NATIVE") != "0" and sys.byteorder == "little":
            try:
                lib = ctypes.CDLL(path())
                lib.walk_version.restype = ctypes.c_int32
                if lib.walk_version() == VERSION:
                    lib.walk_new.restype = _P
                    lib.walk_new.argtypes = [ctypes.c_char_p, _N, ctypes.c_int32, ctypes.c_int32, _N, ctypes.c_char_p,
                                             _N]
                    lib.walk_free.restype, lib.walk_free.argtypes = None, [_P]
                    lib.walk_read.restype = _L
                    lib.walk_read.argtypes = [_P, _N, _P, _P, _P, _P, ctypes.POINTER(Batch)]
                    lib.walk_texts.restype, lib.walk_texts.argtypes = None, [_P, _P, _P, _N, _P, _P]
                    _held[0] = lib
            except (OSError, AttributeError):
                pass                    # not there, not for this PC, or older: the Python does it
    return _held[0]


class Reader:
    """Batches of `store`'s rows for a walk (`walk_core.Core`): its name tables' joins made as `Store.file_ids` makes
    them, each join's token given its number by `intern`."""

    def __init__(self, lib, np, store, intern):
        from app import names, token_index
        self.lib, self.np, self.store, self.intern, self._norm = lib, np, store, intern, token_index._norm
        switches = store.switches if store.switches is not None else token_index._library_switches(store.language)
        tables = {}
        if any(switches):
            if store._names is None:
                store._names = store.names_tables() or {}
            tables = store._names
        self.tables = tables
        spellings = "\n".join(kind + spelling for kind in "kjw" for spelling in tables.get(kind) or ()).encode("utf-8")
        counted = "".join(sorted(names._COUNTED)).encode("utf-8")
        self.walk = lib.walk_new(spellings, len(spellings), tables.get("lang") == "zh",
                                 sum(1 << i for i, on in enumerate(switches) if on), names.ZH_LONGEST, counted,
                                 len(counted))
        if not self.walk:
            raise MemoryError("the walk's library")
        self.made = np.zeros(0, np.int32)

    def __del__(self):
        walk, self.walk = getattr(self, "walk", None), None
        if walk:
            self.lib.walk_free(walk)

    def row(self, path):
        """A file's columns as the library reads them, or None: not indexed, or without its texts or ids."""
        row = self.store.conn.execute("SELECT names, texts, ids, words FROM files WHERE path=?",
                                      (self._norm(path),)).fetchone()
        return row if row and row[1] and row[2] else None

    def read(self, rows, songs):
        """The `rows` read (`songs`: each one's sentences to hold no words) -> their arrays by name, good until the
        next read; None when one of them can't be."""
        np, n, out = self.np, len(rows), Batch()
        blobs = [blob or None for row in rows for blob in row]
        ends = np.cumsum([len(s) for s in songs], dtype=np.int64)
        blank = np.array([no for s in songs for no in s] or [0], np.int32)
        if self.lib.walk_read(self.walk, n, (ctypes.c_char_p * (4 * n))(*blobs),
                              (_N * (4 * n))(*[len(blob or b"") for blob in blobs]), blank.ctypes.data,
                              ends.ctypes.data, ctypes.byref(out)):
            return None

        def view(name, dtype, size):
            if not size:
                return np.zeros(0, dtype)
            size *= np.dtype(dtype).itemsize
            return np.frombuffer((ctypes.c_char * size).from_address(getattr(out, name)), dtype)
        if out.made_bytes:
            parts = ctypes.string_at(out.made, out.made_bytes).decode("utf-8").split("\0")
            more = []
            for kind, spelling, surface in zip(parts[::3], parts[1::3], parts[2::3]):
                lemma, reading, orth = self.tables[kind][spelling][1:]
                more.append(self.intern((lemma, reading, surface, orth)))
            self.made = np.concatenate([self.made, np.array(more, np.int32)])
        sentences, tokens = out.sentences, out.tokens
        got = {"base": view("base", np.int64, n + 1), "starts": view("starts", np.int64, sentences + 1),
               "file_of": view("file_of", np.int64, sentences), "ids": view("ids", np.int32, tokens),
               "raw": view("raw", np.uint8, out.bytes), "text_at": view("text_at", np.int64, sentences + 1),
               "codes": view("codes", np.uint16, tokens), "totals": view("totals", np.int64, sentences),
               "kept": view("kept", np.bool_, sentences)}
        ids = got["ids"]
        joins = np.flatnonzero(ids < 0)
        if len(joins):
            ids[joins] = self.made[-1 - ids[joins]]
        return got

    def texts(self, raw, text_at, asked, chars, hashes):
        """Each `asked` text's characters and CRC-32, put at its number in `chars` (int64) and `hashes` (uint32)."""
        self.lib.walk_texts(raw.ctypes.data, text_at.ctypes.data, asked.ctypes.data, len(asked), chars.ctypes.data,
                            hashes.ctypes.data)
