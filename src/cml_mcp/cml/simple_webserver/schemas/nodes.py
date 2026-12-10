#
# This file is part of VIRL 2
# Copyright (c) 2019-2026, Cisco Systems, Inc.
# All rights reserved.
#
from enum import StrEnum
from typing import Annotated

from pydantic import BaseModel, Field

from simple_common.schemas.api_versioning import CMLVersion
from simple_common.schemas.types import MultiLineStr, OneLineStr, UUID4Type
from simple_webserver.schemas.common import (
    Coordinate,
    DefinitionID,
    Label,
    NodeStateModel,
    PinnedComputeID,
    PyAtsCredentials,
    TagArray,
)

NodeLabel = Annotated[
    Label, Field(..., description="A node label.", examples=["desktop-1"])
]
NodeId = Annotated[
    UUID4Type,
    Field(
        ...,
        description="ID of the node.",
        examples=["26f677f3-fcb2-47ef-9171-dc112d80b54f"],
    ),
]

Ram = Annotated[
    int | None,
    Field(
        ge=1,
        le=1048576,
        description="RAM size in MB. Can be null.",
    ),
]

Cpus = Annotated[
    int | None, Field(ge=1, le=128, description="Number of CPUs. Can be null.")
]

AllocatedCpus = Annotated[
    int | None,
    Field(ge=0, le=128, description="Number allocated of CPUs. Can be null."),
]

CpuLimit = Annotated[
    int | None, Field(ge=20, le=100, description="CPU limit percentage. Can be null.")
]

DiskSpace = Annotated[
    int | None, Field(ge=0, le=4096, description="Disk space in GB. Can be null.")
]

IOLAppId = Annotated[
    int | None, Field(ge=1, le=1022, description="IOL Application ID. Can be null.")
]

# max length is 20MB and is checked by nginx
# it makes no sense to validate it here as it mostly just pollutes logs
NodeConfigurationContent = Annotated[
    MultiLineStr | None, Field(description="Node configuration (no more than 20MB).")
]


class NodeConfigurationFile(BaseModel, extra="forbid"):
    name: Annotated[
        OneLineStr,
        Field(
            ...,
            min_length=1,
            max_length=64,
            description=(
                "The name of the configuration file. Can also use the keyword "
                '"Main" to denote the main configuration file for the given definition.'
            ),
        ),
    ]
    content: NodeConfigurationContent = Field(default=None)


# When GET, we need to both be backwards compatible and return all files, which
# is only possible by deprecating the old `/configuration` parameter and adding a new
# `/configurations` parameter which returns an array of files.
NodeConfigurationFiles = Annotated[
    list[NodeConfigurationFile],
    Field(description="List of node configuration file objects."),
]

# When PATCHing, all these formats make sense; just a string if all you want to touch
# is the main config, a single object if you just want to edit one non-main config,
# or an array if you want to do multiple files at once.
NodeConfiguration = Annotated[
    NodeConfigurationContent | NodeConfigurationFiles | NodeConfigurationFile,
    Field(
        description=(
            "Node configuration. Either an array of file objects, or a single file "
            "object, or just the content of the main configuration file."
        )
    ),
]


NodeParameters = Annotated[
    dict[OneLineStr, MultiLineStr | None],
    Field(
        default_factory=dict,
        description="Node-specific parameters.",
        examples=[{"smbios.bios.vendor": "Lenovo"}],
    ),
]


# Shared properties for all Node objects, excluding configuration
class NodeBase(BaseModel):
    """Node object base."""

    label: NodeLabel = Field(default=None)
    x: Coordinate = Field(default=None, description="Node X coordinate.")
    y: Coordinate = Field(default=None, description="Node Y coordinate.")
    image_definition: DefinitionID | None = Field(
        default=None, description="Image Definition ID for the specified node."
    )
    tags: TagArray = Field(default=None)


class NodeBaseExtended(NodeBase):
    configuration: NodeConfiguration = Field(default=None)
    parameters: NodeParameters
    ram: Ram = Field(default=None)
    cpu_limit: CpuLimit = Field(default=None)
    data_volume: DiskSpace = Field(default=None)
    boot_disk_size: DiskSpace = Field(default=None)
    hide_links: bool = Field(
        default=False, description="Whether to hide links to/from this node."
    )
    priority: int | None = Field(
        default=None,
        description="Priority of the node during lab start.",
        ge=0,
        le=10000,
    )
    # CML 2.9 returns null when no pyATS credentials are set.
    pyats: PyAtsCredentials | None = Field(
        default_factory=PyAtsCredentials,
        description="pyATS specific credentials for the node.",
    )


