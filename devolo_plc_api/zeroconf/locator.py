"""Locate a devolo device via mDNS."""

import asyncio
import logging
from contextlib import suppress
from ipaddress import ip_address, ip_network
from typing import cast

from ifaddr import get_adapters
from zeroconf import DNSQuestionType, ServiceStateChange, Zeroconf
from zeroconf.asyncio import AsyncServiceBrowser, AsyncServiceInfo, AsyncZeroconf

from devolo_plc_api.exceptions import DeviceNotFound

from .service import DEVICEAPI, PLCNETAPI, ZeroconfServiceInfo

DEVICES_WITHOUT_PLCNET = ["3046", "3047", "3048", "3049", "3254", "3255", "3256"]


class Locator:
    """
    Find a device via mDNS and follow it, if it changes its IP address or the information it announces.

    :param ip: IP address the device is expected at
    :param zeroconf_instance: Zeroconf instance to be potentially reused
    :param serial_number: Serial number of the expected device. If omitted, the first device found at the IP address is the
        expected one from then on.
    """

    MDNS_TIMEOUT = 3.0
    """Seconds to wait for the device to answer via unicast and, if needed, once more via multicast."""

    def __init__(
        self,
        ip: str,
        zeroconf_instance: AsyncZeroconf | Zeroconf | None = None,
        serial_number: str | None = None,
    ) -> None:
        """Initialize the locator."""
        self.info = {DEVICEAPI: ZeroconfServiceInfo(), PLCNETAPI: ZeroconfServiceInfo()}
        self.ip = ip
        self.serial_number = serial_number

        self._background_tasks: set[asyncio.Task] = set()
        self._browser: AsyncServiceBrowser | None = None
        self._logger = logging.getLogger(f"{self.__class__.__module__}.{self.__class__.__name__}")
        self._multicast = False
        self._zeroconf_instance = zeroconf_instance

        self._complete: asyncio.Event
        self._zeroconf: AsyncZeroconf

    async def async_start(self) -> None:
        """
        Search the device and follow it until stopped.

        :raises DeviceNotFound: The device did not answer in time or its IP address is invalid
        """
        self.info = {DEVICEAPI: ZeroconfServiceInfo(), PLCNETAPI: ZeroconfServiceInfo()}
        try:
            ip_address(self.ip)
        except ValueError as err:
            raise DeviceNotFound(self.ip) from err

        self._complete = asyncio.Event()
        if not self._zeroconf_instance:
            self._zeroconf = AsyncZeroconf(interfaces=await self._get_relevant_interfaces())
        elif isinstance(self._zeroconf_instance, Zeroconf):
            self._zeroconf = AsyncZeroconf(zc=self._zeroconf_instance)
        else:
            self._zeroconf = self._zeroconf_instance

        await self._get_zeroconf_info()
        if not self._zeroconf_info_complete():
            self._logger.debug("Having trouble getting results via unicast messages. Switching to multicast for this device.")
            self._multicast = True
            await self._get_zeroconf_info()
        if not self.info[DEVICEAPI].properties:
            raise DeviceNotFound(self.ip, self.serial_number)

    async def async_stop(self) -> None:
        """Stop following the device, if it was started."""
        if not self._browser:
            return
        await self._browser.async_cancel()
        self._browser = None
        for task in self._background_tasks:
            task.cancel()
        await asyncio.gather(*self._background_tasks, return_exceptions=True)
        if not self._zeroconf_instance:
            await self._zeroconf.async_close()

    async def _get_relevant_interfaces(self) -> list[str]:
        """Get the IP address of the relevant interface to reduce traffic."""
        interface: list[str] = []
        for adapter in get_adapters():
            interface.extend(
                cast("str", ip.ip)
                for ip in adapter.ips
                if ip.is_IPv4 and ip_address(self.ip) in ip_network(f"{ip.ip}/{ip.network_prefix}", strict=False)
            )
            interface.extend(
                cast("str", ip.ip[0])
                for ip in adapter.ips
                if ip.is_IPv6 and ip_address(self.ip) in ip_network(f"{ip.ip[0]}/{ip.network_prefix}", strict=False)
            )
        return interface

    async def _get_zeroconf_info(self) -> None:
        """Browse for the desired mDNS service types and wait for their information."""
        await self._browse()
        if not self._zeroconf_info_complete():
            with suppress(TimeoutError):
                await asyncio.wait_for(self._complete.wait(), self.MDNS_TIMEOUT)

    def _zeroconf_info_complete(self) -> bool:
        """Check if the device API and, if the device has one, the plcnet API were found."""
        return bool(self.info[DEVICEAPI].properties) and (
            bool(self.info[PLCNETAPI].properties) or self.info[DEVICEAPI].properties.get("MT") in DEVICES_WITHOUT_PLCNET
        )

    async def _browse(self) -> None:
        """(Re)start browsing for the desired mDNS service types."""
        service_types = [DEVICEAPI, PLCNETAPI]
        self._logger.debug("Browsing for %s", service_types)
        addr = None if self._multicast else self.ip
        question_type = DNSQuestionType.QM if self._multicast else DNSQuestionType.QU
        if self._browser:
            await self._browser.async_cancel()
            self._browser = None
        self._browser = AsyncServiceBrowser(
            zeroconf=self._zeroconf.zeroconf,
            type_=service_types,
            handlers=[self._state_change],
            addr=addr,
            question_type=question_type,
        )

    def _state_change(self, zeroconf: Zeroconf, service_type: str, name: str, state_change: ServiceStateChange) -> None:
        """Evaluate the query result."""
        if state_change == ServiceStateChange.Removed:
            return
        task = asyncio.create_task(self._get_service_info(zeroconf, service_type, name))
        self._background_tasks.add(task)
        task.add_done_callback(self._background_tasks.remove)

    async def _get_service_info(self, zeroconf: Zeroconf, service_type: str, name: str) -> None:
        """Get service information, if they belong to the expected device."""
        service_info = AsyncServiceInfo(service_type, name)
        with suppress(RuntimeError):
            if not self._multicast:
                await service_info.async_request(zeroconf, timeout=1000, question_type=DNSQuestionType.QU, addr=self.ip)
            else:
                await service_info.async_request(zeroconf, timeout=1000, question_type=DNSQuestionType.QM)

        if not service_info.addresses:
            return  # No need to continue, if there are no relevant service information
        addresses = service_info.parsed_addresses()
        info = ZeroconfServiceInfo.from_service(service_info)
        if not info.properties:
            return

        # Once the serial number is known, the device API is recognized by it on any IP address. The plcnet API does not
        # announce a serial number and is recognized by being announced at the IP address of the device API.
        if service_type == DEVICEAPI and self.serial_number:
            if info.properties.get("SN") != self.serial_number:
                return
            if self.ip not in addresses:
                new_ip = str(ip_address(info.address))
                self._logger.info("Device %s moved from %s to %s.", self.serial_number, self.ip, new_ip)
                self.ip = new_ip
                # The plcnet API moved as well, but might have been announced before the device API and was ignored therefore.
                await self._browse()
        elif self.ip not in addresses:
            return

        self._logger.debug("Updating service info of %s for %s", service_type, service_info.server_key)
        self.info[service_type] = info
        if service_type == DEVICEAPI:
            self.serial_number = info.properties["SN"]
        if self._zeroconf_info_complete():
            self._complete.set()
