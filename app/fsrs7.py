"""FSRS-7, the scheduler of Piyo's reviews (PIYO-FLUENT s3, 2026-12-13): when a learner's mistake pattern or grammar
rule comes back. Never a word: Anki schedules the words.

A hand port of ts-fsrs (github.com/open-spaced-repetition/ts-fsrs, commit a73dbb24, packages/fsrs/src/models/fsrs-7:
algorithm.ts and constants.ts; MIT, licenses/ts-fsrs-MIT.txt), itself ported from fsrs-rs model_v7.rs. Two memory
traces: a slow `stability` and a fast `stability_fast`, mixed into one forgetting curve; `difficulty` 1-10. Times
are fractional days. The default weights only: no optimizer (`tests/test_fsrs7.py` pins the reference vector).
"""
import math

AGAIN, HARD, GOOD, EASY = 1, 2, 3, 4
GRADES = (AGAIN, HARD, GOOD, EASY)
DESIRED_RETENTION = 0.9         # PROVISIONAL: the chance of remembering when an item comes back

# ts-fsrs constants.ts (fsrs-rs c9562d6 inference_v7.rs)
WEIGHTS = (0.1104, 2.2395, 3.9221, 11.7841, 6.1686, 0.6457, 3.6807, 1.9795, 0, 1.3826,
           0.7024, 0.5999, 0.8146, 0.6398, 1, 1.3207, 0.6707, 3.8668, 0.4416, 0.0934,
           1.8631, 0.6162, 1.0869, 0.1567, 0.0801, 0.2421, 0.9464, 0.1433, 0.7145, 0,
           0.5667, 0.3734, 0.5333, 0.3048)
S_MIN, S_MAX = 0.0001, 36500.0
D_MIN, D_MAX = 1.0, 10.0
MIN_T = 1 / 86400
LOG_MIN_T = math.log(MIN_T)
DR_MIN, DR_MAX = 0.0001, 0.9999
W = WEIGHTS


def _clamp(value, low, high):
    return min(max(value, low), high)


def _fast(s_fast):
    decay = -_clamp(W[23] * s_fast ** (W[33] - 0.3), 0.01, 0.95)
    factor = math.exp(min(math.log(W[25]) / decay, 60)) - 1
    return decay, factor / s_fast


def _fast_recall(t, fast):
    decay, scale = fast
    base = 1 + scale * max(t, 0)
    return base ** decay, decay * base ** (decay - 1) * scale


def _prepare(state):
    s = _clamp(state["stability"], S_MIN, S_MAX)
    s_fast = _clamp(state["stability_fast"], S_MIN, S_MAX)
    d = _clamp(state["difficulty"], D_MIN, D_MAX)
    decay = -_clamp(W[24], 0.01, 0.95)
    scale = (W[26] ** (1 / decay) - 1) * math.exp((d - 5) * (W[32] - 0.3)) / s
    weight1 = W[27] * s_fast ** -W[29]
    weight2 = W[28] * s ** W[30] * math.exp((d - 5) * (W[31] - 0.5))
    return _fast(s_fast), decay, scale, weight1, weight2


def _curve(t, prepared):
    """-> (retrievability, its derivative in days) at `t` days."""
    fast, decay, scale, weight1, weight2 = prepared
    days = max(t, 0)
    fast_r, fast_d = _fast_recall(days, fast)
    base = 1 + scale * days
    slow = base ** decay
    slow_d = decay * base ** (decay - 1) * scale
    total = weight1 + weight2
    return ((weight1 * fast_r + weight2 * slow) / total * (1 - 2e-5) + 1e-5,
            (weight1 * fast_d + weight2 * slow_d) / total * (1 - 2e-5))


def retrievability(state, elapsed_days):
    """The chance the learner still has it after `elapsed_days` (a negative time counts as none)."""
    return _curve(elapsed_days, _prepare(state))[0]


