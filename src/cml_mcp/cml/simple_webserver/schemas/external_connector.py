#
# This file is part of VIRL 2
# Copyright (c) 2019-2026, Cisco Systems, Inc.
# All rights reserved.
#
from typing import Annotated

from fastapi import Body
from pydantic import BaseModel, Field

from simple_common.schemas.types import OneLineStr
from simple_webserver.schemas.common import Tag, TagArray

ExternalConnectorDeviceName = Annotated[
    OneLineStr,
    Field(
        pattern=r"^(bridge|local|virbr|vlan)\d{1,4}$",
        description="A Linux bridge name usable for external connectivity.",
    ),
]

NullableExternalConnectorDeviceName = Annotated[
    ExternalConnectorDeviceName | None,
    Field(description="A nullable Linux bridge name usable for external connectivity."),
]

ExternalConnectorTag = Annotated[
    Tag, Field(description="The key configured in external connector nodes.")
]


class ExternalConnectorMappingBase(BaseModel, extra="forbid"):
    """Update an external connector mapping."""

    key: ExternalConnectorTag = Field(...)
    device_name: NullableExternalConnectorDeviceName = Field(...)


class ExternalConnectorMapping(ExternalConnectorMappingBase, extra="forbid"):
    """Mapping of external connector lab node configs to available bridges."""

    label: OneLineStr = Field(
        description="Unique label for the external connector.",
        max_length=128,
    )
    tags: TagArray = Field(
        description="Tags denoting purpose of the external connector."
    )
    allowed: bool = Field(
        description="""
      If true, the calling user is allowed to start external connector nodes
      which are configured to use this external connector mapping.
      Users may be limited by the resource pool settings imposed on them.
    """,
    )


ExternalConnectorMappingBody = Annotated[
    list[ExternalConnectorMappingBase],
    Body(description="Partial list of external connector key-device_name mappings."),
]

ExternalConnectorMappingResponse = Annotated[
    list[ExternalConnectorMapping],
    Field(description="List of external connector key-device_name mappings."),
]
