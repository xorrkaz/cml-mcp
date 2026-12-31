# Copyright (c) 2025-2026  Cisco Systems, Inc.
# All rights reserved.

"""The tool list is loaded into the LLM's context up front, so its size is a feature."""

import json

from fastmcp.client import Client
from fastmcp.client.transports import FastMCPTransport

from cml_mcp.tools.compact import compact_input_schema, compact_output_schema

UUID = "90f84e38-a71c-4d57-8d90-00fa8a197385"
MAX_TOOL_LIST_SIZE = 150_000  # characters


async def test_tool_list_stays_small(main_mcp_client: Client[FastMCPTransport]):
    tools = [tool.model_dump(mode="json", by_alias=True, exclude_none=True) for tool in await main_mcp_client.list_tools()]
    sizes = sorted(((len(json.dumps(tool)), tool["name"]) for tool in tools), reverse=True)
    total = sum(size for size, _ in sizes)
    assert total < MAX_TOOL_LIST_SIZE, f"The tool list has {total} characters. Largest tools: {sizes[:5]}"
    assert f'"examples": ["{UUID}"]' not in json.dumps(tools)


def test_output_schema_keeps_structure_and_units():
    schema = {
        "type": "object",
        "additionalProperties": False,
        "x-fastmcp-wrap-result": True,
        "required": ["state", "pattern"],
        "properties": {
            "state": {"type": "string", "enum": ["on", "off"], "description": "The state.", "default": "on"},
            "ram": {"anyOf": [{"type": "integer", "minimum": 1}, {"type": "null"}], "default": None, "description": "RAM\n  in MB."},
            # Fields named like keywords are data, not noise.
            "pattern": {"type": "string", "pattern": "^a$", "examples": ["a"]},
            "description": {"type": "string", "maxLength": 5},
            "extra": {"type": "object", "additionalProperties": {"type": "string", "maxLength": 3}},
        },
    }
    assert compact_output_schema(schema) == {
        "type": "object",
        "x-fastmcp-wrap-result": True,
        "required": ["state", "pattern"],
        "properties": {
            "state": {"type": "string", "enum": ["on", "off"], "default": "on"},
            "ram": {"anyOf": [{"type": "integer"}, {"type": "null"}], "description": "RAM in MB."},
            "pattern": {"type": "string"},
            "description": {"type": "string"},
            "extra": {"type": "object", "additionalProperties": {"type": "string"}},
        },
    }


def test_input_schema_only_loses_example_uuids():
    name = {"type": "string", "maxLength": 5, "pattern": "^a", "examples": ["ab"], "description": "Name.", "default": "a"}
    schema = {
        "type": "object",
        "additionalProperties": False,
        "properties": {"lab_id": {"type": "string", "examples": [UUID], "description": "A UUID4"}, "name": name},
    }
    assert compact_input_schema(schema) == {
        "type": "object",
        "additionalProperties": False,
        "properties": {"lab_id": {"type": "string", "description": "A UUID4"}, "name": name},
    }
