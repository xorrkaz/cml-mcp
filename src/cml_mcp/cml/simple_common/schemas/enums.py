#
# This file is part of VIRL 2
# Copyright (c) 2019-2026, Cisco Systems, Inc.
# All rights reserved.
#
from __future__ import annotations

from enum import StrEnum, auto

from simple_common.schemas.constants import SUPPORTED_IMAGE_FORMATS


class ConfigRowName(StrEnum):
    SYSTEM = "system"
    LDAP = "ldap"
    RADIUS = "radius"
    AUTOSTART = "autostart"
    OIDC = "oidc"
    OAUTH2 = "oauth2"
    SAML = "saml"


class AuthMethod(StrEnum):
    LOCAL = auto()
    LDAP = auto()
    RADIUS = auto()
    OIDC = auto()
    OAUTH2 = auto()
    SAML = auto()


class AuthSource(StrEnum):
    LOCAL = auto()
    LDAP = auto()
    RADIUS = auto()
    OIDC = auto()
    SAML = auto()
    OAUTH2 = auto()


class TokenType(StrEnum):
    SESSION = auto()
    API = auto()


class BootEventType(StrEnum):
    MONITOR = "MONITOR"
    BOOTED = "BOOTED"


class BorderStyle(StrEnum):
    SOLID = "solid"
    DOTTED = "dotted"
    DASHED = "dashed"


_LEGACY_BORDER_STYLE_WIRE: dict[str, str] = {
    "": BorderStyle.SOLID.value,
    "2,2": BorderStyle.DOTTED.value,
    "4,2": BorderStyle.DASHED.value,
}


def migrate_legacy_border_style(value: object) -> str:
    """Convert canvas dash-pattern wire values to solid/dotted/dashed."""
    wire = "" if value is None else str(value)
    if wire in BorderStyle._value2member_map_:
        return wire
    return _LEGACY_BORDER_STYLE_WIRE.get(wire, wire)


def migrate_topology_border_styles(topology: dict) -> None:
    """Rewrite annotation and smart-annotation border_style values in place."""
    for key in ("annotations", "smart_annotations"):
        items = topology.get(key)
        if not isinstance(items, list):
            continue
        for item in items:
            if isinstance(item, dict) and "border_style" in item:
                item["border_style"] = migrate_legacy_border_style(item["border_style"])


class ComputeState(StrEnum):
    UNREGISTERED = "UNREGISTERED"
    REGISTERED = "REGISTERED"
    ONLINE = "ONLINE"
    READY = "READY"

    @property
    def can_connect(self) -> bool:
        return self is ComputeState.ONLINE or self is ComputeState.READY

    @property
    def can_launch(self) -> bool:
        return self is ComputeState.READY

    @property
    def is_initial(self) -> bool:
        return self is ComputeState.REGISTERED or self is ComputeState.READY


class SystemHealthStatus(StrEnum):
    OK = "ok"
    WARNING = "warning"
    ERROR = "error"
    UNKNOWN = "unknown"


class ConfigurationMediaType(StrEnum):
    ISO = auto()
    FAT = auto()
    RAW = auto()
    EXT4 = auto()


class DefaultPermissions:
    LAB_VIEW = "lab_view"
    LAB_EXEC = "lab_exec"
    LAB_EDIT = "lab_edit"
    LAB_ADMIN = "lab_admin"
    FULL_PERMISSIONS = (LAB_ADMIN, LAB_EXEC, LAB_EDIT, LAB_VIEW)
    VIEW_PERMISSIONS = (LAB_VIEW,)
    FULL_PERMISSION_SET = frozenset(FULL_PERMISSIONS)


class DomainDriver(StrEnum):
    KVM = auto()
    NONE = auto()  # use for external connector
    IOL = auto()
    DOCKER = auto()
    UMS = auto()

    @property
    def is_simulated(self) -> bool:
        return self is not DomainDriver.NONE and self is not DomainDriver.UMS

    @property
    def is_iol(self) -> bool:
        return self is DomainDriver.IOL

    @property
    def is_iol_or_docker(self) -> bool:
        return self is DomainDriver.IOL or self is DomainDriver.DOCKER

    @property
    def is_kvm_or_docker(self) -> bool:
        return self is DomainDriver.KVM or self is DomainDriver.DOCKER

    @property
    def max_disks(self) -> int:
        if not self.is_simulated:
            return 0
        if self is DomainDriver.KVM:
            return 4
        return 1

    @property
    def image_formats(self) -> list[str]:
        if not self.is_simulated:
            return []
        if self is DomainDriver.KVM:
            return SUPPORTED_IMAGE_FORMATS[:2]
        return SUPPORTED_IMAGE_FORMATS[2:]

    @property
    def serial_port_limit(self) -> int:
        if not self.is_simulated:
            return 0
        if self is DomainDriver.KVM:
            return 4
        return 2


