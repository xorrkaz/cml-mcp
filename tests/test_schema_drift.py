"""
Test schema drift detection for flattened MCP tools.

This test validates that each flattened tool's input schema covers all required fields
from the source Pydantic model. When schemas change upstream, this test catches
missing field coverage to prevent silent breakage.
"""

from typing import Annotated

import pytest
from fastmcp.client import Client
from fastmcp.client.transports import FastMCPTransport
from pydantic import AfterValidator, BaseModel, BeforeValidator, PlainValidator, TypeAdapter, WrapValidator

from cml_mcp.cml.simple_webserver.schemas.annotations import (
    EllipseAnnotation,
    LineAnnotation,
    RectangleAnnotation,
    TextAnnotation,
)
from cml_mcp.cml.simple_webserver.schemas.groups import GroupCreate
from cml_mcp.cml.simple_webserver.schemas.image_definitions import ImageDefinition
from cml_mcp.cml.simple_webserver.schemas.interfaces import InterfaceCreate
from cml_mcp.cml.simple_webserver.schemas.labs import LabAssociations, LabRequest
from cml_mcp.cml.simple_webserver.schemas.links import LinkConditionConfiguration, LinkCreate
from cml_mcp.cml.simple_webserver.schemas.nodes import NodeCreate, NodeUpdate
from cml_mcp.cml.simple_webserver.schemas.pcap import PCAPStart
from cml_mcp.cml.simple_webserver.schemas.users import UserCreate
from cml_mcp.tools.model_helpers import field_from

# Map flattened tool names to their source Pydantic models
FLAT_TOOL_SCHEMAS: dict[str, type[BaseModel]] = {
    "create_empty_lab": LabRequest,
    "modify_cml_lab": LabRequest,
    "set_cml_lab_permissions": LabAssociations,
    "add_node_to_cml_lab": NodeCreate,
    "modify_cml_node": NodeUpdate,
    "add_interface_to_node": InterfaceCreate,
    "connect_two_nodes": LinkCreate,
    "apply_link_conditioning": LinkConditionConfiguration,
    "start_packet_capture": PCAPStart,
    "create_cml_user": UserCreate,
    "create_cml_group": GroupCreate,
    "add_text_annotation": TextAnnotation,
    "add_rectangle_annotation": RectangleAnnotation,
    "add_ellipse_annotation": EllipseAnnotation,
    "add_line_annotation": LineAnnotation,
    "create_cml_image_definition": ImageDefinition,
    "modify_cml_image_definition": ImageDefinition,
}

# Tool params renamed from their source field, per tool: {source_field: tool_param}.
# Renamed params are still checked for coverage and constraints under their tool name.
PARAM_ALIASES: dict[str, dict[str, str]] = {
    "create_cml_image_definition": {"id": "image_id"},  # 'id' would shadow the builtin and is ambiguous next to node_definition_id
    "modify_cml_image_definition": {"id": "image_id"},
}


def _param(tool_name: str, field_name: str) -> str:
    """Return the tool parameter name that carries ``field_name`` of the tool's source model."""
    return PARAM_ALIASES.get(tool_name, {}).get(field_name, field_name)


# Server-managed or intentionally-omitted required fields per model
OMIT_REQUIRED: dict[type[BaseModel], set[str]] = {
    LabRequest: set(),  # All required fields exposed
    LabAssociations: set(),  # Both fields (groups, users) are optional
    NodeCreate: set(),  # All required fields exposed
    NodeUpdate: set(),  # All updatable fields exposed
    InterfaceCreate: set(),  # All required fields exposed
    LinkCreate: set(),  # All required fields exposed
    LinkConditionConfiguration: set(),  # All required fields exposed (note: all optional)
    PCAPStart: set(),  # All required fields exposed
    UserCreate: set(),  # All required fields exposed
    GroupCreate: set(),  # All required fields exposed
    TextAnnotation: {"type"},  # Injected by the tool
    RectangleAnnotation: {"type"},  # Injected by the tool
    EllipseAnnotation: {"type"},  # Injected by the tool
    LineAnnotation: {"type"},  # Injected by the tool
    ImageDefinition: set(),  # All required fields exposed (id as image_id)
}


