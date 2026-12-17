"""Write app/assets/settings_passages/<lang>.json (DEV ONLY — run again when the analyzer's words change).

Why this exists
---------------
Settings' chapter *What counts as one word?* (the Settings revamp S5) shows a short real passage with its words marked,
above three switches — **Names** (logic.ignore_names), **Idioms** (logic.phrase_rows, Japanese only) and **Songs**
(logic.count_song_lyrics) — and *N words to learn here* under it. The window never loads a tokenizer, so every cut is
made here, ahead of time, by the app's own counting, and shipped as JSON.

How a cut is made — no word rule of this script's own
-----------------------------------------------------
The passage's source files (real files of tests/Test Resources/<lang>/, whole: a song is found by its repeats across a
show's episodes) are copied into a library of their own in a temp folder and indexed by the token store
(`token_index.reconcile_language`: the tokenizer, its joins, the names tables, the set phrases). Then, as a Generate
does before its list:
  - the songs: `analyzer.song_sentences` (app/song_lines.py's rule: ♪ lines, .ass song styles, runs of lines that
    recur across episodes) — a song line holds no word while Songs is Skip (`analyzer.blank_songs`);
  - the words to learn: `token_index.preview_frequencies` with every switch of the cut handed in and an empty
    known-words list — the Rarity readout's recipe, which is Generate's (the ignore set with the library's names under
    Names: Skip, one-character words by "List one-kanji words only when they're dictionary words", the set phrases'
    rows and the uses their bound words give them);
  - each word in the line: a token is marked when its row ("lemma|reading") is among those words with uses left, and
    it is no one-kanji piece there (`analyzer.bound_uses`) and no word that lives only inside a set phrase met there
    (`phrases.bound_at`) — the walk's per-token test (analyzer.main's `_class_of`);
  - the set phrases (Idioms: One word): the store's matches in that sentence (`Store.phrase_matches`, as Generate reads
    them), each marked whole when its row is among the words to learn.
No cut decides a split, a join, a name, a set phrase or a song itself. The default value of every other setting
(settings_manager.DEFAULT_SETTINGS) holds; nothing reads the developer's settings.json, library or token store.

The JSON
--------
{"format": 1, "language", "names": does Names change a cut, "songs": does Songs,
 "lines": [{"text", "song": a song line by the rule above, "source": its file's name}, …],
 "cuts": {"<n><p><s>": {"spans": [[line, start, end, "word" | "phrase"], …] (sorted), "count": int}, …}}
Key digits: n = ignore_names (1 Skip, 0 Learn), p = phrase_rows (1 One word, 0 Their parts; Chinese always 0),
s = count_song_lyrics (1 Learn, 0 Skip). `start` / `end` are character offsets in the line's text. Spans never overlap:
a set phrase's span covers its words, so a word still counted inside it (the list keeps a phrase's words as rows of
their own: a phrase row is additive) is counted but not marked on its own.
`count` is the distinct words to learn in the whole passage — distinct rows ("lemma|reading", a phrase by its own
row), not spans: a word met twice counts once, and a word counted inside a marked phrase counts too.

    python scripts/build_settings_passages.py
"""
import copy
import json
import os
import shutil
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)
RESOURCES = os.path.join(ROOT, "tests", "Test Resources")
OUT_DIR = os.path.join(ROOT, "app", "assets", "settings_passages")
FORMAT = 1

# Each language's passage: (the line as Settings shows it, its file under tests/Test Resources/<lang>/). A line is found
# in its file by its plain text (song_lines.plain: no spaces, punctuation or ♪), so the display may drop a ♪ or a 。.
# The folders the line's file sits beside go into the library too (a song is found across a show's episodes).
PASSAGES = {
    "ja": [
        ("立川さんが駅で待ってるって。", "readings_sample.srt"),
        ("先生の話を聞いて、やっと腑に落ちた。", "phrases_sample.srt"),
        ("試合に勝って、大手を振って帰れますね。", "readings_sample.srt"),
        ("夜明けの風が背中を押す", "songs_show/Hoshi Matsuri - 01.ja.srt"),
    ],
    "zh": [
        ("今天我们要去台北的夜市吃东西。", "night_market.srt"),
        ("味道真的很好，我觉得这个价格很合理。", "night_market.srt"),
        ("清晨的风吹过我的脸", "songs_show/Xingxing Jie - 01.zh.srt"),
    ],
}


