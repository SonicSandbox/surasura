"""Connect's loop against stand-ins (P2.4 rows 2.4.2–2.4.4): `FakeSteps` answers everything `runner.Steps` would ask
of Anki, Anki Miner, the store and the list, from a plan; `FakeAnki` is Anki's notes as a JSON file, so a child
process killed mid-way leaves them where a real Anki would (`python -m tests.connect.fake_steps PLAN.json` runs the
loop once in a child, killed where the plan says).

The words are real Japanese ones (an episode's list words, by item); the titles are synthetic. Never a live Anki.
"""
import json
import os
import sys

from app.connect import level, runner

TAG = "surasura::connect::"
NO_DECK = "Backfill runs for one deck only: choose one in the Backfill window."     # `verbs.BACKFILL_ONE_DECK`
FILL_FAILED = "Nothing was filled: the note changed while Backfill read it."
JUNBAN_NO_DECK = "The automatic reorder runs for one deck only: choose one in the 順 window."    # verbs.JUNBAN_ONE_DECK
READ_ONLY = "Surasura's library can't be written just now, so Connect can't record the cards it made."
# AnkiConnect's answer when Anki's own field check refuses a note (`refuse_words`)
REFUSED_SAID = "AnkiConnect error in 'addNotes': ['cannot create note for unknown reason']"
MINER_SETUP = "Anki Miner isn't set up for Japanese yet. Open Surasura's Connect settings to finish it."
# Real words, by item: what each episode's pick finds (lemma, reading, its line)
WORDS = {
    1: [("上層部", "ジョウソウブ"), ("一生懸命", "イッショウケンメイ"), ("走り出す", "ハシリダス")],
    2: [("一生懸命", "イッショウケンメイ"), ("気配", "ケハイ"), ("溜め息", "タメイキ")],
    3: [("約束", "ヤクソク"), ("勇気", "ユウキ")],
}


class FakeAnki:
    """Anki's notes: {note id: {"word", "tags"}} in a JSON file (kept across a killed process)."""

    def __init__(self, path):
        self.path = path
        if not os.path.exists(path):
            self._save({"next": 1000, "notes": {}})

    def _load(self):
        with open(self.path, encoding="utf-8") as f:
            return json.load(f)

    def _save(self, data):
        tmp = self.path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False)
        os.replace(tmp, self.path)

    def add(self, word, tag):
        data = self._load()
        note_id = data["next"]
        data["next"] += 1
        data["notes"][str(note_id)] = {"word": word, "tags": [tag]}
        self._save(data)
        return note_id

    def notes(self, tag=None):
        out = {int(k): v for k, v in self._load()["notes"].items()}
        return {k: v for k, v in out.items() if tag is None or tag in v["tags"]}

    def words(self):
        return [n["word"] for n in self.notes().values()]

    def remove(self, note_ids):
        data = self._load()
        for n in note_ids:
            data["notes"].pop(str(n), None)
        self._save(data)


class Killed(SystemExit):
    pass


