#
# This file is part of VIRL 2
# Copyright (c) 2019-2026, Cisco Systems, Inc.
# All rights reserved.
#
from datetime import datetime
from enum import StrEnum
from typing import Annotated

from fastapi import Body
from pydantic import BaseModel, Field

from simple_common.schemas.enums import ComputeState
from simple_common.schemas.types import MultiLineStr, OneLineStr, Timeout, UUID4Type
from simple_webserver.schemas.common import (
    DefinitionID,
    Hostname,
    IPNetwork,
    Label,
    MACAddress,
    TagArray,
    UUID4ArrayType,
)
from simple_webserver.schemas.external_connector import ExternalConnectorDeviceName


class ExternalConnectorForwarding(StrEnum):
    BRIDGE = "BRIDGE"
    NAT = "NAT"
    OFF = "OFF"


class ExternalConnectorBase(BaseModel):
    """
    Configurable properties of available external connector target device (bridge)
    which are realized by lower-level services on the controller host.
    At this point, only IP snooper and L2 filtering are managed via this API.
    """

    snooped: bool = Field(
        default=None,
        description="IP snooping service is enabled for the network segment.",
    )
    protected: bool = Field(
        default=None,
        description="L2 protection filtering is enabled for the network segment.",
    )


# External connector models will be moved to separate file soon.
ExternalConnectorLabel = Annotated[
    Label, Field(description="Unique label for the external connector.")
]


class ExternalConnectorConfig(ExternalConnectorBase):
    """
    Configurable properties of external connector target device (bridge).
    """

    label: ExternalConnectorLabel = Field(default=None)
    tags: TagArray = Field(
        default=None, description="Assigned tags denoting purpose of the connector."
    )


class ExternalConnectorUpdate(ExternalConnectorConfig, extra="forbid"):
    """Object with configuration of an external connector target device (bridge)."""

    pass


class ExternalConnectorState(ExternalConnectorBase, extra="forbid"):
    """
    Operational state of an external connector target device (bridge).
    """

    label: ExternalConnectorLabel | None = Field(...)
    interface: OneLineStr | None = Field(...)
    forwarding: ExternalConnectorForwarding = Field(
        description="""
            External connector bridge forwarding mode.
            * `BRIDGE` - forwards to a member L2 interface (physical, vlan, etc.)
            * `NAT` - forwards using the controller host's routing tables with NAT.
            * `OFF` - isolated private network for labs on the same CML instance.
        """,
        examples=[ExternalConnectorForwarding.NAT],
    )
    mtu: int = Field(default=None, description="MTU on the bridge device.")
    exists: bool = Field(
        default=None, description="The device exists on the controller host."
    )
    enabled: bool = Field(
        default=None, description="The device is enabled for forwarding."
    )
    stp: bool = Field(
        default=None,
        description="The connector bridge participates in the Spanning Tree Protocol.",
    )
    ip_networks: list[IPNetwork] | None = Field(
        default=None, description="Assigned IP networks to the bridge device."
    )


class ExternalConnector(ExternalConnectorConfig, extra="forbid"):
    """
    External connector target device (bridge) configuration and state.
    """

    id: UUID4Type = Field(
        ..., description="The external connector's unique identifier."
    )
    label: ExternalConnectorLabel = Field(...)
    device_name: ExternalConnectorDeviceName = Field(
        default=None,
        description="The (bridge) interface name on the controller host "
        "used for outbound traffic.",
    )
    allowed: bool = Field(
        default=None,
        description=(
            "If true, the calling user is allowed to start external connector nodes "
            "which are configured to use this external connector bridge. "
            "Users may be limited by the resource pool settings imposed on them."
        ),
    )
    operational: ExternalConnectorState = Field(
        default=None, description="The operational state of the external connector."
    )
    protected: bool = Field(
        default=None,
        description="L2 protection filtering is enabled for the network segment.",
    )
    snooped: bool = Field(
        default=None,
        description="IP snooping service is enabled for the network segment.",
    )
    tags: TagArray = Field(
        default=None, description="Assigned tags denoting the purpose of the connector."
    )


