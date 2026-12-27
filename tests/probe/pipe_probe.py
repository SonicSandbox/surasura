"""probe.py <copy> <mode> <n> [client bytes] : the never-ending client, over and over, in one process.
modes: plain (count what Qt says and on which thread) · hold (the GIL held right after the first's abort, then the
client dropped: the order forced) · onecore (as the test, the process on one core beside burners on that core)
handler: env HANDLER=py (the harness's kind) | none (as the app)."""
import ctypes, faulthandler, os, sys, threading, time, uuid, tempfile, collections
copy, mode, n = sys.argv[1], sys.argv[2], int(sys.argv[3])
size = int(sys.argv[4]) if len(sys.argv) > 4 else 64 * 1024 + 10
sys.path.insert(0, copy)
os.environ["QT_QPA_PLATFORM"] = "offscreen"
os.environ["SURASURA_TEST_ROOT"] = tempfile.mkdtemp(dir=os.environ["TEMP"])
from PyQt6.QtCore import qInstallMessageHandler
from PyQt6.QtNetwork import QLocalSocket
from PyQt6.QtWidgets import QApplication
said = collections.Counter()
main = threading.get_ident()
def handler(kind, ctx, msg):
    said[("main" if threading.get_ident() == main else "pool", msg)] += 1
if os.environ.get("HANDLER", "py") == "py":
    qInstallMessageHandler(handler)
app = QApplication(["probe"])
from app.qt import single
hold = ctypes.PyDLL("kernel32").Sleep          # PyDLL: keeps the GIL
if mode == "onecore":
    import subprocess
    k = ctypes.windll.kernel32
    k.SetProcessAffinityMask.argtypes = [ctypes.c_void_p, ctypes.c_size_t]
    k.GetCurrentProcess.restype = ctypes.c_void_p
    k.SetProcessAffinityMask(k.GetCurrentProcess(), 1 << 2)
    burn = [subprocess.Popen([sys.executable, "-c", "import ctypes,time\nk=ctypes.windll.kernel32\nk.GetCurrentProcess.restype=ctypes.c_void_p\nk.SetProcessAffinityMask.argtypes=[ctypes.c_void_p,ctypes.c_size_t]\nk.SetProcessAffinityMask(k.GetCurrentProcess(),4)\ne=time.time()+%d\nwhile time.time()<e: pass" % 95]) for _ in range(2)]
chunks = collections.Counter()
real = single.SingleInstance._ready
def one(i):
    first = single.SingleInstance(name=f"surasura-probe-{uuid.uuid4().hex[:12]}")
    seen = []
    try:
        assert first.claim([])
        sock = QLocalSocket()
        sock.connectToServer(first.name)
        assert sock.waitForConnected(2000)
        sock.write(b"x" * size)
        sock.flush()
        end = time.monotonic() + 5
        if mode == "hold":
            while not first._clients: app.processEvents()
            s, buf = first._clients[0]
            s.abort()
            hold(100)
            del sock                            # the client goes: ~QLocalSocket, the GIL held
            chunks["dropped"] += 1
        else:
            while time.monotonic() < end:
                app.processEvents()
                if first._clients: seen.append(len(first._clients[0][1]))
                if sock.state() == QLocalSocket.LocalSocketState.UnconnectedState or (seen and not first._clients):
                    break
                time.sleep(0.005)
            chunks[(tuple(seen[:4]), sock.state().name, sock.bytesToWrite())] += 1
    finally:
        first.release()
t0 = time.monotonic()
try:
    for i in range(n):
        faulthandler.dump_traceback_later(12, exit=True)
        one(i)
        if time.monotonic() - t0 > 40: break
    print("ended", i + 1, f"{time.monotonic()-t0:.1f}s")
finally:
    faulthandler.cancel_dump_traceback_later()
    for k_, v in chunks.items(): print("  ", v, k_)
    for k_, v in said.items(): print("   said", v, k_)
