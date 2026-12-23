"""A private module's starts say their tier too (TIER-DOOR): the guard of `tests/test_tiers_declared.py`, over the modules
in this checkout the public repo doesn't hold. Each one's rows are its own, beside its tests:
`modules/<name>/tests/tiers_pending.py` with PENDING, TIMERS and TIER1, and FROZEN (its old calls' marks,
`tier_sites.mark`). A module with no such file has no rows: every start of its names its tier."""
import importlib
import os

from tests import tier_sites
from tests.test_tiers_declared import _said, grown, problems

LOCAL_ONLY = "a private module is only in this PC's checkout"


def test_every_start_in_a_private_module_is_declared_or_listed():
    got = []
    for top in tier_sites.private_modules():
        rows = None
        if os.path.isfile(os.path.join(tier_sites.ROOT, top, "tests", "tiers_pending.py")):
            rows = importlib.import_module(top.replace("/", ".") + ".tests.tiers_pending")
        pending, timers, tier1, frozen = (getattr(rows, n, {}) for n in ("PENDING", "TIMERS", "TIER1", "FROZEN"))
        got += problems(*tier_sites.every_site(tops=(top,)), pending, tier1, timers) + grown(pending, frozen)
    assert not got, _said(got)
