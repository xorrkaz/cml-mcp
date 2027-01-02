"""
CML MCP Server Tests

These tests can run in two modes:
1. Mock mode (default): Uses mock data from tests/mocks/ directory
   - Set USE_MOCKS=true or leave unset
   - Fast, no CML server required
   - Tests basic functionality and data flow

2. Live mode: Tests against a real CML server
   - Set USE_MOCKS=false
   - Requires CML_URL, CML_USERNAME, CML_PASSWORD environment variables
   - Tests full integration with actual CML API

Usage:
  # Run with mocks (default)
  pytest tests/test_cml_mcp.py

  # Run against live server
  USE_MOCKS=false pytest tests/test_cml_mcp.py

  # Run only tests that work with mocks
  pytest -m "not live_only" tests/test_cml_mcp.py

  # Run only tests that require live server
  pytest -m live_only tests/test_cml_mcp.py
"""

import copy
import json
from collections.abc import AsyncGenerator
from pathlib import Path
from typing import Any
from unittest.mock import AsyncMock, Mock
from uuid import uuid4

import httpx2
import pytest
import yaml
from fastmcp.client import Client
from fastmcp.client.client import CallToolResult
from fastmcp.client.transports import FastMCPTransport
from fastmcp.exceptions import ToolError
from inline_snapshot import snapshot  # , outsource
from mcp.types import TextContent

from cml_mcp.cml.simple_webserver.schemas.annotations import (
    EllipseAnnotationResponse,
    LineAnnotationResponse,
    RectangleAnnotationResponse,
    TextAnnotationResponse,
)
from cml_mcp.cml.simple_webserver.schemas.common import UUID4Type
from cml_mcp.cml.simple_webserver.schemas.groups import GroupResponse
from cml_mcp.cml.simple_webserver.schemas.image_definitions import ImageDefinition
from cml_mcp.cml.simple_webserver.schemas.labs import Lab
from cml_mcp.cml.simple_webserver.schemas.links import LinkResponse
from cml_mcp.cml.simple_webserver.schemas.node_definitions import NodeDefinition
from cml_mcp.cml.simple_webserver.schemas.nodes import Node
from cml_mcp.cml.simple_webserver.schemas.pcap import PCAPItem, PCAPStatusResponse
from cml_mcp.cml.simple_webserver.schemas.system import SystemHealth, SystemInformation, SystemStats
from cml_mcp.cml.simple_webserver.schemas.topologies import Topology
from cml_mcp.cml.simple_webserver.schemas.users import UserResponse
from cml_mcp.tools import pcap, system
from cml_mcp.types import SimplifiedInterfaceResponse, SimplifiedLab, SuperSimplifiedNodeDefinitionResponse
from tests.conftest import COMMON_TEST_LAB_TITLE


def _to_model(obj, cls):
    """Coerce a dict or dataclass to a Pydantic model instance."""
    import dataclasses

    if isinstance(obj, cls):
        return obj
    if isinstance(obj, dict):
        return cls(**obj)
    if dataclasses.is_dataclass(obj) and not isinstance(obj, type):
        return cls(**dataclasses.asdict(obj))
    return cls.model_validate(obj, from_attributes=True)


def _structured(result: CallToolResult) -> dict[str, Any]:
    """The structured content of a tool result, which must be present."""
    assert result.structured_content is not None
    return result.structured_content


async def test_list_tools(main_mcp_client: Client[FastMCPTransport]):
    list_tools = await main_mcp_client.list_tools()

    assert len(list_tools) == snapshot(63)


async def test_get_cml_labs(main_mcp_client: Client[FastMCPTransport], created_lab: UUID4Type):
    result = await main_mcp_client.call_tool(name="get_cml_labs", arguments={})
    # outsource(result.data, ".json")

    assert isinstance(result.data, list)
    assert len(result.data) > 0
    for lab in result.data:
        if isinstance(lab, dict):
            lab = SimplifiedLab(**lab)
        elif not isinstance(lab, SimplifiedLab):
            lab = SimplifiedLab.model_validate(lab, from_attributes=True)
        assert isinstance(lab, SimplifiedLab)


async def test_get_cml_users(main_mcp_client: Client[FastMCPTransport]):
    result = await main_mcp_client.call_tool(name="get_cml_users", arguments={})
    # outsource(result.data, ".json")

    assert isinstance(result.data, list)
    assert len(result.data) > 0
    for user in result.data:
        if isinstance(user, dict):
            user = UserResponse(**user)
        elif not isinstance(user, UserResponse):
            user = UserResponse.model_validate(user, from_attributes=True)
        assert isinstance(user, UserResponse)


@pytest.mark.live_only
async def test_user_mgmt(main_mcp_client: Client[FastMCPTransport]):
    result = await main_mcp_client.call_tool(
        name="create_cml_user",
        arguments={"username": "mcp_test_user", "password": "TestPassword123!"},
    )
    assert isinstance(result.content, list)
    assert len(result.content) > 0
    assert isinstance(result.content[0], TextContent)
    user_id = str(result.content[0].text)
    del_result = await main_mcp_client.call_tool(name="delete_cml_user", arguments={"user_id": user_id, "confirm": True})
    assert del_result.data is True

    result = await main_mcp_client.call_tool(
        name="create_cml_user",
        arguments={"username": "mcp_test_user2", "password": "TestPassword123!"},
    )
    assert isinstance(result.content, list)
    assert len(result.content) > 0
    assert isinstance(result.content[0], TextContent)
    user_id = str(result.content[0].text)
    del_result = await main_mcp_client.call_tool(name="delete_cml_user", arguments={"user_id": user_id, "confirm": True})
    assert del_result.data is True


async def test_get_cml_groups(main_mcp_client: Client[FastMCPTransport]):
    # set-up: create group
    _ = await main_mcp_client.call_tool(
        name="create_cml_group",
        arguments={"name": "mcp_test_group", "description": "Test group created by MCP tests"},
    )
    # skip asserts as there should be separate test for this specific call

    result = await main_mcp_client.call_tool(name="get_cml_groups", arguments={})
    # outsource(result.data, ".json")

    assert isinstance(result.data, list)
    assert len(result.data) > 0
    group = None
    for group in result.data:
        if isinstance(group, dict):
            group = GroupResponse(**group)
        elif not isinstance(group, GroupResponse):
            group = GroupResponse.model_validate(group, from_attributes=True)
        assert isinstance(group, GroupResponse)

    # clean-up
    assert group is not None
    _ = await main_mcp_client.call_tool(name="delete_cml_group", arguments={"group_id": group.id, "confirm": True})


@pytest.mark.live_only
async def test_group_mgmt(main_mcp_client: Client[FastMCPTransport]):
    result = await main_mcp_client.call_tool(
        name="create_cml_group",
        arguments={"name": "mcp_test_group", "description": "Test group created by MCP tests"},
    )
    assert isinstance(result.content, list)
    assert len(result.content) > 0
    assert isinstance(result.content[0], TextContent)
    group_id = str(result.content[0].text)
    del_result = await main_mcp_client.call_tool(name="delete_cml_group", arguments={"group_id": group_id, "confirm": True})
    assert del_result.data is True

    result = await main_mcp_client.call_tool(
        name="create_cml_group",
        arguments={"name": "mcp_test_group2", "description": "Test group created by MCP tests"},
    )
    assert isinstance(result.content, list)
    assert len(result.content) > 0
    assert isinstance(result.content[0], TextContent)
    group_id = str(result.content[0].text)
    del_result = await main_mcp_client.call_tool(name="delete_cml_group", arguments={"group_id": group_id, "confirm": True})
    assert del_result.data is True


