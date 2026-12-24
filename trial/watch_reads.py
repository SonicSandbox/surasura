"""pytest -p watch_reads: a store statement that meets "malformed" says which page this connection read wrongly, at once
(wrong_page.py), to WATCH_LOG. TRIAL_REPEAT: the failing test that many times."""
import os, sys, threading, traceback
import pytest
LOG = os.environ["WATCH_LOG"]; _in = threading.local()
def say(line):
    with open(LOG, "a", encoding="utf-8") as f: f.write(line + "\n")
def install():
    from app import library_store
    import wrong_page
    real = library_store._GuardedCursor._run
    def _run(self, run, sql, *args):
        try: return real(self, run, sql, *args)
        except Exception as e:
            if "malformed" in str(e) and not getattr(_in, "on", False):
                _in.on = True
                try:
                    path = self.connection.execute("PRAGMA database_list").fetchone()[2]
                    names = sys._current_frames(); by = {t.ident: t.name for t in threading.enumerate()}
                    stacks = "\n".join(f"-- {by.get(i, i)}\n" + "".join(traceback.format_stack(f)[-6:]) for i, f in names.items())
                    say(f"MALFORMED {os.environ.get('PYTEST_CURRENT_TEST')} {getattr(e, 'sqlite_errorname', None)}\nsql {sql}\n{wrong_page.say(self.connection, path)}\n{stacks}")
                except Exception as x: say(f"the capture failed: {x!r}")
                finally: _in.on = False
            raise
    library_store._GuardedCursor._run = _run
def pytest_sessionstart(session): install()
def pytest_generate_tests(metafunc):
    n = int(os.environ.get("TRIAL_REPEAT") or 1)
    if n > 1 and metafunc.function.__name__ == "test_switching_on_sets_the_watermark_so_an_item_placed_before_is_never_queued":
        metafunc.fixturenames.append("trial_n"); metafunc.parametrize("trial_n", range(n))
