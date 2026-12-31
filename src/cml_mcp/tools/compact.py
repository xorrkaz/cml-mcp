# Copyright (c) 2025-2026  Cisco Systems, Inc.
# All rights reserved.

# Redistribution and use in source and binary forms, with or without
# modification, are permitted provided that the following conditions
# are met:
# 1. Redistributions of source code must retain the above copyright
#    notice, this list of conditions and the following disclaimer.
# 2. Redistributions in binary form must reproduce the above copyright
#    notice, this list of conditions and the following disclaimer in the
#    documentation and/or other materials provided with the distribution.

# THIS SOFTWARE IS PROVIDED BY THE AUTHOR AND CONTRIBUTORS ``AS IS'' AND
# ANY EXPRESS OR IMPLIED WARRANTIES, INCLUDING, BUT NOT LIMITED TO, THE
# IMPLIED WARRANTIES OF MERCHANTABILITY AND FITNESS FOR A PARTICULAR PURPOSE
# ARE DISCLAIMED.  IN NO EVENT SHALL THE AUTHOR OR CONTRIBUTORS BE LIABLE
# FOR ANY DIRECT, INDIRECT, INCIDENTAL, SPECIAL, EXEMPLARY, OR CONSEQUENTIAL
# DAMAGES (INCLUDING, BUT NOT LIMITED TO, PROCUREMENT OF SUBSTITUTE GOODS
# OR SERVICES; LOSS OF USE, DATA, OR PROFITS; OR BUSINESS INTERRUPTION)
# HOWEVER CAUSED AND ON ANY THEORY OF LIABILITY, WHETHER IN CONTRACT, STRICT
# LIABILITY, OR TORT (INCLUDING NEGLIGENCE OR OTHERWISE) ARISING IN ANY WAY
# OUT OF THE USE OF THIS SOFTWARE, EVEN IF ADVISED OF THE POSSIBILITY OF
# SUCH DAMAGE.

"""
Keeps the tool list small. Clients load it into the LLM's context before the user has asked for anything.
"""

import re
from collections.abc import Sequence
from typing import Any

from fastmcp.server.transforms import GetToolNext, Transform
from fastmcp.tools import Tool
from fastmcp.utilities.versions import VersionSpec

from cml_mcp.cml.simple_common.schemas.types import UUID4_REG

# Keywords that only constrain or illustrate a value. In a result they tell the caller nothing, since it sees the value.
_OUTPUT_NOISE = frozenset(
    {"examples", "pattern", "format", "minLength", "maxLength", "minimum", "maximum", "minItems", "maxItems", "uniqueItems"}
)
# Keywords whose value maps names chosen by the schema author to schemas, so its keys are not keywords.
_NAME_MAPS = frozenset({"properties", "$defs"})
_NUMERIC = frozenset({"integer", "number"})


def _is_numeric(schema: dict[str, Any]) -> bool:
    return schema.get("type") in _NUMERIC or any(isinstance(s, dict) and _is_numeric(s) for s in schema.get("anyOf", ()))


def compact_output_schema(schema: Any) -> Any:
    """
    Reduce an output schema to its structure: names, types, enums, required fields and defaults.

    Descriptions are kept for numbers only, because they give the unit. Dropping additionalProperties=false also means
    that a client does not reject a result over a field that a newer CML release added.
    """
    if isinstance(schema, list):
        return [compact_output_schema(item) for item in schema]
    if not isinstance(schema, dict):
        return schema
    compact = {}
    for key, value in schema.items():
        if key in _NAME_MAPS:
            compact[key] = {name: compact_output_schema(sub) for name, sub in value.items()}
        elif key in _OUTPUT_NOISE or (key == "additionalProperties" and value is False):
            continue
        elif key == "default":
            # Typed clients fill in the default of a field that was left out. Without one they use null anyway.
            if value is not None:
                compact[key] = value
        elif key == "description":
            if _is_numeric(schema):
                compact[key] = " ".join(value.split())
        elif key in ("enum", "const", "required"):
            compact[key] = value
        else:
            compact[key] = compact_output_schema(value)
    return compact


def compact_input_schema(schema: Any) -> Any:
    """
    Remove example UUIDs from an input schema and keep everything else, since callers rely on the constraints.

    The same made-up UUID is repeated on every id parameter, where a small model may copy it into a call.
    """
    if isinstance(schema, list):
        return [compact_input_schema(item) for item in schema]
    if not isinstance(schema, dict):
        return schema
    compact = {}
    for key, value in schema.items():
        if key in _NAME_MAPS:
            compact[key] = {name: compact_input_schema(sub) for name, sub in value.items()}
        elif key == "examples" and all(isinstance(v, str) and re.fullmatch(UUID4_REG, v) for v in value):
            continue
        elif key in ("enum", "const", "required", "default", "examples"):
            compact[key] = value
        else:
            compact[key] = compact_input_schema(value)
    return compact


class CompactSchemas(Transform):
    """Serve every tool with compacted schemas. What a tool accepts and returns does not change."""

    def __init__(self) -> None:
        self._compacted: dict[str, tuple[Tool, Tool]] = {}

    def _compact(self, tool: Tool) -> Tool:
        cached = self._compacted.get(tool.name)
        if cached is None or cached[0] is not tool:
            update = {"parameters": compact_input_schema(tool.parameters), "output_schema": compact_output_schema(tool.output_schema)}
            cached = self._compacted[tool.name] = (tool, tool.model_copy(update=update))
        return cached[1]

    async def list_tools(self, tools: Sequence[Tool]) -> Sequence[Tool]:
        return [self._compact(tool) for tool in tools]

    async def get_tool(self, name: str, call_next: GetToolNext, *, version: VersionSpec | None = None) -> Tool | None:
        tool = await call_next(name, version=version)
        return self._compact(tool) if tool else None