async def test_get_cml_information(main_mcp_client: Client[FastMCPTransport]):
    result = await main_mcp_client.call_tool(name="get_cml_information", arguments={})
    # outsource(result.structured_content, ".json")

    SystemInformation(**_structured(result))  # raises if the response does not match the schema


async def test_get_cml_status(main_mcp_client: Client[FastMCPTransport]):
    result = await main_mcp_client.call_tool(name="get_cml_status", arguments={})
    # outsource(result.structured_content, ".json")

    SystemHealth(**_structured(result))  # raises if the response does not match the schema


async def test_get_cml_statistics(main_mcp_client: Client[FastMCPTransport]):
    result = await main_mcp_client.call_tool(name="get_cml_statistics", arguments={})
    # outsource(result.structured_content, ".json")

    SystemStats(**_structured(result))  # raises if the response does not match the schema


async def test_get_cml_licensing_details(main_mcp_client: Client[FastMCPTransport]):
    result = await main_mcp_client.call_tool(name="get_cml_licensing_details", arguments={})
    # outsource(result.structured_content, ".json")

    assert isinstance(result.structured_content, dict)


@pytest.mark.filterwarnings("error:Pydantic serializer warnings:UserWarning")
async def test_node_defs(main_mcp_client: Client[FastMCPTransport]):
    result = await main_mcp_client.call_tool(name="get_cml_node_definitions", arguments={})
    # outsource(result.data, ".json")

    assert isinstance(result.data, list)
    assert len(result.data) > 0
    for i, node_def in enumerate(result.data):
        if isinstance(node_def, dict):
            node_def = SuperSimplifiedNodeDefinitionResponse(**node_def)
        elif not isinstance(node_def, SuperSimplifiedNodeDefinitionResponse):
            node_def = SuperSimplifiedNodeDefinitionResponse.model_validate(node_def, from_attributes=True)
        assert isinstance(node_def, SuperSimplifiedNodeDefinitionResponse)
        nd_result = await main_mcp_client.call_tool(name="get_node_definition_detail", arguments={"definition_id": node_def.id})
        if i == 0:
            pass
            # outsource(nd_result.structured_content, ".json")
        NodeDefinition(**_structured(nd_result))  # raises if the response does not match the schema


@pytest.mark.mock_only
async def test_get_annotations_for_cml_lab(main_mcp_client: Client[FastMCPTransport]):
    """
    Test retrieving annotations for a CML lab.
    This test only works in mock mode using get_annotations_for_cml_lab.json.
    For live annotation testing, see test_add_annotation_to_cml_lab.
    """
    # Get labs to extract a lab_id (in mock mode, this returns mock data)
    labs_result = await main_mcp_client.call_tool(name="get_cml_labs", arguments={})
    assert isinstance(labs_result.data, list)
    assert len(labs_result.data) > 0

    # Use the first lab's ID
    lab = labs_result.data[0]
    if isinstance(lab, dict):
        lab = SimplifiedLab(**lab)
    lab_id = lab.id

    # Retrieve all annotations for the lab
    ann_result = await main_mcp_client.call_tool(
        name="get_annotations_for_cml_lab",
        arguments={"lab_id": lab_id},
    )
    assert isinstance(ann_result.data, list)
    # In mock mode, we expect 4 annotations from the mock file
    assert len(ann_result.data) == snapshot(4)
    # outsource(ann_result.data, ".json")

    # Validate each annotation type
    annotation_types = {"ellipse", "line", "rectangle", "text"}
    found_types = set()

    for annotation in ann_result.data:
        # FastMCP returns union types as a generated dataclass-like Root object;
        # coerce to dict for type-tag dispatch.
        if not isinstance(annotation, dict):
            annotation = vars(annotation) if hasattr(annotation, "__dict__") else dict(annotation)
        if isinstance(annotation, dict):
            ann_type = annotation.get("type")
            found_types.add(ann_type)

            # Validate the structure based on type
            if ann_type == "ellipse":
                annotation = EllipseAnnotationResponse(**annotation)
                assert annotation.type == "ellipse"
                assert annotation.x1 == snapshot(150.0)
                assert annotation.y1 == snapshot(150.0)
                assert annotation.rotation == snapshot(15)
                assert annotation.border_style == "dashed"
            elif ann_type == "line":
                annotation = LineAnnotationResponse(**annotation)
                assert annotation.type == "line"
                assert annotation.line_start == snapshot("arrow")
                assert annotation.line_end == snapshot("circle")
                assert annotation.border_style == "solid"
            elif ann_type == "rectangle":
                annotation = RectangleAnnotationResponse(**annotation)
                assert annotation.type == "rectangle"
                assert annotation.border_radius == snapshot(10)
                assert annotation.border_style == "solid"
            elif ann_type == "text":
                annotation = TextAnnotationResponse(**annotation)
                assert annotation.type == "text"
                assert annotation.text_content == snapshot("This is a test annotation")
                assert annotation.text_bold is True
                assert annotation.text_italic is False
                assert annotation.border_style == "dotted"
            else:
                pytest.fail(f"Unknown annotation type: {ann_type}")

    # Verify all annotation types are present in mock data
    assert found_types == annotation_types, f"Expected {annotation_types}, but found {found_types}"


@pytest.mark.mock_only
async def test_packet_capture_operations(main_mcp_client: Client[FastMCPTransport]):
    """
    Test packet capture operations in mock mode.
    This test only works in mock mode using packet capture mock files.
    For live packet capture testing, see test_connect_two_nodes.
    """
    # Get labs to extract a lab_id (in mock mode, this returns mock data)
    labs_result = await main_mcp_client.call_tool(name="get_cml_labs", arguments={})
    assert isinstance(labs_result.data, list)
    assert len(labs_result.data) > 0

    # Use the first lab's ID
    lab = labs_result.data[0]
    if isinstance(lab, dict):
        lab = SimplifiedLab(**lab)
    lab_id = lab.id

    # Get links for the lab
    links_result = await main_mcp_client.call_tool(
        name="get_all_links_for_lab",
        arguments={"lab_id": lab_id},
    )
    assert isinstance(links_result.data, list)
    assert len(links_result.data) > 0
    link = links_result.data[0]
    if isinstance(link, dict):
        link = LinkResponse(**link)
    link_id = link.id

    # Start packet capture
    capture_result = await main_mcp_client.call_tool(
        name="start_packet_capture",
        arguments={
            "lab_id": lab_id,
            "link_id": link_id,
            "maxpackets": 100,
            "bpfilter": "icmp",
        },
    )
    assert capture_result.data is True

    # Check packet capture status
    pcap_status = await main_mcp_client.call_tool(
        name="check_packet_capture_status",
        arguments={
            "lab_id": lab_id,
            "link_id": link_id,
        },
    )
    pcap_status_model = PCAPStatusResponse(**_structured(pcap_status))
    assert pcap_status_model.packetscaptured == snapshot(8)
    assert pcap_status_model.config.maxpackets == snapshot(100)
    assert pcap_status_model.config.bpfilter == snapshot("icmp")

    # Stop packet capture
    stop_result = await main_mcp_client.call_tool(
        name="stop_packet_capture",
        arguments={
            "lab_id": lab_id,
            "link_id": link_id,
        },
    )
    assert stop_result.data is True

    # Get packet overview
    packet_overview = await main_mcp_client.call_tool(
        name="get_captured_packet_overview",
        arguments={
            "lab_id": lab_id,
            "link_id": link_id,
        },
    )
    assert isinstance(packet_overview.data, list)
    assert len(packet_overview.data) > 0

    # Verify packet structure
    found_icmp = False
    for item in packet_overview.data:
        if isinstance(item, dict):
            item = PCAPItem(**item)
        elif not isinstance(item, PCAPItem):
            item = PCAPItem.model_validate(item, from_attributes=True)
        assert isinstance(item, PCAPItem)
        if item.protocol.lower() == "icmp":
            found_icmp = True
    assert found_icmp is True


