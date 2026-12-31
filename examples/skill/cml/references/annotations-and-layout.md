# Layout recipes and annotations

Read when laying out a non-trivial topology or adding visual grouping. Coordinates range −15000..15000; the recipes below keep at least a ~150–200 unit gap between any two nearby nodes on the canvas, which stops labels and links from overlapping in the CML UI.

## Coordinate recipes

These are starting grids, not laws — adjust to reduce link crossings.

**Linear / chain (R1—R2—R3—R4):** same `y`, step `x` by ~200.
`(0,0) (200,0) (400,0) (600,0)`

**Hub-and-spoke:** hub at center, spokes on a ring around it.
Hub `(0,0)`; spokes at `(0,-200) (200,0) (0,200) (-200,0)` and the diagonals for more.

**Spine-leaf:** spines on a top row, leaves on a lower row, offset so links fan out.
Spines `y=0` at `x = 100, 400`; leaves `y=250` at `x = 0, 200, 400, 600`.

**Three-tier (core/dist/access):** stack rows top→bottom by role.
Core `y=0`, distribution `y=250`, access `y=500`, end hosts `y=700`. Keep peers in a tier aligned on the same `y` and symmetric about `x=0`.

General rules: hierarchy flows top→bottom (or center→out for hub designs); align peers; prefer the placement with fewer crossing links; leave room for labels.

## Annotations

Annotations are visual only — they don't affect connectivity. Two ways to group/label:

**Smart annotations** auto-enclose all nodes sharing a `tag`. CML creates one automatically, with default styling, when a node gets a new tag, so set `tags` in `add_node_to_cml_lab` or `modify_cml_node`. This also means that tagging nodes for any other reason draws a box. `get_annotations_for_cml_lab` doesn't list smart annotations; they appear under `smart_annotations` in `download_lab_topology`. No tool changes the label, colors or padding on an existing lab: use manual annotations when those matter. In a `create_full_lab_topology` import you can set them, by tagging the nodes and then referencing that tag in the `smart_annotations` list:

```json
{ "tag": "core", "label": "Core", "fill_color": "rgba(0,120,255,0.08)",
  "border_color": "#0078FF", "padding": 35 }
```

**Manual annotations** (`add_text_annotation`, `add_rectangle_annotation`, `add_ellipse_annotation`, `add_line_annotation`) for everything else. **Every argument is required**, including `rotation`, `border_radius`, and the arrowheads; there are no defaults:

- All: `lab_id`, `x1`/`y1` anchor, `color` (fill), `border_color`, `border_style` (`solid`, `dotted`, `dashed`), `thickness` (1–32), `z_index`.
- Rectangle and ellipse: `x2`/`y2` are **width and height**, not a second corner; `rotation` (0–360, usually 0). Rectangle only: `border_radius` (0–128).
- Text: `rotation`, `text_content`, `text_size`, `text_font`, `text_bold`, `text_italic`, `text_unit` (`pt`/`px`/`em`).
- Lines: `x2`/`y2` are the absolute end point; `line_start`/`line_end` arrowheads (`arrow`/`square`/`circle`, or null for none).
- Colors accept `#RRGGBB`, `rgba(...)`, or CSS names. Use translucent fills (low rgba alpha) for zone boxes so device icons stay visible. Put boxes on a low/negative `z_index` so they sit behind nodes.

To label a functional zone: draw a translucent rectangle behind the group (low `z_index`), then a text annotation as its title near the top-left corner. For example, for nodes at `(0,0)` and `(200,0)`:

```json
{ "lab_id": "<lab UUID>", "x1": -100, "y1": -100, "x2": 400, "y2": 200,
  "color": "rgba(0,120,255,0.08)", "border_color": "#0078FF", "border_style": "solid",
  "thickness": 1, "z_index": -10, "rotation": 0, "border_radius": 8 }
```

`get_annotations_for_cml_lab` lists the existing manual annotations. There is no modify tool: to change one, add its replacement and remove the old one with `delete_annotation_from_lab`, which needs `confirm=true`.
