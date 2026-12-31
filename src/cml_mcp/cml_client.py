# Copyright (c) 2025-2026  Cisco Systems, Inc.
# All rights reserved.

# Redistribution and use in source and binary forms, with or without
# modification, are permitted provided that the following conditions
# are met:
# 1. Redistributions of source code must retain the above copyright
#    notice, this list of conditions and the following disclaimer.
# 2. Redistributions in binary form must reproduce the above copyright
#    notice, this list of conditions and the following disclaimer in the
#    documentation and/or other materials provided with the distribution.

# THIS SOFTWARE IS PROVIDED BY THE AUTHOR AND CONTRIBUTORS ``AS IS'' AND
# ANY EXPRESS OR IMPLIED WARRANTIES, INCLUDING, BUT NOT LIMITED TO, THE
# IMPLIED WARRANTIES OF MERCHANTABILITY AND FITNESS FOR A PARTICULAR PURPOSE
# ARE DISCLAIMED.  IN NO EVENT SHALL THE AUTHOR OR CONTRIBUTORS BE LIABLE
# FOR ANY DIRECT, INDIRECT, INCIDENTAL, SPECIAL, EXEMPLARY, OR CONSEQUENTIAL
# DAMAGES (INCLUDING, BUT NOT LIMITED TO, PROCUREMENT OF SUBSTITUTE GOODS
# OR SERVICES; LOSS OF USE, DATA, OR PROFITS; OR BUSINESS INTERRUPTION)
# HOWEVER CAUSED AND ON ANY THEORY OF LIABILITY, WHETHER IN CONTRACT, STRICT
# LIABILITY, OR TORT (INCLUDING NEGLIGENCE OR OTHERWISE) ARISING IN ANY WAY
# OUT OF THE USE OF THIS SOFTWARE, EVEN IF ADVISED OF THE POSSIBILITY OF
# SUCH DAMAGE.

import asyncio
import base64
import json
import logging
import os
import threading
import uuid
from typing import Any
from urllib.parse import urlparse

import httpx2
import virl2_client

API_TIMEOUT = 10  # seconds
MCP_CLIENT_IDENTIFIER = "CmlMCP"


class ResponseTooLargeError(Exception):
    """Raised by CMLClient.get_binary_capped when a download exceeds the byte cap."""

    def __init__(self, size: int | None, max_bytes: int) -> None:
        self.size = size
        self.max_bytes = max_bytes
        detail = f"{size} bytes" if size is not None else "an unknown number of bytes"
        super().__init__(f"Response body is {detail}, exceeding the {max_bytes}-byte cap")


def _validate_host(host: str) -> str:
    """Reject anything that is not an absolute http(s) URL with a hostname."""
    parsed = urlparse(host)
    if parsed.scheme not in ("http", "https") or not parsed.hostname:
        raise ValueError(f"Invalid CML server URL '{host}': must be an absolute http(s) URL with a hostname")
    return host


# Set up logging for this module only
logger = logging.getLogger("cml-mcp.cml_client")
loglevel = logging.DEBUG if os.getenv("DEBUG", "false").lower() == "true" else logging.INFO
logger.setLevel(loglevel)
# Configure handler with format for this module only
if not logger.handlers:
    handler = logging.StreamHandler()
    handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(threadName)s %(name)s: %(message)s"))
    logger.addHandler(handler)
    logger.propagate = False


class CMLTokenExpiredError(Exception):
    """Raised when API-token based authentication fails because the configured CML API
    token is invalid, expired, or has been revoked, and there are no username/password
    credentials to fall back on for automatic re-authentication.

    Tool modules already wrap client calls in a generic ``except Exception`` handler
    that converts the exception to a ``ToolError`` with ``str(e)`` as the message, so
    raising this with a clear, actionable message here is sufficient to surface a
    helpful error to the calling LLM/agent without touching every tool module.
    """


class CMLUnreachableError(httpx2.RequestError):
    """Raised when the CML server cannot be contacted at all, with a message the caller can act on."""

    def __init__(self, cause: Exception) -> None:
        super().__init__(
            f"Cannot reach the CML server ({type(cause).__name__}: {cause}). Check that the server is up, that CML_URL (or the "
            "X-CML-Server-URL header) is correct, and that CML_VERIFY_SSL is false if the server uses a self-signed certificate."
        )