def _record_puts(monkeypatch) -> list[str]:
    """Capture PUT endpoints issued by the mock CML client."""
    from cml_mcp.tools import dependencies

    calls: list[str] = []

    async def fake_put(endpoint: str, data: dict | None = None):
        calls.append(endpoint)

    monkeypatch.setattr(dependencies.cml_client, "put", fake_put)
    return calls


def _mock_link_details() -> dict:
    return json.loads((Path(__file__).parent / "mocks" / "get_link_details.json").read_text())


@pytest.mark.mock_only
@pytest.mark.parametrize("tool_name, action", [("connect_cml_link", "start"), ("disconnect_cml_link", "stop")])
async def test_link_interface_state(main_mcp_client: Client[FastMCPTransport], monkeypatch, tool_name: str, action: str):
    """connect/disconnect_cml_link must act on both endpoint interfaces, not on the link itself."""
    link = _mock_link_details()
    lab_id = link["lab_id"]
    calls = _record_puts(monkeypatch)

    result = await main_mcp_client.call_tool(name=tool_name, arguments={"lab_id": lab_id, "link_id": link["id"]})

    assert result.data is True
    assert calls == [
        f"/labs/{lab_id}/interfaces/{link['interface_a']}/state/{action}",
        f"/labs/{lab_id}/interfaces/{link['interface_b']}/state/{action}",
    ]


@pytest.mark.mock_only
async def test_disconnect_cml_link_requires_started(main_mcp_client: Client[FastMCPTransport], monkeypatch):
    from cml_mcp.tools import dependencies

    link = _mock_link_details() | {"state": "STOPPED"}
    calls = _record_puts(monkeypatch)

    async def fake_get(endpoint: str, params: dict | None = None, is_binary: bool = False):
        return link

    monkeypatch.setattr(dependencies.cml_client, "get", fake_get)

    result = await main_mcp_client.call_tool(
        name="disconnect_cml_link",
        arguments={"lab_id": link["lab_id"], "link_id": link["id"]},
        raise_on_error=False,
    )

    assert result.is_error is True
    assert isinstance(result.content[0], TextContent)
    assert "must be started" in result.content[0].text
    assert calls == []


@pytest.mark.live_only
async def test_empty_lab_mgmt(main_mcp_client: Client[FastMCPTransport], created_lab: UUID4Type):
    lab_id = created_lab
    # Fetch the lab details
    lab_result = await main_mcp_client.call_tool(name="get_cml_lab_by_title", arguments={"title": str(COMMON_TEST_LAB_TITLE)})

    # outsource(lab_result.structured_content, ".json")
    lab_result_model = Lab(**_structured(lab_result))
    assert lab_result_model.id == lab_id


@pytest.mark.live_only
async def test_modify_cml_lab(main_mcp_client: Client[FastMCPTransport], created_lab: UUID4Type):
    lab_id = created_lab
    new_title = "MCP Modified Lab Title"
    mod_result = await main_mcp_client.call_tool(name="modify_cml_lab", arguments={"lab_id": lab_id, "title": str(new_title)})

    assert mod_result.data is True


# TODO: verify topology yaml to avoid Pydantic errors
@pytest.mark.live_only
async def test_full_cml_topology(main_mcp_client: Client[FastMCPTransport]):
    topo = Path(__file__).parent.joinpath("input_data/IOL_OSPF_Lab.yaml")
    with topo.open("r") as f:
        topo_data = Topology(**(yaml.safe_load(f)))
    result = await main_mcp_client.call_tool(name="create_full_lab_topology", arguments={"topology": topo_data})
    assert isinstance(result.content, list)
    assert len(result.content) > 0
    assert isinstance(result.content[0], TextContent)
    lab_id = str(result.content[0].text)

    # Clean up - delete the lab
    del_result = await main_mcp_client.call_tool(name="delete_cml_lab", arguments={"lab_id": lab_id, "confirm": True})
    assert del_result.data is True


@pytest.mark.live_only
async def test_intf_management(main_mcp_client: Client[FastMCPTransport], created_lab: UUID4Type):
    lab_id = created_lab

    node_result = await main_mcp_client.call_tool(
        name="add_node_to_cml_lab",
        arguments={
            "lab_id": lab_id,
            "node_definition": "iol-xe",
            "label": "MCP Test Node",
            "x": 100,
            "y": 100,
            "configuration": "hostname MCP-Test-Node\n!end\n",
        },
    )
    assert isinstance(node_result.content, list)
    assert len(node_result.content) > 0
    assert isinstance(node_result.content[0], TextContent)
    node_id = str(node_result.content[0].text)

    iface_result = await main_mcp_client.call_tool(
        name="add_interface_to_node",
        arguments={"lab_id": lab_id, "node": node_id},
    )
    assert isinstance(iface_result.content, list)
    assert len(iface_result.content) > 0
    assert isinstance(iface_result.content[0], TextContent)
    _ = str(iface_result.content[0].text)

    intf_result = await main_mcp_client.call_tool(
        name="get_interfaces_for_node",
        arguments={"lab_id": lab_id, "node_id": node_id},
    )
    assert isinstance(intf_result.data, list)
    assert len(intf_result.data) == snapshot(6)
    # outsource(intf_result.data, ".json")
    for intf in intf_result.data:
        intf = _to_model(intf, SimplifiedInterfaceResponse)
        assert isinstance(intf, SimplifiedInterfaceResponse)


