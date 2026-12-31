# Copyright (c) 2025-2026  Cisco Systems, Inc.
# All rights reserved.

"""How CMLClient authenticates requests and reports transport failures."""

import asyncio

import httpx2
import pytest

from cml_mcp.cml_client import CMLTimeoutError, CMLTokenExpiredError, CMLUnreachableError


class _Server:
    """A CML stand-in that accepts only the most recently issued token."""

    def __init__(self) -> None:
        self.paths: list[str] = []
        self.logins = 0
        self.revoked = False

    async def __call__(self, request: httpx2.Request) -> httpx2.Response:
        path = request.url.path.removeprefix("/api/v0")
        self.paths.append(path)
        await asyncio.sleep(0)
        if path == "/authenticate":
            self.logins += 1
            return httpx2.Response(200, json=f"token-{self.logins}")
        if self.revoked or request.headers.get("authorization") != f"Bearer token-{self.logins}":
            return httpx2.Response(401, json={"code": 401, "description": "expired"})
        if request.method == "DELETE":
            return httpx2.Response(204)
        return httpx2.Response(200, json={"body": request.content.decode()})


async def _client(cls, handler, **credentials):
    client = cls("https://cml.example.com", **(credentials or {"username": "u", "password": "p"}))
    await client.client.aclose()
    client.client = httpx2.AsyncClient(transport=httpx2.MockTransport(handler))
    return client


async def test_requests_do_not_probe_the_token_first(real_cml_client_class):
    server = _Server()
    client = await _client(real_cml_client_class, server)
    await client.get("/labs")
    await client.get("/labs")
    assert await client.delete("/labs/1") is None
    assert server.paths == ["/authenticate", "/labs", "/labs", "/labs/1"]
    await client.close()


async def test_expired_token_is_renewed_once_and_the_request_repeated(real_cml_client_class):
    server = _Server()
    client = await _client(real_cml_client_class, server)
    await client.get("/labs")
    server.logins += 1  # The server now expects a token this client does not have.
    results = await asyncio.gather(*(client.post("/labs", data={"n": n}) for n in range(5)))
    assert [r["body"] for r in results] == [f'{{"n":{n}}}' for n in range(5)]
    assert server.paths.count("/authenticate") == 2
    await client.close()


async def test_expired_token_is_renewed_for_streamed_downloads(real_cml_client_class):
    server = _Server()
    client = await _client(real_cml_client_class, server)
    await client.get("/labs")
    server.logins += 1
    assert await client.get_binary_capped("/pcap/key", 1000) == b'{"body":""}'
    await client.close()


async def test_persistent_401_is_not_retried_forever(real_cml_client_class):
    server = _Server()
    server.revoked = True
    client = await _client(real_cml_client_class, server)
    with pytest.raises(httpx2.HTTPStatusError):
        await client.get("/labs")
    assert server.paths.count("/labs") == 2
    await client.close()


async def test_revoked_api_token_gives_actionable_error(real_cml_client_class):
    client = await _client(real_cml_client_class, lambda _: httpx2.Response(401), username=None, password=None, jwt="jwt")
    client.token = "jwt"
    with pytest.raises(CMLTokenExpiredError):
        await client.get("/labs")
    assert client.needs_reauth is True
    await client.close()


@pytest.mark.parametrize(
    "cause,expected",
    [
        (httpx2.ConnectError("refused"), CMLUnreachableError),
        (httpx2.ConnectTimeout("slow"), CMLUnreachableError),
        (httpx2.ReadTimeout("slow"), CMLTimeoutError),
    ],
)
async def test_transport_errors_are_explained(real_cml_client_class, cause, expected):
    def fail(_):
        raise cause

    client = await _client(real_cml_client_class, fail)
    client.token = "token"
    with pytest.raises(expected):
        await client.post("/import", data={})
    with pytest.raises(expected):
        await client.get_binary_capped("/pcap/key", 10)
    await client.close()
