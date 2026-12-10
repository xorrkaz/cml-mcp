#
# This file is part of VIRL 2
# Copyright (c) 2019-2026, Cisco Systems, Inc.
# All rights reserved.
#
from typing import Annotated, Literal

from pydantic import BaseModel, Field

from simple_common.schemas.types import UUID4Type
from simple_webserver.schemas.common import (
    Label,
    LinkStateModel,
    LinuxInterfaceName,
    MACAddress,
)

InterfaceLabel = Annotated[Label, Field(..., description="An interface label.")]
InterfaceSlot = Annotated[int, Field(ge=0, le=128, description="Number of slots.")]

InterfaceType = Annotated[
    Literal["physical", "loopback"], Field(description="Interface type.")
]


class InterfaceCreate(BaseModel, extra="forbid"):
    """
    A JSON object that specifies a request to create an interface on a node.
    If the slot is omitted, the request indicates the *first* unused slot on the node.
    If the slot is specified, the request indicates *all unallocated* slots up to
    and including that slot.
    """

    node: UUID4Type = Field(...)
    slot: InterfaceSlot = Field(default=None)
    mac_address: MACAddress = Field(default=None)


class InterfaceUpdate(BaseModel, extra="forbid"):
    """Object with an interface's updatable properties."""

    mac_address: MACAddress = Field(default=None)


# responses
class InterfaceOperationalDataResponse(BaseModel, extra="forbid"):
    device_name: LinuxInterfaceName | None = Field(
        default=None, max_length=64, description="Device name."
    )
    mac_address: MACAddress | None = Field(default=None)
    src_udp_port: int | None = Field(
        default=None, ge=0, le=65535, description="Source UDP port."
    )
    dst_udp_port: int | None = Field(
        default=None, ge=0, le=65535, description="Destination UDP port."
    )


class InterfaceResponse(BaseModel, extra="forbid"):
    """The response body is a JSON interface object."""

    id: UUID4Type = Field(..., description="ID of the interface.")
    is_connected: bool = Field(
        default=None, description="Whether this interface is connected (in-use)."
    )
    lab_id: UUID4Type = Field(default=None, description="ID of the lab.")
    label: InterfaceLabel = Field(...)
    mac_address: MACAddress | None = Field(default=None)
    node: UUID4Type = Field(default=None, description="ID of the node.")
    operational: InterfaceOperationalDataResponse | None = Field(
        default=None,
        description="Additional operational data associated with the interface.",
    )
    type: InterfaceType = Field(default=None)
    slot: InterfaceSlot | None = Field(default=None)
    state: LinkStateModel = Field(...)


class InterfaceStateResponse(BaseModel, extra="forbid"):
    label: InterfaceLabel = Field(...)
    state: LinkStateModel = Field(...)
