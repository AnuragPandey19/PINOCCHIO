"""A thin, honest HTTP client for the GitHub REST API.

Owner: Anurag (`gateway/`).

Why hand-written and not PyGithub: the gateway needs about eight endpoints. A
40-line wrapper the team can read in the viva beats a library whose retries,
caching and pagination happen out of sight. It also counts every request it makes
(`calls`), so a fetch can report exactly what it cost against GitHub's hourly
allowance.

What this module does NOT do: decide what to fetch. That is `fetch.py`. This file
only turns "GET this path" into either data or a named error.
"""

from __future__ import annotations

import time
from collections.abc import Callable
from pathlib import Path
from typing import Any
from urllib.parse import quote

import httpx

from pinocchio import __version__
from pinocchio.common.errors import (
    GatewayError,
    GitHubAuthError,
    GitHubNotFound,
    GitHubRateLimited,
    GitHubRequestFailed,
)

API_ROOT = "https://api.github.com"
API_VERSION = "2022-11-28"

# Media types: the same URL returns different representations depending on Accept.
JSON = "application/vnd.github+json"
DIFF = "application/vnd.github.diff"
RAW = "application/vnd.github.raw+json"

# Server errors and dropped connections are retried; client errors (4xx) are not,
# because asking again with the same bad token or the same wrong link cannot help.
_RETRYABLE_STATUS = frozenset({500, 502, 503, 504})


def quote_path(path: str) -> str:
    """URL-encode a repository path segment by segment ("my dir/a.py" -> "my%20dir/a.py")."""
    return quote(path, safe="/")


