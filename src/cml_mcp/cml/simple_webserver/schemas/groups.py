#
# This file is part of VIRL 2
# Copyright (c) 2019-2026, Cisco Systems, Inc.
# All rights reserved.
#
from typing import Annotated

from fastapi import Path
from pydantic import BaseModel, ConfigDict, Field

from simple_common.schemas.types import OneLineStr, UUID4Type
from simple_webserver.schemas.common import (
    BaseDBModel,
    DirectoryDn,
    GenericDescription,
    GroupName,
    UUID4ArrayType,
)
from simple_webserver.schemas.labs import LabGroupAssociation

GroupIdPathParameter = Annotated[
    UUID4Type, Path(description="The unique ID of a group on this controller.")
]


GroupNamePathParameter = Annotated[
    OneLineStr,
    Path(
        description="The group name of a group on this controller.",
        examples=["CCNA Study Group Class of 21"],
        min_length=1,
        max_length=64,
    ),
]


class GroupBase(BaseModel):
    """Base class for group create/update."""

    description: GenericDescription = Field(
        default=None,
        description="Additional, textual free-form detail of the group.",
        examples=["CCNA study group"],
    )
    members: UUID4ArrayType = Field(
        default=[], description="Members of the group as a list of user IDs."
    )


class GroupCreateBase(GroupBase):
    """Information needed to create a group."""

    name: GroupName = Field(...)


class GroupUpdateBase(GroupBase):
    """Information needed to update a group."""

    name: GroupName = Field(default=None)


class GroupAssocNew(BaseModel):
    associations: list[LabGroupAssociation] = Field(
        default=None, description="Array of lab/group associations."
    )


class GroupCreate(GroupCreateBase, GroupAssocNew, extra="forbid"):
    model_config = ConfigDict(extra="forbid")


class GroupUpdate(GroupUpdateBase, GroupAssocNew, extra="forbid"):
    model_config = ConfigDict(extra="forbid")


class GroupResponse(BaseDBModel, GroupCreateBase, GroupAssocNew, extra="forbid"):
    """Information about a group."""

    model_config = ConfigDict(extra="forbid")

    directory_dn: DirectoryDn = Field(...)
    directory_exists: bool | None = Field(
        default=None, description="Whether the group exists on LDAP"
    )
    # Added for CML 2.9
    labs: list | None = Field(default=None, description="*DEPRECATED* List of labs associated with the group.")


class GroupBriefResponse(BaseModel, extra="forbid"):
    id: UUID4Type = Field(...)
    name: GroupName = Field(...)
