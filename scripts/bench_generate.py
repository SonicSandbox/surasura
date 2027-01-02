"""Compare two checkouts with fresh, isolated Japanese and Chinese libraries.

    python scripts/bench_generate.py --reference ../baseline --output ../measurements ja zh
    Add --quick for common edits only, --repeat 3 for alternating performance samples.
    --extended-known adds a sentence card, off-list learning and a reversal in each language.
    --keeper also measures the window's decision before launching the analyzer, with a plan open.
    Both checkouts get their app bytecode compiled before timing (also works with fresh Git archives).
    --join includes a Qt decision under load. --index-source DIR also measures cold
    indexing after setup and New arrivals, using a prepared, read-only fixture for one language.

Use the project's timed lock on the shared desktop. No live profile or network.

A closed store snapshot per operation, restored to the same absolute paths before each
analyzer. Check both sides against the same action, then use the reference state to
prepare the next edit. Retain both output trees and logs for mismatch diagnosis.
"""
import argparse
import base64
import csv
import gzip
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile

from bench_measure import measure


def env_for(tree, root):
    return dict(
        os.environ,
        SURASURA_TEST_ROOT=str(root),
        PYTHONPATH=str(tree),
        PYTHONHASHSEED="0",
        PYTHONIOENCODING="utf-8",
        APPDATA=str(root / "appdata"),
        LOCALAPPDATA=str(root / "localappdata"),
        XDG_DATA_HOME=str(root / "localappdata"),
        SURASURA_NO_UPDATE_CHECK="1",
        SURASURA_NO_ANKI_SYNC="1",
        SURASURA_NO_AUTOINDEX="1",
        SURASURA_NO_UI_TIMERS="1",
        OPENBLAS_NUM_THREADS="1",
    )


LIST = 'priority_learning_list.csv'
WEIGHTS = dict(high=19, low=7, goal=3)
TIERS = ('now', 'soon', 'goal', 'graduated')
PAIRS = [
    'full',
    'same',
    'move',
    'forced',
    'mixed',
    'front',
    'watched',
    'known',
    'weights',
    'weighted-move',
    'weighted-forced',
    'coverage',
    'i1',
]
KNOWN_CASES = ['known-floor', 'known-card', 'known-off-list', 'known-restored']
# In each real sentence the first test word occurs at least four times in this library,
# the second three times. The final word comes from outside the learner's collection.
KNOWN_SAMPLES = {
    'ja': ('ごとん', 'かさかさ', '風がどうと吹いてきて、草はざわざわ、木の葉はかさかさ、木はごとんごとんと鳴りました。', '大衆食堂'),
    'zh': ('一起', '电影', '我和她一起去看电影。', '电磁铁'),
}


def keeper_sample(lang, conf):
    """Time the settled edit through the controller request. No timer delay or analyzer startup."""
    from statistics import median
    import time
    from types import SimpleNamespace
    from app.services import journey

    conf['logic']['context'].update(min_chars=10, preferred_max_chars=50, max_contexts=3)
    conf.update(ensure_audio_example=False, exclude_single=True)
    requests = []

    def request(*args, **kwargs):
        requests.append('redraw' if kwargs.get('argv') else 'full')
        return SimpleNamespace(quiet=True)

    controller = SimpleNamespace(request=request, on_end=lambda callback: None)
    keeper = journey.JourneyKeeper(controller, lang, settings=lambda: conf, battery=lambda: False)
    keeper._last_plan = journey._load_plan(keeper._path())
    assert keeper._last_plan is not None
    elapsed = []
    for i in range(6):
        requests.clear()
        keeper._wanted = True
        if i == 1:
            cpu = time.process_time()
        start = time.perf_counter()
        keeper._fire(0)
        elapsed.append((time.perf_counter() - start) * 1000)
        if not i:
            first = requests.copy()
        assert requests == first and len(requests) == 1, (requests, first)
    print(json.dumps(dict(mode=first[0], median_ms=median(elapsed[1:]),
                          mean_cpu_ms=(time.process_time() - cpu) * 1000 / 5)))


