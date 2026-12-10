#
# This file is part of VIRL 2
# Copyright (c) 2019-2026, Cisco Systems, Inc.
# All rights reserved.
#


from enum import StrEnum

from pydantic import BaseModel, Field, RootModel

from simple_common.schemas.api_versioning import CMLVersion
from simple_common.schemas.enums import DomainDriver
from simple_common.schemas.types import UUID4Type
from simple_webserver.schemas.common import IPAddress
from simple_webserver.schemas.labs import LabTitle
from simple_webserver.schemas.links import LinkLabel
from simple_webserver.schemas.nodes import NodeLabel

UpperDomainDriver = StrEnum(
    "UpperDomainDriver", {member.name: member.name for member in DomainDriver}
)


class BaseLabDetails(BaseModel):
    node_id: UUID4Type
    compute_id: UUID4Type
    lab_id: UUID4Type
    label: NodeLabel


class ConsoleLabDetails(BaseLabDetails, extra="forbid"):
    driver: UpperDomainDriver
    line: int = Field(..., ge=0)


class VNCLabDetails(BaseLabDetails, extra="forbid"):
    compute_address: IPAddress
    # Optional (relaxed from simple): CML 2.9 and 2.10 do not report it.
    driver: UpperDomainDriver | None = Field(default=None, json_schema_extra=CMLVersion.V2_11.introduced())


class TrafficCaptureDetails(BaseModel, extra="forbid"):
    lab_id: UUID4Type
    lab_title: LabTitle
    label: LinkLabel | NodeLabel
    wireless: bool


# preferable over Annotated dict as it is pydantic model.
class ConsoleKeysResponse(RootModel[dict[UUID4Type, ConsoleLabDetails]]):
    pass


class VNCKeysResponse(RootModel[dict[UUID4Type, VNCLabDetails]]):
    pass


class TrafficCaptureKeysResponse(RootModel[dict[UUID4Type, TrafficCaptureDetails]]):
    pass
