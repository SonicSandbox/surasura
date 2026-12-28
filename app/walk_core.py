"""Generate's walk, a batch of files at a time (GENERATE-5X): the numbers `analyzer.main`'s walk makes of the token
store's files, worked out on arrays instead of a sentence, a word and a use at a time.

The walk's rules are the analyzer's (its loop, which runs whenever this can't: no token store, the older sentence
choice, `ON` False); this is the same result by another road. A batch's files are laid one after another as arrays —
each token's type id, its class (`token_index.W_*`), its word's number — and every question the walk asks of a token or
a sentence is asked of the whole batch at once: which sentences hold a word left to learn, how many uses each word has
in each, which (sentence, word) pairs are a candidate line and the line's two numbers. What isn't a rule over numbers
stays Python, asked of the few tokens it concerns: a one-kanji word that may be a piece of something else, a
one-character word to name, a phrase whose own words are still new, a line holding one of the library's people.

Nothing is added up during the walk: each use is kept as (file, type, word) and `Uses` makes every word's totals,
sources and spellings from them once, at the end, in the order they were first met.

numpy comes from the walk it is given (`token_index.Walk`: never imported here).
"""
import zlib
from array import array
from collections import Counter
from itertools import chain

from app import walk_native
from app.token_index import W_BOUND, W_KNOWN, W_NAMED, W_UNKNOWN, _RUN, _norm

ON = True                       # False: the analyzer's own loop (the tests compare the two)
BATCH_FILES = 64                # files read at a time, at most
BATCH_TOKENS = 200_000          # ... and tokens, about: small enough to stay in a laptop's cache, big enough that the
                                # fixed cost of an array step is spread over many sentences
_LOW = (1 << 32) - 1


class _Table:
    """One value a number (a word's, a phrase's), as an array made as the numbers appear."""
    __slots__ = ("np", "of", "held", "dtype")

    def __init__(self, np, dtype, of):
        self.np, self.of, self.dtype, self.held = np, of, dtype, np.zeros(0, dtype)

    def upto(self, n):
        at = len(self.held)
        if at < n:
            more = self.np.fromiter(map(self.of, range(at, n)), self.dtype, n - at)
            self.held = self.np.concatenate([self.held, more]) if at else more
        return self.held


class _Asked(_Table):
    """The same, only the numbers asked of worked out (a phrase's: most of the dictionary's are never met)."""
    __slots__ = ("known",)

    def __init__(self, np, dtype, of):
        super().__init__(np, dtype, of)
        self.known = np.zeros(0, bool)

    def at(self, numbers):
        np = self.np
        if not len(numbers):
            return np.zeros(0, self.dtype)
        size = int(numbers.max()) + 1
        if len(self.held) < size:
            size = max(size, 2 * len(self.held))
            self.held = np.concatenate([self.held, np.zeros(size - len(self.held), self.dtype)])
            self.known = np.concatenate([self.known, np.zeros(size - len(self.known), bool)])
        if not self.known[numbers].all():
            for i in np.unique(numbers[~self.known[numbers]]).tolist():
                self.held[i], self.known[i] = self.of(i), True
        return self.held[numbers]


class Batch:
    """The files of one batch, laid one after another. Sentence numbers and token places are the batch's own;
    `base[f]` is file f's first sentence."""
    __slots__ = ("files", "base", "starts", "ids", "cls", "kid", "file_of", "raw", "text_at", "codes", "totals",
                 "kept", "words", "whole", "walk", "recounted", "_tokens")

    def text(self, s):
        return str(self.raw[int(self.text_at[s]):int(self.text_at[s + 1])], "utf-8")

    def tokens(self, s):
        """Sentence s's tokens, as the walk's loop reads them."""
        got = self._tokens.get(s)
        if got is None:
            got = self._tokens[s] = list(map(self.walk.token, self.ids[self.starts[s]:self.starts[s + 1]].tolist()))
        return got


class FileResult:
    """What the walk says of one file (`Core.walk`)."""
    __slots__ = ("sentences", "total", "known", "lines", "unclear", "one", "counted_at", "unclear_at", "first",
                 "credits", "phrases", "bound", "pieces", "unlisted")


