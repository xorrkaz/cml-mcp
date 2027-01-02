# AGENTS.md — CML MCP Server

## Project Overview

`cml-mcp` is a [Model Context Protocol (MCP)](https://modelcontextprotocol.io/) server that exposes Cisco Modeling Labs (CML) operations as AI-callable tools. It is written in Python (≥ 3.12) using [FastMCP](https://github.com/jlowin/fastmcp) and the `virl2_client` library. The package is published to PyPI as `cml-mcp` and to Docker Hub as `xorrkaz/cml-mcp`.

## Compatibility Goal

**This server must work across the widest possible range of MCP clients and tool-calling LLMs** — flagship hosted models (Claude, GPT-4-class, Gemini), AI Canvas, Cursor, Claude Desktop, LM Studio, and local / open-weight models (Gemma, Llama, Qwen, etc.). Optimize the public surface for the lowest-common-denominator client. In particular, **assume the LLM may rely on the per-parameter `inputSchema` more than on the docstring** — small models often parse structured schema cheaply and skim prose. Every design decision (flat primitive args, rich per-parameter constraints, `Literal[...]` over free strings, typed return shapes) traces back to this goal.

## Repository Layout

```
src/cml_mcp/
  __main__.py          # CLI entry point (cml-mcp command)
  server.py            # FastMCP app wiring; registers all tool modules
  cml_client.py        # Async HTTP wrapper around the CML REST API
  settings.py          # Pydantic-settings config (env vars)
  types.py             # Shared response types used across tool modules
  cml/                 # Auto-generated Pydantic schemas from CML (Cisco license)
  tools/               # One module per functional area (see below)
    cache.py           # Thread-safe async session cache for HTTP mode
    dependencies.py    # Shared CML client dependency
    middleware.py      # HTTP middleware and ACL enforcement
    model_helpers.py   # Lenient Pydantic construction (strips unknown fields, accepts JSON strings, ignores nulls CML should not have sent)
    params.py          # Parameter types shared by several tools (Confirm, WaitForConvergence, WaitTimeout, Offset)
    convergence.py     # Bounded wait for labs and nodes to boot, with progress notifications
    results.py         # Paging of long lists, with a note saying what was left out
    compact.py         # Shrinks the tool schemas that clients load up front
    errors.py          # Turns CML and unexpected errors into safe, useful ToolErrors
tests/
  conftest.py          # Fixtures; USE_MOCKS env var switches mock ↔ live mode
  mocks/               # Pre-recorded JSON responses for offline testing
  input_data/          # Sample topology YAML files
acl.yaml.example       # Reference for HTTP-mode ACL configuration
server.json            # MCP server registry metadata
Justfile               # Task runner (test, build, publish, clean, …)
pyproject.toml         # Build config; linters: black (140), isort, flake8, pyright
```

## Tool Modules (`src/cml_mcp/tools/`)

Each module exposes a `register_tools(mcp)` function called from `server.py`.

| Module | Tools |
|---|---|
| `labs.py` | get_cml_labs, create_empty_lab, create_full_lab_topology, modify_cml_lab, set_cml_lab_permissions, start/stop/wipe/delete_cml_lab, get_cml_lab_by_title, download_lab_topology, clone_cml_lab |
| `nodes.py` | get_nodes_for_cml_lab, add_node_to_cml_lab, modify_cml_node, configure_cml_node, extract_cml_node_configuration, start/stop/wipe/delete_cml_node |
| `node_definitions.py` | get_cml_node_definitions, get_node_definition_detail, list_cml_uploaded_image_files, create/modify/delete_cml_node_definition, create/modify/delete_cml_image_definition |
| `interfaces.py` | add_interface_to_node (returns a list — a single slot request may add multiple interfaces), get_interfaces_for_node |
| `links.py` | connect_two_nodes, get_all_links_for_lab, apply_link_conditioning, start/stop_cml_link, connect/disconnect_cml_link |
| `annotations.py` | get_annotations_for_cml_lab, add_text_annotation, add_rectangle_annotation, add_ellipse_annotation, add_line_annotation, delete_annotation_from_lab |
| `pcap.py` | start/stop_packet_capture, check_packet_capture_status, get_captured_packet_overview, get_packet_capture_data |
| `users_groups.py` | get_cml_users/groups, create/delete_cml_user/group |
| `system.py` | get_cml_information, get_cml_status, get_cml_statistics, get_cml_licensing_details |
| `cli.py` | send_cli_command, send_cli_config_command (PyATS/Unicon), get_console_log |

## Key Conventions

- **Object arguments** — Most tools use flat primitive parameters (str, int, bool, etc.) for better LLM compatibility, especially with smaller / open-weight models. Only `create_full_lab_topology` still accepts `Model | dict | str` and uses `model_helpers.lenient_construct` to strip unknown fields and parse JSON-encoded strings (helpful for clients like AI Canvas).
- **Destructive tools** — every `wipe_*` and `delete_*` tool takes `confirm: Confirm = False` (from `tools/params.py`) and raises a `ToolError` describing the effect until it is called again with `confirm=true`. The `CRITICAL:` docstring line tells the LLM to ask the user first. MCP elicitation is not used, because several clients do not support it cleanly. See "Two-stage confirm for destructive tools" in [DEVELOPMENT.md](DEVELOPMENT.md).
- **Admin-only tools** — `create_cml_user`, `delete_cml_user`, `create_cml_group`, `delete_cml_group`, `list_cml_uploaded_image_files`, `create/modify/delete_cml_node_definition`, `create/modify/delete_cml_image_definition` check `client.is_admin()` at runtime and raise if the caller is not an admin.
- **Node and image definitions** — `create_cml_node_definition` and `modify_cml_node_definition` take the YAML CML exports instead of flat arguments, because `NodeDefinition` is deeply nested (the same exception as `create_full_lab_topology`). The image definition tools are flattened from `ImageDefinition`, with `id` exposed as `image_id` (see `PARAM_ALIASES` in `tests/test_schema_drift.py`). The create and modify tools are non-destructive; the delete tools are destructive and need `confirm=true`. CML only offers `PUT`, which resets omitted fields: `modify_cml_node_definition` therefore needs the complete YAML, while `modify_cml_image_definition` reads the stored definition and merges the supplied fields into it. The exception is `configuration`: CML stores it but never returns it, so it is reset to the node definition's default unless the caller supplies it again. CML refuses to change `disk_image*`, so the modify tool does not expose them. Both node definition tools refuse YAML without `inherited`: CML 2.11 accepts it, but `GET /simplified_node_definitions` then fails for every node definition. There is no upload tool: disk images are uploaded through the CML UI or `virl2_client`.
- **CLI commands** — `send_cli_command` (exec/operational mode) and `send_cli_config_command` (configuration mode) share `_run_cli` in `tools/cli.py`. On CML 2.11+ (or without a password) it uses CML's `POST .../nodes/{id}/cli` API; on older versions it uses PyATS (via `virl2_client.ClPyats`) in `_run_cli_command_sync`. `send_cli_config_command` enters configuration mode automatically; omit `configure terminal` / `end`. `label` is the node label, not the UUID. Both tools, plus `get_console_log`, accept an optional `console` integer (default `0`) to select which serial port to use; Docker-based nodes often expose a second console on index `1`. The sync helper serializes CLI operations while it changes the process-wide working directory, and always calls `pylab.cleanup()` in a `finally` block -- `ClPyats` builds a fresh testbed/connection per call and never reuses it, so skipping cleanup leaks an SSH/pty file descriptor per invocation.
- **Packet capture data** — `get_packet_capture_data` returns a base64-encoded PCAP binary. Decode and save as `.pcap` for Wireshark/tcpdump. Its `max_bytes` parameter (default 1 MiB) protects the LLM's context; `CML_PCAP_MAX_SIZE_BYTES` is the upper limit whatever the caller asks for.
- **Bounded results** — labs and packets, whose lists can grow very long, take `limit`/`offset`, and the console log takes `max_entries`. They return through `page()` / `partial_list()` in `tools/results.py`, which keep the structured output a plain list and add a second text block saying what was left out. Never shorten a result silently.
- **Small tool list** — clients load every tool into the LLM's context up front. The `CompactSchemas` transform (`tools/compact.py`) strips output schemas to names, types, enums, required fields and non-null defaults (plus the descriptions of numbers, which give units), and removes example UUIDs from inputs. Input constraints are untouched. So put anything the LLM must know about a result in the docstring, not in a response model's field description. Prefer returning an id over echoing a large object. `tests/test_compact_schemas.py` fails if the list grows past its limit.
- **Bounded waits** — `wait_for_convergence` goes through `wait_until_converged()`, which reports MCP progress and raises a `ToolError` after `wait_timeout` seconds. Do not add unbounded polling loops.
- **Authentication per request** — `CMLClient` does not check the token before each request. On a 401 it logs in again (once, even with concurrent requests) and repeats the request once.
- **API token auth** — `CML_JWT` (stdio) / `X-Authorization: Bearer <token>` (HTTP) authenticates with a CML API token (JWT) instead of username/password; see `cml_client.py`'s `CMLClient.login()`/`check_authentication()` and `CMLTokenExpiredError`. Mutually exclusive with `CML_USERNAME`/`CML_PASSWORD` in stdio mode (validated at startup in `settings.py`). When the token expires or is revoked mid-session or after a restart, `CMLTokenExpiredError` propagates through each tool's existing generic `except Exception` handler as a `ToolError` with an actionable message — no per-tool changes needed. **Credentials never pass through the LLM:** there is deliberately no tool that accepts a token, password or other credential, and none must be added. Tokens are supplied and rotated only through harness configuration (environment or headers); see INSTALLATION.md "Using CML API Tokens (JWT)".
- **No blocking I/O on the event loop** — `CMLClient.vclient` (the synchronous `virl2_client` object) is built on first access and makes network calls, so only touch it from a worker thread (`asyncio.to_thread`, as `tools/cli.py` does). Never create it at import or in `CMLClient.__init__`: that stalls every HTTP user and stops a stdio server from starting while CML is down.

## Environment Variables

| Variable | Required | Description |
|---|---|---|
| `CML_URL` | Yes | CML server URL |
| `CML_USERNAME` | stdio: yes, unless `CML_JWT` is set / HTTP: optional | CML login username. **stdio mode:** mutually exclusive with `CML_JWT`; must be set together with `CML_PASSWORD`. **HTTP mode:** ignored unless `CML_MCP_ALLOW_UNAUTHENTICATED=true` is also set, in which case requests with no `X-Authorization` header that target the default `CML_URL` fall back to these credentials (requests supplying their own `X-CML-Server-URL` never do). Leave unset unless you specifically want a default identity. |
| `CML_PASSWORD` | stdio: yes, unless `CML_JWT` is set / HTTP: optional | CML login password. Same HTTP-mode caveat as `CML_USERNAME`. |
| `CML_JWT` | stdio: yes, unless `CML_USERNAME`/`CML_PASSWORD` are set / HTTP: optional | CML API token (JWT) used instead of username/password. **stdio mode:** mutually exclusive with `CML_USERNAME`/`CML_PASSWORD` — the server refuses to start if both, or neither, are set. **HTTP mode:** same fallback-identity caveat as `CML_USERNAME`/`CML_PASSWORD`; per-request token auth normally goes through `X-Authorization: Bearer <token>` instead. Set it in the MCP client config; rotating it means updating the config and restarting. |
| `CML_VERIFY_SSL` | No | TLS certificate verification. **Defaults to `true`.** CML ships with a self-signed certificate, so most users must set `false`. **HTTP mode:** authoritative for requests that use the default `CML_URL`; the `X-CML-Verify-SSL` header can only adjust verification for requests that supply their own `X-CML-Server-URL`. |
| `CML_MCP_TRANSPORT` | No | `http` for HTTP mode (default: `stdio`) |
| `CML_MCP_ALLOW_UNAUTHENTICATED` | No | HTTP mode only. When `true`, requests without an `X-Authorization` header fall back to `CML_USERNAME`/`CML_PASSWORD` or `CML_JWT`. Default `false` (such requests are rejected). The fallback applies **only** to the statically configured `CML_URL` — requests that supply their own `X-CML-Server-URL` never receive these credentials, preventing exfiltration of the configured identity to a client-chosen server. Lets any client reaching the port act as the configured identity — opt in only for trusted single-tenant deployments. Server logs a warning at startup when active. |
| `CML_MCP_BIND` | No | HTTP mode only. Bind address (default `127.0.0.1`; the Docker entrypoint uses `0.0.0.0`). |
| `CML_MCP_ALLOWED_ORIGINS` | No | HTTP mode only. Comma-separated browser origins to accept; any other `Origin` header gets a 403 (`OriginValidationMiddleware`). Loopback origins and requests without `Origin` are always accepted. |
| `CML_MCP_ACL_FILE` | No | HTTP mode only. Path to the ACL YAML file (see `acl.yaml.example`). A missing or invalid file denies all tools. |
| `CML_PCAP_MAX_SIZE_BYTES` | No | Upper limit for the `max_bytes` parameter of `get_packet_capture_data` (default: `67108864`; the parameter itself defaults to 1 MiB) |
| `CML_SESSION_TTL` | No | Idle TTL in seconds for cached HTTP sessions (default: `3600`) |
| `PYATS_USERNAME` | No | Device login username |
| `PYATS_PASSWORD` | No | Device login password |
| `PYATS_AUTH_PASS` | No | Device enable password |
| `ENABLE_OTEL` | No | Set to `true` to configure an OpenTelemetry OTLP/gRPC trace exporter before `FastMCP` is imported (requires `cml-mcp[opentelemetry]`) |
| `OTEL_EXPORTER_OTLP_ENDPOINT` | No | OTLP/gRPC collector endpoint (e.g. `http://localhost:4317`); required alongside `ENABLE_OTEL=true` for tracing to activate |

## Transport Modes

- **stdio** (default) — run via `uvx cml-mcp` or `uvx cml-mcp[pyats]`
- **HTTP** — set `CML_MCP_TRANSPORT=http` and run `cml-mcp`; optionally enable ACL via `CML_MCP_ACL_FILE=/path/to/acl.yaml`

## Observability

FastMCP ships native OpenTelemetry instrumentation (spans for `tools/call`, `resources/read`, `prompts/get`, etc. — see the [FastMCP telemetry docs](https://gofastmcp.com/v3/servers/telemetry)) that is a zero-overhead no-op until an SDK/exporter is configured. `server.py` optionally wires up minimal OTLP/gRPC exporters itself (traces, plus metrics and the `cml-mcp.audit` logger as OTel logs), gated on both `ENABLE_OTEL=true` and `OTEL_EXPORTER_OTLP_ENDPOINT` being set:

- The OTel SDK **must** be configured before `from fastmcp import FastMCP` runs, so this block sits above the `FastMCP` import in `server.py` (with `# noqa: E402` on the deferred import) instead of at the top of the file with the other imports.
- The `opentelemetry.*` imports are wrapped in `try/except ImportError: pass` so the server still runs normally when the optional `cml-mcp[opentelemetry]` extra isn't installed; any other exception during setup is logged (`logger.exception(...)`) but does not prevent startup.
- Besides traces, the block exports the `cml_mcp.tool_calls{tool,outcome}` counter and attaches an OTel `LoggingHandler` to the `cml-mcp.audit` logger only (audit lines become OTel log records carrying the trace id). Each signal is set up in its own `try` so a failure in one does not disable the others. Never use the user hash or resource id as metric labels. The handler comes from `opentelemetry-instrumentation-logging` with opentelemetry-sdk 1.46+ (older SDKs ship it themselves).
- This wiring only covers the common OTLP/gRPC case. For other exporters (console, OTLP/HTTP, vendor SDKs) or `opentelemetry-instrument`-based auto-instrumentation, follow FastMCP's [Programmatic Configuration](https://gofastmcp.com/servers/telemetry#programmatic-configuration) guide rather than extending the block in `server.py`.
- Don't add custom spans inside tool modules unless a specific tool has a genuinely expensive or hard-to-debug sub-step worth isolating — FastMCP's built-in per-tool spans are usually sufficient.

### ACL File (HTTP mode only)

`acl.yaml` lists users with optional `enabled_tools` or `disabled_tools` lists. Users not listed are denied by default when `default_enabled: false`. ACLs must always fail closed: a missing or invalid file, a malformed user entry, or an unknown username (when per-user rules exist) denies access.

## Development Workflow

This project uses [`just`](https://github.com/casey/just) as its task runner. **Always prefer `just` recipes over invoking `uv`, `pytest`, `black`, etc. directly** — recipes wrap commands in `uv run` and apply project-standard arguments. List recipes with `just` (no args) or `just --list`.

| Recipe | Purpose |
|---|---|
| `just dev-install` | Sync the venv with all extras + dev deps (`uv sync --all-extras`) |
| `just install` | Sync prod-only deps (`uv sync --all-extras --no-dev`) |
| `just update` | Upgrade all dependencies |
| `just test [args]` | Run offline test suite with mocks (default `USE_MOCKS=true`). Pass pytest args, e.g. `just test "-x -k packet"` |
| `just test-live [args]` | Run tests against a real CML server (`USE_MOCKS=false`) |
| `just check` | Run all lint/style checks: `black --check`, `isort --check-only`, `flake8`, `pyright` over `src/` + `tests/` |
| `just format` | Auto-fix formatting drift (`black`, `isort`) |
| `just build` | Build wheel + multi-arch Docker image |
| `just publish` | Publish to PyPI, MCP registry, and Docker Hub |
| `just clean` / `just fresh` | Remove caches/venv (prompts for confirmation) |

**Before finishing any code change, run `just check` and `just test`.** Both must be green.

If `just check` reports formatting drift, fix it with `just format`.

Pyright must report zero errors. Prefer fixing the type over adding an ignore. Where an ignore is needed (e.g. the generated CML type aliases, or a `model_dump()` dict returned from a model-typed tool), name the rule, and put the comment on the exact line of the expression so `black` cannot move it: put each `Annotated[...]` argument on its own line.

Line length is 140. Auto-generated schemas under `src/cml_mcp/cml/` are excluded from formatting and lint.

## Testing

Tests live in `tests/test_cml_mcp.py`; mock JSON fixtures are in `tests/mocks/`. The `USE_MOCKS` env var (default `true`) toggles between mock and live mode — `live_only` / `mock_only` markers in `conftest.py` skip tests that don't apply to the current mode. Live mode requires CML 2.9+ and creates/deletes real resources.

When adding a new tool that calls a new CML REST endpoint, capture a sample JSON response into `tests/mocks/<tool_name>.json` so the offline suite can exercise it. See [tests/MOCK_FRAMEWORK.md](tests/MOCK_FRAMEWORK.md) for the mocking pattern.

## Tool Authoring Conventions

When adding a new `@mcp.tool` to a module under `src/cml_mcp/tools/`:

1. **Get the client via the dependency helper:** `client = get_cml_client_dep()` (do not import settings or instantiate `CMLClient` directly inside a tool).
2. **Annotate destructive/read-only behavior** in the `annotations={...}` dict on `@mcp.tool` (`readOnlyHint`, `destructiveHint`, `idempotentHint`, `title`).
3. **Prefer flat primitive parameters** — see [Flat primitive arguments](#flat-primitive-arguments) below. Reserve `Model | dict | str` parameter unions for genuinely deep recursive structures (currently only `create_full_lab_topology`'s `topology`); for those, convert with `lenient_construct(Model, value)` from `tools/model_helpers.py`.
4. **Wrap the body in `try/except`** — catch `httpx2.HTTPStatusError` first and `raise sanitize_http_error(e) from e`, then a generic `Exception` handler that logs with `logger.exception(...)` and does `raise to_tool_error(e) from e` (both from `tools/errors.py`). Never use `ToolError(e)` or put `e.response.text` in a message: the helpers pass on what the caller can act on (CML's `description` for 400/403/404/409/422, our own `ValueError` messages, connection problems) and keep the rest in the server log. Always chain with `from e` when re-raising inside an `except ... as e:` block so the original traceback is preserved; omit `from e` only for a `ToolError` raised directly from validation logic with no originating exception in scope.
5. **For destructive tools**, add `confirm: Confirm = False` (from `tools/params.py`), raise a `ToolError` describing the effect when it is false, and put a `CRITICAL:` line in the docstring.
6. **For admin-only tools**, gate with `if not await client.is_admin(): raise ValueError(...)` inside the `try` block from convention 4 — the generic `except Exception` handler there catches it and re-raises it as `ToolError`, so callers always see a `ToolError`, never a raw `ValueError`.
7. **Docstring format** — docstrings are written **exclusively for LLMs**, never humans. Do NOT reference internal repo paths (e.g. `tests/input_data/...`), contributor workflows, or other developer-only context inside a tool docstring; that material belongs in `AGENTS.md` or `DEVELOPMENT.md`. Use a one-line action summary, a few terse fact lines (required/optional fields, return shape, constraints), and an `Examples:` block with 2–3 sample user prompts to aid LLM tool selection on smaller models.
8. **Object return types use `model_dump`** — any tool whose return type is a Pydantic response model (or `list[...]` thereof) MUST construct the model from the raw CML response, then:
   - (a) Always call `.model_dump(exclude_unset=True)` and return the resulting plain dict. Annotate the tool return with `SerializeAsAny[Model]` or `SerializeAsAny[list[Model]]` so FastMCP serializes the dicts while MCP clients still see the typed schema.
   - (b) Add `exclude_none=True` only when the model has many `Optional` fields whose `None` carries no signal; reserve `exclude_defaults=True` for cases where defaults are clearly noise.
   - (c) Add a one-line comment at each return site pointing at the **"Object-typed return values"** section of [DEVELOPMENT.md](DEVELOPMENT.md).
   - (d) See that DEVELOPMENT.md section for why returning a raw model instance can fail MCP output validation.
   - (e) Catch upstream response `ValidationError` before the generic handler and raise `sanitize_response_validation_error(e, "tool_name") from e` so rejected fields and values are not exposed to the client. The server log names the failing fields, never their values.
9. **Update markdown docs in the same change whenever the change alters tool count, tool names, conventions, environment variables, transport modes, or the development workflow.** Update both:
   - **Repo-root docs**: `README.md`, `INSTALLATION.md`, `DEVELOPMENT.md`, `AGENTS.md`, `server.json` (as appropriate).
   - **Tests docs**: `tests/README.md`, `tests/QUICK_START.md`, `tests/MOCK_FRAMEWORK.md` (as appropriate).
   Treat docs updates as part of the change, not a follow-up. `just check` does not catch stale docs — review them yourself before committing.

### Flat primitive arguments

Tools that wrap a CML schema model (e.g. `LabRequest`, `NodeCreate`, `UserCreate`, `LinkCreate`) MUST expose every user-meaningful, non-server-managed field of that model as a top-level **primitive** parameter (str, int, float, bool, `list[str]`, `list[dict]` for genuinely-nested small lists). Required schema fields → required tool params; optional → keyword params with `None` defaults.

**Rules:**

- Every parameter needs a description at the top level of its schema (`tests/test_server_metadata.py` checks this). An alias such as `LabTitle | None` only carries one inside `anyOf`, so wrap it: `Annotated[LabTitle | None, Field(description="...")]`.
- Do NOT use `Model | dict | str` parameter unions for flattened tools. Reserve object-typed parameters only for genuinely deep recursive structures (currently only `create_full_lab_topology`'s `topology`).
- **Carry per-parameter constraints from the source schema into the tool signature** via `Annotated[T, field_from(SourceModel, "field_name")]` (`field_from` lives in `tools/model_helpers.py`). This propagates the source model's `description`, numeric bounds (`ge` / `le`), string constraints (`min_length` / `max_length` / `pattern`), and `examples` into the JSON Schema FastMCP exposes to MCP clients. Tool-calling LLMs — especially small / open-weight models — rely on the per-parameter `inputSchema`, not just the docstring; a bare `int | None` tells them nothing. Where the source schema already defines a reusable type alias (e.g. `NodeLabel`, `Coordinate`, `Ram`, `LabTitle`, `UUID4Type`), prefer importing and using the alias directly — same effect with less boilerplate. For enumerable string fields, prefer `Literal[...]` over a free `str` even if the source schema uses a free string.
- Build the request payload as a plain `dict` inside the tool body, omitting keys whose value is `None`, then `await client.post(..., data=payload)`. Avoid constructing the source Pydantic model when many of its fields default to `None` — strict typing in the auto-generated CML schemas often rejects `None` even when the field has `default=None`. The CML server validates the payload.
- Above each flattened tool, include a comment block listing field coverage, e.g.:
  ```python
  # Source schema: LabRequest (cml/simple_webserver/schemas/labs.py)
  # Exposed: title, description, notes, owner
  # Omitted: associations (use set_cml_lab_permissions instead)
  ```
- For PATCH operations (`modify_*` tools), only include kwargs that are not `None` in the payload to avoid overwriting server-managed fields.

**Example** (note the `Annotated[..., field_from(...)]` reuse):

```python
from typing import Annotated
from cml_mcp.cml.simple_webserver.schemas.pcap import PCAPStart
from cml_mcp.tools.model_helpers import build_payload, field_from

async def start_packet_capture(
    lid: UUID4Type,
    link_id: UUID4Type,
    maxpackets: Annotated[int | None, field_from(PCAPStart, "maxpackets")] = None,
    maxtime:    Annotated[int | None, field_from(PCAPStart, "maxtime")]    = None,
    bpfilter:   Annotated[str | None, field_from(PCAPStart, "bpfilter")]   = None,
    encap:      Annotated[str | None, field_from(PCAPStart, "encap")]      = None,
) -> bool:
    ...
```

**Schema-drift audit checklist** — run when `virl2_client` / regenerated CML schemas change:

- `git diff src/cml_mcp/cml/` — for each changed `*Request` / `*Create` model, find the wrapping tool(s).
- Add new fields as new primitive kwargs (default `None`); deprecate removed fields for one release before removal.
- Update the field-coverage comment.
- Run `just check && just test`.
- `tests/test_schema_drift.py` programmatically checks that each flattened tool's input schema (a) covers the source model's required fields and (b) carries the source field's `description` and numeric/string constraints. Drift in either trips the test.

> **Pydantic upgrade caveat:** `field_from()` in `src/cml_mcp/tools/model_helpers.py` reads the **private** `FieldInfo._attributes_set` attribute. This is the cleanest available API in Pydantic v2.x for the "explicitly-set kwargs only" use case, but a Pydantic minor-version bump may rename or remove it. When bumping `pydantic`, re-read `field_from()` and confirm `tests/test_schema_drift.py::test_constraint_coverage` still passes; if it fails, the constraints have stopped propagating and the helper needs updating.

#### Sample prompt for agents auditing a schema bump

When `virl2_client` is upgraded (or `src/cml_mcp/cml/` is regenerated), run a fresh agent with the following prompt — it forces a complete diff/update cycle and leaves no flattened tool stale:

> Audit this repo for CML schema drift after a `virl2_client` / `src/cml_mcp/cml/` update.
>
> 1. Run `git diff <previous-tag>..HEAD -- src/cml_mcp/cml/` and list every changed Pydantic model (focus on `*Request`, `*Create`, `*Update`, and any model referenced by a flattened tool — see `FLAT_TOOL_SCHEMAS` in `tests/test_schema_drift.py`).
> 2. For each changed model, find the wrapping tool(s) under `src/cml_mcp/tools/` (grep for the model name and the `# Source schema:` comment).
> 3. For each tool:
>    - Compare the model's current fields to the tool's parameter list and the `# Exposed:` / `# Omitted:` comment block.
>    - **Added field** → add a primitive kwarg (default `None` if optional, required otherwise), append it to the dict-payload builder, and update the `# Exposed:` line.
>    - **Removed field** → mark the kwarg deprecated with a `DeprecationWarning` for one release before deletion; remove from the comment block.
>    - **Type or constraint change** (e.g. min/max, enum values) → update the docstring's "Required/Optional" lines and re-run `just test` -- `tests/test_schema_drift.py::test_constraint_coverage` will fail loudly if the propagated `Annotated[..., field_from(...)]` constraints no longer match the source.
> 4. Run `just check && just test`. Both must pass; `tests/test_schema_drift.py` (both `test_schema_coverage` and `test_constraint_coverage`) must remain green.
> 5. Update the tool count in `tests/test_cml_mcp.py::test_list_tools`, `README.md` ("provides N MCP tools"), and the `AGENTS.md` tool table if any tool was added or removed.
> 6. Summarize: list each affected tool, the fields added/removed/changed, and any docstring updates.

Register the tool by adding (or relying on) the module's `register_tools(mcp)` call in `src/cml_mcp/server.py`.

## Dependencies

Core: `httpx2`, `fastmcp>=4,<5`, `fastapi`, `pydantic_strict_partial`, `typer`, `virl2_client`  
Optional: `pyats`, `genie` (install as `cml-mcp[pyats]`); `opentelemetry-distro`, `opentelemetry-exporter-otlp`, `opentelemetry-instrumentation-logging` (install as `cml-mcp[opentelemetry]`)