class GitHubClient:
    """Sends requests to GitHub and maps every failure to a named error.

    One instance per command run. Not thread-safe; nothing here needs threads.
    """

    def __init__(
        self,
        token: str | None,
        *,
        transport: httpx.BaseTransport | None = None,
        api_root: str = API_ROOT,
        timeout: float = 30.0,
        max_retries: int = 2,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        headers = {
            "Accept": JSON,
            "X-GitHub-Api-Version": API_VERSION,
            "User-Agent": f"pinocchio-gateway/{__version__}",
        }
        if token:
            headers["Authorization"] = f"Bearer {token}"
        self._http = httpx.Client(
            base_url=api_root,
            headers=headers,
            timeout=timeout,
            transport=transport,
            follow_redirects=True,
        )
        self.authenticated = bool(token)
        self.calls = 0
        """Requests sent so far, retries included — each one counts against GitHub's allowance."""
        self.rate_limit_remaining: int | None = None
        """GitHub's own count of requests left this hour, from the last response."""
        self._max_retries = max_retries
        self._sleep = sleep

    # -- lifecycle -------------------------------------------------------------

    def close(self) -> None:
        self._http.close()

    def __enter__(self) -> GitHubClient:
        return self

    def __exit__(self, *exc: object) -> None:
        self.close()

    # -- public API ------------------------------------------------------------

    def get_json(self, path: str, params: dict[str, Any] | None = None) -> Any:
        """GET a path and return the decoded JSON body."""
        return self.request(path, params=params, accept=JSON).json()

    def get_text(self, path: str, accept: str, params: dict[str, Any] | None = None) -> str:
        """GET a path in a text representation (e.g. a pull request as a diff)."""
        return self.request(path, params=params, accept=accept).text

    def get_bytes(self, path: str, accept: str, params: dict[str, Any] | None = None) -> bytes:
        """GET a path as raw bytes (file contents — may turn out to be binary)."""
        return self.request(path, params=params, accept=accept).content

    def get_paginated(
        self,
        path: str,
        params: dict[str, Any] | None = None,
        *,
        item_key: str | None = None,
        max_pages: int = 10,
    ) -> list[Any]:
        """GET every page of a list endpoint by following GitHub's `Link: rel="next"`.

        `item_key` is for endpoints that wrap the list in an object, e.g. check runs
        return {"total_count": 3, "check_runs": [...]}. `max_pages` is a safety stop
        so a 10,000-file pull request cannot silently burn the hourly allowance.
        """
        query: dict[str, Any] = {"per_page": 100, **(params or {})}
        items: list[Any] = []
        url: str | None = path
        pages = 0
        while url is not None and pages < max_pages:
            response = self.request(url, params=query if pages == 0 else None, accept=JSON)
            body = response.json()
            page_items = body[item_key] if item_key is not None else body
            items.extend(page_items)
            url = response.links.get("next", {}).get("url")
            pages += 1
        return items

    def download(self, path: str, dest: Path, *, max_bytes: int) -> int:
        """Stream a file download to `dest`; return the number of bytes written.

        Used for the whole-repository archive. GitHub answers the API request with a
        redirect to its download server, which httpx follows (and, being a different
        server, it is not sent the token — the redirect link carries its own short-lived
        permission). Stops and deletes the partial file past `max_bytes`, so a huge
        repository cannot silently fill the disk. Not retried: a failed download is
        cheap to start again and a half-retried stream is hard to reason about.
        """
        self.calls += 1
        try:
            with self._http.stream("GET", path) as response:
                for step in (*response.history, response):
                    self._remember_rate_limit(step)
                if response.status_code >= 400:
                    response.read()
                    self._raise_for_status(path, response)
                written = _stream_to_file(response, dest, path, max_bytes)
        except httpx.TransportError as exc:
            dest.unlink(missing_ok=True)
            raise GitHubRequestFailed(path, None, f"network error: {exc}") from exc
        except GatewayError:
            dest.unlink(missing_ok=True)
            raise
        return written

    def request(
        self, path: str, *, params: dict[str, Any] | None = None, accept: str = JSON
    ) -> httpx.Response:
        """Send one GET, retrying only server errors and dropped connections."""
        attempt = 0
        while True:
            self.calls += 1
            try:
                response = self._http.get(path, params=params, headers={"Accept": accept})
            except httpx.TransportError as exc:
                if attempt < self._max_retries:
                    attempt += 1
                    self._sleep(float(2**attempt))
                    continue
                raise GitHubRequestFailed(path, None, f"network error: {exc}") from exc
            self._remember_rate_limit(response)
            if response.status_code in _RETRYABLE_STATUS and attempt < self._max_retries:
                attempt += 1
                self._sleep(float(2**attempt))
                continue
            self._raise_for_status(path, response)
            return response

    # -- internals -------------------------------------------------------------

    def _remember_rate_limit(self, response: httpx.Response) -> None:
        # Only the API server's count matters; the download server sends its own headers.
        if response.request.url.host != self._http.base_url.host:
            return
        remaining = response.headers.get("x-ratelimit-remaining")
        if remaining is not None and remaining.isdigit():
            self.rate_limit_remaining = int(remaining)

    def _raise_for_status(self, path: str, response: httpx.Response) -> None:
        status = response.status_code
        if status < 400:
            return
        message = _error_message(response)
        if status == 401:
            raise GitHubAuthError(
                "GitHub rejected the token (wrong, expired or revoked) — run `pinocchio login` "
                "with a fresh token"
            )
        if status == 404:
            raise GitHubNotFound(path, self.authenticated)
        if status in (403, 429) and _is_rate_limited(response, message):
            reset = response.headers.get("x-ratelimit-reset", "")
            raise GitHubRateLimited(int(reset) if reset.isdigit() else None, self.authenticated)
        raise GitHubRequestFailed(path, status, message)


def _stream_to_file(response: httpx.Response, dest: Path, path: str, max_bytes: int) -> int:
    written = 0
    with dest.open("wb") as handle:
        for chunk in response.iter_bytes():
            written += len(chunk)
            if written > max_bytes:
                raise GatewayError(
                    f"download of {path} stopped: it is over the {max_bytes // 1_000_000} MB limit"
                )
            handle.write(chunk)
    return written


def _error_message(response: httpx.Response) -> str:
    """GitHub puts a human-readable reason in {"message": ...}; fall back to raw text."""
    try:
        body = response.json()
    except ValueError:
        return response.text[:200]
    if isinstance(body, dict) and isinstance(body.get("message"), str):
        return str(body["message"])
    return response.text[:200]


def _is_rate_limited(response: httpx.Response, message: str) -> bool:
    """Both the hourly limit and GitHub's 'secondary' abuse limit count as rate limits."""
    if response.headers.get("x-ratelimit-remaining") == "0":
        return True
    return "rate limit" in message.lower()
