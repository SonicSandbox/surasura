"""Practice with your own AI (H9, Sonic 2026-10-28): the checker the learner's AI calls on every draft it writes.

The AI writes a short reply in the learner's language; `Checker.check` reads it as the list reads a library — Japanese
through the tokenizer (`join_affixes`, `word_lemma`, the names layers), the one-character rule (`analyzer.unoffered`)
and `LearningView` (a word read through its known word, a compound of known parts, a rare compound as its parts);
Chinese through `chinese_cut` / `chinese_word` in the library's script — against the words the list counts as known
(KnownWord.json, the Ignore, Blacklist and Graduated lists, KnownWord.json's IGNORED entries). No rule of its own about
what a word is: it only counts.

What a reply may bring in (Sonic, P-1), by mode:
- `chat`: at most one new word in the reply, and only in a sentence where every other word is known;
- `reading` (a story, a longer reading): at most one new word in any sentence, new words under 3 % of the words.
A new word must be one of the learner's upcoming words (the next on their journey) or an easy common noun
(`easy_noun`).

A Checker loads once — the tagger, the join tables, the known words — and checks a reply in a few milliseconds; the
MCP server (app/cli/mcp_server.py) keeps one per language for its session. Reads only: nothing is written anywhere.
The words a round practises first are Anki's young cards, as the last Anki sync recorded them (`anki_sync.sync_young`,
User Files/<lang>/anki_young.json), then the newest known words: no Anki call, so a round never waits on Anki.
`tests/test_practice.py`.
"""
import bisect
import json
import os
import re
import threading
import unicodedata
from contextlib import contextmanager

from app.anki_sync import YOUNG_FILE
from app.unicode_ranges import HAN, KANA

# The practice chat's name as the learner sees it (Sonic 2026-10-29, "for now"): the Settings row, the server's title,
# the prompt and the copied setup say it; the server's id stays `surasura`, so a copied setup outlives a new name.
NAME = "Piyo ぴよ"
# The first message to send once it's added (Settings' *Copy a starter message*, the copied setup's last line): a plain
# request any AI app understands with the server's instructions. A short story is a good first try (Sonic, 2026-10-30).
STARTER = "Start a Surasura practice round: write me a short story with 5 of my words."
# Piyo's *Send report*: what the server hands the open window (app/instance_name.ask_window) — this word, then the
# report's words and what was expected — and the window opens Report a problem with them (app/qt/report.py)
REPORT_ARG = "--piyo-report"
MODES = ("chat", "reading")
# The learner's own text (a produce round's answer, Piyo's output drills): no verdict on new words — only what it holds,
# its target words found or not and its banned words present or not (`Checker.check`'s `targets` / `avoid`).
ANSWER = "answer"
# A drill's or a quiz's prompt (PIYO-FLUENT; after Fluent's answer-leak guard, github.com/m98/fluent, MIT — the idea,
# none of its text): checked against its own answers (`Checker.check`'s `answers`), never for new words — a quiz line
# is the learner's own content as it is. An answer in the target language is looked for as a target is (`_find`,
# `gives_away`); one in the learner's own language (a meaning) as its words, any case.
PROMPT = "prompt"
NEAR_KANA = 4                   # a reading this long or longer may be matched near (one kana off; two from five up)
LEMMAS_SHOWN = 100              # the tokens an answer's `lemmas` lists, at most
READING_SHARE = 0.03            # a reading's new words: under 3 % of its words (Sonic, P-1)
RECENT = 100                    # the words a round practises first (`practise_terms`), at most
# An easy common noun (PROVISIONAL technical rule, scope.md): ja — UniDic's 普通名詞 ranked in the top EASY_JA_RANK
# of spoken Japanese (reference_data.spoken_ranks: TMW Netflix + Anime & J-drama); zh — jieba's tag `n` among its own
# top EASY_ZH_RANK words by count.
EASY_JA_RANK = 5000
EASY_ZH_RANK = 5000
# Read again when one changes (a sync mid-session, an Ignore); the last, the Anki sync's young cards
WATCHED = ("KnownWord.json", "IgnoreList.txt", "Blacklist.txt", "GraduatedList.txt", YOUNG_FILE)

# Every Checker step runs under one lock with the analyzer's language flag set for its language (SANITIZE_JA is the
# process's): a Chinese check never reads Japanese with the flag off, and two calls never share the tagger at once.
_RUN = threading.RLock()


@contextmanager
def _reading(japanese):
    from app import analyzer
    with _RUN:
        saved, analyzer.SANITIZE_JA = analyzer.SANITIZE_JA, japanese
        try:
            yield
        finally:
            analyzer.SANITIZE_JA = saved


def _known_file(language):
    from app.path_utils import get_user_files_path
    return os.path.join(get_user_files_path(language), "KnownWord.json")


