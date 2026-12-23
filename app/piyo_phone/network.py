"""Which networks this computer is on now, as Windows' own tables say (PHONE-1): the phone's listener opens only on the
network its phone was linked on, and an address can't tell one from another (a cafe's 192.168.1.23 looks like home's).

**A network is its router:** the default route's gateway, known by its hardware address, with the subnet it serves.
`id` is a fingerprint of the two (never the address itself, so the phones' file names no router). A route with no
router to ask (a VPN's tunnel), or an address no phone's app would call (`PRIVATE`), is no network here. Anywhere but
on Windows there is none, so nothing listens.

Reads only: the route and address tables, and one ARP question to the router, which may wait a few seconds for a
router that is gone: a worker's work, never the window's thread, never under a lock the quit takes.

`tests/test_piyo_phone_network.py`.
"""
import ctypes
import hashlib
import ipaddress
import logging
import socket
import struct
import sys
from typing import NamedTuple

PRIVATE = tuple(map(ipaddress.ip_network, ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16")))   # as the app's own
_GONE = 0x0008 | 0x0040             # an address row's wType: its cable or Wi-Fi is off, or it is being deleted
_TOO_SMALL = 122                    # ERROR_INSUFFICIENT_BUFFER: how large the table is, asked first

log = logging.getLogger(__name__)


class Network(NamedTuple):
    id: str                         # the router's fingerprint
    address: str                    # this computer's address there
    subnet: ipaddress.IPv4Network

    def holds(self, address):
        """Whether a caller's address is one of this network's own."""
        try:
            return ipaddress.ip_address(address) in self.subnet
        except ValueError:
            return False


def networks(address=None):
    """The networks this computer is on, the one it goes out by first -> [Network]; with `address`, only the one where
    that is this computer's address. Never raises: what can't be read is no network."""
    try:
        return _networks(address)
    except Exception:
        log.exception("this computer's networks couldn't be read")
        return []


def _networks(wanted):
    if sys.platform != "win32":
        return []
    addresses, found = _addresses(), []
    for _metric, router, interface in sorted(_routes()):
        for address, mask, index in addresses:
            subnet = ipaddress.ip_network(f"{address}/{mask}", strict=False)
            if (index != interface or (wanted or address) != address or ipaddress.ip_address(router) not in subnet
                    or not any(ipaddress.ip_address(address) in private for private in PRIVATE)):
                continue
            hardware = _hardware(router)
            if hardware:
                known = hashlib.sha256(hardware + str(subnet).encode("ascii")).hexdigest()[:32]
                found.append(Network(known, address, subnet))
    return found


# --- Windows' tables (iphlpapi) --------------------------------------------------------------------------------------- #
def _table(name, row):
    """One of iphlpapi's tables -> its rows, each unpacked by `row` (a struct format)."""
    ask = getattr(ctypes.WinDLL("iphlpapi"), name)
    size = ctypes.c_ulong(0)
    code = ask(None, ctypes.byref(size), 0)
    for _ in range(3):                                  # (it may grow between the two questions)
        held = ctypes.create_string_buffer(max(size.value, 4))
        code = ask(held, ctypes.byref(size), 0)
        if code != _TOO_SMALL:
            break
    if code:
        raise OSError(code, f"{name} answered {code}")
    count, = struct.unpack_from("<L", held)
    return [struct.unpack_from(row, held, 4 + i * struct.calcsize(row)) for i in range(count)]


def _ip(number):
    return socket.inet_ntoa(struct.pack("<L", number))


def _routes():
    """The ways out (the default routes) -> [(metric, the router's address, the interface)]."""
    return [(r[9], _ip(r[3]), r[4]) for r in _table("GetIpForwardTable", "<14L") if r[0] == 0 and r[1] == 0 and r[3]]


def _addresses():
    """This computer's own addresses -> [(address, mask, the interface)]."""
    return [(_ip(r[0]), _ip(r[2]), r[1]) for r in _table("GetIpAddrTable", "<5L2H")
            if r[0] and r[2] and not r[6] & _GONE]


def _hardware(address):
    """The hardware address behind `address` on this network -> bytes, or None when nothing answers there."""
    ask = ctypes.WinDLL("iphlpapi").SendARP
    ask.argtypes = (ctypes.c_ulong, ctypes.c_ulong, ctypes.c_void_p, ctypes.POINTER(ctypes.c_ulong))
    held, size = ctypes.create_string_buffer(8), ctypes.c_ulong(8)
    number, = struct.unpack("<L", socket.inet_aton(address))
    if ask(number, 0, held, ctypes.byref(size)) or not size.value or not any(held.raw[:size.value]):
        return None
    return held.raw[:size.value]
