"""What a connection that just met "malformed" sees, page by page, beside what a fresh connection reads -> text. Called at
the error, the connection still open and in its transaction: its pages are its own cache's."""
import collections, os, pathlib, sqlite3
def say(conn, path):
    out = [f"sqlite {sqlite3.sqlite_version} in_transaction {conn.in_transaction}"]
    try: mine = conn.serialize()
    except Exception as e: mine = None; out.append(f"this connection's pages: {e!r}")
    try:
        other = sqlite3.connect(pathlib.Path(path).as_uri() + "?mode=ro", uri=True, timeout=2)
        try: right, check = other.serialize(), other.execute("PRAGMA integrity_check(5)").fetchall()
        finally: other.close()
        out.append(f"a fresh connection: integrity_check {check}")
    except Exception as e: right = None; out.append(f"a fresh connection: {e!r}")
    if mine is None or right is None: return "\n".join(out)
    P = int.from_bytes(right[16:18], "big") or 4096; P = 65536 if P == 1 else P
    pages = lambda b: [b[i:i + P] for i in range(0, len(b), P)]
    a, b = pages(mine), pages(right); where = collections.defaultdict(list)
    for i, p in enumerate(b): where[p].append(i + 1)
    out.append(f"pages: here {len(a)}, fresh {len(b)}")
    for i in range(max(len(a), len(b))):
        x, y = a[i] if i < len(a) else b"", b[i] if i < len(b) else b""
        if x != y:
            d = [j for j in range(min(len(x), len(y))) if x[j] != y[j]]
            kind = "zeros" if x and not any(x) else f"page {where[x]}'s bytes" if x in where else f"{len(d)} bytes differ, {d[:1]} to {d[-1:]}"
            out.append(f"WRONG page {i + 1}: {kind}\n  here  {x[:96].hex()}\n  right {y[:96].hex()}" + (f"\n  at the first difference: here {x[d[0]:d[0]+64].hex()} right {y[d[0]:d[0]+64].hex()}" if d else ""))
    if mine == right: out.append("no page differs now: the wrong bytes are gone from its cache")
    return "\n".join(out)
