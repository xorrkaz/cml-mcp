#
# This file is part of VIRL 2
# Copyright (c) 2019-2026, Cisco Systems, Inc.
# All rights reserved.
#
from datetime import UTC, datetime
from enum import StrEnum, auto
from typing import Annotated

from pydantic import (
    AfterValidator,
    BaseModel,
    BeforeValidator,
    Field,
    RootModel,
    field_serializer,
)

from simple_common.schemas.enums import (
    BorderStyle,
    DefaultPermissions,
    InterfaceState,
    LabState,
    LinkState,
    NodeState,
    migrate_legacy_border_style,
)
from simple_common.schemas.types import MultiLineStr, OneLineStr, UUID4Type

LINT_REG = r"[\da-z-]{1,15}"

IPV4_REG = r"(\d{1,3}.){3}\d{1,3}"
IPV6_REG = r"[\da-fA-F:]{3,39}" + f"(%{LINT_REG})?"
IP_REG = rf"^({IPV4_REG}|{IPV6_REG})$"
HOSTNAME_REG = r"[a-zA-Z\d.-]{1,64}"
PORT_REG = r"\d{1,5}"
HOST_REG = rf"^{HOSTNAME_REG}$"
DOMAIN_REG = rf"{IPV4_REG}|\[{IPV6_REG}\]|{HOSTNAME_REG}"
ORIGIN_REG = rf"https?://({DOMAIN_REG})(:{PORT_REG})?"
HTTP_URL_REG = rf"^{ORIGIN_REG}(/[a-zA-Z0-9_.-]+)+$"
IPNETWORK_REG = rf"^({IPV4_REG}|{IPV6_REG})" + r"/\d{1,3}$"
LINT_FULL_REG = rf"^{LINT_REG}$"


def _remove_duplicates(lst: list) -> list:
    # list elements must be hashable
    return list(set(lst))


FilePath = Annotated[
    OneLineStr,
    Field(
        min_length=1,
        max_length=255,
        pattern=r"^[^.!@#%^&*();$\n\r\t/\\][^!@#%^&*();$\n\r\t/\\]{0,254}$",
    ),
]

UUID4ArrayType = Annotated[
    list[UUID4Type],
    Field(
        examples=[
            [
                "90f84e38-a71c-4d57-8d90-00fa8a197385",
                "60f84e39-ffff-4d99-8a78-00fa8aaf5666",
            ]
        ],
    ),
]


GenericDescription = Annotated[MultiLineStr, Field(max_length=4096)]

NullableGenericDescription = Annotated[MultiLineStr | None, Field(max_length=4096)]

UserName = Annotated[
    OneLineStr,
    Field(
        description="The name of the user.",
        examples=["admin"],
        min_length=1,
        max_length=32,
    ),
]

Password = Annotated[
    OneLineStr,
    Field(
        description="The password of the user.",
        examples=["super-secret"],
    ),
]


UserFullName = Annotated[
    OneLineStr,
    Field(
        description="The full name of the user.",
        examples=["Dr. Super User"],
        max_length=128,
    ),
]

GroupName = Annotated[
    OneLineStr,
    Field(
        description="The full name of the group.",
        examples=["CCNA Study Group Class of 21"],
        min_length=1,
        max_length=64,
    ),
]

IPAddress = Annotated[
    OneLineStr,
    Field(
        pattern=IP_REG,
        description="An IPv4 or IPv6 host address.",
        examples=["192.168.127.12", "::1/128"],  # NOSONAR
    ),
]

IPv4Address = Annotated[
    OneLineStr,
    Field(
        pattern=IPV4_REG,
        description="An IPv4 host address.",
    ),
]

IPv6Address = Annotated[
    OneLineStr,
    Field(
        pattern=IPV6_REG,
        description="An IPv6 host address.",
    ),
]

IPNetwork = Annotated[
    OneLineStr,
    Field(
        pattern=IPNETWORK_REG,
        description="An IPv4 or IPv6 network prefix.",
    ),
]

MACAddress = Annotated[
    OneLineStr | None,
    Field(
        pattern=r"^[a-fA-F\d]{2}(:[a-fA-F\d]{2}){5}$",
        description="MAC address in Linux format.",
        examples=["00:11:22:33:44:55"],
    ),
]

Hostname = Annotated[
    OneLineStr,
    Field(
        pattern=HOST_REG,
        description="A Linux hostname (not FQDN).",
    ),
]

LinuxInterfaceName = Annotated[
    OneLineStr,
    Field(
        pattern=LINT_FULL_REG,
        description="Interface name or number in a Linux host.",
    ),
]


class Permission(StrEnum):
    LAB_ADMIN = DefaultPermissions.LAB_ADMIN
    LAB_EDIT = DefaultPermissions.LAB_EDIT
    LAB_EXEC = DefaultPermissions.LAB_EXEC
    LAB_VIEW = DefaultPermissions.LAB_VIEW


Permissions = Annotated[
    list[Permission],
    Field(
        ...,
        description="Permission array.",
        examples=[[Permission.LAB_ADMIN, Permission.LAB_EXEC]],
    ),
    AfterValidator(_remove_duplicates),
]

EffectivePermissions = Annotated[
    Permissions,
    Field(
        description="Effective permissions for the current user.",
    ),
]


def normalize_border_style(value: str) -> BorderStyle:
    return BorderStyle(value)


def canonical_border_style(value: str) -> str:
    return normalize_border_style(value).value


