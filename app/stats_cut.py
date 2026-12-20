"""Stats, cut from stone (STATS-CUT; Sonic's round 3 look, 2026-12-19: TheForge tracks/window/work/stats-facet/,
BUILD-SPEC.md § 2). Qt-free: a bar's geometry and its display list, ported op for op from the mock's
`tools/shapes3.py` (with the helpers it takes from `shapes2.py`) — the code Sonic saw.

One hewn outline a bar: its left the stone (known, then coming up: colour only, no gap), its right the empty well the
stone has not reached, drawn as Settings draws a cut. Lit from above: a slim bright crown, a deeper dark foot. Hand-cut
(`A`), with a rare small chip out of an edge.

- **Seeded, never random:** every number is `stone_shapes.prng("stats:" + key, salt)()`; the same arguments give the
  same list in any process, on any PC.
- **Breaks sit at px from the bar's left end**, so a wider bar shows more of the same stone and a resize never
  reshuffles it; `known` / `coming` never enter `stone()`, so new numbers move only the join.
- **Long edges are level; depth changes in a short step** (2–7.5 px): an edge that drifts a fraction of a px over a
  long run bakes about 25× slower in QPainter's antialiased raster (round 2, measured). Never smooth steps into slopes.
- **A display list:** `("poly", points, colour, alpha)` and `("line", points, colour, width, alpha)`, in paint order,
  points rounded to 2 decimals. A colour is a theme name, or `(a, b, t)`: name `a` mixed toward name `b` by `t` in
  sRGB, as the mock mixed them (`colour()` resolves either). No hex here: the theme holds every value.

Baking a list into a picture, keeping it and laying it down is the window's: `app/qt/stats_stone.py`."""
import functools

from app.stone_shapes import prng, stone_ops

A = 0.62                                    # hand-cut: the one strength (round 2's question 1, answered)
CHIP = 0.14                                 # "a touch of rough": the chance a break carries a small chip
SMALL = 9                                   # a bar under this height takes the quiet lip and no wall shadow

# a part's tones by theme name: the flat face, its lit crown, its shaded foot (theme.py's STATS-FACET r3 block)
PART = {"known": {"table": "accent", "lit": "stats-known-lit", "shade": "stats-known-shade"},
        "coming": {"table": "stats-coming", "lit": "stats-coming-lit", "shade": "stats-coming-shade"}}
PART_DIM = {"known": {"table": "stats-known-dim", "lit": "stats-known-dim-lit", "shade": "stats-known-dim-shade"},
            "coming": {"table": "stats-coming-dim", "lit": "stats-coming-dim-lit", "shade": "stats-coming-dim-shade"}}
WELL, WALL, WALL_SHADOW = "stats-well", "stats-well-wall", "cut-wall-top"
LIP, LIP_SMALL = "toggle-lip", "cut-wall-low"
GLINT, SEAT, MARK = "stats-glint", "stats-seat", "stats-seat-mark"
COLUMN, COLUMN_LIT, COLUMN_SHADE = "stats-coming", "stats-column-lit", "stats-column-shade"
GROOVE, GROOVE_LIP, EDGE = "groove", "line-hi", "stats-slab-edge"


# --- the display list's two kinds of op, and its colours ------------------------------------------------------------ #
def poly(pts, colour, alpha=1.0):
    return ("poly", [(round(x, 2), round(y, 2)) for x, y in pts], colour, alpha)


def line(pts, colour, width=1.0, alpha=1.0):
    return ("line", [(round(x, 2), round(y, 2)) for x, y in pts], colour, width, alpha)


def tone(a, b, t):
    """Name `a` toward name `b` by `t` (0…1): the colour of a facet, kept as names until it is baked."""
    return (a, b, max(0.0, min(1.0, t)))


def _rgb(c):
    return tuple(int(c[i:i + 2], 16) for i in (1, 3, 5))


