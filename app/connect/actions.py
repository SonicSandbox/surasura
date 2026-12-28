"""The window's short writes to Connect's ledger that start work (P4.1), beside `status.mark_seen` and `status.dismiss`.

- `mine_anyway(language, need_id)` (row 4.1.9; G1.3-6, 06-edges E16): *Mine anyway* on a *Needs you* entry that says
  an episode isn't timed to its video — the entry fixed, the item's job queued again with `picked.forced`, so its next
  pick mines it untimed (`runner._fit`: tsubasa isn't asked, no shift; logged *mined anyway: not timed*). The choice
  holds for the pairing it was made on: a pairing changed since (hato re-timed it, a new subtitle) is picked again and
  checked again, as any. On hato's name-only pairings (`verdict: untimed`) the entry carries `feed.UNTIMED_WARNING`.
- `check_again(language, item_id)` (Michi-NT, Mattias #XP44T6): *Check again* on a *Not timed* row or its ⋯ — the
  item's entry fixed (listed or dismissed) and its job queued, so its timing is checked anew: a subtitle you fixed is
  seen (the copy, or the same subtitle re-timed beside its video, `runner.retimed_beside`); still not timed, its entry
  is back in *Needs you*.
- `make_cards(language, gap_id)` (P4.1 WF; IK D-1 lean (a), P2.1-3): *Make their cards* on a *Needs you* gap — the
  gap's episodes queued as Connect's ordinary jobs (kind `mine`, by `user`), never an ask: a word Connect ever made,
  a deleted card's included, is never made again (`library.made_words_for`, N15 / G1.3-4); one mined since, or with a job
  of its own open, is passed by; the gap marked noticed.

- `stop(language, job_id)` (laptop round 8 #47): *Stop* on the episode Connect is making cards for: the press
  recorded at once (`Ledger.ask_stop`) and Connect woken (`kick.wake`). Connect stops the job at its next safe
  point: before its next step, or Anki Miner's batch cancelled within a second, every card it made kept, whole and
  recorded (what reached Anki is found by the job's tag: never half-written, never made twice). The episode then waits
  (`runner.STOPPED_BY_YOU`) until you press *Mine now*; Connect goes on with the next one. Once its cards are being
  filled and ordered (seconds) the job finishes (`stoppable`).

- `speech_model(language, need_id, yes)` (Michi-AB Stage B, AB-Q2 PROVISIONAL): the speech model's one question —
  *Download it* (Anki Miner's own setup downloads it at Connect's next look; then every book paired with its audiobook
  is lined up by itself, and an audiobook's own subtitles are spot-checked) or *Not now* (their cards without sentence
  audio). The answer kept for good (`lineup.set_answer`), the question fixed, every episode it held queued again.
- `setup_finished(language, done)` (AM-DICT): Anki Miner's setup run by Surasura (*Finish its setup*, wherever it was
  pressed) — every episode that waited on it queued again, its line fixed once nothing is left (`done`).
- `book_audiobook(language, need_id)` (Kura-AB2, PROVISIONAL): *Mine without audio* on a book's *Do you have 「…」's
  audiobook?* — kept for that book for good (the ledger's meta), the question fixed, every part it held queued
  again.
- `add_audio(language, need_id, settings)` / `line_up(language, epub, settings)` (Kura-AB3 A2, cut down by
  AUDIO-FILL, 3.0.21: the lead's Q1): a book's *「…」 has its audiobook now. Line them up…?* — not lined up yet: its
  first part's *Mine now* (its job lines the book up); lined up already: its line fixed and *Add sound*
  (`card_sound.press`: real sound now, its Undo `card_sound.press_undo`). The write is Card sound's.

- `first_run_aside(language)` / `first_run_back(language)` (Kantan-B2b; Sonic 2026-11-19: "Nothing mines until the
  yes"): the first run's *Not now* sets aside every job the placement log queued that hasn't started (an older
  version's, queued before the update: `Ledger.set_aside_first_run`), their rows the learner's *Mine* again; its
  *Make cards* queues them again first (`Ledger.back_from_aside`), then logs the top 20. A job part-way stays.

Each runs on the window's worker, one short ledger transaction; the caller kicks Connect after (`kick.kick`). No
ledger → nothing written (the window never makes one). Light: the standard library and the ledger.
"""
import json
import os

