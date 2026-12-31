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

"""
Middleware module for HTTP request handling and ACL management.
"""

import base64
import hashlib
import logging
import re
import time
from collections import defaultdict, deque
from pathlib import Path
from typing import Any, Sequence

import yaml
from fastmcp.exceptions import McpError, ToolError
from fastmcp.server.dependencies import get_http_headers, get_http_request
from fastmcp.server.middleware import Middleware, MiddlewareContext
from fastmcp.tools.base import Tool
from pydantic import AnyHttpUrl, TypeAdapter, ValidationError
from starlette.datastructures import Headers
from starlette.responses import Response
from starlette.types import ASGIApp, Receive, Scope, Send

from cml_mcp.cml_client import CMLClient
from cml_mcp.settings import settings
from cml_mcp.tools.audit import audit, new_request_id, resource_id_from
from cml_mcp.tools.cache import redact_key

logger = logging.getLogger("cml-mcp.middleware")

# Adapter used to parse client-provided CML URLs into their scheme/host/port parts.
_url_adapter = TypeAdapter(AnyHttpUrl)

# Auth attempts allowed per client IP (and separately per username) within the window.
RATE_LIMIT_MAX_ATTEMPTS = 10
RATE_LIMIT_WINDOW_SECONDS = 60


class _SlidingWindowRateLimiter:
    """In-memory sliding-window limiter keyed by string; per process, which fits the documented single worker."""

    def __init__(self, max_attempts: int, window_seconds: int) -> None:
        self.max_attempts = max_attempts
        self.window_seconds = window_seconds
        self._hits: dict[str, deque] = defaultdict(deque)
        # Soft cap on tracked keys: past it, one sweep drops fully-expired buckets to bound memory.
        self._sweep_threshold = 1024

    def _sweep_expired(self, now: float) -> None:
        for key in [k for k, hits in self._hits.items() if not hits or now - hits[-1] > self.window_seconds]:
            del self._hits[key]

    def allow(self, key: str) -> bool:
        now = time.monotonic()
        if len(self._hits) >= self._sweep_threshold:
            self._sweep_expired(now)
        hits = self._hits[key]
        while hits and now - hits[0] > self.window_seconds:
            hits.popleft()
        if len(hits) >= self.max_attempts:
            return False
        hits.append(now)
        return True


_ip_rate_limiter = _SlidingWindowRateLimiter(RATE_LIMIT_MAX_ATTEMPTS, RATE_LIMIT_WINDOW_SECONDS)
_user_rate_limiter = _SlidingWindowRateLimiter(RATE_LIMIT_MAX_ATTEMPTS, RATE_LIMIT_WINDOW_SECONDS)


def _enforce_auth_rate_limit(client_ip: str, username: str | None = None) -> None:
    """Charge a failed or new auth attempt to the per-IP (and per-username) limiter; raise McpError when exhausted."""
    if not _ip_rate_limiter.allow(client_ip):
        logger.warning("Request rejected: rate limit exceeded for client IP %s", client_ip)
        audit("denied", reason="rate_limited", client_ip=client_ip)
        raise McpError(code=-31006, message="Too many authentication attempts; try again later.")
    if username is not None and not _user_rate_limiter.allow(username):
        logger.warning("Request rejected: authentication rate limit exceeded for a user")
        audit("denied", reason="rate_limited", client_ip=client_ip)
        raise McpError(code=-31006, message="Too many authentication attempts; try again later.")


# ACL data
acl_data: dict[str, Any] = {}
# True when a configured ACL file exists but could not be loaded; every tool is then denied (fail closed).
acl_load_failed: bool = False


def token_cache_key(jwt: str, cache_key_suffix: str) -> str:
    """
    Build the cml_client_cache key for a token-authenticated client.

    The key is derived from a hash of the token, so the raw token is never stored as a cache key.
    """
    token_hash = hashlib.sha256(jwt.encode()).hexdigest()
    return f"token:{token_hash}:{cache_key_suffix}"