def worker(root, lang, action):
    # Always prepare inputs with the reference. Any absolute path cached by
    # the token store or analyzer will resolve identically for both children.
    if not __debug__ or not os.environ.get('SURASURA_TEST_ROOT'):
        raise SystemExit('Run via with-lock.sh and Python without -O')
    from app import library_store as ls, settings_manager as settings, path_utils as pu

    assert Path(os.environ['SURASURA_TEST_ROOT']).resolve() == root
    assert root.name == "current" and root.parent.parent.name.startswith("edits-")
    data, user = pu.get_data_path(lang), pu.get_user_files_path(lang)
    assert Path(data).resolve() == root / 'data' / lang
    assert Path(user).resolve() == root / 'User Files' / lang
    assert Path(pu.get_settings_path()).resolve() == root / 'settings.json'
    if action == 'keeper':
        return keeper_sample(lang, settings.load_settings())
    resources = Path.cwd() / 'tests' / 'Test Resources' / lang

    def maintain(initial=False):
        code = ls.maintain(lang, data, user, from_folders=initial)
        assert code in (ls.EXIT_DONE, ls.EXIT_NOTHING), code

    def write(rel, text):
        path = Path(data) / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open('x', encoding='utf8', newline='') as out:
            out.write(text)
        os.utime(path, (1759000000, 1759000000))
        return str(path)

    if action in ('init', 'weights', 'setup', 'arrivals'):
        conf = settings.load_settings()
        conf.update(covers_download=False, use_every_core=False, index_pool_workers=None)
        if action == 'weights':
            conf['logic']['weights'].update(WEIGHTS)
        assert settings.save_settings(conf)
    if action in ('setup', 'arrivals'):
        from app import sources

        maintain(True)
        with ls.open_store(lang, data, user) as db:
            key = db.add_source((root.parent / 'source.txt').read_text('utf8'))
            result = sources.scan(db, lang, key, first=action == 'setup')
            assert result['reachable'] and result['added'] and not result['busy'], result
            assert sources.scan(db, lang, key)['added'] == 0
    elif action == 'init':
        from tests import plan_file_cases as cases

        known = resources / ('KnownWord.json' if lang == 'ja' else 'KnownWords.json')
        shutil.copy2(known, Path(user) / 'KnownWord.json')
        maintain(True)  # Build the empty store first. Never hand-write a manifest.
        with ls.open_store(lang, data, user) as db:
            groups = {tier: [] for tier in TIERS[:3]}
            for tier, name, text in cases._rp2(lang):
                section = '喫茶店の朝' if name.endswith('.srt') else '短編集'
                path = write(f'{cases.TIER_FOLDER[tier]}/{section}/{name}', text)
                groups[tier].append(path)
            # Keep the first three episodes together before splitting the run.
            if lang == 'zh':
                subs = [
                    write('HighPriority/夜市/' + name, (resources / name).read_text('utf-8-sig'))
                    for name in ['night_market.srt', 'utterances_sample.srt', 'repeated_lines.zh.srt']
                ]
                groups['now'][:0] = subs
            groups['soon'].append(write('LowPriority/短編集/空白の章.txt', ''))
            for tier, files in groups.items():
                assert len(db.insert(files, tier, placement='top').added) == len(files)
    elif action == 'state':
        with ls.open_store(lang, data, user) as db:
            state = dict(
                order={t: db.ids(t) for t in TIERS},
                versions=db.versions(),
                schedule=db.schedule(with_aside=True),
                growth=list(
                    db.conn.execute(
                        'SELECT item_id, kind, known, counted, unknown ' 'FROM growth ORDER BY item_id, kind'
                    )
                ),
            )
            assert state['growth']
            (root / 'state.json').write_text(json.dumps(state, sort_keys=True, ensure_ascii=False), 'utf8')
        return
    else:
        with ls.open_store(lang, data, user) as db:
            now, soon, goal, done = [db.ids(t) for t in TIERS]
            if action == 'move':
                # Place a different work among the opening episodes. Finishing it
                # below leaves contiguous rows of that same work on either side.
                assert db.move([goal[0]], 'now', before_id=now[1], in_order=False)
                assert db.ids('now') == now[:1] + goal[:1] + now[1:]
            elif action == 'mixed':
                ids = [now[1], now[4], now[-2]]
                assert db.finish(ids) is not None
                assert set(db.ids('graduated')) == set(done + ids)
                assert db.ids('now') == [i for i in now if i not in ids]
                assert db.ids('soon') == [i for i in soon if i not in ids]
            elif action == 'front':
                src = 'utterances_sample.srt' if lang == 'ja' else 'patterns_zh_sample_trad.txt'
                path = write('HighPriority/新作/' + src, (resources / src).read_text('utf-8-sig').replace('\n', '\r\n'))
                ids = list(db.insert([path], 'now', placement='top').added)
                assert len(ids) == 1 and db.ids('now') == ids + now
            elif action == 'watched':
                assert db.set_watched([now[1], now[3], now[-1]])
            elif action == 'known' or action in KNOWN_CASES[1:]:
                known = Path(user) / 'KnownWord.json'
                source = known
                if action == 'known':
                    learned = list(dict.fromkeys(row[0] for row in projected(root)))[:5]
                    assert learned
                else:
                    # Start each sync from the same known set. A single sentence field
                    # teaches several words. Later only the unlisted term remains known.
                    source = root.parent / 'known-floor' / 'base' / known.relative_to(root)
                    _, off_list, sentence, unrelated = KNOWN_SAMPLES[lang]
                    learned = {'known-card': [sentence, unrelated], 'known-off-list': [off_list],
                               'known-restored': []}[action]
                record = json.loads(pu.read_text(str(source), lang, errors='strict'))
                words = record['words'] if isinstance(record, dict) else record
                words.extend(dict(dictForm=lemma, knownStatus='KNOWN') for lemma in learned)
                known.write_text(json.dumps(record, ensure_ascii=False), 'utf8')
            elif action == 'weights':
                db.set_soon_line(2)
                assert db.ids('soon') and db.ids('now')
            elif action == 'weighted-move':
                assert db.move([now[0]], 'soon', after_id=soon[-1], in_order=False)
                assert (db.ids('now') + db.ids('soon')) == now[1:] + soon + now[:1]
            else:
                assert action in ('weights', 'same', 'forced', 'weighted-forced', 'coverage', 'i1', 'known-floor')
    maintain()


