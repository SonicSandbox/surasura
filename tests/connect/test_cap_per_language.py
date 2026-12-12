"""L1 (P2.4 Part B, charter D31): one cap per language.

The cap is read per language: `connect_backlog_cap` as a {lang: n} dict gives each language its own number, and a
plain number is every language's (the count per language: `test_lf_b3_mine_now`'s `_counting` tests).

What a wrong answer would cost: a Chinese backlog counting Japanese cards (or the reverse) and so holding a whole
language back at the cap, or one language's cap being applied to the other, so one language stops being filled while
the other floods Anki.

Pure: no network, no Anki, no temp files; only `Steps.cap` is called.
"""
from app.connect import runner


def test_a_per_language_cap_dict_gives_each_language_its_own_number():
    # Why: Chinese at 50 and Japanese at 300 are read separately; the dict is looked up by the language asked.
    steps = runner.Steps({"connect_enabled": True, "connect_backlog_cap": {"ja": 300, "zh": 50}})
    assert steps.cap("zh") == 50
    assert steps.cap("ja") == 300


def test_a_plain_number_cap_is_every_languages_cap():
    # Why: an older settings.json holds one number; it applies to each language alike, not to the first one asked.
    steps = runner.Steps({"connect_enabled": True, "connect_backlog_cap": 120})
    assert steps.cap("ja") == steps.cap("zh") == 120
