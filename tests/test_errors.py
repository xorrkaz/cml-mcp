# Copyright (c) 2025-2026  Cisco Systems, Inc.
# All rights reserved.

import json

import httpx2
import pytest
from fastmcp.exceptions import ToolError
from pydantic import BaseModel, ValidationError

from cml_mcp.cml.simple_webserver.schemas.topologies import Topology
from cml_mcp.cml_client import CMLTokenExpiredError
from cml_mcp.tools.errors import sanitize_http_error, sanitize_response_validation_error, to_tool_error
from cml_mcp.tools.model_helpers import lenient_construct


def _make_error(status_code: int, body: str) -> httpx2.HTTPStatusError:
    request = httpx2.Request("GET", "https://cml.example.com/api/v0/labs")
    response = httpx2.Response(status_code, request=request, text=body)
    return httpx2.HTTPStatusError(f"{status_code} error", request=request, response=response)


class TestSanitizeHttpError:
    def test_upstream_body_never_appears_in_message(self):
        secret_body = "Traceback (most recent call last):\n  File /internal/path/views.py line 42, secret detail"
        err = sanitize_http_error(_make_error(500, secret_body))
        assert isinstance(err, ToolError)
        assert secret_body not in str(err)

    def test_known_status_code_gets_generic_message(self):
        err = sanitize_http_error(_make_error(404, "<html>some internal trace</html>"))
        assert "not found" in str(err).lower()

    def test_unknown_4xx_status_code_gets_fallback_message(self):
        err = sanitize_http_error(_make_error(418, "I'm a teapot, here's my stack trace"))
        assert "teapot" not in str(err).lower()
        assert "rejected this request" in str(err).lower()

    def test_5xx_status_code_gets_generic_server_error_message(self):
        err = sanitize_http_error(_make_error(503, "upstream db connection string: postgres://user:pass@host"))
        assert "postgres" not in str(err)
        assert "internal error" in str(err).lower()

    @pytest.mark.parametrize("status_code", [400, 401, 403, 409, 422, 429])
    def test_all_mapped_status_codes_produce_toolerror(self, status_code):
        err = sanitize_http_error(_make_error(status_code, "leaky body"))
        assert isinstance(err, ToolError)
        assert "leaky body" not in str(err)

    @pytest.mark.parametrize("status_code", [400, 403, 404, 409, 422])
    def test_cml_description_is_passed_on(self, status_code):
        body = json.dumps({"code": status_code, "description": "Lab is running,\n stop it first."})
        assert str(sanitize_http_error(_make_error(status_code, body))).endswith("CML says: Lab is running, stop it first.")

    @pytest.mark.parametrize("status_code", [401, 418, 500, 503])
    def test_cml_description_is_withheld_for_other_codes(self, status_code):
        body = json.dumps({"code": status_code, "description": "secret detail"})
        assert "secret detail" not in str(sanitize_http_error(_make_error(status_code, body)))

    @pytest.mark.parametrize(
        "body", ['{"detail": "leaky"}', '{"description": "leaky"}', '["leaky"]', '{"code": 400, "description": ["leaky"]}']
    )
    def test_other_json_bodies_are_withheld(self, body):
        assert "leaky" not in str(sanitize_http_error(_make_error(400, body)))

    def test_description_is_capped_and_drops_rejected_values(self):
        text = "password: too short [type=string_too_short, input_value='hunter2', input_type=str]"
        assert "hunter2" not in str(sanitize_http_error(_make_error(400, json.dumps({"code": 400, "description": text}))))
        long = json.dumps({"code": 400, "description": "x" * 10_000})
        assert len(str(sanitize_http_error(_make_error(400, long)))) < 700


class TestToToolError:
    @pytest.mark.parametrize("e", [ToolError("keep"), ValueError("keep"), CMLTokenExpiredError("keep")])
    def test_messages_for_the_caller_are_kept(self, e):
        assert str(to_tool_error(e)) == "keep"

    @pytest.mark.parametrize("e", [OSError("/etc/secret/path"), KeyError("secret"), RuntimeError("secret")])
    def test_unexpected_errors_show_only_their_type(self, e):
        message = str(to_tool_error(e))
        assert "secret" not in message
        assert type(e).__name__ in message

    def test_input_validation_errors_name_the_field_but_not_the_value(self):
        with pytest.raises(ValueError) as exc:
            lenient_construct(Topology, {"lab": {"title": "t", "version": "s3cret"}, "nodes": [{"id": "n0"}], "links": []})
        message = str(to_tool_error(exc.value))
        assert message.startswith("Invalid Topology: ")
        assert "nodes.0" in message
        assert "s3cret" not in message


class _Reply(BaseModel, extra="forbid"):
    count: int


def test_invalid_responses_log_field_names_but_not_values(caplog):
    with pytest.raises(ValidationError) as exc:
        _Reply(**{"count": "s3cret", "new\nfield": "s3cret"})  # pyright: ignore[reportArgumentType]
    assert str(sanitize_response_validation_error(exc.value, "some_tool")) == "CML returned an invalid response."
    assert "Invalid CML response for some_tool: count (int_parsing), new_field (extra_forbidden)" in caplog.text
    assert "s3cret" not in caplog.text


def test_invalid_response_log_is_capped(caplog):
    with pytest.raises(ValidationError) as exc:
        _Reply(count=1, **{f"extra{n}": n for n in range(25)})
    sanitize_response_validation_error(exc.value, "some_tool")
    assert "and 15 more" in caplog.text
