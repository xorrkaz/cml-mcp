#
# This file is part of VIRL 2
# Copyright (c) 2019-2026, Cisco Systems, Inc.
# All rights reserved.
#
from typing import Annotated, Literal

from fastapi import Body
from pydantic import BaseModel, Field

from simple_common.schemas.api_versioning import CMLVersion
from simple_common.schemas.types import UUID4Type
from simple_webserver.schemas.common import (
    GenericDescription,
    Label,
    NullableGenericDescription,
    UUID4ArrayType,
)
from simple_webserver.schemas.external_connector import ExternalConnectorDeviceName

ResourcePoolLabel = Annotated[Label, Field(..., description="A resource pool label.")]


class ResourcePoolBaseData(BaseModel):
    """Resource pool imitable data."""

    licenses: int | None = Field(
        default=None,
        ge=0,
        le=320,
        description="Number of allowed or used node licenses.",
    )
    ram: int | None = Field(
        default=None,
        ge=0,
        le=33554432,
        description="Amount of memory (MB) allowed or used.",
    )
    disk_space: int | None = Field(
        default=None,
        ge=0,
        le=32768,
        description="(Not enforced) Amount of disk space (GB) allowed or used.",
    )
    external_connectors: list[ExternalConnectorDeviceName] | None = Field(
        default=None,
        description="List of external connector interface names allowed or used.",
        examples=[ExternalConnectorDeviceName("bridge0")],
        min_length=0,
        max_length=128,
    )


class ResourcePoolBase(ResourcePoolBaseData):
    """Resource pool base."""

    label: ResourcePoolLabel = Field(
        ...,
        json_schema_extra=CMLVersion.V2_11.changed("Label now required"),
    )
    description: NullableGenericDescription = Field(
        default=None, description="Free-form textual description of the resource pool."
    )
    # not part of parent class as field descriptions are different in childes
    cpus: int | None = Field(
        default=None,
        ge=0,
        le=4096,
        description="Limit the number of whole cpus allowed in the pool.",
    )


class ResourcePoolUpdate(ResourcePoolBase, extra="forbid"):
    """Resource pool updatable attributes."""

    label: ResourcePoolLabel = Field(
        default=None,
        json_schema_extra=CMLVersion.V2_11.changed("Label now optional in update"),
    )


class ResourcePoolTemplateCreate(
    ResourcePoolBase,
    extra="forbid",
    json_schema_extra=CMLVersion.V2_11.changed(
        "Create body now supports template/shared/per-user variants"
    ),
):
    """Resource pool template create attributes."""

    template: None = Field(
        default=None,
        description="Set to `null` to create a new template pool.",
    )
    shared: bool = Field(
        default=True,
        description=(
            "When set to `false` and `users` are supplied, creates a template and a pool per user."
        ),
    )
    users: UUID4ArrayType = Field(
        default=None,
        description="List of user IDs for which individual pools are created "
        "when `shared` is `false`.",
    )


# single shared pool (shared=true, template required, users optional),
class ResourcePoolCreate(
    ResourcePoolBase,
    extra="forbid",
    json_schema_extra=CMLVersion.V2_11.changed(
        "Create body now supports template/shared/per-user variants"
    ),
):
    """Shared resource pool create attributes."""

    template: UUID4Type = Field(
        ...,
        description="Parent template pool providing defaults to this pool.",
    )
    shared: Literal[True] = Field(
        default=True,
        description="Creates a single shared pool.",
    )
    users: UUID4ArrayType = Field(
        default=None,
        description="List of user IDs assigned to the created pool.",
    )


# pool-per-user batch (shared=false, users required, template optional).
class ResourcePoolPerUserCreate(
    ResourcePoolBase,
    extra="forbid",
    json_schema_extra=CMLVersion.V2_11.introduced(),
):
    """Per-user resource pools create attributes."""

    shared: Literal[False] = Field(
        ...,
        description="Creates a list of pools (pool per supplied user).",
    )
    template: UUID4Type | None = Field(
        default=None,
        description="Parent template pool providing defaults to created pools.",
    )
    users: UUID4ArrayType = Field(
        ...,
        description="List of user IDs for which individual pools are created.",
    )


class ResourcePool(ResourcePoolBase, extra="forbid"):
    """Resource pool configuration data."""

    id: UUID4Type
    template: UUID4Type | None = Field(
        default=None,
        description="Parent template pool providing defaults to this pool.",
    )


class ResourcePoolAdmin(ResourcePool, extra="forbid"):
    """Resource pool configuration data. with involved users"""

    users: UUID4ArrayType = Field(
        default=None, description="List of user IDs assigned to the pool."
    )


class ResourcePoolTemplate(ResourcePoolBase, extra="forbid"):
    """Resource pool configuration data."""

    id: UUID4Type


class ResourcePoolTemplateAdmin(ResourcePoolTemplate, extra="forbid"):
    """
    Resource pool configuration data.
    With user pools inherited from this template
    """

    user_pools: UUID4ArrayType = Field(
        default=None,
        description="List of resource pools instantiated from this template.",
    )


class ResourcePoolUsageData(ResourcePoolBaseData, extra="forbid"):
    """Resource pool usage statistics data."""

    # not part of parent class as field descriptions are different in childes
    cpus: int | None = Field(
        None,
        description="Usage in one-hundred-part shares of whole cpus.",
        ge=0,
        le=409600,
    )


class ResourcePoolUsage(BaseModel, extra="forbid"):
    """Resource pool resolved allowed and usage data."""

    id: UUID4Type
    label: ResourcePoolLabel = Field(default=None)

    description: GenericDescription | None = Field(
        default=None, description="Free-form textual description of the resource pool."
    )
    limit: ResourcePoolUsageData = Field(
        default=None, description="Resolved limits (from self or parent template)."
    )
    usage: ResourcePoolUsageData = Field(
        default=None,
        description="Current total usage by nodes using the resource pool.",
    )


ResourcePoolCreateBody = Annotated[
    ResourcePoolPerUserCreate | ResourcePoolCreate | ResourcePoolTemplateCreate,
    Body(
        description=(
            "A JSON object describing one of the supported create operations: "
            "template create, shared pool create, or per-user pools create."
        )
    ),
]

ResourcePoolResponse = ResourcePool | ResourcePoolAdmin

ResourcePoolOrTemplateResponse = (
    ResourcePoolResponse | ResourcePoolTemplate | ResourcePoolTemplateAdmin
)

ResourcePoolsPostResponse = (
    ResourcePoolOrTemplateResponse | list[ResourcePoolOrTemplateResponse]
)
ResourcePoolsGetResponse = list[UUID4Type] | list[ResourcePoolOrTemplateResponse]
