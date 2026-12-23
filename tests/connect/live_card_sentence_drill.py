"""CARD-DRILL's proof on DevTest: the sentence pressed on the journey is the card's, letter for letter, through the real
Anki Miner (never run by the suites; by hand, under `with-lock.sh anki`, Anki open — the drill loads DevTest and puts the
profile back at the end).

    ANKI_MINER_HOME=<a throwaway home> python tests/connect/live_card_sentence_drill.py --profile DevTest --miner <AnkiMiner.exe>

- A scratch library (`SURASURA_TEST_ROOT`): an episode with its test video, a book, and a book with its audiobook and
  that audio's own subtitle, all written here, taken in by a real look; a real Generate; the page's data as the journey
  draws it. Each press sends what the page sends for that line (`_page`), through the door's own route.
- Connect's own run (`runner.run`) then makes the cards: pick, Anki Miner, the record, Card sound. Read back from Anki:
  the card's Sentence beside the line pressed (`bare`: letter for letter, the page's own edge marks aside), and how long
  its sound is.
- `move`: pressed on one line, then on another before Connect looked; `queued`: moved once Connect had its job; `swap`:
  ⇄ of the card just made. A line inside a speech the narrator says in one go: with another new word in it the card is
  silent, and Card sound leaves it so; with none it keeps the narrator's clip. Its text is the line alone both ways.

`getActiveProfile == "DevTest"` before anything and before teardown. The cards go in a deck of the drill's own, refused
when it is there already; teardown deletes that deck's notes, the deck, and the media this run added, counted to 0.
"""
import argparse
import base64
import gzip
import html
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time

REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
DECK = "Surasura Card Drill"
SHOW, PLAIN, HEARD = "灯台の町", "北の港の物語", "南の島の物語"
EPISODE = ["ツェダカの鍛冶職人を引き抜け", "我らがジャイアントギルドにな", "腕のいい鍛冶職人を探している。", "早くその手綱を引け",
           "馬が暴れだすぞ", "彼は手綱を握っていた。", "古い城壁が見える。", "敵は城壁の前にいる。"]
BOOK = ["「灯台守だ！」", "「あの灯台守を呼び戻せ。報酬は惜しむな。」", "「待て。……羅針盤が狂っている。」", "夜になると……砂浜に足跡が残っていた。",
        "二人は桟橋で船を待った。", "古い桟橋は雨に濡れていた。"]
AUDIO = ["丘の上に風車が立っている。", "「この縄梯子を使え。財宝は船の底だ。」", "「お前の望遠鏡を貸せ。早くしろ。」", "窓の外で稲妻が光った。",
         "「あの風車を見ろ。早くしろ。早く見ろ。」"]
# (name, the word pressed, the file's kind, the lines pressed in order, how)
CASES = [("subtitle, an order", "鍛冶職人", SHOW, [EPISODE[0]], "add"),
         ("subtitle, moved", "手綱", SHOW, [EPISODE[5], EPISODE[3]], "move"),
         ("subtitle, moved once queued", "城壁", SHOW, [EPISODE[6], EPISODE[7]], "queued"),
         ("book, inside a speech", "灯台守", PLAIN, ["あの灯台守を呼び戻せ。"], "add"),
         ("book, …… first", "羅針盤", PLAIN, ["……羅針盤が狂っている。"], "add"),
         ("book, …… inside", "足跡", PLAIN, ["夜になると……砂浜に足跡が残っていた。"], "add"),
         ("book, moved", "桟橋", PLAIN, [BOOK[4], BOOK[5]], "move"),
         ("audiobook, its own cue", "風車", HEARD, [AUDIO[0]], "add"),
         ("audiobook, a speech with another new word", "縄梯子", HEARD, ["この縄梯子を使え。"], "add"),
         ("audiobook, a speech with none", "望遠鏡", HEARD, ["お前の望遠鏡を貸せ。"], "add"),
         ("subtitle, ⇄", "鍛冶職人", SHOW, [EPISODE[2]], "swap"),
         ("audiobook, ⇄ to a short line, a speech with none", "風車", HEARD, ["あの風車を見ろ。"], "swap")]
NEW = ("鍛冶", "職人", "手綱", "城壁", "灯台守", "羅針盤", "足跡", "桟橋", "風車", "縄梯子", "財宝", "望遠鏡", "報酬", "ギルド")


def say(*parts):
    print(*parts, flush=True)


def bare(line):
    """A line without what the page shows around it: the 。 it closes a caption with, a speech's quote marks, the dots
    that lead it in (Anki Miner gives them to the sentence before: `book_units`)."""
    return line.strip("「」。…")


def plain(value):
    return html.unescape(re.sub(r"<[^>]+>", "", value or "")).strip()


