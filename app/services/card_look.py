"""The card on *How should your card look?* (the Settings revamp, S8; BUILD-PLAN § 1.2 A, Sonic's yes to the newest
card Surasura made with ‹ › over the last five, "it needs to be efficient and optimized").

Qt-free. `read(settings, language)` (a worker) -> up to `LAST` cards, newest first, each a plain dict `place` makes from
one Anki note; `sample(language)` is the shipped card shown with no Anki, no card yet, or under
`SURASURA_NO_ANKI_SYNC` (tagged *sample* by the window).

- **Which notes:** the newest notes Connect made in this language (its ledger's `made` outcomes: one read-only query,
  note ids are Anki's add times, so the biggest is the newest); with none, the newest notes added in the last
  `RECENT_DAYS` days in the mining deck (`junban_deck`, else every deck) that read as this language.
- **Three loopback requests at most** (the ledger's notes' `notesInfo`; `findNotes` + one `notesInfo` only when it has
  none, or Anki holds none of them),
  each with a `TIMEOUT` s limit. Read, never written. Kept for the session (`_KEPT`), never on disk: a second open of
  the chapter asks nothing.
- **Placing fields:** each part of the card from the note's own field names (Lapis, Anki Miner's, the common
  ones; case aside); Backfill's four fills where Backfill would write them (`backfill.mapped_field`, with the
  learner's own field map) when the module is here. A part the note type doesn't have is left out of the drawing.
- **The sentence's pitch colours** (`pitches`: where each stands in the sentence): the furigana field's own spans, and
  — with *every word* chosen under Pitch — those Backfill would add (`_coloured`, its own rule, on `read`'s worker).
"""
import html
import os
import re
import sqlite3
import threading

from app import anki_connect

LAST = 5                    # ‹ › over the last five (Sonic, Q2)
TIMEOUT = 5                 # s, each request
RECENT_DAYS = 30            # a deck's newest notes: added in this many days (findNotes `added:N`)
SCAN = 40                   # notes looked at for the language when the ledger has none

# The parts of a card -> the field names that hold them (lower case), in the order tried
FIELDS = {
    "word": ("expression", "front", "word", "vocab", "vocabulary", "単語", "key", "simplified", "hanzi"),
    "reading": ("expressionreading", "reading", "wordreading", "word reading", "読み", "pinyin"),
    "sentence": ("sentence", "sentencetext", "example", "文"),
    "furigana": ("sentencefurigana",),
    "meaning": ("maindefinition", "glossary", "meaning", "definition", "english", "back"),
    "hint": ("miscinfo",),
    "pitch": ("pitchposition", "pitchpositions"),
    "categories": ("pitchcategories",),
    "patterns": ("patterns", "パターン", "pattern"),
    "examples": ("examplesentences", "例文", "examplesentence", "example sentences", "example sentence"),
}
FILLED = {"furigana": "furigana", "pitch": "pitch", "patterns": "patterns", "examples": "sentence"}   # part -> fill
MARK_TAG = "surasura::"     # 順's marker tags (`touchup.marker_tag`: Surasura::☆ · ⚖ · 文)
MARK_LEAVES = ("☆", "⚖", "文")

SAMPLES = {
    # r7's card (峠), the ratified picture's own content
    "ja": {"word": "峠", "reading": "とうげ", "pitch": "odaka", "language": "ja",
           "sentence": [("今日中", "きょうじゅう", False), ("に", "", False), ("峠", "とうげ", True), ("を", "", False),
                        ("越", "こ", False), ("えないと、", "", False), ("次", "つぎ", False), ("の", "", False),
                        ("町", "まち", False), ("に", "", False), ("着", "つ", False), ("けない。", "", False)],
           # where Backfill's own rule colours that line, shipped data alone (tests/test_card_look.py holds it to it)
           "pitches": [(4, 5, "odaka"), (6, 10, "heiban"), (12, 13, "odaka"), (14, 15, "odaka"), (16, 20, "nakadaka")],
           "meaning": "(mountain) pass; highest point on a mountain road",
           "hint": "山をこえる道の、いちばん高いところ。",
           "patterns": ["〜を 23%　〜に 8%", "〜付近 · この〜", "峠を越す · 峠にさしかかる"],
           "examples": ["峠の茶屋でひと休みしていこう。"], "marks": True},
    "zh": {"word": "书", "reading": "shū", "pitch": None, "language": "zh",
           "sentence": [("我昨天在商店买了一本", "", False), ("书", "", True), ("。", "", False)],
           "meaning": "book; letter; document", "hint": "",
           "patterns": ["本〜 94%", "一本书"], "examples": ["这本书我已经看完了。"], "marks": True},
}