from app.connect import ledger as book

LINE_UP_FIRST = "Lining up its audiobook: Needs you says how far"      # (a toast: PROVISIONAL words)
SETUP_NEED = "anki-miner-setup"         # Connect's line for it (`runner._miner_wait_or_needs`: `anki-miner-<kind>`)
LINED_UP = "「{title}」 is lined up with its audiobook: Add sound gives its cards the narrator's voice."


def mine_anyway(language, need_id, path=None):
    """*Mine anyway* -> True when the job was queued again; False (nothing written) when there's no ledger, the entry
    isn't an open *not timed* one of this language, or its item has no open job any more (dropped, finished)."""
    path = path or book.path()
    if not os.path.exists(path):
        return False
    with book.Ledger(path) as ledger, ledger.transaction():
        row = ledger.conn.execute("SELECT item_id, job_id FROM needs WHERE id = ? AND language = ? AND kind = "
                                  "'not-timed' AND fixed_at IS NULL", (need_id, language)).fetchone()
        if row is None or row[0] is None:
            return False
        item_id, job_id = row
        job = ledger.job_by_id(job_id) if job_id is not None else None
        if job is None or job.get("item_id") != item_id or job.get("state") not in book.OPEN:
            job = ledger.job(language, item_id)
        if job is None or job.get("state") not in book.NOT_STARTED:
            return False                # dropped, finished, or past its pick already: nothing of it to force
        picked = ledger.picked(job["id"]) or {}
        picked["forced"] = True
        ledger.set_state(job["id"], "queued", picked=picked)        # its reason and resume step cleared: picks anew
        ledger.conn.execute("UPDATE needs SET fixed_at = ? WHERE id = ?", (book._now(), need_id))
    return True


def check_again(language, item_id, path=None):
    """Michi-NT (Mattias #XP44T6, #7J3960): *Check again* on an episode Connect found not timed to its video (its row,
    or its ⋯) -> True when its job was queued again; False (nothing written) when there's no ledger, the item has no
    open *not timed* entry in this language (listed or dismissed), or no job of it is waiting any more. The entry fixed
    and the job queued (its reason, resume step and timing-check count cleared; the subtitle beside its video looked
    for again, and tsubasa may re-time its copy once more: Michi-NT2), so its next pick checks its timing anew — a subtitle you fixed since is seen; still not timed, a new
    entry counts in *Needs you* (its *Mine anyway*), a dismissed one included. The caller kicks Connect after."""
    path = path or book.path()
    if not os.path.exists(path):
        return False
    with book.Ledger(path) as ledger, ledger.transaction():
        open_ = ledger.conn.execute("SELECT 1 FROM needs WHERE language = ? AND item_id = ? AND kind = 'not-timed' "
                                    "AND fixed_at IS NULL", (language, item_id)).fetchone()
        job = ledger.job(language, item_id)
        if open_ is None or job is None or job.get("state") not in book.NOT_STARTED:
            return False
        picked = ledger.picked(job["id"]) or {}
        for key in ("beside", "copy", "beside_at", "checked"):
            picked.pop(key, None)
        ledger.set_state(job["id"], "queued", picked=picked)       # its reason and resume step cleared: picks anew
        ledger.forget_stop(job["id"])       # your press is your go, as a newer *Mine now* is (a *Stop* it waited by)
        ledger.conn.execute("DELETE FROM meta WHERE key IN (?, ?)",      # runner.FIT_TRY, runner.RETIMED: your
                            (f"fit_try:{int(job['id'])}", f"retimed:{int(job['id'])}"))     # press asks them anew
        ledger.conn.execute("UPDATE needs SET fixed_at = ? WHERE language = ? AND item_id = ? AND kind = 'not-timed' "
                            "AND fixed_at IS NULL", (book._now(), language, item_id))
    return True


