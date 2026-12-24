"""New arrivals' figures kept on disk between two opens (CLOSED-2): what the arrivals worker answered for each file
— *N new*, its known and counted words, its known sentences — so the next open shows them at once and works out only
what moved.

**No second source:** a figure is the worker's own answer (`arrivals_worker.Worker.estimate`), kept under the `key` the
worker gave it. The key is made of all it was counted from: `fits` (the plan file; the known words, the word lists, the
frequency lists, the settings, the arguments and the app's version, as the worker matches a plan: `matched_parts`), then
the path, time and size of each earlier file of its show and of its own. The window works the key out again from the
disk as it stands (`fits`, `file_keys`) and shows a figure only under the very same one: anything moved is another key,
and the file is asked again. (The library's name tables moving alone don't move a key, as they don't in a window left
open: the next Generate does.)

`<local data>/arrival_numbers_<lang>.json`: {"version", "plan": the run the figures were read against, "rows": {key:
[n_new_top, n_new_after_show, known, counted, ks]}}. A file missing, half written or damaged is no figure at all: the
worker answers as before. Qt-free; the analyzer is imported when `fits` is asked (a worker thread's call).
"""
import hashlib
import json
import os

VERSION = 1
FIELDS = ("n_new_top", "n_new_after_show", "known", "counted", "ks")
# The run signature's parts a view must share with its plan for an answer to be exact (`plan_rules.part_digests`; the
# files are the arrivals' own business, the remembered band the band gate's).
MATCHED = ("known", "lists", "freq", "settings", "args", "engine")


def matched_parts(language, args):
    """{part: digest} of the run signature's `MATCHED` parts as they stand (None: they can't be read). `args`: the
    analyzer's, parsed."""
    from app import analyzer, plan_rules
    parts = analyzer.run_signature_parts(language, [], args)
    if parts is None:
        return None
    digests = plan_rules.part_digests(parts)
    return {name: digests.get(name) for name in MATCHED}


def fits_of(plan_stat, parts):
    """All a figure depends on but the files: `plan_stat` the plan file's (mtime_ns, size), `parts` `matched_parts`'.
    None when either can't be read: such a figure is never kept."""
    if plan_stat is None or parts is None:
        return None
    return json.dumps([list(plan_stat), parts], sort_keys=True)


def fits(language):
    """`fits_of` as the disk stands now, with the arguments a worker reads from the settings."""
    from app import analyzer, run_args, settings_manager
    try:
        st = os.stat(os.path.join(analyzer.RESULTS_DIR, analyzer.PLAN_FILE))
    except OSError:
        return None
    args = analyzer.parse_analysis_args(run_args.analyzer_args(settings_manager.load_settings(), language)[1:])
    return fits_of((st.st_mtime_ns, st.st_size), matched_parts(language, args))


def stamp(path):
    """A file as a key names it: its path, time and size (OSError when it can't be read)."""
    st = os.stat(path)
    return os.path.normcase(os.path.abspath(path)), st.st_mtime_ns, st.st_size


def file_keys(fits, stamps):
    """The key of each file of a show in turn, over the ones before it: `stamps` in the show's order."""
    said = hashlib.sha256(fits.encode("utf-8"))
    for one in stamps:
        said.update(json.dumps(one).encode("utf-8"))
        yield said.hexdigest()[:32]


def kept_part(answer):
    """What is kept of a worker's answer: never its words, its record or its pick (they are the worker's)."""
    return {name: answer.get(name) for name in (*FIELDS, "plan", "key")}


def path_of(language):
    from app.path_utils import get_local_data_path
    return os.path.join(get_local_data_path(), f"arrival_numbers_{language}.json")


def _sound(row):
    """Is a row of the file one `write` could have made? (A damaged one is asked again: never shown, never a dash.)"""
    if not isinstance(row, list) or len(row) != len(FIELDS):
        return False
    top, after, known, counted, ks = row
    return (all(type(n) is int for n in (top, known, counted)) and (after is None or type(after) is int)
            and (ks is None or isinstance(ks, list)))


def read(path):
    """{key: the answer it kept (`FIELDS` and "plan")}; {} for a file missing, damaged or another version's."""
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
        if data["version"] != VERSION:
            return {}
        plan = data["plan"]
        if not isinstance(plan, str):
            return {}
        return {key: dict(zip(FIELDS, row), plan=plan, key=key) for key, row in data["rows"].items()
                if _sound(row)}
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return {}


def write(path, plan, answers):
    """`answers` (worker's, each with its "key"), all of the run `plan`: whole or not at all. -> True when written; a
    disk that can't take it is no error: the next open works them out."""
    rows = {a["key"]: [a.get(name) for name in FIELDS] for a in answers}
    tmp = f"{path}.{os.getpid()}.tmp"
    try:
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump({"version": VERSION, "plan": plan, "rows": rows}, f, separators=(",", ":"))
        os.replace(tmp, path)
        return True
    except OSError as e:
        print(f"New arrivals: the figures couldn't be kept: {e}")
        try:
            os.remove(tmp)
        except OSError:
            pass
        return False
