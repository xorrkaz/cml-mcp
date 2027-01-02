# Installation Guide

This guide will help you set up the CML MCP server so you can control Cisco Modeling Labs using AI assistants like Claude Desktop. Whether you're new to CML or an experienced power user, we'll get you up and running.

**Choose Your Installation Method:**

- **Just want to try it out?** → Use the [uvx quick start](#using-uvx-easiest) (easiest, no manual installation needed)
- **Want to run CLI commands on devices?** → With CML 2.11 or later, any installation works. For older versions, see [With CLI Command Support](#with-cli-command-support-linuxmac)
- **Need to share with your team?** → Try [HTTP Transport mode](#http-transport)
- **Running on Windows?** → Check out [Windows-specific options](#with-cli-command-support-windowswsl)

## Table of Contents

- [Requirements](#requirements)
- [Standard I/O (stdio) Transport](#standard-io-stdio-transport)
  - [Using uvx (Easiest)](#using-uvx-easiest)
  - [Using FastMCP CLI](#using-fastmcp-cli)
- [HTTP Transport](#http-transport)
  - [Running the HTTP Server](#running-the-http-server)
  - [Configuring MCP Clients](#configuring-mcp-clients)
  - [Docker with HTTP](#docker-with-http-transport)
- [Using CML API Tokens (JWT)](#using-cml-api-tokens-jwt)
- [Observability (OpenTelemetry)](#observability-opentelemetry)

## Requirements

### What You'll Need

**On Your Computer:**

- **Python 3.12, 3.13 or 3.14** - The programming language runtime ([download here](https://www.python.org/downloads/) if needed)
- **[uv](https://docs.astral.sh/uv/)** - A modern Python package manager that makes installation easy ([install instructions](https://docs.astral.sh/uv/getting-started/installation/))

**Your CML Server:**

- **Cisco Modeling Labs (CML) 2.9 or later** - You'll need access to a running CML server with valid credentials

**Optional Enhancements:**

- **PyATS support** - Included when you install `cml-mcp[pyats]`. Only needed to send CLI commands to devices on CML versions before 2.11; newer versions run the commands through the CML API
- **Node.js 18 or later** - Only needed for [HTTP Transport mode](#http-transport) with shared deployments

### Windows Users - Special Notes

**Good news:** Basic functionality (creating labs, adding nodes, configuring devices) works great on Windows!

With CML 2.11 or later, CLI commands work too, and the basic installation is all you need.

**The catch:** With older CML versions, executing CLI commands on running devices (using the `send_cli_command` / `send_cli_config_command` tools) needs PyATS, which doesn't run natively on Windows. You'll need one of these options:

1. **Windows Subsystem for Linux (WSL)** - Recommended for most users
   - Install WSL2 and Ubuntu from the Microsoft Store
   - Install Python and `uv` inside WSL
   - Follow the [Windows/WSL instructions](#with-cli-command-support-windowswsl) below

2. **Docker Desktop** - Good if you already use containers
   - Install Docker Desktop for Windows
   - Follow the [Docker instructions](#with-cli-command-support-docker) below

3. **Basic installation without PyATS** - Simplest option
   - Everything works except `send_cli_command` / `send_cli_config_command` (these work too with CML 2.11 or later)
   - You can still configure devices, just not execute show commands interactively
   - Follow the [basic installation](#basic-installation) below

## Standard I/O (stdio) Transport

This is the simplest way to connect your AI assistant (like Claude Desktop) directly to the CML MCP server. Think of it like a direct phone line between the AI and your CML server.

**When to use this:** For personal use on your own computer, or when your AI client is on the same machine where you want to run the server.

### Using uvx (Easiest)

**What is uvx?** It's a tool that automatically downloads and runs Python packages without manual installation steps. Perfect for getting started quickly!

> [!NOTE]
> **About command paths in MCP configs:** MCP clients like Claude Desktop and Cursor launch tools in a restricted environment that does not always inherit your terminal's `PATH`. If you get a "command not found" error for `uvx`, `uv`, `npx`, or another command, replace the command name in the `"command"` field with its full path. To find the full path:
>
> - **macOS/Linux:** Run `which uvx` (or `which uv`, `which npx`) in your terminal
> - **Windows (Command Prompt):** Run `where uvx`
> - **Windows (PowerShell):** Run `(Get-Command uvx).Source`
>
> For example, replace `"uvx"` with `"/Users/alice/.local/bin/uvx"` on macOS, or `"C:\Users\alice\.local\bin\uvx.exe"` on Windows.

#### Basic Installation

This configuration gives you most features and works on any platform (Linux, Mac, Windows). You'll be able to create labs, add devices, configure them, and more. With CML 2.11 or later, you can also run CLI commands on running devices. On older versions, that needs one of the CLI support setups below.

**Step 1:** Locate your MCP client's configuration file (e.g., for Claude Desktop, it's `claude_desktop_config.json`)

**Step 2:** Add this configuration:

```json
{
  "mcpServers": {
    "Cisco Modeling Labs CML": {
      "command": "uvx",
      "args": [
        "cml-mcp"
      ],
      "env": {
        "CML_URL": "<URL_OF_CML_SERVER>",
        "CML_USERNAME": "<USERNAME_ON_CML_SERVER>",
        "CML_PASSWORD": "<PASSWORD_ON_CML_SERVER>",
        "DEBUG": "false"
      }
    }
  }
}
```

**Remember to customize:**

- Replace `<URL_OF_CML_SERVER>` with your actual CML server URL (e.g., `https://cml.mylab.com` or `https://10.10.20.50`)
- Use your actual CML username and password
- Set `DEBUG` to `"true"` if you need troubleshooting information (keeps it in logs)
- You may need to add `CML_VERIFY_SSL` and set it to `"false"` if you're using a self-signed certificate on the CML server

**Restart required:** After saving the configuration file, restart your MCP client for changes to take effect.

#### With CLI Command Support (Linux/Mac)

> **CML 2.11 or later?** You don't need this section. The basic installation already runs CLI commands, through the CML API, and the `PYATS_*` variables are not used.

**What's different?** This installation includes PyATS, Cisco's Python testing framework, which CML versions before 2.11 need for CLI commands. With it enabled, you can ask the AI to execute show commands on your routers and switches, like "Show me the OSPF neighbors on Router1" or "What's the interface status on Switch2?"

**Note:** The key difference here is `cml-mcp[pyats]` instead of just `cml-mcp`, plus three additional environment variables for device authentication.

```json
{
  "mcpServers": {
    "Cisco Modeling Labs CML": {
      "command": "uvx",
      "args": [
        "cml-mcp[pyats]"
      ],
      "env": {
        "CML_URL": "<URL_OF_CML_SERVER>",
        "CML_USERNAME": "<USERNAME_ON_CML_SERVER>",
        "CML_PASSWORD": "<PASSWORD_ON_CML_SERVER>",
        "PYATS_USERNAME": "<DEVICE_USERNAME>",
        "PYATS_PASSWORD": "<DEVICE_PASSWORD>",
        "PYATS_AUTH_PASS": "<DEVICE_ENABLE_PASSWORD>",
        "DEBUG": "false"
      }
    }
  }
}
```

**Understanding PyATS credentials:**

- `PYATS_USERNAME` and `PYATS_PASSWORD`: The username/password to log into your network devices (not your CML credentials)
- `PYATS_AUTH_PASS`: The enable password for privileged EXEC mode on your devices
- These are typically the credentials you configured in your device startup configs

**Tip for new users:** If you haven't set up device credentials yet, common defaults in lab environments are:

- Username: `admin` or `cisco`
- Password: `cisco` or `C1sco12345`
- Enable: same as password or leave blank if no enable secret is configured

**Note:** `PYATS_AUTH_PASS` is optional. If omitted, it falls back to the value of `PYATS_PASSWORD`.

#### With CLI Command Support (Windows/WSL)

Windows users wanting CLI command support on CML versions before 2.11 should use WSL:

```json
{
  "mcpServers": {
    "Cisco Modeling Labs CML": {
      "command": "wsl",
      "args": [
        "uvx",
        "cml-mcp[pyats]"
      ],
      "env": {
        "CML_URL": "<URL_OF_CML_SERVER>",
        "CML_USERNAME": "<USERNAME_ON_CML_SERVER>",
        "CML_PASSWORD": "<PASSWORD_ON_CML_SERVER>",
        "PYATS_USERNAME": "<DEVICE_USERNAME>",
        "PYATS_PASSWORD": "<DEVICE_PASSWORD>",
        "PYATS_AUTH_PASS": "<DEVICE_ENABLE_PASSWORD>",
        "DEBUG": "false",
        "WSLENV": "CML_URL/u:CML_USERNAME/u:CML_PASSWORD/u:CML_VERIFY_SSL/u:PYATS_USERNAME/u:PYATS_PASSWORD/u:PYATS_AUTH_PASS/u:DEBUG/u"
      }
    }
  }
}
```

#### With CLI Command Support (Docker)

For any platform using Docker:

```json
{
  "mcpServers": {
    "Cisco Modeling Labs CML": {
      "command": "docker",
      "args": [
        "run",
        "-i",
        "--rm",
        "--pull",
        "always",
        "-e",
        "CML_URL",
        "-e",
        "CML_USERNAME",
        "-e",
        "CML_PASSWORD",
        "-e",
        "PYATS_USERNAME",
        "-e",
        "PYATS_PASSWORD",
        "-e",
        "PYATS_AUTH_PASS",
        "-e",
        "CML_VERIFY_SSL",
        "-e",
        "DEBUG",
        "xorrkaz/cml-mcp:latest"
      ],
      "env": {
        "CML_URL": "<URL_OF_CML_SERVER>",
        "CML_USERNAME": "<USERNAME_ON_CML_SERVER>",
        "CML_PASSWORD": "<PASSWORD_ON_CML_SERVER>",
        "PYATS_USERNAME": "<DEVICE_USERNAME>",
        "PYATS_PASSWORD": "<DEVICE_PASSWORD>",
        "PYATS_AUTH_PASS": "<DEVICE_ENABLE_PASSWORD>",
        "DEBUG": "false"
      }
    }
  }
}
```

### Using FastMCP CLI

An alternative is to use FastMCP CLI to install the server into your favorite client. FastMCP CLI supports Claude Desktop, Claude Code, Cursor, and manual JSON generation.

1. Clone this repository:

    ```sh
    git clone https://github.com/xorrkaz/cml-mcp.git
    cd cml-mcp
    ```

2. Run `uv sync` to install all the correct dependencies, including FastMCP. **Note:** on Linux and Mac, run `uv sync --all-extras` to get CLI command support for CML versions before 2.11.

3. Create a `.env` file with the following variables set:

    ```sh
    CML_URL=<URL_OF_CML_SERVER>
    CML_USERNAME=<USERNAME_ON_CML_SERVER>
    CML_PASSWORD=<PASSWORD_ON_CML_SERVER>
    CML_VERIFY_SSL=true  # Default is true; set to false if using a self-signed certificate
    DEBUG=false  # Set to true to enable debug logging
    # Optional in order to run commands
    PYATS_USERNAME=<DEVICE_USERNAME>
    PYATS_PASSWORD=<DEVICE_PASSWORD>
    PYATS_AUTH_PASS=<DEVICE_ENABLE_PASSWORD>
    ```

4. Run the FastMCP CLI command to install the server. For example:

    ```sh
    fastmcp install claude-desktop src/cml_mcp/server.py:server_mcp --project `realpath .` --env-file .env
    ```

## HTTP Transport

HTTP transport mode runs the MCP server as a standalone web service that multiple people can connect to. Instead of each person running their own server, you run one central server that everyone shares.

**When to use HTTP mode:**

- ✅ You want to run the server on a dedicated machine (not your laptop)
- ✅ Multiple team members need to connect to the same CML environment
- ✅ You want to deploy in a containerized environment (Kubernetes, Docker Swarm)
- ✅ You need centralized control and logging
- ✅ You want to implement access control lists (who can delete labs, create users, etc.)

**When to use stdio mode instead:**

- ✅ You're the only user
- ✅ You want the simplest setup
- ✅ You're just trying out the tool

### Running the HTTP Server

**Quick start:** To run the server in HTTP mode, you'll set some environment variables and then start the server with `uvicorn` (a Python web server).

#### Step 1: Install the package

```sh
uv venv
source .venv/bin/activate
uv pip install cml-mcp # or cml-mcp[pyats] for CLI commands on CML versions before 2.11
```

Or for development, clone the repository and sync dependencies:

```sh
git clone https://github.com/xorrkaz/cml-mcp.git
cd cml-mcp
uv sync # add --all-extras for CLI commands on CML versions before 2.11
```

#### Step 2: Set environment variables

You can either export these directly in your shell or create a `.env` file (recommended for persistence):

```sh
# Set environment variables
export CML_URL=<URL_OF_CML_SERVER>
export CML_MCP_TRANSPORT=http
export CML_MCP_BIND=0.0.0.0  # Accept remote clients; defaults to 127.0.0.1 (this machine only)
export CML_MCP_PORT=9000     # Optional, defaults to 9000

# Run the server with uvicorn
uvicorn cml_mcp.server:app --host 0.0.0.0 --port 9000 --workers 1
```

Or create a `.env` file with these settings:

```sh
CML_URL=<URL_OF_CML_SERVER>  # Optional in HTTP mode if using X-CML-Server-URL header
CML_MCP_TRANSPORT=http
CML_MCP_BIND=0.0.0.0  # Accept remote clients; defaults to 127.0.0.1 (this machine only)
CML_MCP_PORT=9000
CML_VERIFY_SSL=true  # Default is true; set to false if using a self-signed certificate
DEBUG=false  # Set to true to enable debug logging
# For multiple CML hosts support, use one of:
CML_ALLOWED_URLS=https://cml1.example.com,https://cml2.example.com  # Comma-separated list
# OR
CML_URL_PATTERN=^https://cml\.example\.com:443$  # Regex, must fully match scheme://host:port
# Optional: Enable access control lists for tool restrictions
CML_MCP_ACL_FILE=/path/to/acl.yaml  # Path to ACL configuration file
# Optional: Session cache idle TTL in seconds (default: 3600). Authenticated CML sessions
# are cached and reused across requests. The TTL is an idle timer — it resets on every
# request, so active sessions stay alive indefinitely. Sessions are automatically closed
# when they expire. If a cached session's CML token expires mid-use, the server will
# re-authenticate transparently. Lower this value to reclaim resources sooner after
# users become inactive, or to force re-authentication after credential rotation.
CML_SESSION_TTL=3600
```

Then run:

```sh
# Activate the virtual environment if not already active
source .venv/bin/activate

# Run the server
cml-mcp
```

The server will start and listen for plain HTTP connections on the configured address and port. For production or shared deployments, place a TLS-terminating reverse proxy (nginx, Caddy, etc.) in front of it before exposing it to clients.

### Authentication in HTTP Mode

**Important security note:** In HTTP mode, credentials work differently than stdio mode to keep your passwords secure.

**How it works:**

- Instead of storing CML passwords in environment variables (where they could be visible), each client sends their credentials securely with each request using HTTP headers
- This means different users can connect to the same server with their own CML credentials

**What you need to know:**

- **CML Credentials**: Instead of being set via environment variables (`CML_USERNAME`/`CML_PASSWORD`), CML credentials are provided via the `X-Authorization` HTTP header using Basic authentication format.
- **Optional fallback credentials (opt-in)**: By default, HTTP requests with no `X-Authorization` header are rejected. To allow such requests to fall back to a server-configured identity, set `CML_MCP_ALLOW_UNAUTHENTICATED=true` **and** set `CML_USERNAME`/`CML_PASSWORD`. The fallback applies **only** to requests that use the statically configured `CML_URL` — a request that supplies its own `X-CML-Server-URL` is always required to authenticate, so the configured credentials can never be forwarded to a client-chosen (potentially attacker-controlled) server. **Security warning:** with the fallback enabled, any client that can reach the HTTP port can act as the configured identity without authenticating. Only enable this for trusted single-tenant deployments (e.g. a personal lab). The server logs a warning at startup whenever the fallback is active.
- **PyATS Credentials**: Only used for CLI command execution on CML versions before 2.11. PyATS credentials can be provided via the `X-PyATS-Authorization` header (Basic auth) instead of `PYATS_USERNAME`/`PYATS_PASSWORD` environment variables, and the enable password via the `X-PyATS-Enable` header instead of `PYATS_AUTH_PASS`.
- **Multiple CML Hosts**: When running in HTTP mode, clients can connect to different CML servers by providing the `X-CML-Server-URL` header. For security, you must configure allowed URLs via the `CML_ALLOWED_URLS` environment variable (comma-separated list) or `CML_URL_PATTERN` (regex pattern). Matching compares only the **scheme, host, and port** of the requested URL — any userinfo (e.g. `https://trusted.example.com@evil.example.com`), path, or query is ignored, so a credentials-style prefix cannot be used to spoof an allowed host. `CML_URL_PATTERN` is applied to a canonical `scheme://host:port` origin (default ports 80/443 are filled in when omitted).
- **SSL verification**: The `X-CML-Verify-SSL` header (`true`/`false`) is honored **only** when the client supplies its own CML server via `X-CML-Server-URL`. Requests that fall back to the statically configured `CML_URL` always use the server's `CML_VERIFY_SSL` setting and cannot downgrade SSL verification via the header.
- **Unauthenticated tool discovery**: MCP protocol initialization (`initialize`) and tool listing (`tools/list`) do **not** require credentials. This allows AI clients such as Cisco AI Canvas to discover available tools before the user has supplied CML credentials. Actual tool calls always require authentication.
- **Rate limiting**: Failed authentication attempts and new logins are limited to 10 per minute per client IP and per username (in memory, per process); excess requests are rejected with "Too many authentication attempts".
- **Audit log**: Every tool call, and every request rejected before authentication, logs one `AUDIT request_id=... user=... tool=... resource=... outcome=...` line on the `cml-mcp.audit` logger (outcome: `success`, `failure` or `denied`; denials carry `reason=acl|unauthenticated|rate_limited|bad_credentials|malformed_auth`, and pre-auth denials also `client_ip`). `user` is a keyed hash (HMAC) and arguments and credentials are never logged. The key is random per process, so a user's hash is comparable only within one server run. Other log lines carry the same `request_id`. When OpenTelemetry tracing is enabled, `request_id` is the trace id and the same fields are added to the active span as `cml.user_hash`, `cml.tool`, `cml.resource_id`, `cml.audit.outcome` and `cml.audit.reason`.

Example headers:

```http
X-Authorization: Basic <base64_encoded_cml_username:cml_password>
X-PyATS-Authorization: Basic <base64_encoded_device_username:device_password>
X-PyATS-Enable: Basic <base64_encoded_enable_password>
X-CML-Server-URL: https://cml-server.example.com
```

**Note:** The `X-PyATS-Enable` header only needs the Base64-encoded enable password (not typical Basic auth format with username:password).

### Configuring MCP Clients

**The challenge:** Most AI clients (like Claude Desktop) expect a direct connection to the MCP server, but your server is now running as a web service.

**The solution:** Use `mcp-remote`, a small bridge program that connects your AI client to the HTTP server. It translates between the client's expected format and HTTP.

**What you need:** Node.js **18 or later** installed on your computer (includes the `npx` command that runs `mcp-remote`)

- [Download Node.js](https://nodejs.org/en/download/) if you don't have it (version 18+ required)

**Step 1:** Prepare your credentials (you'll need them Base64-encoded)

#### Encoding Credentials

**Why Base64?** It's a standard way to safely transmit credentials in HTTP headers. Don't worry—it's easy to generate!

**Linux/Mac - Use the terminal:**

```sh
# For CML credentials (X-Authorization header)
echo -n "username:password" | base64

# For device credentials (X-PyATS-Authorization header)
echo -n "device_username:device_password" | base64

# For enable password (X-PyATS-Enable header) - just the password
echo -n "enable_password" | base64
```

**Windows (use WSL):**

```sh
wsl bash -c 'echo -n "username:password" | base64'
wsl bash -c 'echo -n "device_username:device_password" | base64'
wsl bash -c 'echo -n "enable_password" | base64'
```

**Windows (PowerShell):**

```powershell
# For credentials with username:password format
[Convert]::ToBase64String([Text.Encoding]::UTF8.GetBytes("username:password"))

# For enable password only
[Convert]::ToBase64String([Text.Encoding]::UTF8.GetBytes("enable_password"))
```

**Step 2:** Configure your MCP client

Now that you have your Base64-encoded credentials, add this to your MCP client configuration (e.g., Claude Desktop's `claude_desktop_config.json`):

```json
{
  "mcpServers": {
    "Cisco Modeling Labs CML": {
      "command": "npx",
      "args": [
        "-y",
        "mcp-remote",
        "https://<server_host>/mcp",
        "--header",
        "X-Authorization:${CML_AUTH_HEADER}",
        "--header",
        "X-PyATS-Authorization:${PYATS_AUTH_HEADER}"
      ],
      "env": {
        "CML_AUTH_HEADER": "Basic <base64_encoded_cml_credentials>",
        "PYATS_AUTH_HEADER": "Basic <base64_encoded_device_credentials>"
      }
    }
  }
}
```

**Why use env vars for the header values?** There is a known bug in Cursor and Claude Desktop on Windows where spaces inside `args` entries are not escaped correctly, silently mangling header values. Putting the credential string in an `env` var (where spaces are safe) and referencing it with no space around the `:` in `args` avoids this on all platforms.

**Customize your configuration:**

- `<server_host>`: The hostname or HTTPS address of your reverse proxy (e.g., `cml-mcp.mycompany.com`)
- `<base64_encoded_cml_credentials>`: Paste the Base64 string you generated for your CML username:password
- `<base64_encoded_device_credentials>`: Paste the Base64 string you generated for your device username:password

> [!TIP]
> **`npx` not found?** `npx` is included with Node.js but may not be on the PATH seen by your MCP client. Run `which npx` (macOS/Linux) or `where npx` (Windows) in a terminal to get the full path, then replace `"npx"` in the `"command"` field with that value (e.g., `"/usr/local/bin/npx"`).

#### HTTPS with Self-Signed Certificates

If your reverse proxy uses a self-signed certificate, add `NODE_TLS_REJECT_UNAUTHORIZED` to disable Node.js TLS validation:

```json
{
  "mcpServers": {
    "Cisco Modeling Labs CML": {
      "command": "npx",
      "args": [
        "-y",
        "mcp-remote",
        "https://<server_host>/mcp",
        "--header",
        "X-Authorization:${CML_AUTH_HEADER}",
        "--header",
        "X-PyATS-Authorization:${PYATS_AUTH_HEADER}"
      ],
      "env": {
        "CML_AUTH_HEADER": "Basic <base64_encoded_cml_credentials>",
        "PYATS_AUTH_HEADER": "Basic <base64_encoded_device_credentials>",
        "NODE_TLS_REJECT_UNAUTHORIZED": "0"
      }
    }
  }
}
```

### Docker with HTTP Transport

You can also run the server in HTTP mode using Docker:

```sh
docker run -d \
  --rm \
  --name cml-mcp \
  -p 9000:9000 \
  -e CML_URL=<URL_OF_CML_SERVER> \
  -e CML_MCP_TRANSPORT=http \
  xorrkaz/cml-mcp:latest
```

This exposes the HTTP server on port 9000, allowing external MCP clients to connect.

#### Using ACLs with Docker

To use ACLs in Docker, mount your ACL file to `/app/acl.yaml`:

```sh
docker run -d \
  --rm \
  --name cml-mcp \
  -p 9000:9000 \
  -v /path/to/your/acl.yaml:/app/acl.yaml:ro \
  -e CML_URL=<URL_OF_CML_SERVER> \
  -e CML_MCP_TRANSPORT=http \
  xorrkaz/cml-mcp:latest
```

The container sets `CML_MCP_ACL_FILE` to `/app/acl.yaml` when something is mounted there, so you just need to mount your ACL configuration file to that path. If you set `CML_MCP_ACL_FILE` yourself, the file must exist: a missing file denies all tools.

## Access Control Lists (HTTP Mode Only)

**What are ACLs and why would I use them?**

Access Control Lists let you control who can do what in your CML environment when running in HTTP mode. Think of it like permissions in a file system—you can decide which team members can delete labs, create users, or just view information.

**Real-world scenarios:**

- 🎓 **Training environment:** Students can create and manage their own labs, but can't delete other users' labs or modify system settings
- 👥 **Team environment:** Junior engineers can view and work with labs, but only senior staff can delete resources
- 🔒 **Controlled access:** Contractors can execute show commands but can't modify configurations or delete anything

**Important:** ACLs only work in HTTP transport mode. If you're using stdio mode (direct connection), everyone has full access.

### ACL Configuration

ACLs fail closed: if the configured ACL file is missing, cannot be parsed, is empty or is invalid, all tools are denied. A user whose entry is malformed is denied all tools, and so is an API-token user whose CML username cannot be looked up when the file has per-user rules.

To enable ACLs, set the `CML_MCP_ACL_FILE` environment variable to point to your ACL YAML file:

```sh
export CML_MCP_ACL_FILE=/path/to/acl.yaml
```

Or add it to your `.env` file:

```sh
CML_MCP_ACL_FILE=/path/to/acl.yaml
```

### ACL File Format

The ACL file uses the following structure:

```yaml
---
# If a user is not explicitly mentioned in the file, they are denied tool use when
# default_enabled is False. By default (when default_enabled is True or omitted),
# users not explicitly named in the file are allowed to call all tools.
default_enabled: False
users:
    # Admin is allowed to call all tools.
    admin: {}
    # jdoe is allowed all tools but delete_cml_lab and delete_cml_node.
    jdoe:
        disabled_tools:
            - delete_cml_lab
            - delete_cml_node
    # jsmith is only allowed to call exec-mode CLI commands, never config changes.
    jsmith:
        enabled_tools:
            - send_cli_command
```

### Configuration Options

- **`default_enabled`** (boolean, default: `true`): Controls the default behavior for users not explicitly listed in the ACL file.
  - `true`: Users not in the ACL file can access all tools (permissive default)
  - `false`: Users not in the ACL file cannot access any tools (restrictive default)

- **`users`** (object): A mapping of CML usernames to their tool access rules. Each user can have:
  - **`enabled_tools`** (list): An allow list of tool names the user can access. If specified, the user can only access these tools.
  - **`disabled_tools`** (list): A block list of tool names the user cannot access. The user can access all other tools.
  - If both lists are specified, `enabled_tools` takes precedence
  - An empty user configuration (`{}`) allows access to all tools regardless of `default_enabled`

### ACL Behavior

The ACL system follows this evaluation order:

1. If no ACL file is configured, all users can access all tools
2. If a user has an `enabled_tools` list, they can only access those specific tools
3. If a user has a `disabled_tools` list (and no `enabled_tools`), they can access all tools except those listed
4. If a user is not in the ACL file, the `default_enabled` setting determines their access
5. If a user is in the ACL file with an empty configuration, they can access all tools

### Example Use Cases

**Restrictive Environment** - Only allow specific users:

```yaml
default_enabled: False
users:
    admin: {}  # Admin has full access
    developer:
        enabled_tools:
            - get_cml_labs
            - get_nodes_for_cml_lab
            - send_cli_command
```

**Permissive Environment** - Block specific actions:

```yaml
default_enabled: True
users:
    intern:
        disabled_tools:
            - delete_cml_lab
            - delete_cml_node
            - delete_cml_user
            - delete_cml_group
```

For a complete example, see [acl.yaml.example](https://github.com/xorrkaz/cml-mcp/blob/main/acl.yaml.example) in the repository.

### Tool Names Reference

To configure ACLs, you'll need to know the exact tool names. Here are all available tools:

**Lab Management:** `get_cml_labs`, `create_empty_lab`, `create_full_lab_topology`, `modify_cml_lab`, `set_cml_lab_permissions`, `start_cml_lab`, `stop_cml_lab`, `wipe_cml_lab`, `delete_cml_lab`, `get_cml_lab_by_title`, `download_lab_topology`, `clone_cml_lab`

**Node Management:** `get_cml_node_definitions`, `get_node_definition_detail`, `add_node_to_cml_lab`, `modify_cml_node`, `get_nodes_for_cml_lab`, `configure_cml_node`, `extract_cml_node_configuration`, `start_cml_node`, `stop_cml_node`, `wipe_cml_node`, `delete_cml_node`, `get_console_log`, `send_cli_command`, `send_cli_config_command`

**Interface & Link Management:** `add_interface_to_node`, `get_interfaces_for_node`, `connect_two_nodes`, `get_all_links_for_lab`, `apply_link_conditioning`, `start_cml_link`, `stop_cml_link`, `connect_cml_link`, `disconnect_cml_link`

**Annotations:** `get_annotations_for_cml_lab`, `add_text_annotation`, `add_rectangle_annotation`, `add_ellipse_annotation`, `add_line_annotation`, `delete_annotation_from_lab`

**Packet Capture:** `start_packet_capture`, `stop_packet_capture`, `check_packet_capture_status`, `get_captured_packet_overview`, `get_packet_capture_data`

**User & Group Management:** `get_cml_users`, `create_cml_user`, `delete_cml_user`, `get_cml_groups`, `create_cml_group`, `delete_cml_group`

**System Information:** `get_cml_information`, `get_cml_status`, `get_cml_statistics`, `get_cml_licensing_details`

## Troubleshooting mcp-remote

### Diagnosing connection problems

Add `--debug` to the `args` list to write a detailed connection log to `~/.mcp-auth/<server_hash>_debug.log`:

```json
"args": ["-y", "mcp-remote", "https://<server_host>/mcp", "--debug", ...]
```

### Headers are being mangled

If credentials appear corrupted, you are likely hitting the Cursor / Windows Claude Desktop spaces-in-args bug. Use the env var pattern shown in [Configuring MCP Clients](#configuring-mcp-clients) (no space around `:` in the arg, value in `env`).

### Check your Node.js version

`mcp-remote` requires Node.js 18 or later. Run `node --version` to check. Claude Desktop uses your system Node, even if a newer version is installed via a version manager.

## Using CML API Tokens (JWT)

Instead of a username and password, you can authenticate with a CML API token (JWT; CML 2.11 or newer). Tokens are created in CML under **Settings > API Tokens** (or via `POST /api/v0/access_tokens`). They are revocable and expire, so they are a better fit for long-running agents than a password.

**Credentials are configured only in your MCP client/agent configuration (environment variables or HTTP headers). The server deliberately offers no tool for supplying or changing credentials, so a token never passes through the LLM or the conversation.** Do not paste tokens into chat.

### stdio mode: `CML_JWT`

Set `CML_JWT` in the `env` block of the client configuration, and omit `CML_USERNAME`/`CML_PASSWORD` (the server refuses to start if both, or neither, are set):

```json
{
  "mcpServers": {
    "Cisco Modeling Labs CML": {
      "command": "uvx",
      "args": ["cml-mcp"],
      "env": {
        "CML_URL": "<URL_OF_CML_SERVER>",
        "CML_JWT": "<CML_API_TOKEN>"
      }
    }
  }
}
```

With Docker, start from the [Docker configuration](#with-cli-command-support-docker) and replace the `CML_USERNAME` and `CML_PASSWORD` entries with `CML_JWT`, both in `args` (`"-e", "CML_JWT"`) and in `env`.

### HTTP mode: `X-Authorization: Bearer`

Send the token in the `X-Authorization` header with the `Bearer` scheme (via `mcp-remote`, keep the value in an `env` var as shown in [Configuring MCP Clients](#configuring-mcp-clients)):

```json
{
  "mcpServers": {
    "Cisco Modeling Labs CML": {
      "command": "npx",
      "args": ["-y", "mcp-remote", "https://<server_host>/mcp", "--header", "X-Authorization:${CML_AUTH_HEADER}"],
      "env": {
        "CML_AUTH_HEADER": "Bearer <CML_API_TOKEN>"
      }
    }
  }
}
```

Clients with native HTTP support can set the same header directly, e.g. `"headers": {"X-Authorization": "Bearer <CML_API_TOKEN>"}`.

### Rotating or replacing a token

When a token expires or is revoked, tool calls fail with an error saying so. Create a new token in CML, and update your client configuration:

- **stdio mode:** change `CML_JWT`, then restart the MCP server (usually by restarting the client).
- **HTTP mode:** change the `X-Authorization` header, then reconnect the client if it only reads its configuration at startup. The server does not need a restart. It caches sessions by credential, so the new one (token or password) gets a new session, and the old session is closed after `CML_SESSION_TTL` seconds without use.

## Observability (OpenTelemetry)

`cml-mcp` can export a trace span for every tool call, so you can see request latency and failures in an observability backend like Jaeger, Grafana Tempo, or Datadog. It's off by default and adds no overhead until you turn it on.

### Enable it

1. Install with the `opentelemetry` extra:

    ```sh
    uvx cml-mcp[opentelemetry]   # combine with PyATS: cml-mcp[pyats,opentelemetry]
    ```

2. Point it at your OTLP/gRPC collector:

    ```json
    "env": {
        "ENABLE_OTEL": "true",
        "OTEL_EXPORTER_OTLP_ENDPOINT": "http://localhost:4317"
    }
    ```

Both variables are required together. If you didn't install the `opentelemetry` extra, tracing is silently skipped and the server starts normally.

Besides traces, the same endpoint receives:

- **Audit logs**: only the `cml-mcp.audit` logger is exported as OTel log records (HTTP mode), each carrying the trace id of its request. Other logs stay local.
- **A counter**, `cml_mcp.tool_calls`, with the labels `tool` (`unknown` for names the server doesn't have, `-` for requests rejected before authentication) and `outcome` (`success`, `failure` or `denied`). Users and resource ids are deliberately not labels.

Metrics are exported every 60 seconds by default; set `OTEL_METRIC_EXPORT_INTERVAL` (milliseconds) to change that.

### Try it locally

Don't have a collector handy? Run a lightweight one:

```sh
brew install nico-barbas/brew/otel-desktop-viewer   # macOS
otel-desktop-viewer                                  # UI at http://localhost:8000, OTLP on :4317
```

Or use [Jaeger](https://www.jaegertracing.io/) for a fuller UI:

```sh
docker run -d --name jaeger -p 16686:16686 -p 4317:4317 jaegertracing/all-in-one:latest
```

Then browse to [http://localhost:16686](http://localhost:16686).

### Need something else?

For other exporters, sampling, or auto-instrumentation options, see FastMCP's [telemetry docs](https://gofastmcp.com/v3/servers/telemetry).

## Environment Variables Reference

### Required (stdio mode)

- `CML_URL` - URL of your CML server (e.g., `https://cml.example.com`)
- `CML_USERNAME` - Username for CML authentication
- `CML_PASSWORD` - Password for CML authentication

  > **HTTP mode:** `CML_USERNAME` and `CML_PASSWORD` are *optional* and act as fallback credentials when an incoming request omits the `X-Authorization` header (and only when `CML_MCP_ALLOW_UNAUTHENTICATED=true`). The fallback applies **only** to the statically configured `CML_URL`; a request that supplies its own `X-CML-Server-URL` is never given these credentials, so the configured identity cannot be exfiltrated to a client-chosen server. Leave them unset unless you intentionally want any unauthenticated client to assume those credentials.

- `CML_JWT` - CML API token (JWT), used **instead of** `CML_USERNAME`/`CML_PASSWORD`. Mutually exclusive with them: in stdio mode the server refuses to start if both are set, or if neither is set. Obtain a token via CML's Settings > API Tokens (or the `POST /api/v0/access_tokens` API), then set `CML_JWT` to the raw token value. Recommended for long-running agent sessions since it survives MCP server restarts without requiring a password. If the token expires or is revoked, tool calls fail with a clear error instructing you to obtain a new token; set a new `CML_JWT` in your client configuration and restart the server (see [Using CML API Tokens (JWT)](#using-cml-api-tokens-jwt)). Credentials are never accepted through tool calls. CML API tokens require CML 2.11 or newer. The CLI tools (`send_cli_command`, `send_cli_config_command`) use the CML `/cli` API when authenticating with a token only, which also needs CML 2.11+; with username/password they use PyATS and work on older releases.

  > **HTTP mode:** `CML_JWT` is *optional* and, like `CML_USERNAME`/`CML_PASSWORD`, only used as fallback-identity credentials when `CML_MCP_ALLOW_UNAUTHENTICATED=true`. Per-request token auth is provided via `X-Authorization: Bearer <token>` instead (see [HTTP Transport Mode](#http-transport-mode) above).

### Optional

- `CML_VERIFY_SSL` - Verify SSL certificates (default: `true`). CML ships with a self-signed certificate, so most users must set this to `false` (or install a CA-signed certificate / point `CA_BUNDLE` at the self-signed cert).
- `DEBUG` - Enable debug logging (default: `false`)
- `PYATS_USERNAME` - Device username for CLI commands (`PYATS_*` variables are only used with CML versions before 2.11)
- `PYATS_PASSWORD` - Device password for CLI commands
- `PYATS_AUTH_PASS` - Device enable password for CLI commands
- `ENABLE_OTEL` - Set to `true` to enable the built-in OpenTelemetry OTLP/gRPC trace exporter (default: `false`; requires `cml-mcp[opentelemetry]`)
- `OTEL_EXPORTER_OTLP_ENDPOINT` - OTLP/gRPC collector endpoint (e.g. `http://localhost:4317`); required alongside `ENABLE_OTEL=true`

### HTTP Transport Mode

- `CML_MCP_TRANSPORT` - Set to `http` for HTTP mode (default: `stdio`)
- `CML_MCP_BIND` - IP address to bind HTTP server (default: `127.0.0.1`, this machine only; the Docker image uses `0.0.0.0`). Set `0.0.0.0` to accept remote clients.
- `CML_MCP_ALLOWED_ORIGINS` - Comma-separated list of browser origins (e.g. `https://app.example.com`) allowed to call the server. Requests with any other `Origin` header get a 403, which protects against DNS rebinding. Loopback origins and clients that send no `Origin` header (native MCP clients, `mcp-remote`) are always accepted.
- `CML_MCP_PORT` - Port for HTTP server (default: `9000`)
- `CML_ALLOWED_URLS` - Comma-separated list of allowed CML URLs in HTTP mode (matched on scheme/host/port only)
- `CML_URL_PATTERN` - Regex pattern for allowed CML URLs, fully matched (`re.fullmatch`) against a canonical `scheme://host:port` origin, so anchor it and include the port (alternative to `CML_ALLOWED_URLS`)
- `CML_MCP_ACL_FILE` - Path to YAML file for access control lists (tool restrictions per user). A missing or invalid file denies all tools.
- `CML_PCAP_MAX_SIZE_BYTES` - Largest packet capture `get_packet_capture_data` can be asked to return (default: `67108864`, 64 MiB). The tool itself stops at 1 MiB unless the caller raises its `max_bytes` parameter.
- `CML_SESSION_TTL` - Idle time-to-live (in seconds) for cached CML sessions in HTTP mode (default: `3600`). The timer resets on every request — sessions only expire after this many seconds of inactivity. Expired sessions are closed automatically by a background sweep (every `min(TTL, 300)` seconds), even if never used again. If a cached session's CML token expires mid-use, the server re-authenticates transparently. Lower this value to reclaim resources sooner after users become inactive, or to force re-authentication after credential rotation.

### Test Environment Variables

- `USE_MOCKS` - Use mock data instead of live CML server (default: `true`)
