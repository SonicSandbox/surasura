# SPDX-License-Identifier: GPL-3.0-or-later
"""MARKERS-ON (3.0.22; Sonic, 2026-12-01: "Yes turn on by default"): the journey's ✦ ⚖ 📖 reach every card of the list.

The marks are Junban's tags `Surasura::☆ / ::⚖ / ::文`, which the overlay card reads (`Anki_Card_Layout_Spec.md`,
overlay 2026-09-24). Until 3.0.22 they were off by default and went only on cards a re-order MOVED: a card already in
place never got one, and a mark that no longer applied never came off. Now every re-order — the 順 window's and the
automatic one — keeps each listed card's marks true (`touchup.plan_markers`), diff only: compared against the tags
`_gather` already read, written as one `addTags` / `removeTags` per mark per chunk, never a call per card.

What a wrong answer costs: a card that never shows its ✦ (the reason Sonic asked), a ⚖ that stays after the list
changed, the learner's own tag taken off, a request per card on a deck of thousands, or a positions-only command line
run writing notes. Against the fake collection with real words: the rows below are the live library's (measured,
`test_markers.REAL_ROWS`) and the 300-card case the real export (`tests/Test Resources/ja/expected_output.csv`).
"""
import csv
import os

from modules.junban import auto, reposition
from modules.junban.tests.test_markers import REAL_ROWS
from modules.junban.tests.test_reposition import (_RESOURCE_CSV, FIRST_CARD, FIRST_NOTE, FakeCollection, _card,
                                                  _lapis_note, _patched, _settings)

# アルマ ✦ · タニ ⚖ · 本書 ✦ 📖 · 指差す 📖 · フェルト none — in the list's order; 須藤 is not on the list
WORDS = [row[0] for row in REAL_ROWS] + ["須藤"]
HIS_OWN = ["first-met::Bocchi_the_Rock!::s01e03", "my_deck_tag"]


def _write_list(tmp_path, rows):
    """`priority_learning_list.csv` with the columns the marks are read from (Count (High) / (Low), Modality)."""
    path = os.path.join(str(tmp_path), "results", "priority_learning_list.csv")
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(["Word", "Orth", "Reading", "Count (High)", "Count (Low)", "Occurrences", "Modality"])
        for word, orth, high, low, total, modality in rows:
            writer.writerow([word, orth, "", high, low, total, modality])


def _deck(words, tags=None):
    """One Lapis card per word, queued backwards (the list's last word first), so a first run moves them."""
    cards, notes = [], []
    for index, word in enumerate(words):
        note_id = FIRST_NOTE + index
        notes.append(_lapis_note(note_id, word, tags=list((tags or {}).get(word) or [])))
        cards.append(_card(FIRST_CARD + index, note_id, 2800 + len(words) - index))
    return FakeCollection(cards, notes)


def _tags(fake, word):
    for note in fake.notes.values():
        if note["fields"]["Expression"]["value"] == word:
            return list(note.get("tags") or [])
    raise KeyError(word)


def _marks(fake, word):
    return sorted(t for t in _tags(fake, word) if t.startswith("Surasura::"))


def _mark_calls(fake):
    return [(action, sorted(notes), tag) for action, notes, tag in fake.tag_calls if "::" in str(tag)]


def test_a_card_already_in_place_gets_its_marks_and_the_steady_state_writes_none(tmp_path):
    """The heart of it: a re-order that moves nothing still marks every listed card (2.x tagged only moved ones)."""
    _write_list(tmp_path, REAL_ROWS)
    fake = _deck(WORDS)
    with _patched(fake):
        first = reposition.run(_settings(junban_tag_markers=False))     # the order, no marks yet
        assert first["ok"] and first["written"], first
        assert _mark_calls(fake) == []
        fake.tag_calls.clear()
        again = reposition.run(_settings())                             # every card in place: the marks alone
    assert again["ok"], again
    assert again["written"] == [], "nothing moved"
    assert "already in the right place" in again["message"] and "✦ ⚖ 📖 marks up to date on 4 notes" in \
        again["message"]
    assert _marks(fake, "アルマ") == ["Surasura::☆"]
    assert _marks(fake, "タニ") == ["Surasura::⚖"]
    assert _marks(fake, "本書") == ["Surasura::☆", "Surasura::文"]
    assert _marks(fake, "指差す") == ["Surasura::文"]
    assert _marks(fake, "フェルト") == [] and _marks(fake, "須藤") == []
    assert [a for a, _n, _t in _mark_calls(fake)] == ["addTags"] * 3, "one request a mark, never one a card"

    fake.tag_calls.clear()
    with _patched(fake):
        steady = reposition.run(_settings())
    assert steady["ok"] and _mark_calls(fake) == [], "the steady state: no mark request at all"


