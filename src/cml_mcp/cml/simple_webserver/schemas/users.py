#
# This file is part of VIRL 2
# Copyright (c) 2019-2026, Cisco Systems, Inc.
# All rights reserved.
#
from typing import Annotated

from fastapi import Body
from pydantic import BaseModel, Field, field_validator

from simple_common.schemas.api_versioning import CMLVersion
from simple_common.schemas.enums import AuthSource, OptInStatus
from simple_common.schemas.types import OneLineStr, UUID4Type
from simple_webserver.schemas.common import (
    BaseDBModel,
    DirectoryDn,
    GenericDescription,
    Password,
    UserFullName,
    UserName,
    UUID4ArrayType,
)
from simple_webserver.schemas.labs import LabUserAssociation

ADMIN_RIGHTS_DESCRIPTION = "Whether user has administrative rights or not."

NewPassword = Annotated[
    Password, Field(..., description="The new password for the user.")
]


class PasswordChange(BaseModel, extra="forbid"):
    """
    Data required for a password change. Both are required when changing your own
    password. The old password is optional and ignored if entered when resetting a
    password of a different user.
    """

    new_password: NewPassword = Field(...)
    old_password: Password = Field(default=None)


SshPubkey = Annotated[
    OneLineStr,
    Field(
        description="""
            The content of an OpenSSH public/authorized key, settable only if console
            server authentication is enabled by global configuration. Clear with empty
            string.
        """,
        pattern=(
            r"^([a-zA-Z0-9-]{1,30} [a-zA-Z0-9+/]{1,4096}={0,2}(?: [a-zA-Z0-9@.+_-]{0,64})?"
            r")?$"
        ),
        examples=["ssh-ecdsa-sha2-nistp256 AAAAE...tCyk44= user@cml"],
    ),
]


class UserBase(BaseModel):
    """This object holds information about a user."""

    username: UserName = Field(default=None)
    fullname: UserFullName = Field(default=None)
    description: GenericDescription = Field(
        default=None,
        description="Additional, textual free-form detail of the user.",
        examples=["Rules the network simulation world, location: unknown"],
    )
    email: OneLineStr = Field(
        default=None,
        description="The optional e-mail address of the user.",
        examples=["johndoe@cisco.com"],
        max_length=128,
    )
    admin: bool = Field(
        default=None,
        description=ADMIN_RIGHTS_DESCRIPTION,
        examples=[True],
    )
    groups: UUID4ArrayType = Field(
        default=None,
        description="User groups. Associate the user with this list of group IDs.",
    )
    associations: list[LabUserAssociation] = Field(
        default=None, description="Array of lab/user associations."
    )
    resource_pool: UUID4Type | None = Field(
        default=None,
        description="Limit node launches by this user to the given resource pool.",
    )
    opt_in: OptInStatus = Field(
        default=OptInStatus.UNSET,
        description="Telemetry opt-in state for user.",
        examples=[status.value for status in OptInStatus],
    )

    @field_validator("opt_in", mode="before")
    @classmethod
    def _coerce_opt_in(cls, v):
        """CML 2.9 returns a boolean."""
        if v is None:
            return OptInStatus.UNSET
        if isinstance(v, bool):
            return OptInStatus.ACCEPTED if v else OptInStatus.DECLINED

        return v
    tour_version: OneLineStr = Field(
        default=None,
        description="""
            The newest version of the introduction tour that the user has seen.
        """,
        examples=["2.7.0"],
        max_length=128,
    )


class UserUpdate(UserBase, extra="forbid"):
    """The user's data."""

    password: PasswordChange = Field(default=None)
    pubkey: SshPubkey = Field(default=None)


class UserCreate(UserBase, extra="forbid"):
    username: UserName = Field(...)
    password: NewPassword = Field(...)
    pubkey: SshPubkey = Field(default=None)


class UserResponse(BaseDBModel, UserBase, extra="forbid"):
    """User info"""

    directory_dn: DirectoryDn = Field(...)
    labs: UUID4ArrayType = Field(default=None, description="Labs owned by the user.")
    pubkey_info: OneLineStr | None = Field(
        default=None,
        description="""
            The size, SHA256 fingerprint, description and algorithm of a SSH public key
            that can be used with the terminal server, or null if this is disabled.
            example: "256 SHA256:dt3shBgmasotkuBr8F6RQO2HwDOdlOQvFujVyq96O9o user@cml
            (ECDSA)
        """,
        examples=[""],
        max_length=512,
    )
    username: UserName | None = Field(default=None)
    fullname: UserFullName | None = Field(default=None)
    description: GenericDescription | None = Field(
        default=None,
        description="Additional, textual free-form detail of the user.",
        examples=["Rules the network simulation world, location: unknown"],
    )
    email: OneLineStr | None = Field(
        default=None,
        description="The optional e-mail address of the user.",
        examples=["johndoe@cisco.com"],
        max_length=128,
    )
    admin: bool | None = Field(
        default=None,
        description=ADMIN_RIGHTS_DESCRIPTION,
        examples=[True],
    )
    groups: UUID4ArrayType | None = Field(
        default=None,
        description="User groups. Associate the user with this list of group IDs.",
    )
    associations: list[LabUserAssociation] = Field(
        default=None, description="Array of lab/user associations."
    )
    resource_pool: UUID4Type | None = Field(
        default=None,
        description="Limit node launches by this user to the given resource pool.",
    )
    opt_in: OptInStatus = Field(
        default=OptInStatus.UNSET,
        description="Telemetry opt-in state for user.",
        examples=[status.value for status in OptInStatus],
    )
    tour_version: OneLineStr | None = Field(
        default=None,
        description="""
            The newest version of the introduction tour that the user has seen.
        """,
        examples=["2.7.0"],
        max_length=128,
    )
    auth_source: AuthSource = Field(
        default=AuthSource.LOCAL,
        description="Source used to authenticate this user account.",
        json_schema_extra=CMLVersion.V2_11.introduced(),
    )
    last_login: OneLineStr | None = Field(
        default=None,
        description="Timestamp of the user's last successful login.",
        json_schema_extra=CMLVersion.V2_11.introduced(),
    )


class UserBriefResponse(BaseModel, extra="forbid"):
    id: UUID4Type = Field(...)
    username: UserName = Field(...)
    admin: bool = Field(
        ...,
        description=ADMIN_RIGHTS_DESCRIPTION,
        examples=[True],
    )