class ExternalConnectorsSync(BaseModel):
    """Object with parameters for external connector sync."""

    push_configured_state: bool = Field(
        default=True,
        description="""
      If true, the (default-if-newly-detected) connector configuration is
      pushed into the controller host system; this means all bridges will
      be set to snooped, and L2 bridges will be protected.
      If false, the host state is preserved and reported in the response.
    """,
    )


ComputeStateField = Annotated[
    ComputeState,
    Field(
        description="""
    Compute host administrative admission state.
    * `UNREGISTERED` - host shall be disconnected by controller before removal.
    * `REGISTERED` - host has been registered (will be switched ready immediately).
    * `ONLINE` - host is part of cluster but does not allow to start nodes.
    * `READY` - host is part of cluster and allowed to start nodes.
    """,
        examples=[ComputeState.READY],
    ),
]


class ComputeHostConfig(BaseModel, extra="forbid"):
    """Compute host configurable attributes"""

    admission_state: ComputeStateField


class NodeCountsBase(BaseModel):
    total_nodes: int | None = Field(
        default=None, description="The total number of nodes."
    )
    total_orphans: int | None = Field(
        default=None, description="The total number of orphaned nodes."
    )
    running_nodes: int | None = Field(
        default=None, description="The total number of running nodes."
    )
    running_orphans: int | None = Field(
        default=None, description="The total number of running orphaned nodes."
    )


class NodeCounts(NodeCountsBase, extra="forbid"):
    pass


class ComputeHostBase(BaseModel, extra="forbid"):
    """
    Information about administrative state of a compute host.
    """

    id: UUID4Type = Field(..., description="The compute host's unique identifier.")
    server_address: OneLineStr = Field(
        ..., description="Host address on the internal cluster network."
    )
    hostname: Hostname = Field(..., description="The compute host's unique hostname.")
    is_simulator: bool = Field(
        ..., description="Host is used for virtual machine nodes."
    )
    is_connector: bool = Field(
        ...,
        description="Host is used for external connector and unmanaged switch nodes.",
    )
    admission_state: ComputeStateField
    node_counts: NodeCounts = Field(
        ..., description="Count of nodes and orphans deployed and running on the host."
    )
    is_connected: bool = Field(
        ..., description="Host is communicating with the controller."
    )
    is_synced: bool = Field(
        ..., description="Host state is synchronized with the controller."
    )


class SystemNoticeLevel(StrEnum):
    INFO = "INFO"
    SUCCESS = "SUCCESS"
    WARNING = "WARNING"
    ERROR = "ERROR"


SystemNoticeLevel = Annotated[
    SystemNoticeLevel,
    Field(
        description="""
    System notice importance level.
    * `INFO` - informative neutral notice.
    * `SUCCESS` - notice reporting a successful outcome.
    * `WARNING` - notice warning about potential issues or actions to take.
    * `ERROR` - notice reporting a negative outcome or required actions.
    """,
        examples=[SystemNoticeLevel.WARNING],
    ),
]

SystemNoticeLabel = Annotated[
    Label, Field(description="Short label or heading of the notice.")
]

SystemNoticeContent = Annotated[
    MultiLineStr, Field(max_length=8192, description="Content of the notice message.")
]

SystemNoticeEnabled = Annotated[
    bool, Field(description="Notice is enabled and actively shown to users.")
]


SystemNoticeAcknowledgements = Annotated[
    dict[UUID4Type, bool],
    Field(
        description="User ID and his acknowledgements status about the notice.",
        examples=[
            {"90f84e38-a71c-4d57-8d90-00fa8a197385": True},
            {"90f84e38-a71c-4d57-8d90-00fa8a197386": False},
        ],
    ),
]