def recent_terms(path, language, limit=RECENT):
    """KnownWord.json's known words, newest first by `created` (each Anki sync stamps the words it adds), at most
    `limit`. An entry without a date is never among them; a file that can't be read gives none."""
    from app.path_utils import read_text
    try:
        data = json.loads(read_text(path, language))
    except (OSError, ValueError):
        return []
    entries = data.get("words", []) if isinstance(data, dict) else data if isinstance(data, list) else []
    dated = []
    for e in entries:
        if (isinstance(e, dict) and (e.get("knownStatus") == "KNOWN" or e.get("hasCard") == 1)
                and isinstance(e.get("dictForm"), str) and e["dictForm"].strip()):
            when = _created_ms(e.get("created"))
            if when:
                dated.append((when, e["dictForm"], e.get("source")))
    dated.sort(key=lambda pair: pair[0], reverse=True)
    from app.services import word_lists             # a mark names the row's Word (信ずる): said as the list shows it
    shown = word_lists.library_spellings(language, [term for _created, term, source in dated[:limit]
                                                    if word_lists.ORIGINS.get(source) == "surasura"])
    return [shown.get(term, term) if word_lists.ORIGINS.get(source) == "surasura" else term
            for _created, term, source in dated[:limit]]


def practise_terms(path, language, limit=RECENT):
    """The words a round practises first (A6P-3, PROVISIONAL; Anki's young cards since 2026-10-29), at most `limit`,
    each once: the young cards the last Anki sync recorded beside KnownWord.json at `path` (`anki_sync.young_words`:
    the studied cards not yet mature, the shortest interval first — the words still being learned), then
    KnownWord.json's newest known words (`recent_terms`); `limit` None: every one. Files only, never Anki: a round starts at once, Anki open or
    closed; with no sync (no Anki, no young cards) it is the newest known words alone."""
    from app import anki_sync
    young = [word for word, _interval in anki_sync.young_words(language, os.path.join(os.path.dirname(path),
                                                                                       YOUNG_FILE))]
    out, seen = [], set()
    for term in young + recent_terms(path, language, limit):
        key = unicodedata.normalize("NFKC", term).strip()
        if key and key not in seen and (limit is None or len(out) < limit):
            seen.add(key)
            out.append(term)
    return out


def _created_ms(value):
    """An entry's `created` as milliseconds since 1970: Surasura's Anki sync writes an ISO time, Migaku's export a
    number of milliseconds (0 when unknown). None when there is none."""
    from datetime import datetime
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return value if value > 0 else None
    if isinstance(value, str) and value.strip():
        try:
            return datetime.fromisoformat(value.strip()).timestamp() * 1000
        except (ValueError, OSError, OverflowError):     # (a year Windows' clock can't place: 0001, 9999)
            return None
    return None


