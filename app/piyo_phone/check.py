"""Everything the phone would refuse in the rounds written for a pack, or this PC when they come back played: each said
so that whoever wrote them can fix it. What was written may be anything at all, so nothing here trusts a type. The
grading is the phone's (`mobile/piyo-android/docs/formats.md`, Grading).

`tests/test_piyo_phone_check.py`.
"""
import re
import unicodedata

from app import practice_rounds

KINDS = ("cloze", "review", "dictation", "reading", "passage", "produce", "write")
TYPES = ("choice", "cloze", "dictation", "free")
PARTS_MOST, FORMS_MOST = 80, 6
AUDIO = re.compile(r"audio/([A-Za-z0-9][A-Za-z0-9_-]{0,59})\.mp3\Z")
AUDIO_KEYS = ("audio", "prompt_audio", "example_audio")
TEXT_KEYS = ("hint", "translation", "review", "prompt", "example", "explanation", "line", "text")
ITEM_KEYS = ("type", "word", "choices", "answer", "accepted", "parts") + TEXT_KEYS + AUDIO_KEYS
CHOICE_KEYS = ("choices", "answer")      # a choice item's alone: the phone reads them by type wherever they stand
ROUND_KEYS = ("kind", "title", "text", "text_audio", "items")


def norm(text):
    """As the phone compares: NFKC, Latin lowercased, katakana as hiragana, spaces and punctuation dropped."""
    out = []
    for ch in unicodedata.normalize("NFKC", str(text)):
        if ch.isspace() or unicodedata.category(ch).startswith("P"):
            continue
        out.append(chr(ord(ch) - 0x60) if "ァ" <= ch <= "ヶ" else ch.lower() if ord(ch) < 0x250 else ch)
    return "".join(out)


def passes(typed, accepted, parts):
    """Whether the phone would take `typed`: one of `accepted`, or the parts in a row in any of their forms."""
    mine = norm(typed)
    if not mine:
        return False
    if any(norm(form) == mine for form in accepted):
        return True
    reached = {0} if parts else set()
    for forms in parts:
        reached = {at + len(form) for at in reached for form in map(norm, forms) if form and mine.startswith(form, at)}
    return len(mine) in reached


def tidy(pack):
    """What was written, with only what a pack holds: no other fields, no empty ones, and no part of a line that is
    punctuation alone (the phone compares without it)."""
    if not isinstance(pack, dict) or not isinstance(pack.get("rounds"), list):
        return pack

    def kept(value, keys):
        return {k: v for k, v in value.items() if k in keys and v is not None and v != ""}
    rounds = []
    for round_ in pack["rounds"]:
        if isinstance(round_, dict):
            round_ = kept(round_, ROUND_KEYS)
            if isinstance(round_.get("items"), list):
                round_["items"] = [kept(i, ITEM_KEYS if i.get("type") == "choice" else set(ITEM_KEYS) - set(CHOICE_KEYS))
                                   if isinstance(i, dict) else i for i in round_["items"]]
                for item in round_["items"]:
                    if isinstance(item, dict) and isinstance(item.get("parts"), list):
                        item["parts"] = [p for p in item["parts"] if not (isinstance(p, list) and p and all(
                            isinstance(form, str) and not norm(form) for form in p))]
        rounds.append(round_)
    return {"rounds": rounds}


def _text(value):
    return value.strip() if isinstance(value, str) else ""


def _paths(round_):
    """(where, path) of every audio the round names."""
    if round_.get("text_audio") not in (None, ""):
        yield "text_audio", round_["text_audio"]
    items = round_.get("items")
    for item in items if isinstance(items, list) else []:
        for key in AUDIO_KEYS if isinstance(item, dict) else ():
            if item.get(key) not in (None, ""):
                yield f"item {item.get('word')}, {key}", item[key]


def audio_names(rounds):
    """The names of the lines the rounds need, each once, in order."""
    found = (AUDIO.match(str(path)) for round_ in rounds for _where, path in _paths(round_))
    return list(dict.fromkeys(m.group(1) for m in found if m))


def problems(pack, lines, usable=None, asked=None):
    """What is wrong with the rounds of `pack` (as `tidy` leaves it) and the `lines` to voice -> [one sentence each];
    `usable(line)` says why the voice can't read a line, or None; `asked` is what they must hold (`rules.asked`)."""
    rounds = pack.get("rounds") if isinstance(pack, dict) else None
    if not isinstance(rounds, list) or not rounds or any(not isinstance(r, dict) for r in rounds):
        return ["pack.json must be {\"rounds\": [round, ...]} with at least one round."]
    if not isinstance(lines, dict) or any(not _text(line) for line in lines.values()):
        return ["voice.json must be {name: line}, every line some text."]
    out = []
    for n, round_ in enumerate(rounds, 1):
        where = f"round {n} ({round_.get('kind')})"
        out += [f"{where}: {problem}" for problem in _round(round_)]
        for what, path in _paths(round_):
            m = AUDIO.match(str(path))
            if not m:
                out.append(f"{where}, {what}: must be audio/<name>.mp3")
            elif m.group(1) not in lines:
                out.append(f"{where}, {what}: voice.json has no line \"{m.group(1)}\"")
    out += _missing(rounds, *asked) if asked else []
    for name in audio_names(rounds) if usable else ():
        why = usable(lines[name]) if name in lines else None
        if why:
            out.append(f"voice.json, {name}: {why}")
    return out