def child(root, tree, lang, job, log, force=False):
    env = env_for(tree, root)
    env.update(
        ANKI_MINER_HOME=str(root / 'no-anki-miner'),
        SURASURA_ANKI_CLOSED='8765',
        SURASURA_SENTENCE_TABLE='2',
        PYTHONDONTWRITEBYTECODE='1',
    )
    env.pop('SURASURA_FORCE_RUN', None)
    if force:
        env['SURASURA_FORCE_RUN'] = '1'
    if job == 'index':
        cmd = [sys.executable, 'app_entry.py', 'index', '--headless', '--language=' + lang]
    elif isinstance(job, str):
        cmd = [sys.executable, str(Path(__file__).resolve()), '--worker', str(root), lang, job]
    else:
        cmd = [
            sys.executable,
            'app_entry.py',
            'analyzer',
            '--headless',
            '--language=' + lang,
            '--static',
            '--no-open',
            '--progress-json',
            '--context-min=10',
            '--context-max=50',
            *job,
        ]
    with log.open('xb') as out:
        code, metrics = measure(cmd, tree, env, out)
    text = log.read_text('utf8', errors='replace')
    if code or 'Traceback (most recent call last)' in text:
        raise RuntimeError(f'{log}: exit {code}\n{text[-2400:]}')
    return text, metrics