@pytest.mark.live_only
async def test_add_annotation_to_cml_lab(main_mcp_client: Client[FastMCPTransport], created_lab: UUID4Type):
    lab_id = created_lab

    ellipse_result = await main_mcp_client.call_tool(
        name="add_ellipse_annotation",
        arguments={
            "lab_id": lab_id,
            "x1": 150,
            "y1": 150,
            "x2": 200,
            "y2": 200,
            "border_color": "#FF0000",
            "thickness": 2,
            "border_style": "dashed",
            "rotation": 15,
            "color": "#00FF00",
            "z_index": 1,
        },
    )
    assert isinstance(ellipse_result.content, list)
    assert len(ellipse_result.content) > 0
    assert isinstance(ellipse_result.content[0], TextContent)
    _ = str(ellipse_result.content[0].text)

    line_result = await main_mcp_client.call_tool(
        name="add_line_annotation",
        arguments={
            "lab_id": lab_id,
            "x1": 100,
            "y1": 100,
            "x2": 200,
            "y2": 200,
            "color": "#0000FF",
            "z_index": 2,
            "thickness": 3,
            "border_style": "solid",
            "border_color": "#0000FF",
            "line_start": "arrow",
            "line_end": "circle",
        },
    )
    assert isinstance(line_result.content, list)
    assert len(line_result.content) > 0
    assert isinstance(line_result.content[0], TextContent)
    _ = str(line_result.content[0].text)

    rectangle_result = await main_mcp_client.call_tool(
        name="add_rectangle_annotation",
        arguments={
            "lab_id": lab_id,
            "x1": 200,
            "y1": 200,
            "x2": 350,
            "y2": 275,
            "border_color": "#FFFF00",
            "thickness": 4,
            "border_style": "solid",
            "color": "#FF00FF",
            "z_index": 3,
            "border_radius": 10,
            "rotation": 0,
        },
    )
    assert isinstance(rectangle_result.content, list)
    assert len(rectangle_result.content) > 0
    assert isinstance(rectangle_result.content[0], TextContent)
    _ = str(rectangle_result.content[0].text)

    text_result = await main_mcp_client.call_tool(
        name="add_text_annotation",
        arguments={
            "lab_id": lab_id,
            "x1": 250,
            "y1": 250,
            "text_content": "This is a test annotation",
            "color": "#00FFFF",
            "rotation": 0,
            "z_index": 4,
            "text_bold": True,
            "text_italic": False,
            "text_font": "Arial",
            "text_size": 14,
            "text_unit": "px",
            "thickness": 1,
            "border_style": "dotted",
            "border_color": "#000000",
        },
    )
    assert isinstance(text_result.content, list)
    assert len(text_result.content) > 0
    assert isinstance(text_result.content[0], TextContent)
    _ = str(text_result.content[0].text)
    assert isinstance(text_result.content, list)
    assert len(text_result.content) > 0
    assert isinstance(text_result.content[0], TextContent)
    _ = str(text_result.content[0].text)

    # Retrieve all annotations for the lab
    ann_result = await main_mcp_client.call_tool(
        name="get_annotations_for_cml_lab",
        arguments={"lab_id": lab_id},
    )
    assert isinstance(ann_result.data, list)
    assert len(ann_result.data) == snapshot(4)
    # outsource(ann_result.data, ".json")
    for annotation in ann_result.data:
        if isinstance(annotation, dict):
            ann_type = annotation.get("type")
            if ann_type == "ellipse":
                annotation = EllipseAnnotationResponse(**annotation)
            elif ann_type == "line":
                annotation = LineAnnotationResponse(**annotation)
            elif ann_type == "rectangle":
                annotation = RectangleAnnotationResponse(**annotation)
            elif ann_type == "text":
                annotation = TextAnnotationResponse(**annotation)
            else:
                pytest.fail(f"Unexpected annotation type {ann_type!r}")
            assert annotation.type in {"ellipse", "line", "rectangle", "text"}


def _line_annotation_payload(border_style: str) -> dict:
    return {
        "type": "line",
        "border_color": "#000000",
        "border_style": border_style,
        "color": "#ffffff",
        "thickness": 1,
        "x1": -9000,
        "y1": -9000,
        "x2": -8900,
        "y2": -8900,
        "z_index": 9999,
        "line_start": "arrow",
        "line_end": "arrow",
    }


@pytest.mark.live_only
async def test_cml_api_rejects_canonical_border_style_direct(live_cml_api_client, created_lab: UUID4Type):
    """CML REST API rejects dashed without legacy wire conversion."""
    await live_cml_api_client.check_authentication()
    url = f"{live_cml_api_client.api_base}/labs/{created_lab}/annotations"
    resp = await live_cml_api_client.client.post(
        url,
        json=_line_annotation_payload("dashed"),
    )
    version = (await live_cml_api_client.get("/system_information"))["version"]
    major_minor = tuple(int(x) for x in version.split("+")[0].split(".")[:2])
    # CML 2.11 accepts the canonical names itself; older releases only know the legacy wire values.
    assert resp.status_code == (200 if major_minor >= (2, 11) else 400), resp.text


@pytest.mark.live_only
async def test_mcp_accepts_canonical_border_style_alias(
    main_mcp_client: Client[FastMCPTransport],
    created_lab: UUID4Type,
):
    """MCP tools accept dashed and return canonical border_style to callers."""
    add_result = await main_mcp_client.call_tool(
        name="add_line_annotation",
        arguments={
            "lab_id": created_lab,
            "x1": -9000,
            "y1": -9000,
            "x2": -8900,
            "y2": -8900,
            "border_color": "#000000",
            "border_style": "dashed",
            "color": "#ffffff",
            "thickness": 1,
            "z_index": 9999,
            "line_start": "arrow",
            "line_end": "arrow",
        },
    )
    assert isinstance(add_result.content, list)
    assert len(add_result.content) > 0
    assert isinstance(add_result.content[0], TextContent)
    annotation_id = str(add_result.content[0].text)

    list_result = await main_mcp_client.call_tool(
        name="get_annotations_for_cml_lab",
        arguments={"lab_id": created_lab},
    )
    matching = []
    for ann in list_result.data:
        if not isinstance(ann, dict):
            ann = vars(ann) if hasattr(ann, "__dict__") else dict(ann)
        if ann.get("id") == str(annotation_id) or ann.get("id") == annotation_id:
            matching.append(ann)
    assert matching, "Created annotation not returned by get_annotations_for_cml_lab"
    assert matching[0]["border_style"] == "dashed"