def _validate_acl_data(raw_acl_data: dict | None) -> dict | None:
    """
    Validate and normalize ACL configuration data.

    Args:
        raw_acl_data: Raw ACL data loaded from YAML file

    Returns:
        Validated/normalized ACL data or None if invalid
    """
    if not raw_acl_data:
        return None

    # Malformed top-level fields invalidate the file (fail closed) rather than silently flipping to a default.
    if "default_enabled" in raw_acl_data and not isinstance(raw_acl_data["default_enabled"], bool):
        logger.warning("Invalid default_enabled value in ACLs (must be a boolean); treating ACL file as invalid")
        return None
    default_enabled = raw_acl_data.get("default_enabled", True)

    # Validate users structure
    if "users" in raw_acl_data and not isinstance(raw_acl_data["users"], dict):
        logger.warning("Invalid users structure in ACLs (must be a mapping); treating ACL file as invalid")
        return None
    users = raw_acl_data.get("users", {})

    # Validate each user's tool lists
    validated_users = {}
    for username, user_config in users.items():
        if not isinstance(user_config, dict):
            logger.warning("Invalid configuration for user %s in ACLs; denying all tools to this user", username)
            validated_users[username] = {"enabled_tools": [], "disabled_tools": None}
            continue

        enabled_tools = user_config.get("enabled_tools")
        disabled_tools = user_config.get("disabled_tools")

        # Validate tool lists if present
        if enabled_tools is not None and not isinstance(enabled_tools, list):
            logger.warning("Invalid enabled_tools for user %s in ACLs; denying all tools to this user", username)
            validated_users[username] = {"enabled_tools": [], "disabled_tools": None}
            continue
        if disabled_tools is not None and not isinstance(disabled_tools, list):
            logger.warning("Invalid disabled_tools for user %s in ACLs; denying all tools to this user", username)
            validated_users[username] = {"enabled_tools": [], "disabled_tools": None}
            continue

        validated_users[username] = {
            "enabled_tools": enabled_tools,
            "disabled_tools": disabled_tools,
        }

    return {
        "default_enabled": default_enabled,
        "users": validated_users,
    }


def load_acl_data() -> None:
    """Load ACL configuration from file if configured. A missing, unreadable, empty or invalid file denies all tools."""
    global acl_load_failed
    if settings.cml_mcp_transport != "http" or not settings.cml_mcp_acl_file:
        return
    aclf = Path(settings.cml_mcp_acl_file)
    if not aclf.is_file():
        logger.critical("ACL file %s does not exist or is not a file; denying all tools", aclf)
        acl_load_failed = True
        return
    try:
        with aclf.open("r", encoding="utf-8") as f:
            validated_data = _validate_acl_data(yaml.safe_load(f))
    except Exception:
        logger.critical("Failed to load ACL file %s; denying all tools", aclf, exc_info=True)
        acl_load_failed = True
        return
    if not validated_data:
        logger.critical("ACL file %s is empty or invalid; denying all tools", aclf)
        acl_load_failed = True
        return
    acl_data.update(validated_data)
    acl_load_failed = False


class OriginValidationMiddleware:
    """
    ASGI middleware that rejects browser requests from origins that are not trusted (DNS-rebinding protection).

    Browsers send Origin on every POST; native MCP clients and mcp-remote do not send it. The Host header is
    deliberately not used to infer a trusted origin: under DNS rebinding both carry the attacker's name. FastMCP's own
    guard also checks Host, which rejects a same-machine reverse proxy that forwards its public hostname.
    """

    _LOOPBACK_HOSTS = {"localhost", "127.0.0.1", "[::1]"}

    def __init__(self, app: ASGIApp, allowed_origins: list[AnyHttpUrl]) -> None:
        self.app = app
        self.allowed_origins = {(o.scheme, o.host, o.port) for o in allowed_origins}

    def _is_allowed(self, origin: str) -> bool:
        try:
            parsed = _url_adapter.validate_python(origin)
        except ValidationError:  # Includes the opaque origin "null".
            return False
        return parsed.host in self._LOOPBACK_HOSTS or (parsed.scheme, parsed.host, parsed.port) in self.allowed_origins

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] == "http":
            origin = Headers(scope=scope).get("origin")
            if origin is not None and not self._is_allowed(origin):
                logger.warning("Request rejected: Origin %r is not in CML_MCP_ALLOWED_ORIGINS", origin)
                await Response("Forbidden Origin", status_code=403)(scope, receive, send)
                return
        await self.app(scope, receive, send)


