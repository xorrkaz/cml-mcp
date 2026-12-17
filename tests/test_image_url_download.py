"""
Offline tests for upload_cml_image_from_url and its download helpers.

Downloads go through httpx2.MockTransport (patched into image_management._download_transport);
the CML upload goes to the mock virl2_client in conftest.py, which records the call.
"""

import hashlib
from pathlib import Path

import httpx2
import pytest
from fastmcp.client import Client
from fastmcp.client.transports import FastMCPTransport
from fastmcp.exceptions import ToolError

from cml_mcp.tools import image_management
from cml_mcp.tools.image_management import check_download_url, google_drive_direct_url, validate_image_filename

pytestmark = pytest.mark.mock_only

QCOW2_BODY = b"QFI\xfb" + b"\0" * 1020
DRIVE_ID = "1AbC_d-EfGhIjKlMnOpQrStUvWxYz0123"
DRIVE_DIRECT = f"https://drive.usercontent.google.com/download?id={DRIVE_ID}&export=download&confirm=t"
ALLOWED = ["files.example.com", "drive.usercontent.google.com"]


@pytest.fixture
def download_env(monkeypatch, tmp_path: Path):
    """Allow the test hosts, send temp files to tmp_path, and return a function that installs a mock transport."""
    monkeypatch.setattr(image_management.settings, "cml_image_url_allowed_hosts", list(ALLOWED))
    monkeypatch.setattr(image_management.settings, "cml_image_download_dir", str(tmp_path))
    from cml_mcp.tools import dependencies

    uploads = dependencies.cml_client.vclient.definitions.uploaded
    uploads.clear()
    requested: list[str] = []

    def install(handler):
        def recording(request: httpx2.Request) -> httpx2.Response:
            requested.append(str(request.url))
            return handler(request)

        monkeypatch.setattr(image_management, "_download_transport", httpx2.MockTransport(recording))

    return {"install": install, "tmp": tmp_path, "uploads": uploads, "requested": requested}


def _file_response(body: bytes = QCOW2_BODY, content_type: str = "application/octet-stream", **headers) -> httpx2.Response:
    return httpx2.Response(200, content=body, headers={"content-type": content_type, **headers})


async def _call(client: Client[FastMCPTransport], **arguments):
    return await client.call_tool(name="upload_cml_image_from_url", arguments=arguments)


# --- Helpers ------------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    "share_link",
    [
        f"https://drive.google.com/file/d/{DRIVE_ID}/view?usp=sharing",
        f"https://drive.google.com/file/d/{DRIVE_ID}/view",
        f"https://drive.google.com/file/d/{DRIVE_ID}",
        f"https://drive.google.com/u/0/file/d/{DRIVE_ID}/edit",
        f"https://drive.google.com/open?id={DRIVE_ID}",
        f"https://drive.google.com/uc?id={DRIVE_ID}&export=download",
        f"https://drive.google.com/uc?export=download&id={DRIVE_ID}",
    ],
)
def test_google_drive_direct_url_converts_share_links(share_link: str):
    assert google_drive_direct_url(share_link) == DRIVE_DIRECT


@pytest.mark.parametrize(
    "url",
    [
        "https://files.example.com/disk.qcow2",
        DRIVE_DIRECT,
        "https://drive.google.com/drive/folders/abc",
        "https://drive.google.com/open?id=bad/id",
    ],
)
def test_google_drive_direct_url_leaves_other_urls(url: str):
    assert google_drive_direct_url(url) == url


@pytest.mark.parametrize("name", ["disk.qcow2", "disk.qcow", "image.iol", "c.tar", "c.tar.gz", "Aboot_8-0.qcow2"])
def test_validate_image_filename_accepts(name: str):
    assert validate_image_filename(name) == name


@pytest.mark.parametrize("name", ["disk.iso", "disk", ".qcow2", "../disk.qcow2", "a b.qcow2", "disk.qcow2;rm", ""])
def test_validate_image_filename_rejects(name: str):
    with pytest.raises(ValueError):
        validate_image_filename(name)


def test_check_download_url_host_is_case_insensitive():
    check_download_url("https://FILES.example.com/disk.qcow2", ALLOWED)


# --- Tool behaviour -----------------------------------------------------------------------------------


async def test_refuses_when_allowed_hosts_unset(main_mcp_client, download_env, monkeypatch):
    monkeypatch.setattr(image_management.settings, "cml_image_url_allowed_hosts", [])
    download_env["install"](lambda request: _file_response())
    with pytest.raises(ToolError, match="CML_IMAGE_URL_ALLOWED_HOSTS"):
        await _call(main_mcp_client, url="https://files.example.com/disk.qcow2", filename="mcp-test-disk.qcow2")
    assert download_env["requested"] == []


