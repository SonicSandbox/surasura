"""*Add audio*'s plan, kept as the tests' oracle (lean 2 took it out of `app/connect/add_audio.py`: the write moved to
Card sound in AUDIO-FILL, 3.0.21): the cards Connect made from a book, each placed in its line-up by `add_audio.place`
as *Add audio* placed it. The add-audio suite's `cut` / `place` tests and Card sound's "the same cue *Add audio* would
cut" tests read it.
"""
import os


def plan(anki, steps, lang, epub, mapping):
    """What *Add audio* would do now, read only -> {"title", "lined" (bool), "field", "can" {note id: lineup.Cue},
    "has_audio", "unheard", "gone" [note ids]}."""
    from app.connect import add_audio, library, lineup
    from app.connect import sentence_audio as sa
    field = (mapping.fields or {}).get("audio") if mapping is not None else None
    with steps._open(lang) as store:
        items = add_audio.book_items(store, epub)
        notes = add_audio.made_notes(store, items)
        book = library.book_of(store, epub)
    title = (book or {}).get("title") or os.path.splitext(os.path.basename(epub))[0]
    out = {"title": title, "lined": False, "field": field, "can": {}, "has_audio": [], "unheard": [], "gone": [],
           "items": items}
    lined = steps.lined_up(lang, epub)
    if not lined:
        return out
    out["lined"] = True
    found = add_audio.Book(lineup.cues(lined["lineup"]))      # (indexed once: `place` for every card)
    info = {int(n["noteId"]): n for n in anki.notes(sorted(notes)) or () if isinstance(n, dict) and n.get("noteId")}
    for note_id in sorted(notes):
        note = info.get(note_id)
        if note is None:
            out["gone"].append(note_id)
            continue
        fields = note.get("fields") or {}
        if not field or field not in fields:
            out["unheard"].append(note_id)
            continue
        if sa._why_not(note, field) is not None:
            out["has_audio"].append(note_id)
            continue
        raw = (fields.get(mapping.sentence) or {}).get("value") if mapping.sentence else ""
        sentence = add_audio._text(raw)
        word = add_audio._text((fields.get(mapping.word) or {}).get("value")) or notes[note_id]
        cue = add_audio.place(sentence, add_audio._form(raw, word), found) if sentence and found else None
        if cue is None:
            out["unheard"].append(note_id)
        else:
            out["can"][note_id] = cue
    return out