def colour(c, colours):
    """An op's colour as `#rrggbb`, from the theme's `colours` (a name, or a `tone(a, b, t)` mixed in sRGB with each
    channel rounded, as the mock's `mix`)."""
    if isinstance(c, str):
        return colours[c][:7]
    a, b, t = c
    pa, pb = _rgb(colours[a]), _rgb(colours[b])
    return "#%02x%02x%02x" % tuple(int(round(x + (y - x) * t)) for x, y in zip(pa, pb))


def moved(ops, dx, dy):
    return [(op[0], [(round(x + dx, 2), round(y + dy, 2)) for x, y in op[1]]) + tuple(op[2:]) for op in ops]


# --- the helpers (shapes2.py) ---------------------------------------------------------------------------------------- #
def _keep(pts, a, b, c):
    """A polygon cut to the half-plane a·x + b·y + c ≥ 0 (Sutherland-Hodgman, one edge)."""
    out = []
    for i, cur in enumerate(pts):
        prev = pts[i - 1]
        dc = a * cur[0] + b * cur[1] + c
        dp = a * prev[0] + b * prev[1] + c
        if (dc >= 0) != (dp >= 0):
            t = dp / (dp - dc)
            out.append((prev[0] + (cur[0] - prev[0]) * t, prev[1] + (cur[1] - prev[1]) * t))
        if dc >= 0:
            out.append(cur)
    return out


def _between(pts, xa, la, xb, lb, mid):
    """`pts` between two joins: each a line through (x, mid) leaning `l` px a px of height (a facet line, never a gap)."""
    if xa is not None:
        pts = _keep(pts, 1, -la, la * mid - xa)
    if pts and xb is not None:
        pts = _keep(pts, -1, lb, xb - lb * mid)
    return pts if len(pts) >= 3 else []


def _slant(u):
    """Where a facet's inner end sits from its outer one: always a real slant (a cut), never a square block."""
    return (1 if u > .5 else -1) * (2.2 + abs(u * 2 - 1) * 3.5 * A)


def _chain(X, Y, R, i, x_first=None, x_last=None):
    """Run i's own stretch of the edge: from the middle of the step into it to the middle of the step out of it."""
    n = len(Y)
    out = [(X[i] if x_first is None or i else x_first, Y[i]) if i == 0 else (X[i], (Y[i - 1] + Y[i]) / 2)]
    if i > 0:
        out.append((X[i] + R[i] / 2, Y[i]))
    if i < n - 1:
        out += [(X[i + 1] - R[i + 1] / 2, Y[i]), (X[i + 1], (Y[i] + Y[i + 1]) / 2)]
    else:
        out.append((X[i + 1] if x_last is None else x_last, Y[i]))
    return out


def _edge(X, Y, R, x_first=None, x_last=None):
    out = []
    for i in range(len(Y)):
        c = _chain(X, Y, R, i, x_first, x_last)
        out += c if i == 0 else c[1:]
    return out


def _run(key, salt, x0, x1, amp, lo=56.0, hi=150.0):
    """An edge from x0 to x1 as level runs ([x of each run's start … x1], [depth], [step length]), now and then a small
    chip, 7 px long, out of it. Five numbers a break, always (the edge is the same at any width)."""
    r = prng("stats:" + key, salt)
    x = x0
    X, D, R = [x0], [0.0], [0.0]
    while True:
        x += lo + r() * (hi - lo)
        d = r() * amp
        nick = r()
        ramp = 2.5 + r() * 5
        deep = r()
        if x >= x1 - 14:
            return X + [x1], D, R
        X.append(x)
        D.append(d)
        R.append(ramp)
        if nick < CHIP and x + 24 < x1 - 14:
            X += [x + 5, x + 12]
            D += [d + amp * (.55 + deep * .5), d * .5]
            R += [2.2, 2.8]
            x += 12


