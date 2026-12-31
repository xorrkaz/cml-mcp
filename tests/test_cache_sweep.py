# Copyright (c) 2025-2026  Cisco Systems, Inc.
# All rights reserved.

import asyncio
import time
from typing import cast

from cml_mcp.cml_client import CMLClient
from cml_mcp.tools.cache import CacheEntry, ThreadSafeCache


class _Client:
    def __init__(self, raise_on_close: bool = False) -> None:
        self.closed = False
        self._raise_on_close = raise_on_close

    async def close(self) -> None:
        self.closed = True
        if self._raise_on_close:
            raise RuntimeError("close failed")


async def test_sweep_evicts_and_closes_only_expired_entries():
    cache = ThreadSafeCache(ttl=100)
    fresh, stale = _Client(), _Client()
    cache._cache["fresh"] = CacheEntry(value=cast(CMLClient, fresh))
    cache._cache["stale"] = CacheEntry(value=cast(CMLClient, stale), timestamp=time.time() - 1000)

    await cache._sweep_once()

    assert "stale" not in cache._cache and stale.closed
    assert "fresh" in cache._cache and not fresh.closed


async def test_failing_close_does_not_abort_the_sweep():
    cache = ThreadSafeCache(ttl=100)
    bad, good = _Client(raise_on_close=True), _Client()
    cache._cache["bad"] = CacheEntry(value=cast(CMLClient, bad), timestamp=time.time() - 1000)
    cache._cache["good"] = CacheEntry(value=cast(CMLClient, good), timestamp=time.time() - 1000)

    await cache._sweep_once()

    assert cache._cache == {} and good.closed


async def test_background_sweeper_starts_on_first_access_and_evicts():
    cache = ThreadSafeCache(ttl=100, sweep_interval=0.01)
    stale = _Client()
    cache._cache["stale"] = CacheEntry(value=cast(CMLClient, stale), timestamp=time.time() - 1000)

    assert await cache.get("other") is None  # first access starts the sweeper
    await asyncio.sleep(0.1)

    assert stale.closed and cache._cache == {}
    assert cache._sweep_task is not None
    cache._sweep_task.cancel()