@pytest.mark.live_only
async def test_connect_two_nodes(main_mcp_client: Client[FastMCPTransport], created_lab: UUID4Type):
    lab_id = created_lab

    node1_result = await main_mcp_client.call_tool(
        name="add_node_to_cml_lab",
        arguments={
            "lab_id": lab_id,
            "node_definition": "iol-xe",
            "label": "MCP Test Node 1",
            "x": 100,
            "y": 100,
            "configuration": "hostname MCP-Test-Node-1\ninterface Ethernet0/0\nip address 192.0.2.1 255.255.255.0\nno shut\n!end\n",
        },
    )
    assert isinstance(node1_result.content, list)
    assert len(node1_result.content) > 0
    assert isinstance(node1_result.content[0], TextContent)
    node1_id = str(node1_result.content[0].text)

    node2_result = await main_mcp_client.call_tool(
        name="add_node_to_cml_lab",
        arguments={
            "lab_id": lab_id,
            "node_definition": "iol-xe",
            "label": "MCP Test Node 2",
            "x": 300,
            "y": 100,
            "configuration": "hostname MCP-Test-Node-2\ninterface Ethernet0/0\nip address 192.0.2.2 255.255.255.0\nno shut\n!end\n",
        },
    )
    assert isinstance(node2_result.content, list)
    assert len(node2_result.content) > 0
    assert isinstance(node2_result.content[0], TextContent)
    node2_id = str(node2_result.content[0].text)

    intf1_result = await main_mcp_client.call_tool(name="get_interfaces_for_node", arguments={"lab_id": lab_id, "node_id": node1_id})
    intf2_result = await main_mcp_client.call_tool(name="get_interfaces_for_node", arguments={"lab_id": lab_id, "node_id": node2_id})
    assert isinstance(intf1_result.data, list)
    assert isinstance(intf2_result.data, list)
    assert len(intf1_result.data) > 1  # Interface index 0 is a loopback and cannot be connected.
    assert len(intf2_result.data) > 1  # Interface index 0 is a loopback and cannot be connected.

    # Interface index 0 is a loopback and cannot be connected.
    link_result = await main_mcp_client.call_tool(
        name="connect_two_nodes",
        arguments={
            "lab_id": lab_id,
            "src_int": _to_model(intf1_result.data[1], SimplifiedInterfaceResponse).id,
            "dst_int": _to_model(intf2_result.data[1], SimplifiedInterfaceResponse).id,
        },
    )
    assert isinstance(link_result.content, list)
    assert len(link_result.content) > 0
    assert isinstance(link_result.content[0], TextContent)
    _ = str(link_result.content[0].text)

    link_result = await main_mcp_client.call_tool(
        name="get_all_links_for_lab",
        arguments={"lab_id": lab_id},
    )
    assert isinstance(link_result.data, list)
    assert len(link_result.data) == snapshot(1)
    # outsource(link_result.data, ".json")
    for link in link_result.data:
        link = _to_model(link, LinkResponse)
        assert isinstance(link, LinkResponse)

    _ = await main_mcp_client.call_tool(
        name="start_cml_lab",
        arguments={"lab_id": lab_id, "wait_for_convergence": True},
    )

    capture_result = await main_mcp_client.call_tool(
        name="start_packet_capture",
        arguments={
            "lab_id": lab_id,
            "link_id": _to_model(link_result.data[0], LinkResponse).id,
            "maxpackets": 100,  # we don't need 100, but we don't want it to stop too early either
            "bpfilter": "icmp",
        },
    )
    assert capture_result.data is True

    _ = await main_mcp_client.call_tool(
        name="send_cli_command",
        arguments={"lab_id": lab_id, "label": "MCP Test Node 1", "commands": "ping 192.0.2.2"},
    )

    _ = await main_mcp_client.call_tool(
        name="send_cli_config_command",
        arguments={
            "lab_id": lab_id,
            "label": "MCP Test Node 1",
            "commands": "interface Ethernet0/0\ndescription set-by-send_cli_config_command",
        },
    )

    show_result = await main_mcp_client.call_tool(
        name="send_cli_command",
        arguments={"lab_id": lab_id, "label": "MCP Test Node 1", "commands": "show running-config interface Ethernet0/0"},
    )
    assert isinstance(show_result.data, str)
    assert "set-by-send_cli_config_command" in show_result.data

    pcap_status = await main_mcp_client.call_tool(
        name="check_packet_capture_status",
        arguments={
            "lab_id": lab_id,
            "link_id": _to_model(link_result.data[0], LinkResponse).id,
        },
    )
    # outsource(pcap_status.structured_content, ".json")
    pcap_status_model = PCAPStatusResponse(**_structured(pcap_status))
    assert (
        pcap_status_model.packetscaptured is not None and pcap_status_model.packetscaptured >= 5
    )  # should be at least 5 packets from the ping

    stop_result = await main_mcp_client.call_tool(
        name="stop_packet_capture",
        arguments={
            "lab_id": lab_id,
            "link_id": _to_model(link_result.data[0], LinkResponse).id,
        },
    )
    assert stop_result.data is True

    packet_overview = await main_mcp_client.call_tool(
        name="get_captured_packet_overview",
        arguments={
            "lab_id": lab_id,
            "link_id": _to_model(link_result.data[0], LinkResponse).id,
        },
    )
    # outsource(packet_overview.data, ".json")
    assert isinstance(packet_overview.data, list)
    assert len(packet_overview.data) >= 5
    found_icmp = False
    for item in packet_overview.data:
        item = _to_model(item, PCAPItem)
        assert isinstance(item, PCAPItem)
        if item.protocol.lower().startswith("icmp"):
            found_icmp = True
    assert found_icmp is True

    cond_result = await main_mcp_client.call_tool(
        name="apply_link_conditioning",
        arguments={
            "lab_id": lab_id,
            "link_id": _to_model(link_result.data[0], LinkResponse).id,
            "enabled": True,
            "bandwidth": 1000,
            "latency": 50,
            "loss": 0.1,
        },
    )
    assert cond_result.data is True

    for tool_name in ("disconnect_cml_link", "connect_cml_link"):
        state_result = await main_mcp_client.call_tool(
            name=tool_name,
            arguments={"lab_id": lab_id, "link_id": _to_model(link_result.data[0], LinkResponse).id},
        )
        assert state_result.data is True


@pytest.mark.mock_only
async def test_capture_status_does_not_expose_unexpected_upstream_field(
    main_mcp_client: Client[FastMCPTransport], monkeypatch: pytest.MonkeyPatch
):
    status = json.loads((Path(__file__).parent / "mocks" / "check_packet_capture_status.json").read_text())
    status["config"]["internal_diagnostics"] = "upstream-private-marker"
    client = Mock(get=AsyncMock(return_value=status))
    monkeypatch.setattr(pcap, "get_cml_client_dep", lambda: client)

    lab_id = "b803fc78-610d-4bf0-8444-d91851c593f5"
    link_id = "a20b6466-e014-46bd-8993-e2b7ac7257e3"
    result = await main_mcp_client.call_tool("check_packet_capture_status", {"lab_id": lab_id, "link_id": link_id}, raise_on_error=False)

    client.get.assert_awaited_once_with(f"/labs/{lab_id}/links/{link_id}/capture/status")
    assert result.is_error
    assert result.structured_content is None
    assert result.content and all(isinstance(block, TextContent) for block in result.content)
    text = "\n".join(block.text for block in result.content if isinstance(block, TextContent))
    assert "internal_diagnostics" not in text
    assert "upstream-private-marker" not in text
    assert text == "CML returned an invalid response."


@pytest.mark.mock_only
async def test_system_information_does_not_expose_invalid_upstream_value(
    main_mcp_client: Client[FastMCPTransport], monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
):
    info = json.loads((Path(__file__).parent / "mocks" / "get_cml_info.json").read_text())
    info["ready"] = "upstream-private-marker"
    client = Mock(get=AsyncMock(return_value=info))
    monkeypatch.setattr(system, "get_cml_client_dep", lambda: client)

    result = await main_mcp_client.call_tool("get_cml_information", {}, raise_on_error=False)

    client.get.assert_awaited_once_with("/system_information")
    assert result.is_error
    assert result.structured_content is None
    assert [block.text for block in result.content if isinstance(block, TextContent)] == ["CML returned an invalid response."]
    assert "Invalid CML response for get_cml_information: ready (bool_parsing)" in caplog.text
    assert "upstream-private-marker" not in caplog.text


@pytest.mark.mock_only
@pytest.mark.filterwarnings("error:Pydantic serializer warnings:UserWarning")
async def test_get_nodes_for_cml_lab_mock(main_mcp_client: Client[FastMCPTransport], created_lab: UUID4Type):
    tool = next(tool for tool in await main_mcp_client.list_tools() if tool.name == "get_nodes_for_cml_lab")
    assert tool.output_schema is not None
    assert tool.output_schema["properties"]["result"]["items"]["properties"]["label"]["type"] == "string"

    result = await main_mcp_client.call_tool(name=tool.name, arguments={"lab_id": created_lab})
    nodes = _structured(result)["result"]
    assert nodes[0]["label"] == "MCP Test Node 1"
    assert "pyats" not in nodes[0]


