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

import json
from enum import StrEnum
from ipaddress import IPv4Address
from typing import Annotated, Any

from pydantic import AnyHttpUrl, BeforeValidator, Field, IPvAnyAddress
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict


def _split_url_list(value: Any) -> Any:
    """Accept a comma-separated list (as documented) or a JSON array; an empty string is an empty list."""
    if not isinstance(value, str):
        return value
    if value.strip().startswith("["):
        return json.loads(value)
    return [item.strip() for item in value.split(",") if item.strip()]


# NoDecode stops pydantic-settings from requiring JSON before the validator runs.
UrlList = Annotated[list[AnyHttpUrl], NoDecode, BeforeValidator(_split_url_list)]


class TransportEnum(StrEnum):
    """Transport types supported by the MCP server."""

    HTTP = "http"
    STDIO = "stdio"


class Settings(BaseSettings):
    """Settings for the CML MCP server."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    cml_url: AnyHttpUrl | None = Field(default=None, description="URL of the Cisco Modeling Labs server")
    cml_username: str | None = Field(default=None, description="Username for CML server authentication")
    cml_password: str | None = Field(default=None, description="Password for CML server authentication")
    cml_jwt: str | None = Field(
        default=None,
        description=(
            "CML API token (JWT) used instead of CML_USERNAME/CML_PASSWORD. "
            "Mutually exclusive with CML_USERNAME/CML_PASSWORD. Set it in the MCP client/harness "
            "configuration; to rotate it, update the configuration and restart the server."
        ),
    )
    cml_verify_ssl: bool = Field(
        default=True,
        description="Whether to verify the CML server's SSL certificate",
    )
    cml_mcp_transport: TransportEnum = Field(
        default=TransportEnum.STDIO,
        description="Transport type for the MCP server",
    )
    cml_mcp_bind: IPvAnyAddress = Field(
        default_factory=lambda: IPv4Address("127.0.0.1"),
        description="IP address to bind the MCP server when transport is HTTP. Use 0.0.0.0 to accept remote clients.",
    )
    cml_mcp_port: int = Field(
        default=9000,
        description="Port to bind the MCP server when transport is HTTP",
    )
    cml_mcp_allowed_origins: UrlList = Field(
        default_factory=list,
        description=(
            "Browser origins (e.g. https://app.example.com) allowed to call the server when transport is HTTP. Loopback origins"
            " and requests without an Origin header (native MCP clients) are always accepted."
        ),
    )
    cml_allowed_urls: UrlList = Field(
        default_factory=list,
        description="List of allowed CML server URLs when transport is HTTP.  Empty list allows any URL.",
    )
    cml_url_pattern: str | None = Field(
        default=None,
        description=(
            "Regex the canonical 'scheme://host:port' origin must fully match when transport is HTTP"
            " (e.g., '^https://cml\\.example\\.com:443$')."
        ),
    )
    cml_mcp_acl_file: str | None = Field(
        default=None,
        description="Path to a YAML file specifying access control lists for various MCP capabilities (only used in HTTP transport mode).",
    )
    cml_mcp_allow_unauthenticated: bool = Field(
        default=False,
        description=(
            "HTTP transport only. When True, requests that omit X-Authorization fall back to CML_USERNAME/CML_PASSWORD"
            " from the server environment. The fallback applies only to the statically configured CML_URL; requests"
            " that supply their own X-CML-Server-URL never receive these credentials, so the configured identity"
            " cannot be exfiltrated to a client-chosen server. This lets any client that can reach the port act as"
            " that identity. Only enable for trusted single-tenant deployments."
        ),
    )
    cml_session_ttl: int = Field(
        default=3600,
        description="Idle time in seconds before a cached CML client session expires (only applicable in HTTP transport mode).",
    )
    cml_pcap_max_size_bytes: int = Field(
        default=67108864, description="Maximum PCAP size in bytes that get_packet_capture_data will return (64 MiB)"
    )


def validate_stdio_auth(cml_url: AnyHttpUrl | str | None, cml_username: str | None, cml_password: str | None, cml_jwt: str | None) -> None:
    """Validate the stdio-transport auth configuration, raising ValueError on any conflict.

    Extracted from the module-level startup check so the mutual-exclusion rules between
    CML_JWT and CML_USERNAME/CML_PASSWORD can be unit-tested without re-importing the module.
    """
    if not cml_url:
        raise ValueError("CML_URL must be set when using stdio transport")
    has_userpass = bool(cml_username or cml_password)
    has_jwt = bool(cml_jwt)
    if has_userpass and has_jwt:
        raise ValueError(
            "CML_JWT cannot be combined with CML_USERNAME/CML_PASSWORD. Configure exactly one authentication method for stdio transport."
        )
    if not has_userpass and not has_jwt:
        raise ValueError("Either CML_JWT, or both CML_USERNAME and CML_PASSWORD, must be set when using stdio transport")
    if has_userpass and not (cml_username and cml_password):
        raise ValueError("CML_USERNAME and CML_PASSWORD must both be set together when not using CML_JWT")


settings = Settings()
if settings.cml_mcp_transport == TransportEnum.STDIO:
    validate_stdio_auth(settings.cml_url, settings.cml_username, settings.cml_password, settings.cml_jwt)
