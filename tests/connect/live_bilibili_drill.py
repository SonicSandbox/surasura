"""BILIBILI's proof run: a bilibili.com title's video fetched through Plan B's seam (Connect's `Steps.download` →
`online.fetch_bilibili` → the downloader's `fetch_video`), then real cards made from it on the DevTest profile — every
one deleted and counted back to zero. Never run by the suites; run by hand, holding Anki's machine lock:

    locks/with-lock.sh anki "BILIBILI" "<Anki: DevTest>" "BILIBILI drill" -- \\
        python tests/connect/live_bilibili_drill.py --profile DevTest --deck DevTest --anki-miner <anki-miner.exe> \\
            --am-home <a test copy's home> --episode "<a Japanese episode's video, without .mkv>" [--url …]

No network: the downloader's `fetch_video` is the one stand-in — it puts the given episode (a hard link, else a copy)
and its subtitle into Connect's own folder for the job, `online.place(job)`, as yt-dlp would leave a signed-in fetch
(`<BV id>.mkv` + `<BV id>.ja.ass`), and records what it was asked. Everything around it is the real code: bilibili's
own tick and a sign-in asked first (without either, nothing is fetched), never YouTube's tick; Anki Miner's own bundled
ffmpeg found and handed over (`clips._binaries`); the video kept for the job; three plain words of its subtitle picked
(`pick.pick`) and mined by the real Anki Miner into deck DevTest (`anki_miner.mine_batch`, as `live_drill.py` mines),
each note tagged `surasura::connect::test-<run id>`, found again, deleted and counted; then `drop_online` leaves no
video on the disk (the episode itself untouched).

Surasura's side runs in a scratch test root (settings.json there: bilibili's tick, a cookies.txt place, YouTube's tick
off). It refuses any Anki profile but DevTest (`getActiveProfile`, before any write) and the user's own Anki Miner
home: the installed Anki Miner runs on a test home (`ANKI_MINER_HOME`), as every drill since AM-UP (2026-11-24).
"""
import argparse
import datetime
import json
import os
import shutil
import sys

REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
BV = "BV1GJ411x7h7"
LINK = f"https://www.bilibili.com/video/{BV}"
TITLE = "ぼっち・ざ・ろっく！ 第2話 [bilibili drill]"


def _args():
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--profile", required=True)
    ap.add_argument("--deck", required=True)
    ap.add_argument("--anki-miner", required=True, help="Anki Miner's program (the installed one, AM-UP's am_pin)")
    ap.add_argument("--am-home", required=True, help="a test copy's home (ANKI_MINER_HOME)")
    ap.add_argument("--episode", required=True, help="the episode's video without .mkv (its .ja.ass beside it)")
    ap.add_argument("--am-profile", default="Surasura")
    ap.add_argument("--url", default="http://127.0.0.1:8765")
    ap.add_argument("--root", default=os.path.join(REPO, ".bilibili-drill"), help="Surasura's scratch root")
    return ap.parse_args()


def refuse(why):
    sys.exit(f"REFUSED: {why}")


