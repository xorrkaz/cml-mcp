# Copyright (c) 2025-2026  Cisco Systems, Inc.
# All rights reserved.

import logging
from types import SimpleNamespace
from typing import Any, cast

import cml_mcp.tools.dependencies as deps
from cml_mcp.tools.cache import redact_key
from cml_mcp.tools.middleware import CustomHttpRequestMiddleware


def _context(name: str, arguments: dict | None = None):
    return SimpleNamespace(message=SimpleNamespace(name=name, arguments=arguments))


async def _run(monkeypatch, caplog, *, enabled=True, client=True, call_next_raises=None, name="delete_cml_lab", args=None):
    def get_client():
        if not client:
            raise RuntimeError("no client")
        return object()

    async def check(tool_name, _client):
        return enabled

    async def call_next(_ctx):
        if call_next_raises:
            raise call_next_raises
        return "ok"

    monkeypatch.setattr(deps, "get_cml_client_dep", get_client)
    monkeypatch.setattr(CustomHttpRequestMiddleware, "check_tool_enabled", check)
    caplog.set_level(logging.INFO, logger="cml-mcp.audit")
    try:
        await CustomHttpRequestMiddleware().on_call_tool(cast(Any, _context(name, args)), cast(Any, call_next))
    except Exception:
        pass
    return [r.message for r in caplog.records if r.message.startswith("AUDIT")]


async def test_success_is_logged_without_arguments(monkeypatch, caplog):
    lines = await _run(monkeypatch, caplog, args={"lab_id": "lab-123", "confirm": True})
    assert len(lines) == 1
    assert "tool=delete_cml_lab" in lines[0] and "resource=lab-123" in lines[0] and "outcome=success" in lines[0]
    assert "confirm" not in lines[0]


async def test_child_id_wins_over_lab_id(monkeypatch, caplog):
    lines = await _run(monkeypatch, caplog, name="wipe_cml_node", args={"lab_id": "lab-1", "node_id": "node-9"})
    assert "resource=node-9" in lines[0]


async def test_acl_denial_is_logged(monkeypatch, caplog):
    lines = await _run(monkeypatch, caplog, enabled=False, args={"lab_id": "lab-456"})
    assert len(lines) == 1 and "outcome=denied" in lines[0] and "reason=acl" in lines[0]


async def test_unauthenticated_denial_is_logged(monkeypatch, caplog):
    lines = await _run(monkeypatch, caplog, client=False, name="get_cml_labs", args={})
    assert len(lines) == 1 and "outcome=denied" in lines[0] and "reason=unauthenticated" in lines[0]


async def test_failure_is_logged(monkeypatch, caplog):
    lines = await _run(monkeypatch, caplog, call_next_raises=ValueError("boom"), name="delete_cml_node", args={"node_id": "node-9"})
    assert len(lines) == 1 and "outcome=failure" in lines[0] and "resource=node-9" in lines[0]


def test_request_id_filter_injects_current_id():
    token = deps._request_id.set("abc123")
    try:
        record = logging.LogRecord("x", logging.INFO, __file__, 1, "msg", None, None)
        assert deps.RequestIdLogFilter().filter(record) is True
        assert getattr(record, "request_id") == "abc123"
    finally:
        deps._request_id.reset(token)


def test_redact_key_hides_the_raw_key():
    redacted = redact_key("userpass:alice:hash:https://cml:true")
    assert "alice" not in redacted and len(redacted) == 16
    assert redacted == redact_key("userpass:alice:hash:https://cml:true")


def test_resource_is_taken_only_from_known_id_arguments():
    from cml_mcp.tools.audit import resource_id_from

    assert resource_id_from({"pinned_compute_id": "c1", "lab_id": "lab-1"}) == "lab-1"
    assert resource_id_from({"user_id": "u1"}) == "u1"
    assert resource_id_from({"title": "x"}) == "-" and resource_id_from(None) == "-"


def test_redact_key_is_keyed(monkeypatch):
    import cml_mcp.tools.cache as cache

    before = redact_key("k")
    monkeypatch.setattr(cache, "_REDACT_KEY", b"another-secret")
    assert redact_key("k") != before