class CMLTimeoutError(httpx2.RequestError):
    """Raised when the CML server was reached but did not answer in time, so the outcome of the request is unknown."""

    def __init__(self, cause: Exception) -> None:
        super().__init__(
            f"The CML server did not answer in time ({type(cause).__name__}). The request may still have taken effect, so check the "
            "current state before repeating it."
        )


def _describe_request_error(e: httpx2.RequestError) -> httpx2.RequestError:
    """Turn a transport error into one with a message the caller can act on."""
    if isinstance(e, httpx2.TimeoutException) and not isinstance(e, httpx2.ConnectTimeout):
        return CMLTimeoutError(e)
    return CMLUnreachableError(e)


def _decode_jwt_payload_unverified(token: str) -> dict:
    """Best-effort, signature-unverified decode of a JWT's payload segment.

    Used only to opportunistically recover the token owner's user id (the ``sub``
    claim) for local bookkeeping -- resolving ``self.username`` so that
    username-keyed features (ACLs, ``is_admin()``, pyATS testbed sync) keep working
    when a client authenticates with only a bearer API token and no username. The CML
    server independently verifies the token's signature and expiry on every request,
    so an unverified local decode here carries no security implication: worst case we
    simply fail to resolve an identity and those features degrade gracefully.
    """
    try:
        _header, payload_b64, _signature = token.split(".", 2)
        padding = "=" * (-len(payload_b64) % 4)
        payload_bytes = base64.urlsafe_b64decode(payload_b64 + padding)
        return json.loads(payload_bytes)
    except Exception:
        return {}