class Checker:
    """The learner's words for `language`, read once. `upcoming`: the (lemma, reading)s of the learner's next words
    (the next on their journey) — the new words a reply may bring in besides easy nouns. `settings` defaults to
    settings.json as a run reads it; `known` ((known_tuples, known_lemmas, ignore)) and `library` ((uses, floor), the
    last Generate's counts) are for tests and callers that hold them already."""

    def __init__(self, language, upcoming=(), settings=None, known=None, library=None, recent=None):
        if language not in ("ja", "zh"):
            raise ValueError("language must be ja or zh")
        self.japanese = language == "ja"
        with _reading(self.japanese):                       # as every run sets it, before known words are read
            self._start(language, upcoming, settings, known, library, recent)

    def _start(self, language, upcoming, settings, known, library, recent):
        from app import analyzer, settings_manager, zh_script
        self.language = language
        settings = settings_manager.load_settings() if settings is None else settings
        self.rule = self.japanese and bool(settings.get("exclude_single", True))
        self.script = zh_script.effective(language, settings.get("zh_script", "asis"))
        if self.japanese:
            self.tokenizer = analyzer.JapaneseTokenizer()
        else:
            self.tokenizer = analyzer.ChineseTokenizer(script=self.script)
        self.known_path = _known_file(language)
        self._known_sets = known
        self._library = library
        self._recent_given = recent
        self.upcoming = set(upcoming or ())
        self._easy = {}
        self._signature = None
        self._load()
        # Paid here, once: the tagger's first call and the tables an easy-noun ask reads.
        if self.japanese:
            from app import reference_data
            reference_data.spoken_ranks()
        else:
            _zh_tag("人")
            _zh_rank("人")
        self.check("ok")

    # --- loading ---------------------------------------------------------------------------------------------- #
    def _load(self):
        from app import analyzer
        if self._known_sets is None:
            known_tuples, known_lemmas = analyzer.load_known_words(self.known_path, self.tokenizer)
            ignore = analyzer.load_ignore_set(os.path.dirname(self.known_path), self.script, self.language)
        else:
            known_tuples, known_lemmas, ignore = self._known_sets
        self.known_tuples, self.known_lemmas, self.ignore = set(known_tuples), set(known_lemmas), set(ignore)
        self._load_practise()
        library = self._library
        if library is None and self.japanese:
            from app import sentence_corpus
            try:
                library = sentence_corpus.library_counts(self.language)
            except Exception:
                library = None
        self.view = analyzer.LearningView(*(library or (None, 0)), known=self._is_listed_known,
                                          parts=analyzer.compound_parts() if self.japanese else {},
                                          joins=analyzer.affix_joins() if self.japanese else {},
                                          tagger=self.tokenizer.tagger if self.japanese else None)
        self._memo = {}
        self._signature = self._stat()

    def _load_practise(self):
        """The words to practise first (`practise_terms`), RECENT at most, each one word the list counts as known:
        an Anki "Also read" sentence is known, but its particles are no newly learned words; and the brief tells
        the AI these are words the learner knows, so the checker must agree. A word met twice (わかる on a young card,
        分かる among the newest known) is listed once, in its first place."""
        terms = (practise_terms(self.known_path, self.language, limit=None) if self._recent_given is None
                 else self._recent_given)
        self.recent_terms, self.recent = [], {}             # (lemma, reading) -> its place, 0 the first to practise
        for term in terms:
            if len(self.recent_terms) >= RECENT:
                break
            tokens = self.tokenizer.tokenize(term)
            key = tuple(tokens[0][:2]) if len(tokens) == 1 else None
            if key is not None and key not in self.recent and self._is_listed_known(key):
                self.recent[key] = len(self.recent_terms)
                self.recent_terms.append(term)

    def _stat(self):
        folder, out = os.path.dirname(self.known_path), []
        for name in WATCHED:
            try:
                st = os.stat(os.path.join(folder, name))
                out.append((st.st_mtime_ns, st.st_size))
            except OSError:
                out.append(None)
        return tuple(out)

    def refresh(self):
        """Read the known words and the word lists again when one changed (a sync mid-session, an Ignore); five stats
        when none did. When only the young cards' record changed (a sync after reviews alone), only the words to
        practise are read again: the known words, the view and the memo stand."""
        if self._known_sets is None:
            now = self._stat()
            if now == self._signature:
                return
            with _reading(self.japanese):
                if now[:-1] == self._signature[:-1]:            # WATCHED's last: the young cards
                    self._load_practise()
                    self._signature = now
                else:
                    self._load()

    def recent_words(self, limit=RECENT):
        """The words to practise first as the learner wrote them (`practise_terms`): Anki's young cards, then the
        newest known words."""
        return self.recent_terms[:limit]

    # --- the rules -------------------------------------------------------------------------------------------- #
    def _is_listed_known(self, key):
        return key[0] in self.ignore or key[0] in self.known_lemmas or key in self.known_tuples

    def _known(self, key):
        found = self._memo.get(key)
        if found is None:
            found = self._memo[key] = self._is_listed_known(key) or self.view.readable(key)
        return found

    def easy_noun(self, key, orth):
        """Is `key` an easy common noun (EASY_JA_RANK / EASY_ZH_RANK above)? Asked once per word."""
        found = self._easy.get(key)
        if found is None:
            found = self._easy[key] = self._easy_ja(key, orth) if self.japanese else self._easy_zh(key)
        return found

    def _easy_ja(self, key, orth):
        from app import reference_data
        rank = reference_data.spoken_ranks().get(key[0]) or 0
        if not 0 < rank <= EASY_JA_RANK:
            return False
        nodes = self.tokenizer.tagger(orth)
        return len(nodes) == 1 and nodes[0].feature.pos1 == "名詞" and nodes[0].feature.pos2 == "普通名詞"

    def _easy_zh(self, key):
        from app import zh_script
        word = zh_script.to_simplified(key[0])
        return _zh_tag(word) == "n" and _zh_rank(word) <= EASY_ZH_RANK

    # --- the check -------------------------------------------------------------------------------------------- #
    def check(self, text, mode="chat", targets=(), avoid=(), resolve=None, answers=()):
        """The verdict on `text` in `mode` (MODES) -> {"pass", "reasons", "sentences", "new_words", "new_share",
        "words", "known_used", "recent_used"}. `reasons` are instructions in plain words, empty on a pass.

        A produce round's words (`targets`) and banned crutch words (`avoid`), when given, are looked for too
        (`_look`): the answer adds "text" (exactly what was checked), "lemmas" (what the tokenizer read), "targets"
        and "avoid". In a draft (chat, reading) a target found is a reason: the AI never shows the word before the
        learner has produced it. Mode ANSWER is the learner's own text: no verdict, no pass or reasons — what it holds.
        `resolve(tokenizer, language, word)` -> (key, phrase, look, reading) reads a target as a card's word is read
        (the MCP server passes its `_card_reading`); without it, the word's own tokens. Mode PROMPT: `_prompt`."""
        if mode not in MODES + (ANSWER, PROMPT):
            raise ValueError(f"mode must be one of {', '.join(MODES + (ANSWER, PROMPT))}")
        targets, avoid = _words_of(targets), _words_of(avoid)
        text = str(text or "")
        if (targets or avoid or mode in (ANSWER, PROMPT)) and len(text) > LOOK_CHARS:
            raise ValueError(f"Check at most {LOOK_CHARS:,} characters at a time with targets, banned words or mode "
                             f"answer or prompt: a drill's line and brief, or the learner's answer.")
        if mode == PROMPT:
            return self._prompt(text, _words_of(answers), resolve or _own_tokens)
        with _reading(self.japanese):
            out = self._check(text, "chat" if mode == ANSWER else mode)
            if not (targets or avoid or mode == ANSWER):
                return out
            out = self._look(text, out, targets, avoid, resolve or _own_tokens)
        if mode == ANSWER:
            return {"mode": ANSWER, "text": text, "words": out["words"],
                    "new_words": [{k: w[k] for k in ("word", "lemma", "reading")} for w in out["new_words"]],
                    "lemmas": out["lemmas"], "targets": out["targets"], "avoid": out["avoid"]}
        out["reasons"] += self._leaks(out["targets"], text)
        out["pass"] = not out["reasons"]
        return out

    def _leaks(self, found, text, prompt=False):
        """The reasons a draft (or a drill's prompt, `prompt`) shows a word it must hide: each of `found` (`_find`'s
        answers) there by itself, its spelling or its reading — a near reading is no leak —, or, in Japanese, by a
        kanji of it that gives it away (`gives_away`)."""
        reasons = []
        for t in found:
            if t["found"] and t["how"] != "near_reading":
                reasons.append(f"The prompt shows its own answer {t['word']} (as {t['form']}): a drill's prompt ends "
                               f"at the question. Rewrite it without the answer." if prompt else
                               f"The draft gives away the target word {t['word']} (as {t['form']}): never "
                               f"show it, its spelling or its reading before the learner has produced it. "
                               f"Rewrite without it, with hints about meaning only.")
            elif self.japanese:
                # a crutch word or a hint written with a kanji that gives the target away shows part of its spelling
                # (跳ぶ banned while the word is 跳躍, live testing 2026-11-20); a common one doesn't (その時 for 時間)
                for kanji in dict.fromkeys(c for c in t["word"] if _HAN_ONE.fullmatch(c) and c in text):
                    if gives_away(t["word"], kanji):
                        reasons.append(f"The prompt shows {kanji}, a kanji of its answer {t['word']} that gives it "
                                       f"away: write that word in kana, or ask otherwise." if prompt else
                                       f"The draft shows {kanji}, a kanji of the target word {t['word']} that "
                                       f"gives it away: write that word in kana (or say it otherwise), so the "
                                       f"target's spelling stays hidden.")
        return reasons

    def _prompt(self, text, answers, resolve):
        """Mode PROMPT: does a drill's or a quiz's prompt show its own `answers`? -> {"mode", "pass", "reasons",
        "text", "answers": [{"word", "found"[, "how", "form"]}]}, the answers in the order given. A Japanese reading
        (kana alone) is looked for as its kana, either script; another answer in the target language as a produce
        round's target (`_look`); one in another script (a meaning in the learner's language) as its words in the
        text, any case. No verdict on new words."""
        from app import analyzer
        if not answers:
            raise ValueError("Mode prompt checks a drill's or a quiz's prompt against its answers: pass answers (the "
                             "word it asks for, and the meaning you will accept).")
        from app.anki_match import fold_kana
        # a reading asked for (ぼうけん, in kana alone) is shown only by its kana, in either script: the word in kanji
        # (冒険, which a reading question shows on purpose) gives no reading away
        readings = {a for a in answers if self.japanese and _KANA_ONLY.fullmatch(a)}
        own = [a for a in answers if a not in readings and analyzer.has_target_language(a, self.language)]
        with _reading(self.japanese):
            looked = self._look(text, {}, own, (), resolve)["targets"] if own else []
        found = {t["word"]: t for t in looked}
        if readings:
            with _reading(self.japanese):
                nodes = self._kana_nodes(unicodedata.normalize("NFKC", text))
            for answer in readings:
                form = _kana_run([s for _k, s, _p in nodes], fold_kana(answer), [p in GRAMMAR for _k, _s, p in nodes])
                found[answer] = ({"word": answer, "found": True, "how": "reading", "form": form} if form else
                                 {"word": answer, "found": False})
        folded = unicodedata.normalize("NFKC", text).casefold()
        for answer in answers:
            if answer not in found and _OPTION.fullmatch(answer):
                # a choice's label (b, B, 2): every multiple-choice prompt shows its labels on purpose (Piyo learning,
                # 2026-12-13: answers=["b"] failed on the question's own "b)")
                found[answer] = {"word": answer, "found": False, "how": "option label"}
            elif answer not in found:
                at = re.search(r"(?<!\w)" + re.escape(answer.casefold()) + r"(?!\w)", folded)
                found[answer] = ({"word": answer, "found": True, "how": "written", "form": answer} if at else
                                 {"word": answer, "found": False})
        out = [{k: v for k, v in found[a].items() if k in ("word", "found", "how", "form")} for a in answers]
        reasons = self._leaks([found[a] for a in answers], text, prompt=True)
        return {"mode": PROMPT, "pass": not reasons, "reasons": reasons, "text": text, "answers": out}

    def _look(self, text, out, targets, avoid, resolve):
        """`out` with the targets and banned words looked for in `text`, as the tokenizer reads it."""
        from app import analyzer
        tokens = [t for t in self.tokenizer.tokenize(text.replace("\r\n", "\n"))
                  if analyzer.has_target_language(t[0], self.language) or analyzer.has_target_language(t[2],
                                                                                                      self.language)]
        kana = self._kana_nodes(text) if self.japanese else None
        layout = _layout(kana) if kana else None       # once a text, never once a word
        out = dict(out, text=text, lemmas=[{"surface": s, "lemma": l, "reading": r}
                                           for l, r, s, _o in tokens[:LEMMAS_SHOWN]])
        out["targets"] = [self._find(word, text, tokens, kana, resolve, True, layout) for word in targets]
        out["avoid"] = []
        for word in avoid:
            found = self._find(word, text, tokens, kana, resolve, False, layout)
            out["avoid"].append({"word": word, "present": found["found"],
                                 **({"form": found["form"], "how": found["how"]} if found["found"] else {})})
        return out

    def _kana_nodes(self, text):
        """[(kana, surface, pos1)] per tagger node of `text`, the kana folded to hiragana (a symbol, or a node with no
        reading, None: no reading runs across it)."""
        from app.anki_match import fold_kana
        out = []
        for node in self.tokenizer.tagger(text):
            surface = node.surface
            kana = getattr(node.feature, "kana", None) or (surface if _KANA_ONLY.fullmatch(surface or "") else None)
            if getattr(node.feature, "pos1", "") in ("補助記号", "記号", "空白") and not _KANA_ONLY.fullmatch(surface):
                kana = None
            out.append((fold_kana(kana) if kana else None, surface, getattr(node.feature, "pos1", "")))
        return out

    def _find(self, word, text, tokens, kana, resolve, near, layout=None):
        """Where `word` is in the text -> {"word", "found"} and, when found, "how" — lemma (the word itself, any
        form: "spelling" says same, kana, or other: another kanji, a reading_error candidate), written (its own
        spelling inside a longer word), reading (its reading at a word's start, written otherwise: kana alone or
        other kanji) or near_reading (`near` only: a reading one kana off, two from five up — the word misread, or
        another word) — "form" (the text as written) and "note". `layout`: `_layout(kana)`, made once a text."""
        from app.anki_match import fold_kana
        out = {"word": word, "found": False}
        key, phrase, _look, reading = resolve(self.tokenizer, self.language, word)
        own = self.tokenizer.tokenize(word)
        lemmas = (key[0],) if key else tuple(phrase or ())
        n = len(lemmas)
        first = lemmas[0] if n else None
        for i in range(len(tokens) - n + 1) if n else ():
            if tokens[i][0] != first and (tokens[i][3] or tokens[i][2]) != first:
                continue                                # (the run's first token decides most: no run built)
            run = tokens[i:i + n]
            # by its lemma, or by its own dictionary spelling (臭い, a word of its own to the card matching, is
            # 匂い's lemma to the tagger: written 臭い, it is the word)
            if all(t[0] == lemma or (t[3] or t[2]) == lemma for t, lemma in zip(run, lemmas)):
                spelling = _spelling(run, own)
                out.update(found=True, how="lemma", form="".join(t[2] for t in run), spelling=spelling)
                if spelling == "other":
                    out["note"] = "the word, written with other kanji: a reading_error candidate"
                return out
        if len(word) >= 2 and word in text:
            out.update(found=True, how="written", form=word, note="the word as written, though the tokenizer read "
                                                                  "the text otherwise (inside a longer word?)")
            return out
        if not (kana and reading):
            return out
        want = fold_kana(reading)
        starts, joined, sorted_ends, ends = layout or _layout(kana)

        def joins(i, end):
            """May the span from node `i` to `end` be one word? Never from a particle or an auxiliary (は自由 is no
            はいゆう, これはしない holds no はし), and over two or more nodes only in kana the tagger cut otherwise
            (はいゆう read はい + ゆうに, ちょうちゃく ちょう + ちゃく) — never pieces of other words joined."""
            if kana[i][2] in GRAMMAR:
                return False
            covered = bisect.bisect_left(starts, end) - i       # the nodes from `i` that start before `end`
            return covered == 1 or bool(_KANA_ONLY.fullmatch(_cover(kana, starts, i, end)))
        at = joined.find(want)
        while at != -1:
            # at a word's start; ending at a word's end too, or mid-word only in kana (`joins`) — never inside a
            # kanji word (政治 is no part of 誠実, 今日 none of 教育)
            i, end = bisect.bisect_left(starts, at), at + len(want)
            if i < len(starts) and starts[i] == at and kana[i][0] and joins(i, end) and (
                    end in ends or (len(want) >= 3 and _KANA_ONLY.fullmatch(_cover(kana, starts, i, end)))):
                out.update(found=True, how="reading", form=_cover(kana, starts, i, end),
                           note="the word's reading, written otherwise (kana alone or other kanji): a reading_error "
                                "candidate")
                return out
            at = joined.find(want, at + 1)
        if not near or len(want) < NEAR_KANA:
            return out
        most = 1 if len(want) <= NEAR_KANA else 2
        best = None                 # (distance, length off, node, end): the closest whole-word span
        for i in _near_starts(joined, starts, want, most):
            start = starts[i]
            if not kana[i][0]:
                continue
            for end in _near_ends(sorted_ends, start, len(want)):
                window = joined[start:end]
                if "\x00" in window or window == want or not joins(i, end):
                    continue
                d = _distance(window, want)
                if d <= most and (best is None or (d, abs(len(window) - len(want))) < best[:2]):
                    best = (d, abs(len(window) - len(want)), i, end)
        if best:
            out.update(found=True, how="near_reading", form=_cover(kana, starts, best[2], best[3]),
                       note="close to the word's reading: the word misread (reading_error), or another word — "
                            "judge which")
        return out

    def _check(self, text, mode):
        from app import analyzer
        sentences, new_words, known_used, recent_used = [], {}, {}, {}
        counted = new_uses = 0
        lang = self.language
        for s_text, tokens in self.tokenizer.tokenize_sentences(text.replace("\r\n", "\n")):
            skip = analyzer.unoffered(s_text, tokens) if self.rule else ()
            present = {}
            for t_no, (lemma, reading, surface, orth) in enumerate(tokens):
                if not (analyzer.has_target_language(lemma, lang) or analyzer.has_target_language(surface, lang)):
                    continue        # markup, numbers, ASCII — never a word (the list skips them too)
                if t_no in skip:
                    continue        # a one-character word the list can't offer here: nothing to learn
                counted += 1
                key = (lemma, reading)
                present.setdefault(key, orth or surface)
                if self._known(key):
                    known_used.setdefault(key, orth or surface)
                    if key in self.recent:
                        recent_used.setdefault(key, orth or surface)
                else:
                    new_uses += 1
            if any(key in self.view.parts and self.view.rare(key) for key in present):
                # a rare compound counts as its parts, as in the report (never its own parts against itself)
                units = {unit for key in present for unit in self.view.units(key)}
                new = [unit for unit in units if not self._known(unit) and analyzer.single_kind(unit, self.rule) != 1]
                new = [(unit, present.get(unit, unit[0])) for unit in new]
            else:
                new = [(key, shown) for key, shown in present.items() if not self._known(key)]
            entry = []
            for key, shown in new:
                why = ("upcoming" if key in self.upcoming else "easy noun" if self.easy_noun(key, shown) else None)
                word = {"word": shown, "lemma": key[0], "reading": key[1], "allowed": why is not None,
                        "why": why or "not on the learner's upcoming list and not an easy common noun"}
                entry.append(word)
                new_words.setdefault(key, word)
            sentences.append({"text": s_text, "new": entry})
        share = (new_uses / counted) if counted else 0.0
        reasons = self._reasons(mode, sentences, new_words, share)
        return {"pass": not reasons, "reasons": reasons, "mode": mode, "sentences": sentences,
                "new_words": list(new_words.values()), "new_share": round(share, 4), "words": counted,
                "known_used": len(known_used), "recent_used": [shown for _key, shown in
                                                               sorted(recent_used.items(),
                                                                      key=lambda kv: self.recent[kv[0]])]}

    @staticmethod
    def _reasons(mode, sentences, new_words, share):
        reasons = []
        if not any(s["text"] for s in sentences):
            return ["There is no Japanese or Chinese text to check. Write the reply in the learner's language."]
        for no, sentence in enumerate(sentences, 1):
            new = sentence["new"]
            if len(new) > 1:
                names = "、".join(w["word"] for w in new)
                reasons.append(f"Sentence {no} has {len(new)} words the learner doesn't know ({names}). Keep at most "
                               f"one: replace {new[-1]['word']} with a word they know, or split the sentence.")
        for word in new_words.values():
            if not word["allowed"]:
                reasons.append(f"{word['word']} is new to the learner and isn't one of their upcoming words or an "
                               f"easy everyday noun. Replace it with a word they know.")
        if mode == "chat" and len(new_words) > 1:
            names = "、".join(w["word"] for w in new_words.values())
            reasons.append(f"A chat reply may bring in one new word; this one has {len(new_words)} ({names}). Keep "
                           f"the one that matters most and replace the others with words they know.")
        if mode == "reading" and share >= READING_SHARE:
            reasons.append(f"New words are {share:.1%} of this reading; keep them under {READING_SHARE:.0%}. Replace "
                           f"some with words the learner knows, or make the reading longer with known words.")
        return reasons


