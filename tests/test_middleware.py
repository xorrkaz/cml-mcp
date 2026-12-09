# Copyright (c) 2025-2026  Cisco Systems, Inc.
# All rights reserved.

import pytest
from fastmcp.exceptions import McpError
from pydantic import AnyHttpUrl, TypeAdapter

from cml_mcp.tools.middleware import CustomHttpRequestMiddleware

_url_adapter = TypeAdapter(AnyHttpUrl)


def _allowed(*urls: str) -> list[AnyHttpUrl]:
    return [_url_adapter.validate_python(u) for u in urls]


class TestValidateUrlPattern:
    """CML_URL_PATTERN is matched with re.fullmatch against the canonical scheme://host:port origin."""

    def test_rejects_suffix_extended_hostname(self):
        with pytest.raises(McpError):
            CustomHttpRequestMiddleware._validate_url("https://cml.example.com.attacker.tld", [], r"^https://cml\.example\.com")

    def test_accepts_exact_origin(self):
        CustomHttpRequestMiddleware._validate_url("https://cml.example.com", [], r"^https://cml\.example\.com:443$")

    def test_rejects_userinfo_prefixed_host(self):
        with pytest.raises(McpError):
            CustomHttpRequestMiddleware._validate_url("https://cml.example.com@attacker.tld", [], r"^https://cml\.example\.com$")


class TestValidateUrlUserinfo:
    """URLs containing @ userinfo must never let the userinfo host escape scrutiny."""

    def test_userinfo_host_rejected_by_allow_list(self):
        allowed = _allowed("https://cml.example.com")
        with pytest.raises(McpError):
            CustomHttpRequestMiddleware._validate_url("https://cml.example.com@attacker.tld", allowed, None)

    def test_userinfo_host_rejected_by_pattern(self):
        pattern = r"^https://cml\.example\.com$"
        with pytest.raises(McpError):
            CustomHttpRequestMiddleware._validate_url("https://trusted.example.com@attacker.tld", [], pattern)


class TestValidateUrlAllowList:
    """Allow-list comparisons should be resilient to cosmetic differences."""

    def test_trailing_slash_is_ignored(self):
        allowed = _allowed("https://cml.example.com")
        # Should not raise even though the incoming URL has a trailing slash.
        CustomHttpRequestMiddleware._validate_url("https://cml.example.com/", allowed, None)

    def test_host_comparison_is_case_insensitive(self):
        allowed = _allowed("https://cml.example.com")
        # Should not raise even though the incoming URL's host differs in case.
        CustomHttpRequestMiddleware._validate_url("https://CML.EXAMPLE.COM", allowed, None)

    def test_scheme_case_is_not_used_to_bypass_allow_list(self):
        allowed = _allowed("https://cml.example.com")
        with pytest.raises(McpError):
            CustomHttpRequestMiddleware._validate_url("http://cml.example.com", allowed, None)

    def test_unlisted_host_rejected(self):
        allowed = _allowed("https://cml.example.com")
        with pytest.raises(McpError):
            CustomHttpRequestMiddleware._validate_url("https://attacker.tld", allowed, None)

    def test_missing_allow_list_and_pattern_rejected(self):
        with pytest.raises(McpError):
            CustomHttpRequestMiddleware._validate_url("https://cml.example.com", [], None)

    def test_malformed_url_rejected(self):
        allowed = _allowed("https://cml.example.com")
        with pytest.raises(McpError):
            CustomHttpRequestMiddleware._validate_url("not-a-url", allowed, None)
