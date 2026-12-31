# Copyright (c) 2025-2026  Cisco Systems, Inc.
# All rights reserved.

from typing import cast

import pytest
from fastmcp.exceptions import McpError
from pydantic import AnyHttpUrl, TypeAdapter

from cml_mcp.cml_client import CMLClient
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


class _FakeClient:
    def __init__(self, username: str | None) -> None:
        self.username = username


class TestAclFailClosed:
    """A configured-but-invalid ACL file must deny every tool, not fall back to 'no ACLs'."""

    def setup_method(self):
        import cml_mcp.tools.middleware as mw

        self._orig_acl_data = dict(mw.acl_data)
        self._orig_failed = mw.acl_load_failed

    def teardown_method(self):
        import cml_mcp.tools.middleware as mw

        mw.acl_data.clear()
        mw.acl_data.update(self._orig_acl_data)
        mw.acl_load_failed = self._orig_failed

    async def test_load_failure_denies_all_tools(self):
        import cml_mcp.tools.middleware as mw

        mw.acl_data.clear()
        mw.acl_load_failed = True
        assert await CustomHttpRequestMiddleware.check_tool_enabled("get_cml_labs", cast(CMLClient, _FakeClient("alice"))) is False

    async def test_no_acl_configured_allows_all_tools(self):
        import cml_mcp.tools.middleware as mw

        mw.acl_data.clear()
        mw.acl_load_failed = False
        assert await CustomHttpRequestMiddleware.check_tool_enabled("get_cml_labs", cast(CMLClient, _FakeClient("alice"))) is True

    async def test_unknown_username_is_denied_when_per_user_rules_exist(self):
        import cml_mcp.tools.middleware as mw

        mw.acl_load_failed = False
        mw.acl_data.clear()
        mw.acl_data.update({"default_enabled": True, "users": {"alice": {"enabled_tools": None, "disabled_tools": ["delete_cml_lab"]}}})
        assert await CustomHttpRequestMiddleware.check_tool_enabled("delete_cml_lab", cast(CMLClient, _FakeClient(None))) is False
        assert await CustomHttpRequestMiddleware.check_tool_enabled("delete_cml_lab", cast(CMLClient, _FakeClient("bob"))) is True


class TestLoadAclDataFailClosed:
    """load_acl_data() must fail closed on empty/invalid ACL files."""

    def setup_method(self):
        import cml_mcp.tools.middleware as mw

        self._orig_acl_data = dict(mw.acl_data)
        self._orig_failed = mw.acl_load_failed

    def teardown_method(self):
        import cml_mcp.tools.middleware as mw

        mw.acl_data.clear()
        mw.acl_data.update(self._orig_acl_data)
        mw.acl_load_failed = self._orig_failed

    def test_empty_file_fails_closed(self, tmp_path, monkeypatch):
        import cml_mcp.tools.middleware as mw
        from cml_mcp.settings import settings

        aclf = tmp_path / "acl.yaml"
        aclf.write_text("")
        monkeypatch.setattr(settings, "cml_mcp_transport", "http")
        monkeypatch.setattr(settings, "cml_mcp_acl_file", str(aclf))
        mw.acl_data.clear()
        mw.load_acl_data()
        assert mw.acl_load_failed is True

    def test_missing_file_fails_closed(self, tmp_path, monkeypatch):
        import cml_mcp.tools.middleware as mw
        from cml_mcp.settings import settings

        monkeypatch.setattr(settings, "cml_mcp_transport", "http")
        monkeypatch.setattr(settings, "cml_mcp_acl_file", str(tmp_path / "does-not-exist.yaml"))
        mw.acl_data.clear()
        mw.load_acl_data()
        assert mw.acl_load_failed is True

    def test_valid_file_loads_successfully(self, tmp_path, monkeypatch):
        import cml_mcp.tools.middleware as mw
        from cml_mcp.settings import settings

        aclf = tmp_path / "acl.yaml"
        aclf.write_text("default_enabled: true\nusers: {}\n")
        monkeypatch.setattr(settings, "cml_mcp_transport", "http")
        monkeypatch.setattr(settings, "cml_mcp_acl_file", str(aclf))
        mw.acl_data.clear()
        mw.load_acl_data()
        assert mw.acl_load_failed is False
        assert mw.acl_data["default_enabled"] is True

    def test_malformed_default_enabled_fails_closed_end_to_end(self, tmp_path, monkeypatch):
        """A malformed top-level field must invalidate the whole file via load_acl_data(),
        not just the lower-level _validate_acl_data() helper -- guards against a future
        regression where load_acl_data() stops propagating _validate_acl_data()'s None."""
        import cml_mcp.tools.middleware as mw
        from cml_mcp.settings import settings

        aclf = tmp_path / "acl.yaml"
        aclf.write_text("default_enabled: not-a-bool\nusers: {}\n")
        monkeypatch.setattr(settings, "cml_mcp_transport", "http")
        monkeypatch.setattr(settings, "cml_mcp_acl_file", str(aclf))
        mw.acl_data.clear()
        mw.load_acl_data()
        assert mw.acl_load_failed is True
        assert mw.acl_data == {}

    def test_malformed_users_fails_closed_end_to_end(self, tmp_path, monkeypatch):
        import cml_mcp.tools.middleware as mw
        from cml_mcp.settings import settings

        aclf = tmp_path / "acl.yaml"
        aclf.write_text("default_enabled: true\nusers: [not, a, mapping]\n")
        monkeypatch.setattr(settings, "cml_mcp_transport", "http")
        monkeypatch.setattr(settings, "cml_mcp_acl_file", str(aclf))
        mw.acl_data.clear()
        mw.load_acl_data()
        assert mw.acl_load_failed is True
        assert mw.acl_data == {}


class TestValidateAclDataFailsClosed:
    """Malformed top-level ACL fields must invalidate the whole file, not silently degrade to a permissive default."""

    def test_non_bool_default_enabled_is_invalid(self):
        from cml_mcp.tools.middleware import _validate_acl_data

        assert _validate_acl_data({"default_enabled": "false", "users": {}}) is None

    def test_non_dict_users_is_invalid(self):
        from cml_mcp.tools.middleware import _validate_acl_data

        assert _validate_acl_data({"default_enabled": True, "users": ["admin"]}) is None

    def test_well_formed_data_is_accepted(self):
        from cml_mcp.tools.middleware import _validate_acl_data

        result = _validate_acl_data({"default_enabled": False, "users": {"admin": {}}})
        assert result == {"default_enabled": False, "users": {"admin": {"enabled_tools": None, "disabled_tools": None}}}

    def test_malformed_single_user_is_denied_not_fatal(self):
        from cml_mcp.tools.middleware import _validate_acl_data

        result = _validate_acl_data(
            {"default_enabled": True, "users": {"admin": {}, "bad": ["not", "a", "dict"], "typo": {"disabled_tools": "x"}}}
        )
        assert result is not None
        assert "admin" in result["users"]
        # An empty allow list denies everything; skipping the user would give them the permissive default.
        assert result["users"]["bad"]["enabled_tools"] == []
        assert result["users"]["typo"]["enabled_tools"] == []
