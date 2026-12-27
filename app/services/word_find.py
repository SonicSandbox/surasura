"""The journey's search beyond the page (J-FIND): what the page doesn't hold, looked up for it through the door. Two
routes (`journey_door.ROUTES`), both read-only, asked on the learner's own search:

- `find/words` {lang, q} -> {words: [{w, r, key}], total}: the words the learner knows that `q` finds — the analyzer's
  own known words (`sentence_corpus.known_sets`, as the token store keeps them), each shown as the learner studied it
  (`Store.known_terms`: a term that is one word), found by its spelling, its lemma, its reading, or as the word `q` is a
  form of (食べた: 食べる). Exact first, then what starts with `q`, then what holds it; `WORDS` at most, `total` how many.
- `find/lines` {lang, q} or {lang, key, w} -> {key, w, known, lines: [{t, a, b, s}]}: the learner's sentences holding a
  word — `key` a known word's from `find/words`; `q` read as the word (or the run of words) it is, by Swap's one rule
  (`connect.sentences.swap_key`). The lines are the one picker's (`jlpt_words.lines`: `sentences.choose`; *Spoilers* and
  the length range are its own), never a search of our own: t the text, a / b the word's span in it (in UTF-16 units, the page's), s the file's name.

Nothing is decided here, and nothing of the learner's is written (a changed KnownWord.json is read into the token
store's cache, as Generate reads it). It runs on the door's thread, never a widget's. The known words are
folded once per KnownWord.json (`_KNOWN`), so a keystroke is a look over a list in memory. Qt-free.
"""
import threading
from collections import namedtuple

LANGS = ("ja", "zh")
QUERY_MAX = 64                  # a longer search is no word (as the door's other word routes)
WORDS = 40                      # known words answered at most (the page shows a few, then the rest on a press)
LINES = 12                      # sentences answered at most, the picker's best first

NOT_READ = "Surasura couldn't read that."

Word = namedtuple("Word", "shown reading key names")     # names: every folded name it is found by
_KNOWN = [None]                 # (language, the signature, [Word]): the last language's known words, folded
_LOCK = threading.Lock()        # one build of them, however many searches ask at once


def _fold(text, language):
    from app.library_store import search_fold
    return search_fold(text, language)


def _hira(reading, language):
    from app.anki_match import fold_kana
    return fold_kana(reading or "") if language == "ja" else reading or ""


def known_words(language):
    """[`Word`] — every word the learner knows, as Generate reads it now. Kept until KnownWord.json or what decides how
    it is read changes (`Store.known_suffix`)."""
    import os
    from app import practice, sentence_corpus, settings_manager, token_index
    from app.path_utils import get_user_files_path
    from app.services import word_lists
    from app.zh_script import effective
    settings = settings_manager.load_settings()
    script = effective(language, settings.get("zh_script", "asis"))
    known_file = os.path.join(get_user_files_path(language), "KnownWord.json")
    with _LOCK:
        store = token_index.open_store(language)
        try:
            suffix = store.known_suffix(settings)
            stamp = (token_index.known_signature(known_file, script), suffix)
            kept = _KNOWN[0]
            if kept is not None and kept[:2] == (language, stamp):
                return kept[2]
            with practice._reading(language == "ja"):       # (terms not read before are tokenized)
                tuples, lemmas, _ignore = sentence_corpus.known_sets(language, store, settings)
            terms = store.known_terms(script, suffix)
        finally:
            store.close()
        marked = word_lists.marked_spellings(language) if language == "ja" else {}
        words = _words(language, tuples, lemmas, terms, marked)
        _KNOWN[0] = (language, stamp, words)
        return words


def _words(language, tuples, lemmas, terms, marked):
    from app import plan_rules
    spelled = {}                                            # key -> the terms that are that one word
    for term, (keys, _lemmas) in terms.items():
        keys = {tuple(k) for k in keys}
        if len(keys) == 1:
            spelled.setdefault(keys.pop(), []).append(term)
    keyed = {lemma for lemma, _reading in tuples}
    keys = sorted(tuples) + [(lemma, "") for lemma in sorted(lemmas - keyed)]
    out = []
    for key in keys:
        lemma, reading = key
        if not lemma:
            continue
        own = sorted(spelled.get(key, ()), key=lambda t: (len(t), t))
        shown = lemma if not own or lemma in own else own[0]      # vet: ok — one word's own few spellings
        shown = marked.get(shown, shown)
        said = plan_rules.word_reading(lemma, reading, shown)                   # 信じる しんじる, 私 わたし; found by both
        names = dict.fromkeys(n for n in (_fold(x, language) for x in (shown, lemma, said, reading, *own)) if n)
        out.append(Word(shown, _hira(said, language), key, tuple(names)))
    return out


