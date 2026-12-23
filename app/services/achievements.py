"""The Stats tab's Achievements (the user's mock, 2026-12-17): rules in code over the figures `stats.read` gives,
nothing stored. Each one's earned month is worked out from the history every read (the month the known-words line
crossed 5,000, say), so there is nothing to migrate and nothing to lose.

Only totals that never go backwards: known words at their *peak* (a deck change can lower today's count, never the
peak), hours watched, titles finished, cards made, and Piyo's totals over every kept round
(`practice_rounds.history`). Level achievements are left out: a level comes from the newest answers only. The clean
sweep is "a watched episode with 0 new words today": the count at watch time isn't kept.

An achievement: {"key", "group", "kind", "need", "have", "earned", "month" (when it was earned; None before dates or
when the history doesn't say), "close" (not earned, half the way or more), "rare"}. Its words are the page's
(`strings.ACH_*` by kind)."""
GROUPS = ("words", "watching", "cards", "piyo")
WORD_TIERS = (100, 1000, 2500, 5000, 7500, 10000, 15000, 20000, 30000)
HOUR_TIERS = (10, 50, 100, 250, 500)
FINISHED_TIERS = (1, 5, 10, 25, 50)
FINISHED_HOURS = (50, 200, 500)
CARD_TIERS = (100, 500, 1000, 2000, 5000)
WIDE_NET = 10                   # titles with a card made
PIYO_ANSWERS = (50, 500)
PIYO_RIGHT = (100, 1000)
PIYO_RUN = 7                    # days running
FORECAST_MONTHS = 120           # a forecast further out than this says no month (a slow pace: never *Mar 2276*)
CLOSE = 0.5


def _crossed_running(figure, need):
    """A running series (known words: each month's total) -> (earned, month): the first month at `need` or more; the
    undated alone reaching it: earned, no month."""
    if (figure.get("undated") or 0) >= need:
        return True, None
    for month, value in figure.get("months") or ():
        if value >= need:
            return True, month
    return (figure.get("total") or 0) >= need, None


def _crossed_adding(figure, need):
    """A month-by-month series (hours, cards made) -> (earned, month): the running sum from the undated."""
    total = figure.get("undated") or 0
    if total >= need:
        return True, None
    for month, value in figure.get("months") or ():
        total += value
        if total >= need:
            return True, month
    return (figure.get("total") or 0) >= need, None


def _crossed_events(months, need):
    """Dated events (a title finished, a round, an answer), oldest first -> (earned, month): the need-th's."""
    if len(months) >= need:
        return True, (months[need - 1] or None)
    return False, None


def peak(known):
    """Known words at their peak: today's count, or a month's above it."""
    return max([known.get("total") or 0] + [v for _m, v in known.get("months") or ()])


def _longest_run(days):
    """Sorted ISO days -> (the longest run of days in a row, the month it first reached PIYO_RUN or None)."""
    from datetime import date, timedelta
    best, run, prev, reached = 0, 0, None, None
    for day in sorted(set(days)):
        d = date.fromisoformat(day)
        run = run + 1 if prev is not None and d - prev == timedelta(days=1) else 1
        prev = d
        if run >= PIYO_RUN and reached is None:
            reached = day[:7]
        best = max(best, run)
    return best, reached


def _one(key, group, kind, need, have, earned, month, rare=False, what=None):
    return {"key": key, "group": group, "kind": kind, "need": need, "have": have,
            "earned": earned, "month": month if earned else None,
            "close": not earned and need > 0 and have / need >= CLOSE, "rare": rare,
            "what": what if earned else None}


