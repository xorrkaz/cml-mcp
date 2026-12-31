# Copyright (c) 2025-2026  Cisco Systems, Inc.
# All rights reserved.

"""Fields CML 2.11 added to responses (and a CML 2.9 null) must not trip the extra="forbid" models."""

import json
from pathlib import Path

from cml_mcp.cml.simple_webserver.schemas.annotations import TextAnnotationResponse
from cml_mcp.cml.simple_webserver.schemas.labs import Lab
from cml_mcp.cml.simple_webserver.schemas.node_definitions import Boot
from cml_mcp.cml.simple_webserver.schemas.nodes import Node
from cml_mcp.cml.simple_webserver.schemas.topologies import TopologySchemaVersion

MOCKS = Path(__file__).parent / "mocks"


def _load(name: str):
    return json.loads((MOCKS / name).read_text())


def test_node_definition_boot_accepts_restarted():
    boot = Boot(timeout=60, completed=["login:"], restarted=["%SYS-5-RESTART:"])
    assert boot.restarted == ["%SYS-5-RESTART:"]


def test_lab_accepts_operational():
    lab = {**_load("get_cml_lab_by_title.json"), "operational": {"disk_usage": None}}
    operational = Lab(**lab).operational
    assert operational is not None
    assert operational.model_dump() == {"disk_usage": None}


def test_text_annotation_accepts_shadow_fields():
    annotation = {
        "id": "27cf2b48-5707-439e-84d6-89c453a034a2",
        "type": "text",
        "x1": 0.0,
        "y1": 0.0,
        "z_index": 1,
        "rotation": 0,
        "border_color": "#000",
        "border_style": "solid",
        "color": "#fff",
        "thickness": 1,
        "text_bold": False,
        "text_content": "x",
        "text_font": "monospace",
        "text_italic": False,
        "text_size": 12,
        "text_unit": "pt",
        "shadow_enabled": False,
        "shadow_color": "#808080FF",
        "shadow_distance": 6,
        "shadow_blur": 6,
        "shadow_angle": 45,
    }
    assert TextAnnotationResponse(**annotation).shadow_angle == 45


def test_topology_schema_0_3_2_is_known():
    assert TopologySchemaVersion("0.3.2")


def test_node_accepts_null_pyats():
    node = {**_load("get_nodes_for_cml_lab.json")[0], "pyats": None}
    assert Node(**node).pyats is None


async def test_import_drops_defaults_that_cml_2_9_rejects():
    # A client that serializes the whole Topology model sends an empty pyats object and a disabled node_staging, which CML 2.9 rejects.
    from unittest.mock import AsyncMock, MagicMock

    import yaml

    from cml_mcp.cml.simple_webserver.schemas.topologies import Topology
    from cml_mcp.tools.labs import create_full_topology_from_obj

    data = yaml.safe_load((Path(__file__).parent / "input_data/IOL_OSPF_Lab.yaml").read_text())
    for node in data["nodes"]:
        node["pyats"] = {}
    data["lab"]["node_staging"] = {"enabled": False, "start_remaining": True, "abort_on_failure": False}
    topo = Topology(**data)
    client = MagicMock()
    client.post = AsyncMock(return_value={"id": "90f84e38-a71c-4d57-8d90-00fa8a197385"})
    await create_full_topology_from_obj(topo, client)
    sent = client.post.await_args.kwargs["data"]
    assert all("pyats" not in n for n in sent["nodes"])
    assert "node_staging" not in sent["lab"]
