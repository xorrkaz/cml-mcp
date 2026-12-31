# Copyright (c) 2025-2026  Cisco Systems, Inc.
# All rights reserved.

"""Bounded waits, bounded results and concurrent lab listing, as an MCP client sees them."""

import asyncio
import json
import uuid
from typing import Any

import httpx2
import pytest
from fastmcp.client import Client
from fastmcp.client.transports import FastMCPTransport
from fastmcp.exceptions import ToolError

from cml_mcp.cml_client import ResponseTooLargeError
from cml_mcp.tools import convergence, dependencies
from cml_mcp.tools.pcap import DEFAULT_PCAP_MAX_BYTES
from tests.conftest import MOCKS_DIR

pytestmark = pytest.mark.mock_only

LAB_ID = str(uuid.uuid4())
OTHER_ID = str(uuid.uuid4())
LAB = json.loads((MOCKS_DIR / "get_cml_lab_by_title.json").read_text())
PACKET = json.loads((MOCKS_DIR / "get_captured_packet_overview.json").read_text())[0]


def _answer(monkeypatch, method: str, func) -> None:
    monkeypatch.setattr(dependencies.cml_client, method, func, raising=False)


def _structured(result: Any) -> dict[str, Any]:
    return result.structured_content


def _text(result: Any) -> list[str]:
    return [block.text for block in result.content]


@pytest.mark.parametrize("tool,args", [("start_cml_lab", {}), ("start_cml_node", {"node_id": OTHER_ID})])
async def test_wait_reports_progress_and_finishes(main_mcp_client: Client[FastMCPTransport], monkeypatch, tool, args):
    monkeypatch.setattr(convergence, "POLL_INTERVAL", 0.01)
    answers = iter([False, False, True])
    seen = []

    async def get(endpoint, **_):
        assert endpoint.endswith("/check_if_converged")
        return next(answers)

    async def on_progress(progress, total, message):
        seen.append((progress, total))

    _answer(monkeypatch, "get", get)
    result = await main_mcp_client.call_tool(tool, {"lab_id": LAB_ID, "wait_for_convergence": True, **args}, progress_handler=on_progress)
    assert result.data is True
    assert [total for _, total in seen] == [600, 600]
    assert seen[0][0] < seen[1][0]


@pytest.mark.parametrize("tool,args", [("start_cml_lab", {}), ("start_cml_node", {"node_id": OTHER_ID})])
async def test_wait_gives_up_after_the_timeout(main_mcp_client: Client[FastMCPTransport], monkeypatch, tool, args):
    async def get(endpoint, **_):
        return False

    _answer(monkeypatch, "get", get)
    with pytest.raises(ToolError, match="still booting after 1 seconds.*do not start it again"):
        await asyncio.wait_for(
            main_mcp_client.call_tool(tool, {"lab_id": LAB_ID, "wait_for_convergence": True, "wait_timeout": 1, **args}), 5
        )


async def test_labs_are_fetched_concurrently_in_order_and_paged(main_mcp_client: Client[FastMCPTransport], monkeypatch):
    ids = [str(uuid.uuid4()) for _ in range(30)]
    active = peak = 0

    async def get(endpoint, params=None, **_):
        nonlocal active, peak
        if endpoint == "/labs":
            return ids
        active += 1
        peak = max(peak, active)
        await asyncio.sleep(0.01)
        active -= 1
        lab_id = endpoint.rsplit("/", 1)[1]
        if lab_id == ids[0]:  # Deleted after it was listed.
            response = httpx2.Response(404, request=httpx2.Request("GET", "http://cml"))
            raise httpx2.HTTPStatusError("gone", request=response.request, response=response)
        return {**LAB, "id": lab_id, "lab_title": f"lab {ids.index(lab_id)}"}

    _answer(monkeypatch, "get", get)
    everything = await main_mcp_client.call_tool("get_cml_labs", {})
    assert [lab["id"] for lab in _structured(everything)["result"]] == ids[1:]
    assert len(everything.content) == 1  # No note when nothing is left out.
    assert 1 < peak <= 10

    result = await main_mcp_client.call_tool("get_cml_labs", {"limit": 5, "offset": 10})
    assert [lab["id"] for lab in _structured(result)["result"]] == ids[11:16]
    assert len(result.data) == 5
    assert _text(result)[1] == "Showing labs 11-15 of 29. Call again with offset=15 for more."

    found = await main_mcp_client.call_tool("get_cml_lab_by_title", {"title": "lab 7"})
    assert _structured(found)["id"] == ids[7]


async def test_packet_overview_is_paged(main_mcp_client: Client[FastMCPTransport], monkeypatch):
    async def get(endpoint, **_):
        return "key" if endpoint.endswith("/key") else [{**PACKET, "no": str(n)} for n in range(1, 251)]

    _answer(monkeypatch, "get", get)
    args = {"lab_id": LAB_ID, "link_id": OTHER_ID}
    first = await main_mcp_client.call_tool("get_captured_packet_overview", args)
    assert len(_structured(first)["result"]) == 200
    assert json.loads(_text(first)[0]) == _structured(first)["result"]
    assert "offset=200" in _text(first)[1]

    last = await main_mcp_client.call_tool("get_captured_packet_overview", {**args, "offset": 200})
    assert [p["no"] for p in _structured(last)["result"]][::49] == ["201", "250"]
    assert _text(last)[1] == "Showing packets 201-250 of 250."

    beyond = await main_mcp_client.call_tool("get_captured_packet_overview", {**args, "offset": 999})
    assert _structured(beyond)["result"] == []
    assert "only 250" in _text(beyond)[1]


async def test_console_log_returns_the_most_recent_entries(main_mcp_client: Client[FastMCPTransport], monkeypatch):
    async def get(endpoint, **_):
        return "\r\n".join(f"|{n}|line {n}" for n in range(300))

    _answer(monkeypatch, "get", get)
    args = {"lab_id": LAB_ID, "node_id": OTHER_ID}
    result = await main_mcp_client.call_tool("get_console_log", args)
    entries = _structured(result)["result"]
    assert (len(entries), entries[0]["time"], entries[-1]["time"]) == (200, 100, 299)
    assert "last 200 of 300" in _text(result)[1]

    everything = await main_mcp_client.call_tool("get_console_log", {**args, "max_entries": 300})
    assert len(_structured(everything)["result"]) == 300
    assert len(everything.content) == 1


@pytest.mark.parametrize(
    "requested,expected_cap,message",
    [
        ({}, DEFAULT_PCAP_MAX_BYTES, "raise max_bytes"),
        ({"max_bytes": 5000}, 5000, "raise max_bytes"),
        ({"max_bytes": 10**12}, 64 * 1024 * 1024, "CML_PCAP_MAX_SIZE_BYTES"),
    ],
)
async def test_pcap_download_is_capped(main_mcp_client: Client[FastMCPTransport], monkeypatch, requested, expected_cap, message):
    caps = []

    async def get_binary_capped(endpoint, max_bytes):
        caps.append(max_bytes)
        raise ResponseTooLargeError(None, max_bytes)

    _answer(monkeypatch, "get_binary_capped", get_binary_capped)
    with pytest.raises(ToolError, match=message):
        await main_mcp_client.call_tool("get_packet_capture_data", {"lab_id": LAB_ID, "link_id": OTHER_ID, **requested})
    assert caps == [expected_cap]