# --- a produce round's words in a text (`Checker._look`) ------------------------------------------------------------ #
_KANA_ONLY = re.compile(f"[{KANA}]+")
_HAN_ONE = re.compile(f"[{HAN}]")
GRAMMAR = ("助詞", "助動詞")          # a reading span never starts on one (`Checker._find`)
WORDS_MOST = 10                 # targets or banned words one check looks for, at most
WORD_CHARS = 30                 # one of them, at most
LOOK_CHARS = 4000               # a text looked through for them, at most (a drill's line and brief, an answer: ~200)
# A kanji of a produce round's word gives it away in a draft (PROVISIONAL rule; measured with the known-words test
# data and the spoken ranks' 1-10,000 as targets, TheForge tracks/cli/reviews/piyo-pa-register.md) when it is the
# word's only kanji (手, 食べる: the kanji is its spelling) or is not among the COMMON_KANJI commonest kanji of everyday
# speech — each kanji's words in the spoken ranks' top COMMON_KANJI_FROM, weighted 1 / rank
# (reference_data.spoken_ranks). 跳 of 跳躍 gives it away; 時 of 時間 (その時), 人 of 人生 (大人) and 日 of 毎日 (今日)
# don't.
COMMON_KANJI = 500
COMMON_KANJI_FROM = 20000
_COMMON = {}                    # "kanji" -> the COMMON_KANJI commonest, read once


