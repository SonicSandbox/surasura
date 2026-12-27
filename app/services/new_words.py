"""Words the list counts whole since ENGINE 78 that a learner knew by their pieces (analyzer § Everyday words cut in
pieces): だから was だ + から, 一つ a number and つ. Made one, each would stand at the top of the list as new, and lines
that were ready to study would hold one new word more. So once a language, at the change, the ones whose pieces say what
they mean and were all known already start known: `settle`, by the indexer (it holds the known words, before the first
Generate), an ordinary Known mark (`word_marks`: its lock, its dated copy), kept in settings.json (`KEY`) with the words
it marked, for the window's one line and its Undo. Never after that: a だから not known by then is a word to learn.
A word its pieces don't say (どうして, すみません, 久しぶり, ところで) is never in `PIECES`: it is new, and shown as new.
Qt-free; the callers block on the files."""
from app import settings_manager

KEY = "whole_words_known"       # settings.json: {language: [the words marked]}; a language in it is settled
ENOUGH = 500                    # known words before 一つ, では … start known: no piece of theirs stood on the list
# word -> the pieces the list offered (lemma, reading), as they were counted; () none did (one-character grammar, a number)
_KARA, _THAT, _WHAT, _WHEN = ("から", "カラ"), ("其れ", "ソレ"), ("何", "ナニ"), ("何時", "イツ")
PIECES = {
    "だから": (_KARA,), "ですから": (("です", "デス"), _KARA), "だが": (), "だけど": (("けれど", "ケレド"),), "では": (),
    "それでは": (_THAT,), "それから": (_THAT, _KARA), "それなのに": (_THAT,),
    **dict.fromkeys(("一つ", "二つ", "三つ", "四つ", "五つ", "六つ", "七つ", "八つ", "九つ", "幾つ"), ()),
    "少なくとも": (("少ない", "スクナイ"),),
    "いつか": (_WHEN,), "いつでも": (_WHEN,), "誰か": (("誰", "ダレ"),), "何でも": (_WHAT,), "何も": (_WHAT,), "何だか": (_WHAT,),
    "それほど": (_THAT, ("ほど", "ホド")), "これから": (("此れ", "コレ"), _KARA), "今にも": (("今", "イマ"),),
    "少しも": (("少し", "スコシ"),),
}


def is_open(settings, language):
    """Has `language` not been settled yet (Japanese only)?"""
    settled = settings.get(KEY) if hasattr(settings, "get") else None
    return language == "ja" and not (hasattr(settled, "get") and settled.get(language) is not None)


def by_pieces(tuples, lemmas, ignore=frozenset()):
    """The words of `PIECES` not known (nor ignored) whose pieces all are, of the run's own sets."""
    def has(lemma, reading):
        return (lemma, reading) in tuples or lemma in lemmas or lemma in ignore
    return [word for word, pieces in PIECES.items() if word not in lemmas and word not in ignore
            and (all(has(*piece) for piece in pieces) if pieces else len(lemmas) >= ENOUGH)]


def settle(language, tuples, lemmas, ignore=frozenset()):
    """The words known by their pieces marked Known, once -> the words marked, or None while the files are held (asked
    again at the next indexer run)."""
    from app.services import word_marks
    words = by_pieces(tuples, lemmas, ignore)
    if words:                       # (one marked by hand, Still learning too, stays as it is)
        states = word_marks.states(language, words)
        words = [word for word in words if states[word] is None]
        marked = word_marks.apply(language, [(word, "known") for word in words], undoable=False)
        if marked.error is not None:
            print(f"Words known by their pieces: {marked.error}")
            return None
        words = [word for word, _before, _after in marked.done]

    def update(on_file):
        settled = on_file.get(KEY)
        on_file[KEY] = {**(settled if isinstance(settled, dict) else {}), language: words}
    settings_manager.save_keys(update=update)
    settings_manager.flush_keys(10)
    return words