def main():
    sys.path.insert(0, REPO)
    from app.path_utils import refuse_real_profile
    refuse_real_profile()           # a lane copy's drill never runs on the real profile (TOOLS-1205)
    a = _args()
    if a.profile != "DevTest" or a.deck != "DevTest":
        refuse("the drill runs on the DevTest profile and deck only")
    episode, subtitle_in = a.episode + ".mkv", a.episode + ".ja.ass"
    if not (os.path.isfile(episode) and os.path.isfile(subtitle_in)):
        refuse("--episode needs its .mkv and .ja.ass")
    home = os.path.realpath(a.am_home)
    if home == os.path.realpath(os.path.join(os.path.expanduser("~"), ".anki_miner")):
        refuse("that is the user's own Anki Miner home")
    os.environ["ANKI_MINER_HOME"] = home
    root = os.path.abspath(a.root)
    os.makedirs(root, exist_ok=True)
    os.environ["SURASURA_TEST_ROOT"] = root

    from app import analyzer, anki_connect, anki_match, cues, path_utils
    from app.connect import anki_miner, clips, fields, online, pick, runfile, runner
    from modules.youtube_downloader import downloader

    active = anki_connect.invoke("getActiveProfile", a.url, timeout=10)
    if active != a.profile:
        refuse(f'Anki is open on profile "{active}", not {a.profile}')
    before = os.stat(episode)

    # --- Surasura's side: the settings, the seam -------------------------------------------------------------------- #
    cookies = os.path.join(root, "bilibili-cookies.txt")
    with open(cookies, "w", encoding="utf-8") as f:
        f.write("# Netscape HTTP Cookie File\n")                # (never read: the fetch below is the stand-in)
    settings = {"target_language": "ja", "youtube_risk_acknowledged": False, "bilibili_risk_acknowledged": True,
                "bilibili_cookies": cookies}

    def save(**changed):
        with open(path_utils.get_user_file("settings.json"), "w", encoding="utf-8") as f:
            json.dump(dict(settings, **changed), f)
    asked = []

    def fetch_video(url, here, language, login, ffmpeg, on_progress=None, should_stop=None, timeout=None):
        asked.append({"url": url, "here": here, "language": language, "login": login, "ffmpeg": ffmpeg})
        os.makedirs(here, exist_ok=True)
        video, subtitle = os.path.join(here, f"{BV}.mkv"), os.path.join(here, f"{BV}.ja.ass")
        try:
            os.link(episode, video)
        except OSError:
            shutil.copy2(episode, video)
        shutil.copy2(subtitle_in, subtitle)
        if on_progress is not None:
            on_progress(100.0)
        return video, subtitle
    downloader.fetch_video = fetch_video
    online.ytdlp_folder = lambda: root                      # (the managed yt-dlp is never run: the seam stands in)

    miner = a.anki_miner
    steps = runner.Steps({"connect_anki_miner_path": miner})
    steps.title = lambda lang, job: TITLE
    run_id = datetime.datetime.now().strftime("%Y%m%d%H%M%S")
    job = {"id": int(run_id[-6:]), "item_id": 1, "tag": f"u-{run_id}"}
    web = {"site": online.BILIBILI_COM, "url": LINK, "names": ["結束バンド", f"{TITLE} [bilibili-{BV}]"],
           "captions": "manual"}
    failed = []

    # --- 1. without bilibili's tick, or without a sign-in, nothing is fetched (YouTube's tick never enough) --------- #
    for changed, words in (({"bilibili_risk_acknowledged": False, "youtube_risk_acknowledged": True},
                            online.BILIBILI_NOT_TICKED),
                           ({"bilibili_cookies": "", "youtube_risk_acknowledged": True}, online.BILIBILI_NO_LOGIN)):
        save(**changed)
        try:
            steps.download("ja", job, web)
            failed.append(f"fetched with {changed}")
        except runner.Needs as n:
            if n.say != words:
                failed.append(f"{changed}: said {n.say!r}")
    if asked:
        failed.append(f"asked {len(asked)} fetch(es) before the tick and a sign-in")
    print(f"turned away without the tick / a sign-in: {'yes' if not failed else 'NO'}")

    # --- 2. the fetch, as Connect's runner asks it -------------------------------------------------------------------- #
    save()
    found = clips._binaries(miner)
    if found is None:
        refuse("this Anki Miner has no bundled ffmpeg (a source checkout): bilibili.com's cards can't be made with it")
    video, subtitle = steps.download("ja", job, web)
    place = online.place(job["id"])
    print(f"fetched: {os.path.basename(video)} + {os.path.basename(subtitle)} into {place}")
    if len(asked) != 1:
        failed.append(f"{len(asked)} fetches")
    else:
        got = asked[0]
        if got["url"] != LINK or got["login"] != cookies or got["language"] != "ja":
            failed.append(f"asked {got['url']} as {got['language']} signed in with {got['login']!r}")
        if os.path.normcase(got["ffmpeg"]) != os.path.normcase(os.path.dirname(found[0])):
            failed.append(f"ffmpeg {got['ffmpeg']}, not Anki Miner's {os.path.dirname(found[0])}")
    if not all(online._inside(p, place) for p in (video, subtitle)):
        failed.append("the video or its subtitle outside the job's folder")
    if steps.fetched_with.get(str(job["id"])) != online.SITE_CAPTIONS:
        failed.append(f"fetched_with {steps.fetched_with.get(str(job['id']))}")
    if steps.download("ja", job, web) != (video, subtitle) or len(asked) != 1:
        failed.append("not kept for the job: fetched again")

    # --- 3. three plain words of its subtitle, mined into DevTest ------------------------------------------------- #
    analyzer.SANITIZE_JA = True
    read = cues.read(subtitle, "ja")
    every = pick.pick(read, cues.tokens(read, "ja"), "ja", lambda key: False, mode="unknown")["words"]
    words = [w for w in every if w["predicted_class"] is None and not w.get("name")
             and any("一" <= c <= "鿿" for c in w["word"])][:3]
    if len(words) < 3:
        refuse("the episode gave fewer than three plain words")
    print(f"words: {', '.join(w['word'] for w in words)}")
    name = f"test-{run_id}"
    tag = runfile.job_tag(name)
    run_dir = os.path.join(root, "runs", name)
    os.makedirs(run_dir, exist_ok=True)
    info = anki_miner.version(miner)
    profiles = anki_miner.profiles(miner)
    selected = [p.get("id") for p in profiles if p.get("active")]
    try:
        profile = anki_miner.choose_profile(info, profiles, a.am_profile)
    except anki_miner.AnkiMinerError as e:
        refuse(e.message)
    export = os.path.join(run_dir, "export.json")
    try:
        mapping = fields.from_export(anki_miner.settings_export(miner, "ja", export, profile))
    finally:
        if os.path.exists(export):
            os.remove(export)
    mapping = mapping._replace(deck=a.deck)
    fields.check_note_type(mapping, anki_connect.invoke("modelFieldNames", a.url, modelName=mapping.note_type))
    ready = anki_miner.check(miner, "ja", profile)
    skip = anki_miner.SETTINGS_ITEMS | anki_miner.NOT_FOR_MINE
    items = {i.get("name"): i for i in ready.get("items") or () if i.get("name") not in skip}
    missing = list(anki_miner.unfinished(items, ready.get("ready")))
    if missing:
        refuse(f"Anki Miner isn't ready: {', '.join(missing)}")
    anki_miner.preflight = lambda path, language, name_, known=None: (info, profile)
    print(f"Anki Miner {info.get('app')} · Anki {active} · deck {mapping.deck} · note type {mapping.note_type} · {tag}")
    done = anki_miner.mine_batch(miner, "ja", name, video, subtitle, words, mapping, "Surasura", run_dir, a.url,
                                 timeout=30 * 60)
    for o in done["outcomes"]:
        print(f"  {o['outcome']:13} {o['word']:10} note {o['note_id']}  line {o['line_start']} -> "
              f"{o['returned_start']}")
    made = [o for o in done["outcomes"] if o["outcome"] == "made"]
    query = anki_miner.tag_query(tag)
    tagged = anki_connect.notes_info(a.url, anki_connect.find_notes(a.url, query))
    fronts = sorted(anki_match.card_word(((n.get("fields") or {}).get(mapping.word) or {}).get("value") or "")
                    for n in tagged)
    print(f"notes with the tag {len(tagged)}: {', '.join(fronts)}")

    # --- teardown, counted: the notes, the job's video ------------------------------------------------------------ #
    with anki_connect.writer("BILIBILI drill teardown", wait=60):
        ids = anki_connect.find_notes(a.url, query)
        if ids:
            anki_connect.invoke("deleteNotes", a.url, notes=ids)
    left = anki_connect.find_notes(a.url, query)
    after = [p.get("id") for p in anki_miner.profiles(miner) if p.get("active")]
    steps.drop_online(job)
    gone = not os.path.exists(place)
    still = os.stat(episode)
    print(f"made {len(made)} of {len(words)}; deleted {len(ids)}; left with the tag: {len(left)}; the job's video "
          f"{'gone' if gone else 'LEFT'}; the episode {'untouched' if still.st_size == before.st_size else 'CHANGED'}; "
          f"Anki Miner's selected profile {'unchanged' if after == selected else f'CHANGED {selected} -> {after}'}")
    if left:
        failed.append(f"notes left with {tag}: {left}")
    if not gone:
        failed.append(f"the job's folder left: {place}")
    if (still.st_size, still.st_mtime) != (before.st_size, before.st_mtime):
        failed.append("the episode changed")
    if after != selected:
        failed.append("the selected profile changed")
    if len(made) != len(words):
        failed.append(f"made {[o['word'] for o in made]}, wanted {[w['word'] for w in words]}")
    if failed:
        print("FAILED: " + "; ".join(failed))
        return 1
    print("DRILL PASSED")
    return 0


if __name__ == "__main__":
    sys.exit(main())