@pytest.mark.live_only
async def test_get_nodes_for_cml_lab(main_mcp_client: Client[FastMCPTransport], created_lab: UUID4Type):
    lab_id = created_lab

    for i in range(3):
        node_result = await main_mcp_client.call_tool(
            name="add_node_to_cml_lab",
            arguments={
                "lab_id": lab_id,
                "node_definition": "iol-xe",
                "label": f"MCP Test Node {i + 1}",
                "x": 100,
                "y": 100,
                "configuration": "hostname MCP-Test-Node\n!end\n",
            },
        )
        assert isinstance(node_result.content, list)
        assert len(node_result.content) > 0
        assert isinstance(node_result.content[0], TextContent)
        _ = str(node_result.content[0].text)

    nodes_result = await main_mcp_client.call_tool(name="get_nodes_for_cml_lab", arguments={"lab_id": lab_id})
    # outsource(nodes_result.data, ".json")

    assert isinstance(nodes_result.data, list)
    assert len(nodes_result.data) == snapshot(3)
    for node in nodes_result.data:
        node = _to_model(node, Node)
        assert isinstance(node, Node)


@pytest.mark.mock_only
async def test_extract_cml_node_configuration(main_mcp_client: Client[FastMCPTransport], monkeypatch):
    lab_id, node_id = str(uuid4()), str(uuid4())
    calls = _record_puts(monkeypatch)

    result = await main_mcp_client.call_tool(name="extract_cml_node_configuration", arguments={"lab_id": lab_id, "node_id": node_id})

    assert result.data is True
    assert calls == [f"/labs/{lab_id}/nodes/{node_id}/extract_configuration"]


@pytest.mark.mock_only
async def test_extract_cml_node_configuration_reports_why_cml_refused(main_mcp_client: Client[FastMCPTransport], monkeypatch):
    """Not every node type supports extraction, so the caller must see CML's reason rather than a success."""
    request = httpx2.Request("PUT", "https://cml.example.com/api/v0/labs")
    response = httpx2.Response(400, request=request, json={"code": 400, "description": "Extraction is not supported."})
    error = httpx2.HTTPStatusError("400 error", request=request, response=response)
    monkeypatch.setattr(_mock_client(), "put", AsyncMock(side_effect=error))

    with pytest.raises(ToolError, match="HTTP error 400: .*CML says: Extraction is not supported."):
        await main_mcp_client.call_tool(name="extract_cml_node_configuration", arguments={"lab_id": str(uuid4()), "node_id": str(uuid4())})


@pytest.mark.live_only
async def test_extract_cml_node_configuration_live(main_mcp_client: Client[FastMCPTransport], created_lab: UUID4Type):
    """A change made on the running node reaches the stored configuration only after extraction."""
    lab_id = created_lab
    label = "MCP Test Node 1"
    marker = "set-before-extraction"

    async def stored_topology() -> str:
        result = await main_mcp_client.call_tool(name="download_lab_topology", arguments={"lab_id": lab_id})
        assert isinstance(result.content[0], TextContent)
        return result.content[0].text

    node_result = await main_mcp_client.call_tool(
        name="add_node_to_cml_lab",
        arguments={
            "lab_id": lab_id,
            "node_definition": "iol-xe",
            "label": label,
            "x": 100,
            "y": 100,
            "configuration": "hostname MCP-Test-Node-1\ninterface Ethernet0/0\nip address 192.0.2.1 255.255.255.0\nno shut\n!end\n",
        },
    )
    assert isinstance(node_result.content[0], TextContent)
    node_id = node_result.content[0].text

    await main_mcp_client.call_tool(name="start_cml_node", arguments={"lab_id": lab_id, "node_id": node_id, "wait_for_convergence": True})
    await main_mcp_client.call_tool(
        name="send_cli_config_command",
        arguments={"lab_id": lab_id, "label": label, "commands": f"interface Ethernet0/0\ndescription {marker}"},
    )
    assert marker not in await stored_topology()

    result = await main_mcp_client.call_tool(name="extract_cml_node_configuration", arguments={"lab_id": lab_id, "node_id": node_id})

    assert result.data is True
    assert marker in await stored_topology()


@pytest.mark.mock_only
@pytest.mark.asyncio
async def test_download_lab_topology(main_mcp_client: Client[FastMCPTransport], created_lab: UUID4Type):
    """Test downloading a lab topology as YAML."""
    lab_id = created_lab

    # Download the lab topology
    download_result = await main_mcp_client.call_tool(name="download_lab_topology", arguments={"lab_id": lab_id})
    assert isinstance(download_result.content, list)
    assert len(download_result.content) > 0
    assert isinstance(download_result.content[0], TextContent)
    # The result should be a YAML string
    yaml_content = download_result.content[0].text
    assert isinstance(yaml_content, str)
    assert len(yaml_content) > 0
    parsed = yaml.safe_load(yaml_content)
    assert parsed["annotations"][0]["border_style"] == "dashed"
    assert parsed["smart_annotations"][0]["border_style"] == "dotted"


@pytest.mark.mock_only
@pytest.mark.asyncio
async def test_clone_cml_lab(main_mcp_client: Client[FastMCPTransport], created_lab: UUID4Type):
    """Test cloning a CML lab with a router node."""
    source_lab_id = created_lab

    # Add a router node to the source lab
    node_result = await main_mcp_client.call_tool(
        name="add_node_to_cml_lab",
        arguments={
            "lab_id": source_lab_id,
            "node_definition": "iol-xe",
            "label": "Test Router",
            "x": 100,
            "y": 100,
        },
    )
    assert isinstance(node_result.content, list)
    assert len(node_result.content) > 0

    # Clone the lab with a new title
    clone_result = await main_mcp_client.call_tool(name="clone_cml_lab", arguments={"lab_id": source_lab_id, "new_title": "Cloned Lab"})
    assert isinstance(clone_result.content, list)
    assert len(clone_result.content) > 0
    assert isinstance(clone_result.content[0], TextContent)
    cloned_lab_id = str(clone_result.content[0].text)
    assert cloned_lab_id != source_lab_id

    # Clean up - delete clone lab
    del_result = await main_mcp_client.call_tool(name="delete_cml_lab", arguments={"lab_id": cloned_lab_id, "confirm": True})
    assert del_result.data is True


@pytest.mark.live_only
@pytest.mark.asyncio
async def test_download_lab_topology_live(main_mcp_client: Client[FastMCPTransport], created_lab: UUID4Type):
    """Test downloading a lab topology as YAML against live CML server."""
    lab_id = created_lab

    # Download the lab topology
    download_result = await main_mcp_client.call_tool(name="download_lab_topology", arguments={"lab_id": lab_id})
    assert isinstance(download_result.content, list)
    assert len(download_result.content) > 0
    assert isinstance(download_result.content[0], TextContent)
    # The result should be a YAML string
    yaml_content = download_result.content[0].text
    assert isinstance(yaml_content, str)
    assert len(yaml_content) > 0
    # Verify it's valid YAML by parsing it
    import yaml

    parsed = yaml.safe_load(yaml_content)
    assert "lab" in parsed


