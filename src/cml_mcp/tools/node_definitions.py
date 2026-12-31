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
Node and image definition tools for CML MCP server.
"""

import logging
from typing import Annotated
from urllib.parse import quote

import httpx2
import yaml
from fastmcp import FastMCP
from fastmcp.exceptions import ToolError
from pydantic import Field, SerializeAsAny, ValidationError

from cml_mcp.cml.simple_webserver.schemas.common import DefinitionID, FilePath
from cml_mcp.cml.simple_webserver.schemas.image_definitions import ImageDefinition
from cml_mcp.cml.simple_webserver.schemas.node_definitions import NodeDefinition
from cml_mcp.cml_client import CMLClient
from cml_mcp.tools.dependencies import get_cml_client_dep
from cml_mcp.tools.errors import sanitize_http_error, sanitize_response_validation_error, to_tool_error
from cml_mcp.tools.model_helpers import build_payload, field_from
from cml_mcp.tools.params import Confirm
from cml_mcp.types import SuperSimplifiedNodeDefinitionResponse

logger = logging.getLogger("cml-mcp.tools.node_definitions")


async def get_node_def_details(definition_id: DefinitionID, client: CMLClient) -> NodeDefinition:  # pyright: ignore[reportInvalidTypeForm]
    """
    Get detailed information about a specific node definition by its ID.

    Args:
        did (DefinitionID): The node definition ID.

    Returns:
        NodeDefinition: The node definition details.
    """
    node_definition = await client.get(f"/node_definitions/{definition_id}", params={"json": True})
    # See DEVELOPMENT.md "Object-typed return values" for why this is a dict, not a model instance.
    return NodeDefinition(**node_definition).model_dump(exclude_unset=True)  # pyright: ignore[reportReturnType]


def _parse_node_definition_yaml(definition_yaml: str) -> dict:
    """Parse a node definition YAML document, or raise a ToolError that says what is wrong with it."""
    try:
        body = yaml.safe_load(definition_yaml)
    except yaml.YAMLError as e:
        raise ToolError(f"definition_yaml is not valid YAML: {e}") from e
    if not isinstance(body, dict) or not body.get("id"):
        raise ToolError("definition_yaml must be a YAML mapping with an 'id'.")
    if not body.get("inherited"):
        # CML 2.11 stores a definition without it, but GET /simplified_node_definitions then fails for every node definition.
        raise ToolError("definition_yaml must have an 'inherited' section, or CML can no longer list its node definitions.")
    return body


def register_tools(mcp: FastMCP) -> None:  # noqa: C901
    """Register all node and image definition tools with the FastMCP server."""

    @mcp.tool(
        annotations={
            "title": "Get All CML Node Definitions",
            "readOnlyHint": True,
        },
    )
    async def get_cml_node_definitions() -> SerializeAsAny[list[SuperSimplifiedNodeDefinitionResponse]]:
        """
        List all available node types on this CML server. Returns id, label, general_nature
        (switch/router/server/desktop), and schema_version.

        Use this to discover valid `node_definition` values before calling add_node_to_cml_lab.

        Examples:
        - "What node types can I use in CML?"
        - "List all available device definitions"
        - "Show me the supported routers and switches"
        """

        client = get_cml_client_dep()
        try:
            node_definitions = await client.get("/simplified_node_definitions")
            # See DEVELOPMENT.md "Object-typed return values" for why this is a dict, not a model instance.
            return [
                SuperSimplifiedNodeDefinitionResponse(**nd).model_dump(exclude_unset=True) for nd in node_definitions
            ]  # pyright: ignore[reportReturnType]
        except httpx2.HTTPStatusError as e:
            raise sanitize_http_error(e) from e
        except ValidationError as e:
            raise sanitize_response_validation_error(e, "get_cml_node_definitions") from e
        except Exception as e:
            logger.exception("Error getting CML node definitions")
            raise to_tool_error(e) from e

    @mcp.tool(
        annotations={
            "title": "Get Details About a Node Definition",
            "readOnlyHint": True,
        },
    )
    async def get_node_definition_detail(
        definition_id: DefinitionID,  # pyright: ignore[reportInvalidTypeForm]
    ) -> SerializeAsAny[NodeDefinition]:
        """
        Get full details for one node definition by id: interfaces, default device config,
        boot options, and resource requirements.

        Examples:
        - "Tell me more about the csr1000v node definition"
        - "How many interfaces does iosv have by default?"
        - "What's the default RAM for an ASAv?"
        """
        client = get_cml_client_dep()
        try:
            return await get_node_def_details(definition_id, client)
        except httpx2.HTTPStatusError as e:
            raise sanitize_http_error(e) from e
        except ValidationError as e:
            raise sanitize_response_validation_error(e, "get_node_definition_detail") from e
        except Exception as e:
            logger.exception("Error getting node definition detail for %s", definition_id)
            raise to_tool_error(e) from e

    @mcp.tool(
        annotations={
            "title": "List Uploaded CML Image Files",
            "readOnlyHint": True,
        },
    )
    async def list_cml_uploaded_image_files() -> list[str]:
        """
        List image files in the CML drop folder that no image definition uses yet. Admin only.

        Upload images through the CML UI or virl2_client first, then use this to confirm they arrived and to get
        the exact names for disk_image in create_cml_image_definition.

        Examples:
        - "Which uploaded image files are waiting for an image definition?"
        - "Did my image upload reach CML?"
        """
        client = get_cml_client_dep()
        try:
            if not await client.is_admin():
                raise ValueError("Only CML admin users can list uploaded image files.")
            files = await client.get("/list_image_definition_drop_folder")
            return [str(f) for f in files or []]
        except httpx2.HTTPStatusError as e:
            raise sanitize_http_error(e) from e
        except Exception as e:
            logger.exception("Error listing uploaded image files")
            raise to_tool_error(e) from e

    # Source schema: NodeDefinition (cml/simple_webserver/schemas/node_definitions.py)
    # Not flattened: the definition is deeply nested (device, sim, boot, ui, configuration, inherited),
    # so it is taken as the YAML document CML exports, like create_full_lab_topology takes a topology.
    @mcp.tool(
        annotations={
            "title": "Create a CML Node Definition",
            "readOnlyHint": False,
            "destructiveHint": False,
            "idempotentHint": False,
        },
    )
    async def create_cml_node_definition(
        definition_yaml: Annotated[
            str,
            Field(
                min_length=1,
                description="Node definition YAML as CML exports it (with id, general, device, ui, sim, boot, configuration, inherited).",
            ),
        ],
    ) -> SerializeAsAny[NodeDefinition]:
        """
        Create a node definition (a device type) from YAML. Admin only.

        Create the node definition before its image definition. Ids must be unique; check with get_cml_node_definitions.
        To change an existing definition, use modify_cml_node_definition. Returns the stored node definition.

        Examples:
        - "Add this node definition YAML to CML"
        """
        client = get_cml_client_dep()
        body = _parse_node_definition_yaml(definition_yaml)
        try:
            if not await client.is_admin():
                raise ValueError("Only CML admin users can create node definitions.")
            resp = await client.post("/node_definitions", data=body)
            # See DEVELOPMENT.md "Object-typed return values" for why this is a dict, not a model instance.
            return NodeDefinition(**resp).model_dump(exclude_unset=True)  # pyright: ignore[reportReturnType]
        except httpx2.HTTPStatusError as e:
            raise sanitize_http_error(e) from e
        except ValidationError as e:
            raise sanitize_response_validation_error(e, "create_cml_node_definition") from e
        except Exception as e:
            logger.exception("Error creating node definition")
            raise to_tool_error(e) from e

    # Source schema: NodeDefinition. Takes the whole document, for the same reason as create_cml_node_definition.
    @mcp.tool(
        annotations={
            "title": "Modify a CML Node Definition",
            "readOnlyHint": False,
            "destructiveHint": False,
            "idempotentHint": True,
        },
    )
    async def modify_cml_node_definition(
        definition_yaml: Annotated[
            str, Field(min_length=1, description="Complete node definition YAML. Its id selects the definition to replace.")
        ],
    ) -> SerializeAsAny[NodeDefinition]:
        """
        Replace an existing node definition with the complete YAML given. Admin only.

        Anything missing from the YAML is lost, so start from get_node_definition_detail, change what is needed, and send the
        whole definition back.
        Returns the stored node definition.

        Examples:
        - "Update the bogus-router node definition to use the ide disk driver"
        - "Give the bogus-router node definition 4 GB of RAM by default"
        """
        client = get_cml_client_dep()
        body = _parse_node_definition_yaml(definition_yaml)
        try:
            if not await client.is_admin():
                raise ValueError("Only CML admin users can modify node definitions.")
            resp = await client.put("/node_definitions", data=body)
            # See DEVELOPMENT.md "Object-typed return values" for why this is a dict, not a model instance.
            return NodeDefinition(**resp).model_dump(exclude_unset=True)  # pyright: ignore[reportReturnType]
        except httpx2.HTTPStatusError as e:
            raise sanitize_http_error(e) from e
        except ValidationError as e:
            raise sanitize_response_validation_error(e, "modify_cml_node_definition") from e
        except Exception as e:
            logger.exception("Error modifying node definition %s", body["id"])
            raise to_tool_error(e) from e

    @mcp.tool(
        annotations={
            "title": "Delete a CML Node Definition",
            "readOnlyHint": False,
            "destructiveHint": True,
        },
    )
    async def delete_cml_node_definition(
        definition_id: DefinitionID,  # pyright: ignore[reportInvalidTypeForm]
        confirm: Confirm = False,
    ) -> bool:
        """
        Delete a node definition by id. Admin only.

        CRITICAL: Destructive and irreversible. Call without confirm to preview, ask the user to confirm, then call again with confirm=true.

        Delete the image definitions that use it first.

        Examples:
        - "Delete the bogus-router node definition"
        """
        client = get_cml_client_dep()
        if not confirm:
            raise ToolError(
                f"Irreversibly deletes node definition {definition_id}. Ask the user to confirm, then re-call with confirm=true."
            )
        try:
            if not await client.is_admin():
                raise ValueError("Only CML admin users can delete node definitions.")
            # Ids may contain characters such as '?', which would otherwise cut the path short and delete a different definition.
            await client.delete(f"/node_definitions/{quote(definition_id, safe='')}")
            return True
        except httpx2.HTTPStatusError as e:
            raise sanitize_http_error(e) from e
        except Exception as e:
            logger.exception("Error deleting node definition %s", definition_id)
            raise to_tool_error(e) from e

    # Source schema: ImageDefinition (cml/simple_webserver/schemas/image_definitions.py)
    # Exposed: id (as image_id), node_definition_id, label, disk_image, disk_image_2, disk_image_3, disk_image_4,
    #          description, docker_tag, sha256, efi_boot, ram, cpus, cpu_limit, data_volume, boot_disk_size
    # Omitted: schema_version (server default), read_only (separate endpoint), configuration and pyats (nested; set in the node definition)
    @mcp.tool(
        annotations={
            "title": "Create a CML Image Definition",
            "readOnlyHint": False,
            "destructiveHint": False,
            "idempotentHint": False,
        },
    )
    async def create_cml_image_definition(
        image_id: Annotated[DefinitionID, field_from(ImageDefinition, "id")],  # pyright: ignore[reportInvalidTypeForm]
        node_definition_id: Annotated[
            DefinitionID,  # pyright: ignore[reportInvalidTypeForm]
            field_from(ImageDefinition, "node_definition_id"),
        ],
        label: Annotated[str, field_from(ImageDefinition, "label")],
        disk_image: Annotated[FilePath, field_from(ImageDefinition, "disk_image")],  # pyright: ignore[reportInvalidTypeForm]
        disk_image_2: Annotated[
            FilePath | None,  # pyright: ignore[reportInvalidTypeForm]
            field_from(ImageDefinition, "disk_image_2"),
        ] = None,
        disk_image_3: Annotated[
            FilePath | None,  # pyright: ignore[reportInvalidTypeForm]
            field_from(ImageDefinition, "disk_image_3"),
        ] = None,
        disk_image_4: Annotated[
            FilePath | None,  # pyright: ignore[reportInvalidTypeForm]
            field_from(ImageDefinition, "disk_image_4"),
        ] = None,
        description: Annotated[str, field_from(ImageDefinition, "description")] = "",
        docker_tag: Annotated[str | None, field_from(ImageDefinition, "docker_tag")] = None,
        sha256: Annotated[str | None, field_from(ImageDefinition, "sha256")] = None,
        efi_boot: Annotated[bool | None, field_from(ImageDefinition, "efi_boot")] = None,
        ram: Annotated[int | None, field_from(ImageDefinition, "ram")] = None,
        cpus: Annotated[int | None, field_from(ImageDefinition, "cpus")] = None,
        cpu_limit: Annotated[int | None, field_from(ImageDefinition, "cpu_limit")] = None,
        data_volume: Annotated[int | None, field_from(ImageDefinition, "data_volume")] = None,
        boot_disk_size: Annotated[int | None, field_from(ImageDefinition, "boot_disk_size")] = None,
    ) -> SerializeAsAny[ImageDefinition]:
        """
        Create an image definition that ties uploaded disk files to a node definition. Admin only.

        disk_image and disk_image_2..4 are file names from list_cml_uploaded_image_files, attached in that order.
        Multi-disk images list the boot disk first.
        Optional ram, cpus, cpu_limit, data_volume and boot_disk_size override the node definition defaults.
        To change an existing definition, use modify_cml_image_definition. Returns the stored image definition.

        Examples:
        - "Create image definition bogus-router-1-0 for node definition bogus-router with boot.qcow2 then system.qcow2"
        - "Add an image definition for csr1000v using csr1000v.qcow2"
        """
        client = get_cml_client_dep()
        try:
            if not await client.is_admin():
                raise ValueError("Only CML admin users can create image definitions.")
            payload = build_payload(
                id=image_id,
                node_definition_id=node_definition_id,
                label=label,
                description=description,
                disk_image=disk_image,
                disk_image_2=disk_image_2,
                disk_image_3=disk_image_3,
                disk_image_4=disk_image_4,
                docker_tag=docker_tag,
                sha256=sha256,
                efi_boot=efi_boot,
                ram=ram,
                cpus=cpus,
                cpu_limit=cpu_limit,
                data_volume=data_volume,
                boot_disk_size=boot_disk_size,
            )
            resp = await client.post("/image_definitions", data=payload)
            # See DEVELOPMENT.md "Object-typed return values" for why this is a dict, not a model instance.
            return ImageDefinition(**resp).model_dump(exclude_unset=True)  # pyright: ignore[reportReturnType]
        except httpx2.HTTPStatusError as e:
            raise sanitize_http_error(e) from e
        except ValidationError as e:
            raise sanitize_response_validation_error(e, "create_cml_image_definition") from e
        except Exception as e:
            logger.exception("Error creating image definition %s", image_id)
            raise to_tool_error(e) from e

    # Source schema: ImageDefinition (cml/simple_webserver/schemas/image_definitions.py)
    # Exposed: id (as image_id), node_definition_id, label, description, docker_tag, sha256, efi_boot, ram, cpus, cpu_limit,
    #          data_volume, boot_disk_size, configuration
    # Omitted: disk_image and disk_image_2..4 (CML refuses to change them), schema_version, read_only (separate endpoint), pyats (nested)
    # CML has no PATCH for image definitions, and PUT resets omitted fields, so read, merge and write back. CML never returns
    # configuration, so it can't be merged: the caller has to supply it again to keep it.
    @mcp.tool(
        annotations={
            "title": "Modify a CML Image Definition",
            "readOnlyHint": False,
            "destructiveHint": False,
            "idempotentHint": True,
        },
    )
    async def modify_cml_image_definition(
        image_id: Annotated[DefinitionID, field_from(ImageDefinition, "id")],  # pyright: ignore[reportInvalidTypeForm]
        node_definition_id: Annotated[
            DefinitionID | None,  # pyright: ignore[reportInvalidTypeForm]
            field_from(ImageDefinition, "node_definition_id"),
        ] = None,
        label: Annotated[str | None, field_from(ImageDefinition, "label")] = None,
        description: Annotated[str | None, field_from(ImageDefinition, "description")] = None,
        docker_tag: Annotated[str | None, field_from(ImageDefinition, "docker_tag")] = None,
        sha256: Annotated[str | None, field_from(ImageDefinition, "sha256")] = None,
        efi_boot: Annotated[bool | None, field_from(ImageDefinition, "efi_boot")] = None,
        ram: Annotated[int | None, field_from(ImageDefinition, "ram")] = None,
        cpus: Annotated[int | None, field_from(ImageDefinition, "cpus")] = None,
        cpu_limit: Annotated[int | None, field_from(ImageDefinition, "cpu_limit")] = None,
        data_volume: Annotated[int | None, field_from(ImageDefinition, "data_volume")] = None,
        boot_disk_size: Annotated[int | None, field_from(ImageDefinition, "boot_disk_size")] = None,
        configuration: Annotated[
            str | None,
            Field(description="Default configuration for nodes that use this image. CML resets it on every change unless it is supplied."),
        ] = None,
    ) -> SerializeAsAny[ImageDefinition]:
        """
        Change an existing image definition. Admin only. Fields you don't supply keep their values, except configuration.

        CML never returns an image definition's configuration and resets it to the node definition's default unless it is
        supplied. If the image definition was given its own configuration, ask the user for it and pass it as configuration.

        The disks can't be changed; create a new image definition instead. Fields can be changed but not unset (description can
        be set to an empty string). Returns the stored image definition, without its configuration.

        Examples:
        - "Give image definition bogus-router-1-0 4 GB of RAM"
        - "Relabel the bogus-router-1-0 image definition as Bogus Router 1.0"
        """
        client = get_cml_client_dep()
        changes = build_payload(
            node_definition_id=node_definition_id,
            label=label,
            description=description,
            docker_tag=docker_tag,
            sha256=sha256,
            efi_boot=efi_boot,
            ram=ram,
            cpus=cpus,
            cpu_limit=cpu_limit,
            data_volume=data_volume,
            boot_disk_size=boot_disk_size,
            configuration=configuration,
        )
        if not changes:
            raise ToolError("Nothing to change: supply at least one field besides image_id.")
        try:
            if not await client.is_admin():
                raise ValueError("Only CML admin users can modify image definitions.")
            current = await client.get(f"/image_definitions/{quote(image_id, safe='')}", params={"json": True})
            resp = await client.put("/image_definitions", data=current | changes)
            # See DEVELOPMENT.md "Object-typed return values" for why this is a dict, not a model instance.
            return ImageDefinition(**resp).model_dump(exclude_unset=True)  # pyright: ignore[reportReturnType]
        except httpx2.HTTPStatusError as e:
            raise sanitize_http_error(e) from e
        except ValidationError as e:
            raise sanitize_response_validation_error(e, "modify_cml_image_definition") from e
        except Exception as e:
            logger.exception("Error modifying image definition %s", image_id)
            raise to_tool_error(e) from e

    @mcp.tool(
        annotations={
            "title": "Delete a CML Image Definition",
            "readOnlyHint": False,
            "destructiveHint": True,
        },
    )
    async def delete_cml_image_definition(
        image_id: DefinitionID,  # pyright: ignore[reportInvalidTypeForm]
        confirm: Confirm = False,
    ) -> bool:
        """
        Delete an image definition by id. Admin only.

        CRITICAL: Destructive and irreversible. Call without confirm to preview, ask the user to confirm, then call again with confirm=true.

        The disk files are not deleted: they go back to the list from list_cml_uploaded_image_files.

        Examples:
        - "Delete the bogus-router-1-0 image definition"
        """
        client = get_cml_client_dep()
        if not confirm:
            raise ToolError(f"Irreversibly deletes image definition {image_id}. Ask the user to confirm, then re-call with confirm=true.")
        try:
            if not await client.is_admin():
                raise ValueError("Only CML admin users can delete image definitions.")
            # Ids may contain characters such as '?', which would otherwise cut the path short and delete a different definition.
            await client.delete(f"/image_definitions/{quote(image_id, safe='')}")
            return True
        except httpx2.HTTPStatusError as e:
            raise sanitize_http_error(e) from e
        except Exception as e:
            logger.exception("Error deleting image definition %s", image_id)
            raise to_tool_error(e) from e
