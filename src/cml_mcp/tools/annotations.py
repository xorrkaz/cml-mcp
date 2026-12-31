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
Annotation management tools for CML MCP server.
"""

import logging
from typing import Annotated, Literal

import httpx2
from fastmcp import FastMCP
from fastmcp.exceptions import ToolError
from pydantic import BaseModel, Field, SerializeAsAny, ValidationError

from cml_mcp.border_style import (
    BorderStyleLiteral,
    border_style_for_api,
    border_style_from_api,
    clear_empty_line_ends,
)
from cml_mcp.cml.simple_webserver.schemas.annotations import (
    CoordinateFloat,
    EllipseAnnotation,
    EllipseAnnotationResponse,
    LineAnnotation,
    LineAnnotationResponse,
    RectangleAnnotation,
    RectangleAnnotationResponse,
    TextAnnotation,
    TextAnnotationResponse,
)
from cml_mcp.cml.simple_webserver.schemas.common import AnnotationColor, UUID4Type
from cml_mcp.tools.dependencies import get_cml_client_dep
from cml_mcp.tools.errors import sanitize_http_error, sanitize_response_validation_error, to_tool_error
from cml_mcp.tools.model_helpers import build_payload, field_from
from cml_mcp.tools.params import Confirm

logger = logging.getLogger("cml-mcp.tools.annotations")

_ANNOTATION_RESPONSE_TYPES: dict[str, type[BaseModel]] = {
    "text": TextAnnotationResponse,
    "rectangle": RectangleAnnotationResponse,
    "ellipse": EllipseAnnotationResponse,
    "line": LineAnnotationResponse,
}


def _wire_border_style(payload: dict) -> dict:
    if "border_style" not in payload:
        return payload
    return {
        **payload,
        "border_style": border_style_for_api(payload["border_style"]),
    }


def _normalize_border_style_fields(annotation: dict) -> dict:
    if "border_style" not in annotation:
        return annotation
    return {
        **annotation,
        "border_style": border_style_from_api(annotation["border_style"]),
    }


def register_tools(mcp: FastMCP) -> None:
    """Register all annotation-related tools with the FastMCP server."""

    @mcp.tool(
        annotations={
            "title": "Get all annotations for a CML Lab",
            "readOnlyHint": True,
        },
    )
    async def get_annotations_for_cml_lab(
        lab_id: UUID4Type,
    ) -> SerializeAsAny[list[TextAnnotationResponse | RectangleAnnotationResponse | EllipseAnnotationResponse | LineAnnotationResponse]]:
        """
        Get all visual annotations (text labels, shapes, lines) on a lab's canvas by lab UUID.

        Examples:
        - "Show me the annotations on my lab"
        - "List all labels and shapes in lab abc123"
        - "What's drawn on the OSPF lab canvas?"
        """

        client = get_cml_client_dep()
        try:
            resp = await client.get(f"/labs/{lab_id}/annotations")
            ann_list = []
            for annotation in resp:
                ann_type = annotation.get("type")
                model = _ANNOTATION_RESPONSE_TYPES.get(ann_type)
                if model is None:
                    raise ToolError(f"Unknown annotation type: {ann_type!r}. " f"Expected one of {sorted(_ANNOTATION_RESPONSE_TYPES)}.")
                annotation = clear_empty_line_ends(_normalize_border_style_fields(annotation))
                # See DEVELOPMENT.md "Object-typed return values" for why this is a dict, not a model instance.
                ann_list.append(model(**annotation).model_dump(exclude_unset=True))
            return ann_list
        except httpx2.HTTPStatusError as e:
            raise sanitize_http_error(e) from e
        except ValidationError as e:
            raise sanitize_response_validation_error(e, "get_annotations_for_cml_lab") from e
        except Exception as e:
            logger.exception("Error getting annotations for lab %s", lab_id)
            raise to_tool_error(e) from e

    # Source schema: TextAnnotation (cml/simple_webserver/schemas/annotations.py)
    # Exposed: x1, y1, border_color, border_style, color, thickness, z_index, rotation,
    #          text_bold, text_content, text_font, text_italic, text_size, text_unit
    # Omitted: type (injected as "text")
    @mcp.tool(
        annotations={
            "title": "Add Text Annotation",
            "readOnlyHint": False,
            "destructiveHint": False,
        },
    )
    async def add_text_annotation(
        lab_id: UUID4Type,
        x1: CoordinateFloat,
        y1: CoordinateFloat,
        text_content: Annotated[str, field_from(TextAnnotation, "text_content")],
        text_font: Annotated[str, field_from(TextAnnotation, "text_font")],
        text_size: Annotated[int, field_from(TextAnnotation, "text_size")],
        text_unit: Annotated[Literal["pt", "px", "em"], field_from(TextAnnotation, "text_unit")],
        text_bold: Annotated[bool, field_from(TextAnnotation, "text_bold")],
        text_italic: Annotated[bool, field_from(TextAnnotation, "text_italic")],
        border_color: Annotated[
            AnnotationColor,  # pyright: ignore[reportInvalidTypeForm]
            Field(description="Border color: a CSS color name, #RRGGBB or rgba(r, g, b, a)."),
        ],
        border_style: Annotated[
            BorderStyleLiteral,
            field_from(TextAnnotation, "border_style"),
        ],
        color: Annotated[
            AnnotationColor,  # pyright: ignore[reportInvalidTypeForm]
            Field(description="Main color of the annotation: a CSS color name, #RRGGBB or rgba(r, g, b, a)."),
        ],
        thickness: Annotated[int, field_from(TextAnnotation, "thickness")],
        z_index: Annotated[int, field_from(TextAnnotation, "z_index")],
        rotation: Annotated[int, field_from(TextAnnotation, "rotation")],
    ) -> UUID4Type:
        """
        Add a text label annotation to a lab canvas. Returns the annotation UUID.

        Coordinates: x1/y1 are the text anchor (top-left). All coords -15000..15000.

        Required: x1, y1 (coords -15000 to 15000), text_content (0-8192 chars), text_font (0-128 chars),
        text_size (1-128), text_unit ("pt"/"px"/"em"), text_bold, text_italic (bool),
        border_color, color (e.g., "#FF0000"), border_style ("solid"/"dotted"/"dashed"), thickness (1-32),
        z_index (-10240 to 10240), rotation (0-360 degrees).

        Examples:
        - "Add a 'Core Network' text label at position 0,0 in my lab"
        - "Label the router cluster at coordinates 100,200"
        - "Put a bold red 'IMPORTANT' note at -50,-50"
        """
        client = get_cml_client_dep()
        try:
            payload = build_payload(
                type="text",
                x1=x1,
                y1=y1,
                text_content=text_content,
                text_font=text_font,
                text_size=text_size,
                text_unit=text_unit,
                text_bold=text_bold,
                text_italic=text_italic,
                border_color=border_color,
                border_style=border_style,
                color=color,
                thickness=thickness,
                z_index=z_index,
                rotation=rotation,
            )
            resp = await client.post(f"/labs/{lab_id}/annotations", data=_wire_border_style(payload))
            return str(resp["id"])
        except httpx2.HTTPStatusError as e:
            raise sanitize_http_error(e) from e
        except Exception as e:
            logger.exception("Error adding text annotation to lab %s", lab_id)
            raise to_tool_error(e) from e

    # Source schema: RectangleAnnotation (cml/simple_webserver/schemas/annotations.py)
    # Exposed: x1, y1, x2, y2, border_color, border_style, color, thickness, z_index, rotation, border_radius
    # Omitted: type (injected as "rectangle")
    @mcp.tool(
        annotations={
            "title": "Add Rectangle Annotation",
            "readOnlyHint": False,
            "destructiveHint": False,
        },
    )
    async def add_rectangle_annotation(
        lab_id: UUID4Type,
        x1: CoordinateFloat,
        y1: CoordinateFloat,
        x2: CoordinateFloat,
        y2: CoordinateFloat,
        border_color: Annotated[
            AnnotationColor,  # pyright: ignore[reportInvalidTypeForm]
            Field(description="Border color: a CSS color name, #RRGGBB or rgba(r, g, b, a)."),
        ],
        border_style: Annotated[
            BorderStyleLiteral,
            field_from(RectangleAnnotation, "border_style"),
        ],
        color: Annotated[
            AnnotationColor,  # pyright: ignore[reportInvalidTypeForm]
            Field(description="Main color of the annotation: a CSS color name, #RRGGBB or rgba(r, g, b, a)."),
        ],
        thickness: Annotated[int, field_from(RectangleAnnotation, "thickness")],
        z_index: Annotated[int, field_from(RectangleAnnotation, "z_index")],
        rotation: Annotated[int, field_from(RectangleAnnotation, "rotation")],
        border_radius: Annotated[int, field_from(RectangleAnnotation, "border_radius")],
    ) -> UUID4Type:
        """
        Add a rectangle shape annotation to a lab canvas. Returns the annotation UUID.

        Coordinates: x1/y1 = top-left anchor; x2/y2 are WIDTH and HEIGHT (not bottom-right).
        All coords -15000..15000.

        Required: x1, y1 (anchor coords -15000 to 15000), x2, y2 (WIDTH and HEIGHT from anchor, not corners!),
        border_color, color (e.g., "#FF0000"), border_style ("solid"/"dotted"/"dashed"), thickness (1-32),
        z_index (-10240 to 10240), rotation (0-360 degrees), border_radius (0-128).

        Examples:
        - "Draw a red rectangle around the routers in lab abc123"
        - "Add a blue box at 100,100 with width 200 height 150"
        - "Create a rounded rectangle to highlight the core switches"
        """
        client = get_cml_client_dep()
        try:
            payload = build_payload(
                type="rectangle",
                x1=x1,
                y1=y1,
                x2=x2,
                y2=y2,
                border_color=border_color,
                border_style=border_style,
                color=color,
                thickness=thickness,
                z_index=z_index,
                rotation=rotation,
                border_radius=border_radius,
            )
            resp = await client.post(f"/labs/{lab_id}/annotations", data=_wire_border_style(payload))
            return str(resp["id"])
        except httpx2.HTTPStatusError as e:
            raise sanitize_http_error(e) from e
        except Exception as e:
            logger.exception("Error adding rectangle annotation to lab %s", lab_id)
            raise to_tool_error(e) from e

    # Source schema: EllipseAnnotation (cml/simple_webserver/schemas/annotations.py)
    # Exposed: x1, y1, x2, y2, border_color, border_style, color, thickness, z_index, rotation
    # Omitted: type (injected as "ellipse")
    @mcp.tool(
        annotations={
            "title": "Add Ellipse Annotation",
            "readOnlyHint": False,
            "destructiveHint": False,
        },
    )
    async def add_ellipse_annotation(
        lab_id: UUID4Type,
        x1: CoordinateFloat,
        y1: CoordinateFloat,
        x2: CoordinateFloat,
        y2: CoordinateFloat,
        border_color: Annotated[
            AnnotationColor,  # pyright: ignore[reportInvalidTypeForm]
            Field(description="Border color: a CSS color name, #RRGGBB or rgba(r, g, b, a)."),
        ],
        border_style: Annotated[
            BorderStyleLiteral,
            field_from(EllipseAnnotation, "border_style"),
        ],
        color: Annotated[
            AnnotationColor,  # pyright: ignore[reportInvalidTypeForm]
            Field(description="Main color of the annotation: a CSS color name, #RRGGBB or rgba(r, g, b, a)."),
        ],
        thickness: Annotated[int, field_from(EllipseAnnotation, "thickness")],
        z_index: Annotated[int, field_from(EllipseAnnotation, "z_index")],
        rotation: Annotated[int, field_from(EllipseAnnotation, "rotation")],
    ) -> UUID4Type:
        """
        Add an ellipse shape annotation to a lab canvas. Returns the annotation UUID.

        Coordinates: x1/y1 = anchor; x2/y2 are WIDTH and HEIGHT (per CML's X2Y2Mixin schema --
        the same convention as rectangles). All coords -15000..15000.

        Required: x1, y1 (anchor coords -15000 to 15000), x2, y2 (WIDTH and HEIGHT from anchor),
        border_color, color (e.g., "#FF0000"), border_style ("solid"/"dotted"/"dashed"), thickness (1-32),
        z_index (-10240 to 10240), rotation (0-360 degrees).

        Examples:
        - "Draw a green ellipse around the firewall cluster"
        - "Add a circle at position 50,50 with radius 100"
        - "Highlight the DMZ with a yellow oval"
        """
        client = get_cml_client_dep()
        try:
            payload = build_payload(
                type="ellipse",
                x1=x1,
                y1=y1,
                x2=x2,
                y2=y2,
                border_color=border_color,
                border_style=border_style,
                color=color,
                thickness=thickness,
                z_index=z_index,
                rotation=rotation,
            )
            resp = await client.post(f"/labs/{lab_id}/annotations", data=_wire_border_style(payload))
            return str(resp["id"])
        except httpx2.HTTPStatusError as e:
            raise sanitize_http_error(e) from e
        except Exception as e:
            logger.exception("Error adding ellipse annotation to lab %s", lab_id)
            raise to_tool_error(e) from e

    # Source schema: LineAnnotation (cml/simple_webserver/schemas/annotations.py)
    # Exposed: x1, y1, x2, y2, border_color, border_style, color, thickness, z_index, line_start, line_end
    # Omitted: type (injected as "line")
    @mcp.tool(
        annotations={
            "title": "Add Line Annotation",
            "readOnlyHint": False,
            "destructiveHint": False,
        },
    )
    async def add_line_annotation(
        lab_id: UUID4Type,
        x1: CoordinateFloat,
        y1: CoordinateFloat,
        x2: CoordinateFloat,
        y2: CoordinateFloat,
        border_color: Annotated[
            AnnotationColor,  # pyright: ignore[reportInvalidTypeForm]
            Field(description="Border color: a CSS color name, #RRGGBB or rgba(r, g, b, a)."),
        ],
        border_style: Annotated[
            BorderStyleLiteral,
            field_from(LineAnnotation, "border_style"),
        ],
        color: Annotated[
            AnnotationColor,  # pyright: ignore[reportInvalidTypeForm]
            Field(description="Main color of the annotation: a CSS color name, #RRGGBB or rgba(r, g, b, a)."),
        ],
        thickness: Annotated[int, field_from(LineAnnotation, "thickness")],
        z_index: Annotated[int, field_from(LineAnnotation, "z_index")],
        line_start: Annotated[Literal["arrow", "square", "circle"] | None, field_from(LineAnnotation, "line_start")],
        line_end: Annotated[Literal["arrow", "square", "circle"] | None, field_from(LineAnnotation, "line_end")],
    ) -> UUID4Type:
        """
        Add a line annotation to a lab canvas. Returns the annotation UUID.

        Coordinates: x1/y1 = start point; x2/y2 = end point (absolute, not width/height).
        All coords -15000..15000.

        Required: x1, y1 (start coords -15000 to 15000), x2, y2 (absolute end coords),
        border_color, color (e.g., "#0000FF"), border_style ("solid"/"dotted"/"dashed"), thickness (1-32),
        z_index (-10240 to 10240), line_start, line_end ("arrow"/"square"/"circle" or None).

        Examples:
        - "Add an arrow pointing from R1 to R2"
        - "Draw a line from 0,0 to 200,200 with arrow on both ends"
        - "Connect the firewall to the internet cloud with a dashed line"
        """
        client = get_cml_client_dep()
        try:
            payload = build_payload(
                type="line",
                x1=x1,
                y1=y1,
                x2=x2,
                y2=y2,
                border_color=border_color,
                border_style=border_style,
                color=color,
                thickness=thickness,
                z_index=z_index,
            )
            # line_start / line_end are required by the schema but may legitimately be None,
            # so include them explicitly rather than dropping via build_payload.
            payload["line_start"] = line_start
            payload["line_end"] = line_end
            resp = await client.post(f"/labs/{lab_id}/annotations", data=_wire_border_style(payload))
            return str(resp["id"])
        except httpx2.HTTPStatusError as e:
            raise sanitize_http_error(e) from e
        except Exception as e:
            logger.exception("Error adding line annotation to lab %s", lab_id)
            raise to_tool_error(e) from e

    @mcp.tool(
        annotations={
            "title": "Delete an Annotation from a CML Lab",
            "readOnlyHint": False,
            "destructiveHint": True,
        },
    )
    async def delete_annotation_from_lab(
        lab_id: UUID4Type,
        annotation_id: UUID4Type,
        confirm: Confirm = False,
    ) -> bool:
        """
        Delete a single annotation by lab and annotation UUID.

        CRITICAL: Destructive. Call without confirm to preview, ask the user to confirm, then call again with confirm=true.

        Examples:
        - "Delete the 'Core Network' label"
        - "Remove annotation xyz from my lab"
        - "Get rid of the red rectangle"
        """
        client = get_cml_client_dep()
        if not confirm:
            raise ToolError(
                f"Deletes annotation {annotation_id} from lab {lab_id}. Ask the user to confirm, then re-call with confirm=true."
            )
        try:
            await client.delete(f"/labs/{lab_id}/annotations/{annotation_id}")
            return True
        except httpx2.HTTPStatusError as e:
            raise sanitize_http_error(e) from e
        except Exception as e:
            logger.exception("Error deleting annotation %s from lab %s", annotation_id, lab_id)
            raise to_tool_error(e) from e