def top_up(language, item_ids, path=None, read_list=None, open_store=None, why=None):
    """TOP-UP (3.0.21, Sonic § 114 B; PROVISIONAL words): *Mine the new words* on mined episodes (an episode's ⋯, or
    its show's: every mined episode of it) -> [the item ids queued]; [] when none has a word left to card, or nothing
    could be read (no ledger, no list of this language, no store). Each mined item (`level.mined_items`) gets a
    `level` job of source `level.TOP_UP_PRESS` naming the same words the automatic top-up names (`level.new_words`, one
    rule): its file's listed words no card holds and Connect never made — a word made from any episode or show, a
    deleted card's too, is never named (*Mine again* remakes a deleted card), nor one Anki Miner turned down for that
    episode (`Ledger.declined_all`: so a second press says *Nothing new*) — read against the whole list, carrying the
    press's time, so it goes first and past the cap as any press (`runner.held_by_cap`); a top-up already waiting
    gains the words and the time; an episode with another job open is left to it. The job's pick skips a word any card
    holds by then (the carded set): never a second card, never an existing card touched. The caller kicks Connect.
    `read_list` / `open_store` (tests): the list as `connect_verbs._read_list` and the store as `library.open_store`.
    NOTHING-WHY (§ 58 d ⭐, a tester's report #PZW73B: the bar said only *Nothing new*, and the press left no trace):
    `why` (a dict) gets, for each mined item it names nothing for, `level.not_here`'s (carded, turned) — its words
    carded from another episode ({word: that item}) and those Anki Miner turned down ({(word, reading): its answer});
    every press writes one line to the app's log."""
    from app.connect import level, library
    ids = list(dict.fromkeys(item_ids))
    path = path or book.path()
    if not os.path.exists(path):
        return _top_up_said(language, ids, [], "no ledger: Connect hasn't run")
    if read_list is None:
        from app.cli import connect_verbs
        read_list = connect_verbs._read_list
    read = read_list(language)
    if not read:
        return _top_up_said(language, ids, [], "no list of this language read")
    _signature, listed, file_words = read
    by_lemma = level._by_lemma({(str(w), str(r)) for w, r in listed or ()})
    store = (open_store or library.open_store)(language)
    if store is None:
        return _top_up_said(language, ids, [], "no library store")
    queued, unmined, open_, nothing = [], [], [], {}
    with store, book.Ledger(path) as ledger:
        made = library.made_items_all(store)
        mined = level.mined_items(store, language, ledger)
        declined = ledger.declined_all(language)
        store_id = library.store_id(store)
        asked_at = book.stamp()
        with ledger.transaction():
            for item_id in ids:
                if item_id not in mined:
                    unmined.append(item_id)
                    continue                # its first mining reads the list as it is (*Mine now*)
                item = store.item(item_id)
                words = level.new_words(item, file_words or {}, by_lemma, made, declined.get(item_id, ()))
                if not words:
                    nothing[item_id] = level.not_here(item_id, item, file_words or {}, by_lemma, made,
                                                      declined.get(item_id, ()))
                elif ledger.queue_level(language, item_id, words, source=level.TOP_UP_PRESS, store_id=store_id,
                                        asked_at=asked_at) is not None:
                    queued.append(item_id)
                else:
                    open_.append(item_id)
        # the turned-down words' answers, one read: only Anki Miner's refusals count (a later `has-card` / `undone`:
        # it has, or had, its card — the old line's words)
        answers = ledger.refusals(language, [i for i, (_c, turned) in nothing.items() if turned])
        nothing = {i: (carded, {k: answers[i][k] for k in turned if k in answers.get(i, {})})
                   for i, (carded, turned) in nothing.items()}
    if why is not None:
        why.update(nothing)
    return _top_up_said(language, ids, queued, unmined=unmined, open_=open_, nothing=nothing)


