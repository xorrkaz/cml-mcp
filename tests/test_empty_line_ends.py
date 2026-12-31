# Copyright (c) 2025-2026  Cisco Systems, Inc.
# All rights reserved.

"""CML stores a missing arrowhead as an empty string when it imports a lab. The tools must treat that as null."""

import copy
import json
import uuid

import pytest
import yaml
from fastmcp.client import Client
from fastmcp.client.transports import FastMCPTransport
from fastmcp.exceptions import ToolError

from cml_mcp.tools import dependencies

pytestmark = pytest.mark.mock_only

LAB_ID = str(uuid.uuid4())
LINE = {
    "type": "line",
    "border_color": "#0000FF",
    "border_style": "solid",
    "color": "#0000FF",
    "thickness": 2,
    "x1": 0.0,
    "y1": 0.0,
    "x2": 200.0,
    "y2": 0.0,
    "z_index": 1,
    "line_start": "arrow",
    "line_end": "arrow",
}
ENDS = [("line_start", "line_end"), ("line_end", "line_start")]


def _topology(**line_fields) -> dict:
    return {
        "lab": {"title": "Arrows", "version": "0.3.0"},
        "nodes": [],
        "links": [],
        "annotations": [{**LINE, **line_fields}],
    }


def _serve(monkeypatch, response):
    sent = []

    async def get(endpoint, **_):
        return copy.deepcopy(response)

    async def post(endpoint, data=None, **_):
        sent.append(data)
        return {"id": LAB_ID}

    monkeypatch.setattr(dependencies.cml_client, "get", get)
    monkeypatch.setattr(dependencies.cml_client, "post", post)
    return sent


@pytest.mark.parametrize("empty,other", ENDS)
async def test_annotations_with_an_empty_line_end_are_listed(main_mcp_client: Client[FastMCPTransport], monkeypatch, empty, other):
    _serve(monkeypatch, [{**LINE, "id": str(uuid.uuid4()), "border_style": "", empty: ""}])
    result = await main_mcp_client.call_tool("get_annotations_for_cml_lab", {"lab_id": LAB_ID})
    assert result.structured_content is not None
    (line,) = result.structured_content["result"]
    assert line[empty] is None
    assert line[other] == "arrow"


async def test_an_unknown_line_end_is_still_rejected(main_mcp_client: Client[FastMCPTransport], monkeypatch):
    sent = _serve(monkeypatch, [{**LINE, "id": str(uuid.uuid4()), "line_start": "star"}])
    with pytest.raises(ToolError, match="invalid response"):
        await main_mcp_client.call_tool("get_annotations_for_cml_lab", {"lab_id": LAB_ID})
    with pytest.raises(ToolError):
        await main_mcp_client.call_tool("create_full_lab_topology", {"topology": _topology(line_start="star")})
    assert not sent


@pytest.mark.parametrize("as_json", [False, True])
@pytest.mark.parametrize("empty,other", ENDS)
async def test_topology_with_an_empty_line_end_is_imported(main_mcp_client: Client[FastMCPTransport], monkeypatch, empty, other, as_json):
    sent = _serve(monkeypatch, None)
    topology = _topology(**{empty: ""})
    await main_mcp_client.call_tool("create_full_lab_topology", {"topology": json.dumps(topology) if as_json else topology})
    (line,) = sent[0]["annotations"]
    assert line.get(empty) is None
    assert line[other] == "arrow"


@pytest.mark.parametrize("empty,other", ENDS)
async def test_lab_with_an_empty_line_end_is_exported_and_cloned(main_mcp_client: Client[FastMCPTransport], monkeypatch, empty, other):
    sent = _serve(monkeypatch, yaml.dump(_topology(**{empty: "", "border_style": ""})).encode())
    result = await main_mcp_client.call_tool("download_lab_topology", {"lab_id": LAB_ID})
    (exported,) = yaml.safe_load(result.data)["annotations"]
    assert exported[empty] is None
    assert exported[other] == "arrow"

    await main_mcp_client.call_tool("clone_cml_lab", {"lab_id": LAB_ID})
    (cloned,) = sent[0]["annotations"]
    assert cloned.get(empty) is None
    assert cloned[other] == "arrow"
