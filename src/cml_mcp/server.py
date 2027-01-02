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
Main server module for CML MCP.
This module initializes the FastMCP server and registers all tools from modular components.
"""

import logging
import os
from importlib.metadata import PackageNotFoundError, version

from starlette.middleware import Middleware as ASGIMiddleware

from cml_mcp.settings import settings

# Import dependencies first to ensure global client initialization happens before other imports
from cml_mcp.tools import dependencies  # noqa: F401 - imported for side effects (global client init)
from cml_mcp.tools import (
    annotations,
    cli,
    interfaces,
    labs,
    links,
    middleware,
    node_definitions,
    nodes,
    pcap,
    system,
    users_groups,
)
from cml_mcp.tools.compact import CompactSchemas

# Set up root logging for cml-mcp and all submodules
logger = logging.getLogger("cml-mcp")
loglevel = logging.DEBUG if os.getenv("DEBUG", "false").lower() == "true" else logging.INFO
logger.setLevel(loglevel)
# Configure handler with format that will cascade to all cml-mcp.* loggers
if not logger.handlers:
    handler = logging.StreamHandler()
    handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(threadName)s %(name)s [%(request_id)s]: %(message)s"))
    handler.addFilter(dependencies.RequestIdLogFilter())
    logger.addHandler(handler)
    # Allow propagation to ensure all child loggers (cml-mcp.*) inherit this configuration
    logger.propagate = False  # Don't propagate to root, but children will inherit our handler

# Load ACL configuration if using HTTP transport
if settings.cml_mcp_transport == "http":
    middleware.load_acl_data()
    # Warn loudly when the unauthenticated fallback is enabled with default credentials configured.
    if settings.cml_mcp_allow_unauthenticated and settings.cml_username and settings.cml_password:
        logger.warning(
            "HTTP transport accepting unauthenticated requests; clients with no X-Authorization header will run as '%s'."
            " Disable CML_MCP_ALLOW_UNAUTHENTICATED for production deployments.",
            settings.cml_username,
        )

# OTel needs to be enabled before FastMCP is imported.
if os.getenv("ENABLE_OTEL", "false").lower() == "true" and os.getenv("OTEL_EXPORTER_OTLP_ENDPOINT", ""):
    try:
        from opentelemetry import trace
        from opentelemetry.exporter.otlp.proto.grpc.trace_exporter import OTLPSpanExporter
        from opentelemetry.sdk.trace import TracerProvider
        from opentelemetry.sdk.trace.export import BatchSpanProcessor

        provider = TracerProvider()
        processor = BatchSpanProcessor(OTLPSpanExporter(endpoint=f"{os.getenv('OTEL_EXPORTER_OTLP_ENDPOINT')}"))
        provider.add_span_processor(processor)
        trace.set_tracer_provider(provider)
    except ImportError:
        logger.warning(
            "OpenTelemetry is enabled but required packages are not installed. Install opentelemetry-sdk and"
            "opentelemetry-exporter-otlp to enable tracing."
        )
    except Exception:
        logger.exception("Failed to initialize OpenTelemetry")

    # Audit records go to the collector as OTel log records (carrying the active trace id) and the tool-call counter as a
    # metric. Each signal is set up on its own so a failure here never disables tracing.
    try:
        from opentelemetry import metrics
        from opentelemetry.exporter.otlp.proto.grpc.metric_exporter import OTLPMetricExporter
        from opentelemetry.sdk.metrics import MeterProvider
        from opentelemetry.sdk.metrics.export import PeriodicExportingMetricReader

        endpoint = f"{os.getenv('OTEL_EXPORTER_OTLP_ENDPOINT')}"
        metrics.set_meter_provider(MeterProvider(metric_readers=[PeriodicExportingMetricReader(OTLPMetricExporter(endpoint=endpoint))]))
    except ImportError:
        logger.warning("OpenTelemetry metrics packages are not installed; the tool-call counter is not exported.")
    except Exception:
        logger.exception("Failed to initialize OpenTelemetry metrics")
    try:
        try:  # opentelemetry-sdk 1.46 and later
            from opentelemetry.exporter.otlp.proto.grpc.log_exporter import OTLPLogExporter
            from opentelemetry.instrumentation.logging.handler import LoggingHandler
            from opentelemetry.sdk.logs import LoggerProvider
            from opentelemetry.sdk.logs.export import BatchLogRecordProcessor
        except ImportError:  # older SDKs ship the handler themselves
            from opentelemetry.exporter.otlp.proto.grpc._log_exporter import OTLPLogExporter
            from opentelemetry.sdk._logs import LoggerProvider, LoggingHandler  # pyright: ignore[reportAttributeAccessIssue]
            from opentelemetry.sdk._logs.export import BatchLogRecordProcessor

        log_provider = LoggerProvider()
        log_provider.add_log_record_processor(
            BatchLogRecordProcessor(OTLPLogExporter(endpoint=f"{os.getenv('OTEL_EXPORTER_OTLP_ENDPOINT')}"))
        )
        # Only the audit logger is exported, so debug and error logs stay local.
        logging.getLogger("cml-mcp.audit").addHandler(LoggingHandler(logger_provider=log_provider))
    except ImportError:
        logger.warning("OpenTelemetry logging packages are not installed; audit records are not exported as OTel logs.")
    except Exception:
        logger.exception("Failed to initialize OpenTelemetry logs")

from fastmcp import FastMCP  # noqa: E402  # OTel must be configured before importing FastMCP

try:
    server_version = version("cml-mcp")
except PackageNotFoundError:  # Running from a source tree that was never installed
    server_version = "unknown"

# Sent to clients at initialization. Written for the LLM: only cross-tool facts that no single tool description covers.
SERVER_INSTRUCTIONS = """\
Build and operate Cisco Modeling Labs (CML) network labs.