def _top_up_said(language, ids, queued, why="", unmined=(), open_=(), nothing=None):
    """NOTHING-WHY: *Mine the new words*'s one line in the app's log (a report shows what the press did) -> `queued`.
    Words are counted, never named (the log goes out in Send report)."""
    parts = [f"Mine the new words ({language}): {len(ids)} asked, {len(queued)} queued"]
    if why:
        parts.append(f"nothing read: {why}")
    if unmined:
        parts.append(f"{len(unmined)} never mined (Mine now's)")
    if open_:
        parts.append(f"{len(open_)} with a job open")
    if nothing:                         # summed over the items (a show's press: one bounded line)
        answers = {}
        for _carded, turned in nothing.values():
            for answer in turned.values():
                answers[answer] = answers.get(answer, 0) + 1
        said = ", ".join(f"{a} {n}" for a, n in sorted(answers.items()))
        shown = ", ".join(map(str, list(nothing)[:5])) + (", …" if len(nothing) > 5 else "")
        parts.append(f"{len(nothing)} with nothing new (items {shown}): "
                     f"{sum(len(c) for c, _t in nothing.values())} carded from other episodes, "
                     f"{sum(len(t) for _c, t in nothing.values())} turned down" + (f" ({said})" if said else ""))
    try:
        from app.path_utils import write_app_log
        write_app_log("Connect: " + " · ".join(parts))
    except Exception:
        pass
    return queued


SKIPPED_ON, SKIPPED_OWES = "on", "owes"   # Michi-RM3 review r2 N1: what a skip did, for the bar's words


def skip_refused(language, need_id, path=None):
    """Michi-RM3: *Skip this word* on a part whose cards Anki refused for some words (its *Needs you* line, kind
    `mine-refused`) -> SKIPPED_ON when skipped and the part goes on to its fill; SKIPPED_OWES when skipped but the
    part still owes another word (its row's *Try again* tries it) or a try already open holds it; False (nothing
    written) with no ledger, no such open line of this language, no word named, or its job no longer failed. Those words' outcomes become `skipped` (never sent again: in this part, `declined`,
    and in any other for that Anki Miner, `Ledger.skipped_words`); the line fixed; and the part goes on to fill and
    order the cards it did make (waiting at `filling`: Connect's next look, the caller kicks it) — unless a new try of
    the item is open already (one open job an item), which finishes the part without those words."""
    path = path or book.path()
    if not os.path.exists(path):
        return False
    with book.Ledger(path) as ledger, ledger.transaction():
        row = ledger.conn.execute("SELECT item_id, job_id FROM needs WHERE id = ? AND language = ? AND kind = "
                                  "'mine-refused' AND fixed_at IS NULL", (need_id, language)).fetchone()
        if row is None or row[1] is None:
            return False
        item_id, job_id = row
        job = ledger.job_by_id(job_id)
        if job is None or job.get("state") != "failed" or job.get("item_id") != item_id:
            return False
        meta = ledger.conn.execute("SELECT value FROM meta WHERE key = ?", (f"alone:{int(job_id)}",)).fetchone()
        try:
            words = [str(w) for w in (json.loads(meta[0]).get("words") or ())] if meta is not None else []
        except (ValueError, AttributeError):
            words = []
        if not words:
            return False                # nothing Anki refused alone is named: nothing to skip (review B1)
        marks = ",".join("?" * len(words))
        ledger.conn.execute(f"UPDATE outcomes SET outcome = 'skipped' WHERE job_id = ? AND word IN ({marks}) AND "
                            "outcome IN ('uncertain', 'not_attempted')", [job_id] + words)
        picked = (ledger.picked(job_id) or {}).get("words") or ()
        from app.connect.runner import UNSETTLED    # (MEDIA-EXPECTED's `no_media` too: its word is sent again)
        owed = [w for w in picked if (ledger.conn.execute(
            "SELECT outcome FROM outcomes WHERE job_id = ? AND word = ? AND reading = ?",
            (job_id, w.get("word"), w.get("reading"))).fetchone() or [None])[0] in UNSETTLED]
        marks = ",".join("?" * len(book.OPEN))
        answer = SKIPPED_OWES
        if not owed and ledger.conn.execute(f"SELECT 1 FROM jobs WHERE language = ? AND item_id = ? AND state IN "
                                            f"({marks}) AND kind != ?",     # (a press's makes its one word, no more)
                                            (language, item_id) + book.OPEN + (book.SWAP,)).fetchone() is None:
            ledger.set_state(job_id, "waiting", reason=None, resume="filling")   # this part goes on to its fill
            answer = SKIPPED_ON
        # (a word it still owes that Anki never refused alone — a run that timed out —: the part stays failed, its
        # *Try again* tries that word; the skipped ones never again. A try already open finishes it: SKIPPED_OWES too,
        # the row says what it does)
        ledger.conn.execute("UPDATE needs SET fixed_at = ? WHERE id = ?", (book._now(), need_id))
    return answer