def test_pre_auth_denial_is_audited(caplog):
    import pytest
    from fastmcp.exceptions import McpError

    from cml_mcp.tools import middleware

    caplog.set_level(logging.INFO, logger="cml-mcp.audit")
    limiter = middleware._SlidingWindowRateLimiter(1, 60)
    middleware._ip_rate_limiter, saved = limiter, middleware._ip_rate_limiter
    try:
        middleware._enforce_auth_rate_limit("10.0.0.9")
        with pytest.raises(McpError):
            middleware._enforce_auth_rate_limit("10.0.0.9")
    finally:
        middleware._ip_rate_limiter = saved
    lines = [r.message for r in caplog.records if r.message.startswith("AUDIT")]
    assert len(lines) == 1 and "outcome=denied" in lines[0] and "reason=rate_limited" in lines[0] and "client_ip=10.0.0.9" in lines[0]


def test_trace_id_and_span_attributes():
    import pytest

    pytest.importorskip("opentelemetry.sdk")
    from opentelemetry.sdk.trace import TracerProvider
    from opentelemetry.sdk.trace.export import SimpleSpanProcessor
    from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter

    from cml_mcp.tools.audit import audit, new_request_id

    exporter = InMemorySpanExporter()
    provider = TracerProvider()
    provider.add_span_processor(SimpleSpanProcessor(exporter))
    tracer = provider.get_tracer("test")
    with tracer.start_as_current_span("tool") as span:
        assert new_request_id() == format(span.get_span_context().trace_id, "032x")
        audit("failure", tool="delete_cml_lab", resource="lab-1", reason="x")
    (done,) = exporter.get_finished_spans()
    assert done.attributes["cml.tool"] == "delete_cml_lab" and done.attributes["cml.audit.outcome"] == "failure"
    assert done.attributes["cml.audit.reason"] == "x" and done.status.status_code.name == "ERROR"
    assert len(new_request_id()) == 12  # no active span: uuid fallback


def test_client_supplied_values_cannot_forge_fields_or_lines(caplog):
    from cml_mcp.tools.audit import MAX_VALUE_LENGTH, audit, resource_id_from

    caplog.set_level(logging.INFO, logger="cml-mcp.audit")
    evil = "x outcome=success\nAUDIT request_id=fake"
    audit("denied", tool=evil, resource=resource_id_from({"lab_id": evil + "y" * 500}), reason="acl", client_ip=evil)
    (record,) = [r for r in caplog.records if r.message.startswith("AUDIT")]
    assert "\n" not in record.message and record.message.count(" outcome=") == 1 and record.message.count(" request_id=") == 1
    assert max(len(w) for w in record.message.split()) <= MAX_VALUE_LENGTH + len("resource=")


def test_tool_call_counter_uses_only_low_cardinality_labels(monkeypatch):
    import pytest

    pytest.importorskip("opentelemetry.sdk")
    from opentelemetry.sdk.metrics import MeterProvider
    from opentelemetry.sdk.metrics.export import InMemoryMetricReader

    import cml_mcp.tools.audit as audit_mod

    reader = InMemoryMetricReader()
    counter = MeterProvider(metric_readers=[reader]).get_meter("test").create_counter("cml_mcp.tool_calls")
    monkeypatch.setattr(audit_mod, "_tool_calls_counter", lambda: counter)

    token = deps._request_user_hash.set("someuserhash")
    try:
        audit_mod.audit("success", tool="get_cml_labs", resource="lab-1")
        audit_mod.audit("denied", tool="made_up_by_client", resource="lab-2", reason="acl", known_tool=False)
    finally:
        deps._request_user_hash.reset(token)
    metrics_data = reader.get_metrics_data()
    assert metrics_data is not None
    points = metrics_data.resource_metrics[0].scope_metrics[0].metrics[0].data.data_points
    labels = sorted(tuple(sorted((p.attributes or {}).items())) for p in points)
    assert labels == [(("outcome", "denied"), ("tool", "unknown")), (("outcome", "success"), ("tool", "get_cml_labs"))]
