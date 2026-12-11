"""Coverage % by sentences (COVERAGE-SENT, 3.0.27; Sonic 2026-12-09, the spec: TheForge
`3.0/tracks/engine/work/coverage-scope/SCOPE.md`): *Choose words by › Coverage %* lists words until N % of the
library's sentences hold no new word — COMPREHENSION-1's *Known sentences*, the same count: each counted sentence's
new words are the analyzer's walk's `unique_lrs` (empty = clear), so the number an episode shows and the target agree.

- `Sets`: the walk's sentences with a word left to learn, kept only on a Coverage % Generate (`add`, one call a
  sentence; `end_file` as each file's *Known sentences* are written): one int id per (sentence, word) in an
  `array('i')`, where each sentence ends, where each file's sentences end (CORE C1: one pass, no per-item objects).
- `Cover(sets, ks, keys, phrase, np)`: over the list's rows (`keys` in the list's order, `phrase` their phrase flags;
  `ks` each file's (sentences, clear, one away) in the walk's order), the two ways the learner's order picks:
  - `by_score(target)` — *By leverage* (`study_order` "priority"): the list's own order (Score), cut at the first row
    where `target` % of the sentences are clear (a sentence clears at the row of its last new word: one bincount, one
    prefix sum, CORE N1);
  - `by_episode(target)` — *As I'll meet it* ("content"): episode by episode in study order, each taking its own new
    words, highest Score first, until THAT episode is `target` % clear; the rest wait for later episodes; nothing more
    is learned once the library is at `target` % (the outer stop);
  - `clear_after(n)`: the sentences clear once the list's first `n` rows are known (the move from a word target).
A sentence holding a word no row offers (said once, a word under the floor) never clears; a phrase row clears
nothing (its words are rows of their own). Percent compares are on whole numbers (`clear * 100 >= target * total`).
Pure: numpy is handed in (the analyzer's, loaded by then); nothing is read or written here.
"""
from array import array
from collections import defaultdict, namedtuple
from itertools import count

PRIORITY, CONTENT = "priority", "content"       # `settings_manager.study_order`'s two values

# `rows`: the listed rows' indices, ascending; `clear` / `total`: the library's sentences clear after, and counted;
# `at`: {row: the file it is learned in} (by_episode), else None; `reached`: the target met.
Cut = namedtuple("Cut", "rows clear total at reached")


class Sets:
    """Each counted sentence with a word left to learn, as the walk finds it (one `add`), file by file (`end_file`)."""
    __slots__ = ("ids", "ends", "file_ends", "key_id", "_id", "_ids_of")

    def __init__(self):
        self.ids, self.ends, self.file_ends = array("i"), array("i"), array("i")
        self.key_id = defaultdict(count().__next__)     # (lemma, reading) -> its id, numbered as first met
        self._id = self.key_id.__getitem__
        self._ids_of = None

    def numbered_by(self, packer):
        """The walk's sentence table numbers the keys (`sentence_table.Packer.ids_of`): the sentence's lines, offered
        next with the same set as their co-words, reuse its ids (COVERAGE-SPEED A). Before the first `add`."""
        self.key_id, self._ids_of = packer.key_ids, packer.ids_of

    def add(self, keys):
        self.ids.extend(map(self._id, keys) if self._ids_of is None else self._ids_of(keys))
        self.ends.append(len(self.ids))

    def end_file(self):
        self.file_ends.append(len(self.ends))