def _flatten_nullable(schema: dict) -> dict:
    """
    Flatten anyOf/nullable JSON Schema into a single dict.

    For schemas like ``{"anyOf": [{"type": "integer", "minimum": 1}, {"type": "null"}]}``,
    merges the non-null branch's keys into the outer dict so constraint keys are always
    accessible at the top level regardless of whether they were emitted at the root or
    inside the anyOf branch.
    """
    merged = {k: v for k, v in schema.items() if k != "anyOf"}
    for branch in schema.get("anyOf", []):
        if isinstance(branch, dict) and branch.get("type") != "null":
            for k, v in branch.items():
                merged.setdefault(k, v)
    return merged


# Constraint keys that must propagate from source FieldInfo to the tool's JSON Schema.
# Description is intentionally excluded: annotation tools use type aliases (e.g. CoordinateFloat,
# AnnotationColor) directly on some params, which carry a type-level description that differs
# from the source field's description -- that is by design, not drift.
_CONSTRAINT_KEYS = frozenset({"minimum", "maximum", "minLength", "maxLength", "pattern"})


async def test_schema_coverage(main_mcp_client: Client[FastMCPTransport]):
    """
    Verify that each flattened tool's input schema covers all required fields from its source model.
    """
    tools = await main_mcp_client.list_tools()
    tool_map = {tool.name: tool for tool in tools}

    failures = []

    for tool_name, source_model in FLAT_TOOL_SCHEMAS.items():
        if tool_name not in tool_map:
            failures.append(f"Tool '{tool_name}' not found in registered tools")
            continue

        tool = tool_map[tool_name]
        tool_params = set(tool.input_schema.get("properties", {}).keys())

        # Get required fields from the source model
        source_required = {name for name, field_info in source_model.model_fields.items() if field_info.is_required()}

        # Remove intentionally-omitted fields
        omitted = OMIT_REQUIRED.get(source_model, set())
        expected_required = {_param(tool_name, name) for name in source_required - omitted}

        # Check that tool params are a superset of expected required fields
        missing_fields = expected_required - tool_params

        if missing_fields:
            failures.append(
                f"Tool '{tool_name}' is missing required fields from {source_model.__name__}: {sorted(missing_fields)}\n"
                f"  Tool params: {sorted(tool_params)}\n"
                f"  Source required: {sorted(source_required)}\n"
                f"  Expected (after omissions): {sorted(expected_required)}"
            )

    if failures:
        pytest.fail("Schema drift detected:\n\n" + "\n\n".join(failures))


async def test_constraint_coverage(main_mcp_client: Client[FastMCPTransport]):
    """
    Verify that each flattened tool's parameter JSON Schema carries the same numeric and string
    constraints (minimum/maximum/minLength/maxLength/pattern) as the corresponding source
    Pydantic model field.

    Strategy: for every source-model field that also appears in the tool's input_schema, build
    the per-field source JSON Schema via ``TypeAdapter(Annotated[field_info.annotation,
    field_info]).json_schema()`` and compare the extracted constraint values against the tool's
    ``input_schema["properties"][field_name]``.  Optional/nullable ``anyOf`` wrappers are
    unwrapped via ``_flatten_nullable`` before comparison so constraints are always compared at
    the top level regardless of the Pydantic emission style.

    Fields in OMIT_REQUIRED (server-managed / injected) and fields present in the source model
    but not exposed as a tool parameter are skipped -- only the intersection is checked.
    """

    tools = await main_mcp_client.list_tools()
    tool_map = {tool.name: tool for tool in tools}

    failures: list[str] = []
    checked_pairs = 0

    for tool_name, source_model in FLAT_TOOL_SCHEMAS.items():
        if tool_name not in tool_map:
            continue  # test_schema_coverage already flags missing tools

        tool = tool_map[tool_name]
        tool_props = tool.input_schema.get("properties", {})
        omitted = OMIT_REQUIRED.get(source_model, set())

        for field_name, field_info in source_model.model_fields.items():
            param_name = _param(tool_name, field_name)
            if field_name in omitted or param_name not in tool_props:
                # Intentionally omitted or not directly exposed as a tool param; skip.
                continue

            # Build per-field source JSON Schema via TypeAdapter.
            # Annotated[annotation, field_info] reconstructs exactly what Pydantic would emit
            # for a standalone field carrying these constraints.
            try:
                src_schema = TypeAdapter(
                    Annotated[field_info.annotation, field_info]  # pyright: ignore[reportInvalidTypeForm, reportArgumentType]
                ).json_schema()
            except Exception:
                continue  # unhandleable type (e.g. forward ref); skip gracefully

            src_flat = _flatten_nullable(src_schema)
            src_constraints = {k: v for k, v in src_flat.items() if k in _CONSTRAINT_KEYS}
            if not src_constraints:
                continue  # no numeric / string constraints on this field; nothing to check

            checked_pairs += 1
            tool_flat = _flatten_nullable(tool_props[param_name])

            for key, src_val in src_constraints.items():
                if key not in tool_flat:
                    failures.append(
                        f"Tool '{tool_name}' / param '{param_name}': "
                        f"missing constraint '{key}'\n"
                        f"  source ({source_model.__name__}): {key}={src_val!r}"
                    )
                elif tool_flat[key] != src_val:
                    failures.append(
                        f"Tool '{tool_name}' / param '{param_name}': "
                        f"constraint '{key}' mismatch\n"
                        f"  source ({source_model.__name__}): {src_val!r}\n"
                        f"  tool:   {tool_flat[key]!r}"
                    )

    if failures:
        pytest.fail(f"Constraint drift detected ({checked_pairs} (tool, field) pairs checked):\n\n" + "\n\n".join(failures))