async def test_refuses_host_not_on_list(main_mcp_client, download_env):
    download_env["install"](lambda request: _file_response())
    with pytest.raises(ToolError, match="not in CML_IMAGE_URL_ALLOWED_HOSTS"):
        await _call(main_mcp_client, url="https://evil.example.net/disk.qcow2", filename="mcp-test-disk.qcow2")
    assert download_env["requested"] == []


async def test_refuses_redirect_to_host_not_on_list(main_mcp_client, download_env):
    def handler(request: httpx2.Request) -> httpx2.Response:
        if request.url.host == "files.example.com":
            return httpx2.Response(302, headers={"location": "https://169.254.169.254/latest/meta-data"})
        return _file_response()

    download_env["install"](handler)
    with pytest.raises(ToolError, match="not in CML_IMAGE_URL_ALLOWED_HOSTS"):
        await _call(main_mcp_client, url="https://files.example.com/disk.qcow2", filename="mcp-test-disk.qcow2")
    assert download_env["requested"] == ["https://files.example.com/disk.qcow2"]
    assert download_env["uploads"] == []


async def test_follows_redirect_to_allowed_host(main_mcp_client, download_env):
    def handler(request: httpx2.Request) -> httpx2.Response:
        if request.url.path == "/start":
            return httpx2.Response(302, headers={"location": "/files/disk.qcow2"})
        return _file_response()

    download_env["install"](handler)
    result = await _call(main_mcp_client, url="https://files.example.com/start", filename="mcp-test-disk.qcow2")
    assert result.structured_content["filename"] == "mcp-test-disk.qcow2"
    assert download_env["requested"] == ["https://files.example.com/start", "https://files.example.com/files/disk.qcow2"]


@pytest.mark.parametrize("url", ["http://files.example.com/disk.qcow2", "ftp://files.example.com/disk.qcow2", "file:///etc/passwd"])
async def test_refuses_non_https(main_mcp_client, download_env, url: str):
    download_env["install"](lambda request: _file_response())
    with pytest.raises(ToolError, match="Only HTTPS"):
        await _call(main_mcp_client, url=url, filename="mcp-test-disk.qcow2")
    assert download_env["requested"] == []


async def test_redirect_to_http_is_refused(main_mcp_client, download_env):
    download_env["install"](lambda request: httpx2.Response(301, headers={"location": "http://files.example.com/disk.qcow2"}))
    with pytest.raises(ToolError, match="Only HTTPS"):
        await _call(main_mcp_client, url="https://files.example.com/disk.qcow2", filename="mcp-test-disk.qcow2")


async def test_drive_share_link_is_downloaded_from_usercontent(main_mcp_client, download_env):
    download_env["install"](lambda request: _file_response())
    await _call(main_mcp_client, url=f"https://drive.google.com/file/d/{DRIVE_ID}/view?usp=sharing", filename="mcp-test-disk.qcow2")
    assert download_env["requested"] == [DRIVE_DIRECT]


async def test_success_uploads_and_returns_checksum(main_mcp_client, download_env):
    download_env["install"](lambda request: _file_response())
    digest = hashlib.sha256(QCOW2_BODY).hexdigest()
    result = await _call(main_mcp_client, url="https://files.example.com/disk.qcow2", filename="mcp-test-disk.qcow2", sha256=digest.upper())
    assert result.structured_content == {"filename": "mcp-test-disk.qcow2", "size_bytes": len(QCOW2_BODY), "sha256": digest}
    [(uploaded_path, rename)] = download_env["uploads"]
    assert rename == "mcp-test-disk.qcow2"
    assert Path(uploaded_path).parent == download_env["tmp"]
    # The temp file is removed after a successful upload.
    assert list(download_env["tmp"].iterdir()) == []


async def test_html_response_is_refused(main_mcp_client, download_env):
    download_env["install"](lambda request: _file_response(b"<html>Sign in</html>", content_type="text/html; charset=utf-8"))
    with pytest.raises(ToolError, match="returned a web page"):
        await _call(main_mcp_client, url="https://files.example.com/disk.qcow2", filename="mcp-test-disk.qcow2")
    assert download_env["uploads"] == []
    assert list(download_env["tmp"].iterdir()) == []


