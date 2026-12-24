"""pytest -p canaries: does anything in this process close a handle that isn't its own, or write memory that isn't its own?
Handles to one file and heap blocks of a database page's sizes, held through the run, a part of them given back and
taken again before each test (so they sit in what was freed last), looked at after each test. CANARY_LOG: the findings."""
import ctypes, os, random, sys, tempfile
from ctypes import wintypes
import pytest
k = ctypes.WinDLL("kernel32", use_last_error=True)
H = wintypes.HANDLE
class INFO(ctypes.Structure):
    _fields_ = [("a", wintypes.DWORD), ("t", ctypes.c_uint32 * 6), ("vol", wintypes.DWORD), ("sh", wintypes.DWORD),
                ("sl", wintypes.DWORD), ("n", wintypes.DWORD), ("ih", wintypes.DWORD), ("il", wintypes.DWORD)]
k.CreateFileW.restype = H; k.CreateFileW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, ctypes.c_void_p, wintypes.DWORD, wintypes.DWORD, H]
k.GetFileInformationByHandle.argtypes = [H, ctypes.POINTER(INFO)]; k.CloseHandle.argtypes = [H]
k.GetProcessHeap.restype = ctypes.c_void_p
k.HeapAlloc.restype = ctypes.c_void_p; k.HeapAlloc.argtypes = [ctypes.c_void_p, wintypes.DWORD, ctypes.c_size_t]
k.HeapFree.argtypes = [ctypes.c_void_p, wintypes.DWORD, ctypes.c_void_p]
k.HeapValidate.argtypes = [ctypes.c_void_p, wintypes.DWORD, ctypes.c_void_p]
HEAP, LOG, rnd = k.GetProcessHeap(), os.environ["CANARY_LOG"], random.Random(3)
PATH = LOG + ".canary"
open(PATH, "wb").write(b"canary" * 100)
SIZES = (512, 1024, 2048, 4096, 4232, 4360, 4368, 4400, 8192)
handles, blocks, seen = [], [], {"tests": 0, "found": 0}
def say(line):
    with open(LOG, "a", encoding="utf-8") as f: f.write(line + "\n")
def ident(h):
    i = INFO(); return (i.vol, i.ih, i.il) if k.GetFileInformationByHandle(h, ctypes.byref(i)) else None
def take_handle(): return k.CreateFileW(PATH, 0x80000000, 7, None, 3, 0, None)
def take_block():
    n = rnd.choice(SIZES); fill = bytes((rnd.randrange(1, 255),)) * n; p = k.HeapAlloc(HEAP, 0, n)
    ctypes.memmove(p, fill, n); return p, n, fill
handles = [take_handle() for _ in range(96)]; MINE = ident(handles[0])
blocks = [take_block() for _ in range(3000)]
def check(name):
    for i, h in enumerate(handles):
        got = ident(h)
        if got != MINE:
            seen["found"] += 1; say(f"HANDLE {name}: {h:#x} is now {got}"); handles[i] = take_handle()   # never closed: not ours any more
    for i, (p, n, fill) in enumerate(blocks):
        now = ctypes.string_at(p, n)
        if now != fill:
            at = [j for j in range(n) if now[j] != fill[j]]
            seen["found"] += 1; say(f"MEMORY {name}: {len(at)} bytes of a {n} block from {at[0]}: {now[at[0]:at[0]+48].hex()}"); blocks[i] = take_block()
    if not k.HeapValidate(HEAP, 0, None): seen["found"] += 1; say(f"HEAP {name}: not whole")
def refresh():
    for i in rnd.sample(range(len(handles)), 32): k.CloseHandle(handles[i]); handles[i] = None
    for i, h in enumerate(handles):
        if h is None: handles[i] = take_handle()
    for i in rnd.sample(range(len(blocks)), 400): k.HeapFree(HEAP, 0, blocks[i][0]); blocks[i] = take_block()
@pytest.hookimpl(hookwrapper=True)
def pytest_runtest_protocol(item, nextitem):
    refresh(); yield; seen["tests"] += 1; check(item.nodeid)
def pytest_unconfigure(config): say(f"END {seen}")
