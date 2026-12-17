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
Image onboarding tools for CML MCP server: upload image files, and create node and image definitions.
"""

import asyncio
import contextlib
import hashlib
import logging
import os
import re
import tempfile
import threading
from pathlib import Path
from typing import Annotated
from urllib.parse import parse_qs, urlsplit

import httpx2
import yaml
from fastmcp import FastMCP
from fastmcp.exceptions import ToolError
from pydantic import Field, SerializeAsAny, ValidationError
from virl2_client.models.node_image_definition import EXTENSION_LIST, MAX_UPLOAD_SIZE_BYTES, TARGZ

from cml_mcp.cml.simple_webserver.schemas.common import DefinitionID, FilePath
from cml_mcp.cml.simple_webserver.schemas.image_definitions import ImageDefinition
from cml_mcp.cml.simple_webserver.schemas.node_definitions import NodeDefinition
from cml_mcp.cml_client import CMLClient
from cml_mcp.settings import TransportEnum, settings
from cml_mcp.tools.dependencies import get_cml_client_dep
from cml_mcp.tools.errors import sanitize_http_error, sanitize_response_validation_error
from cml_mcp.tools.model_helpers import build_payload, field_from
from cml_mcp.types import ImageUploadResult

logger = logging.getLogger("cml-mcp.tools.image_management")

# Same limits virl2_client enforces in NodeImageDefinitions.upload_image_file.
IMAGE_EXTENSIONS: tuple[str, ...] = tuple(EXTENSION_LIST)
MAX_IMAGE_BYTES: int = MAX_UPLOAD_SIZE_BYTES
_IMAGE_NAME_RE = re.compile(r"^[A-Za-z0-9._-]+$")
QCOW2_MAGIC = b"QFI\xfb"

DOWNLOAD_CHUNK_BYTES = 1024 * 1024
DOWNLOAD_MAX_REDIRECTS = 10
DOWNLOAD_TIMEOUT = httpx2.Timeout(connect=30.0, read=600.0, write=60.0, pool=30.0)

# Tests replace this with httpx2.MockTransport; None means the default network transport.
_download_transport: httpx2.AsyncBaseTransport | None = None

# virl2_client's upload prints a progress bar to stdout, which would corrupt the stdio MCP stream.
# Uploads run one at a time so the process-wide stdout redirect below cannot interleave.
_upload_lock = threading.Lock()

_DRIVE_FILE_PATH_RE = re.compile(r"^/(?:u/\d+/)?file/d/([A-Za-z0-9_-]+)")
_DRIVE_ID_RE = re.compile(r"^[A-Za-z0-9_-]+$")


def image_extension(name: str) -> str | None:
    """Return the CML image extension of ``name`` (``.tar.gz`` counts as one), or None if unsupported."""
    if name.endswith(TARGZ):
        return TARGZ
    suffix = Path(name).suffix
    return suffix if suffix in IMAGE_EXTENSIONS else None


def validate_image_filename(name: str) -> str:
    """Check a CML image file name: allowed characters and an allowed extension. Returns the name."""
    if not name or name in (".", "..") or not _IMAGE_NAME_RE.match(name):
        raise ValueError(f"Image file name '{name}' is invalid: use only letters, digits, '.', '_' and '-'.")
    extension = image_extension(name)
    if extension is None or name == extension:
        raise ValueError(f"Image file name '{name}' must end in one of: {', '.join(IMAGE_EXTENSIONS)}.")
    return name


def google_drive_direct_url(url: str) -> str:
    """Turn a Google Drive share link into a direct-download URL; return any other URL unchanged.

    The ``confirm=t`` form skips the virus-scan warning page Drive shows for large files.
    """
    parts = urlsplit(url)
    if (parts.hostname or "").lower() != "drive.google.com":
        return url
    file_id = None
    match = _DRIVE_FILE_PATH_RE.match(parts.path)
    if match:
        file_id = match.group(1)
    elif parts.path in ("/open", "/uc"):
        ids = parse_qs(parts.query).get("id")
        if ids and _DRIVE_ID_RE.match(ids[0]):
            file_id = ids[0]
    if file_id is None:
        return url
    return f"https://drive.usercontent.google.com/download?id={file_id}&export=download&confirm=t"


def check_download_url(url: str, allowed_hosts: list[str]) -> None:
    """Refuse a download URL that isn't HTTPS or whose host isn't on the allow list."""
    parts = urlsplit(url)
    if parts.scheme.lower() != "https":
        raise ValueError(f"Only HTTPS URLs are allowed (got scheme '{parts.scheme or 'none'}').")
    host = (parts.hostname or "").lower().rstrip(".")
    if not host or host not in allowed_hosts:
        raise ValueError(f"Host '{host or url}' is not in CML_IMAGE_URL_ALLOWED_HOSTS.")


def _resolve_local_image(local_path: str) -> Path:
    """Resolve the local file to upload, enforcing CML_IMAGE_UPLOAD_DIR when it applies."""
    upload_dir = settings.cml_image_upload_dir
    if settings.cml_mcp_transport == TransportEnum.HTTP and not upload_dir:
        raise ValueError(
            "upload_cml_image_file is disabled in HTTP mode until the server sets CML_IMAGE_UPLOAD_DIR. "
            "Use upload_cml_image_from_url, or ask the server operator to set it."
        )
    path = Path(local_path).expanduser().resolve()
    if upload_dir:
        root = Path(upload_dir).expanduser().resolve()
        if not path.is_relative_to(root):
            raise ValueError(f"'{local_path}' is outside the allowed upload directory {root}.")
    if not path.is_file():
        raise FileNotFoundError(f"Image file not found on the MCP server host: {local_path}")
    return path


def _upload_sync(client: CMLClient, path: Path, name: str) -> None:
    """Upload a file through virl2_client, which streams the multipart body from disk."""
    with _upload_lock, open(os.devnull, "w") as devnull, contextlib.redirect_stdout(devnull):
        client.vclient.definitions.upload_image_file(str(path), rename=name)


async def upload_local_image(client: CMLClient, path: Path, name: str) -> int:
    """Validate and upload ``path`` to the CML drop folder as ``name``. Returns the size in bytes."""
    validate_image_filename(name)
    if image_extension(path.name) != image_extension(name):
        raise ValueError(f"'{name}' must keep the source file's extension ({image_extension(path.name) or path.suffix or 'none'}).")
    size = path.stat().st_size
    if size > MAX_IMAGE_BYTES:
        raise ValueError(f"The file is {size} bytes; CML accepts at most {MAX_IMAGE_BYTES} bytes.")
    # virl2_client's upload is synchronous; run it off the event loop.
    await asyncio.to_thread(_upload_sync, client, path, name)
    return size


async def download_image(url: str, dest: Path, filename: str, allowed_hosts: list[str], sha256: str | None = None) -> tuple[int, str]:
    """Stream ``url`` into the open-able path ``dest``, following allowed redirects only.

    Returns (size in bytes, sha256 hex). Raises ValueError on any refused or invalid download.
    """
    check_qcow2 = image_extension(filename) in (".qcow2", ".qcow")
    async with httpx2.AsyncClient(transport=_download_transport, timeout=DOWNLOAD_TIMEOUT, follow_redirects=False) as http:
        for _ in range(DOWNLOAD_MAX_REDIRECTS + 1):
            check_download_url(url, allowed_hosts)
            async with http.stream("GET", url) as resp:
                if resp.is_redirect:
                    url = str(resp.url.join(resp.headers.get("location", "")))
                    continue
                if resp.status_code >= 400:
                    raise ValueError(f"The download failed with HTTP {resp.status_code}.")
                content_type = resp.headers.get("content-type", "").split(";")[0].strip().lower()
                if content_type == "text/html":
                    raise ValueError(
                        "The link returned a web page, not a file. Check that the link is public "
                        "(for Google Drive: 'Anyone with the link') and that Drive's download quota wasn't exceeded."
                    )
                declared = resp.headers.get("content-length")
                if declared and declared.isdigit() and int(declared) > MAX_IMAGE_BYTES:
                    raise ValueError(f"The file is {declared} bytes; CML accepts at most {MAX_IMAGE_BYTES} bytes.")
                return await _stream_to_file(resp, dest, check_qcow2, sha256)
    raise ValueError(f"Too many redirects (more than {DOWNLOAD_MAX_REDIRECTS}).")


async def _stream_to_file(resp: httpx2.Response, dest: Path, check_qcow2: bool, sha256: str | None) -> tuple[int, str]:
    digest = hashlib.sha256()
    total = 0
    head = b""
    with open(dest, "wb") as out:
        async for chunk in resp.aiter_bytes(DOWNLOAD_CHUNK_BYTES):
            total += len(chunk)
            if total > MAX_IMAGE_BYTES:
                raise ValueError(f"The download passed the {MAX_IMAGE_BYTES}-byte limit and was stopped.")
            if check_qcow2 and len(head) < len(QCOW2_MAGIC):
                head += chunk[: len(QCOW2_MAGIC) - len(head)]
                if len(head) == len(QCOW2_MAGIC) and head != QCOW2_MAGIC:
                    raise ValueError("The downloaded file is not a qcow2 image (bad magic bytes).")
            digest.update(chunk)
            await asyncio.to_thread(out.write, chunk)
    if check_qcow2 and head != QCOW2_MAGIC:
        raise ValueError("The downloaded file is not a qcow2 image (too short).")
    actual = digest.hexdigest()
    if sha256 and actual != sha256.lower():
        raise ValueError(f"SHA-256 mismatch: expected {sha256.lower()}, got {actual}. Nothing was uploaded.")
    return total, actual


def register_tools(mcp: FastMCP) -> None:
    """Register all image onboarding tools with the FastMCP server."""

    @mcp.tool(
        annotations={
            "title": "Upload an Image File to CML",
            "readOnlyHint": False,
            "destructiveHint": False,
            "idempotentHint": False,
        },
    )
    async def upload_cml_image_file(
        local_path: Annotated[str, Field(min_length=1, description="Absolute path of the image file on the MCP server host.")],
        rename: Annotated[
            str | None,
            Field(
                min_length=1,
                max_length=255,
                pattern=r"^[A-Za-z0-9._-]+$",
                description="Optional file name to use on CML. Must keep the source file's extension.",
            ),
        ] = None,
    ) -> SerializeAsAny[ImageUploadResult]:
        """
        Upload a disk image from the MCP server host into the CML image drop folder. Admin only.

        Accepted extensions: .qcow2, .qcow, .iol, .tar, .tar.gz. Convert other formats first (for example ISO to qcow2).
        The file must be readable by the MCP server: a file the user attached in chat works only when the server runs
        on the same machine as the client. Otherwise use upload_cml_image_from_url.
        Returns the CML file name and size. Use the file name as disk_image in create_cml_image_definition.

        Examples:
        - "Upload /images/veos-lab.qcow2 to CML"
        - "Upload the Aboot qcow2 I attached as aboot-veos.qcow2"
        """
        client = get_cml_client_dep()
        try:
            if not await client.is_admin():
                raise ValueError("Only CML admin users can upload image files.")
            path = _resolve_local_image(local_path)
            name = rename if rename is not None else path.name
            size = await upload_local_image(client, path, name)
            # See DEVELOPMENT.md "Object-typed return values" for why this is a dict, not a model instance.
            return ImageUploadResult(filename=name, size_bytes=size).model_dump(exclude_none=True)
        except httpx2.HTTPStatusError as e:
            raise sanitize_http_error(e) from e
        except Exception as e:
            logger.exception("Error uploading image file %s", local_path)
            raise ToolError(e) from e

    @mcp.tool(
        annotations={
            "title": "Upload an Image to CML from a URL",
            "readOnlyHint": False,
            "destructiveHint": False,
            "idempotentHint": False,
            "openWorldHint": True,
        },
    )
    async def upload_cml_image_from_url(
        url: Annotated[
            str, Field(min_length=1, description="HTTPS link that returns the file itself, such as a public Google Drive link.")
        ],
        filename: Annotated[
            str,
            Field(
                min_length=1,
                max_length=255,
                pattern=r"^[A-Za-z0-9._-]+$",
                description="File name to use on CML, ending in .qcow2, .qcow, .iol, .tar or .tar.gz.",
            ),
        ],
        sha256: Annotated[
            str | None,
            Field(pattern=r"^[a-fA-F0-9]{64}$", description="Optional expected SHA-256; the upload is aborted on a mismatch."),
        ] = None,
    ) -> SerializeAsAny[ImageUploadResult]:
        """
        Download an image from an HTTPS link and upload it into the CML image drop folder. Admin only.

        Works only for hosts the server operator listed in CML_IMAGE_URL_ALLOWED_HOSTS; disabled when that is empty.
        Google Drive share links (set to "Anyone with the link") are converted to direct downloads automatically.
        Private Drive files, sign-in pages and web pages are refused. Very large Drive downloads can be cut off after about an hour.
        Returns the CML file name, size and SHA-256.

        Examples:
        - "Upload the vEOS image from this Drive link as veos-lab.qcow2"
        - "Fetch https://files.example.com/aboot.qcow2 into CML and check its sha256 is 1a2b…"
        """
        client = get_cml_client_dep()
        tmp_path: Path | None = None
        try:
            if not await client.is_admin():
                raise ValueError("Only CML admin users can upload image files.")
            allowed_hosts = settings.cml_image_url_allowed_hosts
            if not allowed_hosts:
                raise ValueError("URL downloads are disabled: the server operator has not set CML_IMAGE_URL_ALLOWED_HOSTS.")
            validate_image_filename(filename)
            extension = image_extension(filename)
            fd, tmp_name = tempfile.mkstemp(prefix="cml-mcp-", suffix=extension, dir=settings.cml_image_download_dir)
            os.close(fd)
            tmp_path = Path(tmp_name)
            _, digest = await download_image(google_drive_direct_url(url), tmp_path, filename, allowed_hosts, sha256)
            size = await upload_local_image(client, tmp_path, filename)
            # See DEVELOPMENT.md "Object-typed return values" for why this is a dict, not a model instance.
            return ImageUploadResult(filename=filename, size_bytes=size, sha256=digest).model_dump(exclude_none=True)
        except httpx2.HTTPStatusError as e:
            raise sanitize_http_error(e) from e
        except httpx2.TimeoutException as e:
            raise ToolError("The download timed out. Try again, or upload the file from the MCP server host instead.") from e
        except Exception as e:
            logger.exception("Error uploading image from URL")
            raise ToolError(e) from e
        finally:
            if tmp_path is not None:
                tmp_path.unlink(missing_ok=True)

    @mcp.tool(
        annotations={
            "title": "List Uploaded CML Image Files",
            "readOnlyHint": True,
        },
    )
    async def list_cml_uploaded_image_files() -> list[str]:
        """
        List image files in the CML drop folder that no image definition uses yet. Admin only.

        Use it after an upload to confirm the file arrived, and to get the exact name for disk_image.

        Examples:
        - "Which uploaded image files are waiting for an image definition?"
        - "Did my vEOS upload reach CML?"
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
            raise ToolError(e) from e

    # Source schema: NodeDefinition (cml/simple_webserver/schemas/node_definitions.py)
    # Not flattened: the definition is deeply nested (device, sim, boot, ui, configuration, inherited),
    # so it is taken as the YAML document CML exports, like create_full_lab_topology takes a topology.
    @mcp.tool(
        annotations={
            "title": "Create or Update a CML Node Definition",
            "readOnlyHint": False,
            "destructiveHint": False,
            "idempotentHint": False,
        },
    )
    async def create_cml_node_definition(
        definition_yaml: Annotated[
            str, Field(min_length=1, description="Node definition YAML as CML exports it (with id, general, device, ui, sim).")
        ],
        update: Annotated[bool, Field(description="True to replace an existing node definition with the same id.")] = False,
    ) -> SerializeAsAny[NodeDefinition]:
        """
        Create a node definition (a device type) from YAML, or update one with update=true. Admin only.

        Create the node definition before its image definition. Ids must be unique; check with get_cml_node_definitions.
        Returns the stored node definition.

        Examples:
        - "Add this Arista vEOS node definition YAML to CML"
        - "Update the veos node definition to use the ide disk driver"
        """
        client = get_cml_client_dep()
        try:
            if not await client.is_admin():
                raise ValueError("Only CML admin users can create node definitions.")
            try:
                body = yaml.safe_load(definition_yaml)
            except yaml.YAMLError as e:
                raise ValueError(f"definition_yaml is not valid YAML: {e}") from e
            if not isinstance(body, dict) or not body.get("id"):
                raise ValueError("definition_yaml must be a YAML mapping with an 'id'.")
            if update:
                resp = await client.put("/node_definitions", data=body)
            else:
                resp = await client.post("/node_definitions", data=body)
            # See DEVELOPMENT.md "Object-typed return values" for why this is a dict, not a model instance.
            return NodeDefinition(**resp).model_dump(exclude_unset=True)
        except httpx2.HTTPStatusError as e:
            raise sanitize_http_error(e) from e
        except ValidationError as e:
            raise sanitize_response_validation_error(e, "create_cml_node_definition") from e
        except Exception as e:
            logger.exception("Error creating node definition")
            raise ToolError(e) from e

    # Source schema: ImageDefinition (cml/simple_webserver/schemas/image_definitions.py)
    # Exposed: id (as image_id), node_definition_id, label, disk_image, disk_image_2, disk_image_3, disk_image_4,
    #          description, docker_tag, sha256, efi_boot, ram, cpus, cpu_limit, data_volume, boot_disk_size
    # Omitted: schema_version (server default), read_only (separate endpoint), configuration and pyats (nested; set in the node definition)
    @mcp.tool(
        annotations={
            "title": "Create or Update a CML Image Definition",
            "readOnlyHint": False,
            "destructiveHint": False,
            "idempotentHint": False,
        },
    )
    async def create_cml_image_definition(
        image_id: Annotated[DefinitionID, field_from(ImageDefinition, "id")],  # pyright: ignore[reportInvalidTypeForm]
        node_definition_id: Annotated[
            DefinitionID, field_from(ImageDefinition, "node_definition_id")
        ],  # pyright: ignore[reportInvalidTypeForm]
        label: Annotated[str, field_from(ImageDefinition, "label")],
        disk_image: Annotated[FilePath, field_from(ImageDefinition, "disk_image")],  # pyright: ignore[reportInvalidTypeForm]
        disk_image_2: Annotated[
            FilePath | None, field_from(ImageDefinition, "disk_image_2")
        ] = None,  # pyright: ignore[reportInvalidTypeForm]
        disk_image_3: Annotated[
            FilePath | None, field_from(ImageDefinition, "disk_image_3")
        ] = None,  # pyright: ignore[reportInvalidTypeForm]
        disk_image_4: Annotated[
            FilePath | None, field_from(ImageDefinition, "disk_image_4")
        ] = None,  # pyright: ignore[reportInvalidTypeForm]
        description: Annotated[str, field_from(ImageDefinition, "description")] = "",
        docker_tag: Annotated[str | None, field_from(ImageDefinition, "docker_tag")] = None,
        sha256: Annotated[str | None, field_from(ImageDefinition, "sha256")] = None,
        efi_boot: Annotated[bool | None, field_from(ImageDefinition, "efi_boot")] = None,
        ram: Annotated[int | None, field_from(ImageDefinition, "ram")] = None,
        cpus: Annotated[int | None, field_from(ImageDefinition, "cpus")] = None,
        cpu_limit: Annotated[int | None, field_from(ImageDefinition, "cpu_limit")] = None,
        data_volume: Annotated[int | None, field_from(ImageDefinition, "data_volume")] = None,
        boot_disk_size: Annotated[int | None, field_from(ImageDefinition, "boot_disk_size")] = None,
        update: Annotated[bool, Field(description="True to replace an existing image definition with the same id.")] = False,
    ) -> SerializeAsAny[ImageDefinition]:
        """
        Create an image definition that ties uploaded disk files to a node definition, or update one with update=true. Admin only.

        disk_image and disk_image_2..4 are file names from list_cml_uploaded_image_files, attached in that order.
        Multi-disk images list the boot disk first (Arista vEOS: Aboot as disk_image, the vEOS qcow2 as disk_image_2).
        Optional ram, cpus, cpu_limit, data_volume and boot_disk_size override the node definition defaults.
        Returns the stored image definition.

        Examples:
        - "Create image definition veos-lab for node definition veos with aboot-veos.qcow2 then veos-lab.qcow2"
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
            if update:
                resp = await client.put("/image_definitions", data=payload)
            else:
                resp = await client.post("/image_definitions", data=payload)
            # See DEVELOPMENT.md "Object-typed return values" for why this is a dict, not a model instance.
            return ImageDefinition(**resp).model_dump(exclude_unset=True)
        except httpx2.HTTPStatusError as e:
            raise sanitize_http_error(e) from e
        except ValidationError as e:
            raise sanitize_response_validation_error(e, "create_cml_image_definition") from e
        except Exception as e:
            logger.exception("Error creating image definition %s", image_id)
            raise ToolError(e) from e
