"""Unittests for devolo_plc_api."""

from __future__ import annotations

import json
from dataclasses import dataclass
from enum import Enum
from pathlib import Path
from typing import TYPE_CHECKING

from syrupy.extensions.amber import AmberSnapshotExtension

from devolo_plc_api.device_api import SERVICE_TYPE as DEVICE_API
from devolo_plc_api.plcnet_api import SERVICE_TYPE as PLCNET_API
from devolo_plc_api.zeroconf import ZeroconfServiceInfo

if TYPE_CHECKING:
    from syrupy.location import PyTestLocation
    from syrupy.types import SnapshotIndex


class DeviceType(Enum):
    """Different device types."""

    REPEATER = 1
    PLC = 2


class DifferentDirectoryExtension(AmberSnapshotExtension):
    """Extention for Syrupy to change the directory in which snapshots are stored and how custom names are used."""

    @classmethod
    def dirname(cls: type[DifferentDirectoryExtension], *, test_location: PyTestLocation) -> str:
        """Store snapshots in `snapshots`rather than `__snapshots__`."""
        return str(Path(test_location.filepath).parent.joinpath("snapshots"))

    @classmethod
    def get_snapshot_name(cls, *, test_location: PyTestLocation, index: SnapshotIndex = 0) -> str:
        """Share snapshots with a custom name between the parameters of a test."""
        if isinstance(index, str):
            prefix = f"{test_location.classname}." if test_location.classname else ""
            return f"{prefix}{test_location.methodname}[{index}]"
        return super().get_snapshot_name(test_location=test_location, index=index)


@dataclass
class TestData:
    """Test data for a devolo device."""

    __test__ = False

    ip: str
    """IP address of a device."""

    hostname: str
    """Hostname of a device."""

    device_info: dict[str, ZeroconfServiceInfo]
    """Zeroconf info a device delivers."""

    @property
    def serial_number(self) -> str:
        """Serial number of the device."""
        return self.device_info[DEVICE_API].properties["SN"]


def load_test_data(device_type: DeviceType) -> TestData:
    """Load test data of a device type from file."""
    file = Path(__file__).parent / "test_data" / f"{device_type.name.lower()}.json"
    with file.open("r") as handler:
        data = json.load(handler)
    device_info = {DEVICE_API: ZeroconfServiceInfo(hostname=data["hostname"], **data["device_info"][DEVICE_API])}
    if PLCNET_API in data["device_info"]:
        device_info[PLCNET_API] = ZeroconfServiceInfo(**data["device_info"][PLCNET_API])
    return TestData(ip=data["ip"], hostname=data["hostname"], device_info=device_info)
