#
# This file is part of VIRL 2
# Copyright (c) 2019-2026, Cisco Systems, Inc.
# All rights reserved.
#

from datetime import datetime

from pydantic import BaseModel, Field

from simple_common.schemas.types import OneLineStr, UUID4Type


class CreateAPITokenRequest(BaseModel, extra="forbid"):
    """Data required to create an API token."""

    name: OneLineStr = Field(
        ...,
        description="A name that identifies the token.",
        min_length=1,
        max_length=64,
    )
    lifetime: int = Field(
        ...,
        description="The token lifetime in seconds.",
        ge=86400,
        le=31536000,
    )


class APITokenResponse(BaseModel):
    """Common metadata for an API token."""

    id: UUID4Type
    name: str
    created: datetime
    expires: datetime


class APITokenCreatedResponse(APITokenResponse):
    """A newly created API token, including its secret."""

    token: str


class APITokenMetadata(APITokenResponse):
    """API token metadata that never includes the token secret."""

    last_used: datetime | None = None


class APITokenAdminMetadata(APITokenMetadata):
    """API token metadata with owner information for administrators."""

    owner_id: UUID4Type
    owner_username: str
