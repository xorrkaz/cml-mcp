#
# This file is part of VIRL 2
# Copyright (c) 2019-2026, Cisco Systems, Inc.
# All rights reserved.
#
from datetime import datetime
from enum import StrEnum
from typing import Annotated

from pydantic import BaseModel, Field

from simple_common.schemas.api_versioning import CMLVersion
from simple_common.schemas.enums import LabEventElementType, LabEventType
from simple_common.schemas.types import MultiLineStr, OneLineStr, UUID4Type
from simple_webserver.schemas.annotations import AnnotationResponse
from simple_webserver.schemas.common import (
    BaseDBModel,
    EffectivePermissions,
    GenericDescription,
    InterfaceStateModel,
    LabStateModel,
    LinkStateModel,
    NodeStateModel,
    Permissions,
    UserFullName,
    UserName,
)
from simple_webserver.schemas.links import LinkResponse, SimplifiedLinkResponse
from simple_webserver.schemas.nodes import (
    AllocatedCpus,
    CpuLimit,
    NodeLabel,
    NodeResponse,
    Ram,
    SimplifiedNodeResponse,
)
from simple_webserver.schemas.smart_annotations import SmartAnnotationBase

LabTitle = Annotated[
    OneLineStr,
    Field(
        min_length=1,
        max_length=64,
        description="Title of the Lab.",
        examples=["Lab at Mon 17:27 PM"],
    ),
]

LAB_NOTES_MAX_LENGTH = 65536

LabNotes = Annotated[
    MultiLineStr,
    Field(
        max_length=LAB_NOTES_MAX_LENGTH,
        description="Additional, textual free-form Lab notes.",
        examples=["Find why this topology does not perform as expected!"],
    ),
]

LabDescription = Annotated[
    GenericDescription,
    Field(
        description="Additional, textual free-form detail of the lab.",
        examples=["CCNA study lab"],
    ),
]


class LabGroupAssociation(BaseModel, extra="forbid"):
    id: UUID4Type = Field(..., description="ID of the group.")
    permissions: Permissions = Field(
        ..., description="Permissions for the specified group and lab."
    )


class LabUserAssociation(BaseModel, extra="forbid"):
    id: UUID4Type = Field(..., description="ID of the user.")
    permissions: Permissions = Field(
        ..., description="Permissions for the specified user and lab."
    )


class LabAssociations(BaseModel, extra="forbid"):
    """Object with group and users associations for a lab to be configured."""

    groups: list[LabGroupAssociation] = Field(
        default=None, description="Array of group associations."
    )
    users: list[LabUserAssociation] = Field(
        default=None, description="Array of user associations."
    )


LabOwner = Annotated[UUID4Type, Field(description="ID of the lab owner.")]


class LabAutostart(BaseModel, extra="forbid"):
    enabled: bool = Field(
        default=False, description="Enable lab start when CML host boots."
    )
    priority: int | None = Field(
        default=None, description="Priority of the autostarted lab.", ge=0, le=10000
    )
    delay: int | None = Field(
        default=None,
        description="Delay before the lab with next priority is autostarted.",
        ge=0,
        le=86400,
    )


LabAutostartMixin = Annotated[
    LabAutostart | None,  # None added for CML 2.9
    Field(
        default_factory=LabAutostart,
        description="The lab's autostart configuration.",
        json_schema_extra=CMLVersion.V2_10.introduced(),
    ),
]


class NodeStaging(BaseModel, extra="forbid"):
    enabled: bool = Field(
        default=False, description="Whether the node staging is enabled."
    )
    start_remaining: bool = Field(
        default=True, description="Whether nodes with unset priority should be started."
    )
    abort_on_failure: bool = Field(
        default=False,
        description="""
            Whether remaining nodes should be skipped once a node fails to start.
        """,
    )


NodeStagingMixin = Annotated[
    NodeStaging | None,  # None added for CML 2.9
    Field(
        default_factory=NodeStaging,
        description="The lab's node staging configuration.",
        json_schema_extra=CMLVersion.V2_10.introduced(),
    ),
]


class LabRequest(BaseModel, extra="forbid"):
    """The lab's data."""

    title: LabTitle = Field(default=None)
    owner: LabOwner = Field(default=None)
    description: LabDescription = Field(default=None)
    notes: LabNotes = Field(default=None)
    associations: LabAssociations = Field(
        default=None, description="Object of lab/group and lab/user associations."
    )
    autostart: LabAutostartMixin = Field(...)
    node_staging: NodeStagingMixin = Field(...)


class LabOperationalData(BaseModel, extra="forbid"):
    """Operational data about a deployed lab."""

    disk_usage: int | None = Field(
        default=None,
        description=(
            "Total actual on-disk usage of the lab's node images in kibibytes, "
            "or null if the lab is not deployed or no statistics are available yet."
        ),
        json_schema_extra=CMLVersion.V2_11.introduced(),
    )