- Labs, nodes, interfaces and links are identified by UUID. Find a lab with get_cml_labs or get_cml_lab_by_title, then its \
nodes with get_nodes_for_cml_lab. Never guess a UUID.
- send_cli_command and send_cli_config_command are the exception: they take the node label (e.g. "R1"), not the node UUID.
- To build a lab step by step: create_empty_lab, add_node_to_cml_lab, then connect_two_nodes with interface UUIDs from \
get_interfaces_for_node. To create a whole lab at once, use create_full_lab_topology. Valid node types come from \
get_cml_node_definitions.
- Nodes must be started and fully booted before they accept CLI commands. Set a day0 (initial boot) configuration with configure_cml_node \
before the first boot.
- Tools that wipe or delete need confirm=true. Tell the user what will be lost and get their explicit approval first.
- Credentials are configured outside the conversation. Never ask the user for a password or token; if authentication fails, \
tell them to update their MCP client configuration.
"""

# Initialize FastMCP server
server_mcp = FastMCP(
    name="Cisco Modeling Labs CML",
    version=server_version,
    instructions=SERVER_INSTRUCTIONS,
    website_url="https://www.cisco.com/go/cml",
    # icons=[Icon(src="https://www.marcuscom.com/cml-mcp/img/cml_icon.png", mimeType="image/png", sizes=["any"])],
)

# Add middleware for HTTP transport
app = None
if settings.cml_mcp_transport == "http":
    server_mcp.add_middleware(middleware.CustomHttpRequestMiddleware())
    app = server_mcp.http_app(
        middleware=[ASGIMiddleware(middleware.OriginValidationMiddleware, allowed_origins=settings.cml_mcp_allowed_origins)]
    )

# Register all tools from modules
logger.info("Registering tools...")
system.register_tools(server_mcp)
users_groups.register_tools(server_mcp)
node_definitions.register_tools(server_mcp)
labs.register_tools(server_mcp)
nodes.register_tools(server_mcp)
interfaces.register_tools(server_mcp)
links.register_tools(server_mcp)
annotations.register_tools(server_mcp)
pcap.register_tools(server_mcp)
cli.register_tools(server_mcp)
server_mcp.add_transform(CompactSchemas())
logger.info("All tools registered successfully")
