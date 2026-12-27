"""Each collected test REPEAT times, the tests of a round one after the other."""
import os
N = int(os.environ.get("REPEAT", "50"))


def pytest_generate_tests(metafunc):
    metafunc.fixturenames.append("repeat_no")
    metafunc.parametrize("repeat_no", range(N))


def pytest_collection_modifyitems(items):
    items.sort(key=lambda item: item.callspec.params["repeat_no"])


_ERR = os.dup(2)                    # before pytest's capture


def pytest_sessionstart(session):
    if os.environ.get("NO_HANDLER"):            # as the app: no Python handler, Qt prints for itself
        from PyQt6.QtCore import qInstallMessageHandler
        qInstallMessageHandler(None)
        return
    from tests import harness_guards
    harness_guards._QT_PREVIOUS[0] = lambda kind, context, message: os.write(_ERR, f"QT-SAID {message}\n".encode())
