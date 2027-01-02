# Copyright (c) 2025-2026  Cisco Systems, Inc.
# All rights reserved.

from unittest.mock import AsyncMock, MagicMock

import httpx2
import pytest
from fastmcp.client import Client
from fastmcp.client.transports import FastMCPTransport
from fastmcp.exceptions import ToolError

from cml_mcp.tools import dependencies
from cml_mcp.tools.cli import _send_cli_command_native

LAB_ID = "90f84e38-a71c-4d57-8d90-00fa8a197385"
NODE_ID = "11111111-1111-4111-8111-111111111111"


def _client() -> MagicMock:
    client = MagicMock()
    client.get = AsyncMock(return_value=[{"label": "R1", "id": NODE_ID}])
    client.post = AsyncMock(return_value="ok")
    return client


async def test_native_cli_posts_multiline_commands_once():
    client = _client()
    assert await _send_cli_command_native(client, LAB_ID, "R1", "interface Gi0/1\n\nno shutdown", True, 1) == "ok"
    client.post.assert_awaited_once_with(
        f"/labs/{LAB_ID}/nodes/{NODE_ID}/cli",
        data={"config_command": True, "command": "interface Gi0/1\nno shutdown", "serial_port": 1, "timeout": 300},
        timeout=310,
    )


@pytest.mark.parametrize("label,commands,match", [("R1", "\n \n", "No CLI command"), ("R2", "show version", "No node with label")])
async def test_native_cli_errors(label, commands, match):
    client = _client()
    with pytest.raises(ToolError, match=match):
        await _send_cli_command_native(client, LAB_ID, label, commands, False, 0)
    client.post.assert_not_awaited()


async def test_native_cli_404_explains_cml_version():
    client = _client()
    client.post = AsyncMock(side_effect=httpx2.HTTPStatusError("nf", request=MagicMock(), response=MagicMock(status_code=404)))
    with pytest.raises(ToolError, match="CML 2.11"):
        await _send_cli_command_native(client, LAB_ID, "R1", "show version", False, 0)


@pytest.mark.mock_only
@pytest.mark.parametrize("tool", ["send_cli_command", "send_cli_config_command"])
async def test_gateway_timeout_warns_against_a_retry(main_mcp_client: Client[FastMCPTransport], monkeypatch, tool):
    client = _client()
    client._native_cli = True
    client.post.side_effect = httpx2.HTTPStatusError("slow", request=MagicMock(), response=MagicMock(status_code=504, text="nginx"))
    monkeypatch.setattr(dependencies, "cml_client", client)
    with pytest.raises(
        ToolError, match="HTTP 504.*Do not retry it.*about 5 minutes.*get_console_log.*answer it in the CML console"
    ) as exc_info:
        await main_mcp_client.call_tool(tool, {"lab_id": LAB_ID, "label": "R1", "commands": "clear ip ospf process"})
    assert "nginx" not in str(exc_info.value)
    client.post.assert_awaited_once()


@pytest.mark.parametrize(
    "version,expected", [("2.11.0+build.4", True), ("2.12.1", True), ("2.10.1+build.21", False), ("2.9.1+build.7", False)]
)
async def test_supports_native_cli_by_version(version, expected):
    from cml_mcp.tools.cli import _supports_native_cli

    client = MagicMock(spec=["get"])
    client.get = AsyncMock(return_value={"version": version})
    assert await _supports_native_cli(client) is expected
    await _supports_native_cli(client)
    client.get.assert_awaited_once()  # cached after the first answer


async def test_unreachable_console_server_fails_fast():
    from cml_mcp.tools.cli import _check_console_server_reachable

    conn = MagicMock(ip="127.0.0.1", port=1)  # nothing listens on port 1
    pylab = MagicMock()
    pylab._testbed.devices = {"terminal_server": MagicMock(connections=MagicMock(cli=conn))}
    with pytest.raises(ToolError, match="Cannot reach the CML console server"):
        _check_console_server_reachable(pylab)


@pytest.mark.mock_only
@pytest.mark.parametrize("tool", ["send_cli_command", "send_cli_config_command"])
@pytest.mark.parametrize(
    "response,expected",
    [
        ("12:00", "12:00"),
        ({"show clock": "12:00", "show ver": "17"}, "Command: show clock\nOutput:\n12:00\nCommand: show ver\nOutput:\n17\n"),
        (
            {"show clock": ["12:00", "12:01"], "show ver": "17"},
            "Command: show clock\nOutput:\n12:00\nCommand: show clock\nOutput:\n12:01\nCommand: show ver\nOutput:\n17\n",
        ),
        (["12:00", "12:01"], "12:00\n12:01"),
        ({}, ""),
        (None, ""),
    ],
)
async def test_every_cli_response_shape_reaches_the_client_as_text(
    main_mcp_client: Client[FastMCPTransport], monkeypatch, tool, response, expected
):
    # Called through an MCP client, because it is the output schema check that used to reject multi-command results.
    client = _client()
    client._native_cli = True
    monkeypatch.setattr(dependencies, "cml_client", client)
    client.post.return_value = response
    result = await main_mcp_client.call_tool(tool, {"lab_id": LAB_ID, "label": "R1", "commands": "show clock\nshow ver"})
    assert result.data == expected