def _clip_line(pts, xa, xb):
    """A polyline's part with xa ≤ x ≤ xb (the walls show only where the well is open)."""
    out = []
    for (x0, y0), (x1, y1) in zip(pts, pts[1:]):
        if x1 < x0:
            (x0, y0), (x1, y1) = (x1, y1), (x0, y0)
            rev = True
        else:
            rev = False
        if x1 < xa or x0 > xb or x1 == x0:
            continue
        a, b = max(x0, xa), min(x1, xb)
        pa = (a, y0 + (y1 - y0) * (a - x0) / (x1 - x0))
        pb = (b, y0 + (y1 - y0) * (b - x0) / (x1 - x0))
        seg = [pb, pa] if rev else [pa, pb]
        if out and abs(out[-1][0] - seg[0][0]) < 1e-6 and abs(out[-1][1] - seg[0][1]) < 1e-6:
            out.append(seg[1])
        else:
            out += seg
    return out


# --- the shape function (BUILD-SPEC § 2) ----------------------------------------------------------------------------- #
@functools.lru_cache(maxsize=64)
def stone(w, h, key, wall=0.0):
    """The geometry of one bar w × h, from (key, w, h) alone: the well's outline and its two long walls, and the stone
    lying in it as facets (points, role, tone 0…1, x0, x1). Kept (LRU 64): new numbers redo only the display list.
    The result is shared: read it, never change it."""
    s = min(1.0, h / 12.0)
    rc = prng("stats:" + key, 3)

    def j(k=1.0):
        return (rc() * 2 - 1) * k * A
    c = max(1.1, h * .27)
    # TL, BL, TR, BR: no two corners alike (a corner never takes more than .4 of a tiny bar: none at the app's sizes)
    cor = [(min(c * (.55 + rc() * 1.5), w * .4), c * (.6 + rc() * .9)) for _ in range(4)]
    en = [abs(j(1.9)) * s for _ in range(4)] if w >= 30 else [0.0] * 4      # an end face leans
    amp = 1.15 * A * s
    tX, tD, tR = _run(key, 1, cor[0][0], w - cor[2][0], amp)
    bX, bD, bR = _run(key, 2, cor[1][0], w - cor[3][0], amp)
    tY = [.5 + d for d in tD]
    bY = [h - .5 - d for d in bD]
    T, B = _edge(tX, tY, tR), _edge(bX, bY, bR)
    eTL, eBL, eTR, eBR = (en[0], cor[0][1]), (en[1], h - cor[1][1]), (w - en[2], cor[2][1]), (w - en[3], h - cor[3][1])
    bed = T + [eTR, eBR] + B[::-1] + [eBL, eTL]
    walls = ([eBL, eTL] + T + [eTR], [eBR] + B[::-1] + [eBL])
    p = wall
    k = p * .41
    off = p - .5 if p <= 0 else p
    tY2 = [y + off for y in tY]
    bY2 = [y - off for y in bY]
    tx0, tx1, bx0, bx1 = tX[0] + k, tX[-1] - k, bX[0] + k, bX[-1] - k
    bt, bb = _edge(tX, tY2, tR, tx0, tx1), _edge(bX, bY2, bR, bx0, bx1)
    l0, l1 = (en[0] + p, cor[0][1] + k), (en[1] + p, h - cor[1][1] - k)
    r0, r1 = (w - en[2] - p, cor[2][1] + k), (w - en[3] - p, h - cor[3][1] - k)
    body = bt + [r0, r1] + bb[::-1] + [l1, l0]
    hh = bY2[0] - tY2[0]
    crown, foot = max(1.0, hh * .25), max(1.2, hh * .37)                    # lit from above: a slim crown, a deeper foot
    e = max(1.6, hh * .46)
    ex0, ex1 = e * (1 + j(.45)), e * (1 + j(.45))
    if w < 30:
        ex0 = ex1 = min(ex0, w * .22)
    faces = [(body, "body", 0)]
    inner = {}
    # each facet's depth, its right slant and its tone, drawn facet by facet from the left, the crown and the foot each
    # from its own stream (salts 4 · 6 the crown's, 5 · 8 the foot's): a wider bar adds facets on the right and changes
    # none on the left (the mock drew all the depths after all the slants, the foot's after the crown's: a resize
    # shifted every facet's depth and tone)
    for role, X, Y, R, sign, xf, xl, depth, ri, rt in (
            ("lit", tX, tY2, tR, 1, tx0, tx1, crown, prng("stats:" + key, 4), prng("stats:" + key, 6)),
            ("shade", bX, bY2, bR, -1, bx0, bx1, foot, prng("stats:" + key, 5), prng("stats:" + key, 8))):
        n = len(Y)
        IX = [p + ex0] + [0.0] * (n - 1) + [w - p - ex1]
        IY = []
        for i in range(n):
            IY.append(Y[i] + sign * depth * (1 + (ri() * 2 - 1) * .24 * A))
            if i + 1 < n:
                IX[i + 1] = X[i + 1] + _slant(ri())
        for i in range(n):
            u, gone = rt(), rt()
            if role == "lit":                      # the sheen breaks here and there; the foot is always in shade
                amt = .16 if gone < .2 * A else max(.5, min(1.0, .82 + (u - .5) * .7 * A))
            else:
                amt = max(.62, min(1.0, .84 + (u - .5) * .5 * A))
            q = _chain(X, Y, R, i, xf, xl) + [(IX[i + 1], IY[i]), (IX[i], IY[i])]
            faces.append((q if sign > 0 else q[::-1], role, amt))
        inner[role] = ((IX[0], IY[0]), (IX[-1], IY[-1]))
    faces.append(([l0, bt[0], inner["lit"][0], inner["shade"][0], bb[0], l1], "lit", .5))            # the left end, lit
    faces.append(([bt[-1], r0, r1, bb[-1], inner["shade"][1], inner["lit"][1]], "shade", .8))       # the right end, in shade
    faces = [(f, role, amt, min(q[0] for q in f), max(q[0] for q in f)) for f, role, amt in faces]
    return {"bed": bed, "walls": walls, "faces": faces, "body": body, "glint": [l0, bt[0], bt[1]], "h": h, "w": w, "p": p}


