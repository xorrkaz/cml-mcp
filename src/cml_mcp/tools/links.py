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
Link management tools for CML MCP server.
"""

import logging
from typing import Annotated

import httpx2
from fastmcp import FastMCP
from fastmcp.exceptions import ToolError
from pydantic import SerializeAsAny, ValidationError

from cml_mcp.cml.simple_webserver.schemas.common import UUID4Type
from cml_mcp.cml.simple_webserver.schemas.links import LinkConditionConfiguration, LinkCreate, LinkResponse
from cml_mcp.tools.dependencies import get_cml_client_dep
from cml_mcp.tools.errors import sanitize_http_error, sanitize_response_validation_error, to_tool_error
from cml_mcp.tools.model_helpers import build_payload, field_from

logger = logging.getLogger("cml-mcp.tools.links")


def register_tools(mcp: FastMCP) -> None:
    """Register all link-related tools with the FastMCP server."""

    # Source schema: LinkCreate (cml/simple_webserver/schemas/links.py)
    # Exposed: src_int, dst_int
    # Omitted: (none - all fields exposed)
    @mcp.tool(
        annotations={
            "title": "Connect Two Nodes in a CML Lab",
            "readOnlyHint": False,
            "destructiveHint": False,
        },
    )
    async def connect_two_nodes(
        lab_id: UUID4Type,
        src_int: Annotated[UUID4Type, field_from(LinkCreate, "src_int")],
        dst_int: Annotated[UUID4Type, field_from(LinkCreate, "dst_int")],
    ) -> UUID4Type:
        """
        Create a link between two interfaces in the same lab. Returns the new link's UUID.

        Required: src_int (source interface UUID) and dst_int (destination interface UUID).
        Get interface UUIDs from get_interfaces_for_node.

        Examples:
        - "Connect router R1 to switch SW1"
        - "Link the firewall to the core router"
        - "Wire R1 Gi0/0 to R2 Gi0/0"
        """

        client = get_cml_client_dep()
        try:
            payload = build_payload(src_int=str(src_int), dst_int=str(dst_int))
            resp = await client.post(f"/labs/{lab_id}/links", data=payload)
            return str(resp["id"])
        except httpx2.HTTPStatusError as e:
            raise sanitize_http_error(e) from e
        except Exception as e:
            logger.exception("Error creating link between %s and %s", src_int, dst_int)
            raise to_tool_error(e) from e

    @mcp.tool(
        annotations={
            "title": "Get All Links for a CML Lab",
            "readOnlyHint": True,
        },
    )
    async def get_all_links_for_lab(lab_id: UUID4Type) -> SerializeAsAny[list[LinkResponse]]:
        """
        List all links in a lab by lab UUID. Returns id, label, interface_a, interface_b,
        node_a, node_b, state, and link_capture_key (for packet capture).

        Examples:
        - "Show all links in lab abc123"
        - "List the connections in my topology"
        - "What's wired up in my OSPF lab?"
        """
        client = get_cml_client_dep()
        try:
            resp = await client.get(f"/labs/{lab_id}/links", params={"data": True})
            # See DEVELOPMENT.md "Object-typed return values" for why this is a dict, not a model instance.
            return [LinkResponse(**link).model_dump(exclude_unset=True) for link in resp]  # pyright: ignore[reportReturnType]
        except httpx2.HTTPStatusError as e:
            raise sanitize_http_error(e) from e
        except ValidationError as e:
            raise sanitize_response_validation_error(e, "get_all_links_for_lab") from e
        except Exception as e:
            logger.exception("Error getting links for lab %s", lab_id)
            raise to_tool_error(e) from e

    # Source schema: LinkConditionConfiguration (cml/simple_webserver/schemas/links.py)
    # Exposed: enabled, bandwidth, latency, delay_corr, limit, loss, loss_corr, gap, duplicate,
    #          duplicate_corr, jitter, reorder_prob, reorder_corr, corrupt_prob, corrupt_corr
    # Omitted: (none - all fields exposed)
    @mcp.tool(
        annotations={"title": "Apply Link Conditioning", "readOnlyHint": False, "destructiveHint": False, "idempotentHint": True},
    )
    async def apply_link_conditioning(
        lab_id: UUID4Type,
        link_id: UUID4Type,
        enabled: Annotated[bool | None, field_from(LinkConditionConfiguration, "enabled")] = None,
        bandwidth: Annotated[int | None, field_from(LinkConditionConfiguration, "bandwidth")] = None,
        latency: Annotated[int | None, field_from(LinkConditionConfiguration, "latency")] = None,
        delay_corr: Annotated[float | None, field_from(LinkConditionConfiguration, "delay_corr")] = None,
        limit: Annotated[int | None, field_from(LinkConditionConfiguration, "limit")] = None,
        loss: Annotated[float | None, field_from(LinkConditionConfiguration, "loss")] = None,
        loss_corr: Annotated[float | None, field_from(LinkConditionConfiguration, "loss_corr")] = None,
        gap: Annotated[int | None, field_from(LinkConditionConfiguration, "gap")] = None,
        duplicate: Annotated[float | None, field_from(LinkConditionConfiguration, "duplicate")] = None,
        duplicate_corr: Annotated[float | None, field_from(LinkConditionConfiguration, "duplicate_corr")] = None,
        jitter: Annotated[int | None, field_from(LinkConditionConfiguration, "jitter")] = None,
        reorder_prob: Annotated[float | None, field_from(LinkConditionConfiguration, "reorder_prob")] = None,
        reorder_corr: Annotated[float | None, field_from(LinkConditionConfiguration, "reorder_corr")] = None,
        corrupt_prob: Annotated[float | None, field_from(LinkConditionConfiguration, "corrupt_prob")] = None,
        corrupt_corr: Annotated[float | None, field_from(LinkConditionConfiguration, "corrupt_corr")] = None,
    ) -> bool:
        """
        Apply network impairment to a link (bandwidth limit, latency, loss, jitter, etc.) by
        lab and link UUID. Omitted fields keep their existing value.

        Optional: enabled (bool), bandwidth (kbps, 0-10M), latency (ms, 0-10K), loss (%, 0-100),
        jitter (ms, 0-10K), duplicate (%), corrupt_prob (%), gap (ms), limit (ms),
        reorder_prob (%), delay_corr/loss_corr/duplicate_corr/reorder_corr/corrupt_corr (%).

        Examples:
        - "Add 100ms latency to the link between R1 and R2"
        - "Limit the WAN link to 1 Mbps with 1% packet loss"
        - "Simulate a flaky connection on link xyz"
        """
        client = get_cml_client_dep()
        try:
            payload = build_payload(
                enabled=enabled,
                bandwidth=bandwidth,
                latency=latency,
                delay_corr=delay_corr,
                limit=limit,
                loss=loss,
                loss_corr=loss_corr,
                gap=gap,
                duplicate=duplicate,
                duplicate_corr=duplicate_corr,
                jitter=jitter,
                reorder_prob=reorder_prob,
                reorder_corr=reorder_corr,
                corrupt_prob=corrupt_prob,
                corrupt_corr=corrupt_corr,
            )
            await client.patch(f"/labs/{lab_id}/links/{link_id}/condition", data=payload)
            return True
        except httpx2.HTTPStatusError as e:
            raise sanitize_http_error(e) from e
        except Exception as e:
            logger.exception("Error conditioning link %s in lab %s", link_id, lab_id)
            raise to_tool_error(e) from e

    @mcp.tool(
        annotations={
            "title": "Start a CML Link",
            "readOnlyHint": False,
            "destructiveHint": False,
            "idempotentHint": True,
        },
    )
    async def start_cml_link(lab_id: UUID4Type, link_id: UUID4Type) -> bool:
        """
        Start a link (enable connectivity) by lab and link UUID.

        Examples:
        - "Start the link between R1 and R2"
        - "Enable link xyz"
        - "Bring up the WAN connection"
        """
        client = get_cml_client_dep()
        try:
            await client.put(f"/labs/{lab_id}/links/{link_id}/state/start")
            return True
        except httpx2.HTTPStatusError as e:
            raise sanitize_http_error(e) from e
        except Exception as e:
            logger.exception("Error starting CML link %s in lab %s", link_id, lab_id)
            raise to_tool_error(e) from e

    @mcp.tool(
        annotations={
            "title": "Stop a CML Link",
            "readOnlyHint": False,
            "destructiveHint": False,
            "idempotentHint": True,
        },
    )
    async def stop_cml_link(lab_id: UUID4Type, link_id: UUID4Type) -> bool:
        """
        Stop a link (disable connectivity, simulate cable pull) by lab and link UUID.

        Examples:
        - "Stop the link between R1 and R2"
        - "Disable link xyz"
        - "Simulate a cable pull on the WAN link"
        """
        client = get_cml_client_dep()
        try:
            await client.put(f"/labs/{lab_id}/links/{link_id}/state/stop")
            return True
        except httpx2.HTTPStatusError as e:
            raise sanitize_http_error(e) from e
        except Exception as e:
            logger.exception("Error stopping CML link %s in lab %s", link_id, lab_id)
            raise to_tool_error(e) from e

    @mcp.tool(
        annotations={
            "title": "Connect a CML Link",
            "readOnlyHint": False,
            "destructiveHint": False,
            "idempotentHint": True,
        },
    )
    async def connect_cml_link(lab_id: UUID4Type, link_id: UUID4Type) -> bool:
        """
        Connect a link (bring up both ends of the link) by lab and link UUID.  This may be needed if a
        link is added to a node that is already running to ensure both endpoint interfaces are running.

        Examples:
        - "Connect the link between R1 and R2"
        - "Establish link xyz"
        - "Bring up the WAN connection"
        """
        client = get_cml_client_dep()
        try:
            link_details = await client.get(f"/labs/{lab_id}/links/{link_id}")
            for intf in (link_details["interface_a"], link_details["interface_b"]):
                await client.put(f"/labs/{lab_id}/interfaces/{intf}/state/start")
            return True
        except httpx2.HTTPStatusError as e:
            raise sanitize_http_error(e) from e
        except Exception as e:
            logger.exception("Error connecting CML link %s in lab %s", link_id, lab_id)
            raise to_tool_error(e) from e

    @mcp.tool(
        annotations={
            "title": "Disconnect a CML Link",
            "readOnlyHint": False,
            "destructiveHint": False,
            "idempotentHint": True,
        },
    )
    async def disconnect_cml_link(lab_id: UUID4Type, link_id: UUID4Type) -> bool:
        """
        Disconnect a link (bring down both ends of the link) by lab and link UUID.

        Examples:
        - "Disconnect the link between R1 and R2"
        - "Tear down link xyz"
        - "Bring down the WAN connection"
        """
        client = get_cml_client_dep()
        try:
            link_details = await client.get(f"/labs/{lab_id}/links/{link_id}")
            if link_details["state"] != "STARTED":
                raise ToolError("Link must be started before it can be disconnected")
            for intf in (link_details["interface_a"], link_details["interface_b"]):
                await client.put(f"/labs/{lab_id}/interfaces/{intf}/state/stop")
            return True
        except httpx2.HTTPStatusError as e:
            raise sanitize_http_error(e) from e
        except Exception as e:
            logger.exception("Error disconnecting CML link %s in lab %s", link_id, lab_id)
            raise to_tool_error(e) from e
