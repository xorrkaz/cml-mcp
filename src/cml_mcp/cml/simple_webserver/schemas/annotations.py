#
# This file is part of VIRL 2
# Copyright (c) 2019-2026, Cisco Systems, Inc.
# All rights reserved.
#
from enum import StrEnum, auto
from typing import Annotated, Literal

from fastapi import Body
from pydantic import BaseModel, Field
from pydantic_strict_partial import create_partial_model

from cml_mcp.border_style import BorderStyleLiteral
from simple_common.schemas.api_versioning import CMLVersion
from simple_common.schemas.types import MultiLineStr, OneLineStr, UUID4Type
from simple_webserver.schemas.common import (
    BORDER_STYLE_CHANGED,
    COLOR_EXAMPLES_STR,
    AnnotationColor,
)

CoordinateFloat = Annotated[
    float, Field(description="A coordinate (floating point).", ge=-15000, le=15000)
]


class AnnotationType(StrEnum):
    TEXT = auto()
    RECTANGLE = auto()
    ELLIPSE = auto()
    LINE = auto()


class LineStyle(StrEnum):
    ARROW = auto()
    SQUARE = auto()
    CIRCLE = auto()


class AnnotationBase(BaseModel):
    type: AnnotationType = Field(..., description="Annotation element type.")
    border_color: AnnotationColor = Field(
        ..., description=f"Border color, of the annotation {COLOR_EXAMPLES_STR}."
    )
    border_style: BorderStyleLiteral = Field(
        ...,
        description="Border style: solid, dotted, or dashed.",
    )
    color: AnnotationColor = Field(
        ..., description=f"Fill color of the annotation {COLOR_EXAMPLES_STR}."
    )
    thickness: int = Field(..., ge=1, le=32, description="Line thickness.")
    x1: CoordinateFloat = Field(..., description="Element anchor X coordinate.")
    y1: CoordinateFloat = Field(..., description="Element anchor Y coordinate.")
    z_index: int = Field(..., ge=-10240, le=10240, description="Element Z layer.")


class X2Y2Mixin(BaseModel):
    x2: CoordinateFloat = Field(
        ..., description="Additional X value (width, radius, ..., type dependent)."
    )
    y2: CoordinateFloat = Field(
        ..., description="Additional Y value (height, radius, ..., type dependent)."
    )


class RotationMixin(BaseModel):
    rotation: int = Field(
        ..., ge=0, le=360, description="Rotation of object, in degrees."
    )


class TextAnnotation(AnnotationBase, RotationMixin, extra="forbid"):
    type: Literal[AnnotationType.TEXT]
    thickness: int = Field(
        ...,
        ge=0,
        le=32,
        description="Line thickness.",
        json_schema_extra=CMLVersion.V2_11.changed(
            "Text annotations now allow thickness 0"
        ),
    )
    text_bold: bool = Field(..., description="Text style bold.")
    text_content: MultiLineStr = Field(
        ..., min_length=0, max_length=8192, description="Text element content."
    )
    text_font: OneLineStr = Field(
        ..., min_length=0, max_length=128, description="Text element font name."
    )
    text_italic: bool = Field(..., description="Text style italic.")
    text_size: int = Field(
        ..., ge=1, le=128, description="Text size in the unit specified in `text_unit`."
    )
    text_unit: Literal["pt", "px", "em"] = Field(
        ..., description="Unit of the given text size."
    )
    # CML 2.11 and later. Optional with no default so they are not sent to (or expected from) older controllers.
    shadow_enabled: bool | None = Field(default=None, description="Enable text shadow rendering for this text annotation.")
    shadow_color: OneLineStr | None = Field(default=None, description="Text shadow color, e.g. #808080FF.")
    shadow_distance: int | None = Field(default=None, ge=0, le=32, description="Text shadow distance in pixels.")
    shadow_blur: int | None = Field(default=None, ge=0, le=20, description="Text shadow blur radius in pixels.")
    shadow_angle: int | None = Field(default=None, ge=0, le=360, description="Text shadow angle in degrees.")


class RectangleAnnotation(AnnotationBase, RotationMixin, X2Y2Mixin, extra="forbid"):
    type: Literal[AnnotationType.RECTANGLE]
    border_radius: int = Field(
        ..., ge=0, le=128, description="Border radius for rectangles"
    )


class EllipseAnnotation(AnnotationBase, RotationMixin, X2Y2Mixin, extra="forbid"):
    type: Literal[AnnotationType.ELLIPSE]


class LineAnnotation(AnnotationBase, X2Y2Mixin, extra="forbid"):
    type: Literal[AnnotationType.LINE]
    line_start: LineStyle | None = Field(..., description="Line arrow start style.")
    line_end: LineStyle | None = Field(..., description="Line arrow end style.")


AnnotationCreate = Annotated[
    TextAnnotation | RectangleAnnotation | EllipseAnnotation | LineAnnotation,
    Field(discriminator="type"),
]

TextAnnotationUpdate = create_partial_model(
    model=TextAnnotation, required_fields=["type"]
)
RectangleAnnotationUpdate = create_partial_model(
    model=RectangleAnnotation, required_fields=["type"]
)
EllipseAnnotationUpdate = create_partial_model(
    model=EllipseAnnotation, required_fields=["type"]
)
LineAnnotationUpdate = create_partial_model(
    model=LineAnnotation, required_fields=["type"]
)

AnnotationUpdate = Annotated[
    TextAnnotationUpdate
    | RectangleAnnotationUpdate
    | EllipseAnnotationUpdate
    | LineAnnotationUpdate,
    Field(discriminator="type"),
]

AnnotationCreateBody = Annotated[
    TextAnnotation | RectangleAnnotation | EllipseAnnotation | LineAnnotation,
    Body(discriminator="type"),
]

AnnotationUpdateBody = Annotated[
    TextAnnotationUpdate
    | RectangleAnnotationUpdate
    | EllipseAnnotationUpdate
    | LineAnnotationUpdate,
    Body(discriminator="type"),
]

AnnotationUuidDescription = "Annotation Unique identifier."


# explicitly set extra='forbid' to raise ResponseValidationError
# when data not present in schema is about to be exposed to user
class TextAnnotationResponse(TextAnnotation, extra="forbid"):
    id: UUID4Type = Field(..., description=AnnotationUuidDescription)


class RectangleAnnotationResponse(RectangleAnnotation, extra="forbid"):
    id: UUID4Type = Field(..., description=AnnotationUuidDescription)


class EllipseAnnotationResponse(EllipseAnnotation, extra="forbid"):
    id: UUID4Type = Field(..., description=AnnotationUuidDescription)


class LineAnnotationResponse(LineAnnotation, extra="forbid"):
    id: UUID4Type = Field(..., description=AnnotationUuidDescription)


AnnotationResponse = Annotated[
    TextAnnotationResponse
    | RectangleAnnotationResponse
    | EllipseAnnotationResponse
    | LineAnnotationResponse,
    Field(
        description="The response body is a JSON annotation object.",
        discriminator="type",
    ),
]