async def test_bad_qcow2_magic_is_refused(main_mcp_client, download_env):
    download_env["install"](lambda request: _file_response(b"\x00\x01\x02\x03" * 256))
    with pytest.raises(ToolError, match="not a qcow2 image"):
        await _call(main_mcp_client, url="https://files.example.com/disk.qcow2", filename="mcp-test-disk.qcow2")
    assert download_env["uploads"] == []
    assert list(download_env["tmp"].iterdir()) == []


async def test_magic_not_checked_for_tar(main_mcp_client, download_env):
    download_env["install"](lambda request: _file_response(b"\x1f\x8b" + b"\0" * 100))
    result = await _call(main_mcp_client, url="https://files.example.com/c.tar.gz", filename="mcp-test-container.tar.gz")
    assert result.structured_content["filename"] == "mcp-test-container.tar.gz"


async def test_sha256_mismatch_is_refused(main_mcp_client, download_env):
    download_env["install"](lambda request: _file_response())
    with pytest.raises(ToolError, match="SHA-256 mismatch"):
        await _call(main_mcp_client, url="https://files.example.com/disk.qcow2", filename="mcp-test-disk.qcow2", sha256="0" * 64)
    assert download_env["uploads"] == []
    assert list(download_env["tmp"].iterdir()) == []


async def test_size_cap_from_content_length(main_mcp_client, download_env, monkeypatch):
    monkeypatch.setattr(image_management, "MAX_IMAGE_BYTES", 100)
    download_env["install"](lambda request: _file_response(QCOW2_BODY, **{"content-length": str(len(QCOW2_BODY))}))
    with pytest.raises(ToolError, match="at most 100 bytes"):
        await _call(main_mcp_client, url="https://files.example.com/disk.qcow2", filename="mcp-test-disk.qcow2")
    assert list(download_env["tmp"].iterdir()) == []


async def test_size_cap_while_streaming(main_mcp_client, download_env, monkeypatch):
    monkeypatch.setattr(image_management, "MAX_IMAGE_BYTES", 100)

    def handler(request: httpx2.Request) -> httpx2.Response:
        # No Content-Length: a streamed body, so only the running count can stop it.
        async def chunks():
            yield QCOW2_BODY[:64]
            yield QCOW2_BODY[64:]

        return httpx2.Response(200, headers={"content-type": "application/octet-stream"}, content=chunks())

    download_env["install"](handler)
    with pytest.raises(ToolError, match="passed the 100-byte limit"):
        await _call(main_mcp_client, url="https://files.example.com/disk.qcow2", filename="mcp-test-disk.qcow2")
    assert download_env["uploads"] == []
    assert list(download_env["tmp"].iterdir()) == []


async def test_http_error_is_reported(main_mcp_client, download_env):
    download_env["install"](lambda request: httpx2.Response(403))
    with pytest.raises(ToolError, match="HTTP 403"):
        await _call(main_mcp_client, url="https://files.example.com/disk.qcow2", filename="mcp-test-disk.qcow2")
    assert list(download_env["tmp"].iterdir()) == []


async def test_temp_file_removed_when_upload_fails(main_mcp_client, download_env, monkeypatch):
    from cml_mcp.tools import dependencies

    def failing_upload(filename, rename=None):
        assert Path(filename).is_file()
        raise RuntimeError("upload failed")

    monkeypatch.setattr(dependencies.cml_client.vclient.definitions, "upload_image_file", failing_upload)
    download_env["install"](lambda request: _file_response())
    with pytest.raises(ToolError, match="upload failed"):
        await _call(main_mcp_client, url="https://files.example.com/disk.qcow2", filename="mcp-test-disk.qcow2")
    assert list(download_env["tmp"].iterdir()) == []


@pytest.mark.parametrize("filename", ["disk.iso", "../disk.qcow2", "disk"])
async def test_bad_filename_is_refused_before_download(main_mcp_client, download_env, filename: str):
    download_env["install"](lambda request: _file_response())
    with pytest.raises(ToolError):
        await _call(main_mcp_client, url="https://files.example.com/disk.qcow2", filename=filename)
    assert download_env["requested"] == []


def test_allowed_hosts_setting_parses_comma_separated(monkeypatch):
    from cml_mcp.settings import Settings

    monkeypatch.setenv("CML_IMAGE_URL_ALLOWED_HOSTS", " Drive.Google.com, drive.usercontent.google.com ,,")
    assert Settings().cml_image_url_allowed_hosts == ["drive.google.com", "drive.usercontent.google.com"]
    monkeypatch.delenv("CML_IMAGE_URL_ALLOWED_HOSTS")
    assert Settings().cml_image_url_allowed_hosts == []