def hashes(root):
    results = root / 'results'
    out = {}
    for path in sorted(results.rglob('*')):
        if not path.is_file():
            continue
        blob = path.read_bytes()
        if path.suffix == '.gz':
            blob = gzip.decompress(blob)
        elif path.name == 'reading_list_static.html':
            # Only elapsed render timestamp varies, all actual dates remain signed.
            blob = re.sub(rb'"stamp":"\d+"', b'"stamp":""', blob, count=1)
        elif path.name == 'journey_words.json':
            # names_key is the checkout mtime and byte length of three Python modules. Compare the memo itself.
            memo = json.loads(blob)
            memo.pop('n_key', None)
            blob = json.dumps(memo, sort_keys=True).encode()
        out[path.relative_to(results).as_posix()] = hashlib.sha256(blob).hexdigest()
    assert {
        'plan.json.gz',
        LIST,
        'progressive_learning_list.csv',
        'sentences.bin',
        'plan_counts.bin',
        'run_signature.txt',
        'reading_list_static.html',
    } <= out.keys(), sorted(out)
    out['@store'] = hashlib.sha256((root / 'state.json').read_bytes()).hexdigest()
    return out


def projected(root):
    # A redraw retains a previous plan. Compare its visible rows in order with
    # the forced pass, while comparing every result byte between the two builds.
    with (root / 'results' / LIST).open(encoding='utf-8-sig', newline='') as src:
        return [
            [
                r['Word'],
                r['Reading'],
                r['Score'],
                r['Occurrences'],
                *[v for k, v in r.items() if k.startswith(('Context ', 'Src '))],
            ]
            for r in csv.DictReader(src)
        ]


def fixture(work, lang, base):
    root = work / 'current'
    for name in ['appdata', 'localappdata', 'index', 'results', 'data/' + lang, 'User Files/' + lang]:
        (root / name).mkdir(exist_ok=True, parents=True)
    shutil.copytree(base / 'templates', root / 'templates')
    return root


def index_cases(home, lang, base, repo, repeat, source):
    from contextlib import closing
    import sqlite3

    for i, case in enumerate(('setup', 'arrivals')):
        work = home / (lang + '-' + case)
        root = fixture(work, lang, base)
        (work / 'source.txt').write_text(str(source), 'utf8')
        child(root, base, lang, case, work / 'scan.log')
        root.rename(work / 'input')
        sides = [('base', base), ('head', repo)]
        answers = []
        for label, tree in reversed(sides) if (i + repeat) % 2 else sides:
            shutil.copytree(work / 'input', root)
            _, metrics = child(root, tree, lang, 'index', work / (label + '.log'))
            db = root / 'index' / f'token_store_{lang}.db'
            outputs = {}
            with closing(sqlite3.connect(db.as_uri() + '?mode=ro', uri=True)) as con:
                count = con.execute('SELECT count(*) FROM files WHERE counted=?', (int(case == 'setup'),)).fetchone()[
                    0
                ]
                assert count > 0
                for (table,) in con.execute("SELECT name FROM sqlite_master WHERE type='table'"):
                    digest = hashlib.sha256()
                    for row in con.execute(f'SELECT * FROM "{table}" ORDER BY 1, 2'):
                        digest.update(repr(row).encode('utf8'))
                    outputs[table] = digest.hexdigest()
            answers.append(outputs)
            record = dict(lang=lang, case=case, side=label, mode='index', files=count, digests=outputs, **metrics)
            with (home / 'measurements.jsonl').open('a', encoding='utf8') as f:
                print(json.dumps(record), file=f)
            print(lang, case, label, count, metrics, flush=True)
            root.rename(work / label)
        assert answers[0] == answers[1], (lang, case, work)