@pytest.mark.live_only
@pytest.mark.asyncio
async def test_clone_cml_lab_live(main_mcp_client: Client[FastMCPTransport], created_lab: UUID4Type):
    """Test cloning a CML lab with a router node against live CML server."""
    source_lab_id = created_lab
    node_result = await main_mcp_client.call_tool(
        name="add_node_to_cml_lab",
        arguments={
            "lab_id": source_lab_id,
            "node_definition": "iol-xe",
            "label": "Test Router",
            "x": 100,
            "y": 100,
        },
    )
    assert isinstance(node_result.content, list)
    assert len(node_result.content) > 0

    # Clone the lab with a new title
    clone_result = await main_mcp_client.call_tool(
        name="clone_cml_lab", arguments={"lab_id": source_lab_id, "new_title": "Live Cloned Lab"}
    )
    assert isinstance(clone_result.content, list)
    assert len(clone_result.content) > 0
    assert isinstance(clone_result.content[0], TextContent)
    cloned_lab_id = str(clone_result.content[0].text)
    assert cloned_lab_id != source_lab_id

    # Verify the cloned lab has the router node
    cloned_nodes = await main_mcp_client.call_tool(name="get_nodes_for_cml_lab", arguments={"lab_id": cloned_lab_id})
    assert isinstance(cloned_nodes.content, list)
    assert len(cloned_nodes.content) > 0

    # Clean up - delete both labs (source is deleted in fixture)
    del_result = await main_mcp_client.call_tool(name="delete_cml_lab", arguments={"lab_id": cloned_lab_id, "confirm": True})
    assert del_result.data is True


# --- Node and image definition tools (node_definitions.py) ------------------------------------------

# A made-up device; it has no image, so it can never boot.
_BOGUS_NODE_DEF_YAML = """
id: mcp-test-bogus
general:
  nature: router
  description: Bogus router for tests
device:
  interfaces:
    physical: [bogus0, bogus1]
    serial_ports: 1
    has_loopback_zero: false
ui:
  label: mcp-test-bogus
  label_prefix: bogus-
  icon: router
  visible: false
sim:
  linux_native:
    libvirt_domain_driver: kvm
    driver: server
    disk_driver: virtio
    nic_driver: virtio
    ram: 512
    cpus: 1
boot:
  timeout: 60
configuration:
  generator:
    driver: null
inherited:
  image: {ram: true, cpus: true, data_volume: true, boot_disk_size: true, cpu_limit: true}
  node: {ram: true, cpus: true, data_volume: true, boot_disk_size: true, cpu_limit: true}
"""


def _mock_client():
    from cml_mcp.tools import dependencies

    return dependencies.cml_client


def _set_non_admin(monkeypatch) -> None:
    monkeypatch.setattr(_mock_client(), "is_admin", AsyncMock(return_value=False))


@pytest.mark.mock_only
@pytest.mark.parametrize(
    "tool_name, arguments",
    [
        ("list_cml_uploaded_image_files", {}),
        ("create_cml_node_definition", {"definition_yaml": _BOGUS_NODE_DEF_YAML}),
        ("modify_cml_node_definition", {"definition_yaml": _BOGUS_NODE_DEF_YAML}),
        ("delete_cml_node_definition", {"definition_id": "mcp-test-bogus", "confirm": True}),
        ("delete_cml_image_definition", {"image_id": "mcp-test-bogus-img", "confirm": True}),
        ("modify_cml_image_definition", {"image_id": "mcp-test-bogus-img", "ram": 4096}),
        (
            "create_cml_image_definition",
            {"image_id": "mcp-test-bogus-img", "node_definition_id": "mcp-test-bogus", "label": "x", "disk_image": "a.qcow2"},
        ),
    ],
)
async def test_definition_tools_refuse_non_admin(main_mcp_client: Client[FastMCPTransport], monkeypatch, tool_name: str, arguments: dict):
    _set_non_admin(monkeypatch)
    with pytest.raises(ToolError, match="Only CML admin users"):
        await main_mcp_client.call_tool(name=tool_name, arguments=arguments)


@pytest.mark.mock_only
async def test_list_cml_uploaded_image_files(main_mcp_client: Client[FastMCPTransport]):
    result = await main_mcp_client.call_tool(name="list_cml_uploaded_image_files", arguments={})
    assert result.structured_content == {"result": ["mcp-test-disk.qcow2"]}


def _spy(monkeypatch, method: str) -> list[tuple[str, Any]]:
    """Record the (endpoint, body) of every call to a mock client method, and still return the mock's response."""
    client = _mock_client()
    calls: list[tuple[str, Any]] = []
    original = getattr(client, method)

    async def spy(endpoint, data=None, **kwargs):
        calls.append((endpoint, data))
        return await original(endpoint, data=data, **kwargs)

    monkeypatch.setattr(client, method, spy)
    return calls


@pytest.mark.mock_only
@pytest.mark.parametrize("tool_name, method", [("create_cml_node_definition", "post"), ("modify_cml_node_definition", "put")])
async def test_write_cml_node_definition(main_mcp_client: Client[FastMCPTransport], monkeypatch, tool_name: str, method: str):
    calls = _spy(monkeypatch, method)
    result = await main_mcp_client.call_tool(name=tool_name, arguments={"definition_yaml": _BOGUS_NODE_DEF_YAML})
    assert len(calls) == 1
    assert calls[0][0] == "/node_definitions"
    assert calls[0][1]["id"] == "mcp-test-bogus"
    assert result.data == "mcp-test-bogus"


@pytest.mark.mock_only
@pytest.mark.parametrize("tool_name", ["create_cml_node_definition", "modify_cml_node_definition"])
@pytest.mark.parametrize("bad_yaml", ["id: [unclosed", "- just\n- a list", "general: {nature: switch}", "id: mcp-test-bogus"])
async def test_node_definition_bad_yaml(main_mcp_client: Client[FastMCPTransport], tool_name: str, bad_yaml: str):
    with pytest.raises(ToolError, match="definition_yaml"):
        await main_mcp_client.call_tool(name=tool_name, arguments={"definition_yaml": bad_yaml})


@pytest.mark.mock_only
async def test_create_cml_image_definition(main_mcp_client: Client[FastMCPTransport], monkeypatch):
    calls = _spy(monkeypatch, "post")
    result = await main_mcp_client.call_tool(
        name="create_cml_image_definition",
        arguments={
            "image_id": "mcp-test-bogus-img",
            "node_definition_id": "mcp-test-bogus",
            "label": "mcp-test Bogus Router",
            "disk_image": "mcp-test-boot.qcow2",
            "disk_image_2": "mcp-test-system.qcow2",
            "ram": 4096,
        },
    )
    assert calls == [
        (
            "/image_definitions",
            {
                "id": "mcp-test-bogus-img",
                "node_definition_id": "mcp-test-bogus",
                "label": "mcp-test Bogus Router",
                "description": "",
                "disk_image": "mcp-test-boot.qcow2",
                "disk_image_2": "mcp-test-system.qcow2",
                "ram": 4096,
            },
        )
    ]
    image_def = ImageDefinition(**_structured(result))
    assert image_def.disk_image == "mcp-test-boot.qcow2"
    assert image_def.disk_image_2 == "mcp-test-system.qcow2"


@pytest.mark.mock_only
async def test_create_cml_image_definition_rejects_bad_disk_name(main_mcp_client: Client[FastMCPTransport]):
    with pytest.raises(ToolError):
        await main_mcp_client.call_tool(
            name="create_cml_image_definition",
            arguments={"image_id": "x", "node_definition_id": "y", "label": "z", "disk_image": "../etc/passwd"},
        )


