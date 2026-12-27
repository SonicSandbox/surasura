"""ANKI-PROFILE's proof on DevTest: an episode waiting for one Anki profile while another is open goes on, by itself, once
the learner says to use the open one — and the cards made in the profile left are never read as deleted (never run by the
suites; by hand, under `with-lock.sh anki`, Anki open — the drill loads DevTest and puts the profile back at the end).

    ANKI_MINER_HOME=<a throwaway home, its deck DevTest> python tests/connect/live_anki_profile_drill.py \\
        --profile DevTest --anki-miner <AnkiMiner.exe> --video <a 40 s test video> [--code <a tree>] [--how command]

- A scratch root (`SURASURA_TEST_ROOT`): a library, known words, a ledger and Connect's setup record of its own. The
  record names the profile left (`Drill A`, a name only: no such profile is opened); DevTest is open.
- One episode dropped as hato drops it. `surasura-cli connect` as a child: it must wait, and make nothing.
- Cards made in the profile left: a finished job of the ledger whose note ids DevTest hasn't, older than the change.
- `--how press` (the window's): another profile's name first (refused, nothing changed), then
  `setup.use_profile("DevTest")`. `--how command`: `surasura-cli setup --use-anki-profile`, as a learner types it.
- `connect` again: the episode's cards are really made, in DevTest, by Anki Miner. Then once more (a new run's
  deleted-card look, with a card of DevTest's own there): what is read as deleted by the learner.
- `--code`: another version's tree (its `app/`, `templates/`, `tests/connect_helpers.py`), for a before and an after.

`getActiveProfile == "DevTest"` before every run and at teardown. Teardown: every note of the drill's jobs deleted
(holding `anki-writer`) and counted back to 0, the media they name deleted, then the profile `--back-to`.
"""
import argparse
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time

REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
RESOURCES = os.path.join(REPO, "tests", "Test Resources")
LEFT = "Drill A"                                    # the profile the record names: never opened, never made
# one new word a line (灯台, 羅針盤): a line with more than one waits for an easier sentence
LINES = ("昨日は海に行きました。", "灯台が見えた。", "これは羅針盤です。")
MADE_THERE = ("約束", "気配", "雰囲気")             # words whose cards were made in the profile left


def say(*parts):
    print(time.strftime("%H:%M:%S"), *parts, flush=True)


def _args():
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--profile", required=True)
    ap.add_argument("--anki-miner", required=True)
    ap.add_argument("--video", required=True)
    ap.add_argument("--code", default=REPO)
    ap.add_argument("--how", choices=("press", "command"), default="press")
    ap.add_argument("--url", default="http://127.0.0.1:8765")
    ap.add_argument("--back-to", default="User 1", help="the profile loaded at the end")
    return ap.parse_args()


