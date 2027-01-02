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
Node management tools for CML MCP server.
"""

import logging
from typing import Annotated

import httpx2
from fastmcp import Context, FastMCP
from fastmcp.exceptions import ToolError
from pydantic import Field, SerializeAsAny, ValidationError

from cml_mcp.cml.simple_webserver.schemas.common import Coordinate, DefinitionID, PinnedComputeID, TagArray, UUID4Type
from cml_mcp.cml.simple_webserver.schemas.nodes import (
    CpuLimit,
    Cpus,
    DiskSpace,
    Node,
    NodeConfigurationContent,
    NodeCreate,
    NodeUpdate,
    Ram,
)
from cml_mcp.cml_client import CMLClient
from cml_mcp.tools.convergence import wait_until_converged
from cml_mcp.tools.dependencies import get_cml_client_dep
from cml_mcp.tools.errors import sanitize_http_error, sanitize_response_validation_error, to_tool_error
from cml_mcp.tools.model_helpers import build_payload, construct_ignoring_nulls, field_from
from cml_mcp.tools.params import DEFAULT_WAIT_TIMEOUT, Confirm, WaitForConvergence, WaitTimeout

logger = logging.getLogger("cml-mcp.tools.nodes")


async def stop_node(lab_id: UUID4Type, node_id: UUID4Type, client: CMLClient) -> None:
    """
    Stop a CML node by its lab ID and node ID.

    Args:
        lab_id (UUID4Type): The lab ID.
        node_id (UUID4Type): The node ID.
        client (CMLClient): The CML client instance.
    """
    await client.put(f"/labs/{lab_id}/nodes/{node_id}/state/stop")


async def wipe_node(lab_id: UUID4Type, node_id: UUID4Type, client: CMLClient) -> None:
    """
    Wipe a CML node by its lab ID and node ID.

    Args:
        lab_id (UUID4Type): The lab ID.
        node_id (UUID4Type): The node ID.
        client (CMLClient): The CML client instance.
    """
    await client.put(f"/labs/{lab_id}/nodes/{node_id}/wipe_disks")


def register_tools(mcp: FastMCP) -> None:  # noqa: C901
    """Register all node-related tools with the FastMCP server."""

    @mcp.tool(
        annotations={
            "title": "Get All Nodes for a CML Lab",
            "readOnlyHint": True,
        },
    )
    async def get_nodes_for_cml_lab(lab_id: UUID4Type) -> SerializeAsAny[list[Node]]:
        """
        List all nodes in a lab by lab UUID. Returns id, label, node_definition, x/y, state,
        and operational data (CPU, RAM, serial consoles). For interfaces, use get_interfaces_for_node.

        Examples:
        - "List all nodes in my CML lab"
        - "What devices are in lab abc123?"
        - "Show me the topology nodes"
        """

        client = get_cml_client_dep()
        try:
            resp = await client.get(f"/labs/{lab_id}/nodes", params={"data": True, "operational": True, "exclude_configurations": True})
            rnodes = []
            for node in list(resp):
                # XXX: Fixup known issues with bad data coming from
                # certain node types.
                if node.get("operational") is not None:
                    if node["operational"].get("vnc_key") == "":
                        node["operational"]["vnc_key"] = None
                    if node["operational"].get("image_definition") == "":
                        node["operational"]["image_definition"] = None
                    if node["operational"].get("serial_consoles") is None:
                        node["operational"]["serial_consoles"] = []
                # See DEVELOPMENT.md "Object-typed return values" for why this is a dict, not a model instance.
                rnodes.append(construct_ignoring_nulls(Node, node).model_dump(exclude_unset=True))
            return rnodes
        except httpx2.HTTPStatusError as e:
            raise sanitize_http_error(e) from e
        except ValidationError as e:
            raise sanitize_response_validation_error(e, "get_nodes_for_cml_lab") from e
        except Exception as e:
            logger.exception("Error getting nodes for CML lab %s", lab_id)
            raise to_tool_error(e) from e

    # Source schema: NodeCreate (cml/simple_webserver/schemas/nodes.py)
    # Exposed: label, x, y, node_definition, image_definition, ram, cpus, cpu_limit, data_volume, boot_disk_size,
    #          tags, configuration, parameters, hide_links, priority, pyats
    # Omitted: (none - all user-meaningful fields exposed)
    @mcp.tool(
        annotations={
            "title": "Add a Node to a CML Lab",
            "readOnlyHint": False,
            "destructiveHint": False,
        },
    )
    async def add_node_to_cml_lab(
        lab_id: UUID4Type,
        node_definition: DefinitionID,  # pyright: ignore[reportInvalidTypeForm]
        label: Annotated[str | None, field_from(NodeCreate, "label")] = None,
        x: Annotated[Coordinate | None, Field(description="Horizontal position on the lab canvas.")] = None,
        y: Annotated[Coordinate | None, Field(description="Vertical position on the lab canvas.")] = None,
        image_definition: Annotated[
            DefinitionID | None,  # pyright: ignore[reportInvalidTypeForm]
            Field(description="Image definition ID to boot. Omit to use the node definition's default image."),
        ] = None,
        ram: Ram = None,
        cpus: Cpus = None,
        cpu_limit: CpuLimit = None,
        data_volume: DiskSpace = None,
        boot_disk_size: DiskSpace = None,
        tags: Annotated[
            TagArray | None,
            Field(description="Tags to attach to the node. CML draws a box (smart annotation) around nodes that share a tag."),
        ] = None,
        configuration: Annotated[str | None, field_from(NodeCreate, "configuration")] = None,
        parameters: Annotated[dict[str, str | None] | None, field_from(NodeCreate, "parameters")] = None,
        hide_links: Annotated[bool | None, field_from(NodeCreate, "hide_links")] = None,
        priority: Annotated[int | None, field_from(NodeCreate, "priority")] = None,
        pyats: Annotated[dict | None, field_from(NodeCreate, "pyats")] = None,
    ) -> UUID4Type:
        """
        Add a node to an existing lab. Returns the new node's UUID. Default interfaces are auto-created.

        Required: lab_id (lab UUID), node_definition (e.g. "alpine", "iosv", "csr1000v" -- discover via get_cml_node_definitions,
        and choose one that has an image installed).
        Optional: label (1-128 chars), x/y coordinates (-15000..15000), image_definition, ram (MB, 1-1048576),
        cpus (1-128), cpu_limit (%, 20-100), data_volume (GB, 0-4096), boot_disk_size (GB, 0-4096),
        tags (list of strings), configuration (string), parameters (dict), hide_links (bool),
        priority (0-10000), pyats (PyATS credentials dict).

        Examples:
        - "Add a CSR1000v router called 'R3' to my lab"
        - "Insert an IOSv switch into the topology"
        - "Add an Alpine node to lab abc123"
        """
        client = get_cml_client_dep()
        try:
            payload = build_payload(
                node_definition=node_definition,
                label=label,
                x=x,
                y=y,
                image_definition=image_definition,
                ram=ram,
                cpus=cpus,
                cpu_limit=cpu_limit,
                data_volume=data_volume,
                boot_disk_size=boot_disk_size,
                tags=tags,
                configuration=configuration,
                parameters=parameters,
                hide_links=hide_links,
                priority=priority,
                pyats=pyats,
            )
            resp = await client.post(
                f"/labs/{lab_id}/nodes",
                params={"populate_interfaces": True},
                data=payload,
            )
            return str(resp["id"])
        except httpx2.HTTPStatusError as e:
            raise sanitize_http_error(e) from e
        except Exception as e:
            logger.exception("Error adding CML node to lab %s", lab_id)
            raise to_tool_error(e) from e

    # Source schema: NodeUpdate (cml/simple_webserver/schemas/nodes.py)
    # Exposed: label, x, y, image_definition, tags, configuration, parameters, ram, cpu_limit, data_volume,
    #          boot_disk_size, hide_links, priority, pyats, cpus, pinned_compute_id
    # Omitted: (none - all user-meaningful fields exposed)
    @mcp.tool(
        annotations={
            "title": "Modify a CML Node",
            "readOnlyHint": False,
            "destructiveHint": False,
            "idempotentHint": True,
        },
    )
    async def modify_cml_node(
        lab_id: UUID4Type,
        node_id: UUID4Type,
        label: Annotated[str | None, field_from(NodeUpdate, "label")] = None,
        x: Annotated[Coordinate | None, field_from(NodeUpdate, "x")] = None,
        y: Annotated[Coordinate | None, field_from(NodeUpdate, "y")] = None,
        image_definition: Annotated[
            DefinitionID | None,  # pyright: ignore[reportInvalidTypeForm]
            field_from(NodeUpdate, "image_definition"),
        ] = None,
        tags: Annotated[TagArray | None, field_from(NodeUpdate, "tags")] = None,
        configuration: Annotated[str | dict | list[dict] | None, field_from(NodeUpdate, "configuration")] = None,
        parameters: Annotated[dict[str, str | None] | None, field_from(NodeUpdate, "parameters")] = None,
        ram: Annotated[Ram, field_from(NodeUpdate, "ram")] = None,
        cpu_limit: Annotated[CpuLimit, field_from(NodeUpdate, "cpu_limit")] = None,
        data_volume: Annotated[DiskSpace, field_from(NodeUpdate, "data_volume")] = None,
        boot_disk_size: Annotated[DiskSpace, field_from(NodeUpdate, "boot_disk_size")] = None,
        hide_links: Annotated[bool | None, field_from(NodeUpdate, "hide_links")] = None,
        priority: Annotated[int | None, field_from(NodeUpdate, "priority")] = None,
        pyats: Annotated[dict[str, str | None] | None, field_from(NodeUpdate, "pyats")] = None,
        cpus: Annotated[Cpus, field_from(NodeUpdate, "cpus")] = None,
        pinned_compute_id: Annotated[PinnedComputeID | None, field_from(NodeUpdate, "pinned_compute_id")] = None,
    ) -> bool:
        """
        Update properties of a node in a lab. Only supplied fields are changed.

        Optional: label, x/y coordinates, image_definition, tags, configuration, parameters, ram, cpu_limit,
        data_volume, boot_disk_size, hide_links, priority, pyats, cpus, pinned_compute_id.

        Examples:
        - "Rename node desktop-1 to desktop-2"
        - "Move node R1 to coordinates x=500, y=300"
        - "Set the RAM and CPU count for node R1"
        """
        client = get_cml_client_dep()
        try:
            payload = build_payload(
                label=label,
                x=x,
                y=y,
                image_definition=image_definition,
                tags=tags,
                configuration=configuration,
                parameters=parameters,
                ram=ram,
                cpu_limit=cpu_limit,
                data_volume=data_volume,
                boot_disk_size=boot_disk_size,
                hide_links=hide_links,
                priority=priority,
                pyats=pyats,
                cpus=cpus,
                pinned_compute_id=pinned_compute_id,
            )
            await client.patch(f"/labs/{lab_id}/nodes/{node_id}", data=payload)
            return True
        except httpx2.HTTPStatusError as e:
            raise sanitize_http_error(e) from e
        except Exception as e:
            logger.exception("Error modifying CML node %s in lab %s", node_id, lab_id)
            raise to_tool_error(e) from e

    @mcp.tool(
        annotations={"title": "Configure a CML Node", "readOnlyHint": False, "destructiveHint": False, "idempotentHint": True},
    )
    async def configure_cml_node(
        lab_id: UUID4Type,
        node_id: UUID4Type,
        config: NodeConfigurationContent,
    ) -> bool:
        """
        Set the day0 (initial boot) configuration of a node by lab and node UUID. CML stores it and the node boots from it
        when it is new or wiped. The `config` is a plain
        string of device CLI commands. Node must be in the DEFINED_ON_CORE state (newly added or wiped).

        Prefer this over starting the node and using send_cli_command -- it is faster and avoids
        needing the node to be running.

        Examples:
        - "Set the initial config for R1 in lab abc123"
        - "Apply this bootstrap config to the ASAv node"
        - "Load the IOS config onto router xyz"
        """
        client = get_cml_client_dep()
        payload = {"configuration": str(config)}
        try:
            await client.patch(f"/labs/{lab_id}/nodes/{node_id}", data=payload)
            return True
        except httpx2.HTTPStatusError as e:
            raise sanitize_http_error(e) from e
        except Exception as e:
            logger.exception("Error configuring CML node %s in lab %s", node_id, lab_id)
            raise to_tool_error(e) from e

    @mcp.tool(
        annotations={"title": "Stop a CML Node", "readOnlyHint": False, "destructiveHint": False, "idempotentHint": True},
    )
    async def stop_cml_node(lab_id: UUID4Type, node_id: UUID4Type) -> bool:
        """
        Stop (power down) a single node by lab and node UUID.

        Examples:
        - "Stop node R1 in my lab"
        - "Power down the firewall"
        - "Shut down node xyz"
        """
        client = get_cml_client_dep()
        try:
            await stop_node(lab_id, node_id, client)
            return True
        except httpx2.HTTPStatusError as e:
            raise sanitize_http_error(e) from e
        except Exception as e:
            logger.exception("Error stopping CML node %s in lab %s", node_id, lab_id)
            raise to_tool_error(e) from e

    @mcp.tool(
        annotations={
            "title": "Start a CML Node",
            "readOnlyHint": False,
            "destructiveHint": False,
            "idempotentHint": True,
        },
    )
    async def start_cml_node(
        lab_id: UUID4Type,
        node_id: UUID4Type,
        ctx: Context,
        wait_for_convergence: WaitForConvergence = False,
        wait_timeout: WaitTimeout = DEFAULT_WAIT_TIMEOUT,
    ) -> bool:
        """
        Start (boot) a single node by lab and node UUID.
        Set wait_for_convergence=true to block until the node reaches a stable state, for at most
        wait_timeout seconds (default 600). If that runs out, an error says the node is still booting.

        Examples:
        - "Start router R1"
        - "Boot the firewall node"
        - "Power on node xyz and wait for convergence"
        """
        client = get_cml_client_dep()
        try:
            await client.put(f"/labs/{lab_id}/nodes/{node_id}/state/start")
            if wait_for_convergence:
                await wait_until_converged(client, f"/labs/{lab_id}/nodes/{node_id}", wait_timeout, ctx)
            return True
        except httpx2.HTTPStatusError as e:
            raise sanitize_http_error(e) from e
        except Exception as e:
            logger.exception("Error starting CML node %s in lab %s", node_id, lab_id)
            raise to_tool_error(e) from e

    @mcp.tool(
        annotations={"title": "Wipe a CML Node", "readOnlyHint": False, "destructiveHint": True, "idempotentHint": True},
    )
    async def wipe_cml_node(lab_id: UUID4Type, node_id: UUID4Type, confirm: Confirm = False) -> bool:
        """
        Wipe a single node's disks by lab and node UUID. Erases all node data. Node must be stopped first.

        CRITICAL: Destructive and irreversible. Call without confirm to preview, ask the user to confirm, then call again with confirm=true.

        Examples:
        - "Wipe node R1"
        - "Reset the firewall node to factory defaults"
        - "Erase the disk on node xyz"
        """
        client = get_cml_client_dep()
        if not confirm:
            raise ToolError(f"Irreversibly wipes node {node_id} in lab {lab_id}. Ask the user to confirm, then re-call with confirm=true.")
        try:
            await wipe_node(lab_id, node_id, client)
            return True
        except httpx2.HTTPStatusError as e:
            raise sanitize_http_error(e) from e
        except Exception as e:
            logger.exception("Error wiping CML node %s in lab %s", node_id, lab_id)
            raise to_tool_error(e) from e

    @mcp.tool(
        annotations={"title": "Delete a node from a CML lab.", "readOnlyHint": False, "destructiveHint": True},
    )
    async def delete_cml_node(lab_id: UUID4Type, node_id: UUID4Type, confirm: Confirm = False) -> bool:
        """
        Delete a node from a lab by lab and node UUID. Auto-stops and wipes the node first.

        CRITICAL: Destructive and irreversible. Call without confirm to preview, ask the user to confirm, then call again with confirm=true.

        Examples:
        - "Delete node R1 from my lab"
        - "Remove the firewall from the topology"
        - "Get rid of node xyz"
        """
        client = get_cml_client_dep()
        if not confirm:
            raise ToolError(
                f"Irreversibly deletes node {node_id} from lab {lab_id}. Ask the user to confirm, then re-call with confirm=true."
            )
        try:
            await stop_node(lab_id, node_id, client)  # Ensure the node is stopped before deletion
            await wipe_node(lab_id, node_id, client)
            await client.delete(f"/labs/{lab_id}/nodes/{node_id}")
            return True
        except httpx2.HTTPStatusError as e:
            raise sanitize_http_error(e) from e
        except Exception as e:
            logger.exception("Error deleting CML node %s in lab %s", node_id, lab_id)
            raise to_tool_error(e) from e

    @mcp.tool(annotations={"title": "Extract day0 configuration from a CML node", "readOnlyHint": False, "destructiveHint": False})
    async def extract_cml_node_configuration(lab_id: UUID4Type, node_id: UUID4Type) -> bool:
        """
        Copy a running node's current configuration into its day0 configuration, by lab and node UUID. The day0 configuration is
        stored on the CML controller, not on the device. It is the one configure_cml_node sets: the node boots from it after a wipe,
        and exports and clones include it.
        Node must be BOOTED. Not all node types support this; if unsupported, an error is returned. Returns true, not the configuration.

        - Does NOT save the configuration on the device itself. It does not replace "write memory" or "copy running-config
          startup-config". If the device should keep its changes across a reload, run "write memory" with send_cli_command.
        - REPLACES the stored day0 configuration, including any comments in it, and keeps no copy. If the old one may matter, save it
          with download_lab_topology first.
        - Saves only what the device shows in its running configuration. On IOS switches in VTP server mode (the usual default)
          that leaves out VLAN definitions: VLAN names, and possibly whole VLANs, are missing after a wipe or in a clone. Tell the user.
        - Also saves the console settings the CLI tools apply when they connect, such as "no logging console" and "exec-timeout 0 0".
          With those, log messages no longer appear on the console on later boots.

        Examples:
        - "Update R1's day0 config in CML with its running config"
        - "Extract the day0 config from node R1"
        - "Keep the changes I made on R1 after a wipe"
        """
        client = get_cml_client_dep()
        try:
            await client.put(f"/labs/{lab_id}/nodes/{node_id}/extract_configuration")
            return True
        except httpx2.HTTPStatusError as e:
            raise sanitize_http_error(e) from e
        except Exception as e:
            logger.exception("Error extracting configuration for CML node %s in lab %s", node_id, lab_id)
            raise to_tool_error(e) from e
