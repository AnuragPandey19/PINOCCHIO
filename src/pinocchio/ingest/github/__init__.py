"""The GitHub gateway — the only part of PINOCCHIO that talks to GitHub.

Owner: Anurag.

Everything else in the system receives a ready-made `Instance` + `ContextBundle`
(plus, optionally, the whole project on disk) from here and never calls GitHub
itself. So when GitHub changes, exactly one package changes.

    client.py     sends requests, turns failures into named errors
    auth.py       the token: where it comes from, where it is saved
    links.py      understands PR / commit / repository links and "Fixes #45"
    diffparse.py  reads patches; checks a patch fits; builds the after-patch files
    selection.py  rules for which test and CI files to fetch
    fetch.py      one change (PR, commit, patch file) -> Instance + ContextBundle
    snapshot.py   the whole project at one commit, one download, kept on disk
    scan.py       a whole repository -> what in it can be verified
    store.py      save a fetch to JSON / load it back (offline replay)
"""

from pinocchio.ingest.github.client import GitHubClient
from pinocchio.ingest.github.diffparse import patched_files
from pinocchio.ingest.github.fetch import Gateway, GatewayResult, Limits
from pinocchio.ingest.github.scan import ScanResult, scan_repository
from pinocchio.ingest.github.store import load_result, save_result

__all__ = [
    "Gateway",
    "GatewayResult",
    "GitHubClient",
    "Limits",
    "ScanResult",
    "load_result",
    "patched_files",
    "save_result",
    "scan_repository",
]