_STORED_IMAGE_DEF = {
    "id": "mcp-test-bogus-img",
    "node_definition_id": "mcp-test-bogus",
    "label": "mcp-test Bogus Router",
    "description": "Keep this description",
    "disk_image": "mcp-test-boot.qcow2",
    "disk_image_2": "mcp-test-system.qcow2",
    "pyats": {"username": "keep", "password": "keep"},
    "ram": 2048,
    "cpus": None,
    "read_only": False,
    "schema_version": "0.0.1",
}


@pytest.mark.mock_only
@pytest.mark.parametrize(
    "changes", [{"ram": 4096}, {"description": ""}, {"efi_boot": False, "data_volume": 0}, {"configuration": "hostname r1"}]
)
async def test_modify_cml_image_definition_keeps_other_fields(main_mcp_client: Client[FastMCPTransport], monkeypatch, changes: dict):
    """PUT resets omitted fields, so the tool must send back every stored field it wasn't asked to change."""
    get = AsyncMock(return_value=dict(_STORED_IMAGE_DEF))
    monkeypatch.setattr(_mock_client(), "get", get)
    calls = _spy(monkeypatch, "put")
    result = await main_mcp_client.call_tool(name="modify_cml_image_definition", arguments={"image_id": "mcp-test-bogus-img"} | changes)
    get.assert_awaited_once_with("/image_definitions/mcp-test-bogus-img", params={"json": True})
    assert calls == [("/image_definitions", _STORED_IMAGE_DEF | changes)]
    assert result.structured_content == _STORED_IMAGE_DEF | changes


@pytest.mark.mock_only
async def test_modify_cml_image_definition_needs_a_change(main_mcp_client: Client[FastMCPTransport], monkeypatch):
    put = AsyncMock()
    monkeypatch.setattr(_mock_client(), "put", put)
    with pytest.raises(ToolError, match="Nothing to change"):
        await main_mcp_client.call_tool(name="modify_cml_image_definition", arguments={"image_id": "mcp-test-bogus"})
    put.assert_not_called()


_DELETE_DEFINITION_TOOLS = [
    ("delete_cml_node_definition", "definition_id", "/node_definitions"),
    ("delete_cml_image_definition", "image_id", "/image_definitions"),
]


@pytest.mark.mock_only
@pytest.mark.parametrize("tool_name, id_param, endpoint", _DELETE_DEFINITION_TOOLS)
@pytest.mark.parametrize("definition_id, path", [("mcp-test-bogus", "mcp-test-bogus"), ("mcp-test bogus?x", "mcp-test%20bogus%3Fx")])
async def test_delete_definition(
    main_mcp_client: Client[FastMCPTransport], monkeypatch, tool_name: str, id_param: str, endpoint: str, definition_id: str, path: str
):
    delete = AsyncMock(return_value=None)
    monkeypatch.setattr(_mock_client(), "delete", delete)
    result = await main_mcp_client.call_tool(name=tool_name, arguments={id_param: definition_id, "confirm": True})
    assert result.data is True
    delete.assert_awaited_once_with(f"{endpoint}/{path}")


@pytest.mark.mock_only
@pytest.mark.parametrize("tool_name, id_param, endpoint", _DELETE_DEFINITION_TOOLS)
async def test_delete_definition_requires_confirm(
    main_mcp_client: Client[FastMCPTransport], monkeypatch, tool_name: str, id_param: str, endpoint: str
):
    delete = AsyncMock()
    monkeypatch.setattr(_mock_client(), "delete", delete)
    with pytest.raises(ToolError, match="Irreversibly deletes .* mcp-test-bogus.*confirm=true"):
        await main_mcp_client.call_tool(name=tool_name, arguments={id_param: "mcp-test-bogus"})
    delete.assert_not_called()


async def test_definition_tool_annotations(main_mcp_client: Client[FastMCPTransport]):
    """Only deleting is destructive."""
    hints = {tool.name: tool.annotations.destructive_hint for tool in await main_mcp_client.list_tools() if tool.annotations}
    for kind in ("node", "image"):
        assert hints[f"create_cml_{kind}_definition"] is False
        assert hints[f"modify_cml_{kind}_definition"] is False
        assert hints[f"delete_cml_{kind}_definition"] is True


async def _node_definition_ids(client: Client[FastMCPTransport]) -> set[str]:
    result = await client.call_tool(name="get_cml_node_definitions", arguments={})
    return {d["id"] for d in _structured(result)["result"]}


@pytest.fixture
async def bogus_node_definition(main_mcp_client: Client[FastMCPTransport]) -> AsyncGenerator[dict, None]:
    """
    Create a made-up node definition on the live server and delete it afterwards if the test didn't.

    The id carries 244 random bits and is checked against the server first. Creating uses POST, which refuses an id
    that exists, and cleanup only runs once the create has succeeded, so an existing definition is never touched.
    """
    definition_id = f"mcp-test-{uuid4().hex}{uuid4().hex}"
    assert definition_id not in await _node_definition_ids(main_mcp_client)
    body = yaml.safe_load(_BOGUS_NODE_DEF_YAML)
    body["id"] = definition_id
    created = await main_mcp_client.call_tool(name="create_cml_node_definition", arguments={"definition_yaml": yaml.safe_dump(body)})
    try:
        assert created.data == definition_id
        yield _structured(await main_mcp_client.call_tool(name="get_node_definition_detail", arguments={"definition_id": definition_id}))
    finally:
        # Don't look it up first: cleanup must still happen if listing fails.
        try:
            await main_mcp_client.call_tool(name="delete_cml_node_definition", arguments={"definition_id": definition_id, "confirm": True})
        except ToolError as e:
            if "404" not in str(e):  # already deleted by the test
                raise


@pytest.mark.live_only
async def test_create_and_delete_node_definition_live(main_mcp_client: Client[FastMCPTransport], bogus_node_definition: dict):
    definition_id = bogus_node_definition["id"]
    assert NodeDefinition(**bogus_node_definition).ui.label == "mcp-test-bogus"
    assert definition_id in await _node_definition_ids(main_mcp_client)

    with pytest.raises(ToolError, match="confirm=true"):
        await main_mcp_client.call_tool(name="delete_cml_node_definition", arguments={"definition_id": definition_id})
    assert definition_id in await _node_definition_ids(main_mcp_client)

    result = await main_mcp_client.call_tool(name="delete_cml_node_definition", arguments={"definition_id": definition_id, "confirm": True})
    assert result.data is True
    assert definition_id not in await _node_definition_ids(main_mcp_client)


@pytest.mark.live_only
async def test_modify_node_definition_live(main_mcp_client: Client[FastMCPTransport], bogus_node_definition: dict):
    """Change the RAM and label, and check on the server that nothing else changed."""
    detail_args = {"definition_id": bogus_node_definition["id"]}
    before = _structured(await main_mcp_client.call_tool(name="get_node_definition_detail", arguments=detail_args))
    assert before["sim"]["linux_native"]["ram"] == 512

    changed = copy.deepcopy(before)
    changed["sim"]["linux_native"]["ram"] = 1024
    changed["ui"]["label"] = "mcp-test-bogus-changed"
    await main_mcp_client.call_tool(name="modify_cml_node_definition", arguments={"definition_yaml": yaml.safe_dump(changed)})

    after = _structured(await main_mcp_client.call_tool(name="get_node_definition_detail", arguments=detail_args))
    assert after == changed
