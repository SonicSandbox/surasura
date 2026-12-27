"""Words the list counts whole since ENGINE 78 that a learner knew by their pieces (analyzer § Everyday words cut in
pieces): だから was だ + から, 一つ a number and つ. Made one, each would stand at the top of the list as new, and lines
that were ready to study would hold one new word more. So once a language, at the change, the ones whose pieces say what
they mean and were all known already start known: `settle`, by the indexer (it holds the known words, before the first
Generate), an ordinary Known mark (`word_marks`: its lock, its dated copy), kept in settings.json (`KEY`) with the words
it marked, for the window's one line and its Undo. Never after that: a だから not known by then is a word to learn.
A word its pieces don't say is never in `PIECES`: it is new, and shown as new. どうして, すみません, 久しぶり, ところで; and, close
to it, いつか ("some day", not "when?"), 何も and 少しも ("nothing", "not at all": the negative says it), では and それでは ("well
then"), それなのに (のに was never asked), 何だか, 今にも, 少なくとも, いくつ.
Qt-free; the callers block on the files."""
from app import settings_manager

KEY = "whole_words_known"       # settings.json: {language: [the words marked]}; a list there: settled, never again
MARKING = "marking"             # ... {language: {MARKING: [words]}} while the marks are being written: still open
ENOUGH = 500                    # known words before 一つ, だが … start known: no piece of theirs stood on the list
WAIT_S = 10                     # settings.json's lock, waited for (the indexer's process: no window waits on it)
# word -> the pieces the list offered (lemma, reading), as they were counted; () none did (one-character grammar, a number)
_KARA, _THAT, _WHAT = ("から", "カラ"), ("其れ", "ソレ"), ("何", "ナニ")
PIECES = {
    "だから": (_KARA,), "ですから": (("です", "デス"), _KARA), "だが": (), "だけど": (("けれど", "ケレド"),),
    "それから": (_THAT, _KARA), "これから": (("此れ", "コレ"), _KARA), "それほど": (_THAT, ("ほど", "ホド")),
    **dict.fromkeys(("一つ", "二つ", "三つ", "四つ", "五つ", "六つ", "七つ", "八つ", "九つ"), ()),
    "誰か": (("誰", "ダレ"),), "何でも": (_WHAT,), "いつでも": (("何時", "イツ"),),
}


def hint(language):
    """The id of the window's one-time note (`app.qt.hints`): in settings.json's `hints_seen` once it was shown."""
    return f"whole_words:{language}"


def _kept(settings, language):
    settled = settings.get(KEY) if hasattr(settings, "get") else None
    return settled.get(language) if hasattr(settled, "get") else None


def marked(settings, language):
    """The words the step marked for `language` ([]: none was); None while it is still open."""
    kept = _kept(settings, language)
    return [w for w in kept if isinstance(w, str)] if isinstance(kept, (list, tuple)) else None


def is_open(settings, language):
    """Has `language` not been settled yet (Japanese only)?"""
    return language == "ja" and marked(settings, language) is None


def by_pieces(tuples, lemmas, ignore=frozenset()):
    """The words of `PIECES` not known (nor ignored) whose pieces all are, of the run's own sets. An ignored piece is
    no known one: a word the learner never wants on the list says nothing of what they know."""
    return [word for word, pieces in PIECES.items() if word not in lemmas and word not in ignore
            and (all(piece in tuples or piece[0] in lemmas for piece in pieces) if pieces else len(lemmas) >= ENOUGH)]


def undo(language, words, mark_words):
    """The line's Undo: `words` still marked known here cleared by `mark_words(language, marks)`, in one write -> its
    answer. One the learner ignored or took back to Still learning since keeps that mark."""
    from app.services import word_marks
    states = word_marks.states(language, words)
    return mark_words(language, [(word, None) for word in words if states[word] == "known"])


def _keep(language, value):
    """`value` kept for `language` in settings.json now -> did it land? (Never queued: what follows depends on it.)"""
    def update(on_file):
        settled = on_file.get(KEY)
        on_file[KEY] = {**(settled if isinstance(settled, dict) else {}), language: value}
    try:
        settings_manager.save_keys(update=update, strict=True, wait=WAIT_S)
        return True
    except OSError as e:
        print(f"Words known by their pieces: {e}")
        return False


def settle(language, tuples, lemmas, ignore=frozenset()):
    """The words known by their pieces marked Known, once -> the words marked, or None while a file is held or can't be
    written (asked again at the next indexer run). What is about to be marked is written down first, so a run stopped
    between the two files is finished by the next one: its words are said and can be undone, none is marked in silence.
    settings.json that can't be written: nothing is marked at all (an Undo could not be remembered); one that can't be
    read raises `SettingsError` (its defaults would be written over it). Settled meanwhile: None, nothing done."""
    from app.services import word_marks
    settings = settings_manager.load_settings(strict=True)
    if not is_open(settings, language):
        return None
    kept = _kept(settings, language)
    begun = kept.get(MARKING) if hasattr(kept, "get") else None
    begun = [word for word in begun if word in PIECES] if isinstance(begun, list) else []
    words = by_pieces(tuples, lemmas, ignore)
    states = word_marks.states(language, [*begun, *words]) if begun or words else {}
    done = [word for word in begun if states[word] == "known"]
    words = [word for word in words if states[word] is None]        # (Still learning, by hand: stays as it is)
    if words:
        if not _keep(language, {MARKING: done + words}):
            return None
        wrote = word_marks.apply(language, [(word, "known") for word in words], undoable=False)
        if wrote.error is not None:
            print(f"Words known by their pieces: {wrote.error}")
            _keep(language, {MARKING: done})
            return None
        done += [word for word, _before, _after in wrote.done]
    return done if _keep(language, done) else None