def speech_model(language, need_id, yes, path=None):
    """*Download it* (`yes`) / *Not now* -> True when the question was open (answered now); False (nothing written)
    when there's no ledger or no such open question of this language."""
    path = path or book.path()
    if not os.path.exists(path):
        return False
    from app.connect import lineup
    with book.Ledger(path) as ledger, ledger.transaction():
        row = ledger.conn.execute("SELECT 1 FROM needs WHERE id = ? AND language = ? AND kind = 'speech-model' AND "
                                  "fixed_at IS NULL", (need_id, language)).fetchone()
        if row is None:
            return False
        says = {r[0] for r in ledger.conn.execute("SELECT say FROM needs WHERE language = ? AND kind = 'speech-model' "
                                                  "AND fixed_at IS NULL", (language,))}
        lineup.set_answer(yes)
        for job in ledger.jobs(language, states=("waiting",)):      # either wording, asked before or since (B-6)
            if job.get("reason") in says or lineup.asks_speech(job.get("reason")):
                ledger.set_state(job["id"], "queued")      # its reason cleared: picks anew, the answer read then
        ledger.conn.execute("UPDATE needs SET fixed_at = ? WHERE language = ? AND kind = 'speech-model' AND "
                            "fixed_at IS NULL", (book._now(), language))
    return True


def setup_finished(language, done=True, path=None):
    """AM-DICT: Anki Miner's setup ran (`anki_miner_setup.finish_setup_as_job`): the episodes waiting on it are queued
    again (one part-way goes on from its step), so a running Connect tries them at its next kick, never only at its
    next start. `done`: nothing is left, so its line goes too; else the line stays until Connect has asked Anki Miner
    again. -> how many go on (0: nothing waited, no kick needed — the first run's setup never starts Connect early)."""
    path = path or book.path()
    if not os.path.exists(path):
        return 0
    with book.Ledger(path) as ledger, ledger.transaction():
        says = {r[0] for r in ledger.conn.execute("SELECT say FROM needs WHERE language = ? AND kind = ? AND fixed_at "
                                                  "IS NULL", (language, SETUP_NEED))}
        waiting = [j for j in ledger.jobs(language, states=("waiting",)) if says and j.get("reason") in says]
        for job in waiting:
            step = job.get("resume")        # part-way (a batch reached Anki Miner): it goes on from there, never anew
            ledger.set_state(job["id"], "waiting" if step else "queued", resume=step, reason=None)
        if done:
            ledger.fix(language, kinds=(SETUP_NEED,))
    return len(waiting)


def book_audiobook(language, need_id, path=None, answer=None):
    """Kura-AB2 *Mine without audio* on *Do you have 「…」's audiobook?* -> True when the question was open (answered
    now); False (nothing written) when there's no ledger or no such open question of this language. The answer kept
    for the book for good (the ledger's meta, by the key its question was asked with: `runner.BOOK_ASKED` /
    `BOOK_SAID`), the question fixed, every part it held queued again (its pick reads the answer then). *Pick its
    audiobook…* needs nothing here: the pair is the store's, and the next look finds it (`runner._book_answered`)."""
    path = path or book.path()
    if not os.path.exists(path):
        return False
    from app.connect import runner
    with book.Ledger(path) as ledger, ledger.transaction():
        row = ledger.conn.execute("SELECT item_id, say FROM needs WHERE id = ? AND language = ? AND kind = ? AND "
                                  "fixed_at IS NULL", (need_id, language, runner.BOOK_AUDIO_NEED)).fetchone()
        asked = runner._json_or_none(runner._meta(ledger, f"{runner.BOOK_ASKED}{language}:{row[0]}")) \
            if row is not None and row[0] is not None else None
        if not asked or not asked.get("key"):
            return False
        ledger.conn.execute("INSERT OR REPLACE INTO meta (key, value) VALUES (?, ?)",
                            (f"{runner.BOOK_SAID}{language}:{asked['key']}", answer or runner.NO_AUDIOBOOK))
        for job in ledger.jobs(language, states=("waiting",)):
            if job.get("reason") == row[1]:
                ledger.set_state(job["id"], "queued")      # its reason cleared: picks anew, the answer read then
        ledger.conn.execute("UPDATE needs SET fixed_at = ? WHERE id = ?", (book._now(), need_id))
    return True