class FSMState(StrEnum):
    pass


class LinkState(FSMState):
    DEFINED_ON_CORE = "DEFINED_ON_CORE"
    STOPPED = "STOPPED"
    STARTED = "STARTED"


class InterfaceState(FSMState):
    DEFINED_ON_CORE = "DEFINED_ON_CORE"
    STOPPED = "STOPPED"
    STARTED = "STARTED"


class LabEventType(StrEnum):
    ADD = "CREATED"
    REMOVE = "DELETED"
    CHANGE = "MODIFIED"
    STATE_CHANGED = "state"


class UserEventType(StrEnum):
    ADD = "CREATED"
    CHANGE = "MODIFIED"
    REMOVE = "DELETED"


class GroupEventType(StrEnum):
    ADD = "CREATED"
    CHANGE = "MODIFIED"
    REMOVE = "DELETED"


class LabEventElementType(StrEnum):
    LAB = "Lab"
    NODE = "Node"
    LINK = "Link"
    INTERFACE = "Interface"
    ANNOTATION = "Annotation"
    CONNECTOR_MAPPING = "ConnectorMapping"
    SMART_ANNOTATION = "SmartAnnotation"


class OptInStatus(StrEnum):
    ACCEPTED = auto()
    DECLINED = auto()
    UNSET = auto()


class TelemetryEventCategory(StrEnum):
    START_LAB = auto()
    STOP_LAB = auto()
    QUEUE_NODE = auto()
    STOP_NODE = auto()
    START_NODE = auto()
    BOOT_NODE = auto()
    WIPE_NODE = auto()
    PACKET_CAPTURE = auto()
    LICENSE_INFO = auto()
    MAINTENANCE_STATE_CHANGE = auto()
    NOTICE_STATE_CHANGE = auto()
    RUNNING_NODES = auto()
    RESOURCE_POOL = auto()
    USER_ACTIVITY = auto()
    USER_GROUP = auto()
    SYSTEM_STATS = auto()
    # System telemetry events
    BLKINFO = auto()
    VMWARE = auto()
    DMIINFO = auto()
    CPUINFO = auto()
    MEMINFO = auto()
    HYPERVISOR = auto()
    IMPORT_LAB = auto()
    EXPORT_LAB = auto()
    AAA_INFO = auto()
    LAB_AUTOSTART = auto()


_LAB_TELEMETRY_MAP: dict[str, TelemetryEventCategory] = {
    "STARTED": TelemetryEventCategory.START_LAB,
    "STOPPED": TelemetryEventCategory.STOP_LAB,
}


class LabState(FSMState):
    DEFINED_ON_CORE = "DEFINED_ON_CORE"
    STOPPED = "STOPPED"
    STARTED = "STARTED"

    @property
    def telemetry_category(self) -> TelemetryEventCategory | None:
        return _LAB_TELEMETRY_MAP.get(self)


_NODE_TELEMETRY_MAP: dict[str, TelemetryEventCategory] = {
    "QUEUED": TelemetryEventCategory.QUEUE_NODE,
    "STARTED": TelemetryEventCategory.START_NODE,
    "STOPPED": TelemetryEventCategory.STOP_NODE,
    "BOOTED": TelemetryEventCategory.BOOT_NODE,
    "DEFINED_ON_CORE": TelemetryEventCategory.WIPE_NODE,
}


class NodeState(FSMState):
    DEFINED_ON_CORE = "DEFINED_ON_CORE"
    STOPPED = "STOPPED"
    STARTING = "STARTING"
    STARTED = "STARTED"
    QUEUED = "QUEUED"
    BOOTED = "BOOTED"
    DISCONNECTED = "DISCONNECTED"

    @property
    def telemetry_category(self) -> TelemetryEventCategory | None:
        return _NODE_TELEMETRY_MAP.get(self)

    @property
    def is_started(self) -> bool:
        return self is NodeState.BOOTED or self is NodeState.STARTED

    @property
    def is_starting(self) -> bool:
        return (
            self is NodeState.BOOTED
            or self is NodeState.QUEUED
            or self is NodeState.STARTING
            or self is NodeState.STARTED
        )