def hewn(w, h, key, known, coming=0.0, dim=False, well=True, glint=True, lip=None, ground=None):
    """One bar w × h -> ops. Known · coming up as one connected stone (colour only); the rest is the empty well.
    `dim`: a level that is not the lit one. `well=False`: the stone alone (a chip's swatch). Small bars (h < 9) take the
    quiet lip and no wall shadow. `ground`: the theme name of the slab under a well on a ground other than the tinted
    slab (its floor `cut` 5 % over it); None: `stats-well`."""
    if not w >= 1 or not h >= 1:
        return []
    small = h < SMALL
    g = stone(w, h, key, 0.0)
    pal = PART_DIM if dim else PART
    p = g["p"]
    mid = h / 2
    rl = prng("stats:" + key, 7)
    lean = [(rl() * 2 - 1) * .42 * A, (rl() * 2 - 1) * .42 * A, -.12 - rl() * .34]
    known = max(0.0, min(1.0, known))
    coming = max(0.0, min(1.0 - known, coming))
    xk = p + (w - 2 * p) * known
    xm = xk + (w - 2 * p) * coming
    full = xm >= w - p - .5
    ef = 0.0 if full else min(max(1.2, h * .2), max(0.0, xm - p - 2))        # the stone's own end face where it stops
    xe = xm - ef
    ops = []
    if well:
        ops.append(poly(g["bed"], WELL if ground is None else tone("cut", ground, .95)))
        if not full:                                                        # walls only where the well is open
            top = g["walls"][0] if p > 0 else _clip_line(g["walls"][0], xm - 1, w)
            low = g["walls"][1] if p > 0 else _clip_line(g["walls"][1], xm - 1, w)
            if len(top) > 1:
                ops.append(line(top, WALL, 1))
            open_ = _clip_line(g["walls"][0], xm + 1.5, w - 2)              # the top wall's shadow on the open floor
            if len(open_) > 1 and not small:
                ops.append(line([(x, y + 1) for x, y in open_], WALL_SHADOW, 1, .3))
            if len(low) > 1:
                ops.append(line(low, lip or (LIP_SMALL if small else LIP), 1))
    last = "coming" if coming > 0 else "known"
    parts = []
    if coming > 0:
        parts.append(("coming", xk if known > 0 else None, lean[0], None if full else xe, lean[2]))
    if known > 0:
        parts.append(("known", None, 0, xk if coming > 0 else (None if full else xe), lean[0] if coming > 0 else lean[2]))
    for name, xa, la, xb, lb in parts:
        t = pal[name]
        for pts, role, amt, x0, x1 in g["faces"]:
            lo = None if xa is None else xa - .6
            if (lo is not None and x1 < lo - h) or (xb is not None and x0 > xb + h):
                continue
            inside = (lo is None or x0 > lo + h) and (xb is None or x1 < xb - h)
            cut = pts if inside else _between(pts, lo, la, xb, lb, mid)
            if cut:
                ops.append(poly(cut, t["table"] if role == "body" else tone(t["table"], t[role], amt)))
    if not full and ef > 0 and (known > 0 or coming > 0):
        face = _between(g["body"], xe - .4, lean[2], xm, lean[2] * .35, mid)
        if face:
            ops.append(poly(face, tone(pal[last]["table"], pal[last]["shade"], .78)))
    if glint and known > 0 and xk > 26 and not dim and not small:           # one short lit edge on the crown: its own place
        r = prng("stats:" + key, 9)
        where, ln0 = r(), 7 + r() * 13
        spots = [f[0] for f in g["faces"][1:] if f[1] == "lit" and f[4] < xk - 6 and len(f[0]) >= 5]
        if where < .34 or not spots:
            a, b, c = g["glint"]
            ln = max(3.0, min(ln0, xk - 14, c[0] - b[0]))
            ops.append(line([(a[0] + .5, a[1] + .3), (b[0] + .2, b[1] + .5), (b[0] + ln, b[1] + .5)], GLINT, .7, .5))
        elif where < .67:
            f = spots[int(r() * len(spots)) % len(spots)]
            b, c = f[1], f[2]
            ops.append(line([(b[0], b[1] + .5), (min(c[0], b[0] + ln0), b[1] + .5)], GLINT, .7, .45))
    return ops