# Exactly the base properties are updatable, but we can also use string to set just
# the main config file or a single object outside an array
class NodeUpdate(NodeBaseExtended, extra="forbid"):
    """Object with a node's updatable properties."""

    cpus: Cpus = Field(default=None)
    pinned_compute_id: PinnedComputeID = Field(default=None)


class BootProgress(StrEnum):
    NOT_RUNNING = "Not running"
    BOOTING = "Booting"
    BOOTED = "Booted"


class NodeDefinedBase(NodeBaseExtended):
    node_definition: DefinitionID = Field(
        ..., description="Node Definition ID for the specified node."
    )


class NodeDefined(NodeDefinedBase):
    cpus: Cpus = Field(default=None)


class NodeCreate(NodeDefined, extra="forbid"):
    """Object with a node's fundamental properties."""

    pass


class ConsoleKeyDetails(BaseModel, extra="forbid"):
    console_key: UUID4Type = Field(default=None)
    label: Label = Field(default=None)
    device_number: int = Field(default=None)


class NodeOperationalData(BaseModel, extra="forbid"):
    """Operational data resolved when a node was started."""

    boot_disk_size: DiskSpace = Field(...)
    cpu_limit: CpuLimit = Field(...)
    cpus: AllocatedCpus = Field(...)
    data_volume: DiskSpace = Field(...)
    ram: Ram = Field(...)
    compute_id: UUID4Type | None = Field(
        ..., description="The ID of the compute host where this node is deployed."
    )
    image_definition: DefinitionID | None = Field(
        ..., description="Image definition ID used for the specified node."
    )
    vnc_key: UUID4Type | None = Field(
        ...,
        description="The key used to connect to a node's graphical VNC console "
        "if supported by node.",
    )
    resource_pool: UUID4Type | None = Field(
        default=None,
        description="Node was launched with resources from the given resource pool.",
    )
    iol_app_id: IOLAppId = Field(default=None)
    # Optional (relaxed from simple): CML 2.9 and 2.10 do not report it.
    is_wireless: bool | None = Field(
        default=None,
        json_schema_extra=CMLVersion.V2_11.introduced(),
    )
    serial_consoles: list[ConsoleKeyDetails] = Field(default_factory=list)


# Node with operational data and proper UUID id
class Node(NodeDefinedBase):
    id: NodeId
    boot_progress: BootProgress = Field(
        default=None,
        description="Flag indicating whether the node appears to have completed its boot.",
    )
    cpus: AllocatedCpus = Field(...)
    operational: NodeOperationalData | None = Field(
        default=None,
        description="Additional operational data associated with the node.",
    )
    state: NodeStateModel = Field(...)
    pinned_compute_id: PinnedComputeID = Field(default=None)
    lab_id: UUID4Type = Field(default=None)


class NodeResponse(Node, extra="forbid"):
    """The response body is a JSON node object."""

    configuration: NodeConfigurationFiles = Field(default=None)


# responses
class NodeStateResponse(BaseModel, extra="forbid"):
    state: OneLineStr = Field(default=None)
    progress: OneLineStr = Field(default=None)


class SimplifiedNodeResponse(NodeBase, extra="forbid"):
    """Simplified node object with only essential fields."""

    id: NodeId
    node_definition: DefinitionID = Field(..., description="Node definition.")
    state: NodeStateModel = Field(...)


MixedNodeResponse = Annotated[
    NodeResponse | SimplifiedNodeResponse,
    Field(description="The response body is a JSON node object."),
]

CLI_DEFAULT_TIMEOUT = 60  # seconds
CLI_MAX_TIMEOUT = 300  # seconds


class NodeCliCommandRequest(BaseModel, extra="forbid"):
    """Request body for running a CLI command on a running lab node."""

    config_command: bool = Field(
        default=False,
        description=(
            "When True, run the command in configuration mode (do not include "
            "`configure terminal` or `end`). When False, run in exec/operational mode."
        ),
        examples=[False],
    )
    command: Annotated[MultiLineStr, Field(min_length=1)] = Field(
        ...,
        description=(
            "The CLI command to run on the node. Newlines are allowed so a "
            "config-mode block (e.g. interface then ip address) stays in one "
            "Unicon session. Do not include `configure terminal` or `end`."
        ),
        examples=["show ip interface brief"],
    )
    serial_port: int = Field(
        default=0,
        ge=0,
        description=(
            "The serial console line/port to use. Defaults to 0 (the first serial console)."
        ),
    )
    timeout: int = Field(
        default=CLI_DEFAULT_TIMEOUT,
        ge=1,
        le=CLI_MAX_TIMEOUT,
        description=(
            "Maximum time in seconds to wait for the command to finish. "
            f"Capped at {CLI_MAX_TIMEOUT}s."
        ),
    )
