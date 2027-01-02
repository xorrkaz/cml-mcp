# Topology schema for `create_full_lab_topology`

Read this only when importing a complete, user-supplied topology in one call. For everything else, use the incremental workflow in `SKILL.md` — it is more forgiving.

`topology` must be a structured object (or JSON-encoded object string) with top-level keys `lab`, `nodes`, `links`, and optionally `annotations` / `smart_annotations`. A raw title string, a YAML blob, or a non-Topology JSON string will fail. `download_lab_topology` returns YAML, so convert it to an object before importing it; to copy a lab on the same server, just use `clone_cml_lab`.

## Minimal valid model

```json
{
  "lab":   { "title": "Triangle", "version": "0.3.0" },
  "nodes": [
    { "id": "n0", "label": "R1", "node_definition": "iol-xe", "x": 0,   "y": 0,
      "interfaces": [ { "id": "n0i0", "type": "physical", "slot": 0 } ] },
    { "id": "n1", "label": "R2", "node_definition": "iol-xe", "x": 200, "y": 0,
      "interfaces": [ { "id": "n1i0", "type": "physical", "slot": 0 } ] }
  ],
  "links": [
    { "id": "l0", "n1": "n0", "n2": "n1", "i1": "n0i0", "i2": "n1i0" }
  ]
}
```

## Field notes

- `lab.version` is **required** and must be a schema version the server supports: `0.3.0` for CML 2.8 and later, `0.3.1` for 2.10 and later, `0.3.2` for 2.11 and later. When unsure, use `0.3.0`, or check the CML version with `get_cml_information`. Keep the version of a topology that was exported from CML.
- Node `id` and interface `id` are *your* local identifiers, referenced by links. They are not the UUIDs CML returns; CML assigns real UUIDs on import.
- Each link's `n1`/`n2` are node ids and `i1`/`i2` are the interface ids on those nodes. The referenced interfaces must exist in the corresponding node's `interfaces` array.
- Interface `type` is `physical` or `loopback`. Physical interfaces consume slots; create enough for the links you define.
- Optional per-node: `ram` (MB), `cpus`, `cpu_limit` (20–100), `data_volume`/`boot_disk_size` (GB), `image_definition`, `tags`, `parameters`, `priority`, `configuration` (day0 config as a string, or `[{ "name": "Main", "content": "..." }]`). `Main` means the definition's main config file; otherwise use the exact file name from `get_node_definition_detail` (e.g. `ios_config.txt`). CML silently discards a file with any other name, and the node boots without its config.
- Optional per-link: `label`, and `conditioning` (see `operations.md` for the impairment fields).
- `annotations` and `smart_annotations` are lists; see `annotations-and-layout.md`. Each entry in `annotations` also needs a `type`: `text`, `rectangle`, `ellipse` or `line`.

## Validation discipline

Before importing, cross-check that every `i1`/`i2` in `links` appears as an interface `id` in the named node, and that every `n1`/`n2` matches a node `id`. A dangling reference fails the whole import. If an import fails, the error names the fields that are wrong; fix those once. If it still fails, fall back to the incremental path rather than blindly retrying the object.