def main():
    a = _args()
    sys.path.insert(0, os.path.abspath(a.code))
    from app.path_utils import refuse_real_profile
    refuse_real_profile()           # never the real data folders
    code = os.path.abspath(a.code)
    if a.profile != "DevTest":
        sys.exit("REFUSED: the drill runs on the DevTest profile only")
    home = os.path.realpath(os.environ.get("ANKI_MINER_HOME") or os.path.expanduser("~/.anki_miner"))
    if home == os.path.realpath(os.path.expanduser("~/.anki_miner")):
        sys.exit("REFUSED: ANKI_MINER_HOME must name a throwaway home, never the learner's own")
    root = tempfile.mkdtemp(prefix="anki-profile-drill-")
    os.environ["SURASURA_TEST_ROOT"] = root
    os.environ.pop("SURASURA_NO_ANKI_SYNC", None)
    from app import anki_connect

    def ask(action, **params):
        return anki_connect.invoke(action, a.url, timeout=60, **params)

    def write(action, **params):
        with anki_connect.writer("ANKI-PROFILE drill", wait=60):
            return ask(action, **params)

    def on(profile):
        for _ in range(60):
            try:
                if ask("getActiveProfile") == profile:
                    return True
            except anki_connect.AnkiError:
                pass
            time.sleep(1)
        return False

    def devtest():
        if ask("getActiveProfile") != "DevTest":
            sys.exit("STOPPED: Anki isn't on DevTest")

    def cli(*args):
        """`surasura-cli <args>` as a child of the tree's own -> its last answer."""
        child = subprocess.run([sys.executable, "-m", "app.cli", *args], cwd=code, capture_output=True, timeout=400)
        lines = [json.loads(x) for x in child.stdout.decode("utf-8", "replace").splitlines() if x.startswith("{")]
        if child.returncode:
            say("  exit", child.returncode, child.stderr.decode("utf-8", "replace")[-600:])
        return lines[-1] if lines else None

    if ask("guiReviewActive"):
        sys.exit("REFUSED: someone is reviewing in Anki")
    found = ask("getActiveProfile")
    if found != "DevTest":
        say("loading DevTest (found", found, ")")
        write("loadProfile", name="DevTest")
        on("DevTest")
    out = {"root": root, "code": code, "how": a.how, "profile_found": found}
    ours = []
    try:
        devtest()
        # --- the learner's setup, the record naming the profile left ----------------------------------------------- #
        from app import library_store
        from app.connect import anki_miner, library, runfile, setup
        from app.connect.ledger import Ledger
        from app.path_utils import get_data_path, get_user_files_path
        os.makedirs(os.path.join(root, "data", "ja", "HighPriority"))
        os.makedirs(os.path.join(root, "User Files", "ja"))
        shutil.copy2(os.path.join(RESOURCES, "ja", "KnownWord.json"), os.path.join(root, "User Files", "ja"))
        shutil.copytree(os.path.join(code, "templates"), os.path.join(root, "templates"))
        settings = {"target_language": "ja", "connect_enabled": True, "connect_open_anki": False,
                    "anki_connect_url": a.url, "anki_sync_decks": {"ja": ["DevTest"]},
                    "anki_sync_fields": {"ja": ["Expression"]}, "connect_anki_miner_path": os.path.abspath(a.anki_miner),
                    "connect_mine_words": "unknown", "connect_every_word": True,
                    "connect_trust_timing": True, "enable_junban": False,
                    "logic": {"selection": {"min_count": 1, "band": "native"}}}
        with open(os.path.join(root, "settings.json"), "w", encoding="utf-8") as f:
            json.dump(settings, f, ensure_ascii=False)
        assert library_store.maintain("ja", get_data_path("ja"), get_user_files_path("ja"),
                                      from_folders=True) == library_store.EXIT_DONE
        with library.open_store("ja") as store:
            store.bookkeeping({"mine_line": 20, "arrivals_on": 0}, copy_carries=True)
            library.ensure_reader(store)
        from app import anki_sync
        first = anki_sync.sync("ja", a.url, ["DevTest"], ["Expression"])
        assert first.error is None, first.error
        past = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(time.time() - 30 * 86400))
        setup.write_record({"anki_profile": LEFT, "anki_profile_at": past})

        # --- one episode, as hato drops it ------------------------------------------------------------------------- #
        folder = os.path.join(get_data_path("ja"), *library_store.HATO_FOLDER.split("/"))
        os.makedirs(folder, exist_ok=True)
        with open(os.path.join(RESOURCES, "connect", "pairing_v1.json"), encoding="utf-8") as f:
            pairing = json.load(f)

        def drop(name, lines):
            path = os.path.join(folder, name)
            with open(path, "w", encoding="utf-8", newline="\n") as f:
                for n, line in enumerate(lines):
                    f.write(f"{n + 1}\n00:00:{5 + n * 8:02d},000 --> 00:00:{9 + n * 8:02d},000\n{line}\n\n")
            with open(path, "rb") as f:
                sha = hashlib.sha256(f.read()).hexdigest()
            record = dict(pairing, schema=1, language="ja", library_path=path, subtitle_sha256=sha, verdict="timed",
                          timing={"outcome": "CONFIDENT", "offset_s": 0.0, "segments": 1, "reference": "text-track"},
                          video_path=os.path.abspath(a.video), video_size=os.path.getsize(a.video),
                          content_key="v1-" + hashlib.sha256((root + name).encode()).hexdigest())
            with library.open_store("ja") as store:
                return store.register(path, record).added[0]
        item, earlier = drop("Drill Show - 02.ja.srt", LINES), drop("Drill Show - 01.ja.srt", LINES[::2])

        def jobs():
            with Ledger() as ledger:
                return ledger.jobs("ja")

        def notes():
            return sorted({n for j in jobs() if j["item_id"] == item
                           for n in ask("findNotes", query=anki_miner.tag_query(runfile.job_tag(j["tag"])))})

        def deleted():
            """The cards read as deleted by the learner: the notes *Needs you* asks about."""
            with Ledger() as ledger:
                if not ledger.conn.execute("SELECT 1 FROM sqlite_master WHERE name = 'deleted'").fetchone():
                    return []
                return sorted(r[0] for r in ledger.conn.execute("SELECT word FROM deleted"))

        # --- cards made in the profile left ------------------------------------------------------------------------ #
        there = [int(time.time() * 1000) - (9 - n) * 86400000 for n in range(len(MADE_THERE))]
        assert not [n for n in ask("notesInfo", notes=there) if n]
        with Ledger() as ledger:
            job_id = ledger.queue("ja", earlier, "user", None, store_id="drill-there")
            ledger.end_batch(job_id, 1, "done", [{"word": w, "reading": "", "outcome": "made", "note_id": n}
                                                 for w, n in zip(MADE_THERE, there)], deck="DevTest")
            ledger.set_state(job_id, "done")
            with ledger.conn:
                ledger.conn.execute("UPDATE jobs SET created_at = ?, updated_at = ? WHERE id = ?", (past, past, job_id))
        with library.open_store("ja") as store:
            library.record_batch(store, earlier, {w: [n] for w, n in zip(MADE_THERE, there)}, past, batch="there")

        # --- it waits ---------------------------------------------------------------------------------------------- #
        devtest()
        answer = cli("connect", "--looks", "1")
        out["waits"] = {"answer": answer, "jobs": [(j["state"], j["reason"]) for j in jobs()], "notes": len(notes())}
        say("waits:", json.dumps(out["waits"], ensure_ascii=False))

        # --- the learner says so ----------------------------------------------------------------------------------- #
        devtest()
        if a.how == "command":
            answer = cli("setup", "--use-anki-profile")
            out["said"] = {"profile": (answer or {}).get("anki_profile"), "ready": (answer or {}).get("ready"),
                           "error": (answer or {}).get("error")}
        else:
            wrong = setup.use_profile(settings, "ja", "Drill C")
            out["another_name"] = {"ok": wrong["ok"], "say": wrong["say"], "record": setup.anki_profile()}
            started = time.monotonic()
            out["said"] = setup.use_profile(settings, "ja", "DevTest")
            out["said_seconds"] = round(time.monotonic() - started, 2)
        out["record"] = {k: v for k, v in setup.read_record().items() if k.startswith("anki_profile")}
        say("said:", json.dumps(out["said"], ensure_ascii=False, default=str), "· record", out["record"])

        # --- the waiting episode goes on --------------------------------------------------------------------------- #
        for step in ("goes_on", "next_run"):
            devtest()
            cli("connect", "--looks", "3")
            ours = notes()
            info = ask("notesInfo", notes=ours) if ours else []
            out[step] = {"jobs": [(j["state"], j["reason"]) for j in jobs() if j["id"] != job_id], "notes": len(ours),
                         "words": [((n.get("fields") or {}).get("Expression") or {}).get("value") for n in info],
                         "read_as_deleted": deleted()}
            say(step + ":", json.dumps(out[step], ensure_ascii=False))
    finally:
        try:
            if ask("getActiveProfile") == "DevTest":
                if "notes" in locals():
                    ours = notes()
                if ours:
                    fields = json.dumps(ask("notesInfo", notes=ours))
                    write("deleteNotes", notes=ours)
                    brought = set(re.findall(r"sl-[0-9a-f]{16}\.\w+", fields))      # Anki Miner's own names
                    for name in brought:
                        write("deleteMediaFile", filename=name)
                    out["media_deleted"] = len(brought)
                out["teardown_left"] = len(ask("notesInfo", notes=ours) and
                                           [n for n in ask("notesInfo", notes=ours) if n]) if ours else 0
        finally:
            if a.back_to and a.back_to != "DevTest":
                write("loadProfile", name=a.back_to)
                on(a.back_to)
                out["profile_back"] = ask("getActiveProfile")
            print(json.dumps(out, ensure_ascii=False, indent=1, default=str))


if __name__ == "__main__":
    main()
