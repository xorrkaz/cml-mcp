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
CLI command and console log tools for CML MCP server.
"""

import asyncio
import logging
import os
import re
import socket
from typing import Annotated, Any

import httpx2
from fastmcp import Context, FastMCP
from fastmcp.exceptions import ToolError
from fastmcp.telemetry import get_tracer
from pydantic import Field
from virl2_client.models.cl_pyats import ClPyats, PyatsNotInstalled

from cml_mcp.cml.simple_webserver.schemas.common import UUID4Type
from cml_mcp.cml.simple_webserver.schemas.nodes import NodeLabel
from cml_mcp.cml_client import CMLClient
from cml_mcp.tools.dependencies import _pyats_auth_pass, _pyats_password, _pyats_username, get_cml_client_dep
from cml_mcp.tools.errors import sanitize_http_error, shorten, to_tool_error
from cml_mcp.tools.results import partial_list
from cml_mcp.types import ConsoleLogOutput

logger = logging.getLogger("cml-mcp.tools.cli")


CONSOLE_SERVER_CONNECT_TIMEOUT = 5  # seconds
CLI_API_TIMEOUT = 300  # seconds; the most CML allows. CML keeps the console locked for this long when a command hangs.

Console = Annotated[int, Field(description="Serial console index. 0 is the main console; some Docker-based nodes have a second one at 1.")]


def _check_console_server_reachable(pylab: ClPyats) -> None:
    """
    Fail fast when PyATS cannot reach the controller's console server (typically a NAT or firewall that
    only forwards the HTTPS port). Without this PyATS keeps retrying for about five minutes.
    """
    if pylab._testbed is None:
        return
    try:
        conn = pylab._testbed.devices["terminal_server"].connections.cli
        host, port = str(conn.ip), int(conn.port or 22)
    except (AttributeError, KeyError, TypeError, ValueError):
        return  # Unknown testbed layout: let PyATS report any problem itself.
    try:
        socket.create_connection((host, port), timeout=CONSOLE_SERVER_CONNECT_TIMEOUT).close()
    except OSError as e:
        raise ToolError(
            f"Cannot reach the CML console server at {host}:{port} ({e}). PyATS needs this port to be reachable from "
            "the MCP server. Open it, or use a CML 2.11+ controller, where CLI commands go over the HTTPS API instead."
        ) from e


def _format_cli_output(results: Any) -> str:
    """
    Turn a Unicon result into text. PyATS and CML's /cli API both return one.

    It is a string for one command, a dict of command to output for several, and a list of outputs (alone or as a dict value)
    when a command is repeated. It can also be empty when there was no output.
    """
    if not results:
        return ""
    if isinstance(results, dict):
        blocks = []
        for command, outputs in results.items():
            for output in outputs if isinstance(outputs, list) else [outputs]:
                blocks.append(f"Command: {command}\nOutput:\n{_format_cli_output(output)}\n")
        return "".join(blocks)
    if isinstance(results, list):
        return "\n".join(_format_cli_output(output) for output in results)
    return str(results)


def _run_cli_command_sync(
    client: CMLClient,
    lab_id: UUID4Type,
    label: NodeLabel,  # pyright: ignore[reportInvalidTypeForm]
    commands: str,
    configure_mode: bool,
    console: int,
    ctx: Context,
) -> str:
    """
    Note: PyATS/Unicon opens device connections via pexpect's pty.fork(), which triggers a
    "process is multi-threaded, use of forkpty() may lead to deadlocks in the child" DeprecationWarning
    whenever this runs (as it always does here) alongside the asyncio event loop thread. The forked
    child execs immediately, so the deadlock window is negligible; this is expected and filtered in
    pyproject.toml rather than fixable here (PyATS/Unicon owns the pty.fork() call).
    """

    tracer = get_tracer()
    pylab = None  # Tracked so the finally block can always release its SSH/pty connection, even on setup failure
    try:
        with tracer.start_as_current_span("cli_command.setup") as span:
            span.set_attribute("mcp.session.id", ctx.session_id)
            lab = client.vclient.join_existing_lab(str(lab_id))  # Join the existing lab using the provided lab ID
            try:
                pylab = ClPyats(lab)  # Create a ClPyats object for interacting with the lab
                # Sync the testbed with CML credentials. _run_cli only gets here when there is a username and password.
                pylab.sync_testbed(client.vclient.username, client.vclient.password)  # pyright: ignore[reportArgumentType]
                _check_console_server_reachable(pylab)

                # Set the credentials for all devices other than the Terminal Server
                # For HTTP transport: use contextvars (request-scoped, prevents race conditions)
                # For stdio transport: fall back to environment variables
                assert pylab._testbed is not None  # Set by sync_testbed()
                for device in pylab._testbed.devices.values():
                    if device.name != "terminal_server":
                        device.credentials.default.username = _pyats_username.get() or os.getenv("PYATS_USERNAME", "cisco")
                        device.credentials.default.password = _pyats_password.get() or os.getenv("PYATS_PASSWORD", "cisco")
                        device.credentials.enable.password = (
                            _pyats_auth_pass.get() or os.getenv("PYATS_AUTH_PASS") or device.credentials.default.password
                        )

            except PyatsNotInstalled:
                raise ImportError(
                    "PyATS and Genie are required to send commands to running devices.  See the documentation on how to install them."
                )

            if console != 0:
                pylab.switch_serial_console(str(label), console)

        with tracer.start_as_current_span("cli_command.execute") as span:
            span.set_attribute("mcp.session.id", ctx.session_id)
            span.set_attribute("cli_command.num_commands", len(commands.splitlines()))

            if configure_mode:
                # Send the command as a configuration command
                results = pylab.run_config_command(str(label), commands)
            else:
                # Send the command as an exec/operational command
                results = pylab.run_command(str(label), commands)

            output = _format_cli_output(results)
            span.set_attribute("cli_command.output_length", len(output))
        return output
    finally:
        # Cleanup the lab to avoid leaking file descriptors.
        if pylab is not None:
            try:
                pylab.cleanup()
            except Exception:
                logger.exception("Error cleaning up pyATS connections for node %s in lab %s", label, lab_id)


async def _send_cli_command_native(
    client: CMLClient, lab_id: UUID4Type, label: str, commands: str, config_command: bool, console: int
) -> str:
    """
    Send CLI via POST /labs/{lab_id}/nodes/{node_id}/cli (CML 2.11+).

    Needs only a bearer token, so it works with API-token (CML_JWT) auth where there is no
    password for PyATS to log in with. The whole *commands* string is one Unicon session so
    config-mode blocks keep context. Blank lines are dropped.
    """
    command = "\n".join(line for line in commands.splitlines() if line.strip())
    if not command:
        raise ToolError("No CLI command was provided")
    nodes = await client.get(f"/labs/{lab_id}/nodes", params={"data": True, "operational": False})
    node_id = next((n["id"] for n in nodes if n["label"] == label), None)
    if node_id is None:
        raise ToolError(f"No node with label '{label}' was found in lab {lab_id}")
    try:
        results = await client.post(
            f"/labs/{lab_id}/nodes/{node_id}/cli",
            data={"config_command": config_command, "command": command, "serial_port": console, "timeout": CLI_API_TIMEOUT},
            timeout=CLI_API_TIMEOUT + 10,
        )
        return _format_cli_output(results)
    except httpx2.HTTPStatusError as e:
        if e.response.status_code == 404:  # The node was just resolved, so the route itself is missing (CML < 2.11).
            raise ToolError(
                "This CML server has no /cli API (added in CML 2.11), and PyATS needs a username and password. "
                "Authenticate with CML_USERNAME/CML_PASSWORD (or an X-Authorization Basic header) to use CLI commands on this server."
            ) from e
        if e.response.status_code == 504:  # The gateway gave up, but CML is still running the command and holds the console.
            logger.warning("CLI request for node %s in lab %s timed out at the CML gateway", label, lab_id)
            raise ToolError(
                "CML did not return a result in time (HTTP 504). The command may still be running, or waiting at an interactive prompt "
                'such as "[confirm]" or "[yes/no]". Do not retry it: CLI calls to this node can fail with "Console operation already '
                f'in progress" for about {CLI_API_TIMEOUT // 60} minutes. Use get_console_log to see what the node is waiting for. '
                "If it is a prompt, tell the user what it asks and have them answer it in the CML console: that frees the console early. "
                "Then check with get_console_log that the device prompt is back before sending more commands."
            ) from e
        raise


async def _supports_native_cli(client: CMLClient) -> bool:
    """True when the controller is CML 2.11 or newer (has POST .../nodes/{id}/cli). The answer is cached on the client."""
    cached = getattr(client, "_native_cli", None)
    if cached is not None:
        return cached
    try:
        version = (await client.get("/system_information"))["version"]
        supported = tuple(int(x) for x in version.split("+")[0].split(".")[:2]) >= (2, 11)
    except (httpx2.HTTPError, KeyError, ValueError, TypeError):
        return False  # Unknown version: use the previous behaviour, and ask again next time.
    client._native_cli = supported
    return supported


async def _run_cli(ctx: Context, lab_id: UUID4Type, label: str, commands: str, config_command: bool, console: int) -> str:
    """Shared body of send_cli_command / send_cli_config_command."""
    client = get_cml_client_dep()
    try:
        # CML 2.11+ runs CLI commands server-side over the HTTPS API, which needs no password and no extra network path.
        # Older controllers need PyATS, which logs in to the console server and therefore needs a password.
        if await _supports_native_cli(client) or not client.password:
            return await _send_cli_command_native(client, lab_id, str(label), commands, config_command, console)
        # asyncio.to_thread keeps the blocking PyATS work off the event loop and avoids os.chdir() races.
        return await asyncio.to_thread(_run_cli_command_sync, client, lab_id, label, commands, config_command, console, ctx)
    except httpx2.HTTPStatusError as e:
        raise sanitize_http_error(e) from e
    except ToolError:
        raise
    except Exception as e:
        logger.exception("Error sending CLI command to node %s in lab %s", label, lab_id)
        # PyATS and virl2_client explain device and lab problems in their exception text, which the caller needs.
        raise ToolError(f"CLI command failed ({type(e).__name__}): {shorten(str(e))}") from e


def register_tools(mcp: FastMCP) -> None:
    """Register all CLI and console tools with the FastMCP server."""

    @mcp.tool(
        annotations={"title": "Get Console Logs for a CML Node", "readOnlyHint": True},
    )
    async def get_console_log(
        lab_id: UUID4Type,
        node_id: UUID4Type,
        console: Console = 0,
        max_entries: Annotated[int, Field(ge=1, le=10000, description="Return only this many of the most recent log entries.")] = 200,
    ) -> list[ConsoleLogOutput]:
        """
        Get the console output history for a node by lab and node UUID. The node must be started.

        Returns log entries (time in ms since start + message) from the selected serial console
        (default 0). Some nodes (e.g. Docker-based) expose multiple consoles -- use console=1 for
        the second port. Returns the most recent max_entries entries (default 200); a note says when
        older ones were left out. Useful for boot troubleshooting and verifying CLI command results.

        Examples:
        - "Show me the console output for router R1"
        - "Get the boot log for the firewall node"
        - "Tail the second console (console 1) on the Alpine container"
        """

        client = get_cml_client_dep()
        return_lines = []
        try:
            resp = await client.get(f"/labs/{lab_id}/nodes/{node_id}/consoles/{console}/log")
        except httpx2.HTTPStatusError as e:
            if e.response.status_code == 400:
                raise ToolError(f"Console index {console} does not exist for node {node_id}") from e
            raise sanitize_http_error(e) from e
        except Exception as e:
            logger.exception("Error getting console log for node %s in lab %s", node_id, lab_id)
            raise to_tool_error(e) from e
        lines = re.split(r"\r?\n", resp)
        for line in lines:
            if not line.startswith("|"):
                if len(return_lines) > 0:
                    # Append to the last message if the line does not start with a timestamp
                    return_lines[-1].message += "\n" + line
                continue
            _, log_time, msg = line.split("|", 2)
            return_lines.append(ConsoleLogOutput(time=int(log_time), message=msg))
        if len(return_lines) > max_entries:
            note = f"Showing the last {max_entries} of {len(return_lines)} log entries. Raise max_entries to see older ones."
            return partial_list(return_lines[-max_entries:], note)
        return return_lines

    @mcp.tool(
        annotations={"title": "Send Exec CLI Command to CML Node", "readOnlyHint": False, "destructiveHint": False},
    )
    async def send_cli_command(
        lab_id: UUID4Type,
        label: NodeLabel,  # pyright: ignore[reportInvalidTypeForm]
        commands: Annotated[str, Field(description="Exec-mode commands, one per line.")],
        ctx: Context,
        console: Console = 0,
    ) -> str:
        """
        Send exec/operational-mode CLI commands to a running node (e.g. "show version", "ping", "traceroute").
        Identify the node by lab UUID and node label (NOT node UUID). Node must be in BOOTED state. Returns command output text.

        - Separate multiple commands with newlines. Each output is then labelled with its command.
        - Does NOT enter configuration mode -- to change device configuration, use
          send_cli_config_command instead.
        - Commands that ask for confirmation can't be answered and will hang (e.g. "clear ip ospf process", "reload").
          Use a form that doesn't prompt if there is one; otherwise, ask the user to run the command in the CML console.
        - Optional console: pick a non-default serial console (e.g. console=1 for some Docker nodes).

        Note: most exec commands are read-only (show/ping/traceroute), but a few (e.g. "reload",
        "clear counters", "debug ...") still change device state -- review unfamiliar commands
        before running them.

        Examples:
        - "Run 'show ip route' on router R1 in lab abc123"
        - "Ping 10.0.0.1 from node R1"
        - "Show the running config of the firewall"
        """

        return await _run_cli(ctx, lab_id, label, commands, False, console)

    @mcp.tool(
        annotations={"title": "Send Configuration CLI Command to CML Node", "readOnlyHint": False, "destructiveHint": True},
    )
    async def send_cli_config_command(
        lab_id: UUID4Type,
        label: NodeLabel,  # pyright: ignore[reportInvalidTypeForm]
        commands: Annotated[str, Field(description="Configuration-mode commands, one per line, without 'configure terminal' or 'end'.")],
        ctx: Context,
        console: Console = 0,
    ) -> str:
        """
        Send configuration-mode CLI commands to a running node. Identify the
        node by lab UUID and node label (NOT node UUID). Node must be in BOOTED state. Returns
        command output text.

        - Separate multiple commands with newlines.
        - Enters configuration mode automatically -- DO NOT include "configure terminal" or "end".
        - Rejected lines may not raise an error. Read the output, and note that later lines may still be applied.
        - Commands that ask for confirmation can't be answered and will hang. Ask the user to run them in the CML console.
        - Optional console: pick a non-default serial console (e.g. console=1 for some Docker nodes).

        CRITICAL: Modifies device configuration. Review commands carefully before executing, and
        confirm with the user before running.

        Examples:
        - "Configure interface Gi0/1 with IP 10.0.0.1/24 on R1"
        - "Add a static route on R1 pointing to 0.0.0.0/0 via 10.0.0.1"
        - "Set the hostname of the firewall to EDGE-FW1"
        """
        return await _run_cli(ctx, lab_id, label, commands, True, console)