class FakeSteps:
    """The plan (a dict): `line` {lang: [item ids]} · `queue` {lang: [item ids]} (each queued once, as the inbox
    would) · `words` {item: [(word, reading)]} · `blocked` (a reason, or None) · `verdict` (TIMED / NOT_TIMED) ·
    `videos` {item: path or None} · `profile_at_pick` / `profile_at_mine` · `kill` ("pick" · "fit" · "mine" · "fill" ·
    "order" · "mid-batch:<n>" · "after-mine") · `absent` (a set of "anki-miner" · "backfill" · "junban") · `store_id` ·
    `prepare_error` · `staged` · `store_busy` (the library busy: the top 20 can't be read) · `unknown_status` (a word
    Anki Miner answers with a status it doesn't know: uncertain, no crash, no card) · `refuse_words` (Anki refuses
    those words' notes: a batch holding one fails whole, MINING_FAILED, none made) · `fill_needs` (Backfill asks for
    you) · `pick_error` (an item whose pick raises an unexpected error) · `staged_after_pick` (an update staged once a
    pick has run) · `staged_after` (an update staged once that step ran: "generate") · `generate_after` (P3.3: the
    plan marks a Generate after mining) · `generate_after_error` · `level_after` (level jobs the Generate's new run
    queues) · `moved` (MV-2: {item: the folder its video left}) · `prestudied_only` / `prestudied` [item ids]
    (PRESTUDIED-MINE: the switch, the journey's marks)."""

    def __init__(self, folder, plan=None, child=False):
        self.folder = folder
        self.plan = dict(plan or {})
        self.anki = FakeAnki(os.path.join(folder, "anki.json"))
        self.child = child
        self.log = []
        self.records = []
        self.queued = set()

    def _kill(self, point):
        if self.plan.get("kill") == point:
            if self.child:
                os._exit(9)
            raise Killed(point)

    # --- the run
    def lower_priority(self):
        self.log.append(("lower",))

    def update_staged(self):
        after = self.plan.get("staged_after") or ("pick" if self.plan.get("staged_after_pick") else None)
        return bool(self.plan.get("staged")) or bool(after and any(e[0] == after for e in self.log))

    def settle(self):
        self.log.append(("settle",))

    def enabled(self):
        """`switched_off`: Connect's switch off (from the start, or once the plan's `switch_off_after` step ran)."""
        after = self.plan.get("switch_off_after")
        return not (self.plan.get("switched_off") or (after and any(e[0] == after for e in self.log)))

    def miner_found(self):
        return "anki-miner" not in (self.plan.get("absent") or ())

    def after_write(self, lang):
        self.log.append(("after_write", lang))

    def tag_names(self, lang, note_ids):
        self.log.append(("tag_names", list(note_ids)))
        if self.plan.get("tag_names_wait"):
            raise runner.Wait(runner.ANKI_CLOSED, resume="filling")

    # --- the library
    def consume(self, lang, ledger):
        for item in (self.plan.get("queue") or {}).get(lang, []):
            if (lang, item) not in self.queued:
                self.queued.add((lang, item))
                with ledger.transaction():
                    ledger.queue(lang, item, "user", None, store_id=self.plan.get("queued_store", "store-1"))
        # Kantan-MO: a level job is the new-files kind (`level.NEW_FILES`: an episode mined before its own Generate,
        # given the words it newly lists) — the one a run still makes; `level_old` is one a raise queued before 3.0.18
        for key, source in (("level", level.NEW_FILES), ("level_old", "level")):
            for lang_, item, words in self.plan.get(key) or []:
                if lang_ == lang and (key, item) not in self.queued:
                    self.queued.add((key, item))
                    with ledger.transaction():
                        ledger.queue_level(lang, item, [tuple(w) for w in words], source=source, store_id="store-1")

    def mine_line(self, lang):
        if self.plan.get("store_busy"):
            raise runner.Wait(runner.LIBRARY_BUSY)
        return list((self.plan.get("line") or {}).get(lang, []))

    def store_id(self, lang):
        return self.plan.get("store_id", "store-1")

    def title(self, lang, job):
        return f"Example Show - {job['item_id']:02d}"

    def watched(self, lang, job):
        return job["item_id"] in (self.plan.get("watched") or ())

    def prestudied_only(self, lang):
        """PRESTUDIED-MINE: `prestudied_only` — *Mine only episodes I've pre-studied* on."""
        return self.plan.get("prestudied_only") is True

    def prestudied(self, lang, item_id):
        """PRESTUDIED-MINE: `prestudied` [item ids] — the episodes the journey marked pre-studied."""
        return item_id in (self.plan.get("prestudied") or ())

    def pairing(self, lang, job):
        return (self.plan.get("pairings") or {}).get(str(job["item_id"]))

    def heard(self, lang, job):
        """Hato-SP: `heard` [item ids]: their text another tool made from the audio (`library.heard`)."""
        return job["item_id"] in (self.plan.get("heard") or ())

    def video(self, lang, job):
        videos = self.plan.get("videos") or {}
        return videos.get(str(job["item_id"]), os.path.join(self.folder, f"episode-{job['item_id']}.mkv"))

    def video_moved(self, lang, job):
        """MV-2: `moved` {item: the folder its video left} (none: plain *No video*)."""
        return (self.plan.get("moved") or {}).get(str(job["item_id"]))

    def record(self, lang, job, made, mined_at, batch):
        if self.plan.get("library_busy"):
            raise runner.Wait(runner.LIBRARY_BUSY)
        if self.plan.get("library_read_only"):  # `Steps.record`'s StoreReadOnly
            raise runner.Needs("no-store", READ_ONLY, whole=True)
        self.records.append((job["item_id"], dict(made), mined_at is not None))
        self.log.append(("record", job["item_id"]))

    # --- Anki and its tools
    def blocked(self, lang):
        self.log.append(("blocked", lang))
        return self.plan.get("blocked")

    def generate_waits(self):
        """GEN-YIELD, as `Steps.generate_waits`: the window holds a Generate for Connect's next episode boundary (or one
        runs) — the plan's `generate_waits`, a bool or `waits(steps)` (a test's own clock); without it, a plan that
        blocks on GENERATE_FIRST (a Generate running, as the real look also reads). Not logged: asked before every
        episode."""
        if "generate_waits" not in self.plan:
            return self.plan.get("blocked") == runner.GENERATE_FIRST
        waits = self.plan.get("generate_waits")
        return bool(waits(self) if callable(waits) else waits)

    def gap_line(self):
        """REST-TURN, as `Steps.gap_line`: the line of what the episodes wait for (the plan's `gap_line`)."""
        line = self.plan.get("gap_line", runner.GENERATE_FIRST)
        return line(self) if callable(line) else line

    def prepare(self, lang, ledger):
        self.log.append(("prepare", lang))
        error = self.plan.get("prepare_error")
        if error == "needs":
            raise runner.Needs("known-sync", "Sync once from Surasura's Anki window first.")
        if error:
            raise runner.Wait(error)
        if self.plan.get("generate_after"):         # P3.3: the plan waits for a Generate after mining (F11)
            self.after = set(getattr(self, "after", set())) | {lang}

    def current(self, lang, fresh=False):
        """P3.3: the plan the run mines and orders from, shaped like `replan.Current` (its `generate`, `listed`)."""
        from types import SimpleNamespace
        self.log.append(("current", lang))
        return SimpleNamespace(generate="after" if lang in getattr(self, "after", ()) else "no", reason="known",
                               result=None, listed=None, versions={"order_version": 1, "pins_version": 0})

    def generate_after(self, lang, ledger):
        """F11, as `Steps.generate_after`: once, when `prepare` marked the language; `generate_after_error` "wait" /
        "needs" fails it."""
        if lang not in getattr(self, "after", ()):
            return False
        self.after.discard(lang)
        self.log.append(("generate", lang))
        error = self.plan.get("generate_after_error")
        if error == "needs":
            raise runner.Needs("generate", "Generate didn't finish after Connect made its cards.")
        if error == "crash":
            raise OSError("the Generate's log folder can't be written")
        if error:
            raise runner.Wait(error)
        for lang_, item, words in self.plan.get("level_after") or []:      # the level look on the new run
            self.plan.setdefault("level", []).append((lang_, item, words))
        return True

    def run_dir(self, job):
        return os.path.join(self.folder, "runs", job["tag"])

    def _carded(self):
        return set(self.anki.words())

    def pick(self, lang, job, video):
        self.log.append(("pick", job["item_id"]))
        self._kill("pick")
        if job["item_id"] in (self.plan.get("pick_error") or ()):
            raise KeyError("a pairing row this test broke")
        if self.plan.get("list_unfinished"):    # results/ hold a list with no run stamp: `verbs._finished`'s error
            from app.cli import verbs
            from app.cli.contract import CliError
            raise runner._wait_or_needs(CliError("busy", verbs.UNFINISHED, list="unfinished"), None)
        if job.get("kind") == "level":
            candidates = [tuple(w) for w in job.get("words") or ()]
        else:
            words = self.plan.get("words") or {}
            candidates = [tuple(w) for w in words.get(str(job["item_id"]), WORDS.get(job["item_id"], []))]
        carded = self._carded()
        # `fronts` ({item: {word: front}}, CONNECT-28 s5): the form a word's line there names its card by (`sent`)
        fronts = (self.plan.get("fronts") or {}).get(str(job["item_id"])) or {}
        chosen = [{"word": w, "reading": r, "orth": w, "sent": [fronts.get(w, w)], "line_start": 10.0 + n,
                   "line_end": 12.5 + n,
                   "line_text": f"{w}の台詞", "predicted_class": "word"}
                  for n, (w, r) in enumerate(candidates) if w not in carded]
        return {"words": chosen, "file": f"/library/{job['item_id']}.ja.srt", "subtitle": "/runs/copy.srt",
                "profile": self.plan.get("profile_at_pick", "p1"), "anki_miner": self.plan.get("app", "3.7.0"),
                "absent": "anki-miner" in (self.plan.get("absent") or ())}

    def fit(self, lang, job, pairing, video, subtitle):
        self.log.append(("fit", job["item_id"]))
        self._kill("fit")
        verdict = self.plan.get("verdict", "timed")
        return (verdict, "hato", None if verdict == "timed" else "Not timed to its video, so no cards.",
                float(self.plan.get("offset", 0.0)))

    def mine(self, lang, job, picked, words, attempt):
        self.log.append(("mine", job["item_id"], attempt, [w["word"] for w in words]))
        self._kill("mine")
        if "anki-miner" in (self.plan.get("absent") or ()):
            raise runner.Skip("Anki Miner isn't installed")
        if self.plan.get("miner_busy"):
            raise runner.Wait(runner.ANKI_MINER_OPEN)
        if self.plan.get("miner_setup"):        # Anki Miner not set up for the language (`fields.NeedsYou`, the verb's)
            from app.cli.contract import CliError
            raise runner._wait_or_needs(CliError("needs-you", MINER_SETUP, ask=MINER_SETUP,
                                                 need="anki-miner-setup"), "mining")
        if self.plan.get("profile_at_mine", "p1") != picked.get("profile"):
            self.plan["profile_at_pick"] = self.plan.get("profile_at_mine", "p1")     # a re-pick sees the new one
            raise runner.Repick()
        refuse = set(self.plan.get("refuse_words") or ())
        if refuse & {w["word"] for w in words}:
            # Anki refused one of the batch's notes (AnkiConnect's addNotes error, Anki Miner's MINING_FAILED, not
            # transient): the run failed, its note write uncertain, none of its cards made (Mattias #5)
            return {"outcomes": [_unsure(x) for x in words], "app": "3.11.0", "doubt": True,
                    "anki_said": REFUSED_SAID}
        out = []
        crash = self.plan.get("crash_mid_batch")
        for n, w in enumerate(words):
            hook = self.plan.get("on_word")           # a test's press while the batch runs (#47's Stop)
            if hook is not None:
                hook(n, job)
            if self.plan.get("review_after_all") and n == len(words) - 1:
                # OPEN 40 (mutant M5): a review's cancel landed as the last card was written, its result never read —
                # every card is in Anki, the batch in doubt and paused: read back by tag, nothing left, no failure
                for x in words:
                    self.anki.add(x["word"], TAG + job["tag"])
                return {"outcomes": [_unsure(x) for x in words], "app": self.plan.get("app", "3.7.0"), "doubt": True,
                        "paused": True}
            if self.plan.get("review_at") is not None and n >= self.plan["review_at"]:
                # OPEN 40: a review began in Anki: Anki Miner read its cancel file, the rest wait for the review's end
                rest = [dict(_unsure(x), outcome="not_attempted") for x in words[n:]]
                return {"outcomes": out + rest, "app": self.plan.get("app", "3.7.0"), "doubt": False,
                        "paused": True}
            should_stop = getattr(self, "should_stop", None)
            if should_stop is not None and should_stop():
                # Anki Miner read its cancel file: the words so far are made, the rest never attempted
                rest = [dict(_unsure(x), outcome="not_attempted") for x in words[n:]]
                return {"outcomes": out + rest, "app": self.plan.get("app", "3.7.0"), "doubt": False,
                        "stopped": True}
            if self.plan.get("kill") == f"mid-batch:{n}":
                self._kill(f"mid-batch:{n}")
            if crash is not None and n >= crash:
                self.plan["crash_mid_batch"] = None if not self.plan.get("crash_always") else crash
                return {"outcomes": [_unsure(x) for x in words], "app": "3.7.0", "doubt": True}
            if w["word"] in (self.plan.get("no_definition") or ()):
                out.append(dict(_unsure(w), outcome="no_definition"))     # no dictionary entry: no card (a name)
                continue
            if w["word"] in (self.plan.get("unknown_status") or ()):
                out.append(_unsure(w))      # a status Anki Miner's caller doesn't know: no card, no crash
                continue
            note = self.anki.add(w["word"], TAG + job["tag"])
            out.append({"word": w["word"], "reading": w["reading"], "outcome": "made", "note_id": note,
                        "line_start": w["line_start"], **self._media_row(w["word"])})
        self._kill("after-mine")
        # names_tag_refused: Anki didn't take the names' tag, so every made note comes back tag_pending
        pending = [o["note_id"] for o in out if o["outcome"] == "made"] if self.plan.get("names_tag_refused") else []
        return {"outcomes": out, "app": self.plan.get("app", "3.7.0"), "doubt": False, "tag_pending": pending}

    def by_tag(self, lang, job, picked, words):
        self.log.append(("by_tag", job["item_id"]))
        found = {n["word"]: k for k, n in self.anki.notes(TAG + job["tag"]).items()}
        return [dict(_unsure(w), outcome="made", note_id=found[w["word"]]) if w["word"] in found else _unsure(w)
                for w in words]

    def fill(self, lang, job, note_ids):
        self.log.append(("fill", job["item_id"], list(note_ids)))
        self._kill("fill")
        if self.plan.get("fill_needs"):         # this episode's own fill failed (`verbs.backfill`'s `failed`)
            raise runner.Needs("failed", FILL_FAILED)
        if self.plan.get("fill_no_deck"):       # no Backfill deck: `verbs.backfill`'s error, read as `Steps.fill` does
            from app.cli.contract import CliError
            raise runner._wait_or_needs(CliError("needs-you", NO_DECK, ask="choose a deck in Backfill",
                                                 need="backfill-deck"), "filling")
        if "backfill" in (self.plan.get("absent") or ()):
            raise runner.Skip("backfill absent")

    # --- P2.4 Part B: the cap, the shelf, media names
    def cap(self, lang=None):
        return self.plan.get("cap")

    def waiting_count(self, lang):
        """Connect's waiting cards: the plan's `waiting` (cards made before) + the notes made here − the shelved."""
        return int(self.plan.get("waiting", 0)) + len(self.anki.words()) - int(self.plan.get("shelved", 0))

    def shelve(self, lang, ledger, todo, count, cap):
        self.log.append(("shelve", count, cap, [w["word"] for w in todo]))
        frees = int(self.plan.pop("shelf_frees", 0))       # once a run, as the real shelf
        self.plan["shelved"] = int(self.plan.get("shelved", 0)) + frees
        return frees

    def name_media(self, lang, job, picked, lines):
        self.log.append(("name_media", job["item_id"], len(lines)))

    # --- MEDIA-EXPECTED: `media_missing` {word: [[kinds] a send…]} (Anki Miner's row, a send after the list: none;
    # no key at all: an Anki Miner older than it) · `media_unsure` (Anki didn't store some files) · `expected_media`
    # [kinds] (the job's mapped fields; none by default) · `carried` {word: [kinds]} (the note's
    # fields as `notesInfo` reads them; every expected kind by default) · `drop_wait` (a reason: Anki can't delete now)
    def _media_row(self, word):
        out = {"media_unsure": bool(self.plan.get("media_unsure"))}
        sends = (self.plan.get("media_missing") or {}).get(word)
        if "media_missing" in self.plan:
            sent = self.__dict__.setdefault("_sent", {})
            sent[word] = sent.get(word, 0) + 1
            out["media_missing"] = list(sends[sent[word] - 1]) if sends and sent[word] <= len(sends) else []
        return out

    def media_fields(self, lang, job, picked):
        from app.connect.anki_miner import is_audio     # (an audio episode's picture is its cover: as the real one)
        return {kind: kind.title() for kind in self.plan.get("expected_media") or ()
                if not (kind == "picture" and is_audio(picked.get("video")))}

    def note_media(self, lang, job, picked, ids):
        self.log.append(("note_media", list(ids)))
        carried, notes = self.plan.get("carried") or {}, self.anki.notes()
        return {n: set(carried.get(notes[n]["word"], self.media_fields(lang, job, picked))) for n in ids if n in notes}

    def drop_notes(self, lang, ids):
        self.log.append(("drop_notes", list(ids)))
        if self.plan.get("drop_wait"):
            raise runner.Wait(self.plan["drop_wait"], resume="mining")
        self.anki.remove(ids)

    def order(self, lang, job):
        self.log.append(("order", job["item_id"] if job is not None else None))   # None: F11's follow-up
        self._kill("order")
        if self.plan.get("order_no_deck"):      # 順 has no deck: `verbs.junban`'s error
            from app.cli.contract import CliError
            raise runner._wait_or_needs(CliError("needs-you", JUNBAN_NO_DECK, ask="choose a deck in 順",
                                                 need="junban-deck"), "ordering")
        if self.plan.get("order_deferred"):     # the plan waits for the Generate after mining: 順 not asked
            return runner.DEFERRED
        if "junban" in (self.plan.get("absent") or ()):
            raise runner.Skip("Junban isn't installed")


def _unsure(w):
    return {"word": w["word"], "reading": w["reading"], "outcome": "uncertain", "note_id": None,
            "line_start": w.get("line_start")}


def main(plan_path):
    """A child run: the plan's folder, its ledger, one `runner.run` (killed where the plan says) -> exit 0."""
    with open(plan_path, encoding="utf-8") as f:
        plan = json.load(f)
    from app.connect.ledger import Ledger
    steps = FakeSteps(plan["folder"], plan, child=True)
    with Ledger(os.path.join(plan["folder"], "ledger.sqlite")) as ledger:
        runner.run({}, plan.get("languages", ["ja"]), steps=steps, ledger=ledger, sleep=lambda s: None,
                   looks=plan.get("looks", 1))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1]))