def combos(language):
    """The cut keys of `language`: n, p, s each 1 / 0 (module docstring); Chinese has no Idioms switch (p = 0)."""
    phrase = (1, 0) if language == "ja" else (0,)
    return [f"{n}{p}{s}" for n in (1, 0) for p in phrase for s in (1, 0)]


def _settings(key):
    """The defaults with the cut's three switches."""
    settings = copy.deepcopy(_defaults())
    settings["logic"].update(ignore_names=key[0] == "1", phrase_rows=key[1] == "1", count_song_lyrics=key[2] == "1")
    return settings


def _defaults():
    from app import settings_manager
    return settings_manager.DEFAULT_SETTINGS


def _library(root, language):
    """The passage's source files copied into a library under `root` -> (data dir, [path], {source: path})."""
    data_dir = os.path.join(root, "data", language)
    sources = {}
    for _text, source in PASSAGES[language]:
        if source in sources:
            continue
        src = os.path.join(RESOURCES, language, source)
        folder = os.path.dirname(source)
        if folder:                              # a show: every episode, one work folder
            dest = os.path.join(data_dir, "HighPriority", folder)
            if not os.path.isdir(dest):
                shutil.copytree(os.path.dirname(src), dest)
        else:                                   # a file: a work of its own
            dest = os.path.join(data_dir, "HighPriority", os.path.splitext(source)[0])
            os.makedirs(dest, exist_ok=True)
            shutil.copy(src, dest)
        sources[source] = os.path.join(dest, os.path.basename(source))
    paths = sorted(os.path.join(d, f) for d, _dirs, files in os.walk(data_dir) for f in files)
    return data_dir, paths, sources


def _sentence(store, path, text):
    """(sentence number, its text, its tokens) of `text` in the store's reading of `path`, found by its plain text."""
    from app import song_lines
    want = song_lines.plain(text)
    for no, (s_text, tokens) in enumerate(store.file_tokens(path)):
        if song_lines.plain(s_text) == want:
            return no, s_text, [tuple(t) for t in tokens]
    raise LookupError(f"{text!r} is no sentence of {os.path.basename(path)}")