def common_kanji():
    """The COMMON_KANJI commonest kanji of everyday speech (`gives_away`), read once a process."""
    found = _COMMON.get("kanji")
    if found is None:
        from collections import Counter
        from app import reference_data
        weights = Counter()
        for word, rank in reference_data.spoken_ranks().items():
            if 0 < rank <= COMMON_KANJI_FROM:
                for kanji in set(_HAN_ONE.findall(word)):
                    weights[kanji] += 1.0 / rank
        found = _COMMON["kanji"] = frozenset(k for k, _w in weights.most_common(COMMON_KANJI))
    return found


def gives_away(word, kanji):
    """Does `kanji`, one of `word`'s, give the word away when a draft shows it? Its only kanji, or a rarer one."""
    return len(set(_HAN_ONE.findall(word))) == 1 or kanji not in common_kanji()


def _kana_run(surfaces, want, grammar):
    """The tagger nodes' text (`surfaces`, in order) that writes the kana `want` (hiragana) as whole nodes in kana
    alone, from a node's start to a node's end, never starting on a particle or an auxiliary (`grammar`, per node:
    GRAMMAR, as `_find`'s reading scan) -> that text, or None: ぼうけん in 冒険（ぼうけん）, never か of ですか nor a
    reading under a kanji word. Two loops over a prompt's ~50 nodes, a run stopping at `want`'s length."""
    from app.anki_match import fold_kana
    folded = [fold_kana(s) if _KANA_ONLY.fullmatch(s or "") else None for s in surfaces]
    for i, first in enumerate(folded):
        joined = ""
        for j in range(i, len(folded)) if first and not grammar[i] else ():
            if folded[j] is None:
                break
            joined += folded[j]
            if len(joined) >= len(want):
                if joined == want:
                    return "".join(surfaces[i:j + 1])
                break
    return None