_KEPT = {}                  # (language, address) -> [card]: read once a session
_LOCK = threading.Lock()


def sample(language):
    """The shipped card for `language` (a copy), tagged `sample`."""
    card = dict(SAMPLES.get(language) or SAMPLES["ja"])
    card.update(sample=True, note_id=None)
    return card


def kept(settings, language):
    """The cards read already this session, or None — also while *every word* is chosen and their sentences' colours
    aren't made yet (`read` makes them, with nothing asked of Anki)."""
    with _LOCK:
        cards = _KEPT.get((language, anki_connect.address(settings)))
    return None if cards and _plain(cards, settings, language) else cards


def forget():
    """The session's cards dropped (a test; Anki's profile changed)."""
    with _LOCK:
        _KEPT.clear()


def read(settings, language, ledger_path=None):
    """(A worker.) Up to `LAST` of the learner's newest cards in `language`, placed -> [card] ([] when Anki answered
    with none; None when it can't be read now: closed, refused, or `SURASURA_NO_ANKI_SYNC`). Kept for the session."""
    if os.environ.get("SURASURA_NO_ANKI_SYNC"):
        return None
    url = anki_connect.address(settings)
    with _LOCK:
        cards = _KEPT.get((language, url))
    if cards is not None:
        return _keep(_coloured(cards), language, url) if _plain(cards, settings, language) else cards
    try:
        ids = made_notes(language, ledger_path)
        notes = anki_connect.notes_info(url, ids, timeout=TIMEOUT) if ids else []
        if not notes:
            notes = _deck_notes(settings, language, url)
    except anki_connect.AnkiError:
        return None
    cards = [card for card in (_placed(note, settings, language) for note in notes) if card is not None][:LAST]
    if _plain(cards, settings, language):
        cards = _coloured(cards)
    return _keep(cards, language, url)


def _keep(cards, language, url):
    if cards:                   # (none yet: asked again at the next open, so a card made since shows)
        with _LOCK:
            _KEPT[(language, url)] = cards
    return cards


def _plain(cards, settings, language):
    """Whether `cards` still want the colours Backfill would add to their sentences: *every word* chosen under Pitch
    (Backfill's own reading of the settings), Japanese, not made yet."""
    if language != "ja" or all(card["coloured"] for card in cards):
        return False
    try:
        from modules.junban import backfill
    except ImportError:
        return False
    return backfill._colours(settings)


def _coloured(cards):
    """(A worker.) `cards` with their sentences' colours as Backfill's fill would leave them (`sentence_pitch.colour`,
    with the learner's Kanjium copy where there is one); a card whose note type has no field for them is left as it is."""
    from app import own_dicts
    from modules.junban import sentence_pitch
    try:
        import fugashi
        tagger, copy = fugashi.Tagger(), own_dicts.kanjium()
    except Exception:                   # no dictionary here: the cards as they are, asked no more
        return [dict(card, coloured=True) for card in cards]
    out = []
    for card in cards:
        raw = card["raw"]
        card = dict(card, coloured=True)
        if "furigana" in card["has"]:
            own = sentence_pitch.own_accent(raw["categories"], raw["pitch"], card["reading"] or card["word"])
            card["pitches"] = _pitches(sentence_pitch.colour(raw["furigana"] or raw["sentence"], tagger, copy, own),
                                       card["sentence"])
        out.append(card)
    return out