def cut(language):
    """{"format", "language", "names", "songs", "lines", "cuts"} — the passage of `language` under every switch, as the
    module docstring says — plus "rows": {key: [the counted rows, sorted]} (the shape checks'; not shipped)."""
    from app import analyzer, phrases, token_index as ti
    held_root, held_sanitize = os.environ.get("SURASURA_TEST_ROOT"), analyzer.SANITIZE_JA
    with tempfile.TemporaryDirectory(prefix="settings-passages-") as root:
        os.environ["SURASURA_TEST_ROOT"] = root     # every read of settings / user files / the store: this folder's
        analyzer.SANITIZE_JA = True                 # as analyzer.main sets it
        store = None
        try:
            data_dir, paths, sources = _library(root, language)
            db = os.path.join(root, f"store_{language}.db")
            ti.reconcile_language(language, paths, path=db)
            store = ti.open_store(language, db)
            songs = analyzer.song_sentences([(p, "high", 10, "subtitle") for p in paths], data_dir, store, None,
                                            language)
            user_files = os.path.join(root, "User Files", language)
            os.makedirs(user_files, exist_ok=True)
            phrase_set = phrases.load() if language == "ja" else None

            lines = []
            for text, source in PASSAGES[language]:
                path = sources[source]
                no, s_text, tokens = _sentence(store, path, text)
                spans = analyzer.word_spans(text, tokens)
                matches = []
                held = store.phrase_matches([path]).get(path) if language == "ja" else None
                if held:
                    flat = iter(held[1])
                    matches = [(start, end, index) for number, start, end, index in zip(flat, flat, flat, flat)
                               if number == no]
                lines.append({"text": text, "song": no in set(songs.get(path, ())),
                              "source": os.path.basename(source), "s_text": s_text, "tokens": tokens,
                              "spans": spans, "matches": matches})

            store.keep_song_counts(songs)       # each file's share of the songs, as a Generate keeps it
            cuts, rows = {}, {}
            for key in combos(language):
                settings = _settings(key)
                for name in ("names_recurring", "names_kanji", "names_work_terms"):   # as `read_previews` sets them,
                    analyzer.LOGIC[name] = bool(settings["logic"].get(name, True))           # never a settings.json's
                store.songs_out = None              # the counts read the cut's Songs switch, as the readout does
                freqs = ti.preview_frequencies(store, language, user_files, settings=settings, lengths=False)
                unknown = {name for name, n in (freqs or {}).get("unknown", ()) if n > 0}
                skip_singles = language == "ja" and ti.singles_rule(settings)
                marks, counted = [], set()
                for i, line in enumerate(lines):
                    if line["song"] and key[2] == "0":
                        continue                    # a song line left out: no words (blank_songs)
                    tokens, spans = line["tokens"], line["spans"]
                    out = set(analyzer.bound_uses(line["s_text"], tokens)) if skip_singles else set()
                    covered = []
                    if key[1] == "1" and phrase_set is not None:
                        for start, end, index in line["matches"]:
                            phrase = phrase_set.entry(index)
                            out.update(start + k for k in phrases.bound_at(phrase))
                            name = phrase.word + "|" + phrase.reading
                            if name not in unknown:
                                continue
                            counted.add(name)
                            at = [spans[k] for k in range(start, end) if spans[k] is not None]
                            marks.append([i, at[0][0], at[-1][1], "phrase"])
                            covered.append((start, end))
                    for k, token in enumerate(tokens):
                        name = f"{token[0]}|{token[1]}"
                        if k in out or name not in unknown:
                            continue
                        if spans[k] is None:
                            raise LookupError(f"{token[2]!r} isn't in {line['text']!r}: the display drops a word")
                        counted.add(name)
                        if not any(start <= k < end for start, end in covered):
                            marks.append([i, spans[k][0], spans[k][1], "word"])
                marks.sort()
                cuts[key] = {"spans": marks, "count": len(counted)}
                rows[key] = sorted(counted)
        finally:
            if store is not None:
                store.close()
            analyzer.SANITIZE_JA = held_sanitize
            if held_root is None:
                os.environ.pop("SURASURA_TEST_ROOT", None)
            else:
                os.environ["SURASURA_TEST_ROOT"] = held_root

    def _differs(digit):
        """Does flipping the key's `digit` ever change a cut?"""
        flip = {"0": "1", "1": "0"}
        return any(cuts[k] != cuts.get(k[:digit] + flip[k[digit]] + k[digit + 1:], cuts[k]) for k in cuts)

    return {"format": FORMAT, "language": language, "names": _differs(0), "songs": _differs(2),
            "lines": [{"text": line["text"], "song": line["song"], "source": line["source"]} for line in lines],
            "cuts": cuts, "rows": rows}


def shipped(data):
    """`cut`'s answer as the JSON ships it (the shape checks' rows left out)."""
    return {k: v for k, v in data.items() if k != "rows"}


def main():
    os.makedirs(OUT_DIR, exist_ok=True)
    for language in PASSAGES:
        data = cut(language)
        with open(os.path.join(OUT_DIR, f"{language}.json"), "w", encoding="utf-8") as f:
            json.dump(shipped(data), f, ensure_ascii=False, indent=1)
            f.write("\n")
        print(language, {key: c["count"] for key, c in data["cuts"].items()})


if __name__ == "__main__":
    with tempfile.TemporaryDirectory(prefix="settings-passages-") as _root:
        os.environ["SURASURA_TEST_ROOT"] = _root    # set before app is imported: never the developer's settings.json
        main()
