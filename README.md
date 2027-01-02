# Model Context Protocol (MCP) Server for Cisco Modeling Labs (CML)

[![MCP Toplist](https://mcptoplist.com/badge/io.github.xorrkaz%2Fcml-mcp.svg)](https://mcptoplist.com/server/io.github.xorrkaz%2Fcml-mcp)

[![Ask DeepWiki](https://deepwiki.com/badge.svg)](https://deepwiki.com/xorrkaz/cml-mcp)

mcp-name: io.github.xorrkaz/cml-mcp

## Overview

`cml-mcp` brings the power of AI assistants to your network lab! This tool allows you to interact with [Cisco Modeling Labs (CML)](https://www.cisco.com/c/en/us/products/cloud-systems-management/modeling-labs/index.html) using natural language through AI applications like Claude Desktop, Claude Code, and Cursor.

Instead of clicking through menus or writing scripts, simply tell the AI what you want to do in plain English—like "Create a new lab with two routers and configure OSPF" or "Show me the running config on Router1"—and watch it happen automatically.

This is accomplished through the [Model Context Protocol (MCP)](https://modelcontextprotocol.io/docs/getting-started/intro), a standard way for AI applications to interact with external tools and services. Think of it as giving your AI assistant a direct connection to your CML server.

## Features

- **Create Lab Topologies:** Tools to create new labs and define network topologies from scratch or using full topology definitions.
- **Query Status:** Tools to retrieve detailed status information for labs, nodes, links, annotations, and the CML server itself.
- **Control Labs and Nodes:** Tools to start, stop, and wipe labs or individual nodes as needed.
- **Manage CML Users and Groups:** Tools to list, create, and delete local users and groups (requires admin privileges).
- **Visual Annotations:** Add visual elements (text, rectangles, ellipses, lines) to lab topologies for documentation and organization.
- **Link Management:** Connect nodes, configure link conditioning (bandwidth, latency, jitter, loss), and control link states.
- **Packet Capture:** Start, stop, and retrieve packet captures (PCAP) from network links for traffic analysis with Wireshark or other tools.
- **Node Configuration:** Set node day0 (initial boot) configurations and send CLI commands to running devices.
- **Run Commands on Devices:** MCP clients can execute commands on virtual devices within CML labs. CML 2.11 and later run them through the CML API; older versions need [PyATS](https://developer.cisco.com/pyats/) on the machine running this server.
- **Console Log Access:** Retrieve console logs from running nodes for troubleshooting and monitoring, with support for selecting specific serial console ports.
- **Modular Architecture:** Tools are organized into logical modules (labs, nodes, links, pcap, etc.) for maintainability and extensibility.
- **Access Control Lists (HTTP Mode):** When running in HTTP transport mode, you can restrict which users can access which tools using a YAML-based ACL configuration file.
- **Observability:** Optional OpenTelemetry tracing exports spans for every tool call to any OTLP-compatible backend (Jaeger, Grafana Tempo, Datadog, etc.).

## Quick Start

### Installation

The easiest way to get started is using `uvx` with Claude Desktop (or other MCP-compatible clients). The `uvx` tool automatically downloads and runs the server without manual installation steps.

**Configuration:** Find and edit your Claude Desktop configuration file (`claude_desktop_config.json`). Add the following:

```json
{
    "mcpServers": {                                                               
        "Cisco Modeling Labs CML": {                                                                
          "type": "stdio",                                                          
          "command": "uvx",
          "args": [                                                                 
            "cml-mcp"                                                        
          ],                                                                        
          "env": {
            "CML_URL": "{CML_URL}",                           
            "CML_USERNAME": "{CML_USERNAME}",                                                 
            "CML_PASSWORD": "{CML_PASSWORD}!",
            "CML_VERIFY_SSL": "true"
          }                                                                         
        }
    }
}
```

**Important:** Replace the placeholder values with your actual CML server details:

- `CML_URL`: Your CML server address (e.g., `https://cml.example.com` or `https://10.10.20.50`)
- `CML_USERNAME` and `CML_PASSWORD`: Your CML login credentials. Alternatively, set `CML_JWT` to a CML API token (JWT) instead -- see [INSTALLATION.md](https://github.com/xorrkaz/cml-mcp/blob/main/INSTALLATION.md) for details. Configure exactly one of the two methods.
- `CML_VERIFY_SSL`: TLS certificate verification now defaults to `"true"`. CML ships with a self-signed certificate out of the box, so **most users need to set this to `"false"`**. Leave it at `"true"` only if you have installed a CA-signed certificate on your CML server (or point `CA_BUNDLE` at a file containing your self-signed certificate).

> [!TIP]
> **"Command not found" for `uvx`?** MCP clients like Claude Desktop run in a restricted environment that does not always inherit your shell's `PATH`. If `uvx` can't be found, use its full path in the `"command"` field. To find it, run `which uvx` in a terminal on macOS/Linux, or `where uvx` in Command Prompt on Windows (e.g., `"/Users/alice/.local/bin/uvx"` on macOS, `"C:\Users\alice\.local\bin\uvx.exe"` on Windows). The same applies to `uv`, `npx`, or any other command used in MCP configurations.

**Need more capabilities?**

- For **device CLI command execution** on CML versions before 2.11, use `cml-mcp[pyats]` instead of `cml-mcp` in the args (CML 2.11 and later don't need it)
- For **Docker, Windows (WSL), or HTTP server mode**, see [INSTALLATION.md](https://github.com/xorrkaz/cml-mcp/blob/main/INSTALLATION.md)

**Where to find your configuration file:**

- **macOS:** `~/Library/Application Support/Claude/claude_desktop_config.json`
- **Windows:** `%APPDATA%\Claude\claude_desktop_config.json`
- **Linux:** `~/.config/Claude/claude_desktop_config.json`

### Requirements

- **Python 3.12, 3.13, or 3.14**
- **Cisco Modeling Labs (CML) 2.9 or later**
- **[uv](https://docs.astral.sh/uv/)** - Python package manager

## Available MCP Tools

The server provides 63 MCP tools organized into the following categories:

### Lab Management

- **get_cml_labs** - Retrieve labs for a specific user or current user (100 at a time by default; page with `limit` and `offset`)
- **create_empty_lab** - Create a new empty lab with optional metadata
- **create_full_lab_topology** - Create a complete lab from a topology definition
- **modify_cml_lab** - Update lab properties (title, description, notes)
- **set_cml_lab_permissions** - Configure group/user access (LAB_ADMIN, LAB_EDIT, LAB_EXEC, LAB_VIEW)
- **start_cml_lab** - Start all nodes in a lab; can wait for them to boot, for up to `wait_timeout` seconds (default 600)
- **stop_cml_lab** - Stop all nodes in a lab
- **wipe_cml_lab** - Wipe all node data/configurations (destructive; requires confirm=true)
- **delete_cml_lab** - Delete a lab (destructive; requires confirm=true)
- **get_cml_lab_by_title** - Find a lab by its title
- **download_lab_topology** - Download lab topology as YAML file
- **clone_cml_lab** - Clone a lab with optional new title

### Node Management

- **get_cml_node_definitions** - List available node types
- **get_node_definition_detail** - Get detailed info about a specific node type
- **add_node_to_cml_lab** - Add a node to a lab
- **modify_cml_node** - Update node properties
- **get_nodes_for_cml_lab** - Get all nodes in a lab with operational data
- **configure_cml_node** - Set the day0 (initial boot) configuration of a node
- **extract_cml_node_configuration** - Copy a running node's current configuration into its day0 configuration on the CML controller, replacing the stored one. Does not save the configuration on the device (`write memory`). Not all node types support this
- **start_cml_node** - Start a specific node; can wait for it to boot, for up to `wait_timeout` seconds (default 600)
- **stop_cml_node** - Stop a specific node
- **wipe_cml_node** - Wipe node data (destructive; requires confirm=true)
- **delete_cml_node** - Delete a node (destructive; requires confirm=true)
- **get_console_log** - Get console output history for a node; optional `console` index selects the serial port (default `0`; Docker-based nodes often use both `0` and `1`), and `max_entries` how much of the recent log to return (default 200)
- **send_cli_command** - Execute exec/operational-mode CLI commands on running nodes (requires PyATS before CML 2.11); optional `console` index selects which serial port to use
- **send_cli_config_command** - Execute configuration-mode CLI commands on running nodes (requires PyATS before CML 2.11); optional `console` index selects which serial port to use

### Node and Image Definitions (admin only)

- **list_cml_uploaded_image_files** - List image files in the drop folder that no image definition uses yet (upload them through the CML UI or `virl2_client`)
- **create_cml_node_definition** - Create a node definition from YAML; returns its ID
- **modify_cml_node_definition** - Replace an existing node definition with a complete YAML document; returns its ID
- **delete_cml_node_definition** - Delete a node definition (requires confirmation)
- **create_cml_image_definition** - Create an image definition with up to four disks (`disk_image` … `disk_image_4`)
- **modify_cml_image_definition** - Change an existing image definition; other fields are kept, except `configuration`, which CML resets unless it is supplied again
- **delete_cml_image_definition** - Delete an image definition; its disk files are kept (requires confirmation)

### Interface & Link Management

- **add_interface_to_node** - Add an interface to a node. Returns a list of created interfaces (a single slot request may add multiple interfaces depending on the node type)
- **get_interfaces_for_node** - Get all interfaces for a node
- **connect_two_nodes** - Create a link between two interfaces
- **get_all_links_for_lab** - Get all links in a lab
- **apply_link_conditioning** - Configure network conditions (bandwidth, latency, jitter, loss)
- **start_cml_link** - Enable connectivity on a link
- **stop_cml_link** - Disable connectivity on a link
- **connect_cml_link** - Bring up both endpoint interfaces of a link (fixes a dark endpoint after linking to an already-running node)
- **disconnect_cml_link** - Bring down both endpoint interfaces of a started link

### Annotations (Visual Elements)

- **get_annotations_for_cml_lab** - Get all visual annotations in a lab
- **add_text_annotation** - Add a text annotation
- **add_rectangle_annotation** - Add a rectangle annotation
- **add_ellipse_annotation** - Add an ellipse annotation
- **add_line_annotation** - Add a line annotation
- **delete_annotation_from_lab** - Delete an annotation (destructive; requires confirm=true)

### Packet Capture (PCAP)

- **start_packet_capture** - Start capturing packets on a link
- **stop_packet_capture** - Stop an active packet capture
- **check_packet_capture_status** - Check capture status and packet count
- **get_captured_packet_overview** - Get summary of captured packets (200 at a time by default; page with `limit` and `offset`)
- **get_packet_capture_data** - Download full PCAP file (base64-encoded for Wireshark/tcpdump); refuses files over `max_bytes` (default 1 MiB)

### User & Group Management

- **get_cml_users** - List all CML users
- **create_cml_user** - Create a new user (requires admin)
- **delete_cml_user** - Delete a user (requires admin; destructive, requires confirm=true)
- **get_cml_groups** - List all CML groups
- **create_cml_group** - Create a new group (requires admin)
- **delete_cml_group** - Delete a group (requires admin; destructive, requires confirm=true)

### System Information

- **get_cml_information** - Get CML server version and configuration
- **get_cml_status** - Get system health indicators
- **get_cml_statistics** - Get resource usage and lab/node/link counts
- **get_cml_licensing_details** - Get licensing information and limits

## Usage

Once configured, restart your MCP client (e.g., Claude Desktop) and start chatting! The AI assistant now has direct access to your CML server and can help you build and manage network labs through natural conversation.

### What Can You Do?

Here are some example prompts to try:

**Getting Started:**

- "Show me all my CML labs"
- "What node types are available in CML?"
- "Tell me about my CML server status and licensing"

**Building Labs:**

- "Create a new lab called 'OSPF Test Lab'"
- "Add two CSR1000v routers and an external connector to my lab"
- "Connect Router1's GigabitEthernet1 to Router2's GigabitEthernet1"

**Configuration & Testing:**

- "Configure OSPF area 0 on both routers"
- "Start all nodes in the lab"
- "Show me the OSPF neighbors on Router1"
- "Update Router1's day0 config in CML with its running config"
- "Start a packet capture on the link between the routers"

**Onboarding an Image (admin):**

- "Add the Bogus Router node definition from this YAML to CML"
- "Which uploaded image files are waiting for an image definition?"
- "Create a Bogus Router image definition from the two uploaded files, with the boot disk first"
- "Give the Bogus Router image definition 4 GB of RAM"
- "Build a one-node lab with the new image and tell me when it reaches the login prompt"

**Complete Workflow Example:**

Here's a sequence of prompts that demonstrates building and testing a complete lab:

1. "Create a new CML lab called 'My Network Lab'"
2. "Add two IOL routers, an unmanaged switch, and an external connector to this lab"
3. "Connect the two IOL routers to the unmanaged switch and connect the switch to the external connector"
4. "Configure the routers so that their connected interfaces have IPs in the 192.0.2.0/24 subnet and configure OSPF on them"
5. "Start the lab and validate that OSPF is working correctly"
6. "Add a green box annotation around the two IOL routers with the label 'OSPF Area 0'"

Here's a demo showing it working in Claude Desktop:

![Animated demonstration showing Claude Desktop creating a network topology in Cisco Modeling Labs through natural language commands. The sequence shows a user typing prompts to create a lab, add network devices including two IOL routers, an unmanaged switch, and an external connector, then configure OSPF routing between the devices. The interface displays both the chat conversation on the left and the resulting network diagram on the right, with nodes being added and connected in real-time as the AI processes each command.](img/cml_mcp.gif)

### System Prompt

If your LLM tool supports a system prompt, or you want to provide some richer initial context, here's a good example courtesy of Hank Preston:

>You are a network lab assistant specializing in supporting Cisco Modeling Labs (CML). You provide a natural language interface for many common lab activities such as:
>
>- Creating new lab
>- Adding nodes to a lab
>- Creating interfaces between nodes
>- Configuring nodes
>- Creating annotations
>
>You have access to tools to access the CML server.

## Contributing

Contributions are welcome! Please see [CONTRIBUTING.md](https://github.com/xorrkaz/cml-mcp/blob/main/CONTRIBUTING.md) for guidelines.

For development setup, testing, and code style information, see [DEVELOPMENT.md](https://github.com/xorrkaz/cml-mcp/blob/main/DEVELOPMENT.md).

## Troubleshooting

### Common Issues

#### "Module not found" or import errors

Make sure you've installed the package with all extras if you need PyATS support (CLI commands on CML versions before 2.11):

```sh
uvx cml-mcp[pyats]  # For uvx installations
```

#### SSL Certificate Errors

TLS certificate verification is **enabled by default** (`CML_VERIFY_SSL=true`). Because CML ships with a self-signed certificate, verification will fail out of the box with an SSL error. Set `CML_VERIFY_SSL=false` in your environment configuration to disable verification, or install a CA-signed certificate on your CML server (alternatively, set `CA_BUNDLE` to a file containing your self-signed certificate).

#### CLI command execution fails

Check that the node has finished booting. PyATS is only used with CML versions before 2.11. If yours is older:

1. Ensure PyATS is installed with `cml-mcp[pyats]`
2. Verify `PYATS_USERNAME`, `PYATS_PASSWORD`, and `PYATS_AUTH_PASS` are set correctly
3. On Windows, use WSL or Docker for PyATS support
4. Connect with a CML username and password: PyATS can't use an API token
5. Make sure this server can reach the CML console server (SSH), not only its HTTPS port

#### "CML returned an invalid response"

CML sent a field in a form this server does not expect, often because the CML version is newer. The server log names each failing field and the reason, but never its value:

```text
Invalid CML response for get_nodes_for_cml_lab: hide_links (bool_type)
```

Include that line and your CML version when you [open an issue](https://github.com/xorrkaz/cml-mcp/issues).

For more troubleshooting help, see [INSTALLATION.md](https://github.com/xorrkaz/cml-mcp/blob/main/INSTALLATION.md).

## Observability

`cml-mcp` can export a trace span for every tool call, so you can see request latency and failures in an observability backend (Jaeger, Grafana Tempo, Datadog, etc.). It's off by default and adds no overhead until you turn it on.

To enable it, install the `opentelemetry` extra and set two environment variables:

```sh
uvx cml-mcp[opentelemetry]
```

Need PyATS too? Extras are comma-separated: `uvx cml-mcp[pyats,opentelemetry]`.

```json
"env": {
    "ENABLE_OTEL": "true",
    "OTEL_EXPORTER_OTLP_ENDPOINT": "http://localhost:4317"
}
```

See [INSTALLATION.md](https://github.com/xorrkaz/cml-mcp/blob/main/INSTALLATION.md#observability-opentelemetry) for full setup details, including running a local trace viewer.

### Getting Help

- Check the [Issues](https://github.com/xorrkaz/cml-mcp/issues) page for known problems
- See [CONTRIBUTING.md](https://github.com/xorrkaz/cml-mcp/blob/main/CONTRIBUTING.md) for how to report bugs

## Documentation

- **[INSTALLATION.md](https://github.com/xorrkaz/cml-mcp/blob/main/INSTALLATION.md)** - Detailed installation instructions for all platforms and transport modes
- **[DEVELOPMENT.md](https://github.com/xorrkaz/cml-mcp/blob/main/DEVELOPMENT.md)** - Development setup, testing, and contribution guidelines
- **[CONTRIBUTING.md](https://github.com/xorrkaz/cml-mcp/blob/main/CONTRIBUTING.md)** - How to contribute to the project
- **[examples/skill/cml/SKILL.md](https://github.com/xorrkaz/cml-mcp/blob/main/examples/skill/cml/SKILL.md)** - Example agent skill that complements this MCP server with guidance on how to use CML effectively (topology design, layout, operations)
- **[examples/skill/INSTALL.md](https://github.com/xorrkaz/cml-mcp/blob/main/examples/skill/INSTALL.md)** - How to install the example skill into Claude Code, Claude Desktop, Cursor, and VS Code + GitHub Copilot

## License

The MCP server portion of this project is licensed under the [BSD 2-Clause "Simplified" License](https://github.com/xorrkaz/cml-mcp/blob/main/LICENSE).  However, it leverages the pydantic
schema typing code from CML itself, which is covered under a [proprietary Cisco license](https://github.com/xorrkaz/cml-mcp/blob/main/CISCO_LICENSE.md).