def check_known(root, lang, case, label):
    """Check what Generate actually learned, including terms no displayed row can account for."""
    from contextlib import closing
    import sqlite3

    listed, off_list, sentence, unrelated = KNOWN_SAMPLES[lang]
    results = root / 'results'
    before = root.parent / 'known-floor' / label / 'results'
    if case == 'known-floor':
        # Prove the card's two words occur together in a real example before the cutoff.
        previous = projected(root.parent / 'weighted-move' / label)
        assert {r[0] for r in previous if sentence in r[4:]} >= {listed, off_list}
        assert not any(unrelated in p.read_text('utf8') for p in (root / 'data' / lang).rglob('*') if p.is_file())

    db = root / 'index' / f'token_store_{lang}.db'
    with closing(sqlite3.connect(db.as_uri() + '?mode=ro', uri=True)) as con:
        known = set(json.loads(con.execute("SELECT value FROM meta WHERE key='known_lemmas'").fetchone()[0]))
    tracked = {listed, off_list, unrelated}
    expected = {'known-card': tracked, 'known-off-list': {off_list}}.get(case, set())
    assert known & tracked == expected, (case, label, known & tracked, expected)

    # Check the actual Journey words, excluding their example sentences and glossary.
    html = (results / 'reading_list_static.html').read_bytes()
    chunks = re.findall(rb'id="j-c\d+">([^<]+)</script>', html)
    assert chunks
    journey = {r[0] for chunk in chunks for r in json.loads(gzip.decompress(base64.b64decode(chunk)))['w']}
    shown = [journey]
    for name in (LIST, 'progressive_learning_list.csv'):
        with (results / name).open(encoding='utf-8-sig', newline='') as f:
            shown.append({r['Word'] for r in csv.DictReader(f)})
    assert all(words & tracked == {listed} - expected for words in shown), (case, label, [s & tracked for s in shown])
    if case == 'known-off-list':
        # An unlisted word can still improve coverage, even when the visible target stays.
        def counted(folder):
            return sum(r['Known Count'] for r in json.loads((folder / 'file_statistics.json').read_text('utf8')))

        assert counted(results) > counted(before), (case, label)
    if case == 'known-restored':
        for name in (LIST, 'progressive_learning_list.csv', 'file_statistics.json'):
            assert (results / name).read_bytes() == (before / name).read_bytes(), (case, label, name)