def _files(src):
    """The episode with its video, the two books and the audiobook with its own subtitle."""
    from ebooklib import epub
    show = os.path.join(src, "Shows", SHOW)
    os.makedirs(show)
    os.makedirs(os.path.join(src, "Books", HEARD))

    def stamp(s):
        return f"{int(s) // 3600:02d}:{int(s) // 60 % 60:02d}:{int(s) % 60:02d},{int(round(s * 1000)) % 1000:03d}"

    def srt(path, rows):
        with open(path, "w", encoding="utf-8") as f:
            f.write("\n".join(f"{n}\n{stamp(a)} --> {stamp(b)}\n{t}\n" for n, (a, b, t) in enumerate(rows, 1)))
    at = [2, 3.96, 12, 20, 21.96, 30, 36, 42]           # an order's next line starts at once: the pair he reported
    srt(os.path.join(show, f"{SHOW} - 01.ja.srt"), [(a, a + 1.9, t) for a, t in zip(at, EPISODE)])
    run = lambda *args: subprocess.run(["ffmpeg", "-v", "error", "-y", *args], check=True)       # noqa: E731
    run("-f", "lavfi", "-i", "testsrc2=s=320x180:r=10:d=50", "-f", "lavfi", "-i", "sine=f=330:d=50", "-shortest",
        os.path.join(show, f"{SHOW} - 01.mkv"))
    with open(os.path.join(REPO, "tests", "Test Resources", "ja", "books", "toshisyun_book.txt"), encoding="utf-8") as f:
        more = [t.strip("　 \n") for t in f if t.strip("　 \n")][2:]
    for title, own in ((PLAIN, BOOK), (HEARD, AUDIO)):
        book = epub.EpubBook()
        book.set_identifier("card-drill-" + title)
        book.set_title(title)
        book.set_language("ja")
        parts = []
        for n in range(1, 5):
            c = epub.EpubHtml(title=f"第{n}章", file_name=f"c{n}.xhtml", lang="ja")
            c.content = "<html><body>" + "".join(f"<p>{p}</p>" for p in (own if n == 1 else []) + more) + "</body></html>"
            book.add_item(c)
            parts.append(c)
        book.toc = parts
        book.add_item(epub.EpubNcx())
        book.add_item(epub.EpubNav())
        book.spine = ["nav"] + parts
        epub.write_epub(os.path.join(src, "Books", title + ".epub"), book)
    said, clock = [], 1.0
    for p in AUDIO + more * 4:                          # as Anki Miner's units: a 「…」 whole, else a sentence
        for unit in [p.strip("「」")] if p.startswith("「") else re.findall(r"[^。]+。?", p):
            said.append((clock, clock + len(unit) / 6, unit))
            clock += len(unit) / 6 + 0.1
    srt(os.path.join(src, "Books", HEARD, HEARD + ".srt"), said)
    run("-f", "lavfi", "-i", f"sine=f=220:r=8000:d={max(clock + 5, 1260):.0f}", "-b:a", "16k", "-metadata",
        f"album={HEARD}", "-metadata", f"title={HEARD}", "-f", "mp4", os.path.join(src, "Books", HEARD, HEARD + ".m4b"))
    old = time.time() - 120
    for where, _d, names in os.walk(src, topdown=False):
        for path in [os.path.join(where, n) for n in names] + [where]:
            os.utime(path, (old, old))


def _page():
    """[(word, on a card, the line as the page shows it, the press's body)] of the journey's data for the last Generate."""
    from app import journey_render as jr
    out = []
    for chunk in jr.render("ja").chunks:
        data = json.loads(gzip.decompress(chunk).decode("utf-8"))
        for w in data["w"]:
            for ln in w[9] or ():
                src = data["src"][ln[1]]
                timed = len(ln) > 2 and isinstance(ln[2], (int, float))
                out.append((w[0], ln[0], {"lang": "ja", "word": w[0], "item": src[5], "line": ln[0], "at": 1,
                                          "line_id": f"{src[5]}:{round(ln[2] * 1000)}" if timed else "p1a2b3c4d"}))
    return out