def read(figures):
    """Every achievement, by group (GROUPS) and within it from the nearest to the furthest, from `stats.read`'s
    figures (with `sweep` and `piyo_history`)."""
    out = []
    known = figures.get("known") or {}
    top = peak(known)
    for need in WORD_TIERS:
        earned, month = _crossed_running(known, need)
        out.append(_one(f"words-{need}", "words", "words", need, top, earned or top >= need, month))
    hours = figures.get("hours") or {}
    for need in HOUR_TIERS:
        earned, month = _crossed_adding(hours, need)
        out.append(_one(f"hours-{need}", "watching", "hours", need, hours.get("total") or 0, earned, month))
    finished = sorted((t for t in figures.get("titles") or () if t.get("status") == "finished"),
                      key=lambda t: t.get("done") or "")
    done = [t.get("done") for t in finished]
    for need in FINISHED_TIERS:
        earned, month = _crossed_events(done, need)
        out.append(_one(f"finished-{need}", "watching", "finished", need, len(done), earned, month,
                        what=finished[need - 1].get("title") if earned else None))
    by_done = {"undated": 0.0, "months": [], "total": sum(t.get("hours") or 0 for t in finished)}
    for t in finished:
        if not t.get("done"):
            by_done["undated"] += t.get("hours") or 0
        elif by_done["months"] and by_done["months"][-1][0] == t["done"]:
            by_done["months"][-1][1] += t.get("hours") or 0
        else:
            by_done["months"].append([t["done"], t.get("hours") or 0])
    for need in FINISHED_HOURS:
        earned, month = _crossed_adding(by_done, need)
        out.append(_one(f"finished-hours-{need}", "watching", "finished-hours", need, by_done["total"], earned, month))
    sweep = figures.get("sweep") or {}
    out.append(_one("sweep", "watching", "sweep", 1, sweep.get("count") or 0, (sweep.get("count") or 0) > 0,
                    sweep.get("first"), rare=True, what=sweep.get("title")))
    made = figures.get("made") or {}
    for need in CARD_TIERS:
        earned, month = _crossed_adding(made, need)
        out.append(_one(f"cards-{need}", "cards", "cards", need, made.get("total") or 0, earned, month))
    carded = sum(1 for t in figures.get("titles") or () if (t.get("cards") or 0) > 0)
    out.append(_one("wide-net", "cards", "wide-net", WIDE_NET, carded, carded >= WIDE_NET, None))
    history = figures.get("piyo_history")
    rounds = [d[:7] for d in (history or {}).get("rounds") or ()]
    earned, month = _crossed_events(rounds, 1)
    out.append(_one("piyo-first", "piyo", "piyo-first", 1, len(rounds), earned, month))
    if history:
        answers = history.get("answers") or []
        every = [d[:7] for d, _ok in answers]
        right = [d[:7] for d, ok in answers if ok]
        for need in PIYO_ANSWERS:
            earned, month = _crossed_events(every, need)
            out.append(_one(f"piyo-answers-{need}", "piyo", "piyo-answers", need, len(every), earned, month))
        for need in PIYO_RIGHT:
            earned, month = _crossed_events(right, need)
            out.append(_one(f"piyo-right-{need}", "piyo", "piyo-right", need, len(right), earned, month))
        best, reached = _longest_run(history.get("rounds") or [])
        out.append(_one("piyo-week", "piyo", "piyo-week", PIYO_RUN, best, best >= PIYO_RUN, reached))
    return out


def record(achievements):
    """Round 2's record (DESIGN2 § 4): the earned ones as a ledger -> {"months": [[month, [achievement, …]], …] newest
    first (one month's in their order), "earlier": the earned ones with no month (before dates were kept), "count"}."""
    by_month, earlier = {}, []
    for a in achievements:
        if not a["earned"]:
            continue
        if a["month"]:
            by_month.setdefault(a["month"], []).append(a)
        else:
            earlier.append(a)
    months = [[m, by_month[m]] for m in sorted(by_month, reverse=True)]
    return {"months": months, "earlier": earlier, "count": sum(len(v) for _m, v in months) + len(earlier)}


def newest(achievements, count=2):
    """The `count` newest earned (the board's strip): the record's lines from its top, an undated one last."""
    rec = record(achievements)
    out = [a for _m, ones in rec["months"] for a in ones] + rec["earlier"]
    return out[:count]


def closest(achievements, count=3):
    """The `count` not yet earned that are nearest (the largest share of the way), for Overview."""
    left = [a for a in achievements if not a["earned"] and a["need"] > 0 and a["have"] > 0]
    return sorted(left, key=lambda a: -a["have"] / a["need"])[:count]


def _month_on(month, k):
    y, m = int(month[:4]), int(month[5:7]) + k
    y, m = y + (m - 1) // 12, (m - 1) % 12 + 1
    return f"{y:04d}-{m:02d}"


