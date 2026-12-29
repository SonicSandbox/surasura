"""tests/quiet_windows.py's steadied Tk start: a start that failed to read Tk's own files is tried again; any other
failure is not. And its streams are its own: what Tcl has to say never lands in a file that took stderr's old number."""
import os
import subprocess
import sys
import tkinter

import pytest

from tests import quiet_windows


def _fake_start(monkeypatch, errors):
    """tkinter.Tk.__init__ replaced by one raising `errors` in turn, then succeeding; the steadied start wraps it."""
    calls = []

    def start(self, *args, **kwargs):
        calls.append(1)
        if len(calls) <= len(errors):
            raise tkinter.TclError(errors[len(calls) - 1])
    monkeypatch.setattr(tkinter.Tk, "__init__", start)          # put back after the test, whatever happens
    monkeypatch.setattr(quiet_windows.time, "sleep", lambda s: None)
    quiet_windows.steady_tk_start()
    return calls


def test_a_start_that_could_not_read_tks_own_file_is_tried_again(monkeypatch):
    calls = _fake_start(monkeypatch, ['couldn\'t read file "C:/Python311/tcl/tk8.6/ttk/notebook.tcl": no such file or '
                                      'directory'])
    tkinter.Tk.__init__(object.__new__(tkinter.Tk))
    assert len(calls) == 2


def test_three_failed_reads_give_up_with_the_last_error(monkeypatch):
    calls = _fake_start(monkeypatch, ["Can't find a usable tk.tcl in the following directories"] * 3)
    with pytest.raises(tkinter.TclError, match="usable tk.tcl"):
        tkinter.Tk.__init__(object.__new__(tkinter.Tk))
    assert len(calls) == 3


def test_any_other_tk_error_is_raised_at_once(monkeypatch):
    calls = _fake_start(monkeypatch, ["no display name and no $DISPLAY environment variable"])
    with pytest.raises(tkinter.TclError, match="no display"):
        tkinter.Tk.__init__(object.__new__(tkinter.Tk))
    assert len(calls) == 1


# What happened on GitHub, played in order: pytest's swap of stderr (os.dup2) closes the old handle and makes a new one; a
# library opened then gets the old number. Then a gone window's timer fires.
SWAPPED = """
import ctypes, msvcrt, os, sys, time, tkinter
from ctypes import wintypes
from tests import quiet_windows
quiet_windows.quiet_windows()
library, said = sys.argv[1], sys.argv[2]
k32 = ctypes.WinDLL("kernel32", use_last_error=True)
k32.CreateFileW.restype = wintypes.HANDLE
k32.CreateFileW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, ctypes.c_void_p, wintypes.DWORD,
                            wintypes.DWORD, wintypes.HANDLE]
first, second = open(said + ".1", "w+b"), open(said + ".2", "w+b")
os.dup2(first.fileno(), 2)
number = msvcrt.get_osfhandle(2)
window = tkinter.Tk()
window.withdraw()
window.tk.eval("after 50 1220591132736check_queue")
window.destroy()
os.close(2)
for _ in range(2000):               # as SQLite opens it, until the number comes round (not always at the next open)
    opened = k32.CreateFileW(library, 0xC0000000, 7, None, 3, 0, None)
    if opened == number:
        break
os.dup2(second.fileno(), 2)
time.sleep(0.2)
other = tkinter.Tk()
other.withdraw()
other.update()
print("the library has stderr's old number:", opened == number)
"""


@pytest.mark.skipif(sys.platform != "win32", reason="Windows' handles")
def test_a_gone_windows_complaint_never_lands_in_a_library_that_took_stderrs_number(tmp_path):
    library, said = tmp_path / "library_ja.db-wal", str(tmp_path / "said")
    held = "第1話 文化祭の準備".encode("utf-8") * 200
    library.write_bytes(held)
    for _ in range(8):          # another handle of the process can take the freed number first: a new process, then
        done = subprocess.run([sys.executable, "-c", SWAPPED, str(library), said], capture_output=True, text=True,
                              timeout=60, cwd=os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        assert done.returncode == 0, done.stderr
        if "old number: True" in done.stdout:
            break
        assert library.read_bytes() == held, "Tcl wrote into the library"
    assert "old number: True" in done.stdout, (done.stdout, done.stderr)      # else nothing was put to the test
    assert library.read_bytes() == held, "Tcl wrote into the library"
    with open(said + ".1", "rb") as f:
        assert b"invalid command name" in f.read(), "its words still come out, where stderr went as the window started"
