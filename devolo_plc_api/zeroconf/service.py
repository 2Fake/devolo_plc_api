"""What devolo devices announce via mDNS."""

from dataclasses import dataclass, field
from ipaddress import ip_address
from struct import unpack_from
from typing import Self

from zeroconf import ServiceInfo

DEVICEAPI = "_dvl-deviceapi._tcp.local."
PLCNETAPI = "_dvl-plcnetapi._tcp.local."


@dataclass
class ZeroconfServiceInfo:
    """Prepared info from mDNS entries."""

    address: bytes = b""
    """IP address of the device."""

    port: int | None = None
    """Port of the announced API."""

    hostname: str = ""
    """mDNS hostname of the device."""

    properties: dict[str, str] = field(default_factory=dict)
    """Properties provided by the device."""

    @property
    def url(self) -> str:
        """Base URL of the announced API."""
        # HC gateway has no Path, it has a path.
        path = self.properties.get("Path") or self.properties.get("path")
        return f"http://{ip_address(self.address)}:{self.port}/{path}/{self.properties['Version']}/"

    @classmethod
    def from_service(cls, service_info: ServiceInfo) -> Self:
        """Prepare info from mDNS entries."""
        properties = {}
        total_length = len(service_info.text)
        offset = 0
        while offset < total_length:
            (parsed_length,) = unpack_from("!B", service_info.text, offset)
            key_value = service_info.text[offset + 1 : offset + 1 + parsed_length].decode("UTF-8").split("=")
            properties[key_value[0]] = key_value[1]
            offset += parsed_length + 1

        return cls(
            address=service_info.addresses[0],
            hostname=service_info.server or "",
            port=service_info.port,
            properties=properties,
        )