SWATCH = (16, 10)


def swatch(kind):
    """A chip's swatch 16 × 10 -> (ops, w, h): 'k' the known stone · 'c' coming up's · 'n' the empty well (not in your
    library)."""
    w, h = SWATCH
    if kind == "n":
        return hewn(w, h, "chip:n", 0, 0, glint=False), w, h
    return hewn(w, h, "chip:" + kind, 1 if kind == "k" else 0, 1 if kind == "c" else 0, well=False, glint=False), w, h


def columns(w, h, shares, key):
    """A title's new words per episode, or a tile's months: a cut column each (share 0…1 of `h`), lit on its top face
    only; no slot behind a column."""
    n = len(shares)
    if not n or not w > 0 or not h > 0:
        return []
    gap = max(2.0, min(4.0, w / n * .16))
    cw = (w - gap * (n - 1)) / n
    ops = []
    for i, s in enumerate(shares):
        r = prng(f"stats:{key}:{i}", 1)
        cm = min(4.0, cw * .3)
        cl, cr_, tilt, tn = cm * (1 + (r() * 2 - 1) * .5 * A), cm * (1 + (r() * 2 - 1) * .5 * A), (r() * 2 - 1) * .9 * A, r()
        if not s > 0:
            continue
        x0 = i * (cw + gap)
        x1 = x0 + cw
        y = h - max(h * min(1.0, s), cm + 3) + abs(tilt)
        top = [(x0, y + cl), (x0 + cl, y - tilt / 2), (x1 - cr_, y + tilt / 2), (x1, y + cr_)]
        ops += [poly(top + [(x1, h), (x0, h)], COLUMN), poly(top, tone(COLUMN, COLUMN_LIT, .8 + (tn - .5) * .4 * A)),
                poly([(x1 - 1.6, y + cr_ + .8), (x1, y + cr_), (x1, h), (x1 - 1.6, h)], COLUMN_SHADE)]
    return ops