class SystemNoticeBase(BaseModel):
    """
    Basic information about an administrative notice to users.
    """

    level: SystemNoticeLevel = Field(default=SystemNoticeLevel.INFO)
    label: SystemNoticeLabel = Field(default=None)
    content: SystemNoticeContent = Field(default=None)
    enabled: SystemNoticeEnabled = Field(default=None)


class SystemNoticeCreate(SystemNoticeBase, extra="forbid"):
    """
    Attributes of a new administrative notice to users.
    """

    groups: UUID4ArrayType = Field(
        default=None, description="List of group IDs associated to the created notice."
    )
    level: SystemNoticeLevel = Field(...)
    label: SystemNoticeLabel = Field(...)
    content: SystemNoticeContent = Field(default="")
    enabled: SystemNoticeEnabled = Field(default=False)


class SystemNoticeAcknowledgementUpdate(BaseModel, extra="forbid"):
    """
    Update an administrative notice's acknowledgement state for some users.
    """

    acknowledged: SystemNoticeAcknowledgements = Field(
        ..., description="Users and their new acknowledgement states."
    )


class SystemNoticeActivated(BaseModel, extra="forbid"):
    """
    Model representing the activation timestamp of a system notice.
    """

    activated: datetime | None = Field(
        default=None, description="Timestamp when the notice was enabled"
    )


class SystemNoticeUpdate(SystemNoticeBase, extra="forbid"):
    """
    Administrative notice update attributes.
    """

    add_groups: UUID4ArrayType = Field(
        default=None, description="List of group IDs to associate with the notice."
    )
    del_groups: UUID4ArrayType = Field(
        default=None, description="List of group IDs to disassociate from the notice."
    )


class SystemNoticeResponse(SystemNoticeBase, SystemNoticeActivated, extra="forbid"):
    """
    Information about an administrative notice to users.
    """

    id: UUID4Type = Field(..., description="The notice's unique identifier.")
    level: SystemNoticeLevel = Field(...)
    label: SystemNoticeLabel = Field(...)
    content: SystemNoticeContent = Field(...)
    enabled: SystemNoticeEnabled = Field(...)

    acknowledged: SystemNoticeAcknowledgements = Field(
        default=None,
        description="Users which receive this notice and their acknowledgement status.",
    )
    groups: UUID4ArrayType = Field(
        default_factory=list,
        description="List of group IDs associated with the notice.",
    )


class MaintenanceModeBase(BaseModel):
    """
    Common maintenance mode configuration attributes.
    """

    maintenance_mode: bool = Field(
        default=None,
        description="Enable maintenance mode, e.g. to disallow non-admin access.",
        examples=[True],
    )
    notice: UUID4Type | None = Field(
        default=None,
        description="Maintenance login screen system notice's unique identifier.",
    )


class MaintenanceModeUpdate(MaintenanceModeBase, extra="forbid"):
    """
    Object describing the desired state of the maintenance mode.
    """

    pass


class MaintenanceMode(MaintenanceModeBase, extra="forbid"):
    """
    Maintenance mode state.
    """

    resolved_notice: SystemNoticeResponse | None = Field(
        default=None, description="Configured maintenance system notice."
    )


class MemoryStats(BaseModel, extra="forbid"):
    used: int = Field(..., description="Amount of memory used.")
    free: int = Field(..., description="Amount of memory free.")
    total: int = Field(..., description="Total memory available.")


class DiskStats(BaseModel, extra="forbid"):
    used: int = Field(..., description="Amount of disk space used.")
    free: int = Field(..., description="Amount of disk space free.")
    total: int = Field(..., description="Total disk space available.")


class BasicCpuStats(BaseModel):
    count: int = Field(default=0, ge=0)
    percent: float = Field(default=0.0, ge=0, le=100)


class CpuStats(BasicCpuStats, extra="forbid"):
    pass