def _layout(kana):
    """`_kana_nodes`' kana joined -> (each node's start, the joined kana — "\x00" for a node with none —, the node
    ends in order, the same as a set): the reading scans' one view of a text."""
    starts, ends, pieces, pos = [], [], [], 0
    for k, *_rest in kana:
        starts.append(pos)
        piece = k if k else "\x00"
        pieces.append(piece)
        pos += len(piece)
        ends.append(pos)
    return starts, "".join(pieces), ends, set(ends)


def _near_starts(joined, starts, want, most):
    """The nodes (indices into `starts`, in order) a span within `most` edits of `want` may start at: of `most` + 1
    pieces of `want`, one stays whole in such a span (pigeonhole), within `most` places of where `want` holds it — so
    only the starts near a piece found (str.find) are looked at (a one-kana piece finds many; 4,000 characters with
    ten 5-kana readings: 448 distances in all)."""
    size, out = len(want) // (most + 1), set()
    for n in range(most + 1):
        offset = n * size
        piece = want[offset:offset + size] if n < most else want[offset:]
        at = joined.find(piece)
        while at != -1:
            lo = bisect.bisect_left(starts, at - offset - most)
            hi = bisect.bisect_right(starts, at - offset + most)
            out.update(range(lo, hi))
            at = joined.find(piece, at + 1)
    return sorted(out)