def _missing(rounds, kinds, reviews):
    """What was asked for and isn't there."""
    def of(kind, key):
        return [i.get(key) for r in rounds if r.get("kind") == kind and isinstance(r.get("items"), list)
                for i in r["items"] if isinstance(i, dict)]
    for kind, words in kinds.items():
        have = {_text(w) for w in of(kind, "word")}
        left = [w for w in words if w.strip() not in have]
        if not have:
            yield f"there is no {kind} round"
        elif left:
            yield f"the {kind} round has no item for {', '.join(left)}"
    have = of("review", "review")
    left, more = [r for r in reviews if r not in have], [r for r in have if r not in reviews]
    if left:
        yield f"the review round has no item for {', '.join(left)}"
    if more:
        yield f"these reviews weren't asked for: {', '.join(map(str, more))}"


def _round(round_):
    if round_.get("kind") not in KINDS:
        yield f"kind must be one of {', '.join(KINDS)}"
    if not _text(round_.get("title")):
        yield "a round needs a title"
    if round_.get("kind") in ("reading", "passage") and not _text(round_.get("text")):
        yield "it needs its text"
    if not isinstance(round_.get("text", ""), str):
        yield "its text must be text"
    items = round_.get("items")
    if not isinstance(items, list) or not items:
        yield "it has no items"
        return
    seen = set()
    for item in items:
        if not isinstance(item, dict):
            yield "an item isn't an object"
            continue
        word = _text(item.get("word"))
        if not word or len(word) > practice_rounds.WORD_CHARS:
            yield f"an item's word is missing or over {practice_rounds.WORD_CHARS} characters: {word[:40]}"
        elif word in seen:
            yield f"two items have the word {word}"
        seen.add(word)
        for problem in _item(item, round_.get("kind")):
            yield f"item {word}: {problem}"


def _item(item, kind):
    type_, accepted, parts = item.get("type"), item.get("accepted", []), item.get("parts", [])
    wrong = [key for key in TEXT_KEYS if not isinstance(item.get(key, ""), str)]
    if wrong:
        yield f"{', '.join(wrong)} must be text"
    elif not isinstance(accepted, list) or any(not isinstance(form, str) or not norm(form) for form in accepted):
        yield "accepted must be a list of forms"
    elif not isinstance(parts, list) or len(parts) > PARTS_MOST or any(
            not isinstance(forms, list) or not 1 <= len(forms) <= FORMS_MOST
            or any(not isinstance(form, str) or not norm(form) for form in forms) for forms in parts):
        yield f"parts must be at most {PARTS_MOST} lists, each of 1 to {FORMS_MOST} forms"
    elif type_ not in TYPES:
        yield f"type must be one of {', '.join(TYPES)}"
    elif type_ == "choice":
        choices, answer = item.get("choices"), item.get("answer")
        if not _text(item.get("prompt")):
            yield "it needs its prompt"
        if not isinstance(choices, list) or not 2 <= len(choices) <= 6 or any(not _text(c) for c in choices) \
                or len({c.strip() for c in choices}) != len(choices):
            yield "it needs 2 to 6 different choices"
        elif not isinstance(answer, int) or isinstance(answer, bool) or not 0 <= answer < len(choices):
            yield "answer must be the right choice's index, from 0"
    elif type_ == "free":
        if not _text(item.get("prompt")) or not _text(item.get("example")):
            yield "it needs its prompt and its example"
    else:
        yield from _typed(item, type_)
    if kind == "review" and not _text(item.get("review")):
        yield "a review item needs \"review\", its mistake's id"


def _typed(item, type_):
    accepted, parts = item.get("accepted", []), item.get("parts", [])
    if not accepted and not parts:
        yield "it needs accepted or parts"
    elif type_ == "cloze":
        if _text(item.get("line")).count("{}") != 1:
            yield "its line needs the blank, written {}, exactly once"
        elif accepted and parts and not passes("".join(forms[0] for forms in parts), accepted, []):
            yield "its parts must be the blank's own words, one of accepted, not the rest of the line"
    else:
        if not item.get("audio"):
            yield "a dictation needs its audio"
        if not _text(item.get("text")):
            yield "a dictation needs its text"
        elif not passes(item["text"], accepted, parts):
            yield "its text doesn't pass its own parts: a part is missing or wrong"
