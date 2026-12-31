"""Discover devices in your network."""

from __future__ import annotations

import asyncio
from ipaddress import ip_address
from typing import TYPE_CHECKING, Any, cast

from ifaddr import get_adapters
from zeroconf import DNSQuestionType
from zeroconf.asyncio import AsyncServiceBrowser, AsyncServiceInfo, AsyncZeroconf

from devolo_plc_api.device import Device
from devolo_plc_api.device_api import SERVICE_TYPE
from devolo_plc_api.zeroconf import ZeroconfServiceInfo

if TYPE_CHECKING:
    from types import TracebackType
    from typing import Self


class Network:
    """
    Devices in your network, discovered via mDNS and sharing one zeroconf instance.

    Sharing the zeroconf instance saves network traffic, as the devices share its sockets, its cache and its queries. Use
    it as asynchronous context manager or close it, after disconnecting from the devices found.

    :param zeroconf_instance: AsyncZeroconf instance to use instead of an own one. It is not closed then.
    """

    def __init__(self, zeroconf_instance: AsyncZeroconf | None = None) -> None:
        """Initialize the network."""
        self._zeroconf_instance = zeroconf_instance
        self._zeroconf: AsyncZeroconf | None = None

    async def __aenter__(self) -> Self:
        """Enter the network."""
        return self

    async def __aexit__(
        self, exc_type: type[BaseException] | None, exc_val: BaseException | None, exc_tb: TracebackType | None
    ) -> None:
        """Close the network when leaving a context manager."""
        await self.async_close()

    async def async_discover(self, timeout: float = 3) -> dict[str, Device]:
        """
        Discover the devices exposing the devolo device API via mDNS.

        :param timeout: Seconds to wait for devices to answer
        :return: Devices accessible via serial number, sharing the zeroconf instance of the network
        """
        if not self._zeroconf:
            self._zeroconf = self._zeroconf_instance or AsyncZeroconf(interfaces=_interfaces())
        return {
            serial_number: Device(ip=ip, zeroconf_instance=self._zeroconf, serial_number=serial_number)
            for serial_number, ip in (await _async_browse(self._zeroconf, timeout)).items()
        }

    async def async_close(self) -> None:
        """Close the zeroconf instance, if it is an own one."""
        if self._zeroconf and not self._zeroconf_instance:
            await self._zeroconf.async_close()
        self._zeroconf = None


async def async_discover_network(timeout: float = 3) -> dict[str, Device]:
    """
    Discover the devices exposing the devolo device API via mDNS asynchronously.

    Each device uses a zeroconf instance of its own, when connecting. To let them share one, use Network instead.

    :param timeout: Seconds to wait for devices to answer
    :return: Devices accessible via serial number
    """
    async with AsyncZeroconf(interfaces=_interfaces()) as zeroconf:
        found = await _async_browse(zeroconf, timeout)
    return {serial_number: Device(ip=ip, serial_number=serial_number) for serial_number, ip in found.items()}


def discover_network(timeout: float = 3) -> dict[str, Device]:
    """
    Discover the devices exposing the devolo device API via mDNS synchronously.

    Each device uses a zeroconf instance of its own, when connecting.

    :param timeout: Seconds to wait for devices to answer
    :return: Devices accessible via serial number
    """
    with asyncio.Runner() as runner:
        return runner.run(async_discover_network(timeout))


async def _async_browse(zeroconf: AsyncZeroconf, timeout: float) -> dict[str, str]:
    """
    Browse for the devices exposing the devolo device API, except devolo Home Control central units.

    Their service information arrive together with their names and are taken from the cache. Only devices, that answered
    incompletely, are asked once more for up to a second each after the timeout.

    :return: IP addresses of the devices found by their serial number
    """
    names: set[str] = set()

    def add(name: str, **_: Any) -> None:
        """Collect the names of the devices found."""
        names.add(name)

    browser = AsyncServiceBrowser(zeroconf.zeroconf, SERVICE_TYPE, [add], question_type=DNSQuestionType.QM)
    await asyncio.sleep(timeout)
    await browser.async_cancel()

    found: dict[str, str] = {}
    for name in names:
        service_info = AsyncServiceInfo(SERVICE_TYPE, name)
        if not await service_info.async_request(zeroconf.zeroconf, 1000, question_type=DNSQuestionType.QM):
            continue
        info = ZeroconfServiceInfo.from_service(service_info)
        # Don't add devolo Home Control central units and devices, that answered without their properties
        if info.properties and info.properties["MT"] not in ("2600", "2601"):
            found[info.properties["SN"]] = str(ip_address(info.address))
    return found


def _interfaces() -> list[str]:
    """Get IP addresses not being localhost."""
    interface: list[str] = []
    for adapter in get_adapters():
        interface.extend(cast("str", ip.ip) for ip in adapter.ips if ip.is_IPv4 and ip.ip != "127.0.0.1")
        interface.extend(cast("str", ip.ip[0]) for ip in adapter.ips if ip.is_IPv6 and ip.ip[0] != "::1")
    return interface