def first_run_aside(language, path=None):
    """Kantan-B2b: the first run's *Not now* -> how many jobs were set aside (0 with no ledger: nothing written)."""
    path = path or book.path()
    if not os.path.exists(path):
        return 0
    with book.Ledger(path) as ledger:
        return ledger.set_aside_first_run(language)


def first_run_back(language, path=None):
    """Kantan-B2b: the first run's *Make cards* -> how many jobs *Not now* set aside were queued again (0 with no
    ledger: nothing written)."""
    path = path or book.path()
    if not os.path.exists(path):
        return 0
    with book.Ledger(path) as ledger:
        return ledger.back_from_aside(language)


def make_cards(language, gap_id, path=None, store_id=None):
    """*Make their cards* -> how many of the gap's episodes were queued (0: none left to queue — each has an open job
    or was mined); False (nothing written) when there's no ledger, no such gap of this language, or the library's
    identity can't be read. Each episode with no open job of its own and never mined (`has_work`) gets an ordinary `mine` job
    stamped with the library's identity (`store_id`: read from the library, read-only, unless given — a job without
    one is never mined into this library, `runner._job`); the gap marked noticed."""
    path = path or book.path()
    if not os.path.exists(path):
        return False
    store_id = store_id or _store_id(language)
    if not store_id:
        return False
    queued = 0
    with book.Ledger(path) as ledger, ledger.transaction():
        row = ledger.conn.execute("SELECT items FROM gaps WHERE id = ? AND language = ?", (gap_id, language)).fetchone()
        if row is None:
            return False
        items = list(dict.fromkeys(json.loads(row[0] or "[]")))
        if gap_id == ledger.held_back_gap(language):        # MINED-BY-PRESS: the ones its card still names
            items = ledger.held_back(language, items)
        for item_id in items:
            if ledger.queue(language, item_id, "user", None, store_id) is not None:
                queued += 1
        ledger.mark_noticed([gap_id])
    return queued


def stoppable(state, resume=None, progress=None):
    """Can a job in `state` (waiting at `resume`; mining at `progress`) still be stopped (the window offers *Stop* only
    then)? The ledger's one rule (`ledger.stoppable`): until its cards are made — never once their clips are named."""
    return book.stoppable(state, resume, progress)


def stop(language, job_id, path=None):
    """*Stop* -> True when the press was recorded (the job is open, of this language, not yet past mining); False
    (nothing written) otherwise. Wakes a running Connect so it acts within a second or two, not at its next look: a
    program the job waits on is ended within a second (tsubasa's check, Anki Miner's look-ups; laptop round 9 #56) or
    cancelled (Anki Miner's run, its cards so far kept)."""
    path = path or book.path()
    if not os.path.exists(path):
        return False
    with book.Ledger(path) as ledger:
        job = ledger.job_by_id(job_id)
        if job is None or job.get("language") != language or not stoppable(job.get("state"), job.get("resume"),
                                                                           job.get("progress")):
            return False
        if not ledger.ask_stop(job_id):
            return False
    from app.connect import kick
    kick.wake()
    return True


def _store_id(language):
    """The library's identity (`library.store_id`), read-only (`mode=ro`: never made or written), or None."""
    from app.connect import window_link
    conn = window_link._store_ro(language)
    if conn is None:
        return None
    try:
        row = conn.execute("SELECT value FROM meta WHERE key = 'store_id'").fetchone()
        return row[0] if row else None
    except Exception:
        return None
    finally:
        conn.close()