class CustomHttpRequestMiddleware(Middleware):
    """Custom middleware for HTTP request authentication and ACL enforcement."""

    @staticmethod
    def _validate_url(url: AnyHttpUrl | str, allowed_urls: list[AnyHttpUrl], url_pattern: str | None) -> None:
        if not allowed_urls and not url_pattern:
            raise McpError(
                code=-31003,
                message="At least one of CML_ALLOWED_URLS or CML_URL_PATTERN must be set when using HTTP transport to accept"
                " client-provided CML server URLs",
            )

        # Parse with Pydantic's AnyHttpUrl so matching uses the scheme/host/port only.
        # AnyHttpUrl.host ignores any userinfo component, so a spoofed host in the
        # userinfo (e.g. https://good.server@bad.server, whose real host is bad.server)
        # cannot bypass the allow list or pattern. AnyHttpUrl.port is always populated
        # with the scheme default (80/443) when not explicitly specified.
        try:
            target = url if isinstance(url, AnyHttpUrl) else _url_adapter.validate_python(str(url))
        except ValidationError:
            raise McpError(code=-31004, message=f"CML server URL '{url}' is malformed")
        if allowed_urls:
            if not any((target.scheme, target.host, target.port) == (a.scheme, a.host, a.port) for a in allowed_urls):
                raise McpError(code=-31003, message=f"CML server URL '{url}' is not in the list of allowed URLs")
        if url_pattern:
            # Match against a canonical origin (no userinfo, path, or query).
            canonical = f"{target.scheme}://{target.host}:{target.port}"
            # fullmatch, not match: a pattern without a trailing "$" must not accept suffix-extended hosts.
            if not re.fullmatch(url_pattern, canonical):
                raise McpError(code=-31004, message=f"CML server URL '{url}' does not match the required pattern")

    @staticmethod
    async def check_tool_enabled(tool_name: str, client: CMLClient) -> bool:
        """
        Check if a tool is enabled based on ACL configuration.
        ACL data is pre-validated at startup, so this method can trust the structure.
        """
        if acl_load_failed:
            return False
        if not acl_data:
            return True  # No ACLs defined, all tools enabled

        default_enabled = acl_data["default_enabled"]
        users = acl_data["users"]

        # Without a username (the owner of an API token could not be looked up) per-user rules cannot be applied.
        if users and not client.username:
            logger.warning("Denying tool %s: the CML username is unknown, so ACL rules cannot be applied", tool_name)
            return False

        if client.username in users:
            user_config = users[client.username]
            enabled_tools = user_config["enabled_tools"]
            disabled_tools = user_config["disabled_tools"]

            # Prefer allow list over block list.
            if enabled_tools is not None and tool_name in enabled_tools:
                return True
            if disabled_tools is not None and tool_name in disabled_tools:
                return False
            # Tool is in neither list
            if enabled_tools is not None:
                return False  # Not in allow list
            if disabled_tools is not None:
                return True  # Not in block list

        return default_enabled

    async def on_request(self, context: MiddlewareContext, call_next) -> Any:
        # Import here to avoid circular dependency
        from cml_mcp.tools.dependencies import (
            _pyats_auth_pass,
            _pyats_password,
            _pyats_username,
            _request_client,
            _request_id,
            _request_user_hash,
            cml_client_cache,
        )

        # Correlation id for every log line of this request, including rejections.
        _request_id.set(new_request_id())
        _request_user_hash.set("-")

        try:
            client_ip = get_http_request().client.host  # type: ignore[union-attr]
        except (RuntimeError, AttributeError):
            client_ip = "unknown"

        # Reset PyATS contextvars for this request
        _pyats_username.set(None)
        _pyats_password.set(None)
        _pyats_auth_pass.set(None)

        headers = get_http_headers(
            include={
                "x-cml-server-url",
                "x-cml-verify-ssl",
                "x-authorization",
                "x-pyats-authorization",
                "x-pyats-enable",
            }
        )
        cml_url = headers.get("x-cml-server-url")
        auth_header = headers.get("x-authorization")
        # Allow unauthenticated requests through for MCP protocol discovery
        # (initialize, tools/list). Actual tool calls are guarded in on_call_tool.
        if not cml_url and not settings.cml_url and not auth_header:
            logger.debug("No CML credentials provided; allowing request for MCP protocol discovery")
            _request_client.set(None)

            return await call_next(context)

        if not cml_url:
            if settings.cml_url:
                cml_url = str(settings.cml_url)
                client_provided_url = False
            else:
                logger.warning("Request rejected: missing X-CML-Server-URL header and no default CML_URL configured")
                raise McpError(code=-31002, message="Missing X-CML-Server-URL header and no default CML_URL configured")
        else:
            # Validate the server URL is allowed.
            CustomHttpRequestMiddleware._validate_url(cml_url, settings.cml_allowed_urls, settings.cml_url_pattern)
            client_provided_url = True
        # SSL verification can only be adjusted by clients that supply their own remote CML URL.
        # When falling back to the statically configured CML_URL, the server's CML_VERIFY_SSL
        # setting is authoritative and cannot be downgraded via the X-CML-Verify-SSL header.
        if client_provided_url:
            verify_ssl_header = headers.get("x-cml-verify-ssl", "").lower()
            verify_ssl = verify_ssl_header == "true"
        else:
            verify_ssl = settings.cml_verify_ssl

        if not auth_header or " " not in auth_header:
            # Fall back to default credentials from settings only when explicitly enabled via
            # CML_MCP_ALLOW_UNAUTHENTICATED. The fallback lets any client that can reach the
            # HTTP port act as the configured identity, so it is opt-in. It is further restricted
            # to the statically configured CML_URL: a request that supplies its own
            # X-CML-Server-URL must authenticate, so the configured credentials can never be
            # forwarded to (and harvested by) a client-chosen server, even an allow-listed one.
            if (
                settings.cml_mcp_allow_unauthenticated
                and not client_provided_url
                and ((settings.cml_username and settings.cml_password) or settings.cml_jwt)
            ):
                logger.debug("Using default CML credentials from settings (unauthenticated mode enabled)")
                if settings.cml_jwt:
                    username = None
                    password = None
                    jwt = settings.cml_jwt
                else:
                    username = settings.cml_username
                    password = settings.cml_password
                    jwt = None
            else:
                _enforce_auth_rate_limit(client_ip)
                logger.warning("Request rejected: missing or invalid X-Authorization header")
                audit("denied", reason="malformed_auth", client_ip=client_ip)
                raise McpError(code=-31002, message="Unauthorized: Missing or invalid X-Authorization header")
        else:
            parts = auth_header.split(None, 1)
            scheme = parts[0].lower() if parts else ""
            if len(parts) != 2 or scheme not in ("basic", "bearer"):
                _enforce_auth_rate_limit(client_ip)
                logger.warning("Request rejected: malformed X-Authorization header")
                audit("denied", reason="malformed_auth", client_ip=client_ip)
                raise McpError(
                    code=-31001, message="Invalid X-Authorization header format. Expected 'Basic <credentials>' or 'Bearer <token>'"
                )
            if scheme == "bearer":
                # API token (JWT) auth: use the token directly as the bearer, no login round trip.
                jwt = parts[1].strip()
                username = None
                password = None
                if not jwt:
                    _enforce_auth_rate_limit(client_ip)
                    logger.warning("Request rejected: empty Bearer token in X-Authorization header")
                    audit("denied", reason="malformed_auth", client_ip=client_ip)
                    raise McpError(code=-31001, message="Invalid X-Authorization header: Bearer token must not be empty")
            else:
                try:
                    decoded = base64.b64decode(parts[1]).decode("utf-8")
                    username, password = decoded.split(":", 1)
                except Exception:
                    _enforce_auth_rate_limit(client_ip)
                    logger.warning("Request rejected: failed to decode X-Authorization credentials")
                    audit("denied", reason="malformed_auth", client_ip=client_ip)
                    raise McpError(code=-31002, message="Failed to decode Basic authentication credentials")
                jwt = None
        pyats_header = headers.get("x-pyats-authorization")
        if pyats_header and " " in pyats_header:
            pyats_parts = pyats_header.split(None, 1)
            if len(pyats_parts) != 2 or pyats_parts[0].lower() != "basic":
                logger.warning("Request rejected: malformed X-PyATS-Authorization header")
                raise McpError(code=-31001, message="Invalid X-PyATS-Authorization header format. Expected 'Basic <credentials>'")
            try:
                pyats_decoded = base64.b64decode(pyats_parts[1]).decode("utf-8")
                pyats_username, pyats_password = pyats_decoded.split(":", 1)
                _pyats_username.set(pyats_username)
                _pyats_password.set(pyats_password)
            except Exception:
                logger.warning("Request rejected: failed to decode X-PyATS-Authorization credentials")
                raise McpError(code=-31002, message="Failed to decode Basic authentication credentials for PyATS")
            pyats_enable_header = headers.get("x-pyats-enable")
            if pyats_enable_header and " " in pyats_enable_header:
                pyats_enable_parts = pyats_enable_header.split(None, 1)
                if len(pyats_enable_parts) != 2 or pyats_enable_parts[0].lower() != "basic":
                    logger.warning("Request rejected: malformed X-PyATS-Enable header")
                    raise McpError(code=-31001, message="Invalid X-PyATS-Enable header format. Expected 'Basic <credentials>'")
                try:
                    pyats_enable_decoded = base64.b64decode(pyats_enable_parts[1]).decode("utf-8")
                    pyats_enable_password = pyats_enable_decoded
                    _pyats_auth_pass.set(pyats_enable_password)
                except Exception:
                    logger.warning("Request rejected: failed to decode X-PyATS-Enable credentials")
                    raise McpError(code=-31002, message="Failed to decode Basic authentication credentials for PyATS Enable")

        # Look for the user's client in the cache.
        # Hash the secret (password or token) so it never appears in log output or dict keys.
        cache_key_suffix = f"{cml_url}:{verify_ssl}"
        if jwt:
            client_cache_key = token_cache_key(jwt, cache_key_suffix)
        else:
            assert password is not None  # Every path above sets either a token or a username and password.
            pwd_hash = hashlib.sha256(password.encode()).hexdigest()
            client_cache_key = f"userpass:{username}:{pwd_hash}:{cache_key_suffix}"
        log_identifier = redact_key(client_cache_key)
        _request_user_hash.set(log_identifier)
        request_client = await cml_client_cache.get(client_cache_key)
        if not request_client:
            # Only a cache miss (a real new login) is charged; cached sessions are not throttled.
            _enforce_auth_rate_limit(client_ip, username=username)
            # Create a new client for this request.
            request_client = CMLClient(
                cml_url,
                username,
                password,
                jwt=jwt,
                transport="http",
                verify_ssl=verify_ssl,
            )
            try:
                await request_client.login()
            except Exception as e:
                await request_client.close()
                logger.warning("Authentication failed for %s: %s", log_identifier, e)
                audit("denied", reason="bad_credentials", client_ip=client_ip)
                raise McpError(code=-31002, message=f"Unauthorized: {str(e)}")

            request_client = await cml_client_cache.set(client_cache_key, request_client)

        # The lookup at login is best effort. ACLs need the username, so retry it here rather than deny a cached session forever.
        if acl_data and request_client.username is None:
            await request_client.resolve_identity_from_token()

        # Store the client in context variable for this request
        _request_client.set(request_client)
        try:
            result = await call_next(context)
            logger.debug("Request to %s completed successfully", cml_url)
            return result
        except Exception as request_error:
            # Log request processing errors for diagnostics
            logger.warning(
                "Request to %s failed: %s: %s",
                cml_url,
                type(request_error).__name__,
                request_error,
            )
            # If the client failed to re-authenticate mid-request, evict it from the
            # cache so the next request gets a fresh client rather than retrying a
            # broken entry on every call until the TTL expires.
            if request_client.needs_reauth:
                logger.debug(
                    "Evicting stale cache entry for %s after re-auth failure",
                    log_identifier,
                )
                await cml_client_cache.invalidate(client_cache_key)
            raise
        finally:
            # Clear the context var so it doesn't leak into any subsequent work
            # on the same task.  Do NOT close the client here — it lives in the cache.
            _request_client.set(None)

    async def on_list_tools(self, context: MiddlewareContext, call_next) -> Sequence[Tool]:
        # Import here to avoid circular dependency
        from cml_mcp.tools.dependencies import get_cml_client_dep

        result = await call_next(context)

        # If no client available (unauthenticated discovery), return all tools
        # so that skills registries can enumerate available capabilities (unless the ACL file failed to load).
        try:
            client = get_cml_client_dep()
        except RuntimeError:
            if acl_load_failed:
                logger.warning("ACL file failed to load; denying anonymous tools/list (failing closed)")
                return []
            logger.debug("No CML client available during tools/list; returning all tools without ACL filtering")
            return result

        filtered_tools = [tool for tool in result if await CustomHttpRequestMiddleware.check_tool_enabled(tool.name, client)]

        return filtered_tools

    @staticmethod
    async def _is_registered_tool(context: MiddlewareContext, tool_name: str) -> bool:
        """True when the server has a tool of that name; used to keep unknown client-chosen names out of metric labels."""
        try:
            return await context.fastmcp_context.fastmcp.get_tool(tool_name) is not None  # type: ignore[union-attr]
        except Exception:
            return False

    async def on_call_tool(self, context: MiddlewareContext, call_next) -> Any:
        # Import here to avoid circular dependency
        from cml_mcp.tools.dependencies import get_cml_client_dep

        tool_name = context.message.name
        resource_id = resource_id_from(getattr(context.message, "arguments", None))
        known_tool = await CustomHttpRequestMiddleware._is_registered_tool(context, tool_name)

        try:
            client = get_cml_client_dep()
        except RuntimeError:
            audit("denied", tool=tool_name, resource=resource_id, reason="unauthenticated", known_tool=known_tool)
            raise ToolError("CML credentials required. Provide X-CML-Server-URL and X-Authorization headers to call tools.")
        if not await CustomHttpRequestMiddleware.check_tool_enabled(tool_name, client):
            audit("denied", tool=tool_name, resource=resource_id, reason="acl", known_tool=known_tool)
            raise ToolError(f"Tool '{tool_name}' is disabled by server configuration")

        try:
            result = await call_next(context)
        except Exception:
            audit("failure", tool=tool_name, resource=resource_id, known_tool=known_tool)
            raise
        audit("success", tool=tool_name, resource=resource_id, known_tool=known_tool)
        return result