def _placed(note, settings, language):
    """`place`, a note Anki answered oddly (fields not a mapping, a value not text) skipped, never the whole read."""
    try:
        return place(note, settings, language)
    except (AttributeError, TypeError, ValueError):
        return None


def made_notes(language, ledger_path=None):
    """The newest notes Connect made in `language` (≤ `LAST`), newest first: its ledger read only; [] with none."""
    from app.connect import ledger
    path = ledger_path or ledger.path()
    if not os.path.isfile(path):
        return []
    from pathlib import Path
    try:
        conn = sqlite3.connect(Path(path).as_uri() + "?mode=ro", uri=True, timeout=2.0)
    except sqlite3.Error:
        return []
    try:
        rows = conn.execute("SELECT DISTINCT o.note_id FROM outcomes o JOIN jobs j ON j.id = o.job_id "
                            "WHERE o.outcome = 'made' AND o.note_id IS NOT NULL AND j.language = ? "
                            "ORDER BY o.note_id DESC LIMIT ?", (language, LAST)).fetchall()
        return [int(r[0]) for r in rows]
    except sqlite3.Error:
        return []
    finally:
        conn.close()


def _deck_notes(settings, language, url):
    """No card made by Surasura: the mining deck's newest notes of this language (two requests)."""
    from app.services import setup_wizard
    deck = setup_wizard.junban_deck(settings or {}, language) or ""     # (never the other language's deck)
    query = (f'deck:"{anki_connect.escape_query(deck)}" ' if deck else "") + f"added:{RECENT_DAYS}"
    found = anki_connect.invoke("findNotes", url, timeout=TIMEOUT, query=query)
    ids = sorted((int(n) for n in found or () if str(n).isdigit()), reverse=True)[:SCAN]
    notes = [note for note in (anki_connect.notes_info(url, ids, timeout=TIMEOUT) if ids else []) if isinstance(note, dict)]
    notes.sort(key=lambda note: -int(note["noteId"]) if str(note.get("noteId")).isdigit() else 0)
    return [note for note in notes if _of_language(note, language)][:LAST]


_KANA = re.compile("[ぁ-ゖァ-ヺ]")
_HAN = re.compile("[一-鿿]")


def _of_language(note, language):
    fields = note.get("fields")
    if not isinstance(fields, dict):
        return False
    text = " ".join(str(f.get("value") or "") for f in fields.values() if isinstance(f, dict))
    return bool(_KANA.search(text)) if language == "ja" else bool(_HAN.search(text)) and not _KANA.search(text)


# --- placing a note's fields --------------------------------------------------------------------------------------- #
_TAG = re.compile(r"<[^<>]*>")
_SOUND = re.compile(r"\[sound:[^\]]*\]")
_BREAK = re.compile(r"<\s*(br|/li|/div|/p|/ol|/ul)\s*/?>", re.I)
_RUBY = re.compile(r" ?([^ \[\]]+?)\[([^\]]*)\]")      # Anki's furigana: 漢字[かんじ], a space before each kanji group


def text_of(value):
    """A field's HTML as plain lines (breaks kept as new lines, sounds and tags dropped, entities read)."""
    value = _SOUND.sub("", str(value or ""))
    value = _BREAK.sub("\n", value)
    value = html.unescape(_TAG.sub("", value))
    return "\n".join(line.strip() for line in value.splitlines() if line.strip())


def _field_names(note):
    fields = note.get("fields") or {}
    return {str(name).lower(): (str(name), str((f or {}).get("value") or "")) for name, f in fields.items()}


def _fills_map(note, settings):
    """{part: field name} for Backfill's parts as Backfill maps them (the learner's own field map) — {} without the
    module."""
    try:
        from modules.junban import backfill
    except ImportError:
        return {}
    names = list((note.get("fields") or {}).keys())
    model = str(note.get("modelName") or "")
    saved = backfill._field_map(settings)
    out = {}
    for part, key in FILLED.items():
        fill = next((f for f in backfill.FILLS if f.key == key), None)
        if fill is not None:
            found = backfill.mapped_field(fill, model, names, saved)
            if found:
                out[part] = found
    return out