class Cover:
    def __init__(self, sets, ks, keys, phrase, np):
        self.np, self.n_rows = np, len(keys)
        self.lines = [k[0] for k in ks]
        self.clear0 = [k[1] for k in ks]
        self.total, self.clear = sum(self.lines), sum(self.clear0)
        never = self.never = len(keys)                   # (past every row: a sentence that never clears)
        own = [never] * len(sets.key_id)
        key_id = sets.key_id
        for row, (key, is_phrase) in enumerate(zip(keys, phrase)):
            if not is_phrase:
                k = key_id.get(key)                     # (.get: never numbers a key the walk didn't meet)
                if k is not None and own[k] == never:
                    own[k] = row
        self.sets = sets
        ids = np.frombuffer(sets.ids, dtype=np.int32) if len(sets.ids) else np.zeros(0, np.int32)
        self.ends = np.frombuffer(sets.ends, dtype=np.int32) if len(sets.ends) else np.zeros(0, np.int32)
        self.starts = np.concatenate(([0], self.ends[:-1])).astype(np.int64)
        self.ranks = np.asarray(own, dtype=np.int64)[ids] if len(own) else np.zeros(0, np.int64)
        # each sentence's last new word in the list's order: it clears with that row
        self.last = (np.maximum.reduceat(self.ranks, self.starts) if len(self.ends)
                     else np.zeros(0, np.int64))
        self._cum = None

    def _cleared(self):
        """`c[n]`: the sentences clear once the first n rows are known, n = 0 … n_rows."""
        if self._cum is None:
            np = self.np
            found = np.bincount(self.last[self.last < self.never], minlength=self.n_rows)
            self._cum = np.concatenate(([0], np.cumsum(found))) + self.clear
        return self._cum

    def clear_after(self, n):
        return int(self._cleared()[min(max(n, 0), self.n_rows)])

    def by_score(self, target):
        """*By leverage*: the first rows, in the list's order, until `target` % of the sentences are clear."""
        c = self._cleared()
        ok = c * 100 >= target * self.total
        n = int(ok.argmax()) if ok.any() else self.n_rows
        return Cut(list(range(n)), int(c[n]), self.total, None, bool(ok[n]))

    def by_episode(self, target):
        """*As I'll meet it*: each episode in study order takes its own new words, highest Score first, until it is
        `target` % clear; the walk ends once the library is (cs_ep.py's b-ep, the oracle)."""
        np, never, total = self.np, self.never, self.total
        lens = (self.ends - self.starts).astype(np.int64)
        n_sent = len(lens)
        pair_sent = np.repeat(np.arange(n_sent), lens)
        good = (self.last < never)[pair_sent]            # the pairs of sentences that can clear
        g_rank, g_sent = self.ranks[good], pair_sent[good]
        order = np.argsort(g_rank, kind="stable")
        by_row = g_sent[order].tolist()                 # each row's sentences, row by row (a CSR inverse)
        row_at = np.searchsorted(g_rank[order], np.arange(self.n_rows + 1)).tolist()
        sent_file = np.repeat(np.arange(len(self.lines)), np.diff(np.concatenate(
            ([0], np.frombuffer(self.sets.file_ends, dtype=np.int32) if len(self.sets.file_ends)
             else np.zeros(0, np.int32))))).tolist()
        file_end = [int(e) for e in self.sets.file_ends]
        rem = lens.tolist()
        clear, lib, lines = list(self.clear0), self.clear, self.lines
        known, at = set(), {}
        s_from = 0
        for f, s_to in enumerate(file_end):
            if lib * 100 >= target * total:
                break                                   # the library's target met: nothing more is learned
            a, b = (int(self.starts[s_from]), int(self.ends[s_to - 1])) if s_to > s_from else (0, 0)
            s_from = s_to
            want = np.unique(self.ranks[a:b][good[a:b]]).tolist()       # Score order inside the episode
            for r in want:
                if r in known:
                    continue
                if clear[f] * 100 >= target * lines[f] or lib * 100 >= target * total:
                    break                               # this episode's target met (or the library's): the rest wait
                known.add(r)
                at[r] = f
                for s in by_row[row_at[r]:row_at[r + 1]]:
                    rem[s] -= 1
                    if rem[s] == 0:
                        clear[sent_file[s]] += 1
                        lib += 1
        return Cut(sorted(known), lib, total, at, lib * 100 >= target * total)