def _near_ends(ends, start, length):
    """The ends (sorted) of the spans from `start` one kana either side of `length` long: the near-reading scan's
    only windows, found by position before any slice is taken (a 3,000-character text: 3.95 s before, every end)."""
    return ends[bisect.bisect_left(ends, start + max(1, length - 1)):bisect.bisect_right(ends, start + length + 1)]


_OPTION = re.compile(r"[A-Za-z0-9]")    # a multiple-choice answer given as its option's label

def _words_of(values):
    """The targets or banned words a check is given, each stripped (NFKC), once; a lone string is one word. Too many
    or too long -> ValueError saying what to do."""
    if not values:
        return []
    if isinstance(values, str):
        values = [values]
    out = []
    for value in values:
        word = unicodedata.normalize("NFKC", str(value or "")).strip()
        if word and word not in out:
            out.append(word)
    if len(out) > WORDS_MOST:
        raise ValueError(f"At most {WORDS_MOST} target or banned words in one check.")
    for word in out:
        if len(word) > WORD_CHARS:
            raise ValueError(f"A target or banned word is one word, {WORD_CHARS} characters at most, not "
                             f"\"{word[:20]}…\".")
    return out


def _own_tokens(tokenizer, _language, word):
    """`resolve` without the card matching: one token is that word, more are a run of lemmas."""
    tokens = tokenizer.tokenize(word)
    if len(tokens) == 1:
        return tuple(tokens[0][:2]), None, None, tokens[0][1]
    return None, (tuple(t[0] for t in tokens) or None), None, "".join(t[1] for t in tokens)


