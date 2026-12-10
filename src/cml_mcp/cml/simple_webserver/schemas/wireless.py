#
# This file is part of VIRL 2
# Copyright (c) 2019-2026, Cisco Systems, Inc.
# All rights reserved.
#
from __future__ import annotations

from datetime import datetime
from typing import Annotated

from pydantic import BaseModel, Field, model_validator

from simple_common.schemas.api_versioning import CMLVersion
from simple_common.schemas.types import OneLineStr, UUID4Type
from simple_webserver.schemas.pcap import PCAPStartBase, PCAPStatusBase


class WirelessPcapStart(PCAPStartBase, extra="forbid"):
    """
    Send parameters in JSON format to start wireless PCAP.
    At least one of 'maxpackets' or 'maxtime' must be specified.
    """

    node_id: UUID4Type = Field(
        ...,
        description="Node ID used as the capture session key.",
    )

    @model_validator(mode="after")
    def check_at_least_one(self):
        if self.maxpackets is None and self.maxtime is None:
            raise ValueError("Either 'maxpackets' or 'maxtime' must be specified")
        return self


class WirelessPcapConfig(PCAPStatusBase, extra="forbid"):
    """Wireless PCAP configuration as returned in status responses."""

    node_id: UUID4Type | None = Field(
        default=None,
        description="Node ID used as the capture session key.",
    )


class WirelessPcapStatusResponse(BaseModel, extra="forbid"):
    config: WirelessPcapConfig | None = Field(
        None,
        description="The configuration of the PCAP. Empty when PCAP is not running",
    )
    starttime: datetime | None = Field(
        None, description="The start time of the PCAP. None when PCAP is not running"
    )
    packetscaptured: int | None = Field(
        None,
        description="The number of packets captured. None when PCAP is not running",
        ge=0,
    )


WirelessPcapActionResponse = Annotated[
    OneLineStr,
    Field(description="Result message from the wireless PCAP operation."),
]


class WirelessLabLink(
    BaseModel,
    extra="forbid",
    json_schema_extra=CMLVersion.V2_11.introduced(),
):
    """Frame-derived AP↔STA association for a lab."""

    link_id: str | None = Field(default=None, description="Airhandler runtime link id.")
    ap_node_id: UUID4Type = Field(..., description="Access-point node UUID.")
    sta_node_id: UUID4Type = Field(..., description="Station / client node UUID.")
    bssid: str | None = Field(default=None, description="AP BSSID.")
    signal_dbm: int = Field(..., description="Estimated RSSI in dBm.")
    ap_interface: str | None = Field(
        default=None, description="AP wireless interface name."
    )
    sta_interface: str | None = Field(
        default=None, description="STA wireless interface name."
    )
    ssid: str | None = Field(default=None, description="Associated SSID.")
    channel: str | None = Field(
        default=None, description="Channel or frequency as reported."
    )


class _PathLossRequiredFields(BaseModel):
    default_signal_at_1m: float = Field(
        ...,
        description="Reference signal strength in dBm at 1 meter.",
        ge=-100,
        le=0,
    )
    path_loss_exponent: float = Field(
        ...,
        description="Path loss exponent used in the log-distance model.",
        ge=1,
        le=6,
    )
    min_signal_threshold: float = Field(
        ...,
        description="Minimum RSSI in dBm required for inter-node connectivity.",
        ge=-120,
        le=-50,
    )


class WirelessPathLossModel(
    _PathLossRequiredFields,
    extra="forbid",
    json_schema_extra=CMLVersion.V2_11.introduced(),
):
    """RF path-loss parameters returned by GET and PUT."""

    inches_to_meters: float = Field(
        ...,
        description="Scale factor converting topology grid units to meters.",
        gt=0,
        le=10,
    )
    reference_frequency_mhz: float = Field(
        ...,
        description="Carrier frequency in MHz at which signal at 1 m is defined.",
        ge=2400,
        le=7125,
    )


class WirelessPathLossModelUpdate(
    _PathLossRequiredFields,
    extra="forbid",
    json_schema_extra=CMLVersion.V2_11.introduced(),
):
    """RF path-loss parameters forwarded to AirHandler.

    Omitted optional fields keep the lab's current values; they are not reset.
    """

    inches_to_meters: float | None = Field(
        default=None,
        description="Scale factor converting topology grid units to meters.",
        gt=0,
        le=10,
    )
    reference_frequency_mhz: float | None = Field(
        default=None,
        description="Carrier frequency in MHz at which signal at 1 m is defined.",
        ge=2400,
        le=7125,
    )

    @model_validator(mode="after")
    def validate_threshold_below_reference(self):
        if self.min_signal_threshold >= self.default_signal_at_1m:
            raise ValueError(
                "minimum signal threshold must be lower than signal strength at 1m"
            )
        return self