def _read_as(query, language):
    """The words `query` is written as, read by the analyzer's tokenizer -> (the lemma of the one word it is or None,
    its every lemma)."""
    from app import analyzer, anki_match, practice
    from app.connect import sentences
    with practice._reading(language == "ja"):               # the tagger is one: never two reads at once
        tokenize = sentences.card_tokenize(language)
        tokens = anki_match.ending_apart(tokenize(query)) if tokenize is not None else []
        one = anki_match.one_word(tokens, language, analyzer.chinese_verb if language == "zh" else None)
    return (one[0] if one is not None else None), tuple(t[0] for t in tokens)


def find(language, query, most=WORDS):
    """([`Word`], how many) — the known words `query` finds, best first."""
    asked = _fold(query, language)
    if not asked:
        return [], 0
    form = _read_as(query, language)[0]
    ranked = []
    for word in known_words(language):
        if asked in word.names or word.key[0] == form:
            rank = 0
        elif any(n.startswith(asked) for n in word.names):
            rank = 1
        elif any(asked in n for n in word.names):
            rank = 2
        else:
            continue
        ranked.append((rank, len(word.shown), word.shown, word))
    ranked.sort(key=lambda r: r[:3])
    return [r[3] for r in ranked[:most]], len(ranked)


def _key_of(language, query):
    """What `query`'s sentences are looked up by -> (key, runs or None): the one word it is, else its words in a row."""
    from app import practice
    from app.connect import sentences
    form, lemmas = _read_as(query, language)
    known = {w.key[0]: w.key for w in known_words(language) if w.key[0] in (form, query)}
    with practice._reading(language == "ja"):
        key = sentences.swap_key(language, query)
    if key == (query, "") and form is None and len(lemmas) > 1:
        return key, {key: lemmas}
    if not key[1]:                                          # the picker's library search asks by the reading too
        lemma = key[0] if key[0] != query else form or query
        key = known.get(lemma) or (lemma, _reading(language, lemma))
    return key, sentences.phrase_runs(language, [key]) or None


def _reading(language, lemma):
    """The reading the library uses `lemma` with most ("": none there)."""
    from app import token_index
    store = token_index.open_reader(language)
    if store is None:
        return ""
    try:
        return store.readings([lemma]).get(lemma, "")
    finally:
        store.close()


# --- the door ------------------------------------------------------------------------------------------------------ #
def _asked(body, name="q"):
    from app import door
    text = body.get(name)
    if body.get("lang") not in LANGS or not isinstance(text, str) or not 0 < len(text.strip()) <= QUERY_MAX:
        raise door.RouteError(NOT_READ, "refused")
    return body["lang"], text.strip()


def words_route(body, app):
    language, query = _asked(body)
    words, total = find(language, query)
    return {"words": [{"w": w.shown, "r": w.reading if w.reading != w.shown else "", "key": list(w.key)}
                      for w in words], "total": total}


def lines_route(body, app):
    from app import door
    from app.services import jlpt_words
    key, runs = body.get("key"), None
    language, shown = _asked(body, "w" if key is not None else "q")
    if key is None:
        key, runs = _key_of(language, shown)
    elif not (isinstance(key, list) and len(key) == 2 and all(isinstance(k, str) and len(k) <= QUERY_MAX for k in key)
              and key[0]):
        raise door.RouteError(NOT_READ, "refused")
    else:
        key = (key[0], key[1] or _reading(language, key[0]))
        from app.connect import sentences
        runs = sentences.phrase_runs(language, [key]) or None
    known = any(w.key[0] == key[0] and (w.key[1] == key[1] or not w.key[1]) for w in known_words(language))
    lines = jlpt_words.lines(language, key, shown, top=LINES, runs=runs)
    return {"key": list(key), "w": shown, "known": known,
            "lines": [dict(zip("ab", _units(n.text, n.span or (0, 0))), t=n.text, s=n.source) for n in lines]}


def _units(text, span):
    """A span as the page counts it: JavaScript's UTF-16 units, where 𠮷 or an emoji is two."""
    return [len(text[:at].encode("utf-16-le", "surrogatepass")) // 2 for at in span]