# TODO: merge into LabResponse (requires changes to the MCP repo)
class Lab(BaseDBModel, extra="forbid"):
    """Metadata about the state of the lab itself."""

    lab_description: LabDescription = Field(default=None)
    lab_notes: LabNotes = Field(default=None)
    lab_title: LabTitle = Field(...)
    owner: LabOwner = Field(default=None)
    owner_username: UserName = Field(default=None, description="The owner username.")
    owner_fullname: UserFullName = Field(
        default=None, description="The owner full name."
    )
    state: LabStateModel = Field(...)
    node_count: int = Field(
        default=None, description="Number of nodes (or devices) in the lab.", ge=0
    )
    link_count: int = Field(
        default=None,
        description="Number of connections between nodes in the lab.",
        ge=0,
    )
    # Needed for CML 2.9
    groups: list | None = Field(default=None, description="*DEPRECATED* List of groups associated with the lab.")
    operational: LabOperationalData | None = Field(
        default=None,
        description="Additional operational data associated with the lab.",
        json_schema_extra=CMLVersion.V2_11.introduced(),
    )
    effective_permissions: EffectivePermissions = Field(...)
    autostart: LabAutostartMixin = Field(...)
    node_staging: NodeStagingMixin = Field(...)


class LabResponse(Lab, extra="forbid"):
    """The response body is a JSON lab object."""

    pass


class LabElementStateResponse(BaseModel, extra="forbid"):
    """
    JSON object with the state of all
    nodes, interfaces, and links in the lab.
    """

    nodes: dict[UUID4Type, NodeStateModel] = Field(...)
    links: dict[UUID4Type, LinkStateModel] = Field(...)
    interfaces: dict[UUID4Type, InterfaceStateModel] = Field(...)


class LinkStats(BaseModel, extra="forbid"):
    readpackets: int = Field(default=0, description="Number of packets read.")
    readbytes: int = Field(default=0, description="Number of bytes read.")
    writepackets: int = Field(default=0, description="Number of packets written.")
    writebytes: int = Field(default=0, description="Number of bytes written.")
    drops: int = Field(default=0, description="Number of packets dropped.")


class NodeTimes(BaseModel, extra="forbid"):
    times: dict[NodeStateModel, int] = Field(
        default_factory=dict,
        description="Timestamps for states QUEUED, STARTED, BOOTED.",
    )
    is_running: bool = Field(default=False, description="Whether the node is running.")


class NodeStats(NodeTimes, extra="forbid"):
    cpu_usage: float = Field(default=0.0, description="CPU usage in percent.")
    ram_usage: float = Field(default=0.0, description="RAM usage in percent.")
    disk_usage: int = Field(default=0, description="Disk usage in KiB.")
    block0_wr_bytes: int = Field(default=0, description="Number of bytes written.")
    block0_rd_bytes: int = Field(default=0, description="Number of bytes read.")
    cpu_limit: CpuLimit = Field(default=None)
    cpus: AllocatedCpus = Field(default=None)
    ram: Ram = Field(default=None)


class LabSimulationStatsResponse(BaseModel, extra="forbid"):
    links: dict[UUID4Type, LinkStats] = Field(default_factory=dict)
    nodes: dict[UUID4Type, NodeStats | NodeTimes] = Field(default_factory=dict)


class NodeBootstrapResult(StrEnum):
    GENERATED = "generated"
    SKIPPED = "skipped"
    FAILED = "failed"


class BootstrapLabNodeResult(BaseModel, extra="forbid"):
    id: UUID4Type = Field(..., description="ID of the node.")
    label: NodeLabel = Field(..., description="Label of the node.")
    result: NodeBootstrapResult = Field(
        ...,
        description="Result of the bootstrap attempt for the node.",
    )
    reason: MultiLineStr | None = Field(
        default=None,
        description="Optional explanation for skipped or failed nodes.",
    )


BootstrapLabResults = Annotated[
    list[BootstrapLabNodeResult],
    Field(description="Per-node bootstrap results for the lab."),
]


class LabEventResponse(BaseModel, extra="forbid"):
    """Lab Event Info"""

    lab_id: UUID4Type = Field(...)
    event: LabEventType = Field(...)
    element_type: LabEventElementType = Field(...)
    element_id: UUID4Type = Field(...)
    data: dict = Field(...)
    previous: dict = Field(...)
    timestamp: datetime = Field(...)


class LabTopologyInfoBase(BaseModel):
    """Base class for lab topology with common fields."""

    annotations: list[AnnotationResponse] = Field(default_factory=list)
    smart_annotations: list[SmartAnnotationBase] = Field(default_factory=list)


class LabTopologyInfo(LabTopologyInfoBase, extra="forbid"):
    nodes: list[NodeResponse] = Field(...)
    links: list[LinkResponse] = Field(...)


class SimplifiedLabTopologyInfo(LabTopologyInfoBase, extra="forbid"):
    nodes: list[SimplifiedNodeResponse] = Field(...)
    links: list[SimplifiedLinkResponse] = Field(...)


class LabInfoResponse(Lab, extra="forbid"):
    topology: LabTopologyInfo | SimplifiedLabTopologyInfo = Field(
        default=None, description="Lab topology data"
    )
