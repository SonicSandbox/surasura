"""An update of the last full walk (GEN-DELTA; behind SURASURA_WALK_UPDATE, off): after a few words were learned, only
the lines that read otherwise now are walked, by the analyzer's own walk (`main()`'s `_walk_files`), and everything
after the walk goes on as in any Generate.

It holds no rule about words. The walk is asked twice, as the learner was and as the learner is: a word whose answer
(`_answer`: all the walk asks about it) moved has every line of its walked by both. What the two agree on is left as
the full walk made it; what they don't is taken out whole, or replaced whole, and only where the walk of then finds
exactly what was kept — so what it missed or can't explain is seen, never added up: then those words' lines and files
are walked whole, and failing that `None`: the full walk. Kept by a full walk alone and always compared with it, so no
error can grow from update to update.

The kept state (`results/walk_kept.bin`, marshal) is this engine's and these files' and settings' (`Keeper.signature`:
the run signature's parts but what is known); another's, a damaged or a missing one: the full walk. It can be deleted
at any time.
"""
import hashlib
import json
import marshal
import os
from collections import Counter

KEPT_FILE = "walk_kept.bin"
ROUNDS = 3                      # the lines whose answers moved, then twice what the walks don't agree on
MOST = 0.35                     # uses of the words to walk, a sentence of the library: over it a full walk costs less
_KNOWN = ("known", "lists", "reference", "auto_band")       # the signature's parts the walk is asked about, or never reads
_CACHES = ("file_credit_cache", "file_phrase_cache", "file_bound_cache", "file_piece_cache")


def _dict(value):
    return dict(value) if isinstance(value, Counter) else value         # (marshal takes no Counter)


def _plain(entries):
    """Entries as they are compared and kept: without the walk's own notes."""
    return {key: {name: _dict(value) for name, value in entry.items() if name[0] != "_"}
            for key, entry in entries.items()}


