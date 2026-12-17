"""
Live tests for the image onboarding tools (image_management.py). Run with ``just test-live``.

Every object these tests create on CML is named with the ``mcp-test-`` prefix. A fixture refuses to run
if such objects already exist, and its finalizer removes them (lab, then image definitions, then node
definitions, then drop-folder files) through virl2_client, because the MCP tools never delete.

Optional environment variables:
- CML_TEST_VEOS_IMAGE and CML_TEST_ABOOT_IMAGE: paths to the vEOS-lab qcow2 and the Aboot qcow2
  (converted from the serial Aboot ISO). Enable the end-to-end vEOS boot test.
- CML_TEST_IMAGE_URL: a public HTTPS link (for example Google Drive, "Anyone with the link") to any
  qcow2 (a small one is fastest). Enables the remote download test. Its SHA-256 comes from CML_TEST_IMAGE_SHA256, or from
  CML_TEST_ABOOT_IMAGE when the link points at that same file.
"""

import asyncio
import hashlib
import os
import shutil
import subprocess
import time
import warnings
from pathlib import Path
from urllib.parse import urlsplit

import pytest
import yaml
from fastmcp.client import Client
from fastmcp.client.transports import FastMCPTransport
from virl2_client import ClientLibrary  # bound at import, so a test that swaps virl2_client.ClientLibrary can't affect cleanup

from cml_mcp.cml.simple_webserver.schemas.common import UUID4Type
from cml_mcp.cml.simple_webserver.schemas.node_definitions import NodeDefinition

pytestmark = pytest.mark.live_only

PREFIX = "mcp-test-"
VEOS_YAML = Path(__file__).parent / "input_data" / "vEOS.yaml"
BOOT_TIMEOUT_S = 15 * 60
POLL_INTERVAL_S = 15


def _virl2_client():
    verify_ssl = os.getenv("CML_VERIFY_SSL", "false").lower() == "true"
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        return ClientLibrary(os.environ["CML_URL"], os.environ["CML_USERNAME"], os.environ["CML_PASSWORD"], ssl_verify=verify_ssl)


def _leftovers(vc) -> dict[str, list[str]]:
    """Everything on CML that carries the test prefix."""
    return {
        "labs": [lab.id for lab in vc.all_labs(show_all=True) if lab.title.startswith(PREFIX)],
        "image_definitions": [d["id"] for d in vc.definitions.image_definitions() if d["id"].startswith(PREFIX)],
        "node_definitions": [d["id"] for d in vc.definitions.node_definitions() if d["id"].startswith(PREFIX)],
        "files": [f for f in vc.definitions.download_image_file_list() if f.startswith(PREFIX)],
    }


def _cleanup(vc) -> list[str]:
    """Remove all prefixed objects in dependency order. Returns the errors, so one failure doesn't stop the rest."""
    errors: list[str] = []
    for lab in vc.all_labs(show_all=True):
        if lab.title.startswith(PREFIX):
            try:
                lab.stop(wait=True)
                lab.wipe(wait=True)
                lab.remove()
            except Exception as e:  # noqa: BLE001 - keep cleaning up
                errors.append(f"lab {lab.title}: {e}")
    # List each kind just before removing it: deleting an image definition moves its disk files back to the drop folder.
    for kind, remove in (
        ("image_definitions", vc.definitions.remove_image_definition),
        ("node_definitions", vc.definitions.remove_node_definition),
        ("files", vc.definitions.remove_dropfolder_image),
    ):
        for item in _leftovers(vc)[kind]:
            try:
                remove(item)
            except Exception as e:  # noqa: BLE001 - keep cleaning up
                errors.append(f"{kind} {item}: {e}")
    return errors


@pytest.fixture
def cml_test_objects():
    """Refuse to start if prefixed objects exist; remove every prefixed object afterwards, even on failure."""
    vc = _virl2_client()
    existing = _leftovers(vc)
    if any(existing.values()):
        pytest.fail(f"CML already has {PREFIX} objects; remove them first so this test doesn't touch them: {existing}")
    try:
        yield vc
    finally:
        errors = _cleanup(vc)
        remaining = _leftovers(vc)
        assert not errors, f"Cleanup errors: {errors}"
        assert not any(remaining.values()), f"{PREFIX} objects left on CML: {remaining}"


def _node_definition_yaml(definition_id: str, label: str, disk_driver: str | None = None, nic_driver: str | None = None) -> str:
    body = yaml.safe_load(VEOS_YAML.read_text())
    body["id"] = definition_id
    body["ui"]["label"] = label
    if disk_driver:
        body["sim"]["linux_native"]["disk_driver"] = disk_driver
    if nic_driver:
        body["sim"]["linux_native"]["nic_driver"] = nic_driver
    return yaml.safe_dump(body, sort_keys=False)


