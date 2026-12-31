# Copyright (c) 2025-2026  Cisco Systems, Inc.
# All rights reserved.

"""What clients learn about the server before calling a tool."""

import re
from importlib.metadata import version

from fastmcp.client import Client
from fastmcp.client.transports import FastMCPTransport

from cml_mcp.server import SERVER_INSTRUCTIONS, server_mcp


def test_server_reports_its_own_version():
    assert server_mcp.version == version("cml-mcp")


async def test_instructions_are_sent_and_only_name_real_tools(main_mcp_client: Client[FastMCPTransport]):
    assert server_mcp.instructions == SERVER_INSTRUCTIONS
    tools = {tool.name for tool in await main_mcp_client.list_tools()}
    mentioned = set(re.findall(r"\b[a-z]+(?:_[a-z]+)+\b", SERVER_INSTRUCTIONS))
    assert mentioned and mentioned <= tools


async def test_every_parameter_has_a_top_level_description():
    missing = [
        f"{tool.name}.{name}"
        for tool in await server_mcp.list_tools()
        for name, schema in tool.parameters["properties"].items()
        if not schema.get("description")
    ]
    assert missing == []