def _spelling(run, own):
    """How a target found by its lemma is written against its own spelling: same, kana (written in kana alone where
    the word has kanji) or other (other kanji: 匂い for 臭い, both におい — a reading_error candidate)."""
    by_lemma = {t[0]: (t[3] or t[2]) for t in own}
    seen = "same"
    for lemma, _reading, surface, orth in run:
        want, got = by_lemma.get(lemma), orth or surface
        if want is None or unicodedata.normalize("NFKC", got) == unicodedata.normalize("NFKC", want):
            continue
        if _KANA_ONLY.fullmatch(surface) and not _KANA_ONLY.fullmatch(want):
            seen = "kana"
        else:
            return "other"
    return seen


def _cover(kana, starts, first, end):
    """The text as written of the tagger nodes from `first` that the reading span up to `end` covers."""
    out = []
    for i in range(first, len(kana)):
        if starts[i] >= end:
            break
        out.append(kana[i][1])
    return "".join(out)


def _distance(a, b):
    """Levenshtein distance of two short kana strings."""
    row = list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        prev, row[0] = row[0], i
        for j, cb in enumerate(b, 1):
            prev, row[j] = row[j], min(row[j] + 1, row[j - 1] + 1, prev + (ca != cb))
    return row[-1]


# --- Chinese: jieba's own tags and counts, read once (analyzer.chinese_verb reads the same table) ---------------- #
_ZH_RANKS = {}


def _zh_tag(word):
    from app import analyzer
    analyzer.chinese_verb(word)                      # loads analyzer._ZH_TAGS once
    return str((analyzer._ZH_TAGS[0] if analyzer._ZH_TAGS else {}).get(word) or "")


def _zh_rank(word):
    """`word`'s place among jieba's dictionary words by count, 1 the commonest; a word it lacks is past every rank."""
    if not _ZH_RANKS:
        import jieba
        jieba.dt.check_initialized()
        top = sorted(((count, w) for w, count in jieba.dt.FREQ.items() if count > 0), reverse=True)
        _ZH_RANKS.update((w, at) for at, (_count, w) in enumerate(top[:EASY_ZH_RANK * 2], 1))
    return _ZH_RANKS.get(word, EASY_ZH_RANK * 2 + 1)


_CHECKERS = {}


def check_text(text, language, mode="chat", upcoming=None):
    """`Checker.check` on a Checker kept for `language` (made on the first call; `upcoming` replaces its upcoming
    words when given) — re-reading the known words when KnownWord.json changed."""
    checker = _CHECKERS.get(language)
    if checker is None:
        checker = _CHECKERS[language] = Checker(language, upcoming or ())
    else:
        checker.refresh()
        if upcoming is not None:
            checker.upcoming = set(upcoming)
    return checker.check(text, mode)
