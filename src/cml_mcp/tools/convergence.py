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
Bounded wait for CML labs and nodes to finish booting.
"""

import asyncio
import time

from fastmcp import Context
from fastmcp.exceptions import ToolError

from cml_mcp.cml_client import CMLClient

POLL_INTERVAL = 3  # seconds


async def wait_until_converged(client: CMLClient, path: str, timeout: int, ctx: Context) -> None:
    """
    Poll {path}/check_if_converged until it is true, reporting progress so that clients keep the call alive.

    Raises a ToolError after timeout seconds. The start itself has succeeded by then, so the message says not to repeat it.
    """
    start = time.monotonic()
    while not await client.get(f"{path}/check_if_converged"):
        elapsed = time.monotonic() - start
        if elapsed >= timeout:
            raise ToolError(
                f"Started, but still booting after {timeout} seconds. Booting continues in CML, so do not start it again. "
                "Check node states with get_nodes_for_cml_lab, or read get_console_log if a node seems stuck."
            )
        await ctx.report_progress(elapsed, timeout, "Waiting for nodes to boot")
        await asyncio.sleep(min(POLL_INTERVAL, timeout - elapsed))
