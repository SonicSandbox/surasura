"""Each collected test REPEAT times, the tests of a round one after the other."""
import os
N = int(os.environ.get("REPEAT", "50"))


def pytest_generate_tests(metafunc):
    metafunc.fixturenames.append("repeat_no")
    metafunc.parametrize("repeat_no", range(N))


def pytest_collection_modifyitems(items):
    items.sort(key=lambda item: item.callspec.params["repeat_no"])
