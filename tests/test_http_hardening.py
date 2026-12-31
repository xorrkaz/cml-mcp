# Copyright (c) 2025-2026  Cisco Systems, Inc.
# All rights reserved.

from collections.abc import Sequence

import httpx2
import pytest
import virl2_client
from pydantic import AnyHttpUrl
from starlette.responses import Response

from cml_mcp.cml_client import CMLUnreachableError
from cml_mcp.settings import Settings
from cml_mcp.tools.middleware import OriginValidationMiddleware


async def _status(headers: dict[str, str], allowed: Sequence[str] = ()) -> int:
    app = OriginValidationMiddleware(Response("ok"), allowed_origins=[AnyHttpUrl(o) for o in allowed])
    async with httpx2.AsyncClient(transport=httpx2.ASGITransport(app=app), base_url="http://cml-mcp.example.com") as client:
        return (await client.post("/mcp", headers=headers)).status_code


@pytest.mark.parametrize(
    "headers,expected",
    [
        ({}, 200),
        ({"origin": "http://localhost:6274"}, 200),
        ({"origin": "http://[::1]:6274"}, 200),
        ({"origin": "https://app.example.com"}, 200),
        ({"origin": "http://app.example.com"}, 403),
        ({"origin": "http://evil.example"}, 403),
        ({"origin": "http://localhost.evil.example"}, 403),
        ({"origin": "http://evil.example", "host": "evil.example"}, 403),
        ({"origin": "null"}, 403),
        ({"origin": ""}, 403),
    ],
)
async def test_origin_validation(headers, expected):
    assert await _status(headers, allowed=["https://app.example.com"]) == expected


@pytest.mark.parametrize(
    "value,expected",
    [("", []), ("https://a.test, https://b.test", ["a.test", "b.test"]), ('["https://a.test"]', ["a.test"])],
)
def test_url_lists_accept_comma_separated_and_json(monkeypatch, value, expected):
    monkeypatch.setenv("CML_MCP_ALLOWED_ORIGINS", value)
    monkeypatch.setenv("CML_ALLOWED_URLS", value)
    settings = Settings(_env_file=None)  # pyright: ignore[reportCallIssue]
    assert [u.host for u in settings.cml_mcp_allowed_origins] == expected
    assert [u.host for u in settings.cml_allowed_urls] == expected


def test_default_bind_is_loopback(monkeypatch):
    monkeypatch.delenv("CML_MCP_BIND", raising=False)
    settings = Settings(_env_file=None)  # pyright: ignore[reportCallIssue]
    assert str(settings.cml_mcp_bind) == "127.0.0.1"


async def test_client_construction_makes_no_connection_and_vclient_is_built_once(monkeypatch, request):
    calls = []
    monkeypatch.setattr(virl2_client, "ClientLibrary", lambda *a, **k: calls.append(a) or object())
    client = request.getfixturevalue("real_cml_client_class")("https://cml.example.com/", "u", "p")
    assert calls == []
    assert client.vclient is client.vclient
    assert calls == [("https://cml.example.com", "u", "p")]
    await client.close()


@pytest.mark.parametrize("jwt", [None, "token"])
async def test_unreachable_server_gives_actionable_error(request, jwt):
    def refuse(_):
        raise httpx2.ConnectError("connection refused")

    client = request.getfixturevalue("real_cml_client_class")(
        "https://cml.example.com", None if jwt else "u", None if jwt else "p", jwt=jwt
    )
    await client.client.aclose()
    client.client = httpx2.AsyncClient(transport=httpx2.MockTransport(refuse))
    with pytest.raises(CMLUnreachableError, match="Cannot reach the CML server.*connection refused.*CML_URL"):
        await client.check_authentication()
    await client.close()