def run(home, lang, quick, base, repo, repeat, join, extended_known=False, legacy_from_plan=False, keeper=False):
    work = home / lang
    root = fixture(work, lang, base)
    child(root, base, lang, 'init', work / 'init.log')
    drawn = {}
    for i, case in enumerate(PAIRS + (KNOWN_CASES if extended_known else [])):
        if quick and case in ('same', 'forced', 'weighted-forced', 'coverage', 'i1'):
            continue
        dest = work / case
        dest.mkdir()
        if case != 'full':
            child(root, base, lang, case, dest / 'edit.log')
        snap = dest / 'input'
        root.rename(snap)
        force = case in ('full', 'forced', 'weighted-forced')
        # The Journey keeper only requests a redraw for a plain order change.
        redraw = case in ('move', 'weighted-move') or (legacy_from_plan and not force and case != 'same')
        args = ['--from-plan'] if redraw else []
        if case in KNOWN_CASES:
            args += ['--min-freq=4']
        if case == 'coverage':
            args += ['--target-coverage=80', '--coverage-order=content']
        if case == 'i1':
            args += ['--only-i-plus-one', '--min-freq=2', '--max-contexts=2']
        rows = {}
        sides = [('base', base), ('head', repo)]
        for label, tree in reversed(sides) if (i + repeat) % 2 else sides:
            shutil.copytree(snap, root)
            shutil.copytree(tree / 'templates', root / 'templates', dirs_exist_ok=True)
            text, metrics = child(root, tree, lang, args, dest / (label + '.log'), force)
            child(root, base, lang, 'state', dest / (label + '-state.log'))
            (result,) = [
                json.loads(x)
                for x in text.splitlines()
                if x.startswith('{') and '"result"' in x and json.loads(x).get('type') == 'result'
            ]
            assert result['ok']
            mode = 'redraw' if 'Redrew the journey' in text else ('full' if result['ran'] else 'reuse')
            expected = 'redraw' if case in ('move', 'weighted-move') else ('reuse' if case == 'same' else 'full')
            assert mode == expected, (lang, case, label, mode, expected, text[-1500:])
            if case in KNOWN_CASES:
                check_known(root, lang, case, label)
            if i >= PAIRS.index('weights'):
                with gzip.open(root / 'results/plan.json.gz', 'rt', encoding='utf8') as fp:
                    assert json.loads(fp.readline())['weights'] == {'now': 19, 'soon': 7, 'goal': 3}
            outputs = hashes(root)
            rows[label] = outputs
            record = dict(lang=lang, case=case, side=label, mode=mode, digests=outputs, **metrics)
            (dest / (label + '.json')).write_text(json.dumps(record, indent=2), 'utf8')
            print(lang, case, label, mode, metrics, flush=True)
            with (home / 'measurements.jsonl').open('a', encoding='utf8') as f:
                print(json.dumps(record), file=f)
            if case in ('move', 'weighted-move'):
                drawn[label] = projected(root)
                assert drawn[label]
            elif case in ('forced', 'weighted-forced'):
                assert drawn[label] == projected(root), (lang, case, label, 'redraw differs from fresh Generate')
            root.rename(dest / label)
        diff = sorted(
            k for k in rows['base'].keys() | rows['head'].keys() if rows['base'].get(k) != rows['head'].get(k)
        )
        assert not diff, (lang, case, 'output drift', diff, dest)
        print('PARITY', lang, case, flush=True)
        if keeper and case in ('move', 'mixed', 'front', 'known', 'weights', 'weighted-move'):
            for label, tree in sides:
                # The keeper may catch the store up. Give it a separate copy of the same pre-edit results.
                shutil.copytree(snap, root)
                text, _ = child(root, tree, lang, 'keeper', dest / (label + '-keeper.log'))
                sample = json.loads(text.splitlines()[-1])
                assert sample['mode'] == expected, (lang, case, label, sample, expected)
                record = dict(lang=lang, case='keeper-' + case, side=label, **sample)
                with (home / 'measurements.jsonl').open('a', encoding='utf8') as f:
                    print(json.dumps(record), file=f)
                root.rename(dest / (label + '-keeper'))
        if case == 'full' and join:
            answers = []
            for label, tree in sides:
                shutil.copytree(dest / 'base', root)
                cmd = [
                    sys.executable,
                    str(Path(__file__).with_name('bench_join.py')),
                    lang,
                    str(dest / (label + '-busy.log')),
                ]
                result = subprocess.run(cmd, cwd=tree, env=env_for(tree, root), capture_output=True, check=True)
                sample = json.loads(result.stdout.splitlines()[-1])
                answers.append(sample.pop('verdict'))
                record = dict(lang=lang, case='join', side=label, mode='qt', **sample)
                with (home / 'measurements.jsonl').open('a', encoding='utf8') as f:
                    print(json.dumps(record), file=f)
                print('JOIN', record, flush=True)
                root.rename(dest / (label + '-busy'))
            assert answers[0] == answers[1]
        shutil.copytree(dest / 'base', root)