def groove(w, key, h=5):
    """The groove under a Stats question, rougher than the app's: scored by hand in runs — each a hair up or down, some
    deeper, the lip lit in pieces -> ops in w × h. Stats screens only: Settings keeps its straight groove."""
    y = 1.0
    r = prng("stats:groove:" + key, 1)
    x = 0.0
    ops = []
    while x < w:
        ln = 26 + r() * 110 * (1.25 - A * .5)
        dy = (r() - .5) * 1.5 * A
        deep = 1.4 + (1.1 * A if r() < .3 else 0)
        lip = r()
        la = .25 + r() * .35
        x1 = min(w, x + ln)
        sl = (r() - .5) * 1.0 * A
        ops.append(poly([(x - 1.5, y + dy), (x1, y + dy + sl), (x1, y + dy + sl + deep), (x - 1.5, y + dy + deep)], GROOVE))
        if lip > .3 * A:                                    # the lit lip, in pieces
            ops.append(line([(x + 2, y + dy + deep + .5), (x1 - 3, y + dy + sl + deep + .5)], GROOVE_LIP, 1, la))
        x = x1
    return ops


def slab_edge(w, key, r_=12):
    """A Stats slab's lit top edge: lit in runs of unlike strength, never a break (a dim run reads as worn, a gap as
    missing)."""
    r = prng("stats:edge:" + key, 1)
    x = float(r_)
    ops = []
    while x < w - r_:
        ln = 36 + r() * 150
        a = .2 + r() * .8
        r()                                                 # (a draw the mock spends on a break it never makes)
        x1 = min(w - r_, x + ln)
        ops.append(line([(x, .5), (x1, .5)], EDGE, 1, round(1 - (1 - a) * min(1.0, A * 1.3), 2)))
        x = x1
    return ops


@functools.lru_cache(maxsize=32)
def gem_outline(seed):
    """The kit's cut gem's own outline (its closed line op), centred on its box, height 1."""
    P = [op for op in stone_ops("cut", "sapphire", seed) if op[0] == "line" and op[5]][0][1]
    xs, ys = [q[0] for q in P], [q[1] for q in P]
    hh = max(ys) - min(ys)
    cx, cy = (min(xs) + max(xs)) / 2, (min(ys) + max(ys)) / 2
    return tuple(((q[0] - cx) / hh, (q[1] - cy) / hh) for q in P)


def seat(x, cy, seed=1, size=20.0):
    """A milestone's end: the gem's empty seat — the kit gem's own outline and facet lines struck into the slab, its
    floor the seat's, its lower rim lit as the well's lower wall. Centred on (x, cy); `seed` the gem's."""
    P = [(x + px * size, cy + py * size) for px, py in gem_outline(seed)]          # T, UR, LR, B, LL, UL
    M1 = ((P[0][0] + P[1][0] + P[5][0]) / 3, (P[1][1] + P[5][1]) / 2 + size * .05)
    M2 = ((P[2][0] + P[3][0] + P[4][0]) / 3, (P[2][1] + P[4][1]) / 2 - size * .04)
    return [poly(P, SEAT), line([P[4], P[5], P[0], P[1], P[2]], WALL_SHADOW, 1), line([P[5], M1, P[1]], MARK, .8, .55),
            line([M1, M2], MARK, .8, .55), line([P[4], M2, P[2]], MARK, .8, .55), line([P[2], P[3], P[4]], LIP, 1.2)]
