"""A book part lined up with its audiobook is mined from a subtitle holding only its words' lines (RR-48HWFH).

Anki Miner parses every cue of the subtitle it is handed before it looks for a word (its first stage). A one-file
audiobook's .srt is the whole book's, so each part's run parsed the whole book: 4 words took 662 s against 130 s for a
show's episode, and every part the remake queued again paid it. `Steps.mine` now sends each file's words with a copy
of that file holding only their lines (`lineup.lines_only`): the same timing and text, so the same cards and clips.
"""
import os

from app.connect import lineup, runner

RESOURCES = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "Test Resources")
SYNCED = os.path.join(RESOURCES, "ja", "audiobook_sync")
NIGHT_MARKET = os.path.join(RESOURCES, "zh", "night_market.srt")


def _blocks(path):
    """Each cue block of an .srt as its timing line and its text rows (the index left out)."""
    with open(path, encoding="utf-8-sig") as f:
        text = f.read().replace("\r\n", "\n")
    return [tuple(b.strip().split("\n")[1:]) for b in text.split("\n\n") if b.strip()]


def _audio(tmp_path):
    out = []
    for k in (1, 2):
        path = tmp_path / f"toshisyun_0{k}.m4b"
        path.write_bytes(b"\0" * 16)
        out.append(str(path))
    return out


def _mine(tmp_path, monkeypatch, words):
    """`Steps.mine` on the two-file line-up of 杜子春, Anki Miner stood in for: the runs it was sent."""
    audio = _audio(tmp_path)
    lined = {"status": lineup.DONE, "key": "k", "grade": "A",
             "files": [{"audio_file": a, "subtitle_file": os.path.join(SYNCED, f"toshisyun_0{k}.srt"),
                        "status": "synced"} for k, a in enumerate(audio, 1)]}
    sent = []

    def one(lang, job, run, ws, attempt):
        sent.append((run["video"], run["subtitle"], [w["word"] for w in ws], [w.get("line_start") for w in ws]))
        return {"outcomes": [{"word": w["word"], "reading": w["reading"], "outcome": "made"} for w in ws],
                "app": "3.11.0", "doubt": False, "tag_pending": [], "stopped": False}
    monkeypatch.setattr(runner, "_tag", lambda job: str(job["id"]))
    steps = runner.Steps({})
    monkeypatch.setattr(steps, "run_dir", lambda job: str(tmp_path / "runs" / str(job["id"])))
    monkeypatch.setattr(steps, "_mine_one", one)
    got = steps.mine("ja", {"id": 7}, {"reading": "book.epub", "video": None, "subtitle": None, "lineup": lined},
                     words, 1)
    return sent, got, audio


def test_a_lined_up_part_is_sent_only_its_words_lines_at_their_own_times(tmp_path, monkeypatch):
    """Two words of chapter 1 and one of chapter 2: each file's run gets a copy named as its .srt, in the job's run
    folder, holding exactly the cues its words start at — timing and text as the book's .srt writes them — and the
    words keep those cues' starts. The book's own .srt is never touched."""
    before = {k: os.path.getmtime(os.path.join(SYNCED, f"toshisyun_0{k}.srt")) for k in (1, 2)}
    words = [
        {"word": "若者", "reading": "ワカモノ", "surface": "若者",
         "line_text": "唐の都洛陽の西の門の下に、ぼんやり空を仰いでゐる、一人の若者がありました。"},
        {"word": "贅沢", "reading": "ゼイタク", "surface": "贅沢",
         "line_text": "大金持になつた杜子春は、すぐに立派な家を買つて、玄宗皇帝にも負けない位、贅沢な暮しをし始めました。"},
        {"word": "財産", "reading": "ザイサン", "surface": "財産",
         "line_text": "若者は名は杜子春といつて、元は金持の息子でしたが、今は財産を費ひ尽して、その日の暮しにも困る位、"
                      "憐な身分になつてゐるのです。"},
    ]
    sent, got, audio = _mine(tmp_path, monkeypatch, words)
    assert [o["outcome"] for o in got["outcomes"]] == ["made"] * 3
    (video1, sub1, ws1, starts1), (video2, sub2, ws2, starts2) = sent
    assert (video1, ws1, video2, ws2) == (audio[0], ["若者", "財産"], audio[1], ["贅沢"])
    for sub, k, starts in ((sub1, 1, starts1), (sub2, 2, starts2)):
        whole = os.path.join(SYNCED, f"toshisyun_0{k}.srt")
        assert os.path.basename(sub) == os.path.basename(whole) and sub != whole
        assert os.path.dirname(os.path.dirname(sub)) == str(tmp_path / "runs" / "7" / "lines")
        kept = _blocks(sub)
        assert len(_blocks(whole)) == len(lineup.srt_cues(whole))      # (the zip below drops nothing)
        # only the cues the words start at, each as the book's .srt writes it, in the file's order
        assert kept == [b for b, cue in zip(_blocks(whole), lineup.srt_cues(whole)) if cue[0] in starts]
        assert [c[0] for c in lineup.srt_cues(sub)] == sorted(set(starts))
        assert len(kept) < len(_blocks(whole))
    assert {k: os.path.getmtime(os.path.join(SYNCED, f"toshisyun_0{k}.srt")) for k in (1, 2)} == before