if __name__ == '__main__':
    if sys.argv[1:2] == ['--worker']:
        worker(Path(sys.argv[2]), sys.argv[3], sys.argv[4])
    else:
        if not __debug__:
            raise SystemExit('Checks require a Python without -O')
        parser = argparse.ArgumentParser()
        parser.add_argument('--reference', type=Path, required=True)
        parser.add_argument('--candidate', type=Path, default=Path(__file__).resolve().parents[1])
        parser.add_argument('--output', type=Path, required=True)
        parser.add_argument('--repeat', type=int, default=1)
        parser.add_argument('languages', nargs='+', choices=('ja', 'zh'))
        parser.add_argument(
            '--join', action='store_true', help='Also time a split-book join on the Qt thread during Generate'
        )
        parser.add_argument('--quick', action='store_true')
        parser.add_argument('--keeper', action='store_true', help='Time the Journey keeper before Generate')
        parser.add_argument('--extended-known', action='store_true', help='Also check off-list gains and removals')
        parser.add_argument('--legacy-from-plan', action='store_true', help='Replay the original redraw requests')
        parser.add_argument('--index-source', type=Path)
        parser.add_argument('--reference-revision', help='Commit ID for an exported reference without Git metadata')
        args = parser.parse_args()
        import platform
        from statistics import median

        base, repo = args.reference.resolve(), args.candidate.resolve()
        assert args.repeat >= 1 and base.is_dir() and repo.is_dir()
        args.output = args.output.resolve()
        if args.index_source:
            args.index_source = args.index_source.resolve()
            assert len(args.languages) == 1 and args.index_source.is_dir()
            assert not args.output.is_relative_to(args.index_source)
        args.output.mkdir(parents=True, exist_ok=True)
        # Portable archives have no bytecode. With -B, imported sources in those trees were being
        # compiled again for every single edit, while developer checkouts used their existing caches.
        for tree in (base, repo):
            subprocess.run([sys.executable, '-m', 'compileall', '-q', '-f', 'app'], cwd=tree, check=True)
        rows, runs = {}, []
        for repeat in range(args.repeat):
            home = Path(tempfile.mkdtemp(prefix='edits-', dir=args.output))
            runs.append(home)
            print(home, flush=True)
            for language in dict.fromkeys(args.languages):
                if args.index_source:
                    index_cases(home, language, base, repo, repeat, args.index_source)
                run(home, language, args.quick, base, repo, repeat, args.join, args.extended_known,
                    args.legacy_from_plan, args.keeper)
            for line in (home / 'measurements.jsonl').read_text('utf8').splitlines():
                row = json.loads(line)
                rows.setdefault((row['lang'], row['case'], row['side']), []).append(row)
            (home / 'PASS').write_text('All cases matched.', 'utf8')

        def revision(tree):
            p = subprocess.run(['git', '-C', str(tree), 'rev-parse', 'HEAD'], capture_output=True, text=True)
            return p.stdout.strip() if not p.returncode else 'snapshot'

        summary = dict(
            platform=platform.platform(),
            cpu=platform.processor(),
            logical=os.cpu_count(),
            python=sys.version,
            repeats=args.repeat,
            quick=args.quick,
            extended_known=args.extended_known,
            keeper=args.keeper,
            app_precompiled=True,
            legacy_from_plan=args.legacy_from_plan,
            reference=args.reference_revision or revision(base),
            candidate=revision(repo),
            cases=[],
        )
        for (lang, case, side), values in rows.items():
            metrics = {
                key: median(x[key] for x in values) for key in values[0] if isinstance(values[0][key], (float, int))
            }
            summary['cases'].append(dict(lang=lang, case=case, side=side, mode=values[0]['mode'], **metrics))
        for item in summary['cases']:
            if item['side'] != 'head':
                continue
            ref = next(
                r
                for r in summary['cases']
                if r['side'] == 'base' and r['lang'] == item['lang'] and r['case'] == item['case']
            )
            item['change_pct'] = {
                k: round(100 * (item[k] / ref[k] - 1), 1)
                for k in ('wall_s', 'cpu_s', 'avg_cores', 'peak_job_mib', 'median_ms', 'p95_ms', 'mean_thread_cpu_ms',
                          'mean_cpu_ms')
                if ref.get(k)
            }
        summary['runs'] = [str(p) for p in runs]
        path = args.output / (home.name + '-summary.json')
        path.write_text(json.dumps(summary, indent=2), 'utf8')
        print('PASS', path, flush=True)