def test_a_moved_card_gets_its_marks_in_the_same_run(tmp_path):
    _write_list(tmp_path, REAL_ROWS)
    fake = _deck(WORDS)
    with _patched(fake):
        report = reposition.run(_settings())
    assert report["ok"] and report["written"], report
    assert _marks(fake, "タニ") == ["Surasura::⚖"] and _marks(fake, "アルマ") == ["Surasura::☆"]
    assert "✦ ⚖ 📖 marks up to date" in report["message"]


def test_a_mark_that_no_longer_applies_comes_off_and_his_own_tags_stay(tmp_path):
    """The list moved on: タニ is no longer lopsided, 本書 no longer a reading word, and 須藤 (off the list) still wears a
    ✦ from long ago. Those marks come off; his own tags, the plain tag and a show label are never named."""
    _write_list(tmp_path, REAL_ROWS)
    old = {"須藤": ["Surasura::☆"] + HIS_OWN, "タニ": HIS_OWN + ["Surasura::for::Bocchi_the_Rock!"]}
    fake = _deck(WORDS, tags=old)
    with _patched(fake):
        reposition.run(_settings())
        assert _marks(fake, "タニ") == ["Surasura::for::Bocchi_the_Rock!", "Surasura::⚖"]
        assert _marks(fake, "須藤") == [], "off the list: the old ✦ came off on the first run"
        assert ("removeTags", [FIRST_NOTE + WORDS.index("須藤")], "Surasura::☆") in _mark_calls(fake)
        changed = [row for row in REAL_ROWS]
        changed[1] = ("タニ", "タニ", 1, 181, 182, "")              # now ✦: mostly the low tier
        changed[2] = ("本書", "本書", 1, 57, 78, "")                 # no longer a reading word
        _write_list(tmp_path, changed)
        fake.tag_calls.clear()
        reposition.run(_settings())
    assert _marks(fake, "タニ") == ["Surasura::for::Bocchi_the_Rock!", "Surasura::☆"]
    assert _marks(fake, "本書") == ["Surasura::☆"]
    for word in ("タニ", "須藤"):
        for tag in HIS_OWN:
            assert tag in _tags(fake, word), f"{word} lost his own tag {tag}"
    removed = {tag for action, _n, tag in _mark_calls(fake) if action == "removeTags"}
    assert removed == {"Surasura::⚖", "Surasura::文"}


def test_switched_off_writes_no_mark_and_takes_none_off(tmp_path):
    _write_list(tmp_path, REAL_ROWS)
    fake = _deck(WORDS, tags={"須藤": ["Surasura::☆"]})
    with _patched(fake):
        reposition.run(_settings(junban_tag_markers=False))
        reposition.run(_settings(junban_tag_markers=False))
    assert _mark_calls(fake) == []
    assert _marks(fake, "須藤") == ["Surasura::☆"], "off means Junban leaves the marks alone"


def test_three_hundred_cards_cost_one_request_a_mark_per_chunk(tmp_path):
    """The cost the card asks for: n = 300 listed cards (the real export's words, two notes each as Yomitan mines),
    chunk 150 → 2 `addTags` for ⚖ on the first run, 0 on the next, 2 `removeTags` once the mark no longer applies."""
    with open(_RESOURCE_CSV, encoding="utf-8-sig", newline="") as handle:
        rows = [r for r in csv.DictReader(handle) if (r.get("Word") or "").strip()][:150]
    lopsided = [(r["Word"], r["Orth"], 9, 0, 9, "") for r in rows]          # all high tier: ⚖
    _write_list(tmp_path, lopsided)
    words = [r["Orth"] or r["Word"] for r in rows] * 2
    fake = _deck(words)
    with _patched(fake):
        reposition.run(_settings(junban_tag=""))
    calls = _mark_calls(fake)
    marked = {n for _a, notes, _t in calls for n in notes}
    assert len(marked) >= 290, f"nearly every listed card marked ({len(marked)})"
    assert [(a, t) for a, _n, t in calls] == [("addTags", "Surasura::⚖")] * 2, calls

    fake.tag_calls.clear()
    with _patched(fake):
        reposition.run(_settings(junban_tag=""))
    assert _mark_calls(fake) == []

    _write_list(tmp_path, [(w, o, 0, 0, 9, "") for w, o, _h, _l, _t, _m in lopsided])     # no mark any more
    fake.tag_calls.clear()
    with _patched(fake):
        reposition.run(_settings(junban_tag=""))
    assert [(a, t) for a, _n, t in _mark_calls(fake)] == [("removeTags", "Surasura::⚖")] * 2


