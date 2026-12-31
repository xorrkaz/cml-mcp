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
Helpers that keep list results small enough for an LLM's context.
"""

from typing import Any

from fastmcp.tools.base import ToolResult
from mcp.types import TextContent
from pydantic_core import to_json


def partial_list(items: list[Any], note: str) -> Any:
    """
    Return a shortened list from a list-typed tool, with a separate text block saying what was left out.

    The structured content keeps the shape of the declared output schema, so typed clients see a normal list. Return
    the plain list instead when nothing was left out.
    """
    return ToolResult(
        content=[TextContent(type="text", text=to_json(items).decode()), TextContent(type="text", text=note)],
        structured_content={"result": items},
        meta={"fastmcp": {"wrap_result": True}},
    )


def page(items: list[Any], offset: int, limit: int, what: str) -> Any:
    """Return items[offset:offset + limit], with a note when that is not everything."""
    shown = items[offset : offset + limit]
    if len(shown) == len(items):
        return shown
    if not shown:
        return partial_list(shown, f"No {what} at offset {offset}: there are only {len(items)}.")
    end = offset + len(shown)
    note = f"Showing {what} {offset + 1}-{end} of {len(items)}."
    if end < len(items):
        note += f" Call again with offset={end} for more."
    return partial_list(shown, note)
