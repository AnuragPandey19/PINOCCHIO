"""Download and verify the tokenizer vocabulary PINOCCHIO measures in.

Owner: Anurag (`common/`).

Why this script exists: tiktoken does not ship its vocabulary in the wheel. It
downloads the file from `openaipublic.blob.core.windows.net` the first time an
encoding is used, and caches it wherever `TIKTOKEN_CACHE_DIR` points. That has two
consequences this project cares about:

1. **Token counting needs network access on first use.** Some environments block
   that host, and a machine that cannot load the vocabulary cannot count tokens —
   which means it cannot run any measurement at all.

2. **Reproducibility depends on that file.** Every cost this project reports is
   measured with it. Fetching it once, verifying its hash, and pinning it locally
   is the difference between a number that reproduces and one that merely did.

Run this once per machine, from the project root:

    python scripts/fetch_tokenizer.py

It writes into `data/cache/tiktoken/`, verifies the SHA-256 against the hash
tiktoken itself expects, and prints the export line to add to your environment.
"""

from __future__ import annotations

import hashlib
import os
import sys
import urllib.request
from pathlib import Path

# The URL and hash tiktoken uses for cl100k_base, mirrored here so that a
# verification failure is loud rather than a silent fallback to a different file.
# Source: tiktoken_ext/openai_public.py in tiktoken 0.14.0.
ENCODINGS = {
    "cl100k_base": (
        "https://openaipublic.blob.core.windows.net/encodings/cl100k_base.tiktoken",
        "223921b76ee99bde995b7ff738513eef100fb51d18c93597a113bcffe865b2a7",
    ),
}

CACHE_SUBDIR = Path("data") / "cache" / "tiktoken"


def _cache_filename(url: str) -> str:
    """tiktoken names its cache files by the SHA-1 of the URL. Match that exactly."""
    return hashlib.sha1(url.encode()).hexdigest()  # noqa: S324 - tiktoken's scheme, not ours


def fetch(name: str, cache_dir: Path) -> Path:
    """Download one encoding into `cache_dir` and verify it. Returns the file path."""
    if name not in ENCODINGS:
        raise SystemExit(f"unknown encoding {name!r}; known: {sorted(ENCODINGS)}")
    url, expected_hash = ENCODINGS[name]
    cache_dir.mkdir(parents=True, exist_ok=True)
    target = cache_dir / _cache_filename(url)

    if target.is_file():
        actual = hashlib.sha256(target.read_bytes()).hexdigest()
        if actual == expected_hash:
            print(f"{name}: already present and verified at {target}")
            return target
        print(f"{name}: cached file failed verification, re-downloading")

    print(f"{name}: downloading {url}")
    try:
        with urllib.request.urlopen(url) as response:  # noqa: S310 - fixed https URL above
            payload = response.read()
    except OSError as exc:
        raise SystemExit(
            f"could not download {url}: {exc}\n"
            "This host is blocked in some networks. Run this script somewhere with "
            "access and copy data/cache/tiktoken/ across."
        ) from exc

    actual = hashlib.sha256(payload).hexdigest()
    if actual != expected_hash:
        raise SystemExit(
            f"hash mismatch for {name}: expected {expected_hash}, got {actual}. "
            "Refusing to install an unverified tokenizer — every cost number in the "
            "project would be measured with it."
        )
    target.write_bytes(payload)
    print(f"{name}: verified and written to {target}")
    return target


def main() -> int:
    root = Path(__file__).resolve().parent.parent
    cache_dir = root / CACHE_SUBDIR
    for name in ENCODINGS:
        fetch(name, cache_dir)
    print()
    print("Set this in your environment so tiktoken reads the verified copy:")
    if os.name == "nt":
        print(f'    setx TIKTOKEN_CACHE_DIR "{cache_dir}"')
    else:
        print(f'    export TIKTOKEN_CACHE_DIR="{cache_dir}"')
    return 0


if __name__ == "__main__":
    sys.exit(main())