async def _uploaded_files(client: Client[FastMCPTransport]) -> list[str]:
    result = await client.call_tool(name="list_cml_uploaded_image_files", arguments={})
    return result.structured_content["result"]


async def test_image_tools_live(main_mcp_client: Client[FastMCPTransport], cml_test_objects, tmp_path: Path):
    """Create a node definition, upload a small disk, create an image definition, then update both."""
    if shutil.which("qemu-img") is None:
        pytest.skip("qemu-img is needed to make the test disk")
    disk = tmp_path / "mcp-test-disk.qcow2"
    subprocess.run(["qemu-img", "create", "-q", "-f", "qcow2", str(disk), "64M"], check=True)

    created = await main_mcp_client.call_tool(
        name="create_cml_node_definition",
        arguments={"definition_yaml": _node_definition_yaml("mcp-test-veos", "mcp-test-vEOS")},
    )
    assert NodeDefinition(**created.structured_content).id == "mcp-test-veos"

    uploaded = await main_mcp_client.call_tool(name="upload_cml_image_file", arguments={"local_path": str(disk)})
    assert uploaded.structured_content == {"filename": "mcp-test-disk.qcow2", "size_bytes": disk.stat().st_size}
    assert "mcp-test-disk.qcow2" in await _uploaded_files(main_mcp_client)

    image_args = {
        "image_id": "mcp-test-veos-img",
        "node_definition_id": "mcp-test-veos",
        "label": "mcp-test vEOS image",
        "disk_image": "mcp-test-disk.qcow2",
    }
    image_def = await main_mcp_client.call_tool(name="create_cml_image_definition", arguments=image_args)
    assert image_def.structured_content["disk_image"] == "mcp-test-disk.qcow2"
    assert image_def.structured_content["node_definition_id"] == "mcp-test-veos"

    # Read back with the existing read tools (there is no image-definition read tool, so check that one through virl2_client).
    detail = await main_mcp_client.call_tool(name="get_node_definition_detail", arguments={"definition_id": "mcp-test-veos"})
    assert detail.structured_content["ui"]["label"] == "mcp-test-vEOS"
    all_defs = await main_mcp_client.call_tool(name="get_cml_node_definitions", arguments={})
    assert "mcp-test-veos" in {d["id"] for d in all_defs.structured_content["result"]}
    images = cml_test_objects.definitions.image_definitions_for_node_definition("mcp-test-veos")
    assert [d["id"] for d in images] == ["mcp-test-veos-img"]

    # update=True replaces the definitions in place.
    updated = await main_mcp_client.call_tool(
        name="create_cml_node_definition",
        arguments={"definition_yaml": _node_definition_yaml("mcp-test-veos", "mcp-test-vEOS-updated"), "update": True},
    )
    assert updated.structured_content["ui"]["label"] == "mcp-test-vEOS-updated"
    updated_image = await main_mcp_client.call_tool(
        name="create_cml_image_definition", arguments=image_args | {"description": "updated by test", "update": True}
    )
    assert updated_image.structured_content["description"] == "updated by test"

    # Creating the same id again without update=True is refused.
    with pytest.raises(Exception, match="HTTP error"):
        await main_mcp_client.call_tool(name="create_cml_image_definition", arguments=image_args)


async def _wait_for_login(client: Client[FastMCPTransport], lab_id: UUID4Type, node_id: UUID4Type) -> tuple[bool, str]:
    """Poll the node's console until a login prompt appears. Returns (reached, last console lines)."""
    deadline = time.monotonic() + BOOT_TIMEOUT_S
    tail = ""
    while time.monotonic() < deadline:
        await asyncio.sleep(POLL_INTERVAL_S)
        try:
            result = await client.call_tool(name="get_console_log", arguments={"lab_id": lab_id, "node_id": node_id})
        except Exception as e:  # noqa: BLE001 - the console isn't always ready right after start
            tail = f"get_console_log failed: {e}"
            continue
        text = "\n".join(entry["message"] for entry in result.structured_content["result"])
        tail = "\n".join(text.splitlines()[-15:])
        if "login:" in text:
            return True, tail
    return False, tail


