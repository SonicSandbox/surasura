"""Which network this computer is on (app/piyo_phone/network.py). What a wrong answer would cost: a cafe's Wi-Fi taken
for home because both hand out 192.168.1.x, and the learner's listener opened to a room of strangers. Windows' tables are
stood in for: nothing here opens a port."""
import ipaddress
import socket
import struct
import sys

import pytest

from app.piyo_phone import network

HOME, CAFE = b"\x9c\x05\xd6\x11\x22\x33", b"\x44\xd9\xe7\xaa\xbb\xcc"
WIFI = ("192.168.1.23", "255.255.255.0", 12)


@pytest.fixture
def tables(monkeypatch):
    """This computer's tables: the ways out, its addresses, and each router's hardware address."""
    kept = {"routes": [(35, "192.168.1.1", 12)], "addresses": [("127.0.0.1", "255.0.0.0", 1), WIFI],
            "routers": {"192.168.1.1": HOME}}
    monkeypatch.setattr(network.sys, "platform", "win32")
    monkeypatch.setattr(network, "_routes", lambda: kept["routes"])
    monkeypatch.setattr(network, "_addresses", lambda: kept["addresses"])
    monkeypatch.setattr(network, "_hardware", kept["routers"].get)
    return kept


def test_home_is_known_again_and_names_no_router(tables):
    (home,) = network.networks()
    assert (home.address, str(home.subnet)) == ("192.168.1.23", "192.168.1.0/24")
    assert network.networks() == [home] and HOME.hex() not in home.id and "192.168" not in home.id


def test_a_cafe_with_the_same_addresses_is_another_network(tables):
    (home,) = network.networks()
    tables["routers"]["192.168.1.1"] = CAFE
    (cafe,) = network.networks()
    assert cafe.address == home.address and cafe.subnet == home.subnet and cafe.id != home.id and cafe != home


def test_a_routers_guest_network_is_another_network(tables):
    (home,) = network.networks()
    tables.update(routes=[(35, "192.168.5.1", 12)], addresses=[("192.168.5.23", "255.255.255.0", 12)])
    tables["routers"]["192.168.5.1"] = HOME
    assert network.networks()[0].id != home.id


def test_the_way_out_first_and_one_address_alone_when_asked(tables):
    tables["routes"].insert(0, (50, "10.0.0.1", 7))
    tables["addresses"].append(("10.0.0.5", "255.255.255.0", 7))
    tables["routers"]["10.0.0.1"] = CAFE
    assert [n.address for n in network.networks()] == ["192.168.1.23", "10.0.0.5"]
    assert [n.address for n in network.networks("10.0.0.5")] == ["10.0.0.5"] and network.networks("10.0.0.6") == []


@pytest.mark.parametrize("change", [
    {"routes": []},                                                                     # no way out: no network
    {"routers": {}},                                                                    # a VPN's tunnel, a router gone
    {"addresses": [("203.0.113.9", "255.255.255.0", 12)], "routes": [(1, "203.0.113.1", 12)],
     "routers": {"203.0.113.1": HOME}},                                                 # straight on the internet
    {"addresses": [("100.64.0.9", "255.192.0.0", 12)], "routes": [(1, "100.64.0.1", 12)],
     "routers": {"100.64.0.1": HOME}},                                                  # a carrier's shared addresses
    {"addresses": [("192.168.1.23", "255.255.255.0", 9)]},                              # that address is on another card
])
def test_what_is_no_home_network_is_none(tables, monkeypatch, change):
    tables.update(change)
    monkeypatch.setattr(network, "_hardware", tables["routers"].get)
    assert network.networks() == []


def test_tables_that_cannot_be_read_are_no_network(tables, monkeypatch):
    monkeypatch.setattr(network, "_routes", lambda: (_ for _ in ()).throw(OSError(5, "refused")))
    assert network.networks() == []


def test_nowhere_but_on_windows_is_there_one(tables, monkeypatch):
    monkeypatch.setattr(network.sys, "platform", "linux")
    assert network.networks() == []


@pytest.mark.parametrize("address,inside", [("192.168.1.7", True), ("192.168.2.7", False), ("10.1.2.3", False),
                                            ("172.16.0.1", False), ("127.0.0.1", False), ("8.8.8.8", False),
                                            ("::1", False), ("", False), (None, False)])
def test_only_the_networks_own_addresses_are_in_it(address, inside):
    home = network.Network("home", "192.168.1.23", ipaddress.ip_network("192.168.1.0/24"))
    assert home.holds(address) is inside


def test_windows_rows_are_read_as_they_lie(monkeypatch):
    """One default route and one route to the subnet; one address in use and one whose cable is out."""
    def number(ip):
        return struct.unpack("<L", socket.inet_aton(ip))[0]
    rows = {"GetIpForwardTable": [(0, 0, 0, number("192.168.1.1"), 12, 4, 3, 0, 0, 35, 0, 0, 0, 0),
                                  (number("192.168.1.0"), number("255.255.255.0"), 0, number("192.168.1.23"), 12,
                                   3, 3, 0, 0, 291, 0, 0, 0, 0)],
            "GetIpAddrTable": [(number("192.168.1.23"), 12, number("255.255.255.0"), 1, 0, 0, 0x0001),
                               (number("192.168.9.9"), 7, number("255.255.255.0"), 1, 0, 0, 0x0009)]}
    monkeypatch.setattr(network, "_table", lambda name, _row: rows[name])
    assert network._routes() == [(35, "192.168.1.1", 12)]
    assert network._addresses() == [WIFI]


@pytest.mark.skipif(sys.platform != "win32", reason="Windows' own tables")
def test_this_computers_own_tables_can_be_read():
    """The real calls (they only read): their rows are addresses, and loopback is among them."""
    assert "127.0.0.1" in [address for address, _mask, _index in network._addresses()]
    assert all(ipaddress.ip_address(router) for _metric, router, _index in network._routes())
    assert network._hardware("127.0.0.1") is None or isinstance(network._hardware("127.0.0.1"), bytes)