class BasicComputeHostStats(BaseModel):
    """
    The system statistics for a particular compute host.
    """

    cpu: CpuStats = Field(
        ..., description="CPU statistics that shows number of cpus and load percent"
    )
    memory: MemoryStats = Field(
        ..., description="Memory statistics of the compute host."
    )
    disk: DiskStats = Field(..., description="Disk statistics of the compute host.")


class ComputeHostStats(BasicComputeHostStats, extra="forbid"):
    pass


class SystemInformation(BaseModel, extra="forbid"):
    """
    System information details.
    """

    version: OneLineStr = Field(..., description="The CML release version.")
    ready: bool = Field(
        ...,
        description="Indicate whether there is at least one compute capable of starting nodes.",
    )
    allow_ssh_pubkey_auth: bool = Field(
        ...,
        description="Flag indicating whether SSH-based console server authentication is enabled.",
    )
    oui: MACAddress = Field(
        ..., description="The OUI prefix used for all assigned interface MAC addresses."
    )
    timeout: Timeout
    features: list[OneLineStr] = Field(
        default_factory=list, description="Enabled features on this system."
    )


class DomInfo(NodeCountsBase, extra="forbid"):
    allocated_cpus: int = Field(..., description="The number of allocated CPUs.", ge=0)
    allocated_memory: int = Field(
        ..., description="The number of allocated memory.", ge=0
    )


class CpuHealthStats(BasicCpuStats, extra="forbid"):
    model: OneLineStr = Field(..., description="The CPU model name.")
    hyperthreading: bool = Field(
        ..., description="Indicates if hyperthreading is enabled."
    )
    predicted: int = Field(..., description="The number of predicted CPUs.", ge=0)
    load: list[float] = Field(..., description="The CPU load (last few entries).")


class ComputeHostStatsWithDomInfo(BasicComputeHostStats, extra="forbid"):
    cpu: CpuHealthStats = Field(...)
    dominfo: DomInfo = Field(...)


class ComputeHostWithStats(BaseModel, extra="forbid"):
    """
    Combines compute host statistics with additional details.
    """

    hostname: Hostname = Field(..., description="The hostname of the compute host.")
    is_controller: bool = Field(
        ..., description="Indicates if the host is a controller."
    )
    stats: ComputeHostStatsWithDomInfo = Field(
        ..., description="The compute host statistics."
    )


class ControllerDiskStats(BaseModel, extra="forbid"):
    disk: DiskStats


class SystemStats(BaseModel, extra="forbid"):
    """
    The system information for all compute hosts.
    """

    computes: dict[UUID4Type, ComputeHostWithStats] = Field(
        default=None,
        description="Individual compute hosts with their respective statistics.",
    )
    all: ComputeHostStats = Field(
        default=None,
        description="Controller host with statistics totals for all computes.",
    )
    controller: ControllerDiskStats = Field(
        default=None, description="Controller disk usage statistics."
    )


class ComputeHealth(BaseModel, extra="forbid"):
    kvm_vmx_enabled: bool | None = Field(
        ..., description="System supports running KVM virtual machines"
    )
    enough_cpus: bool | None = Field(..., description="Host has at least 4 CPUs")
    lld_connected: bool = Field(..., description="Node handling service is connected")
    lld_synced: bool | None = Field(..., description="Node and link states are in sync")
    libvirt: bool | None = Field(..., description="Libvirt VM service is ready")
    fabric: bool | None = Field(..., description="Link fabric service is ready")
    device_mux: bool | None = Field(..., description="Console service is ready")
    docker_shim: bool | None = Field(..., description="Container service is ready")
    # Set to None for CML 2.9.
    cpu_overload: bool | None = Field(default=None, description="CPU overload prevents node starts")
    # Set to None for CML 2.9.
    memory_overload: bool | None = Field(default=None, description="RAM overload prevents node starts")
    # Set to None for CML 2.9.
    disk_overload: bool | None = Field(default=None, description="Disk overload prevents node starts")
    refplat_images_available: bool | None = Field(
        ..., description="Images stored on controller are accessible on this compute"
    )
    valid: bool | None = Field(..., description="The compute host is in a valid state")
    # Reported by CML 2.11 and later; absent on older controllers.
    status: str | None = Field(default=None, description="Overall health status of the compute host")
    missing_nodes_count: int | None = Field(default=None, description="Nodes expected on this compute but not found")
    orphaned_nodes_count: int | None = Field(default=None, description="Nodes found on this compute that CML does not know")
    is_controller: bool = Field(..., description="This host is the controller")
    admission_state: ComputeState = Field(...)
    hostname: Hostname = Field(...)