class Keeper:
    def __init__(self, results_dir, parts, more):
        self.path = os.path.join(results_dir, KEPT_FILE)
        held = {name: part for name, part in (parts or {}).items() if name not in _KNOWN}
        self.signature = parts and hashlib.sha256(json.dumps([held, more], default=str).encode()).hexdigest()
        self.said = None        # why there was no update

    # ---- kept by a full walk -------------------------------------------------------------------------------- #
    def keep(self, knows, made, found_files):
        """What the full walk made, before anything after it changes it. Never fails the run."""
        try:
            if made["_cores"] is not None:
                made["_cores"].settle(made["_table"])       # (every line's numbers in)
            paths = [found[0] for found in found_files]
            kids, counts = zip(*(made["file_id_cache"][path] for path in paths))
            grammar = made["_grammar"]
            grammar._pack()
            np = made["_walk"].np
            state = {
                "signature": self.signature, "knows": [set(known) for known in knows], "keys": made["_walk"].keys,
                "sizes": [len(k) for k in kids], "kids": np.concatenate(kids).astype(np.int32).tobytes(),
                "counts": np.concatenate(counts).astype(np.int32).tobytes(), "table": made["_table"].kept(),
                "clear": [grammar.files, b"".join(grammar.chunks)],
                "files": [[*made["file_facts"][path][:5], self._file(made, f, path)] for f, path in enumerate(paths)]}
            for name in ("word_stats", "phrase_stats"):
                state[name] = _plain(made[name])
                state[name + "_at"] = [entry["_at"] for entry in made[name].values()]
            raw = marshal.dumps(state)
            tmp = f"{self.path}.{os.getpid()}.tmp"
            with open(tmp, "wb") as f:
                f.write(hashlib.sha256(raw).digest() + raw)
            os.replace(tmp, self.path)
            print(f"Walk kept for an update ({len(raw):,} bytes).")
        except Exception as e:
            print(f"Warning: the walk couldn't be kept for an update ({e}).")

    @staticmethod
    def _file(made, f, path):
        """A file's records of its words, each {word or phrase: what the walk counted}."""
        return [{key: _dict(value) for key, value in (part or {}).items()} for part in (*made["plan_files"][f][:3], *(made[name].get(path) for name in _CACHES),
                                        made["file_facts"][path][5])]

    # ---- asked of it ---------------------------------------------------------------------------------------- #
    def update(self, knows, walk_files, found_files, phrases_found):
        """What a full walk would have made, or None (`said`: why)."""
        every = dict(phrases_found)
        try:
            made = self._update(knows, walk_files, found_files, phrases_found)
        except Exception as e:
            made, self.said = None, f"{type(e).__name__}: {e}"
        if not made:
            phrases_found.update(every)         # (the walks took theirs: the full walk finds them all)
        print("Walk updated." if made else f"Walk in full: {self.said}.")
        return made

    def _read(self):
        with open(self.path, "rb") as f:
            digest, raw = f.read(32), f.read()
        if hashlib.sha256(raw).digest() != digest:
            raise ValueError("the kept walk is damaged")
        return marshal.loads(raw)

    def _update(self, knows, walk_files, found_files, phrases_found):
        if not self.signature or not os.path.exists(self.path):
            self.said = "none kept"
            return None
        kept = self._read()
        if kept["signature"] != self.signature:
            self.said = "the files or settings changed"
            return None
        if len(phrases_found) != len(found_files):
            self.said = "the set phrases aren't all found"
            return None
        found_phrases, asked, whole = dict(phrases_found), set(), set()
        for _round in range(ROUNDS):
            was = walk_files(*kept["knows"], like=False)
            now = walk_files(*knows, like=was["_walk"])
            np, keys = now["_walk"].np, kept["keys"]
            if not _round:                      # the words and phrases whose answer moved, asked of every one
                moved = {k for k, key in enumerate(keys) if was["_answer"](key) != now["_answer"](key)}
                kids = np.frombuffer(kept["kids"], np.int32)
                counts = np.frombuffer(kept["counts"], np.int32)
                ends = np.cumsum([0] + kept["sizes"])
            else:
                for key in keys:                # (this walk is new: every word's state is read after it)
                    now["_answer"](key)
            for index, entry in kept["phrase_stats"].items():
                spelled = (*entry["orths"], *entry["surfaces"])
                if was["_phrase_answer"](index, spelled) != now["_phrase_answer"](index, spelled):
                    asked.add(index)
            hit = np.zeros(len(keys), bool)
            hit[list(moved | {k for k, key in enumerate(keys) if key in asked})] = True
            on = hit[kids]
            if int(counts[on].sum()) > MOST * sum(file[2] for file in kept["files"]):
                self.said = "too many lines to walk"
                return None
            touched = np.add.reduceat(np.append(on, False), ends[:-1]) * (np.diff(ends) > 0) > 0
            walked = {}                         # file number -> (its sentences read, then, now)
            words = {key for k, key in enumerate(keys) if hit[k]}
            phrases = {index for index in asked if index in kept["phrase_stats"]}
            for f, found in enumerate(found_files):
                path, flat = found[0], found_phrases[found[0]]
                if f in whole:
                    lines = list(range(flat[0]))
                else:
                    lines = set(flat[1][n] for n in range(0, len(flat[1]), 4) if flat[1][n + 3] in phrases) if (
                        phrases and not phrases.isdisjoint(kept["files"][f][5][4])) else set()
                    if touched[f]:
                        read = was["_walk"].file(path, None, slice(None))
                        held = [k for k in np.unique(read.kid).tolist() if was["_walk"].keys[k] in words]
                        lines.update(read.sentences(np.isin(read.kid, held)))
                    if not lines:
                        continue
                    lines = sorted(lines)
                want = set(lines)
                few = [x for n in range(0, len(flat[1]), 4) if flat[1][n] in want for x in flat[1][n:n + 4]]
                parts = [lines]
                for walk in (was, now):
                    phrases_found[path] = (flat[0], few)
                    walk["_read"](f + 1, found, np.array(lines, np.int64))
                    parts.append((*walk["file_facts"][path][:5], *walk["_grammar"].pending.pop()[1:],
                                  self._file({**walk, "plan_files": {f: walk["plan_files"].pop()}}, f, path)))
                walked[f] = parts
            entries = {name: self._entries(kept[name], kept[name + "_at"], was[name], now[name])
                       for name in ("word_stats", "phrase_stats")}
            more = {key for found in entries.values() for key in found[1]}
            again = {f for f, (_lines, then, today) in walked.items()
                     if f not in whole and not self._agree(kept["files"][f][5], then[-1], today[-1])}
            if not more and not again:
                return self._merge(kept, now, walked, whole, entries, found_files, kids, counts, ends)
            asked |= more
            whole |= again
        self.said = f"{len(more)} words and {len(again)} files the walks don't agree on"
        return None

    @staticmethod
    def _entries(kept, at, was, now):
        """(the entries, in the order first met; those that moved but were not all found) — None where any was not."""
        places, was, now_plain = dict(zip(kept, at)), _plain(was), _plain(now)
        moved = [key for key in was.keys() | now_plain.keys() if was.get(key) != now_plain.get(key)]
        more = [key for key in moved if was.get(key) != kept.get(key)]
        if more:
            return None, more
        out = dict(kept)
        for key in moved:
            out.pop(key, None)
            if key in now_plain:
                out[key], places[key] = now_plain[key], now[key]["_at"]
        if any(key in now_plain for key in moved):
            for key, entry in now.items():      # (a sentence walked again: its words in the order met there now)
                if places[key][:2] == entry["_at"][:2]:
                    places[key] = entry["_at"]
            out = {key: out[key] for key in sorted(out, key=places.__getitem__)}
        return out, ()

    @staticmethod
    def _agree(kept, was, now):
        """Did a file's records only lose words, each with all it had here? Else the file is walked whole."""
        return all(now_part.get(key) == n or (key not in now_part and part.get(key) == n)
                   for part, was_part, now_part in zip(kept, was, now) for key, n in was_part.items()) and all(
            now_part.keys() <= was_part.keys() for was_part, now_part in zip(was, now))

    def _merge(self, kept, now, walked, whole, entries, found_files, kids, counts, ends):
        from app import jlpt, sentence_table
        np, files = now["_walk"].np, kept["files"]
        for f, (_lines, then, today) in walked.items():
            facts = files[f]
            facts[:5] = today[:5] if f in whole else [n - a + b for n, a, b in zip(facts[:5], then, today)]
            if f in whole:
                parts = today[-1]
                for n in (1, 2):                # (spellings unlike the first ever met: a walk of some lines knows that
                    parts[n] = {**facts[5][n], **{  # of the words it met whole alone, the ones its two askings differ on)
                        key: parts[n].get(key) for key in then[-1][n].keys() | parts[n].keys()
                        if then[-1][n].get(key) != parts[n].get(key)}}
                    parts[n] = {key: met for key, met in parts[n].items() if met is not None}
                facts[5] = parts
            else:
                for part, was_part, now_part in zip(facts[5], then[-1], today[-1]):
                    for key in was_part.keys() - now_part.keys():
                        del part[key]
        table = sentence_table.Packer.of_kept(kept["table"])
        if walked:
            table.replace(np.sort(np.concatenate([np.array(lines, np.int64) + (f << 32)
                                                  for f, (lines, _then, _today) in walked.items()])), whole, now["_table"])
        grammar = jlpt.ClearLines()
        grammar.files, grammar.chunks = kept["clear"][0], [kept["clear"][1]]
        grammar.replace([(f, lines, today[5], today[6]) for f, (lines, _then, today) in walked.items()])
        now["_walk"].keys[:] = kept["keys"]     # (the kept counts' numbers; a finished file's new words follow)
        now["_walk"].renumber()
        paths = [found[0] for found in found_files]
        made = dict(now, _table=table, _grammar=grammar, word_stats=entries["word_stats"][0],
                    phrase_stats=entries["phrase_stats"][0],
                    plan_files=[(*(file[5][:3]), {}, {}) for file in files],
                    file_facts={path: (*file[:5], file[5][7]) for path, file in zip(paths, files)},
                    file_id_cache={path: (kids[a:b], counts[a:b]) for path, a, b in zip(paths, ends, ends[1:])})
        for n, name in enumerate(_CACHES, 3):
            made[name] = {path: file[5][n] for path, file in zip(paths, files) if file[5][n]}
        for name in ("word_stats", "phrase_stats"):
            for entry in made[name].values():
                entry["orths"], entry["surfaces"] = Counter(entry["orths"]), Counter(entry["surfaces"])
        return made
