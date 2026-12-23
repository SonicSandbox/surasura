"""The phone tests' network: 127.0.0.1, and a guard that no test ever opens a port anywhere else."""
import ipaddress

import pytest

from app.piyo_phone import network, server

HOME = network.Network("home", "127.0.0.1", ipaddress.ip_network("127.0.0.0/8"))
CAFE = HOME._replace(id="cafe")             # the same address, another router


@pytest.fixture(autouse=True)
def on_loopback(monkeypatch):
    """This computer is on HOME; `on_loopback[:] = [...]` moves it."""
    now = [HOME]
    monkeypatch.setattr(network, "networks", lambda address=None: [n for n in now if address in (None, n.address)])
    real = server._Listener.server_bind

    def bind(listener):
        assert listener.server_address[0] == "127.0.0.1", f"a test would listen on {listener.server_address}"
        real(listener)
    monkeypatch.setattr(server._Listener, "server_bind", bind)
    return now
