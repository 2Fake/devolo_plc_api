"""The devolo plcnet API."""

from devolo_plc_api.zeroconf import DEVICES_WITHOUT_PLCNET, PLCNETAPI as SERVICE_TYPE

from .getnetworkoverview_pb2 import GetNetworkOverview
from .plcnetapi import PlcNetApi

GHN_SPIRIT = GetNetworkOverview.Device.GHN_SPIRIT
HPAV_PANTHER = GetNetworkOverview.Device.HPAV_PANTHER
HPAV_THUNDERBOLT = GetNetworkOverview.Device.HPAV_THUNDERBOLT
LOCAL = GetNetworkOverview.Device.LOCAL
REMOTE = GetNetworkOverview.Device.REMOTE

DataRate = GetNetworkOverview.DataRate
Device = GetNetworkOverview.Device
LogicalNetwork = GetNetworkOverview.LogicalNetwork

__all__ = [
    "DEVICES_WITHOUT_PLCNET",
    "GHN_SPIRIT",
    "HPAV_PANTHER",
    "HPAV_THUNDERBOLT",
    "LOCAL",
    "REMOTE",
    "SERVICE_TYPE",
    "DataRate",
    "Device",
    "LogicalNetwork",
    "PlcNetApi",
]
