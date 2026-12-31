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
Shared helpers for sanitizing upstream CML errors before they cross the MCP
trust boundary back to the calling LLM/client.

The raw CML response body (e.g. a traceback, an internal path, or a validation error
echoing request internals) must never be forwarded verbatim to the client; it is logged
server-side only. The one part that is forwarded is the ``description`` of CML's
documented ErrorResponse, for the 4xx codes in _DESCRIBED_CODES, because the caller
needs it to correct the request. Response validation errors log the names of the fields
that failed and why, never their values.
"""

import json
import logging
import re

import httpx2
from fastmcp.exceptions import ToolError
from pydantic import ValidationError

from cml_mcp.cml_client import CMLTokenExpiredError
from cml_mcp.tools.audit import clean

logger = logging.getLogger("cml-mcp.tools.errors")

_GENERIC_MESSAGES = {
    400: "The request was rejected by the CML server as invalid.",
    401: "Authentication with the CML server failed or has expired.",
    403: "The CML server denied permission for this operation.",
    404: "The requested CML resource was not found.",
    409: "The request conflicts with the current state of the CML resource.",
    422: "The CML server rejected the request payload as unprocessable.",
    429: "The CML server is rate-limiting requests. Try again later.",
}

# Codes where CML's own description tells the caller what to change.
_DESCRIBED_CODES = frozenset({400, 403, 404, 409, 422})
_MAX_DETAIL_LENGTH = 500
_MAX_VALIDATION_ERRORS = 10
# Pydantic's rendering of a rejected value, e.g. "[type=int_parsing, input_value='secret', input_type=str]".
_PYDANTIC_INPUT = re.compile(r"\[type=[^\n]*")


def shorten(text: str) -> str:
    """Collapse whitespace and cap the length of text that goes into a tool error."""
    text = " ".join(text.split())
    return text if len(text) <= _MAX_DETAIL_LENGTH else text[:_MAX_DETAIL_LENGTH] + "..."


def _cml_description(body: str) -> str | None:
    """The description from CML's ErrorResponse ({"code": ..., "description": ...}), or None for any other body."""
    try:
        parsed = json.loads(body)
    except ValueError:
        return None
    if not isinstance(parsed, dict) or "code" not in parsed or not isinstance(parsed.get("description"), str):
        return None
    return shorten(_PYDANTIC_INPUT.sub("", parsed["description"])) or None


def sanitize_http_error(e: httpx2.HTTPStatusError) -> ToolError:
    """
    Build a ToolError with a status-code-keyed message, plus CML's description of the
    problem where that helps the caller. The full upstream body is only logged.

    Args:
        e: The httpx2 HTTPStatusError raised by the failed request.

    Returns:
        A ToolError safe to raise back to the MCP client.
    """
    status_code = e.response.status_code
    logger.warning("Upstream CML HTTP error %s: %s", status_code, e.response.text)
    if status_code in _GENERIC_MESSAGES:
        message = _GENERIC_MESSAGES[status_code]
    elif 500 <= status_code < 600:
        message = "The CML server encountered an internal error processing this request."
    else:
        message = "The CML server rejected this request."
    if status_code in _DESCRIBED_CODES and (description := _cml_description(e.response.text)):
        message += f" CML says: {description}"
    return ToolError(f"HTTP error {status_code}: {message}")


def to_tool_error(e: Exception) -> ToolError:
    """
    Build the ToolError for an exception no other handler dealt with.

    Messages written for the caller are kept: our own ValueError/TypeError checks, connection problems and expired
    tokens. Input validation errors name the field and problem but not the value. Anything else is reported by type only,
    since its text can hold paths or other internals; callers log the full exception.
    """
    if isinstance(e, ToolError):
        return e
    if isinstance(e, ValidationError):
        errors = e.errors(include_url=False, include_context=False, include_input=False)
        shown = [f"{'.'.join(map(str, err['loc'])) or e.title}: {err['msg']}" for err in errors[:_MAX_VALIDATION_ERRORS]]
        if len(errors) > len(shown):
            shown.append(f"and {len(errors) - len(shown)} more")
        return ToolError(f"Invalid {e.title}: {'; '.join(shown)}")
    if isinstance(e, (ValueError, TypeError, CMLTokenExpiredError, httpx2.RequestError)):
        return ToolError(shorten(str(e)))
    return ToolError(f"Unexpected error ({type(e).__name__}). The details are in the MCP server log.")


def sanitize_response_validation_error(e: ValidationError, tool_name: str) -> ToolError:
    """Report invalid upstream data. The client learns nothing about it; the log names the failing fields, never their values."""
    errors = e.errors(include_url=False, include_context=False, include_input=False)
    # Unexpected field names come from CML's response, so keep them to one short, log-safe token.
    fields = [f"{clean('.'.join(map(str, err['loc'])))} ({err['type']})" for err in errors[:_MAX_VALIDATION_ERRORS]]
    if len(errors) > len(fields):
        fields.append(f"and {len(errors) - len(fields)} more")
    logger.error("Invalid CML response for %s: %s", tool_name, ", ".join(fields))
    return ToolError("CML returned an invalid response.")