class CMLClient:
    """
    Async client for interacting with the CML API.
    Handles authentication and provides methods to fetch system and lab information.
    """

    def __init__(
        self,
        host: str,
        username: str | None,
        password: str | None,
        jwt: str | None = None,
        transport: str = "stdio",
        verify_ssl: bool = False,
    ) -> None:
        self.username = username
        self.password = password
        self.jwt = jwt
        self.transport = transport
        self.verify_ssl = verify_ssl

        self._token = None
        self.admin = None
        self.needs_reauth = False
        self._native_cli: bool | None = None  # Whether the server has the /cli API; set by tools/cli.py on first use.

        self.base_url = _validate_host(host.rstrip("/"))
        self.api_base = f"{self.base_url}/api/v0"
        self._vclient: virl2_client.ClientLibrary | None = None
        self._vclient_lock = threading.Lock()
        self._auth_lock = asyncio.Lock()
        self.client = httpx2.AsyncClient(verify=verify_ssl, timeout=API_TIMEOUT, follow_redirects=False)
        self.client.headers.update({"X-CML-CLIENT": MCP_CLIENT_IDENTIFIER})

    @property
    def vclient(self) -> virl2_client.ClientLibrary:
        """
        The virl2_client library object, created on first use.

        Creating it makes blocking network calls, so only access this from a worker thread. Creating it in
        __init__ would stall the event loop in HTTP mode and stop a stdio server from starting while CML is down.
        """
        with self._vclient_lock:
            if self._vclient is None:
                self._vclient = virl2_client.ClientLibrary(
                    self.base_url,
                    self.username,
                    self.password,
                    jwtoken=self.jwt,  # Without it virl2_client prompts on stdin when there is no username.
                    ssl_verify=self.verify_ssl,
                    client_type=MCP_CLIENT_IDENTIFIER,
                )
            return self._vclient

    @property
    def token(self) -> str | None:
        return self._token

    @token.setter
    def token(self, value: str | None) -> None:
        self._token = value
        if not value:
            self.client.headers.pop("Authorization", None)
        else:
            self.client.headers.update({"Authorization": f"Bearer {self._token}"})

    async def _probe_authok(self) -> None:
        """
        GET /api/v0/authok using the currently set self.token.
        Raises httpx2.HTTPStatusError (401 if the token is invalid/expired/revoked)
        or CMLUnreachableError on transport failures.
        """
        url = f"{self.base_url}/api/v0/authok"
        try:
            resp = await self.client.get(url)
        except httpx2.RequestError as e:
            raise CMLUnreachableError(e) from e
        resp.raise_for_status()

    async def resolve_identity_from_token(self) -> None:
        """
        Best-effort resolution of self.username from the current bearer token when no
        username was supplied (pure API-token auth). This keeps username-keyed features
        (HTTP-mode ACLs, is_admin(), pyATS testbed sync in tools/cli.py) working when the
        client authenticates with only CML_JWT / an X-Authorization Bearer header.
        Failures here are non-fatal: self.username simply stays None and those features
        degrade gracefully.
        """
        if self.username or not self.token:
            return
        payload = _decode_jwt_payload_unverified(self.token)
        user_id = payload.get("sub")
        if not user_id:
            logger.warning("Could not resolve token owner: no 'sub' claim found in the CML JWT")
            return
        # Unverified claim: require a UUID before using it in the users/{id} path.
        try:
            user_id = str(uuid.UUID(str(user_id)))
        except (ValueError, TypeError):
            logger.warning("Could not resolve token owner: 'sub' claim is not a valid user id")
            return
        try:
            resp = await self.client.get(f"{self.api_base}/users/{user_id}")
            resp.raise_for_status()
            self.username = resp.json().get("username")
        except Exception:
            logger.warning("Failed to resolve username for the API-token authenticated session", exc_info=True)

    async def login(self) -> None:
        """
        Authenticate with the CML API and store the token for future requests.

        If an API token was supplied (self.jwt), it is activated and
        immediately validated against the server -- this is the persistent "long-term
        token" auth path intended to replace username/password. If the token is
        rejected, CMLTokenExpiredError is raised with an actionable message instead of
        an opaque 401. Otherwise, the traditional username/password login flow is used.
        """
        if self.jwt:
            self.token = self.jwt
            self.needs_reauth = False
            try:
                await self._probe_authok()
            except httpx2.HTTPStatusError as e:
                self.token = None
                self.needs_reauth = True
                if e.response.status_code == 401:
                    raise CMLTokenExpiredError(
                        "The configured CML API token is invalid, expired, or has been revoked. Obtain a new "
                        "token from CML and update it in your MCP client configuration (the CML_JWT environment "
                        "variable in stdio mode, then restart the MCP server; or the X-Authorization: Bearer header "
                        "in HTTP mode, then reconnect the MCP client)."
                    ) from e
                logger.exception("Failed to validate CML API token")
                raise
            except httpx2.RequestError:
                self.token = None
                self.needs_reauth = True
                logger.exception("Failed to validate CML API token")
                raise
            await self.resolve_identity_from_token()
            logger.info("Activated CML API token for authentication")
            return

        url = f"{self.base_url}/api/v0/authenticate"
        try:
            resp = await self.client.post(
                url,
                json={"username": self.username, "password": self.password},
            )
            resp.raise_for_status()
            self.token = resp.json()
            self.needs_reauth = False
            logger.info("Authenticated with CML API")
        except httpx2.RequestError as e:
            logger.exception("Failed to reach the CML API")
            self.needs_reauth = True
            raise CMLUnreachableError(e) from e
        except Exception as e:
            logger.exception("Failed to authenticate with CML API")
            self.needs_reauth = True
            raise e

    async def check_authentication(self) -> None:
        """
        Check if the current session is authenticated.
        If not, re-authenticate.
        """
        if self.token:
            try:
                await self._probe_authok()
                return  # Already authenticated
            except httpx2.HTTPStatusError as e:
                if e.response.status_code == 401:  # Unauthorized, re-authenticate
                    logger.debug("Authentication failed, re-authenticating")
                    self.token = None
                else:
                    logger.exception("Error checking authentication")
                    raise e
            except httpx2.RequestError as e:
                logger.exception("Error checking authentication")
                raise e

        # If token is None or authentication failed, re-authenticate
        if not self.token:
            logger.debug("[Re-]authenticating with CML API")
            await self.login()

    async def is_admin(self) -> bool:
        """
        Check if the current user is an admin.
        Returns True if the user is an admin, False otherwise.
        """
        if self.admin is not None:
            return self.admin

        await self.check_authentication()
        try:
            resp = await self.client.get(f"{self.base_url}/api/v0/users/{self.username}/id")
            resp.raise_for_status()
            user_id = resp.json()
            resp = await self.client.get(f"{self.base_url}/api/v0/users/{user_id}")
            resp.raise_for_status()
            self.admin = resp.json().get("admin", False)
            return self.admin
        except Exception:
            logger.exception("Error checking admin status")
            return False

    async def _reauthenticate(self, rejected_token: str | None) -> None:
        """Log in again, unless another task already replaced the token that was rejected."""
        async with self._auth_lock:
            if self.token and self.token != rejected_token:
                return
            self.token = None
            await self.login()

    async def _send(
        self, method: str, endpoint: str, *, stream: bool = False, timeout: float | None = None, **kwargs: Any
    ) -> httpx2.Response:
        """
        Send an authenticated request and return the response, whatever its status.

        The token is not checked beforehand, which would double the number of requests. If CML answers 401, which means it
        did not process the request, this logs in again and repeats it once.
        """
        url = f"{self.api_base}{endpoint}"

        async def send() -> httpx2.Response:
            # Built for each attempt, so that it carries the current token.
            request = self.client.build_request(method, url, timeout=timeout or httpx2.USE_CLIENT_DEFAULT, **kwargs)
            try:
                return await self.client.send(request, stream=stream)
            except httpx2.RequestError as e:
                logger.exception("Error making %s request to %s", method, url)
                raise _describe_request_error(e) from e

        if not self.token:
            await self._reauthenticate(None)
        token = self.token
        resp = await send()
        if resp.status_code == 401:
            await resp.aclose()
            logger.debug("CML rejected the token, re-authenticating")
            await self._reauthenticate(token)
            resp = await send()
        return resp

    async def _send_json(self, method: str, endpoint: str, **kwargs: Any) -> Any:
        """Send a request and return the decoded JSON body, or None for 204 No Content."""
        resp = await self._send(method, endpoint, **kwargs)
        resp.raise_for_status()
        return None if resp.status_code == 204 else resp.json()

    async def get(self, endpoint: str, params: dict | None = None, is_binary: bool = False) -> Any:
        """
        Make a GET request to the CML API.
        """
        resp = await self._send("GET", endpoint, params=params)
        resp.raise_for_status()
        return resp.json() if not is_binary else resp.content

    async def get_binary_capped(self, endpoint: str, max_bytes: int, params: dict | None = None) -> bytes:
        """Stream a binary GET, raising ResponseTooLargeError as soon as Content-Length or the bytes read exceed max_bytes."""
        resp = await self._send("GET", endpoint, stream=True, params=params)
        try:
            if resp.is_error:
                await resp.aread()  # Callers read e.response.text; a streamed body raises ResponseNotRead otherwise.
            resp.raise_for_status()
            declared = resp.headers.get("content-length")
            if declared is not None:
                try:
                    if int(declared) > max_bytes:
                        raise ResponseTooLargeError(int(declared), max_bytes)
                except ValueError:
                    # Malformed Content-Length: rely on the running total below.
                    pass
            chunks: list[bytes] = []
            total = 0
            async for chunk in resp.aiter_bytes():
                total += len(chunk)
                if total > max_bytes:
                    raise ResponseTooLargeError(total, max_bytes)
                chunks.append(chunk)
            return b"".join(chunks)
        except httpx2.RequestError as e:
            logger.exception("Error streaming GET request to %s", endpoint)
            raise _describe_request_error(e) from e
        finally:
            await resp.aclose()

    async def post(self, endpoint: str, data: dict | None = None, params: dict | None = None, timeout: float | None = None) -> Any:
        """
        Make a POST request to the CML API.
        """
        return await self._send_json("POST", endpoint, json=data, params=params, timeout=timeout)

    async def put(self, endpoint: str, data: dict | None = None) -> Any:
        """
        Make a PUT request to the CML API.
        """
        return await self._send_json("PUT", endpoint, json=data)

    async def delete(self, endpoint: str) -> Any:
        """
        Make a DELETE request to the CML API.
        """
        return await self._send_json("DELETE", endpoint)

    async def patch(self, endpoint: str, data: dict | None = None) -> Any:
        """
        Make a PATCH request to the CML API.
        """
        return await self._send_json("PATCH", endpoint, json=data)

    async def close(self) -> None:
        """Close the HTTP client and clean up all resources."""
        try:
            # Close the httpx2 async client which should clean up connection pools and semaphores
            await self.client.aclose()
            logger.debug("HTTP client closed successfully")
        except Exception:
            logger.exception("Error closing HTTP client")