def next_interval(state, retention=DESIRED_RETENTION):
    """The days until the curve falls to `retention` (0-1): Newton steps on log t, a bisection when they don't land."""
    if not 0 < retention < 1:
        raise ValueError("retention is between 0 and 1")
    target = _clamp(retention, DR_MIN, DR_MAX)
    if target >= DR_MAX:
        return 0.0
    s = _clamp(state["stability"], S_MIN, S_MAX)
    most = max(s, _clamp(state["stability_fast"], S_MIN, S_MAX))
    prepared = _prepare(state)
    log_t, log_max = math.log(most), math.log(S_MAX)
    for _ in range(7):
        log_t = _clamp(log_t, LOG_MIN_T, log_max)
        t = _clamp(math.exp(log_t), MIN_T, S_MAX)
        r, derivative = _curve(t, prepared)
        log_t -= _clamp((r - target) / min(derivative * t, -1e-12), -4, 4)
        if not math.isfinite(log_t):
            break
    interval = _clamp(math.exp(log_t), 0, S_MAX) if math.isfinite(log_t) else S_MAX
    if abs(_curve(interval, prepared)[0] - target) <= 1e-3:
        return interval
    low, high = 0.0, min(max(most, 1), S_MAX)
    while _curve(high, prepared)[0] > target and high < S_MAX:
        high = min(high * 2, S_MAX)
    for _ in range(50):
        mid = (low + high) / 2
        if _curve(mid, prepared)[0] > target:
            low = mid
        else:
            high = mid
    return (low + high) / 2


def _init_difficulty(grade):
    return W[4] - math.exp(W[5] * (grade - 1)) + 1


def _next_stability(s, d, r, grade, start):
    fail = W[start + 3] * ((s + 1) ** W[start + 4] - 1) * math.exp((1 - r) * W[start + 5])
    after_lapse = min(s, fail)
    if grade == AGAIN:
        return after_lapse
    hard = W[start + 6] if grade == HARD else 1
    easy = W[start + 7] if grade == EASY else 1
    increase = math.exp(W[start] - 1.5) * (11 - d) * s ** -W[start + 1] * (math.exp((1 - r) * W[start + 2]) - 1) \
        * hard * easy + 1
    return max(after_lapse, s * increase)


def next_state(state, elapsed_days, grade):
    """The memory state after a review graded `grade` (AGAIN, HARD, GOOD, EASY) `elapsed_days` after the last one;
    `state` None (or all zero) for a first review. -> {stability, stability_fast, difficulty}."""
    if grade not in GRADES or isinstance(grade, bool):
        raise ValueError(f"grade is one of {GRADES} (again, hard, good, easy), not {grade!r}")
    if not state or not (state.get("stability") or state.get("stability_fast") or state.get("difficulty")):
        s = _clamp(W[grade - 1], S_MIN, S_MAX)
        return {"stability": _clamp(round(s, 8), S_MIN, S_MAX),
                "stability_fast": _clamp(round(s * 0.8, 8), S_MIN, S_MAX),
                "difficulty": _clamp(round(_init_difficulty(grade), 8), D_MIN, D_MAX)}
    if state["stability"] <= 0 or state["stability_fast"] <= 0:
        raise ValueError("a memory state's stabilities are both above 0")
    s = _clamp(state["stability"], S_MIN, S_MAX)
    s_fast = _clamp(state["stability_fast"], S_MIN, S_MAX)
    d = _clamp(state["difficulty"], D_MIN, D_MAX)
    r = _curve(elapsed_days, _prepare(state))[0]
    stability = _next_stability(s, d, r, grade, 7)
    fast = _next_stability(s_fast, d, _fast_recall(elapsed_days, _fast(s_fast))[0], grade, 15)
    if grade == AGAIN:
        fast = min(fast, stability * 0.8)
    delta = -W[6] * (grade - 3)
    if grade == AGAIN:
        delta *= r + 0.1
    difficulty = 0.01 * _init_difficulty(EASY) + 0.99 * (d + (10 - d) * delta / 9)
    return {"stability": _clamp(round(stability, 8), S_MIN, S_MAX),
            "stability_fast": _clamp(round(fast, 8), S_MIN, S_MAX),
            "difficulty": _clamp(round(difficulty, 8), D_MIN, D_MAX)}
