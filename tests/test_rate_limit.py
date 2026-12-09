# Copyright (c) 2025-2026  Cisco Systems, Inc.
# All rights reserved.

import pytest
from fastmcp.exceptions import McpError


class TestRateLimiter:
    def test_allows_up_to_max_attempts_then_blocks(self):
        from cml_mcp.tools.middleware import _SlidingWindowRateLimiter

        limiter = _SlidingWindowRateLimiter(max_attempts=3, window_seconds=60)
        assert limiter.allow("1.2.3.4") is True
        assert limiter.allow("1.2.3.4") is True
        assert limiter.allow("1.2.3.4") is True
        assert limiter.allow("1.2.3.4") is False

    def test_separate_keys_do_not_share_budget(self):
        from cml_mcp.tools.middleware import _SlidingWindowRateLimiter

        limiter = _SlidingWindowRateLimiter(max_attempts=1, window_seconds=60)
        assert limiter.allow("1.2.3.4") is True
        assert limiter.allow("5.6.7.8") is True

    def test_window_expiry_resets_budget(self):
        import time

        from cml_mcp.tools.middleware import _SlidingWindowRateLimiter

        limiter = _SlidingWindowRateLimiter(max_attempts=1, window_seconds=0)
        assert limiter.allow("1.2.3.4") is True
        time.sleep(0.01)
        # A window of 0 seconds means any elapsed time immediately expires the prior hit.
        assert limiter.allow("1.2.3.4") is True

    def test_expired_buckets_are_swept_to_bound_memory(self):
        from cml_mcp.tools.middleware import _SlidingWindowRateLimiter

        # window_seconds=0 expires every hit, so distinct one-shot keys must not grow _hits without bound.
        limiter = _SlidingWindowRateLimiter(max_attempts=1, window_seconds=0)
        limiter._sweep_threshold = 10
        for i in range(200):
            assert limiter.allow(f"key-{i}") is True
        assert len(limiter._hits) <= limiter._sweep_threshold

    def test_active_keys_survive_sweep(self):
        from cml_mcp.tools.middleware import _SlidingWindowRateLimiter

        # A large window keeps hits live; the sweep must not drop keys that are still within window.
        limiter = _SlidingWindowRateLimiter(max_attempts=5, window_seconds=3600)
        limiter._sweep_threshold = 10
        for i in range(50):
            limiter.allow(f"key-{i}")
        assert len(limiter._hits) == 50


def test_enforce_auth_rate_limit_blocks_after_budget(monkeypatch):
    import cml_mcp.tools.middleware as mw

    monkeypatch.setattr(mw, "_ip_rate_limiter", mw._SlidingWindowRateLimiter(2, 60))
    mw._enforce_auth_rate_limit("1.2.3.4")
    mw._enforce_auth_rate_limit("1.2.3.4")
    with pytest.raises(McpError):
        mw._enforce_auth_rate_limit("1.2.3.4")


def test_enforce_auth_rate_limit_is_per_username(monkeypatch):
    import cml_mcp.tools.middleware as mw

    monkeypatch.setattr(mw, "_ip_rate_limiter", mw._SlidingWindowRateLimiter(100, 60))
    monkeypatch.setattr(mw, "_user_rate_limiter", mw._SlidingWindowRateLimiter(1, 60))
    mw._enforce_auth_rate_limit("1.2.3.4", username="alice")
    mw._enforce_auth_rate_limit("1.2.3.4", username="bob")
    with pytest.raises(McpError):
        mw._enforce_auth_rate_limit("5.6.7.8", username="alice")