BORDER_STYLE_CHANGED = (
    'Values are "solid", "dotted", and "dashed" (replacing "", "2,2", and "4,2").'
)


def _coerce_border_style(value: str | BorderStyle) -> BorderStyle:
    if isinstance(value, BorderStyle):
        return value
    return normalize_border_style(migrate_legacy_border_style(value))


BorderStyleField = Annotated[
    BorderStyle,
    BeforeValidator(_coerce_border_style),
]


COLOR_EXAMPLES = ["#FF00FF", "rgba(255, 0, 0, 0.5)", "lightgoldenrodyellow"]
COLOR_EXAMPLES_STR = f"(e.g.,`{'` or `'.join(COLOR_EXAMPLES)}`)"

AnnotationColor = Annotated[
    OneLineStr, Field(min_length=0, max_length=32, examples=COLOR_EXAMPLES)
]


DateTimeString = Annotated[
    datetime,
    Field(
        description="Datetime string in ISO8601 format.",
        examples=["2021-02-28T07:33:47+00:00"],
    ),
]

Label = Annotated[
    OneLineStr,
    Field(
        min_length=1,
        max_length=128,
        description="A label.",
        examples=["Any human-readable text"],
    ),
]


DefinitionID = Annotated[
    OneLineStr,
    Field(
        min_length=1,
        max_length=250,
        pattern=r"^[^.!@#%^&*();$\n\r\t/\\][^!@#%^&*();$\n\r\t/\\]{0,249}$",
        description="Name of the node or image definition (max 250 UTF-8 bytes).",
        examples=["server"],
    ),
]

DirectoryDn = Annotated[
    OneLineStr | None,
    Field(
        default=None,
        description="Distinguished name from LDAP or external auth identifier",
        examples=["CN=John Doe,CN=users,DC=corp,DC=com", "RADIUS"],
        max_length=255,
    ),
]

Tag = Annotated[OneLineStr, Field(max_length=64, description="A tag.")]

TagArray = Annotated[list[Tag], Field(description="Array of string tags.")]

Coordinate = Annotated[int, Field(description="A coordinate.", ge=-15000, le=15000)]

PinnedComputeID = Annotated[
    UUID4Type | None,
    Field(
        description="The ID of the compute host where this node is to be exclusively deployed."
    ),
]


LabStateModel = Annotated[LabState, Field(description="The state of the lab.")]
NodeStateModel = Annotated[NodeState, Field(description="The state of the node.")]
LinkStateModel = Annotated[LinkState, Field(description="The state of the link.")]
InterfaceStateModel = Annotated[
    InterfaceState, Field(description="The state of the interface.")
]


# should be in sync with BaseDbMixin from simple core
class BaseDBModel(BaseModel):
    """Base class for all database based models."""

    id: UUID4Type = Field(...)
    created: DateTimeString = Field(
        ...,
        description="The create date of the object, a string in ISO8601 format.",
    )
    modified: DateTimeString = Field(
        ...,
        description="Last modification date of the object, a string in ISO8601 format.",
    )

    @field_serializer("created", "modified")
    def serialize_datetime(self, field: datetime) -> str:
        return field.astimezone(UTC).isoformat(timespec="seconds")


class DeviceNature(StrEnum):
    ROUTER = auto()
    SWITCH = auto()
    SERVER = auto()
    CLOUD = auto()
    HOST = auto()
    FIREWALL = auto()
    WIRELESS = auto()
    EXTERNAL_CONNECTOR = auto()


class DriverType(StrEnum):
    ASAV = auto()
    ALPINE = auto()
    CAT9K = auto()
    COREOS = auto()
    CSR1000V = auto()
    EXTERNAL_CONNECTOR = auto()
    IOL = auto()
    IOL_L2 = auto()
    IOSV = auto()
    IOSVL2 = auto()
    IOSXRV = auto()
    IOSXRV9000 = auto()
    LXC = auto()
    NXOSV = auto()
    NXOSV9000 = auto()
    PAGENT = auto()
    SERVER = auto()
    TREX = auto()
    UBUNTU = auto()
    UNMANAGED_SWITCH = auto()
    WAN_EMULATOR = auto()


PyAtsToken = Annotated[
    OneLineStr | None,
    Field(
        description="The device platform/model token as defined by pyATS / Unicon.",
        min_length=1,
        max_length=32,
        examples=["asav", "iosv", "cat8k", "iosxrv9k", "n9k"],
    ),
]

PyAtsOs = Annotated[
    OneLineStr,
    Field(
        description="The operating system as defined by pyATS / Unicon.",
        min_length=1,
        max_length=32,
        examples=["asa", "ios", "iosxe", "iosxr", "nxos", "linux"],
    ),
]


PyAtsPassword = Annotated[
    OneLineStr | None,
    Field(
        default=None,
        description="Password to use with pyATS / Unicon",
        min_length=1,
        max_length=128,
    ),
]

PyAtsUsername = Annotated[
    OneLineStr | None,
    Field(
        default=None,
        description="Username to use with pyATS / Unicon",
        min_length=1,
        max_length=64,
    ),
]


class PyAtsCredentials(BaseModel, extra="forbid"):
    username: PyAtsUsername
    password: PyAtsPassword
    enable_password: PyAtsPassword


class StringDict(RootModel[dict[str, MultiLineStr]]):
    """A generic dictionary containing string keys and string values."""

    pass
