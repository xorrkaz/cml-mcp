# Copyright (c) 2025-2026  Cisco Systems, Inc.
# All rights reserved.

import json
from pathlib import Path

from cml_mcp.cml.simple_webserver.schemas.system import SystemHealth

MOCKS = Path(__file__).parent / "mocks"


def _load(name: str) -> dict:
    return json.loads((MOCKS / name).read_text())


def test_cml_2_11_health_with_status_and_node_counts_validates():
    health = SystemHealth(**_load("get_cml_status_2_11.json")).model_dump(exclude_unset=True)
    assert health["status"] == "ok"
    compute = next(iter(health["computes"].values()))
    assert compute["status"] == "ok" and compute["missing_nodes_count"] == 0 and compute["orphaned_nodes_count"] == 0


def test_older_health_without_the_new_fields_still_validates():
    health = SystemHealth(**_load("get_cml_status.json")).model_dump(exclude_unset=True)
    assert "status" not in health
    assert all("status" not in c for c in health["computes"].values())