def test_a_word_the_audio_never_says_still_goes_as_the_book_with_no_subtitle(tmp_path, monkeypatch):
    """A word whose sentence no cue holds goes as the book (its reading file), never with a trimmed copy."""
    sent, got, _audio_files = _mine(tmp_path, monkeypatch, [
        {"word": "吾輩", "reading": "ワガハイ", "surface": "吾輩", "line_text": "吾輩は猫である。"}])
    assert sent == [(None, None, ["吾輩"], [None])] and got["outcomes"][0]["outcome"] == "made"


def test_chinese_rows_of_one_cue_stay_rows_and_crlf_and_a_bom_are_read(tmp_path):
    """zh: a cue written on two rows keeps both rows apart (a card's sentence reads as the file writes it); an .srt
    saved with a BOM and CRLF line ends gives the same cues."""
    crlf = tmp_path / "src" / "night_market.srt"
    crlf.parent.mkdir()
    with open(NIGHT_MARKET, encoding="utf-8") as f:
        crlf.write_bytes(b"\xef\xbb\xbf" + f.read().replace("\n", "\r\n").encode("utf-8"))
    cues = lineup.srt_cues(str(crlf))
    two_rows = next(c for c in cues if c[2].startswith("這家店的牛肉麵"))
    words = [{"word": "牛肉麵", "line_start": two_rows[0]}, {"word": "夜市", "line_start": cues[1][0]}]
    got = lineup.lines_only(str(crlf), words, str(tmp_path / "run" / "1"))
    assert got == str(tmp_path / "run" / "1" / "night_market.srt")
    assert _blocks(got) == [("00:00:04,100 --> 00:00:07,350", "今天我们要去台北的夜市吃东西。"),
                            ("00:00:07,900 --> 00:00:11,000", "這家店的牛肉麵非常有名，", "每天都有很多人排隊。")]
    assert [c[0] for c in lineup.srt_cues(got)] == [cues[1][0], two_rows[0]]
    with open(got, encoding="utf-8") as f:
        assert [b.split("\n")[0] for b in f.read().split("\n\n") if b] == ["1", "2"], "numbered again from 1"


def test_the_whole_subtitle_is_sent_when_no_copy_can_be_made(tmp_path):
    """Never a wrong or empty subtitle: no word with a start, a start no cue has, a file that isn't UTF-8 or isn't
    there — the subtitle itself, as before (slower, never wrong)."""
    folder = str(tmp_path / "run" / "1")
    assert lineup.lines_only(NIGHT_MARKET, [], folder) == NIGHT_MARKET
    assert lineup.lines_only(NIGHT_MARKET, [{"word": "夜市", "line_start": None}], folder) == NIGHT_MARKET
    assert lineup.lines_only(NIGHT_MARKET, [{"word": "夜市", "line_start": 999.0}], folder) == NIGHT_MARKET
    # one word's line there and another's not (a subtitle changed since the pick): never a copy missing a line
    first = lineup.srt_cues(NIGHT_MARKET)[0][0]
    assert lineup.lines_only(NIGHT_MARKET, [{"word": "大家", "line_start": first},
                                            {"word": "夜市", "line_start": 999.0}], folder) == NIGHT_MARKET
    cp932 = tmp_path / "cp932.srt"
    cp932.write_bytes("1\n00:00:01,000 --> 00:00:02,000\n吾輩は猫である。\n".encode("cp932"))
    assert lineup.lines_only(str(cp932), [{"word": "吾輩", "line_start": 1.0}], folder) == str(cp932)
    gone = str(tmp_path / "gone.srt")
    assert lineup.lines_only(gone, [{"word": "吾輩", "line_start": 1.0}], folder) == gone
    assert not os.path.exists(folder), "nothing written for a subtitle sent whole"


def test_the_books_own_subtitle_is_never_written_and_a_failed_write_sends_it_whole(tmp_path):
    """A copy that would land on the subtitle itself (the folder is its own) is never made; a folder that can't be
    made (a file in its place) sends the subtitle whole and leaves no temporary file."""
    own = tmp_path / "book" / "toshisyun_01.srt"
    own.parent.mkdir()
    with open(os.path.join(SYNCED, "toshisyun_01.srt"), encoding="utf-8") as f:
        own.write_text(f.read(), encoding="utf-8")
    before = own.read_bytes()
    words = [{"word": "若者", "line_start": lineup.srt_cues(str(own))[1][0]}]
    assert lineup.lines_only(str(own), words, str(own.parent)) == str(own)
    assert own.read_bytes() == before
    blocked = tmp_path / "run"
    blocked.write_text("not a folder", encoding="utf-8")
    assert lineup.lines_only(str(own), words, str(blocked / "1")) == str(own)
    assert sorted(p.name for p in tmp_path.iterdir()) == ["book", "run"]
    assert blocked.read_text(encoding="utf-8") == "not a folder"
    assert sorted(p.name for p in own.parent.iterdir()) == ["toshisyun_01.srt"]
