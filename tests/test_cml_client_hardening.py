# Copyright (c) 2025-2026  Cisco Systems, Inc.
# All rights reserved.

import pytest

from cml_mcp.cml_client import _validate_host


@pytest.mark.parametrize("host", ["https://cml.example.com", "http://10.0.0.1:8443"])
def test_validate_host_accepts_absolute_http_urls(host):
    assert _validate_host(host) == host


@pytest.mark.parametrize("host", ["cml.example.com", "ftp://cml.example.com", "https://", ""])
def test_validate_host_rejects_everything_else(host):
    with pytest.raises(ValueError):
        _validate_host(host)
