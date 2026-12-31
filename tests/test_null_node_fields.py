# Copyright (c) 2025-2026  Cisco Systems, Inc.
# All rights reserved.

"""CML can store null in node fields that its own schema declares as non-nullable. That must not make the lab unreadable."""

import copy
import json
import uuid

import pytest
import yaml
from fastmcp.client import Client
from fastmcp.client.transports import FastMCPTransport
from fastmcp.exceptions import ToolError

from cml_mcp.tools import dependencies
from tests.conftest import MOCKS_DIR

pytestmark = pytest.mark.mock_only

LAB_ID = str(uuid.uuid4())
NODES = json.loads((MOCKS_DIR / "get_nodes_for_cml_lab.json").read_text())
TOPOLOGY = {
    "lab": {"title": "Nulls", "version": "0.3.0"},
    "nodes": [
        {"id": "n0", "label": "R1", "node_definition": "iol-xe", "x": 0, "y": 0, "hide_links": None, "tags": None, "interfaces": []},
        {"id": "n1", "label": "R2", "node_definition": "iol-xe", "x": 200, "y": 0, "hide_links": True, "interfaces": []},
    ],
    "links": [],
}


def _serve(monkeypatch, response):
    async def get(endpoint, **_):
        return copy.deepcopy(response)

    monkeypatch.setattr(dependencies.cml_client, "get", get)


async def test_nodes_with_null_fields_are_listed(main_mcp_client: Client[FastMCPTransport], monkeypatch):
    nodes = copy.deepcopy(NODES)
    nodes[0].update(hide_links=None, tags=None, parameters=None)
    _serve(monkeypatch, nodes)
    result = await main_mcp_client.call_tool("get_nodes_for_cml_lab", {"lab_id": LAB_ID})
    assert result.structured_content is not None
    listed = result.structured_content["result"]
    assert [n["id"] for n in listed] == [n["id"] for n in NODES]
    assert not {"hide_links", "tags", "parameters"} & set(listed[0])  # Not set, rather than a made-up value.
    assert listed[0]["label"] == NODES[0]["label"]
    assert listed[1]["hide_links"] == NODES[1]["hide_links"]


@pytest.mark.parametrize("change", [{"id": None}, {"hide_links": "maybe"}])
async def test_other_invalid_nodes_are_still_rejected(main_mcp_client: Client[FastMCPTransport], monkeypatch, change):
    _serve(monkeypatch, [{**NODES[0], **change}])
    with pytest.raises(ToolError, match="invalid response"):
        await main_mcp_client.call_tool("get_nodes_for_cml_lab", {"lab_id": LAB_ID})


@pytest.mark.parametrize("tool", ["clone_cml_lab", "create_full_lab_topology"])
async def test_topology_with_null_node_fields_is_imported(main_mcp_client: Client[FastMCPTransport], monkeypatch, tool):
    sent = []

    async def post(endpoint, data=None, **_):
        sent.append(data)
        return {"id": LAB_ID}

    _serve(monkeypatch, yaml.dump(TOPOLOGY).encode())
    monkeypatch.setattr(dependencies.cml_client, "post", post)
    await main_mcp_client.call_tool(tool, {"lab_id": LAB_ID} if tool == "clone_cml_lab" else {"topology": TOPOLOGY})
    first, second = sent[0]["nodes"]
    assert "hide_links" not in first and "tags" not in first
    assert second["hide_links"] is True
