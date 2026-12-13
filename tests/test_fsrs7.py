"""FSRS-7, Piyo's review scheduler (PIYO-FLUENT s3, 2026-12-13): a hand port of ts-fsrs' fsrs-7 model (MIT, itself a
port of fsrs-rs). The reference vector is the one ts-fsrs pins against fsrs-rs and srs-benchmark.

**Why it matters:** a port that drifts from the reference schedules the learner's mistakes on the wrong days, and
nothing would show it: only the published numbers can.
"""
import pytest

from app import fsrs7

# ts-fsrs a73dbb2 algorithm.spec.ts: Again, then Good five times, at 0, 0, 1, 3, 8 and 21 days
VECTOR = [(fsrs7.AGAIN, 0, (6.1686, 0.1104, 0.0883)), (fsrs7.GOOD, 0, (6.1092, 0.1104, 0.0883)),
          (fsrs7.GOOD, 1, (6.0504, 0.9169, 44.4442)), (fsrs7.GOOD, 3, (5.9922, 3.5338, 193.5973)),
          (fsrs7.GOOD, 8, (5.9346, 10.186, 407.6265)), (fsrs7.GOOD, 21, (5.8775, 25.9857, 700.5589))]


def _states():
    state, out = None, []
    for grade, days, _want in VECTOR:
        state = fsrs7.next_state(state, days, grade)
        out.append(state)
    return out


def test_the_reference_vector_again_then_five_goods_matches_fsrs_rs_to_four_decimals():
    for state, (_g, _d, (difficulty, stability, fast)) in zip(_states(), VECTOR):
        assert round(state["difficulty"], 4) == difficulty
        assert round(state["stability"], 4) == stability
        assert round(state["stability_fast"], 4) == fast


def test_the_interval_lands_on_the_wanted_retention():
    for state in _states():
        days = fsrs7.next_interval(state, 0.9)
        assert days > 0
        assert abs(fsrs7.retrievability(state, days) - 0.9) <= 1e-3


def test_a_longer_stability_waits_longer():
    states = _states()
    assert fsrs7.next_interval(states[2]) < fsrs7.next_interval(states[5])


def test_negative_elapsed_time_counts_as_none():
    state = _states()[3]
    assert fsrs7.retrievability(state, -1) == fsrs7.retrievability(state, 0)
    assert 0.99 < fsrs7.retrievability(state, 0) <= 1


def test_a_grade_that_isnt_one_is_refused():
    with pytest.raises(ValueError):
        fsrs7.next_state(None, 0, 5)
    with pytest.raises(ValueError):
        fsrs7.next_state(None, 0, 0)
