# Copyright (c) 2025-2026  Cisco Systems, Inc.
# All rights reserved.

"""HTTP mode: a new X-Authorization header gets its own cached session, and the unused one ages out."""

import base64
import time
from typing import Any, cast

import pytest
from fastmcp import Client, FastMCP
from fastmcp.exceptions import ToolError
from fastmcp.server.middleware import MiddlewareContext
from pydantic import AnyHttpUrl

import cml_mcp.tools.dependencies as deps
import cml_mcp.tools.middleware as mw
from cml_mcp.tools.cache import ThreadSafeCache


class _Client:
    def __init__(self, url, username, password, jwt=None, **_) -> None:
        self.secret = jwt or password
        self.needs_reauth = False
        self.closed = False

    async def login(self) -> None:
        pass

    async def close(self) -> None:
        self.closed = True


def _stop_sweeper(cache: ThreadSafeCache) -> None:
    assert cache._sweep_task is not None
    cache._sweep_task.cancel()


def _basic(password: str) -> str:
    return "Basic " + base64.b64encode(f"alice:{password}".encode()).decode()


@pytest.mark.parametrize(
    "old_header,new_header",
    [
        ("Bearer old-token", "Bearer new-token"),
        (_basic("old-pass"), _basic("new-pass")),
        (_basic("old-pass"), "Bearer new-token"),
    ],
    ids=["jwt-to-jwt", "password-to-password", "password-to-jwt"],
)
async def test_new_auth_header_gets_new_session_and_old_one_expires(monkeypatch, old_header, new_header):
    cache = ThreadSafeCache(ttl=100)
    headers = {}
    monkeypatch.setattr(deps, "cml_client_cache", cache)
    monkeypatch.setattr(mw, "CMLClient", _Client)
    monkeypatch.setattr(mw, "get_http_headers", lambda **_: headers)
    monkeypatch.setattr(mw.settings, "cml_url", AnyHttpUrl("https://cml.example.com"))
    monkeypatch.setattr(mw, "_ip_rate_limiter", mw._SlidingWindowRateLimiter(100, 60))
    monkeypatch.setattr(mw, "_user_rate_limiter", mw._SlidingWindowRateLimiter(100, 60))
    middleware = mw.CustomHttpRequestMiddleware()

    async def request(auth_header: str) -> _Client:
        headers["x-authorization"] = auth_header

        async def call_next(context: MiddlewareContext[Any]) -> Any:
            return deps._request_client.get()

        return await middleware.on_request(cast(MiddlewareContext, None), call_next)

    old = await request(old_header)
    new = await request(new_header)

    assert new is not old
    assert new.secret != old.secret
    assert await request(new_header) is new

    # The old entry is no longer refreshed, so it passes the idle TTL and the sweep closes it.
    next(e for e in cache._cache.values() if e.value is old).timestamp = time.time() - 1000
    await cache._sweep_once()

    assert old.closed and not new.closed
    assert [e.value for e in cache._cache.values()] == [new]
    _stop_sweeper(cache)


async def test_rejected_credentials_are_never_cached_and_failed_relogin_evicts(monkeypatch):
    cache = ThreadSafeCache(ttl=100)
    headers = {"x-authorization": _basic("old-pass")}
    password_changed = False

    class _RejectingClient(_Client):
        async def login(self) -> None:
            if self.secret == "wrong-pass" or password_changed:
                self.needs_reauth = True
                raise RuntimeError("401")

    monkeypatch.setattr(deps, "cml_client_cache", cache)
    monkeypatch.setattr(mw, "CMLClient", _RejectingClient)
    monkeypatch.setattr(mw, "get_http_headers", lambda **_: headers)
    monkeypatch.setattr(mw.settings, "cml_url", AnyHttpUrl("https://cml.example.com"))
    monkeypatch.setattr(mw, "_ip_rate_limiter", mw._SlidingWindowRateLimiter(100, 60))
    monkeypatch.setattr(mw, "_user_rate_limiter", mw._SlidingWindowRateLimiter(100, 60))

    # A real server, so the tool's error has to travel back through the middleware chain.
    server = FastMCP("test")
    server.add_middleware(mw.CustomHttpRequestMiddleware())

    @server.tool
    async def relogin() -> bool:
        try:
            request_client = deps._request_client.get()
            assert request_client is not None
            await request_client.login()
        except Exception as e:
            raise ToolError(e) from e
        return True

    async with Client(server) as client:
        await cache.clear()  # The connection handshake logs in too; start from an empty cache.
        headers["x-authorization"] = _basic("wrong-pass")
        with pytest.raises(Exception, match="Unauthorized"):
            await client.call_tool("relogin")
        assert cache._cache == {}

        headers["x-authorization"] = _basic("old-pass")
        await client.call_tool("relogin")
        cached = cast(_Client, next(iter(cache._cache.values())).value)

        password_changed = True
        with pytest.raises(ToolError):
            await client.call_tool("relogin")

    assert cache._cache == {}
    assert cached.closed
    _stop_sweeper(cache)