class ControllerHealth(BaseModel, extra="forbid"):
    core_connected: bool | None = Field(..., description="Core service is connected")
    # Set these next three fields to None for CML 2.9, as they are not currently reported by the controller.
    airhandler: bool | None = Field(default=None, description="Wireless link service is ready")
    dispatcher: bool | None = Field(default=None, description="Console/PCAP service is ready")
    ipsnooper: bool | None = Field(default=None, description="Layer3 address service is ready")
    pcapdemux: bool | None = Field(default=None, description="PCAP analyzer service is ready")
    nodes_loaded: bool = Field(..., description="Node definitions have been loaded")
    images_loaded: bool = Field(..., description="Image definitions have been loaded")
    valid: bool = Field(..., description="The controller is in a valid state.")


class SystemHealth(BaseModel, extra="forbid"):
    valid: bool | None = Field(..., description="Indicates if the system is healthy.")
    # Reported by CML 2.11 and later; absent on older controllers.
    status: str | None = Field(default=None, description="Overall health status of the system")
    computes: dict[UUID4Type, ComputeHealth] = Field(
        ..., description="Compute hosts health statistics."
    )
    is_licensed: bool | None = Field(
        ..., description="Indicates if the system is licensed."
    )
    is_enterprise: bool = Field(
        ..., description="Indicates if the system is enterprise."
    )
    controller: ControllerHealth = Field(
        ..., description="Controller health statistics."
    )


MaintenanceModeUpdateBody = Annotated[
    MaintenanceModeUpdate,
    Body(
        description="The request body is a JSON object describing the desired state "
        "of the maintenance mode."
    ),
]

ComputeHostUpdateBody = Annotated[
    ComputeHostConfig, Body(description="Set administrative state of a compute host.")
]

ExternalConnectorUpdateBody = Annotated[
    ExternalConnectorUpdate,
    Body(description="Set configuration of an external connector."),
]

ExternalConnectorsSyncBody = Annotated[
    ExternalConnectorsSync,
    Body(description="Set parameters for external connector sync."),
]

SystemNoticeCreateBody = Annotated[
    SystemNoticeCreate, Body(description="Create a system notice.")
]

SystemNoticeUpdateBody = Annotated[
    SystemNoticeUpdate | SystemNoticeAcknowledgementUpdate,
    Body(description="Set attributes or acknowledgements of a system notice."),
]

ExternalConnectorResponse = Annotated[
    ExternalConnector, Field(description="External connector configuration and state.")
]


class DefinitionReport(BaseModel, extra="forbid"):
    unchanged: list[DefinitionID] = Field(
        default_factory=list, description="List of unchanged definitions."
    )
    updated: list[DefinitionID] = Field(
        default_factory=list, description="List of updated definitions."
    )
    new: list[DefinitionID] = Field(
        default_factory=list, description="List of new definitions."
    )
    removed: list[DefinitionID] = Field(
        default_factory=list, description="List of removed definitions."
    )
    failed: list[MultiLineStr] = Field(
        default_factory=list, description="List of error messages."
    )


class DefinitionReportResponse(BaseModel, extra="forbid"):
    node_definitions: DefinitionReport = Field(
        default_factory=DefinitionReport, description="Node definitions reload report."
    )
    image_definitions: DefinitionReport = Field(
        default_factory=DefinitionReport, description="Image definitions reload report."
    )