def _field(note, part, mapped):
    names = _field_names(note)
    if part in mapped and mapped[part].lower() in names:
        return names[mapped[part].lower()][1]
    for name in FIELDS[part]:
        if name in names:
            return names[name][1]
    return None


def _has_field(note, part, mapped):
    return _field(note, part, mapped) is not None


# A word's pitch colour in SentenceFurigana: the add-on AJT Japanese's span, Backfill's too (`sentence_pitch.STYLES`)
_PITCH_SPAN = re.compile(r'<span\b[^<>]*\bajt__word_info\b[^<>]*\bstyle="color:\s*([#\w]+);?"[^<>]*>([^<]*)</span>', re.I)
_PITCH_OF = {"#3366cc": "heiban", "red": "atamadaka", "#eb8500": "nakadaka", "green": "odaka", "purple": "kifuku"}
_KINDS = tuple(_PITCH_OF.values())
_OPENS, _CLOSE = "".join(chr(0xE000 + i) for i in range(len(_KINDS))), chr(0xE00F)      # (private-use characters)


def marked(value):
    """`value` with each pitch-coloured span as marks around its text, which `unmarked` reads once the markup is gone."""
    def marks(m):
        kind = _PITCH_OF.get(m.group(1).lower())
        return f"{_OPENS[_KINDS.index(kind)]}{m.group(2)}{_CLOSE}" if kind else m.group(2)
    return _PITCH_SPAN.sub(marks, str(value or ""))


def unmarked(text):
    """`text` without `marked`'s marks -> (the text, [(start, end, pattern)] in it)."""
    out, runs, start, kind = [], [], 0, None
    for ch in text:
        if ch in _OPENS:
            start, kind = len(out), _KINDS[_OPENS.index(ch)]
        elif ch == _CLOSE:
            if kind and len(out) > start:
                runs.append((start, len(out), kind))
            kind = None
        else:
            out.append(ch)
    return "".join(out), runs


def _pitches(furigana, parts):
    """The colours the furigana field holds, by their place in the card's sentence `parts` ([] when the two aren't the
    same line)."""
    text, runs = unmarked("".join(t for t, _r in _ruby_parts(text_of(marked(furigana)).replace("\n", ""))))
    return runs if text == "".join(t for t, _r, _w in parts) else []


def sentence_parts(sentence_html, furigana, word):
    """The card's sentence as [(text, reading, is the word)]: readings from the furigana field when it has them (Anki's
    漢字[かんじ]), the word from `<b>` in the sentence, else its first plain match."""
    bold = re.search(r"<b>(.*?)</b>", str(sentence_html or ""), re.S)
    target = text_of(bold.group(1)) if bold else (word or "")
    source = text_of(furigana) if furigana and "[" in str(furigana) else text_of(sentence_html)
    return _mark_word(_ruby_parts(source.replace("\n", "")), target)


def _ruby_parts(source):
    """A line in Anki's furigana -> [(text, its reading or "")]."""
    parts, at = [], 0
    for m in _RUBY.finditer(source):
        if m.start() > at:
            parts.append((source[at:m.start()].strip(" "), ""))
        parts.append((m.group(1), m.group(2)))
        at = m.end()
    if at < len(source):
        parts.append((source[at:], ""))
    return [(text, ruby) for text, ruby in parts if text]


def _mark_word(parts, target):
    """`parts` with the word's pieces flagged: the first run of pieces whose text makes `target`, or holds it (split)."""
    if not target:
        return [(t, r, False) for t, r in parts]
    joined = "".join(t for t, _r in parts)
    start = joined.find(target)
    if start < 0:                   # a verb or adjective said in another form (蠢く → 蠢いて): its stem
        stem = target.rstrip("".join(chr(c) for c in range(0x3041, 0x3097)))
        start = joined.find(stem) if stem and stem != target else -1
        target = stem
    if start < 0:
        return [(t, r, False) for t, r in parts]
    end, out, at = start + len(target), [], 0
    for text, ruby in parts:
        lo, hi = at, at + len(text)
        at = hi
        if hi <= start or lo >= end:
            out.append((text, ruby, False))
        elif ruby or (lo >= start and hi <= end):
            out.append((text, ruby, True))          # a reading's piece is never cut: it goes whole
        else:
            a, b = max(start, lo) - lo, min(end, hi) - lo
            for piece, flag in ((text[:a], False), (text[a:b], True), (text[b:], False)):
                if piece:
                    out.append((piece, "", flag))
    return out