def next_milestone(known, month, tiers=None):
    """The ring and its forecast -> {"now" (the peak), "prev", "next" (None past the last tier), "togo", "share" (of
    the way from prev to next), "pace" (the peak's mean gain a month, the last 3 months), "when" (the month at that
    pace, None without one)}."""
    from app.services import stats
    tiers = tiers or stats.MILESTONES
    now = peak(known)
    nxt = next((t for t in tiers if t > now), None)
    prev = max([0] + [t for t in tiers if t <= now])
    pace = max(0.0, _gain(known, month) / 3)
    out = {"now": now, "prev": prev, "next": nxt, "togo": (nxt - now) if nxt else 0,
           "share": (now - prev) / (nxt - prev) if nxt else 1.0, "pace": pace, "when": None}
    if nxt and pace > 0 and out["togo"] / pace <= FORECAST_MONTHS:     # (read partway through: the nearest month on)
        out["when"] = _month_on(month, max(1, round(out["togo"] / pace)))
    return out


def _gain(known, month):
    """The peak's gain over the 3 months up to `month` (from the peak before them: the undated, when the line began
    inside them)."""
    months = known.get("months") or []
    if not months:
        return 0
    before_m = _month_on(month, -3)
    earlier = [v for m, v in months if m <= before_m]
    before = max(earlier) if earlier else (known.get("undated") or 0)
    return peak(known) - before


def road(figures, achievements):
    """Your road so far -> [[step, month, figure]], oldest first: started (the first dated month), the first title
    finished, 100 hours, each known-words milestone crossed, 1,000 cards, today, and the next milestone at your pace
    (left off without a pace)."""
    from app.services import stats
    known = figures.get("known") or {}
    starts = [ms[0][0] for ms in ((figures.get(k) or {}).get("months") for k in ("known", "hours", "made")) if ms]
    out = [["started", min(starts), None]] if starts else []
    by_key = {a["key"]: a for a in achievements}
    for key in ("finished-1", "hours-100", "cards-1000"):
        a = by_key.get(key)
        if a and a["earned"] and a["month"]:
            out.append([key, a["month"], None])
    for month, tier in stats.milestones(known):
        out.append(["words", month, tier])
    month = figures.get("month")
    head = out[:1]
    rest = sorted(out[1:], key=lambda r: (r[1], r[2] or 0))
    out = head + rest
    if month:
        out.append(["today", month, None])
        ahead = next_milestone(known, month)
        if ahead["when"]:
            out.append(["next", ahead["when"], ahead["next"]])
    return out


ROAD_EARNED = 5                 # round 3 (DESIGN3 § 3.1): the newest earned stones on the road; the rest are ＋N


def ahead(figures, achievements):
    """Round 3's next three on the road (DESIGN3 § 3.1) -> [{"kind": "words" | "ach" | "goal", "key", "have", "need",
    "togo", "when", "share", "title", "a"}]: slot 1 the next known-words milestone (`next_milestone`: the one with a
    pace and a month; past the last tier, the nearest other), slot 2 the nearest other not yet earned (`closest`),
    slot 3 a 6+ Months title within reach (`stats.within_reach`, the figures' `reach`), else the next nearest."""
    known = figures.get("known") or {}
    month = figures.get("month")
    out = []
    nm = next_milestone(known, month) if month else None
    if nm and nm["next"]:
        out.append({"kind": "words", "key": f"words-{nm['next']}", "have": nm["now"], "need": nm["next"],
                    "togo": nm["togo"], "when": nm["when"], "share": nm["share"], "title": None, "a": None})
    others = [a for a in closest(achievements, 8) if a["group"] != "words"]

    def one(a):
        return {"kind": "ach", "key": a["key"], "have": a["have"], "need": a["need"], "togo": a["need"] - a["have"],
                "when": None, "share": a["have"] / a["need"] if a["need"] else 0.0, "title": None, "a": a}

    while others and len(out) < 2:
        out.append(one(others.pop(0)))                    # vet: ok — `others` is at most 8 (closest(…, 8))
    reach = figures.get("reach") or []
    if reach and len(out) < 3:
        out.append({"kind": "goal", "key": "goal", "have": None, "need": None, "togo": None, "when": reach[0][1],
                    "share": None, "title": reach[0][0], "a": None,
                    "title_key": reach[0][2] if len(reach[0]) > 2 else None,
                    "cover": reach[0][3] if len(reach[0]) > 3 else None})
    while others and len(out) < 3:
        out.append(one(others.pop(0)))                    # vet: ok — `others` is at most 8 (closest(…, 8))
    return out


def road_earned(achievements, count=ROAD_EARNED):
    """The road's earned stones (round 3): the `count` newest, oldest of them first, and how many came before."""
    rec = record(achievements)
    newest_first = [a for _m, ones in rec["months"] for a in ones] + rec["earlier"]
    shown = newest_first[:count]
    return list(reversed(shown)), max(0, len(newest_first) - len(shown))
