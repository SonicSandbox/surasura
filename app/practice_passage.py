"""Piyo's passage round (2026-12-13, the learner's wish; every number PROVISIONAL): a bonus reading on something the
learner has already seen — a watched episode's subtitles, a book part in Finished — never one still ahead of them. A
run of consecutive sentences from one such file, the one with the most words they know, so it reads easily: the day's
story with their new words stays the main reading, this one is for comprehension on their own content.

The sentences come from the token store as Generate keeps them (`TokenStore.file_tokens`: never a tokenize here);
the known words are the analyzer's (`sentence_corpus.known_sets`). `tests/test_piyo_passage.py`.
"""
import os
import random
import re

LINES_FEWEST = 8           # a passage: 8-15 sentences, and at most this many characters
LINES_MOST = 15
CHARS_MOST = 400
KNOWN_SHARE = 0.9          # at least this share of its words known
FILES_MOST = 30            # the newest seen files looked through
PICK_AMONG = 3
# A chapter or part heading ("30　フィナ、仕事をする", 第3章, 第十話, プロローグ, Chapter 2): a passage starts at one and
# never runs past one into the next chapter. Short lines only: a sentence that merely starts with a number isn't one.
HEADING_MOST = 40
_HEADING = re.compile(r"^\s*(?:[0-9０-９]+[\s　.．:：、]|第[0-9０-９一二三四五六七八九十百千]+[章話回节節部巻卷幕]|"
                      r"(?:プロローグ|エピローグ|閑話|幕間|序章|終章|番外編|序幕|尾声|楔子)|chapter\b|prologue\b|"
                      r"epilogue\b)", re.I)


def heading(text):
    """Whether a sentence is a chapter or part heading (_HEADING, at most HEADING_MOST characters)."""
    return len(text) <= HEADING_MOST and _HEADING.match(text) is not None             # the best few windows: one picked at random, so a passage isn't the same each time


def seen_files(language):
    """[absolute path] of every file the learner has seen (watched, or in Finished), newest first, at most FILES_MOST;
    [] with no library store (JSON mode) or when it can't be read now."""
    try:
        from app import library_store
        from app.path_utils import get_data_path, get_user_files_path
        data_dir = get_data_path(language)
        mode, _reason = library_store.check_mode(language, data_dir)
        if mode != "store":
            return []
        store = library_store.open_store(language, data_dir, get_user_files_path(language), role="reader")
        if store is None:
            return []
        with store:
            rows = store.seen_items()
    except Exception:
        import logging
        logging.getLogger(__name__).exception("passage: the seen files weren't read")
        return []
    out = []
    for rel, _when in rows[:FILES_MOST]:
        out.append(os.path.join(data_dir, *(rel[2:] if rel.startswith("./") else rel).split("/")))
    return out


def counts(tokens, language, known, has_language):
    """(known words, words) of one sentence's tokens: a word is a token with the language's characters (no marks,
    numbers or ASCII); a one-kana token in Japanese (a particle, an ending) counts as known."""
    known_tuples, known_lemmas, ignore = known
    seen = total = 0
    for token in tokens:
        lemma, reading, surface = token[0], token[1], token[2]
        if not (has_language(lemma) or has_language(surface)):
            continue
        total += 1
        if (lemma in ignore or lemma in known_lemmas or (lemma, reading) in known_tuples
                or (language == "ja" and len(lemma) == 1 and "぀" <= lemma <= "ヿ")):
            seen += 1
    return seen, total


def windows(sentences):
    """The passages of one file: each start, the sentences from it while they fit (LINES_MOST, CHARS_MOST) and stay in
    one chapter (a heading only as the first line), kept when there are at least LINES_FEWEST -> [(start, end)]. `sentences`: [(text, known, words)]."""
    out = []
    for start in range(len(sentences)):
        end, chars = start, 0
        while end < len(sentences) and end - start < LINES_MOST and (end == start or not heading(sentences[end][0])):
            chars += len(sentences[end][0])
            if chars > CHARS_MOST:
                break
            end += 1
        if end - start >= LINES_FEWEST:
            out.append((start, end))
    return out


def best(files, file_tokens, language, known, has_language, rng=None):
    """The passage to read -> {"file", "lines", "known_share"} or None (no seen file has a run of sentences with
    KNOWN_SHARE of their words known). Each file's best window; of the best PICK_AMONG files (their window's known
    share, then the newer file), one at random."""
    found = []
    for rank, path in enumerate(files):
        sentences = []
        for text, tokens in file_tokens(path) or []:
            text = (text or "").strip()
            if text:
                sentences.append((text,) + counts(tokens, language, known, has_language))
        top = None                                  # each file's best window: the few picked among are files apart
        for start, end in windows(sentences):
            seen = sum(s[1] for s in sentences[start:end])
            total = sum(s[2] for s in sentences[start:end])
            if total and seen / total >= KNOWN_SHARE and (top is None or seen / total > top[0]):
                top = (seen / total, -rank, path, [s[0] for s in sentences[start:end]])
        if top:
            found.append(top)
    if not found:
        return None
    found.sort(key=lambda f: (f[0], f[1]), reverse=True)
    share, _rank, path, lines = (rng or random).choice(found[:PICK_AMONG])
    from app.sentence_corpus import short_name
    return {"file": path, "from": short_name(os.path.splitext(os.path.basename(path))[0]), "lines": lines,
            "known_share": round(share, 3)}


def passage(language, rng=None):
    """The learner's passage now (`best` over `seen_files`, through the token store), or None."""
    files = seen_files(language)
    if not files:
        return None
    from app import analyzer, sentence_corpus, settings_manager, token_index
    from app.analyzer import has_target_language
    settings = settings_manager.load_settings()
    analyzer.SANITIZE_JA = (language == "ja")
    store = token_index.open_store(language)
    try:
        known = sentence_corpus.known_sets(language, store, settings)
        return best(files, store.file_tokens, language, known, lambda text: has_target_language(text, language), rng)
    finally:
        store.close()
