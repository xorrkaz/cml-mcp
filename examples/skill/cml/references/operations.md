# Operations: lifecycle, capture, conditioning, admin, definitions

Read when the task goes beyond building and configuring a lab.

## Lifecycle

- `start_cml_lab(lab_id)` / `stop_cml_lab(lab_id)` — boot or power off every node in the lab. `start_cml_lab` takes the same wait arguments as `start_cml_node`.
- `start_cml_node` / `stop_cml_node` — single node. `start_cml_node(..., wait_for_convergence=true)` blocks until stable, or errors after `wait_timeout` seconds (default 600, maximum 3600) while booting continues. Use it when a following step (CLI, capture) needs the node ready. After a timeout, check `get_nodes_for_cml_lab` or `get_console_log` instead of starting it again.
- `start_cml_link` / `stop_cml_link` — enable/disable a single link. Stopping a link simulates a cable pull, useful for failover testing without deleting topology.
- `wipe_cml_lab` / `wipe_cml_node` — erase disks and return nodes to DEFINED_ON_CORE. Stop them first. Needs `confirm=true`; see "Destructive operations" in `SKILL.md`.
- `connect_cml_link` / `disconnect_cml_link` — bring both endpoint **interfaces** of a link up or down. This is a different level from the link state: a link can report STARTED while one endpoint interface is still down. `disconnect_cml_link` requires the link to be STARTED.
- Sequencing: seed startup configs on DEFINED_ON_CORE nodes (`configure_cml_node`) *before* starting, so devices come up configured. Only fall back to live `send_cli_config_command` (BOOTED state, node identified by label) for changes after boot, and use `extract_cml_node_configuration` if those changes should be kept in the startup config.

## Packet capture

Capture runs on a **link**, by lab + link UUID (get link UUIDs from `get_all_links_for_lab`).

1. `start_packet_capture(lab_id, link_id, ...)` — **`maxtime` (seconds) or `maxpackets` is required**; pass both to stop at whichever comes first. Optional: `bpfilter` (e.g. `icmp`, `tcp port 179`) and `encap`.
2. `check_packet_capture_status` — confirm it's active and see the packet count so far. Generate the traffic you want to see.
3. `stop_packet_capture(lab_id, link_id)` when you have enough, unless the limit already ended it.
4. `get_captured_packet_overview` — one-line-per-packet summary (timestamps, src/dst), 200 packets at a time; use `offset` for the next page. This is what you want for analysis.
5. `get_packet_capture_data` — the full PCAP as base64 text, for the user to decode and open in Wireshark. Use it only when they want the file: it fills your context quickly, and files over `max_bytes` (default 1 MiB) are refused.

The link should be up and traffic flowing, or the capture will be empty.

## Link conditioning (impairment)

`apply_link_conditioning(lab_id, link_id, ...)` injects realistic network impairment. Fields (all optional; omitted ones keep their current value):

- `bandwidth` (kbps), `latency` (ms), `jitter` (ms), `loss` (%), `corrupt_prob` (%), `duplicate` (%), `reorder_prob` (%), plus correlation companions (`delay_corr`, `loss_corr`, `duplicate_corr`, `reorder_corr`, `corrupt_corr`) and `gap`/`limit` (ms).
- `enabled` must be true for conditioning to take effect. Pass `enabled=false` to turn it off again.

Use to model WAN links, lossy wireless, or congestion.

## User / group / permission admin

Creating and deleting users and groups requires CML admin privileges. Look up UUIDs with `get_cml_users` and `get_cml_groups`.

- `create_cml_user(username, password, ...)` / `create_cml_group(name, ...)` — provision accounts and groups. Returns the new UUID. `password` here is the new account's initial password, chosen by the user; never supply or ask for the password of the account you are connected with.
- `set_cml_lab_permissions(lab_id, groups=[...], users=[...])` — grant access to a lab. Each entry is `{"id": "<uuid>", "permissions": ["LAB_VIEW", "LAB_EXEC"]}`. Permissions: `LAB_VIEW` (read), `LAB_EXEC` (start/stop), `LAB_EDIT` (change topology), `LAB_ADMIN` (full control).
- `delete_cml_user` / `delete_cml_group` — irreversible; need `confirm=true` after the user agrees.

Only reach for these when the user explicitly asks about multi-user access or provisioning — they're orthogonal to building topologies.

## Node and image definitions (requires admin privileges)

A node definition describes a device type; an image definition ties it to disk images. These affect every user of the server, so only change them when asked.

- To add a device type: `create_cml_node_definition(definition_yaml)`, then `create_cml_image_definition(image_id, node_definition_id, label, disk_image, ...)`. There is no upload tool. The user uploads disk images through the CML UI, then `list_cml_uploaded_image_files` shows the exact file names.
- Creating or modifying a node definition returns only its id. Call `get_node_definition_detail` to check what was stored.
- `modify_cml_node_definition` **replaces** the whole definition: anything missing from the YAML is lost. Start from `get_node_definition_detail`, change what is needed, and send everything back. The YAML must include the `inherited` section.
- `modify_cml_image_definition` changes only the fields you pass, with one exception: CML resets `configuration` on every change unless you supply it again. Disk images can't be changed; create a new image definition instead.
- `delete_cml_image_definition` / `delete_cml_node_definition` need `confirm=true`. Delete the image definitions that use a node definition first. Disk files are kept.

## Server health (read-only, safe)

`get_cml_information`, `get_cml_status`, `get_cml_statistics`, `get_cml_licensing_details` — version, health, resource usage, and node-count limits. Check `get_cml_statistics` before building a large lab to confirm the server has capacity.