def main():
    sys.path.insert(0, REPO)
    sys.stdout.reconfigure(encoding="utf-8")
    from app.path_utils import refuse_real_profile
    refuse_real_profile()
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--profile", required=True)
    ap.add_argument("--miner", required=True, help="Anki Miner's program")
    ap.add_argument("--url", default="http://127.0.0.1:8765")
    ap.add_argument("--back-to", default="User 1", help="the profile loaded at the end")
    ap.add_argument("--dry", action="store_true", help="the library, the Generate and the page's lines only: no Anki")
    a = ap.parse_args()
    home = os.path.realpath(os.environ.get("ANKI_MINER_HOME") or "")
    if a.profile != "DevTest" or not os.environ.get("ANKI_MINER_HOME") or \
            os.path.normcase(home) == os.path.normcase(os.path.realpath(r"C:\Users\Michael\.anki_miner")) or \
            os.path.normcase(home) == os.path.normcase(os.path.realpath(os.path.expanduser("~/.anki_miner"))):
        sys.exit("REFUSED: DevTest only, and ANKI_MINER_HOME at a home of its own (never the learner's)")
    root = tempfile.mkdtemp(prefix="card-drill-")
    os.environ["SURASURA_TEST_ROOT"] = root
    from app import anki_connect, cues
    from app.connect import door_routes, kick, library, runner, setup as connect_setup, swap
    from app.connect import ledger as ledger_mod
    from app.connect.ledger import Ledger
    from tests import cli_helpers as h, connect_helpers as c
    from tests.test_sentence_table import _generate_at
    from tests.test_sources_scan import _drive, _empty, _look
    kick.kick = lambda *_a, **_k: None                  # Connect is run here, never as a program of its own

    # --- the library, the known words, the list, the page's lines
    settings = {"target_language": "ja", "connect_enabled": True, "connect_every_word": True, "anki_connect_url": a.url,
                "connect_anki_miner_path": a.miner, "connect_trust_timing": True, "enable_junban": False,
                "junban_scope": "deck", "junban_deck": DECK, "anki_sync_decks": {"ja": [DECK]},
                "anki_sync_fields": {"ja": ["Expression"]}, "logic": {"selection": {"min_count": 1, "band": "native"}}}
    store, data_dir = _empty("ja")
    shutil.copytree(os.path.join(REPO, "templates"), os.path.join(root, "templates"), dirs_exist_ok=True)
    src = _drive("driveA")
    _files(src)
    h.write_settings(**settings)
    known = set()
    with store:
        _look(store, "ja", store.add_source(src), first=True)
        [audio] = [r[0] for r in store.conn.execute("SELECT id FROM items WHERE source_type = 'audio'")]
        if not library.paired_books(store):             # asked, not sure of itself: *Yes, its audiobook*
            store.pair_audiobook(audio, store._audiobook_rows(audio)[0][2]["audiobook"]["ask"])
        out = {"root": root, "paired": len(library.paired_books(store)), "cards": {}}
        rows = [store.item(i) for i in store.ids("now") + store.ids("soon")]
    for item in rows:
        path = os.path.join(data_dir, *item["rel_path"].split("/"))
        if os.path.isfile(path):
            timed = path.lower().endswith(cues.SUBTITLES)
            read = cues.read(path, "ja") if timed else None
            tokens = cues.tokens(read, "ja") if timed else cues.reading(path, "ja")[1]
            known |= {t.lemma for t in tokens if not any(t.lemma in n or n in t.lemma for n in NEW)}
    _data, user_files = c.dirs("ja")
    with open(os.path.join(user_files, "KnownWord.json"), "w", encoding="utf-8") as f:
        json.dump({"words": [{"dictForm": w, "knownStatus": "KNOWN"} for w in sorted(known)]}, f, ensure_ascii=False)
    _generate_at("ja", 2)
    page = _page()

    def body(word, line):
        """What the page sends for `line` under the word the list reads `word` as (鍛冶職人 may be listed as 職人)."""
        said = [(w, b) for w, text, b in page if bare(text) == bare(line) and (w in word or word in w)]
        return max(said, key=lambda x: len(x[0]))[1] if said else None
    missing = [(n, x) for n, w, _k, lines, _how in CASES for x in lines if body(w, x) is None]
    say("page:", len(page), "lines; not on it:", missing, "; paired:", out["paired"])
    if missing or a.dry:
        say(json.dumps([(w, t) for w, t, _b in page][:60], ensure_ascii=False))
        return 1 if missing else 0

    def ask(action, **params):
        return anki_connect.invoke(action, a.url, timeout=120, **params)

    def write(action, **params):
        with anki_connect.writer("CARD-DRILL", wait=60):
            return ask(action, **params)

    def on(profile):
        for _ in range(90):
            try:
                if ask("getActiveProfile") == profile:
                    return True
            except anki_connect.AnkiError:
                pass
            time.sleep(1)
        return False
    if ask("guiReviewActive"):
        sys.exit("REFUSED: someone is reviewing in Anki")
    if ask("getActiveProfile") != "DevTest":
        write("loadProfile", name="DevTest")
        on("DevTest")
    media = None
    try:
        if ask("getActiveProfile") != "DevTest":
            sys.exit("REFUSED: Anki isn't on DevTest")
        if DECK in ask("deckNames"):
            sys.exit(f"REFUSED: DevTest has a deck {DECK!r} already: look at it first")
        media = set(write("getMediaFilesNames", pattern="*"))
        write("createDeck", deck=DECK)
        from app import anki_sync
        first = anki_sync.sync("ja", a.url, [DECK], ["Expression"])
        connect_setup.checks(settings, "ja")
        out["setup"] = (str(first.error), connect_setup.anki_profile())
        if not os.path.abspath(ledger_mod.path()).startswith(os.path.abspath(root)) or \
                connect_setup.anki_profile() != "DevTest":
            sys.exit(f"REFUSED: the ledger or Connect's profile isn't the drill's {out['setup']}")

        def press(word, line, swapped=False):
            return (door_routes.swap_route if swapped else door_routes.card_route)(body(word, line), None)

        def card(got, word, line):
            """The ask's card as Anki holds it, beside the line pressed."""
            with Ledger() as ledger:
                row = swap._rows(ledger, "id = ?", (got["id"],))[0]
            info = ask("notesInfo", notes=[row["new_note"]])[0] if row.get("new_note") else None
            if not info:
                return {"pressed": line, "made": False, "state": row["state"], "why": row["why"]}
            value = {k: v["value"] for k, v in info["fields"].items()}
            sentence, sound = plain(value["Sentence"]), re.search(r"\[sound:([^\]]+)\]", value.get("SentenceAudio") or "")
            seconds = None
            if sound:
                path = os.path.join(root, "heard" + os.path.splitext(sound.group(1))[1])
                with open(path, "wb") as f:
                    f.write(base64.b64decode(write("retrieveMediaFile", filename=sound.group(1))))
                seconds = float(subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of",
                                                "csv=p=0", path], capture_output=True, text=True).stdout or 0)
            return {"pressed": body(word, line)["line"], "sentence": sentence, "equal": bare(sentence) == bare(line),
                    "word": value.get("Expression"), "sound_s": seconds, "note": row["new_note"]}

        def connect():
            began = time.monotonic()
            got = runner.run(settings, ["ja"], steps=runner.Steps(settings), looks=2, sleep=lambda _s: None)
            say(f"connect: {time.monotonic() - began:.0f} s", json.dumps(got["languages"]["ja"], ensure_ascii=False))
        for swapped in (False, True):
            asked = {}
            for name, word, _kind, lines, how in CASES:
                if (how == "swap") is not swapped:
                    continue
                for n, line in enumerate(lines):
                    if n and how == "queued":           # Connect has its job already
                        with Ledger() as ledger:
                            steps = runner.Steps(settings)
                            swap.look(steps, ledger, "ja", store_id=steps.store_id("ja"), files=3)
                    asked[name] = (press(word, line, swapped), word, line)
            connect()
            for name, (got, word, line) in asked.items():
                out["cards"][name] = card(got, word, line)
                say(json.dumps({name: out["cards"][name]}, ensure_ascii=False))
        whole = next(v for n, v in out["cards"].items() if n.endswith("another new word"))
        out["wrong"] = [n for n, v in out["cards"].items() if not v.get("equal")]
        out["sound_says_more"] = whole.get("sound_s") is not None
        out["narrator_lost"] = [n for n, v in out["cards"].items() if n.endswith("with none") and not v.get("sound_s")]
    finally:
        try:
            if media is not None and ask("getActiveProfile") == "DevTest":
                notes = ask("findNotes", query=f'"deck:{DECK}"')
                if notes:
                    write("deleteNotes", notes=notes)
                if DECK in ask("deckNames") and not ask("findCards", query=f'"deck:{DECK}"'):
                    write("deleteDecks", decks=[DECK], cardsToo=True)
                for _ in range(3):                      # (Anki may still be writing one as the first pass lists them)
                    for name in set(write("getMediaFilesNames", pattern="*")) - media:
                        write("deleteMediaFile", filename=name)
                    time.sleep(2)
                out["teardown_left"] = (len(ask("findNotes", query=f'"deck:{DECK}"')), DECK in ask("deckNames"),
                                        len(set(write("getMediaFilesNames", pattern="*")) - media))
        finally:
            if a.back_to and a.back_to != "DevTest":
                write("loadProfile", name=a.back_to)
                on(a.back_to)
                out["profile_back"] = ask("getActiveProfile")
            say(json.dumps({k: v for k, v in out.items() if k != "cards"}, ensure_ascii=False, default=str))
    return 1 if out["wrong"] or out["sound_says_more"] or out["narrator_lost"] or \
        out.get("teardown_left") != (0, False, 0) else 0


if __name__ == "__main__":
    sys.exit(main())
