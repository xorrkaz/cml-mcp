#
# Copyright (c) 2025-2026  Cisco Systems, Inc.
# All rights reserved.
#
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#
#    http://www.apache.org/licenses/LICENSE-2.0
#
# Unless required by applicable law or agreed to in writing, software
# distributed under the License is distributed on an "AS IS" BASIS,
# WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
# See the License for the specific language governing permissions and
# limitations under the License.
#
"""Audit trail for HTTP mode: one log line per tool call or rejected request, mirrored onto the active OpenTelemetry span."""

from __future__ import annotations

import functools
import logging
import re
import uuid
from typing import Any

from cml_mcp.tools.dependencies import _request_id, _request_user_hash

try:  # FastMCP depends on the OTel API, which is a no-op until an SDK is configured.
    from opentelemetry import metrics, trace
except ImportError:  # pragma: no cover
    metrics = trace = None  # type: ignore[assignment]

# The authoritative audit record. Its own logger name lets it be routed and retained separately from debug logs.
audit_logger = logging.getLogger("cml-mcp.audit")

# Explicit, ordered list of the arguments that identify the resource a tool acts on (most specific first).
RESOURCE_ARGUMENTS = ("node_id", "link_id", "annotation_id", "user_id", "group_id", "definition_id", "lab_id")


# Audit values come from client input (tool and argument values, source address): keep them to one safe token so a value can
# neither forge extra k=v fields or log lines nor bloat span attributes.
_UNSAFE = re.compile(r"[^\w.:/@+-]")
MAX_VALUE_LENGTH = 128


def clean(value: object) -> str:
    """Return value as a single log-safe token: whitespace, control and other unusual characters become '_', length is capped."""
    text = _UNSAFE.sub("_", str(value))
    return text[:MAX_VALUE_LENGTH] or "-"


def new_request_id() -> str:
    """Return the OTel trace id (hex) when a valid span is active, so audit lines and traces correlate; else a short uuid."""
    if trace is not None:
        ctx = trace.get_current_span().get_span_context()
        if ctx.is_valid:
            return format(ctx.trace_id, "032x")
    return uuid.uuid4().hex[:12]


def resource_id_from(arguments: dict[str, Any] | None) -> str:
    """Best-effort resource id for the audit line, taken only from the known identifier arguments."""
    arguments = arguments or {}
    return next((clean(arguments[k]) for k in RESOURCE_ARGUMENTS if arguments.get(k)), "-")


@functools.cache
def _tool_calls_counter():
    """The cml_mcp.tool_calls counter; a no-op instrument until a MeterProvider is configured."""
    assert metrics is not None  # audit() only calls this when OpenTelemetry is installed
    return metrics.get_meter("cml-mcp").create_counter("cml_mcp.tool_calls", description="Tool calls and rejected requests by outcome")


def audit(outcome: str, *, tool: str = "-", resource: str = "-", known_tool: bool = True, **extra: str) -> None:
    """Write one audit line, count it and decorate the active span. Never logs arguments or credentials.

    known_tool=False (the tool is not registered) keeps client-chosen names out of the metric labels.
    """
    user = _request_user_hash.get()
    tool, resource = clean(tool), clean(resource)
    extra = {k: clean(v) for k, v in extra.items()}
    extra_str = "".join(f" {k}={v}" for k, v in extra.items())
    audit_logger.info(
        "AUDIT request_id=%s user=%s tool=%s resource=%s outcome=%s%s", _request_id.get(), user, tool, resource, outcome, extra_str
    )
    if trace is None:
        return
    # Only low-cardinality labels: never the user hash or the resource id.
    _tool_calls_counter().add(1, {"tool": tool if known_tool else "unknown", "outcome": outcome})
    span = trace.get_current_span()
    if not span.is_recording():
        return
    span.set_attribute("cml.user_hash", user)
    span.set_attribute("cml.tool", tool)
    span.set_attribute("cml.resource_id", resource)
    span.set_attribute("cml.audit.outcome", outcome)
    if "reason" in extra:
        span.set_attribute("cml.audit.reason", extra["reason"])
    if outcome != "success":
        # FastMCP's own tools/call span already records the exception, so only the status is set here.
        span.set_status(trace.Status(trace.StatusCode.ERROR, outcome))