class Core:
    """The walk over batches of files. What it asks of the run, by name (all as `analyzer.main` holds them):
    `sentences_of(path, words)` a file read as tokens · `songs` {path: its song lines} · `state_of(key)` the word's
    bits (`word_flags`) · `rare` the compounds too rare for the list, `units(key)` the words to learn one of them is in
    a sentence, `credits(key)` the list words it counts for · `skipped(key)` known, ignored or never offered ·
    `reachable` the words that can be rows · `phrase_set`, `found` the phrases and where they are, `facts(index)`,
    `phrase_known` {index: known as a whole}, `known_whole(phrase, spelled)`, `phrase_can(index)` can it be a row ·
    `bound_uses(text, tokens, only)` · `spellings(tokens, a, b, phrase)` · `counted` [lines read from the kept counts,
    lines counted here]."""

    def __init__(self, walk, store, table, **run):
        self.walk, self.store, self.table, self.np = walk, store, table, walk.np
        for name, value in run.items():
            setattr(self, name, value)
        np, keys = self.np, walk.keys
        rare, reachable, state_of = self.rare, self.reachable, self.state_of
        self._rare = _Table(np, bool, lambda k: keys[k] in rare)
        self._reach = _Table(np, bool, lambda k: keys[k] in reachable)
        # a word some of whose uses are no word at all (markup read with a lemma): its lines are counted as tokens
        self._odd = _Table(np, bool, lambda k: state_of(keys[k]) & 2 != 0)
        self._packed = np.zeros(0, np.int32)        # a word's number in the table, -1: none yet
        self._units, self._credits = {}, {}
        people, types = self.people, walk.types
        self._person = _Table(np, bool, lambda t: types[t] is not None and types[t][0] in people)
        self._own_person = _Table(np, bool, lambda i: walk.own[i][0] in people)
        # what may follow a name the line is about: a particle or だ / です — or a title, or more of the name, before it
        after = frozenset(chain(people, *self.name_rules))
        self._after = _Table(np, bool, lambda t: types[t] is not None and types[t][0] in after)
        self._own_after = _Table(np, bool, lambda i: walk.own[i][0] in after)
        self._spelled, self.spelling = {}, []       # (phrase, its token ids) -> number; number -> (phrase, orth, written)
        self._bound = {}
        lib = walk_native.library()
        self.native = walk_native.Reader(lib, np, store, walk.intern) if lib is not None else None
        if self.phrase_set is not None:
            facts = self.facts
            def bound(i):
                self._bound[i] = facts(i)[2]
                return len(self._bound[i])
            self._n_bound = _Asked(np, np.int32, bound)
            self._waits = _Asked(np, bool, lambda i: bool(facts(i)[1][0]))
            self._can = _Asked(np, bool, self.phrase_can)
        self.uses, self.phrase_uses = Uses(np), Uses(np)
        # The tokens of the young words, kept as they go by: the list's sentences are weighed by them at the end
        # (`Store.line_weights`), and every file would be read again for them
        self.marked = None
        if self.young:
            young = self.young
            self.marked = store.marked = MarkedTokens(frozenset(young), walk.own)
            self._young = _Table(np, bool, lambda t: types[t] is not None and types[t][0] in young)
            self._own_young = _Table(np, bool, lambda i: walk.own[i][0] in young)

    # ---- reading --------------------------------------------------------------------------------------------- #
    def _read(self, path):
        """(starts, ids, texts' bytes, each text's end, kept words, joined) of a file, the walk's reading order of it:
        the store's, else read as tokens."""
        np, walk = self.np, self.walk
        try:
            held = self.store.file_ids(path, walk.intern, True)
            if held is not None and len(held[0]) >= 2:
                starts, ids, joined, blob, words = held
                raw = zlib.decompress(blob)
                n = int.from_bytes(raw[:4], "little", signed=True)
                body = 4 * (n + 1)
                ends = np.frombuffer(raw, "<i4", n, 4) if n > 0 else np.zeros(0, np.int32)
                if n == len(starts) - 1 and (not n or body + int(ends[-1]) == len(raw)):
                    out = [np.frombuffer(starts, np.int32), np.frombuffer(ids, np.int32) if len(ids) else
                           np.zeros(0, np.int32), raw[body:], ends, words, joined, True]
                    blank = self.songs.get(path)
                    if blank:
                        gone = sorted(no for no in blank if 0 <= no < n)
                        if gone:
                            lengths, keep = np.diff(out[0]), np.ones(n, bool)
                            keep[gone] = False
                            out[1] = out[1][np.repeat(keep, lengths)]
                            lengths[gone] = 0
                            out[0] = np.concatenate([[0], np.cumsum(lengths, dtype=np.int64)]).astype(np.int32)
                    return out
        except Exception:
            pass                        # read as tokens: the store's own error, if any, raised there
        return self._read_tokens(path)

    def _read_tokens(self, path):
        """`_read` of a file the store can't give: its tokens the run's own ids."""
        np, walk = self.np, self.walk
        starts, ids, parts, ends, size = array("i", [0]), array("i"), [], [], 0
        for text, tokens in self.sentences_of(path):
            data = text.encode("utf-8")
            parts.append(data)
            size += len(data)
            ends.append(size)
            ids.extend(map(walk.intern, tokens))
            starts.append(len(ids))
        return [np.frombuffer(starts, np.int32), np.frombuffer(ids, np.int32) if len(ids) else np.zeros(0, np.int32),
                b"".join(parts), np.array(ends, np.int32), None, set(), False]

    def batches(self, files, before, failed=None):
        """`files` ([(number, path)]) read a batch at a time; `before(number, path)` is called before each file is. A
        file that can't be read ends the run, or — with `failed(error)` — is left out."""
        if self.native is not None:
            yield from self._batches(files, before, failed)
            return
        held, size = [], 0
        for number, path in files:
            before(number, path)
            try:
                got = self._read(path)
            except Exception as e:
                if failed is None:
                    raise
                failed(e)
                continue
            held.append((number, path, got))
            size += len(got[1])
            if len(held) >= BATCH_FILES or size >= BATCH_TOKENS:
                yield self._batch(held)
                held, size = [], 0
        if held:
            yield self._batch(held)

    def _batches(self, files, before, failed):
        """`batches`, the store's rows read by the compiled half; a batch it can't read is read here."""
        held, rows, size = [], [], 0

        def read():
            songs = [self.songs.get(path) for _number, path in held]
            got = self.native.read(rows, [sorted(no for no in blank if no >= 0) if blank else () for blank in songs]
                                   ) if None not in rows else None
            states = self.walk._states(got["ids"]) if got is not None else None
            if states is None:
                again = []
                for number, path in held:
                    try:
                        again.append((number, path, self._read(path)))
                    except Exception as e:
                        if failed is None:
                            raise
                        failed(e)
                return self._batch(again) if again else None
            b = Batch()
            b.walk, b._tokens, b.files = self.walk, {}, held
            for name, values in got.items():
                setattr(b, name, values)
            b.cls, b.kid = states
            b.recounted = None
            b.words, b.whole = [None] * len(held), [not blank for blank in songs]
            return b
        for number, path in files:
            before(number, path)
            try:
                rows.append(self.native.row(path))
            except Exception:
                rows.append(None)       # (the store's own error, if any, raised where it is read again)
            held.append((number, path))
            size += len(rows[-1][2]) if rows[-1] else 0
            if len(held) >= BATCH_FILES or size >= BATCH_TOKENS * 3 // 2:       # (a token's id packs to 1.5 bytes)
                b = read()
                held, rows, size = [], [], 0
                if b is not None:
                    yield b
        if held:
            b = read()
            if b is not None:
                yield b

    def _batch(self, held):
        np, b = self.np, Batch()
        b.walk, b._tokens, b.recounted = self.walk, {}, None
        b.files = [(number, path) for number, path, _got in held]
        got = [g for _n, _p, g in held]
        ids = np.concatenate([g[1] for g in got])
        states = self.walk._states(ids)
        if states is None:              # an id that names no token: that file is read as tokens
            got = [g if self.walk._states(g[1]) is not None else self._read_tokens(path)
                   for (_n, path, _g), g in zip(held, got)]
            ids = np.concatenate([g[1] for g in got])
            states = self.walk._states(ids)
        counts = [len(g[0]) - 1 for g in got]
        b.base = np.concatenate([[0], np.cumsum(counts, dtype=np.int64)])
        at = np.concatenate([[0], np.cumsum([len(g[1]) for g in got], dtype=np.int64)])
        b.starts = np.concatenate([g[0][:-1] + at[f] for f, g in enumerate(got)] + [at[-1:]])
        b.ids, (b.cls, b.kid) = ids, states
        b.file_of = np.repeat(np.arange(len(got), dtype=np.int64), counts)
        b.raw = b"".join([g[2] for g in got])
        shift = np.concatenate([[0], np.cumsum([len(g[2]) for g in got], dtype=np.int64)])
        b.text_at = np.concatenate([[0]] + [g[3] + shift[f] for f, g in enumerate(got)])
        # the numbers the indexer kept of each line, laid beside the tokens: `kept` False where a line has none
        n = int(b.base[-1])
        b.codes, b.totals = np.zeros(len(b.ids), np.uint16), np.zeros(n, np.int64)
        b.kept, b.words = np.zeros(n, bool), [g[4] for g in got]
        b.whole = [g[6] and not self.songs.get(path) for (_n, path, _g), g in zip(held, got)]
        for f, (starts, ids, _raw, _ends, words, joined, _whole) in enumerate(got):
            if words is None or words.n != counts[f] or not words.n:
                continue
            s0, s1, t0, t1 = int(b.base[f]), int(b.base[f + 1]), int(at[f]), int(at[f + 1])
            codes = np.frombuffer(words.codes, np.uint16) if len(words.codes) else np.zeros(0, np.uint16)
            totals = np.frombuffer(words.totals, np.uint16)
            ends = np.frombuffer(words.ends, np.uint32)
            b.totals[s0:s1] = totals
            good = totals != 0xFFFF
            if joined or len(codes) != len(ids) or not np.array_equal(ends, starts[1:]):
                lengths, were = np.diff(starts), np.diff(ends.astype(np.int64), prepend=0)
                same = lengths == were
                if joined:
                    same[[no for no in joined if no < len(same)]] = False
                b.codes[t0:t1][np.repeat(same, lengths)] = codes[np.repeat(same, were)]
                good &= same
            else:
                b.codes[t0:t1] = codes
            b.kept[s0:s1] = good
        return b

    # ---- the set phrases of a batch --------------------------------------------------------------------------- #
    def _spell(self, index, raw):
        """The number of the spelling phrase `index` has over the tokens whose ids are `raw`, -1 where they aren't its
        words; the phrase is known as a whole once a spelling of its is."""
        entries, np = self.phrase_set.entries, self.np
        tokens = list(map(self.walk.token, np.frombuffer(raw, np.int32).tolist()))
        key = entries[index].key if 0 <= index < len(entries) else ()
        if not tokens or len(tokens) != len(key) or tokens[0][0] != key[0] or tokens[-1][0] != key[-1]:
            return -1
        phrase = self.facts(index)[0]
        spelled = self.spellings(tokens, 0, len(tokens), phrase)
        self.spelling.append((index, *spelled))
        if not self.phrase_known.get(index):
            self.phrase_known[index] = self.known_whole(phrase, spelled)
        return len(self.spelling) - 1

    def _matches(self, b):
        """(sentence, first token, end, phrase, spelling) of every set phrase in the batch, five arrays in the order
        the walk meets them."""
        np, spelled, out = self.np, self._spelled, []
        ids = b.ids.tobytes()
        for f, (_number, path) in enumerate(b.files):
            s0, n = int(b.base[f]), int(b.base[f + 1] - b.base[f])
            held, got = self.found.pop(path, None), None
            if held is not None and held[0] == n:
                flat = np.array(held[1][:len(held[1]) // 4 * 4], np.int64).reshape(-1, 4)
                got = self._placed(b, ids, s0, n, flat)
            if got is None:             # not found before, or in other tokens: searched for here
                find, flat = self.phrase_set.find, []
                for no in range(n):
                    for a, z, index in find(b.tokens(s0 + no), b.text(s0 + no)):
                        flat.append((no, a, z, index))
                got = self._placed(b, ids, s0, n, np.array(flat, np.int64).reshape(-1, 4))
                if got is None:
                    raise ValueError("a set phrase found where its words aren't")
            if len(got[0]):
                out.append(got)
        if not out:
            return tuple(np.zeros(0, np.int64) for _ in range(5))
        return tuple(np.concatenate(part) for part in zip(*out))

    def _placed(self, b, ids, s0, n, flat):
        np = self.np
        if not len(flat):
            return (np.zeros(0, np.int64),) * 5
        no = flat[:, 0]
        if int(flat.min()) < 0 or int(no.max()) >= n:
            return None
        s = no + s0
        lo, hi = b.starts[s], b.starts[s + 1]
        full = lo < hi                          # (a song line left out: no phrase there)
        if not full.all():
            s, lo, hi, flat = s[full], lo[full], hi[full], flat[full]
        a, z, index = lo + flat[:, 1], lo + flat[:, 2], flat[:, 3]
        if (z > hi).any() or (a >= z).any():
            return None
        if (s[1:] < s[:-1]).any():
            order = np.argsort(s, kind="stable")
            s, a, z, index = s[order], a[order], z[order], index[order]
        spelled, spell, out = self._spelled, self._spell, []
        for i, x, y in zip(index.tolist(), (a * 4).tolist(), (z * 4).tolist()):
            asked = (i, ids[x:y])
            got = spelled.get(asked)
            if got is None:
                got = spelled[asked] = spell(*asked)
            out.append(got)
        out = np.array(out, np.int64)
        return None if (out < 0).any() else (s, a, z, index, out)

    def _bound_places(self, starts, index):
        """The tokens standing only inside their phrase (its bound words), each once, for matches at `starts`."""
        np = self.np
        n_bound = self._n_bound.at(index)
        some = np.flatnonzero(n_bound)
        if not len(some):
            return np.zeros(0, np.int64)
        starts, n_bound = starts[some], n_bound[some]
        places = np.fromiter(chain.from_iterable(map(self._bound.__getitem__, index[some].tolist())), np.int64,
                             int(n_bound.sum()))
        out = np.repeat(starts, n_bound) + places
        out.sort()
        return out[np.append(True, out[1:] != out[:-1])]

    # ---- the walk ---------------------------------------------------------------------------------------------- #
    def _kid(self, key):
        """A word's number, given one if the walk hasn't met it (a rare compound's part)."""
        walk = self.walk
        k = walk._kids.get(key)
        if k is None:
            self.state_of(key)          # (its bits, as every numbered word has)
            k = walk._kids[key] = len(walk.keys)
            walk.keys.append(key)
        return k

    def _units_of(self, k):
        got = self._units.get(k)
        if got is None:
            got = self._units[k] = [self._kid(unit) for unit in self.units(self.walk.keys[k])
                                    if not self.skipped(unit)]
        return got

    def _credits_of(self, k):
        got = self._credits.get(k)
        if got is None:
            got = self._credits[k] = [self._kid(part) for part in self.credits(self.walk.keys[k])]
        return got

    def _expanded(self, kids, of):
        """`of(k)`'s list for each of `kids`, one after another -> (which of `kids` each comes from, the lists)."""
        np = self.np
        lists = [of(k) for k in kids.tolist()]
        sizes = np.fromiter(map(len, lists), np.int64, len(lists))
        return (np.repeat(np.arange(len(lists), dtype=np.int64), sizes),
                np.fromiter(chain.from_iterable(lists), np.int64, int(sizes.sum())))

    def walk_batch(self, b, src_of, rows=None):
        """One batch walked: its candidate lines put in the table, every use kept in `uses` / `phrase_uses`, and what
        is said of each file (`FileResult`, a list). `src_of`: each file's source number. `rows`, for the files the
        learner has finished: (a bool a word number, `phrase -> bool`), the list's own rows — then lines only, for
        those rows only, none over the hard cap, and no result."""
        np, walk = self.np, self.walk
        S, F = len(b.starts) - 1, len(b.files)
        cls, kid, starts, file_of = b.cls, b.kid, b.starts, b.file_of
        own = b.ids >= _RUN
        own = own if own.any() else None
        if self.marked is not None:
            self._mark(b, own)
        counting = rows is None
        lengths = np.diff(starts)
        sentence = np.repeat(np.arange(S, dtype=np.int64), lengths)

        # 1. The tokens with something to say: the unknowns, and the one-kanji words that may be a piece
        hot = np.flatnonzero(cls >= W_BOUND)
        unknown = np.ones(len(hot), bool)
        pieces, named = [], []
        for i in np.flatnonzero(cls[hot] == W_BOUND).tolist():
            t = int(hot[i])
            s = int(sentence[t])
            if self.bound_uses(b.text(s), b.tokens(s), only=(t - int(starts[s]),)):
                unknown[i] = False
                pieces.append((int(file_of[s]), int(kid[t])))
        if counting:
            for t in np.flatnonzero(cls == W_NAMED).tolist():
                s = int(sentence[t])
                if not self.bound_uses(b.text(s), b.tokens(s), only=(t - int(starts[s]),)):
                    named.append((t, s))

        # 2. The set phrases, and the uses their bound words give them
        if self.phrase_set is not None:
            ms, ma, mz, mi, mspell = self._matches(b)
        else:
            ms = ma = mz = mi = mspell = np.zeros(0, np.int64)
        given = self._bound_places(ma, mi) if len(mi) else ma

        # 3. Each (sentence, word): its unknown uses, those its phrases take, the tokens that count in the line
        n_hot = len(hot)
        code = (sentence[hot] << 32) | kid[hot]
        order = np.argsort(code, kind="stable")
        ordered = code[order]
        new = np.ones(n_hot, bool)
        new[1:] = ordered[1:] != ordered[:-1]
        heads = np.flatnonzero(new)
        pair, group = ordered[heads], np.cumsum(new, dtype=np.int64) - 1
        u = unknown[order]
        n_unknown = np.add.reduceat(u, heads, dtype=np.int64) if n_hot else np.zeros(0, np.int64)
        left, survives = n_unknown, unknown
        file_bound = None
        if len(given):
            taken, n_taken = np.unique((sentence[given] << 32) | kid[given], return_counts=True)
            if counting:
                file_bound = (file_of[taken >> 32], taken & _LOW, n_taken)
            if len(pair):
                at = np.minimum(np.searchsorted(pair, taken), len(pair) - 1)
                hit = pair[at] == taken
                if hit.any():
                    gone = np.zeros(len(pair), np.int64)
                    gone[at[hit]] = n_taken[hit]
                    left = np.maximum(n_unknown - gone, 0)
                    # the first uses of the word in the sentence are its phrase's
                    nth = np.cumsum(u, dtype=np.int64)
                    nth = nth - (nth[heads] - u[heads])[group]
                    survives = np.empty(n_hot, bool)
                    survives[order] = u & (nth > gone[group])
        pair_s, pair_k = pair >> 32, pair & _LOW

        # 4. What is left to learn in each sentence: a rare compound is its parts there
        met = n_unknown > 0
        rare = self._rare.upto(len(walk.keys))
        is_rare = rare[pair_k]
        to_learn = pair[met & ~is_rare]
        any_rare = met & is_rare
        if any_rare.any():
            which, units = self._expanded(pair_k[any_rare], self._units_of)
            to_learn = np.unique(np.concatenate([to_learn, (pair_s[any_rare][which] << 32) | units]))
        learn_s, learn_k = to_learn >> 32, to_learn & _LOW
        n_learn = np.bincount(learn_s, minlength=S)
        learn_at = np.concatenate([[0], np.cumsum(n_learn, dtype=np.int64)])

        # 5. The words each sentence can be an example for
        if counting:
            can = self._reach.upto(len(walk.keys))
        else:
            can = rows[0]()
        target = (left > 0) & ~is_rare & can[pair_k]
        t_s, t_k, t_first = pair_s[target], pair_k[target], hot[order][heads][target]
        if len(mi):
            if counting:
                shown = self._can.at(mi)
                known = self.phrase_known.get
                shown &= np.fromiter((not known(i) for i in mi.tolist()), bool, len(mi))
            else:
                shown = np.fromiter(map(rows[1], mi.tolist()), bool, len(mi))
            shown = np.flatnonzero(shown)
        else:
            shown = np.zeros(0, np.int64)

        # 6. Those sentences' texts: how long, and their hash
        wanted = np.zeros(S, bool)
        wanted[t_s] = True
        wanted[ms[shown]] = True
        asked = np.flatnonzero(wanted)
        raw = b.raw
        chars, hashes = np.zeros(S, np.int64), np.zeros(S, np.uint32)
        if self.native is not None and not isinstance(raw, bytes):
            self.native.texts(raw, b.text_at, asked, chars, hashes)
        else:
            texts = [raw[x:y] for x, y in zip(b.text_at[asked].tolist(), b.text_at[asked + 1].tolist())]
            chars[asked] = np.fromiter(map(len, map(bytes.decode, texts)), np.int64, len(texts))
            hashes[asked] = np.fromiter(map(zlib.crc32, texts), np.uint32, len(texts))
            del texts
        if self.native is not None and not isinstance(raw, bytes):
            again = np.flatnonzero(wanted & ~b.kept)
            if len(again):
                self.native.recount(b, again, self.language, _RUN)
                b.recounted = np.zeros(S, bool)
                b.recounted[again] = True
        if self.people:
            self._calls(b, own, sentence, wanted)
        t_said = np.add.reduceat(b.codes[hot[order]] & 1, heads, dtype=np.int64)[target] if n_hot else t_s
        over = chars > self.max_chars
        keep = ~over[t_s]
        shown_keep = ~over[ms[shown]]
        if counting:                    # a file's first sentence of a word is kept however long it is
            if not keep.all():
                keep[np.unique((file_of[t_s] << 32) | t_k, return_index=True)[1]] = True
            if not shown_keep.all():
                shown_keep[np.unique((file_of[ms[shown]] << 32) | mi[shown], return_index=True)[1]] = True
        if not keep.all():
            t_s, t_k, t_said, t_first = t_s[keep], t_k[keep], t_said[keep], t_first[keep]
        if not shown_keep.all():
            shown = shown[shown_keep]

        self._lines(b, src_of, sentence, hot, unknown, (ms, ma, mz, mi), shown, (t_s, t_k, t_said, t_first),
                    (learn_k, learn_at, n_learn), chars, hashes, over, rare)
        if not counting:
            return None

        # 7. Every use, in the order met: a sentence's own words, then what its rare compounds count for
        at = hot[survives]
        use_s, use_type, use_k = sentence[at], b.ids[at], kid[at]
        compound = hot[unknown & rare[kid[hot]]]
        file_credits = None
        if len(compound):
            which, parts = self._expanded(kid[compound], self._credits_of)
            part_s = sentence[compound][which]
            file_credits = (file_of[part_s], parts)
            skipped = np.fromiter(map(self.skipped, map(walk.keys.__getitem__, parts.tolist())), bool, len(parts))
            part_s, parts = part_s[~skipped], parts[~skipped]
            use_order = np.argsort(np.concatenate([use_s * 2, part_s * 2 + 1]), kind="stable")
            use_s = np.concatenate([use_s, part_s])[use_order]
            use_type = np.concatenate([use_type, np.full(len(parts), -1, np.int32)])[use_order]
            use_k = np.concatenate([use_k, parts])[use_order]
        numbers = np.array([number for number, _path in b.files], np.int32)
        self.uses.add(numbers[file_of[use_s]], use_type, use_k)
        if len(mi):
            self.phrase_uses.add(numbers[file_of[ms]], mspell, mi)

        # 8. What is said of each file
        if self.native is not None:
            holds, totals, knowns, words, uses, ends = self.native.files(b, len(walk.keys), W_KNOWN, W_NAMED)
            holds, ends = np.flatnonzero(holds), [0] + ends
            uses = uses.astype(np.uint16 if not len(uses) or uses.max() < 1 << 16 else np.int32)
            first = [(words[x:y], uses[x:y]) for x, y in zip(ends, ends[1:])]
        else:
            ends = starts[b.base]
            counted = np.concatenate([[0], np.cumsum(cls >= W_KNOWN, dtype=np.int64)])
            as_known = np.concatenate([[0], np.cumsum((cls >= W_KNOWN) & (cls <= W_NAMED), dtype=np.int64)])
            holds = np.flatnonzero(counted[starts[1:]] > counted[starts[:-1]])
            totals, knowns = np.diff(counted[ends]).tolist(), np.diff(as_known[ends]).tolist()
            first = [self._first(kid[x:y]) for x, y in zip(ends.tolist(), ends[1:].tolist())]
        unclear = np.flatnonzero(n_learn)
        holds_at, unclear_at = np.searchsorted(holds, b.base), np.searchsorted(unclear, b.base)
        ones = np.bincount(file_of[n_learn == 1], minlength=F).tolist()
        out = []
        for f in range(F):
            r = FileResult()
            s0 = int(b.base[f])
            r.sentences, r.total, r.known = int(b.base[f + 1]) - s0, totals[f], knowns[f]
            r.counted_at = holds[holds_at[f]:holds_at[f + 1]] - s0
            r.unclear_at = unclear[unclear_at[f]:unclear_at[f + 1]] - s0
            r.lines, r.unclear, r.one = len(r.counted_at), len(r.unclear_at), ones[f]
            r.first = first[f]
            r.credits = r.phrases = r.bound = r.pieces = r.unlisted = None
            out.append(r)
        for f, k in pieces:
            r = out[f]
            r.known += 1
            if r.pieces is None:
                r.pieces = Counter()
            r.pieces[walk.keys[k]] += 1
        for name, held, of in (("credits", file_credits, walk.keys.__getitem__),
                               ("phrases", (file_of[ms], mi) if len(mi) else None, None)):
            if held is None:
                continue
            for f, x, n in zip(*self._tally(*held)):
                got = getattr(out[f], name)
                if got is None:
                    got = Counter()
                    setattr(out[f], name, got)
                got[x if of is None else of(x)] = n
        if file_bound is not None:
            for f, k, n in zip(*(x.tolist() for x in file_bound)):
                r = out[f]
                if r.bound is None:
                    r.bound = Counter()
                r.bound[walk.keys[k]] += n
        if named:
            inside = set(given.tolist())
            for t, s in named:
                if t in inside:
                    continue
                r = out[int(file_of[s])]
                if r.unlisted is None:
                    r.unlisted = {}
                key = walk.keys[int(kid[t])]
                spelled = r.unlisted.get(key)
                if spelled is None:
                    spelled = r.unlisted[key] = Counter()
                spelled[walk.token(int(b.ids[t]))[3]] += 1
        if self.cover is not None:
            self._cover(learn_s, learn_k, np.cumsum(np.bincount(file_of[unclear], minlength=F), dtype=np.int64))
        return out

    def can_be_rows(self):
        """A bool a word: can it be on the list (`reachable`)?"""
        return self._reach.upto(len(self.walk.keys))

    def _tally(self, files, values):
        """(file, value, uses) of each pair, in the order first met, as lists."""
        np = self.np
        pairs, first, counts = np.unique((files << 32) | values, return_index=True, return_counts=True)
        order = np.argsort(first)
        pairs = pairs[order]
        return (pairs >> 32).tolist(), (pairs & _LOW).tolist(), counts[order].tolist()

    def _first(self, kids):
        """A file's words in the order first met and each one's uses (`WalkFile.counter`'s arrays) — with a place a
        word instead of a sort: writing the places backwards leaves each word's first."""
        np, n = self.np, len(kids)
        place = getattr(self, "_place", None)
        if place is None or len(place) < len(self.walk.keys):
            place = self._place = np.zeros(max(1 << 12, 2 * len(self.walk.keys)), np.int32)
        at = np.arange(n, dtype=np.int32)
        place[kids[::-1]] = at[::-1]
        words = kids[place[kids] == at]
        place[words] = at[:len(words)]
        counts = np.bincount(place[kids], minlength=len(words))
        return words, counts.astype(np.uint16 if not len(counts) or counts.max() < 1 << 16 else np.int32)

    def _cover(self, learn_s, learn_k, file_ends):
        """Coverage %'s sentences (`sentence_cover.Sets`), numbered as the words are."""
        np, sets = self.np, self.cover
        ends = len(sets.ids) + np.flatnonzero(np.append(learn_s[1:] != learn_s[:-1], True)[:len(learn_s)]) + 1
        before = len(sets.ends)
        sets.ids.frombytes(learn_k.astype(np.int32).tobytes())
        sets.ends.frombytes(ends.astype(np.int32).tobytes())
        sets.file_ends.frombytes((file_ends + before).astype(np.int32).tobytes())
        for k in range(len(sets.key_id), len(self.walk.keys)):
            sets.key_id[self.walk.keys[k]] = k

    def _pack(self, *asked):
        """Each word's number in the table, an array by the walk's: one given to those of `asked` with none."""
        np, keys, table = self.np, self.walk.keys, self.table
        held = self._packed
        if len(held) < len(keys):
            grown = np.full(max(len(keys), 2 * len(held)), -1, np.int32)
            grown[:len(held)] = held
            held = self._packed = grown
        for kids in asked:
            for k in np.unique(kids[held[kids] < 0]).tolist():
                held[k] = table._id(keys[k])
        return held

    def _typed(self, ids, own, table, own_table):
        """A yes or no a type (`table`; `own_table` the run's own types), for each of `ids`."""
        out = table.upto(len(self.walk.types)).take(ids, mode="clip")
        if own is not None:
            out[own] = own_table.upto(len(self.walk.own))[ids[own] - _RUN]
        return out

    def _calls(self, b, own, sentence, wanted):
        """The people said as a call in the `wanted` lines: counted by the indexer, which knows no people, and no word of
        the line (`sentence_table.LineWords._about`, asked of those tokens alone) — taken out of the batch's numbers."""
        np, walk = self.np, self.walk
        at = np.flatnonzero(self._typed(b.ids, own, self._person, self._own_person) & (b.codes & 1 != 0))
        at = at[(wanted & b.kept)[sentence[at]]]
        if not len(at):
            return
        # (a call is told by the word after the name: the last one of its line, or one that is no particle, is one)
        last = b.starts[sentence[at] + 1]
        more = at + 1 < last
        ids = b.ids[np.where(more, at + 1, at)]
        follows = self._typed(ids, (ids >= _RUN) if own is not None else None, self._after, self._own_after)
        call = ~(more & follows)
        people, titles, particles, copula = self.people, *self.name_rules
        held, text = -1, ""
        for x in np.flatnonzero(~call).tolist():
            i, end, s = int(at[x]), int(last[x]), int(sentence[at[x]])
            if s != held:
                held, text = s, b.text(s)
            tokens = list(map(walk.token, b.ids[i:end].tolist()))
            places = (b.codes[i:end] >> 1).tolist()
            j, n = 1, end - i

            def apart(j):               # is there something between token j - 1 and token j?
                a, surface = places[j - 1], tokens[j - 1][2]
                return text[a + len(surface) if text.startswith(surface, a) else a:places[j]].strip()
            while j < n and (tokens[j][0] in people or tokens[j][0] in titles) and not apart(j):
                j += 1
            call[x] = not (j < n and not apart(j) and (tokens[j][0] in particles or tokens[j][0] in copula))
        gone = at[call]
        b.codes[gone] &= 0xFFFE
        np.subtract.at(b.totals, sentence[gone], 1)

    def _mark(self, b, own):
        """The batch's young words' tokens kept, file by file (`marked`)."""
        np = self.np
        at = np.flatnonzero(self._typed(b.ids, own, self._young, self._own_young))
        types = b.ids[at]
        lines = np.searchsorted(b.starts, at, side="right") - 1
        ends = np.searchsorted(at, b.starts[b.base]).tolist()
        for f, (_number, path) in enumerate(b.files):
            if b.whole[f]:              # (a file with songs left out, or read as tokens: weighed from the store)
                x, y = ends[f], ends[f + 1]
                self.marked.lines[_norm(path)] = ((lines[x:y] - b.base[f]).astype(np.int32), types[x:y].copy())

    # ---- the candidate lines ------------------------------------------------------------------------------------ #
    def _lines(self, b, src_of, sentence, hot, unknown, matches, shown, targets, learn, chars, hashes, over, rare):
        """The batch's candidate lines, put in the table: a word's (`targets`) and a phrase's (`shown` of `matches`)."""
        np, walk, table = self.np, self.walk, self.table
        t_s, t_k, t_said, t_first = targets
        ms, ma, mz, mi = matches
        learn_k, learn_at, n_learn = learn
        n_words, n_lines = len(t_s), len(t_s) + len(shown)
        if not n_lines:
            return
        p_s, p_a, p_z, p_i = ms[shown], ma[shown], mz[shown], mi[shown]
        line_s = np.concatenate([t_s, p_s])
        # each line's two numbers: the words besides the word, and where it starts
        besides, begins = np.empty(n_lines, np.int64), np.empty(n_lines, np.int64)
        besides[:n_words] = b.totals[t_s] - t_said
        begins[:n_words] = b.codes[t_first] >> 1
        if len(shown):
            for i, (a, z) in enumerate(zip(p_a.tolist(), p_z.tolist()), n_words):
                besides[i] = int((b.codes[a:z] & 1).sum())
            besides[n_words:] = b.totals[p_s] - besides[n_words:]
            begins[n_words:] = b.codes[p_a] >> 1
        # ... counted by the line's tokens where the kept counts don't say
        by_token = ~b.kept
        by_token[sentence[hot[self._odd.upto(len(walk.keys))[b.kid[hot]]]]] = True
        slow = np.flatnonzero(by_token[line_s])
        if len(slow):
            held = (-1, None)
            keys = walk.keys
            for i in slow[np.argsort(line_s[slow], kind="stable")].tolist():
                s = int(line_s[i])
                if held[0] != s:
                    f = int(b.file_of[s])
                    held = (s, self.line_words(b.words[f], s - int(b.base[f]), b.tokens(s), b.text(s)))
                if i < n_words:
                    besides[i], begins[i] = held[1].of_word(keys[int(t_k[i])])
                else:
                    a = int(b.starts[s])
                    besides[i], begins[i] = held[1].of_span(int(p_a[i - n_words]) - a, int(p_z[i - n_words]) - a)

        # the new words beside it: the sentence's, but a phrase's own where a word of its is still new
        used = np.zeros(len(n_learn), bool)
        used[line_s] = True
        groups = np.flatnonzero(used)
        here = int((by_token if b.recounted is None else by_token | b.recounted)[groups].sum())
        self.counted[0] += len(groups) - here
        self.counted[1] += here
        group_of = np.cumsum(used, dtype=np.int64) - 1
        line_group = group_of[line_s]
        sizes = n_learn[groups]
        cow = learn_k[np.repeat(learn_at[groups], sizes) + _within(np, sizes)]
        if len(shown):
            own_words = self._waits.at(p_i) | (np.searchsorted(hot, p_z) > np.searchsorted(hot, p_a))
            odd = np.flatnonzero(own_words).tolist()
            if odd:
                more, more_sizes = [], []
                for i in odd:
                    lrs = self._outside(b, int(p_s[i]), int(p_a[i]), int(p_z[i]), int(p_i[i]), hot, unknown, rare)
                    line_group[n_words + i] = len(groups) + len(more_sizes)
                    more += lrs
                    more_sizes.append(len(lrs))
                cow = np.concatenate([cow, np.array(more, np.int64)])
                sizes = np.concatenate([sizes, more_sizes])
        words = self._pack(t_k, cow)
        phrase_ids = np.zeros(0, np.int32)
        n_phrases = np.zeros(n_lines, np.int64)
        phrases = np.zeros(0, np.int64)
        if len(mi):
            per = np.bincount(ms, minlength=len(n_learn))
            first = np.concatenate([[0], np.cumsum(per, dtype=np.int64)])
            n_phrases = per[line_s]
            phrases = mi[np.repeat(first[line_s], n_phrases) + _within(np, n_phrases)]
            if len(shown):
                numbers, back = np.unique(p_i, return_inverse=True)
                phrase_ids = np.array([table._id(i) for i in numbers.tolist()], np.int32)[back]
        table.add_many(np.concatenate([words[t_k], phrase_ids]), src_of[b.file_of[line_s]],
                       line_s - b.base[b.file_of[line_s]], chars[line_s], hashes[line_s], over[line_s], besides, begins,
                       line_group, sizes, words[cow], n_phrases, phrases)

    def _outside(self, b, s, a, z, index, hot, unknown, rare):
        """The new words of sentence s outside the set phrase on tokens a..z-1, and the words it waits for: the co-words
        of a phrase with a word of its own still new (a word met only inside it is the phrase's own)."""
        lo, hi = self.np.searchsorted(hot, (b.starts[s], b.starts[s + 1])).tolist()
        uses = Counter(b.kid[hot[lo:hi][unknown[lo:hi]]].tolist())
        inside = b.kid[a:z].tolist()
        lrs = set(uses)
        for k in inside:
            if k in lrs and uses[k] <= inside.count(k):
                lrs.discard(k)
        taken_apart = [k for k in uses if rare[k]]
        lrs.update(self._kid(key) for key in self.facts(index)[1][0])
        if taken_apart:
            keys, compounds = self.walk.keys, lrs.intersection(taken_apart)
            lrs = (lrs.difference(taken_apart)
                   | {self._kid(unit) for k in compounds for unit in self.units(keys[k]) if not self.known(unit)})
        return list(lrs)


def _within(np, sizes):
    """0, 1, … for each of `sizes`, one after another."""
    total = int(sizes.sum())
    return np.arange(total, dtype=np.int64) - np.repeat(np.cumsum(sizes, dtype=np.int64) - sizes, sizes)


class MarkedTokens:
    """The tokens of some words (`lemmas`) as the walk met them, for `Store.line_weights`: {path: (each one's sentence,
    its type id)}; `own` the run's own types."""
    __slots__ = ("lemmas", "own", "lines")

    def __init__(self, lemmas, own):
        self.lemmas, self.own, self.lines = lemmas, own, {}


class Uses:
    """Every use the walk met, in the order met: its file's number, its type (a phrase's spelling; -1: a use counted
    through a rare compound, never spelled), its word's number."""

    def __init__(self, np):
        self.np, self._parts, self._unusual = np, [], {}

    def add(self, files, types, words):
        self._parts.append((files.astype(self.np.int32), types.astype(self.np.int32), words.astype(self.np.int32)))

    def close(self, n_words):
        """The uses put by word, each word's in the order met -> the words met, in the order first met (numbers).
        Afterwards: `files` / `types` / `word` hold every use so, `at[w]:at[w + 1]` word w's, `order` its place among
        all the uses as they were met."""
        np = self.np
        parts, self._parts = self._parts, []
        files, types, words = (np.concatenate([p[i] for p in parts]) if parts else np.zeros(0, np.int32)
                               for i in range(3))
        del parts
        self.order = np.argsort(words, kind="stable").astype(np.int32 if len(words) < 1 << 31 else np.int64)
        self.counts = np.bincount(words, minlength=n_words)
        self.at = np.concatenate([[0], np.cumsum(self.counts, dtype=np.int64)])
        self.files, self.types, self.word = files[self.order], types[self.order], words[self.order]
        met = np.flatnonzero(self.counts)
        self.met = met[np.argsort(self.order[self.at[met]])]
        # where each word meets a file: the first of its uses there
        new = np.ones(len(words), bool)
        new[1:] = (self.word[1:] != self.word[:-1]) | (self.files[1:] != self.files[:-1])
        self.heads = np.flatnonzero(new)
        return self.met.tolist()

    def entries(self, factory, spelled, names, series, spoken, tiers, weights):
        """[(word, its entry)], in the order first met: `factory()` filled as the walk's loop fills it. By file number:
        `names`, `series`, `spoken` (bool), `tiers` (0 now, 1 soon, 2 goal) and `weights` (whole numbers), arrays or
        lists; `spelled(type)` -> (spelling, surface)."""
        np, n = self.np, len(self.counts)
        if not len(self.met):
            return []
        word, files = self.word, self.files

        def total(values):
            return np.rint(np.bincount(word, weights=values[files], minlength=n)).astype(np.int64)[self.met].tolist()
        score = total(np.asarray(weights, np.float64))
        spoken = total(np.asarray(spoken, np.float64))
        now, soon, goal = (total((np.asarray(tiers) == t).astype(np.float64)) for t in (0, 1, 2))
        heads = self.heads
        in_file, met_at = files[heads], np.searchsorted(heads, self.at)
        from_, to = met_at[:-1][self.met].tolist(), met_at[1:][self.met].tolist()
        file_names = list(map(names.__getitem__, in_file.tolist()))
        file_series = list(map(series.__getitem__, in_file.tolist()))
        first_file = files[self.at[self.met]].tolist()
        out, entry_of = [], [None] * n
        for i, w in enumerate(self.met.tolist()):
            entry = factory()
            a, b = from_[i], to[i]
            entry["score"], entry["total_count"] = score[i], now[i] + soon[i] + goal[i]
            entry["sources"].update(file_names[a:b])
            entry["high_count"], entry["low_count"], entry["goal_count"] = now[i], soon[i], goal[i]
            entry["min_seq"], entry["spoken_count"] = first_file[i], spoken[i]
            entry["series"].update(file_series[a:b])
            entry_of[w] = entry
            out.append((w, entry))
        # the spellings: a word's types in the order first met, the last one met its surface
        place = np.flatnonzero(self.types >= 0)
        types = self.types[place]
        kinds, back = np.unique(types, return_inverse=True)
        first, last = np.empty(len(kinds), np.int64), np.empty(len(kinds), np.int64)
        first[back[::-1]] = place[::-1]
        last[back] = place
        uses = np.bincount(back, minlength=len(kinds))
        by_first = np.argsort(first)
        held, latest = -1, -1
        for t, w, k, z in zip(kinds[by_first].tolist(), word[first[by_first]].tolist(), uses[by_first].tolist(),
                              last[by_first].tolist()):
            if w != held:
                held, latest, entry = w, -1, entry_of[w]
                orths, surfaces = entry["orths"], entry["surfaces"]
            orth, surface = spelled(t)
            orths[orth] = orths.get(orth, 0) + k
            surfaces[surface] = surfaces.get(surface, 0) + k
            if z > latest:
                latest, entry["surface"] = z, surface
        return out

    def per_file(self, keep, n_files):
        """[(words, uses)] by file number (0: none), for the words of `keep` (a bool a word): a file's words in the order
        first met there, as two lists."""
        np, heads = self.np, self.heads
        counts = np.diff(np.append(heads, len(self.files)))
        kept = keep[self.word[heads]]
        heads, counts = heads[kept], counts[kept]
        by_place = np.argsort(self.order[heads])
        heads, counts = heads[by_place], counts[by_place]
        words, uses = self.word[heads].tolist(), counts.tolist()
        ends = np.searchsorted(self.files[heads], np.arange(n_files + 1, dtype=np.int64), side="right").tolist()
        return [(words[a:b], uses[a:b]) for a, b in zip([0] + ends[:-1], ends)]

    def met_as(self, word, file, spelled):
        """The spellings `word` was met in in a file, as the plan file's records hold them (`analyzer._plan_file`): one
        (spelling, surface), or [{spelling: None, …}, {surface: None, …}] in the order met — None where they are
        simply the one it was first met in anywhere, or it was met there only inside rare compounds."""
        files = self._unusual.get(word)
        if files is None:               # (the plan asks a word of every file it is in: read once)
            a, b = int(self.at[word]), int(self.at[word + 1])
            files, first = {}, None
            for f, t in zip(self.files[a:b].tolist(), self.types[a:b].tolist()):
                if t >= 0:
                    if first is None:
                        first = t
                    files.setdefault(f, {})[t] = None
            files = self._unusual[word] = {f: list(types) for f, types in files.items()
                                           if len(types) > 1 or first not in types}
        types = files.get(file)
        if types is None:
            return None
        if len(types) == 1:
            return spelled(types[0])
        pairs = [spelled(t) for t in types]
        return [dict.fromkeys(o for o, _s in pairs), dict.fromkeys(s for _o, s in pairs)]


class Unusual:
    """A file's unusual spellings (`analyzer._unusual_spellings`), looked up when the plan asks for one: only a word
    whose spellings tie is asked of."""
    __slots__ = ("uses", "file", "number", "spelled")

    def __init__(self, uses, file, number, spelled):
        self.uses, self.file, self.number, self.spelled = uses, file, number, spelled

    def get(self, key):
        number = self.number(key)
        return None if number is None else self.uses.met_as(number, self.file, self.spelled)


class FilesRead:
    """The progressive list's files (`plan_rules.progressive_pass`) on the walk's arrays: each file's words not known
    before any file, kept as numbers, so a round of the pass asks only what a file adds. `read` is given the files once;
    `rounds` runs the pass over them, as often as it is asked."""

    def __init__(self, walk, known, plan_index, plan_lemmas):
        """`known`: a bool a word, known before any file (or never offered) · `plan_index` {key: its row in the plan},
        `plan_lemmas` those rows' lemmas."""
        np, keys = walk.np, walk.keys
        self.np, self.walk, self.known, self.files = np, walk, known, None
        lemma_of = self.lemma_of = {}
        self.lemma = np.fromiter((lemma_of.setdefault(key[0], len(lemma_of)) for key in keys), np.int64, len(keys))
        # a word's row in the plan, -1: none, -2: none, but known once a row of its lemma is
        self.row = np.fromiter((plan_index.get(key, -2) if key[0] in plan_lemmas else -1
                                for key in keys), np.int64, len(keys))

    def read(self, files):
        """Every file at once, in the order. `files`: (its words and their uses (`FileResult.first`), `pieces` / `bound`
        {key: uses that are pieces of another word, uses a phrase took} or None, `credits` / `phrases` [(key, uses)]).
        -> the plan's record of each — (Total Count, the baseline known, [row, uses, …], {row: uses a phrase took},
        {lemma: uses}) — and how many words it adds."""
        np, keys, n = self.np, self.walk.keys, len(files)
        none = np.zeros(0, np.int64)
        kids = np.concatenate([held[0] for held, *_rest in files] or [none])
        uses = np.concatenate([held[1] for held, *_rest in files] or [none]).astype(np.int64)
        # (64 bits said out loud here and below: numpy 1 makes an arange of 32 on Windows, and `<< 32` empties it)
        of_file = np.repeat(np.arange(n, dtype=np.int64),
                            np.fromiter((len(held[0]) for held, *_rest in files), np.int64, n))

        def by_file(values, of):
            return np.rint(np.bincount(of, weights=values, minlength=n)).astype(np.int64)
        totals, new = by_file(uses, of_file), ~self.known[kids]
        baselines = totals - by_file(uses[new], of_file[new])
        kids, uses, of_file = kids[new], uses[new], of_file[new]
        at, count = self._found([pieces for _held, pieces, *_rest in files], kids, of_file)
        if len(at):
            baselines += by_file(count, of_file[at])
            uses[at] -= count
            left = uses > 0
            kids, uses, of_file = kids[left], uses[left], of_file[left]
        rows = self.row[kids]
        free, given = np.ones(len(kids), bool), [{} for _ in range(n)]
        at, count = self._found([bound for _held, _pieces, bound, *_rest in files], kids, of_file)
        if len(at):
            free[at] = count < uses[at]         # (met here only inside its phrase: no new word)
            on = rows[at] >= 0
            for f, row, taken in zip(of_file[at[on]].tolist(), rows[at[on]].tolist(), count[on].tolist()):
                given[f][row] = taken
        siblings, beside = [{} for _ in range(n)], np.flatnonzero(rows == -2)
        for f, k, count in zip(of_file[beside].tolist(), kids[beside].tolist(), uses[beside].tolist()):
            lemma, held = keys[k][0], siblings[f]
            held[lemma] = held.get(lemma, 0) + count
        listed = np.flatnonzero(rows >= 0)
        ends = np.arange(n + 1, dtype=np.int64)
        token_ends = (2 * np.searchsorted(of_file[listed], ends)).tolist()
        self.ends = np.searchsorted(of_file, ends).tolist()
        self.kids, self.uses, self.of_file, self.free = kids, uses, of_file, free
        self.more = []                  # what the credits and the phrases say: (file, key, is it a phrase's)
        for at, (_held, _pieces, _bound, credits, phrases) in enumerate(files):
            self.more += [(at, key, False) for key, _n in credits]
            self.more += [(at, key, True) for key, _n in phrases]
        self.files = list(zip(totals.tolist(), baselines.tolist(), (f[3] for f in files), (f[4] for f in files)))
        rows, uses = rows[listed], uses[listed]
        out = []
        for f, (total, baseline, _credits, _phrases) in enumerate(self.files):
            x, y = token_ends[f] // 2, token_ends[f + 1] // 2
            tokens = np.empty(2 * (y - x), np.int64)
            tokens[::2], tokens[1::2] = rows[x:y], uses[x:y]
            out.append(((total, baseline, tokens.tolist(), given[f], siblings[f]), self.ends[f + 1] - self.ends[f]))
        return out

    def _found(self, held, kids, of_file):
        """(places, uses): where each word of `held` (a file's {key: uses}, or None) stands in that file, in order;
        one that isn't there is left out."""
        np, number = self.np, self.walk._kids
        asked = [(f << 32 | number[key], n) for f, uses in enumerate(held) if uses for key, n in uses.items()]
        if not asked:
            return np.zeros(0, np.int64), np.zeros(0, np.int64)
        asked.sort()
        codes, counts = np.array(asked, np.int64).T
        some = np.zeros(len(self.walk.keys), bool)      # (few words are ever asked of: only their places are looked at)
        some[codes & _LOW] = True
        at = np.flatnonzero(some[kids])
        here = of_file[at] << 32 | kids[at]
        place = np.minimum(np.searchsorted(codes, here), len(codes) - 1)
        hit = codes[place] == here
        return at[hit], counts[place[hit]]

    def rounds(self, known, lemmas, listed, rank):
        """`plan_rules.progressive_pass` over the files, its answer: `known` / `lemmas` the learner's own (not changed),
        `listed` the keys on the list, `rank` {key: its rank}. A listed word is new in the first file that uses it (its
        lemma: a word learned teaches its other readings), so each lemma's first file says it all: no file is walked
        for what the files before it taught."""
        np, keys, number, n = self.np, self.walk.keys, self.walk._kids, len(self.files)
        lemma_of, kids, uses, free, of_file = self.lemma_of, self.kids, self.uses, self.free, self.of_file
        lemma, more, ends = self.lemma[kids], self.more, self.ends
        keep = np.zeros(len(keys), bool)
        keep[[number[key] for key in listed if key in number]] = True
        can = np.flatnonzero(keep[kids] & free)
        first = np.full(len(lemma_of), n, np.int64)
        first[lemma[can[::-1]]] = of_file[can[::-1]]        # (backwards: the first file is the one left)
        # a rare compound's part is new while its lemma is; a set phrase while it is itself (and teaches its word's)
        first_of, first_phrase = {}, {}
        for at, key, phrase in more:
            if key in listed and key not in known and (phrase or key[0] not in lemmas):
                if key[0] not in first_of:
                    first_of[key[0]] = at
                if phrase and key not in first_phrase:
                    first_phrase[key] = at
        for word, at in first_of.items():
            i = lemma_of.get(word)
            if i is not None:
                first[i] = first_of[word] = min(int(first[i]), at)
        rowed = {(key, at) for at, key, phrase in more if not phrase} if first_phrase else ()
        for key, at in first_phrase.items():        # (a phrase that is a word of its own too: known with that word)
            begun = first_of[key[0]]
            if begun < at and ((key, begun) in rowed or (
                    key in number and (of_file[can[kids[can] == number[key]]] == begun).any())):
                first_phrase[key] = begun
        taught = first[lemma]
        learned = np.bincount(of_file, weights=np.where(taught < of_file, uses, 0), minlength=n).tolist()
        new = can[taught[can] == of_file[can]]
        new_at = np.searchsorted(new, ends).tolist()
        new_keys, new_uses = list(map(keys.__getitem__, kids[new].tolist())), uses[new].tolist()
        out = []
        for at, (total, baseline, credits, phrases) in enumerate(self.files):
            x, y = new_at[at], new_at[at + 1]
            unknown, credited = dict(zip(new_keys[x:y], new_uses[x:y])), {}
            for key, count in credits:
                if first_of.get(key[0]) == at and key in listed and key not in known and key[0] not in lemmas:
                    credited[key] = credited.get(key, 0) + count
                    unknown[key] = unknown.get(key, 0) + count
            for key, count in phrases:
                if first_phrase.get(key) == at:
                    credited[key] = credited.get(key, 0) + count
                    unknown[key] = unknown.get(key, 0) + count
            rows = []
            if unknown:
                current = baseline + int(learned[at])
                for key in sorted(unknown, key=rank.__getitem__, reverse=True):     # (equal ranks keep the order met)
                    start = (current / total * 100) if total > 0 else 0
                    count = unknown[key]
                    current += count - credited.get(key, 0)
                    end = (current / total * 100) if total > 0 else 0
                    rows.append((key, count, current, round(start, 2), round(end, 2)))
            out.append((rows, round((baseline / total * 100) if total > 0 else 0, 2), total))
        return out