def add_audio(language, need_id, settings, path=None):
    """The book's *Needs you* line's press (`runner.ADD_AUDIO_NEED`) -> `line_up`'s answer for the book the line
    names; once it is lined up, Card sound's *Add sound* (`card_sound.press`) with `"sound": True`. Nothing open
    (fixed, another language's or kind's, no ledger): {"ok": False, "say": None}."""
    from app.connect import runner
    path = path or book.path()
    if not os.path.exists(path):
        return {"ok": False, "say": None}
    with book.Ledger(path) as ledger:
        row = ledger.conn.execute("SELECT item_id FROM needs WHERE id = ? AND language = ? AND kind = ? AND "
                                  "fixed_at IS NULL", (need_id, language, runner.ADD_AUDIO_NEED)).fetchone()
        asked = None
        if row is not None:
            for _key, value in ledger.conn.execute("SELECT key, value FROM meta WHERE key >= ? AND key < ?", (
                    f"{runner.ADD_AUDIO_ASKED}{language}:", f"{runner.ADD_AUDIO_ASKED}{language};")):
                got = runner._json_or_none(value) or {}
                if got.get("item") == row[0]:
                    asked = got
    if not asked or not asked.get("epub"):
        return {"ok": False, "say": None}
    got = line_up(language, asked["epub"], settings, path=path, title=asked.get("title"))
    if got.get("line_up") is not None:          # its line says how that part's job stands from now on (`status._lining`)
        with book.Ledger(path) as ledger, ledger.transaction():
            for key, value in ledger.conn.execute("SELECT key, value FROM meta WHERE key >= ? AND key < ?", (
                    f"{runner.ADD_AUDIO_ASKED}{language}:", f"{runner.ADD_AUDIO_ASKED}{language};")).fetchall():
                rec = runner._json_or_none(value) or {}
                if rec.get("item") == row[0] and rec.get("epub") == asked["epub"]:
                    ledger.conn.execute("UPDATE meta SET value = ? WHERE key = ?", (json.dumps(
                        dict(rec, part=got["line_up"], pressed_at=book._now()), sort_keys=True, ensure_ascii=False), key))
    if not got.get("lined"):
        return got
    from app.connect import card_sound
    return dict(card_sound.press(language, settings), sound=True, title=got["title"])


def line_up(language, epub, settings, path=None, title=None):
    """AUDIO-FILL (the lead's Q1): the book `epub`'s line-up asked for -> not lined up yet and it can be: {"ok": False,
    "line_up": its first part's item (the caller's *Mine now*: its job lines the book up), "title", "say"}; lined up
    already: {"ok": True, "lined": True, "title", "say"} with its line fixed and Card sound's day memo dropped
    (`card_sound.forget`: *Add sound*'s count holds its cards at Connect's next pass); else {"ok": False, "say"}
    (Connect off, nothing to line up). Writes nothing in Anki."""
    from app.connect import card_sound, runner
    from app.connect import undo as undoing
    path = path or book.path()
    title = title or os.path.splitext(os.path.basename(epub))[0]
    if not (settings or {}).get("connect_enabled"):
        return {"ok": False, "say": undoing.PREVIEW_OFF}
    steps = runner.Steps(settings)
    try:
        lined = steps.lined_up(language, epub)
        if lined is None:
            first = steps.first_part(language, epub) if steps.lineable(language, epub) else None
            if first is None:
                return {"ok": False, "say": None}
            return {"ok": False, "line_up": first, "title": title, "say": LINE_UP_FIRST.format(title=title)}
    except (runner.Wait, runner.Needs) as e:    # (the library busy: pressed again later)
        return {"ok": False, "say": getattr(e, "reason", None) or getattr(e, "say", None) or str(e) or None}
    if os.path.exists(path):
        key = runner.book_key(epub, runner_sha(settings, language, epub))
        with book.Ledger(path) as ledger, ledger.transaction():
            asked = runner._json_or_none(runner._meta(ledger, f"{runner.ADD_AUDIO_ASKED}{language}:{key}")) or {}
            if asked.get("item") is not None:
                ledger.conn.execute("UPDATE needs SET fixed_at = ? WHERE language = ? AND kind = ? AND item_id = ? "
                                    "AND fixed_at IS NULL", (book._now(), language, runner.ADD_AUDIO_NEED, asked["item"]))
            card_sound.forget(ledger, language)
    return {"ok": True, "lined": True, "title": title, "say": LINED_UP.format(title=title)}


def runner_sha(settings, language, epub):
    """The EPUB's sha256 as the library holds it (the book's key: a moved book is the same one), or None."""
    from app.connect import runner
    try:
        return runner.Steps(settings).made_before(language, epub)[2]
    except Exception:
        return None