_SMALL = set("ゃゅょぁぃぅぇぉゎャュョァィゥェォヮ")


def morae(reading):
    return sum(1 for ch in str(reading or "") if (_KANA.match(ch) or ch == "ー") and ch not in _SMALL)


def pitch_kind(position, reading):
    """heiban · atamadaka · nakadaka · odaka from a pitch position (its first number) and the reading; None unknown."""
    m = re.search(r"\d+", text_of(position))
    if not m:
        return None
    n, count = int(m.group()), morae(reading)
    if n == 0:
        return "heiban"
    if n == 1:
        return "atamadaka"
    if count and n >= count:
        return "odaka"
    return "nakadaka"


_TAGGED = re.compile(r"^(〘[^〙]*〙|（[^）]*）|\([^)]*\)|\s)+")


def _meaning(value, word, reading):
    """The definition's first line that says something: a dictionary's headword line (the word, its reading, 【word】)
    and its bare tags (〘adv〙, （自五）) passed over, a line's leading tags dropped."""
    for line in text_of(value or "").split("\n"):
        if not line or line in (word, reading) or f"【{word}】" in line:
            continue
        line = _TAGGED.sub("", line).strip()
        if line:
            return line[:160]
    return ""


def _lines(value, n):
    return [line for line in text_of(value or "").split("\n") if line][:n]


def place(note, settings, language):
    """One note as the picture's card -> dict (None for a note with no word): each part only where the note type has a
    field for it; `has` names the parts Surasura could add to this note type (a field for them, filled or not)."""
    if not isinstance(note, dict) or not note.get("fields"):
        return None
    mapped = _fills_map(note, settings)
    word = text_of(_field(note, "word", mapped)).split("\n")[0] if _field(note, "word", mapped) else ""
    if not word:
        return None
    reading = text_of(_field(note, "reading", mapped) or "").split("\n")[0]
    furigana = _field(note, "furigana", mapped)
    sentence = _field(note, "sentence", mapped)
    parts = sentence_parts(sentence, furigana, word) if sentence or furigana else []
    meaning = _meaning(_field(note, "meaning", mapped), word, reading)
    tags = [str(t).lower() for t in note.get("tags") or ()]
    return {
        "note_id": note.get("noteId"), "model": str(note.get("modelName") or ""), "language": language,
        "word": word, "reading": reading,
        "sentence": parts,
        "pitches": _pitches(furigana, parts) if language == "ja" and furigana else [], "coloured": False,
        "raw": {"sentence": sentence or "", "furigana": furigana or "", "pitch": _field(note, "pitch", mapped) or "",
                "categories": _field(note, "categories", mapped) or ""},         # (what `_coloured` reads)
        "readings": bool(furigana and "[" in str(furigana)),
        "meaning": meaning,
        "hint": text_of(_field(note, "hint", mapped) or ""),
        "pitch": pitch_kind(_field(note, "pitch", mapped), reading or word) if language == "ja" else None,
        "patterns": _lines(_field(note, "patterns", mapped), 3),
        "examples": _lines(_field(note, "examples", mapped), 1),
        "marks": any(t.startswith(MARK_TAG) and t[len(MARK_TAG):] in MARK_LEAVES for t in tags),
        "has": [part for part in FILLED if _has_field(note, part, mapped)],
        "sample": False,
    }


def browse(settings, card):
    """🃏 *In Anki* (a worker, on the press): the card's note in Anki's own browser. Raises `AnkiError`."""
    return anki_connect.gui_browse(anki_connect.address(settings), card["note_id"])
