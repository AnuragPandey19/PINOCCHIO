"""The HTTP client: every GitHub failure becomes a named error; requests are counted."""

from __future__ import annotations

import httpx
import pytest

from pinocchio.core.errors import (
    GitHubAuthError,
    GitHubNotFound,
    GitHubRateLimited,
    GitHubRequestFailed,
)
from pinocchio.ingest.github.client import GitHubClient


def _client(handler: object, token: str | None = "tok") -> GitHubClient:
    return GitHubClient(
        token,
        transport=httpx.MockTransport(handler),  # type: ignore[arg-type]
        sleep=lambda _s: None,
    )


def test_sends_token_and_api_version() -> None:
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(200, json={"ok": True})

    assert _client(handler).get_json("/x") == {"ok": True}
    assert seen[0].headers["authorization"] == "Bearer tok"
    assert seen[0].headers["x-github-api-version"] == "2022-11-28"


def test_anonymous_client_sends_no_authorization() -> None:
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(200, json={})

    client = _client(handler, token=None)
    client.get_json("/x")
    assert "authorization" not in seen[0].headers
    assert client.authenticated is False


def test_401_means_bad_token() -> None:
    client = _client(lambda _r: httpx.Response(401, json={"message": "Bad credentials"}))
    with pytest.raises(GitHubAuthError, match="pinocchio login"):
        client.get_json("/user")


def test_404_mentions_private_repositories_when_anonymous() -> None:
    client = _client(lambda _r: httpx.Response(404, json={"message": "Not Found"}), token=None)
    with pytest.raises(GitHubNotFound, match="private"):
        client.get_json("/repos/a/b")


def test_rate_limit_carries_reset_time() -> None:
    def handler(_request: httpx.Request) -> httpx.Response:
        headers = {"x-ratelimit-remaining": "0", "x-ratelimit-reset": "1791230000"}
        return httpx.Response(403, json={"message": "API rate limit exceeded"}, headers=headers)

    with pytest.raises(GitHubRateLimited) as caught:
        _client(handler).get_json("/x")
    assert caught.value.reset_epoch == 1791230000


def test_secondary_rate_limit_is_also_a_rate_limit() -> None:
    message = {"message": "You have exceeded a secondary rate limit."}
    client = _client(lambda _r: httpx.Response(429, json=message))
    with pytest.raises(GitHubRateLimited):
        client.get_json("/x")


def test_plain_403_is_not_mistaken_for_a_rate_limit() -> None:
    client = _client(lambda _r: httpx.Response(403, json={"message": "Resource not accessible"}))
    with pytest.raises(GitHubRequestFailed) as caught:
        client.get_json("/x")
    assert caught.value.status == 403


def test_server_error_is_retried_then_succeeds_and_every_attempt_is_counted() -> None:
    answers = iter([httpx.Response(502), httpx.Response(200, json={"ok": 1})])
    client = _client(lambda _r: next(answers))
    assert client.get_json("/x") == {"ok": 1}
    assert client.calls == 2


def test_server_error_gives_up_after_retries() -> None:
    client = _client(lambda _r: httpx.Response(503, text="down"))
    with pytest.raises(GitHubRequestFailed):
        client.get_json("/x")
    assert client.calls == 3  # first try + 2 retries


def test_network_failure_becomes_a_domain_error() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("no route", request=request)

    with pytest.raises(GitHubRequestFailed, match="network error"):
        _client(handler).get_json("/x")


def test_client_error_is_not_retried() -> None:
    client = _client(lambda _r: httpx.Response(404, json={"message": "Not Found"}))
    with pytest.raises(GitHubNotFound):
        client.get_json("/x")
    assert client.calls == 1


def test_pagination_follows_next_links() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.params.get("page") == "2":
            return httpx.Response(200, json=[{"n": 3}])
        link = '<https://api.github.com/items?page=2>; rel="next"'
        return httpx.Response(200, json=[{"n": 1}, {"n": 2}], headers={"link": link})

    client = _client(handler)
    assert [i["n"] for i in client.get_paginated("/items")] == [1, 2, 3]
    assert client.calls == 2


def test_pagination_unwraps_named_lists_and_stops_at_max_pages() -> None:
    link = '<https://api.github.com/runs?page=2>; rel="next"'
    client = _client(
        lambda _r: httpx.Response(200, json={"check_runs": [{"n": 1}]}, headers={"link": link})
    )
    items = client.get_paginated("/runs", item_key="check_runs", max_pages=3)
    assert len(items) == 3


def test_remembers_rate_limit_remaining() -> None:
    headers = {"x-ratelimit-remaining": "4321"}
    client = _client(lambda _r: httpx.Response(200, json={}, headers=headers))
    client.get_json("/x")
    assert client.rate_limit_remaining == 4321
