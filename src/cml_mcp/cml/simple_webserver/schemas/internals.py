#
# This file is part of VIRL 2
# Copyright (c) 2019-2026, Cisco Systems, Inc.
# All rights reserved.
#


from typing import Annotated

from pydantic import BaseModel, Field

from simple_common.schemas.types import OneLineStr, UUID4Type
from simple_webserver.schemas.common import Hostname, IPAddress
from simple_webserver.schemas.keys import ConsoleKeysResponse, VNCKeysResponse

HostPubKey = Annotated[
    OneLineStr,
    Field(pattern=r"^[a-zA-Z\d_-]{1,40}(?:@openssh.com)? [a-zA-Z0-9+/=]{1,16000}$"),
]


# $id: http://virl.lab/compute_host.json
class ComputeHostInternal(BaseModel, extra="forbid"):
    id: UUID4Type = Field(...)
    server_address: IPAddress = Field(...)
    hostname: Hostname = Field(...)
    is_simulator: bool = Field(...)
    is_connector: bool = Field(...)
    sshd_host_keys: list[HostPubKey] | None = Field(
        default=None, min_length=0, max_length=5
    )


ComputeHostBody = Annotated[
    ComputeHostInternal,
    Field(description="The compute host configuration."),
]


class RegisterComputeHostResponse(BaseModel, extra="forbid"):
    ssh_authorized_key: OneLineStr | None = None


class ConsolesResponse(BaseModel, extra="forbid"):
    serial_consoles: ConsoleKeysResponse
    vnc_consoles: VNCKeysResponse
