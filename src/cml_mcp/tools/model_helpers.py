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
Helper utilities for lenient Pydantic model construction from LLM-generated dicts.

When tools are called by certain clients, the LLM may:
- Include extra fields not in the schema (rejected by extra="forbid")
- Omit optional-ish fields that have no default in the schema

This module provides a ``lenient_construct`` function that strips unknown fields
before calling the model constructor, so the upstream CML schemas stay strict
while the MCP tool layer remains forgiving.
"""

import copy
import json
import logging
from typing import Any, TypeVar, cast

from pydantic import AfterValidator, BaseModel, BeforeValidator, PlainValidator, ValidationError, WrapValidator
from pydantic.fields import FieldInfo
from pydantic_core import InitErrorDetails

logger = logging.getLogger("cml-mcp.tools.model_helpers")

# Validator wrapper types that must NOT be copied by field_from(): they run against the
# source model's non-optional semantics (e.g. reject_newlines assumes a str, not None),
# but flattened tool params intentionally default omitted optional fields to None.
_VALIDATOR_METADATA_TYPES = (AfterValidator, BeforeValidator, WrapValidator, PlainValidator)

T = TypeVar("T", bound=BaseModel)


def _get_all_field_names(model_cls: type[BaseModel]) -> set[str]:
    """Return all known field names for a Pydantic model (including aliases)."""
    names: set[str] = set()
    for name, field_info in model_cls.model_fields.items():
        names.add(name)
        if field_info.alias:
            names.add(field_info.alias)
        if field_info.validation_alias and isinstance(field_info.validation_alias, str):
            names.add(field_info.validation_alias)
    return names


def parse_json_arg(value: "dict | str | BaseModel") -> dict:
    """
    Ensure a tool argument is a dict.

    The ai-gateway may serialize complex tool arguments as JSON **strings**
    instead of parsed dicts.  This helper normalizes both representations
    so downstream code always receives a ``dict``.
    """

    if isinstance(value, str):
        try:
            parsed = json.loads(value)
        except (json.JSONDecodeError, TypeError) as exc:
            raise ValueError(f"Could not parse JSON string argument: {exc}") from exc
        if not isinstance(parsed, dict):
            raise TypeError(f"Expected JSON object, got {type(parsed).__name__}")
        return parsed
    if isinstance(value, BaseModel):
        return value.model_dump()
    if isinstance(value, dict):
        return value
    raise TypeError(f"Expected dict, str, or BaseModel; got {type(value).__name__}")


def _delete_key(data: Any, loc: tuple[int | str, ...]) -> bool:
    """Delete the dict entry at a Pydantic error location. Returns False if the location does not lead to one."""
    for key in loc[:-1]:
        try:
            data = data[key]
        except (KeyError, IndexError, TypeError):
            return False
    if not isinstance(data, dict) or loc[-1] not in data:
        return False
    del data[loc[-1]]
    return True


def construct_ignoring_nulls(model_cls: type[T], data: dict) -> T:
    """
    Construct a model from CML data, treating a null the schema does not allow as a field that is not set.

    CML can store null in fields its own schema declares as non-nullable (e.g. a node's hide_links), and one such field
    would otherwise make a whole lab unreadable. A null in a required field is still an error, as is any other bad value.
    """
    try:
        return model_cls(**data)
    except ValidationError as ve:
        cleaned = copy.deepcopy(data)
        nulls = [err["loc"] for err in ve.errors(include_url=False) if err["input"] is None and _delete_key(cleaned, err["loc"])]
        if not nulls:
            raise
        logger.debug("Ignoring null %s fields: %s", model_cls.__name__, nulls)
        return model_cls(**cleaned)


def lenient_construct(model_cls: type[T], data: "dict | str") -> T:
    """
    Construct a Pydantic model from a dict, stripping unknown fields.

    This avoids ``extra="forbid"`` validation errors when LLMs include
    unexpected fields in tool arguments.  Unknown keys are logged at DEBUG
    level and silently discarded.

    Raises the original ``ValidationError`` (with a friendlier message) if
    required fields are still missing after stripping.
    """
    data = parse_json_arg(data)
    known = _get_all_field_names(model_cls)
    extra = {k for k in data if k not in known}
    if extra:
        logger.debug(
            "Stripping unknown fields from %s input: %s",
            model_cls.__name__,
            extra,
        )

    cleaned = {k: v for k, v in data.items() if k in known}

    try:
        return construct_ignoring_nulls(model_cls, cleaned)
    except ValidationError as ve:
        # Re-raise with context about which model failed
        raise ValidationError.from_exception_data(
            title=model_cls.__name__,
            line_errors=cast(list[InitErrorDetails], ve.errors()),
        ) from ve


def build_payload(**kwargs: object) -> dict:
    """Return a dict containing only the kwargs whose value is not None.

    Used by flat-primitive tools to assemble request bodies without
    repeating the same `if x is not None: payload[x] = x` boilerplate.
    """
    return {k: v for k, v in kwargs.items() if v is not None}


_FIELD_FROM_EXCLUDE = frozenset({"default", "default_factory", "annotation"})


def field_from(model_cls: type[BaseModel], field_name: str) -> FieldInfo:
    """Return a metadata-only ``FieldInfo`` for ``model_cls.<field_name>`` for
    use in ``Annotated[T, field_from(Model, "field")]`` on flat tool parameters.

    The returned FieldInfo propagates ``description``, numeric bounds
    (``ge`` / ``le``), string constraints (``min_length`` / ``max_length`` /
    ``pattern``), enum-ish ``examples``, etc. into the JSON Schema FastMCP
    exposes to MCP clients -- giving tool-calling LLMs (especially small /
    open-weight ones) the per-parameter guidance they rely on, without
    hand-copying constraints that drift from the auto-generated CML schemas.

    ``default`` and ``default_factory`` are stripped from the returned
    FieldInfo so that tool parameters can supply their own function-signature
    default (e.g. ``= None``) without triggering Pydantic's
    "cannot specify both default and default_factory" TypeError when the
    source field used a factory (e.g. ``NodeCreate.parameters``,
    ``NodeCreate.pyats``).

    Raises ``KeyError`` if the field doesn't exist on the model -- that's
    a programming error worth surfacing loudly.

    Validator callables in the source field's metadata (``AfterValidator`` /
    ``BeforeValidator`` / ``WrapValidator`` / ``PlainValidator`` -- e.g. CML's
    ``reject_newlines`` on ``OneLineStr``) are dropped, not copied. Those
    validators are written against the source model's required-field
    semantics and may reject ``None``; flattened tool params intentionally
    default omitted optional fields to ``None``, so copying them verbatim
    would raise a validation error (or crash) whenever the LLM omits the
    optional argument. Only constraint metadata (``Ge``/``Le``, ``MinLen``/
    ``MaxLen``, pattern, etc.) is preserved.

    .. warning::
       Reads ``FieldInfo._attributes_set``, a Pydantic **private** attribute,
       to get only the explicitly-set kwargs (so we can drop ``default`` /
       ``default_factory`` without inheriting Pydantic's "use Undefined as
       sentinel" coupling). This is the cleanest available API for the job
       in Pydantic v2.x but is not part of the public contract -- a Pydantic
       minor-version bump may rename or remove it. ``tests/test_schema_drift.py
       ::test_constraint_coverage`` will fail loudly if that happens, since
       the per-field constraints would stop propagating to the JSON Schema.
       Revisit this helper at every Pydantic upgrade.
    """

    fi = model_cls.model_fields[field_name]
    # Reconstruct from the explicitly-set attributes, minus default/factory/annotation.
    # NOTE: ``_attributes_set`` is a Pydantic private attribute -- see warning above.
    attrs = {k: v for k, v in fi._attributes_set.items() if k not in _FIELD_FROM_EXCLUDE}
    new_fi = FieldInfo(**attrs)
    # Preserve annotated_types constraints (Ge, Le, MinLen, MaxLen, …); drop validator callables.
    new_fi.metadata = [m for m in fi.metadata if not isinstance(m, _VALIDATOR_METADATA_TYPES)]
    return new_fi