def test_the_automatic_reorder_keeps_the_marks_true_with_its_actions_off(tmp_path):
    """Positions only (the automatic re-order's default, `junban_auto_actions` off) still keeps the marks — under the
    parent the window's run uses, even when `junban_tag` names another — and writes no plain tag."""
    _write_list(tmp_path, REAL_ROWS)
    fake = _deck(WORDS)
    settings = _settings(enable_junban=True, junban_auto_reorder=True, junban_auto_actions=False, junban_tag="流")
    with _patched(fake):
        done = auto.reorder(settings, list_current=True)
    assert done["outcome"] == "ran", done
    added = {tag for action, _n, tag in fake.tag_calls if action == "addTags"}
    assert added == {"流::☆", "流::⚖", "流::文"}, "the marks, under his parent — and no plain `流` tag"


def test_a_review_begun_during_an_automatic_positions_only_run_gets_no_mark_until_the_next_run(tmp_path):
    """Never into a review (round 2 B3): a positions-only automatic run asked once at its start; a review the learner
    began while it wrote the positions is asked again before the marks, and they wait for the next run."""
    _write_list(tmp_path, REAL_ROWS)
    fake = _deck(WORDS)
    fake.on_write = lambda: setattr(fake, "reviewing", True)        # the review begins at the first position write
    settings = _settings(enable_junban=True, junban_auto_reorder=True, junban_auto_actions=False)
    with _patched(fake):
        done = auto.reorder(dict(settings), list_current=True)
    assert done["outcome"] == "ran" and fake.writes, done
    assert _mark_calls(fake) == [], "no mark written into the review"
    fake.reviewing = False
    with _patched(fake):
        later = auto.reorder(dict(settings), list_current=True)
    assert later["outcome"] == "ran", later
    assert _marks(fake, "本書") == ["Surasura::☆", "Surasura::文"], "the next run, the review over, writes them"


def test_an_automatic_run_with_actions_asks_anki_no_extra_review_question_for_the_marks(tmp_path):
    """An acting automatic run already re-checks for a review before its touch-ups; the marks ride that answer, so
    keeping them true costs no `guiReviewActive` of its own (one request per run counts on a deck of thousands)."""
    def asked(markers):
        _write_list(tmp_path, REAL_ROWS)
        fake = _deck(WORDS)
        settings = _settings(enable_junban=True, junban_auto_reorder=True, junban_auto_actions=True,
                             junban_tag="Surasura", junban_tag_markers=markers)
        with _patched(fake):
            done = auto.reorder(settings, list_current=True)
        assert done["outcome"] == "ran", done
        assert bool(_mark_calls(fake)) is markers
        return sum(1 for payload in fake.requests if payload.get("action") == "guiReviewActive")

    assert asked(True) == asked(False)


def test_the_command_lines_positions_only_run_writes_no_mark(tmp_path):
    """`surasura-cli junban --auto` (positions_only): due positions and nothing else, as it always promised."""
    _write_list(tmp_path, REAL_ROWS)
    fake = _deck(WORDS)
    with _patched(fake):
        done = auto.reorder(_settings(enable_junban=True), list_current=True, positions_only=True)
    assert done["outcome"] == "ran", done
    assert fake.tag_calls == []


def test_a_missing_key_in_settings_json_is_on_and_his_false_stays_off(tmp_path, monkeypatch):
    """The module's default reaches a settings.json without the key; one the learner wrote False keeps False."""
    import json
    from app import settings_manager
    path = tmp_path / "settings.json"
    monkeypatch.setattr(settings_manager, "get_settings_path", lambda: str(path))
    path.write_text(json.dumps({"target_language": "ja"}), encoding="utf-8")
    assert settings_manager.load_settings().get("junban_tag_markers") is True
    path.write_text(json.dumps({"target_language": "ja", "junban_tag_markers": False}), encoding="utf-8")
    assert settings_manager.load_settings().get("junban_tag_markers") is False
