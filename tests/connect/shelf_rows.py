"""An older build's shelf, planted for the tests of what still reads it (the swap-in, Tidy, Put back, Undo).

Connect no longer shelves (Kyou-SH; lean 2 took `shelf.shelve` out), but a learner's ledger and Anki can still hold
cards an older build set aside. `shelve` writes them as that build did: the rows (each note's mod read first), the
shelf tag, then the suspend, inside Anki's writer and never while you review. `kept` is the older build's
"never shelved again" read: the cards you took off the shelf yourself.
"""
import datetime

from app.connect import shelf


def shelve(anki, ledger, language, chosen, why, run=None):
    if not chosen:
        return None
    run = run or datetime.datetime.now().strftime("shelf-%Y%m%d-%H%M%S-%f")
    with anki.writer("Connect's shelf"):
        if anki.reviewing():
            raise shelf.Reviewing()
        mods = shelf._mods(anki, [c.note_id for c in chosen])
        now = shelf._now()
        with ledger.transaction():
            shelf.ensure(ledger)
            ledger.conn.executemany("INSERT OR REPLACE INTO shelf (card_id, note_id, language, item_id, word, run, "
                                    "why, shelved_at, mod_shelved) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                                    [(c.card_id, c.note_id, language, c.item_id, c.word, run, why, now,
                                      mods.get(c.note_id)) for c in chosen])
        notes, cards = sorted({c.note_id for c in chosen}), [c.card_id for c in chosen]
        if hasattr(anki, "suspend"):            # a test's fake
            anki.add_tag(notes, shelf.SHELF_TAG)
            anki.suspend(cards)
        else:                                   # the live drills' real adapter: Junban's own calls, as the build did
            from modules.junban import ankiconnect
            shelf._taken(ankiconnect.add_tags(anki.url, notes, shelf.SHELF_TAG), "addTags")
            shelf._taken(ankiconnect.suspend(anki.url, cards), "suspend")
    return run


def kept(ledger):
    """The card ids you took off the shelf yourself (put back, or un-suspended in Anki)."""
    return {r[0] for r in ledger.conn.execute(
        f"SELECT DISTINCT card_id FROM shelf WHERE back_by IN ({','.join('?' * len(shelf.YOURS))})", shelf.YOURS)}
