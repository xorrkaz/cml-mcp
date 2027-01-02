---
name: cml
description: Build, edit, and operate Cisco Modeling Labs (CML) virtual network topologies through the CML MCP server. Use whenever the user wants to create or modify a CML lab, add or connect network devices (routers, switches, firewalls, hosts), apply device configurations, start or stop nodes, run CLI commands against simulated devices, capture packets, back up or clone a lab, manage node and image definitions, or arrange a topology on the canvas — even when phrased loosely as "build me a lab," "spin up a network," "set up an OSPF practice topology," or referencing an existing CML/VIRL lab. Prefer this skill over recalling CML API models from memory; the tool argument conventions are easy to get wrong.
---

# CML

Build and operate CML labs through the CML MCP tools. The guidance below covers the conventions and pitfalls an agent will not infer correctly on its own. General networking knowledge (e.g., what OSPF is, how a switch works) is assumed and not repeated here.

**IDs are opaque — copy them, never reconstruct them.** When a tool returns an identifier (lab, node, interface, or link UUID), pass that exact value to later calls. Never retype an ID from memory or rebuild one from context; a single altered character makes the call fail, and the corrupted value can still look well-formed, so you cannot catch the error by inspecting it. If you are not certain you have the exact value, re-fetch it with the relevant listing tool (`get_nodes_for_cml_lab`, `get_interfaces_for_node`, `get_all_links_for_lab`) rather than guessing. For labs, use `get_cml_labs` or `get_cml_lab_by_title`. **One exception:** `send_cli_command`/`send_cli_config_command` identify their node by `label`, not UUID — see Configuration.

**Credentials never go through the conversation.** Never ask the user for a CML password or API token, and never put one in a tool call to log in. If a tool reports that authentication failed or a token expired, tell the user to update their MCP client configuration (environment variables or headers) and reconnect.

## Default approach: build incrementally, not in one shot

Build a lab by composing small, verifiable steps. **Do not** try to hand-assemble a complete topology object and import it in one call unless the user has explicitly provided a finished model.

Default sequence:

1. `create_empty_lab` (title, optional description/notes) → capture the returned `lab_id`. Lab notes are rendered as Markdown in the CML UI, so record the topology's purpose / high-level description there — it's what a human sees when they open the lab.
2. `get_cml_node_definitions` once, to learn valid `node_definition` values for this server. Do not guess names like `csr1000v`/`iosv` — servers differ in what's installed.
   1. Call the tool and check the result. If it returns an error or an empty list, stop immediately and tell the user: the server returned no node definitions and you cannot proceed without them. Do not guess any `node_definition` value.
   2. **If the device type the user asked for isn't in the returned list, stop and tell them** — name the closest available definitions and let them choose. Never silently substitute a different device type.
   3. **Only choose definitions that have an image installed.** Nodes could be listed with an empty `image_definitions` list: such a node can be added but not started. `external_connector` and `unmanaged_switch` are the exceptions; they need no image. If the requested device type has no image, treat it like a missing one: tell the user and name the closest definitions that do.
   4. **If two or more definitions with images share the same vendor and device family as the requested device** (matching the family name in the definition name or the description's product line — e.g. "a Cisco router" matching `iol-xe`, `iosv`, `csr1000v`, `cat8000v`), list each one by its exact name and ask the user to choose before proceeding. Do not silently choose the first match.
   5. Otherwise, use the single matching definition.
   6. For which definition to recommend as the default among installed options (e.g. `iol-xe` for routers, `ioll2-xe` for switches), see `references/node_selection_guidance.md`.
3. `add_node_to_cml_lab` per device. Set `label`, `node_definition`, and `x`/`y` (see Layout). If you already know the day0 (initial boot) config, you can pass it here as `configuration` instead of calling `configure_cml_node` later. Each add auto-creates that definition's default interfaces.
4. Connect nodes (see Connecting nodes — this is the step most often done wrong).
5. Apply configuration (see Configuration).
6. Start nodes when the user wants the lab running. Before starting a node, read its current state with `get_nodes_for_cml_lab`. If it is already BOOTED, skip the start call and report that. If the state cannot be read, report that and do not start it. To start an entire lab, use `start_cml_lab(lab_id)`. To start nodes in a specific order (e.g., core infrastructure before edge devices), call `start_cml_node(lab_id, node_id)` sequentially, using `wait_for_convergence=true` on each node before starting the next when a later node depends on an earlier one being reachable. If the wait times out, the node is still booting: check on it, do not start it again. See `references/operations.md` for full lifecycle details.

If `add_node_to_cml_lab`, `configure_cml_node`, or `start_cml_node` returns an error, do not continue to the next step. Report the tool name, the arguments used, and the exact error to the user, then wait for instructions. Retry only if the error indicates a transient fault. Errors that include "CML says: ..." carry the server's own reason; read it before deciding what is wrong. If the error says CML did not answer in time, the request may still have taken effect, so check the current state before repeating it.

**Why incremental beats `create_full_lab_topology`:** the full-import tool requires a complete, schema-valid Topology object — exact `version`, every node `id`, every interface `id`, and links referencing those interface IDs by hand. A single mismatch fails the whole import with little to localize the error. The incremental tools validate and return real UUIDs at each step, so failures are isolated and self-correcting.

**Escape hatch:** use `create_full_lab_topology` only when (a) the user provides a complete, schema-valid topology object (e.g. an exported/serialized model, or the equivalent complete `lab`/`nodes`/`links` object) **or** (b) the user explicitly demands a single atomic import. In both cases, load `references/topology-schema.md` before constructing or validating the topology object. A detailed request _described in prose_ ("three routers in a triangle, each running OSPF") is **not** a reason to one-shot it; build those incrementally too.

## Working with existing labs

If the user references an existing lab by name or description, call `get_cml_labs` (or `get_cml_lab_by_title`) to retrieve its `lab_id` before any modification. `get_cml_lab_by_title` needs the exact, case-sensitive title. `get_cml_labs` returns 100 labs at a time and says when there are more; page with `offset` before concluding that a lab doesn't exist. Never create a new lab when the user intends to extend an existing one. Once you have the `lab_id`, resume at whatever step of the default sequence is appropriate (e.g., step 3 to add nodes, step 4 to connect them).

To change what is already there, use `modify_cml_lab` (title, description, notes, owner) and `modify_cml_node` (label, position, resources, tags, image, ...). Only the fields you pass are changed. Don't delete and recreate a node just to rename, move, or resize it.

To copy a lab, use `clone_cml_lab`. To back one up, use `download_lab_topology`, which returns YAML to save as a file. Both use the configurations CML has stored, not unsaved changes on running devices; see "Keeping live changes" under Configuration.

## Connecting nodes (prescriptive — follow exactly)

`connect_two_nodes` takes **interface UUIDs**, not node UUIDs. You cannot connect two nodes from their node IDs alone.

For each link:

1. `get_interfaces_for_node(lab_id, node_id)` for both endpoints.
2. Pick a free interface on each. **Free means `is_connected == false` on the interface object returned by `get_interfaces_for_node`** — never just take the first interface in the list. Also skip loopback interfaces (names beginning with `Loopback`) and any interface whose name starts with `Management` or `GigabitEthernet0/0` on IOS nodes; pick a physical data interface (e.g. `Ethernet0/0`, `GigabitEthernet0/1`).
3. `connect_two_nodes(lab_id, src_int=<iface UUID>, dst_int=<iface UUID>)`.
4. If every physical interface on a node is already connected, `add_interface_to_node` first, then re-fetch.

If `connect_two_nodes` fails, re-fetch interfaces on both nodes (the one you picked may have just been linked), choose genuinely free ones, and retry once. If it fails again, stop and report to the user: state which two nodes you were trying to connect, the interface UUIDs you selected, the exact error returned by the tool, and the current interface availability on both nodes (from the re-fetched list). Do not attempt further retries.

After connecting, optionally `get_all_links_for_lab` to confirm the topology matches intent before configuring or starting.

**Linking to an already-running node:** when either endpoint node was already BOOTED/STARTED at the time `connect_two_nodes` ran, that node's endpoint interface can stay down even though the link reports STARTED. A node only brings up its connected interfaces when it starts, so the running node's new interface is never started. After cabling to a running node (and after the other node finishes booting), call `connect_cml_link(lab_id, link_id)` to bring up both endpoint interfaces. Do **not** cycle `stop_cml_link`/`start_cml_link` for this; those act on the link, not on the endpoint interfaces, and will not fix it.

## Layout: arrange for a human who will open the canvas

Unless the user specifies coordinates, place nodes so a person opening the lab in the CML UI sees a readable diagram they can manipulate — not an overlapping pile. Set `x`/`y` on every node at creation time (range −15000..15000; keeping things near the origin is fine).

The goal, not rigid rules: legible, conventional, minimal crossings. In practice that means:

- Reflect network hierarchy spatially: core/spine devices toward the top or center, distribution in the middle, access/edge and end hosts toward the periphery.
- Give nodes real breathing room — keep at least 200 units between any two nodes, whether or not they are linked, so icons and labels never overlap. For nodes on the same row or column, use at least 200 units of separation.
- Align peers on a shared row/column (e.g. two core routers at the same `y`) and keep the layout roughly symmetric.
- Route to minimize link crossings; if two valid placements exist, prefer the one with fewer crossings.

For labs with distinct functional zones (Core, DMZ, Branch, etc.), group them visually with annotations so the human can read structure at a glance. Draw a `rectangle` behind the group and add a `text` annotation as its title. For a quick version, give the nodes of a zone the same tag: CML then draws a box (a smart annotation) around them automatically. Use one or the other for a zone, not both. See `references/annotations-and-layout.md` for coordinate recipes and annotation arguments.

## Configuration: match the method to node state

Pick the tool by scenario; each row is independent:

| Scenario | Tool | Node state required | Node identity arg |
|---|---|---|---|
| Day0 (initial boot) config | `configure_cml_node` | DEFINED_ON_CORE | UUID (`node_id`) |
| Live incremental config | `send_cli_config_command` | BOOTED | `label` |
| Live exec/show commands | `send_cli_command` | BOOTED | `label` |
| Copy running config into the day0 config | `extract_cml_node_configuration` | BOOTED | UUID (`node_id`) |

Notes: `configure_cml_node`'s `config` arg is a plain string of CLI lines. With `send_cli_config_command`, send config lines _without_ `configure terminal`/`end` — the tool handles mode entry. Both CLI tools take several commands in one call, one per line. Their output is not shortened, so prefer targeted commands (`show ip route ospf`) over huge ones (`show tech-support`). Confirm with the user before changing a running device's configuration, or running an exec command that disrupts it (`reload`, `clear ...`, `debug ...`).

Limits of both CLI tools:

- **Commands that ask for input can't be answered and will hang**, in exec mode (e.g. `clear ip ospf process`, `reload`) and in config mode (e.g. `crypto key generate rsa`). Use a form that doesn't prompt if there is one (e.g. `crypto key generate rsa modulus 2048`); otherwise, ask the user to run the command in the CML console.
- **If a CLI call times out (HTTP 504), don't retry it.** The command may still be running or waiting at a prompt, and it can keep the console locked for about 5 minutes ("Console operation already in progress"). `get_console_log` still works during that time and shows what the node is waiting for. If it is a prompt, tell the user what it asks and what answering will do, and have them answer it in the CML console. That frees the console early; once `get_console_log` shows the device prompt again, CLI calls and `extract_cml_node_configuration` work.
- **Rejected configuration lines may not raise an error.** Read the output of `send_cli_config_command` for messages such as `% Invalid input`. Later lines may still have been applied, so check the result before sending anything again.

When the user just wants a working baseline, prefer seeding day0 configs on DEFINED_ON_CORE nodes (newly added or wiped), then start the lab — rather than booting everything and configuring live.

**Generating the baseline:** `scripts/base_config.py` emits a minimal, valid day0 config for common node types (`iol-xe`, `ioll2-xe`, and the Alpine-based `alpine`/`server`/`desktop`) — setting the hostname, a `cisco`/`cisco` admin user, and `example.com` domain. Run `uv run scripts/base_config.py --node-type <type> --hostname <name> --interface-count <n>` and feed the output to `configure_cml_node`, then layer task-specific config on top. It matters most for `iol-xe`: IOS XE drops into the interactive initial-configuration dialog on first boot unless every ethernet interface already has some config present, and the script pre-seeds those interface stanzas (grouped in modules of 4) to prevent it. Alpine-based nodes get a shell script sourced at boot, not IOS CLI — configure their IP addresses with the Linux `ip` command.

**Keeping live changes:** changes made with `send_cli_config_command` exist only on the running node. There are two separate places to keep them:

- **On the device:** `write memory` (or the platform's equivalent) through `send_cli_command` saves them to the device's own startup config. They survive a reload or a stop and start, but not a wipe, and are not exported.
- **On the CML controller:** the day0 config, described next. `extract_cml_node_configuration` updates only this one; it does not save anything on the device.

The day0 config — which `download_lab_topology` exports and a wiped node boots from — still holds the old version. Call `extract_cml_node_configuration` to copy the running config into it. Do it when the user wants the changes kept after a wipe or included in an export or clone, not automatically. Not all node types support it; if it returns an error, report it. Before extracting, know that:

- It **replaces** the stored config with the full running config and keeps no copy. If the stored one was written by hand or has comments, save it with `download_lab_topology` first.
- **VLAN definitions can be lost.** An IOS switch in VTP server mode (the usual default) keeps VLANs outside its running config. Access-port settings are saved, but VLAN names are not, and a VLAN with no access port may disappear entirely. Check with `show vtp status` and `show vlan brief`, and tell the user which VLANs are affected. With their agreement, `vtp mode transparent` puts the definitions into the running config so that they are extracted too. Otherwise, recreate the VLANs after the wipe or in the clone.
- It also saves the console settings the CLI tools apply when they connect, such as `no logging console` and `exec-timeout 0 0`. If the user wants log messages on the console in later boots, `logging console` has to go back into the stored config. CML only allows that edit in DEFINED_ON_CORE, so make it in a clone before starting it, or after a wipe. Setting it through the CLI tools doesn't last, because each connection turns it off again.

**Changing config after a node has booted:** `configure_cml_node` won't work on a running node — it needs DEFINED_ON_CORE state. Two options: for incremental changes to a live device, use `send_cli_config_command` (this is the usual path — don't wipe just to tweak config). To replace the _day0_ config wholesale, the node must return to DEFINED_ON_CORE, which means wiping it — a destructive step: confirm with the user, then `stop_cml_node` → `wipe_cml_node` (with `confirm=true`) → `configure_cml_node` → `start_cml_node`.

## Verifying and troubleshooting

- `get_nodes_for_cml_lab` / `get_all_links_for_lab` to confirm structure and read node state.
- After starting a node, `get_console_log(lab_id, node_id)` to watch boot progress. It returns the latest 200 entries; raise `max_entries` to see earlier ones. Pass `console=1` for the second serial port on multi-console nodes (some container nodes).
- `start_cml_node(..., wait_for_convergence=true)` when a later step depends on the node being stable. It waits up to `wait_timeout` seconds (default 600, maximum 3600); raise it for slow-booting images.
- When a result includes a note such as "Showing packets 1-200 of 950", it is incomplete. Fetch the rest, or say that you only looked at part of it.
- A link that shows STARTED but has one side down/down (no ARP, interface admin-up) usually means that endpoint's interface was never started — typically because its node was already running when the link was added. Call `connect_cml_link` before troubleshooting routing or device config. If that does not fix it, stop and tell the user plainly which node and interface is dark, and that toggling that interface's "Running" switch in the CML UI's Link Statistics pane should restore it. Do not keep chasing routing or carrier theories.

## Destructive operations — confirm first

Every `wipe_*` and `delete_*` tool is irreversible and takes a `confirm` argument:

1. Call the tool without `confirm`. Nothing is destroyed; the tool returns an **error** describing what would happen. This is the expected preview, not a failure.
2. Tell the user exactly what will be destroyed and get an explicit "yes".
3. Call it again with `confirm=true`.

Never pass `confirm=true` on the first call unless the user has already approved that exact action, and never wipe/delete as an implicit cleanup step. Before destroying a lab the user may want back, offer `download_lab_topology` as a backup. It contains the stored day0 configs, so to include live changes, run `extract_cml_node_configuration` on the running nodes first.

Wiping needs the lab or node to be stopped first. `delete_cml_lab` and `delete_cml_node` stop and wipe it themselves.

## Gotchas

- `connect_two_nodes` wants **interface UUIDs**, not node UUIDs. Always `get_interfaces_for_node` first.
- Cabling to a running node can leave that endpoint's interface down while the link reads STARTED. Fix with `connect_cml_link`, not by cycling the link.
- An error from a `wipe_*`/`delete_*` call without `confirm=true` is the preview step. See **Destructive operations**.
- Applying config has two traps that differ by tool — node **state** (`configure_cml_node` needs DEFINED_ON_CORE, `send_cli_command`/`send_cli_config_command` need BOOTED) and node **identity** (`send_cli_command`/`send_cli_config_command` take the `label`; nearly everything else takes the UUID). See **Configuration** for the full rules.
- Valid `node_definition` values are server-specific. Call `get_cml_node_definitions` (and `get_node_definition_detail` for interface counts/defaults) instead of assuming a device exists, and check that its `image_definitions` list isn't empty.
- `add_node_to_cml_lab` auto-creates default interfaces; only `add_interface_to_node` when you've exhausted them.
- Node coordinates and most resources are optional, but **set `x`/`y` anyway** — unplaced nodes stack at the origin and produce an unreadable canvas.

## Reference files (load on demand)

- `references/node_selection_guidance.md` — which `node_definition` to prefer for a given role (routers, switches, hosts, firewalls, special nodes) and how to map loose requests ("a Nexus switch") to installed definitions. Read when picking node types or when the user names a device family rather than an exact definition.
- `references/topology-schema.md` — the full `create_full_lab_topology` object shape. Read this only when calling `create_full_lab_topology` — either because the user supplied an already-structured topology object, or because the user explicitly demanded a single atomic import.
- `references/annotations-and-layout.md` — coordinate recipes for common layouts (hub-spoke, spine-leaf, linear) and the argument shapes for text, shape and smart annotations. Read when laying out a non-trivial topology or adding visual grouping.
- `references/operations.md` — lifecycle (start/stop lab, link and link-interface state), packet capture on links, link conditioning (latency/loss/jitter), user/group/permission admin, node and image definitions, and server health. Read when the task goes beyond building and configuring.

## Helper scripts

- `scripts/base_config.py` — generates a minimal, boot-safe day0 config for `iol-xe`, `ioll2-xe`, and Alpine-based (`alpine`/`server`/`desktop`) nodes. Run `uv run scripts/base_config.py --node-type <type> --hostname <name> --interface-count <n>` and pass the output to `configure_cml_node`. See **Configuration** for when to use it.