# Validator wrapper types that assume the source model's required-field semantics (e.g. CML's
# reject_newlines on OneLineStr assumes a str, not None) and must never be copied by field_from().
_VALIDATOR_TYPES = (AfterValidator, BeforeValidator, WrapValidator, PlainValidator)


def test_field_from_never_leaks_validator_metadata():
    """
    Regression test for the create_empty_lab ``owner=None`` crash: field_from() must strip
    validator callables from the FieldInfo it returns, since flattened tool params intentionally
    default omitted optional fields to None and the source model's validators (e.g.
    reject_newlines) are not None-safe. Only constraint metadata (Ge/Le, MinLen/MaxLen, pattern,
    …) should survive.
    """
    failures = []
    for model in set(FLAT_TOOL_SCHEMAS.values()):
        for field_name in model.model_fields:
            fi = field_from(model, field_name)
            leaked = [m for m in fi.metadata if isinstance(m, _VALIDATOR_TYPES)]
            if leaked:
                failures.append(f"{model.__name__}.{field_name}: leaked validator metadata {leaked!r}")

    if failures:
        pytest.fail("field_from() leaked validator callables:\n" + "\n".join(failures))


async def test_optional_fields_accept_none(main_mcp_client: Client[FastMCPTransport]):
    """
    Every optional parameter built via field_from() must accept the None default an LLM gets
    by simply omitting the argument -- i.e. the exact call shape a small/open-weight model
    produces when it skips optional kwargs. Required params are unaffected since they have no
    None default to validate.
    """
    tools = await main_mcp_client.list_tools()
    tool_map = {tool.name: tool for tool in tools}

    failures = []
    for tool_name, source_model in FLAT_TOOL_SCHEMAS.items():
        if tool_name not in tool_map:
            continue  # test_schema_coverage already flags missing tools

        tool_props = tool_map[tool_name].input_schema.get("properties", {})
        omitted = OMIT_REQUIRED.get(source_model, set())

        for field_name, field_info in source_model.model_fields.items():
            if field_name in omitted or _param(tool_name, field_name) not in tool_props or field_info.is_required():
                continue  # not an optional, exposed field

            fi = field_from(source_model, field_name)
            try:
                optional = Annotated[field_info.annotation | None, fi]  # pyright: ignore[reportInvalidTypeForm, reportOptionalOperand]
                TypeAdapter(optional).validate_python(None)  # pyright: ignore[reportArgumentType]
            except Exception as exc:  # noqa: BLE001 - we want to report any failure, not just ValidationError
                failures.append(f"Tool '{tool_name}' / param '{field_name}' rejected None: {exc}")

    if failures:
        pytest.fail("Optional params that reject an omitted (None) value:\n\n" + "\n\n".join(failures))
