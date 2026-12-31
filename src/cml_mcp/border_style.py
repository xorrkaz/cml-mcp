# Copyright (c) 2025-2026  Cisco Systems, Inc.
# All rights reserved.

"""Annotation wire conversion for MCP tools: border_style values and empty line ends."""

from __future__ import annotations

from typing import Literal

CANONICAL_BORDER_STYLES = ("solid", "dotted", "dashed")
BorderStyleLiteral = Literal["solid", "dotted", "dashed"]

_LEGACY_TO_CANONICAL: dict[str, str] = {
    "": "solid",
    "2,2": "dotted",
    "4,2": "dashed",
}

_CANONICAL_TO_LEGACY: dict[str, str] = {v: k for k, v in _LEGACY_TO_CANONICAL.items()}


def _to_canonical(value: str) -> str:
    if value in CANONICAL_BORDER_STYLES:
        return value
    return _LEGACY_TO_CANONICAL[value]


def border_style_from_api(value: str) -> str:
    """Normalize CML REST API border_style to canonical MCP values."""
    return _to_canonical(value)


def border_style_for_api(value: str) -> str:
    """Serialize MCP border_style to legacy CML REST API wire values."""
    return _CANONICAL_TO_LEGACY[_to_canonical(value)]


def clear_empty_line_ends(annotation: dict) -> dict:
    """Return the annotation with null for each empty line end: CML stores "" for "no arrowhead" when it imports a lab."""
    return {k: None if k in ("line_start", "line_end") and v == "" else v for k, v in annotation.items()}


def clear_empty_topology_line_ends(payload: dict) -> dict:
    """Return the topology payload with null for each empty line end of its annotations."""
    annotations = payload.get("annotations")
    if not isinstance(annotations, list):
        return payload
    return {**payload, "annotations": [clear_empty_line_ends(a) if isinstance(a, dict) else a for a in annotations]}


def _map_topology_border_styles(payload: dict, transform) -> dict:
    for key in ("annotations", "smart_annotations"):
        for item in payload.get(key, []):
            if isinstance(item, dict) and "border_style" in item:
                item["border_style"] = transform(str(item["border_style"]))
    return payload


def wire_topology_border_styles(payload: dict) -> dict:
    """Convert canonical border_style values in a topology import payload."""
    return _map_topology_border_styles(payload, border_style_for_api)


def normalize_topology_border_styles(payload: dict) -> dict:
    """Convert legacy border_style values in a topology payload to canonical MCP values."""
    return _map_topology_border_styles(payload, border_style_from_api)
