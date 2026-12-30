#!/usr/bin/env bash
set -e

# Environment variables with defaults
CML_URL=${CML_URL:-https://cml.host.internal}
CML_MCP_TRANSPORT=${CML_MCP_TRANSPORT:-stdio}
CML_MCP_BIND=${CML_MCP_BIND:-0.0.0.0}
CML_MCP_PORT=${CML_MCP_PORT:-9000}
DEBUG=${DEBUG:-false}

# Export for Python to pick up
export CML_URL
export CML_MCP_TRANSPORT
export CML_MCP_BIND
export CML_MCP_PORT
export DEBUG

# A configured ACL file that is missing denies every tool, so only default to the documented mount point when something is
# mounted there. -e rather than -f: Docker creates a directory when the host path is wrong, which must fail closed.
if [ -z "${CML_MCP_ACL_FILE+x}" ] && [ -e /app/acl.yaml ]; then
  export CML_MCP_ACL_FILE=/app/acl.yaml
fi

if [ "$CML_MCP_TRANSPORT" = "stdio" ]; then
  # stdio mode requires credentials in environment
  # (settings.py rejects setting both CML_JWT and a username/password)
  if [ -z "$CML_JWT" ] && { [ -z "$CML_USERNAME" ] || [ -z "$CML_PASSWORD" ]; }; then
    # stderr, because stdout carries the MCP protocol in stdio mode
    echo "ERROR: Either CML_JWT, or both CML_USERNAME and CML_PASSWORD, must be set for stdio transport." >&2
    echo "       In HTTP mode, credentials are provided via X-Authorization header." >&2
    exit 1
  fi
  exec cml-mcp
else
  # HTTP mode - credentials provided per-request via headers
  exec uvicorn cml_mcp.server:app \
    --host "${CML_MCP_BIND}" \
    --port "${CML_MCP_PORT}" \
    --workers 1 \
    --access-log
fi
