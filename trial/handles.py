"""Which files a live sqlite3.Connection's own handles really name: say(conn) -> text. The winFile of the database and of
its journal / WAL, asked of SQLite (sqlite3_file_control), its handle asked of Windows."""
import ctypes, sys
from ctypes import wintypes
k = ctypes.WinDLL("kernel32", use_last_error=True)
k.GetFinalPathNameByHandleW.argtypes = [wintypes.HANDLE, wintypes.LPWSTR, wintypes.DWORD, wintypes.DWORD]
k.GetFileType.argtypes = [wintypes.HANDLE]
k.GetHandleInformation.argtypes = [wintypes.HANDLE, ctypes.POINTER(wintypes.DWORD)]
k.GetModuleHandleW.restype = ctypes.c_void_p; k.GetModuleHandleW.argtypes = [wintypes.LPCWSTR]
def lib():
    at = k.GetModuleHandleW("sqlite3.dll"); dll = ctypes.CDLL("sqlite3.dll", handle=at)
    dll.sqlite3_file_control.argtypes = [ctypes.c_void_p, ctypes.c_char_p, ctypes.c_int, ctypes.c_void_p]; return dll
def named(h):
    if not h or h == 2**64 - 1: return "no handle"
    buf = ctypes.create_unicode_buffer(1024); f = wintypes.DWORD()
    if k.GetFinalPathNameByHandleW(h, buf, 1024, 0): return buf.value
    e = ctypes.get_last_error()
    return f"not a file (error {e}, type {k.GetFileType(h)}, a handle at all: {k.GetHandleInformation(h, ctypes.byref(f))})"
def of(conn):
    dll, db, out = lib(), ctypes.c_void_p.from_address(id(conn) + 16).value, {}
    for what, op in (("db", 7), ("wal", 28)):                       # FILE_POINTER, JOURNAL_POINTER
        p = ctypes.c_void_p()
        rc = dll.sqlite3_file_control(db, b"main", op, ctypes.byref(p))
        if rc or not p.value or not ctypes.c_void_p.from_address(p.value).value: out[what] = (None, f"none (rc {rc})"); continue
        h = ctypes.c_void_p.from_address(p.value + 16).value; out[what] = (h, named(h))    # winFile: pMethod, pVfs, h
    return out