async def _boot_once(client: Client[FastMCPTransport]) -> tuple[bool, str]:
    """Build mcp-test-veos-lab with one vEOS node, start it, wait for login, then stop, wipe and delete it."""
    lab = await client.call_tool(name="create_empty_lab", arguments={"title": "mcp-test-veos-lab"})
    lab_id = UUID4Type(lab.content[0].text)
    try:
        node = await client.call_tool(
            name="add_node_to_cml_lab",
            arguments={
                "lab_id": lab_id,
                "node_definition": "mcp-test-veos-boot",
                "image_definition": "mcp-test-veos-boot-img",
                "label": "veos1",
                "x": 0,
                "y": 0,
            },
        )
        node_id = UUID4Type(node.content[0].text)
        await client.call_tool(name="start_cml_lab", arguments={"lab_id": lab_id})
        return await _wait_for_login(client, lab_id, node_id)
    finally:
        await client.call_tool(name="stop_cml_lab", arguments={"lab_id": lab_id})
        await client.call_tool(name="wipe_cml_lab", arguments={"lab_id": lab_id, "confirm": True})
        await client.call_tool(name="delete_cml_lab", arguments={"lab_id": lab_id, "confirm": True})


async def test_veos_boot_live(main_mcp_client: Client[FastMCPTransport], cml_test_objects):
    """End to end: upload Aboot and vEOS, define the node and a two-disk image, and boot it to a login prompt."""
    veos, aboot = os.getenv("CML_TEST_VEOS_IMAGE"), os.getenv("CML_TEST_ABOOT_IMAGE")
    if not (veos and aboot):
        pytest.skip("Set CML_TEST_VEOS_IMAGE and CML_TEST_ABOOT_IMAGE to run the vEOS boot test")

    for path, name in ((aboot, "mcp-test-aboot.qcow2"), (veos, "mcp-test-veos.qcow2")):
        await main_mcp_client.call_tool(name="upload_cml_image_file", arguments={"local_path": path, "rename": name})

    # First the community YAML as given (sata/virtio), then ide/e1000 once, as recent two-disk guides use.
    attempts = [(None, None), ("ide", "e1000")]
    report: list[str] = []
    for index, (disk_driver, nic_driver) in enumerate(attempts):
        await main_mcp_client.call_tool(
            name="create_cml_node_definition",
            arguments={
                "definition_yaml": _node_definition_yaml("mcp-test-veos-boot", "mcp-test-veos-boot", disk_driver, nic_driver),
                "update": index > 0,
            },
        )
        if index == 0:
            await main_mcp_client.call_tool(
                name="create_cml_image_definition",
                arguments={
                    "image_id": "mcp-test-veos-boot-img",
                    "node_definition_id": "mcp-test-veos-boot",
                    "label": "mcp-test vEOS boot",
                    "disk_image": "mcp-test-aboot.qcow2",
                    "disk_image_2": "mcp-test-veos.qcow2",
                },
            )
        started = time.monotonic()
        reached, tail = await _boot_once(main_mcp_client)
        settings_used = f"disk_driver={disk_driver or 'sata (as given)'}, nic_driver={nic_driver or 'virtio (as given)'}"
        outcome = "login prompt" if reached else "no login prompt"
        report.append(f"attempt {index + 1}: {settings_used}: {outcome} after {time.monotonic() - started:.0f}s")
        print(f"\nvEOS boot {report[-1]}\nconsole tail:\n{tail}")
        if reached:
            return
    pytest.fail("vEOS never reached a login prompt:\n" + "\n".join(report))


async def test_upload_from_url_live(main_mcp_client: Client[FastMCPTransport], cml_test_objects, monkeypatch):
    """Download a public link (for example Google Drive), upload it with a checksum, and confirm it arrived."""
    url = os.getenv("CML_TEST_IMAGE_URL")
    if not url:
        pytest.skip("Set CML_TEST_IMAGE_URL to run the remote download test")
    expected = os.getenv("CML_TEST_IMAGE_SHA256")
    if not expected and os.getenv("CML_TEST_ABOOT_IMAGE"):
        expected = hashlib.sha256(Path(os.environ["CML_TEST_ABOOT_IMAGE"]).read_bytes()).hexdigest()
    if not expected:
        pytest.skip("Set CML_TEST_IMAGE_SHA256 (or CML_TEST_ABOOT_IMAGE) so the download can be checked")

    from cml_mcp.tools import image_management

    hosts = {urlsplit(url).hostname, "drive.google.com", "drive.usercontent.google.com"}
    monkeypatch.setattr(image_management.settings, "cml_image_url_allowed_hosts", sorted(h for h in hosts if h))

    result = await main_mcp_client.call_tool(
        name="upload_cml_image_from_url", arguments={"url": url, "filename": "mcp-test-remote.qcow2", "sha256": expected}
    )
    assert result.structured_content["sha256"] == expected.lower()
    assert "mcp-test-remote.qcow2" in await _uploaded_files(main_mcp_client)
