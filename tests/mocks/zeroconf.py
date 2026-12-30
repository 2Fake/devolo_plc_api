"""Mock the Zeroconf module by a network, in which devices are announced."""

from __future__ import annotations

import asyncio
from functools import partial
from typing import TYPE_CHECKING, Any
from unittest.mock import Mock

from zeroconf import InterfaceChoice, ServiceStateChange, Zeroconf
from zeroconf.asyncio import AsyncServiceInfo, AsyncZeroconf

if TYPE_CHECKING:
    from collections.abc import Callable

    from zeroconf import DNSQuestionType
    from zeroconf._utils.net import InterfacesType

    from tests import TestData


class MockNetwork:
    """
    Network with devices, that are announced via mDNS.

    Changing, adding or removing a device takes effect for new questions. Running browsers get to know by announcing it.
    """

    def __init__(self, devices: list[TestData], unicast: list[str]) -> None:
        """
        Initialize the network.

        :param devices: Devices in the network
        :param unicast: Service types the devices answer, if they are asked via unicast
        """
        self.devices = devices
        self.unicast = unicast
        self.silent: list[TestData] = []
        """Devices, that are found, but do not answer questions for their details."""

        self.browsers: list[MockAsyncServiceBrowser] = []
        self.zeroconfs: list[MockAsyncZeroconf] = []
        self.questions = 0
        """Number of questions for details, that were not answered."""

    @property
    def browsing(self) -> bool:
        """Whether somebody is still browsing the network."""
        return any(not browser.cancelled for browser in self.browsers)

    @property
    def open_zeroconfs(self) -> list[MockAsyncZeroconf]:
        """Zeroconf instances, that are not closed."""
        return [zeroconf for zeroconf in self.zeroconfs if not zeroconf.closed]

    async def announce(self, device: TestData) -> None:
        """Let a device announce itself, the plcnet API first, and wait until the announcement is processed."""
        await self._report(device, ServiceStateChange.Updated)

    async def leave(self, device: TestData) -> None:
        """Let a device say goodbye and leave the network."""
        self.devices.remove(device)
        await self._report(device, ServiceStateChange.Removed)

    async def _report(self, device: TestData, state_change: ServiceStateChange) -> None:
        """Report the services of a device to everybody browsing."""
        for browser in self.browsers.copy():
            if not browser.cancelled:
                for service_type in reversed(device.device_info):
                    browser.report(device, service_type, state_change)
        await asyncio.sleep(0.1)


class MockAsyncZeroconf(AsyncZeroconf):
    """AsyncZeroconf instance connected to the mocked network."""

    def __init__(
        self, interfaces: InterfacesType = InterfaceChoice.All, zc: Zeroconf | None = None, *, network: MockNetwork
    ) -> None:
        """
        Initialize the instance.

        :param interfaces: Interfaces of the real instance, not used
        :param zc: Zeroconf instance to wrap instead of a mocked one
        :param network: Network to connect to
        """
        super().__init__(zc=zc or Mock(spec=Zeroconf, done=False))
        self.closed = False
        network.zeroconfs.append(self)

    async def async_close(self) -> None:
        """Close the instance and remember it."""
        await super().async_close()
        self.closed = True


class MockAsyncServiceBrowser:
    """AsyncServiceBrowser finding the devices of the mocked network."""

    def __init__(
        self,
        zeroconf: Zeroconf,
        type_: list[str] | str,
        handlers: list[Callable],
        addr: str | None = None,
        question_type: DNSQuestionType | None = None,
        *,
        network: MockNetwork,
    ) -> None:
        """
        Report the services of the devices, once the browser is started.

        :param zeroconf: Zeroconf instance to pass to the handler
        :param type_: Service types to browse for
        :param handlers: Handlers to report found services to via keyword arguments, of which only the first one is used
        :param addr: IP address to ask via unicast. If omitted, all devices are asked via multicast.
        :param question_type: Question type of the real browser, not used
        :param network: Network to browse
        """
        self.cancelled = False
        self._handler = handlers[0]
        self._loop = asyncio.get_running_loop()
        self._service_types = [type_] if isinstance(type_, str) else type_
        self._zeroconf = zeroconf
        network.browsers.append(self)
        for device in network.devices:
            for service_type in device.device_info:
                if addr is None or (addr == device.ip and service_type in network.unicast):
                    self.report(device, service_type, ServiceStateChange.Added)

    def report(self, device: TestData, service_type: str, state_change: ServiceStateChange) -> None:
        """Report a service, if it is browsed for."""
        if service_type in self._service_types:
            self._loop.call_soon(partial(self._report, f"{device.hostname}.{service_type}", service_type, state_change))

    def _report(self, name: str, service_type: str, state_change: ServiceStateChange) -> None:
        """Call the handler, unless the browser was cancelled in the meantime."""
        if not self.cancelled:
            self._handler(zeroconf=self._zeroconf, service_type=service_type, name=name, state_change=state_change)

    async def async_cancel(self) -> None:
        """Cancel browsing. Like the real browser, this works only once and only in the event loop it was started in."""
        if asyncio.get_running_loop() is not self._loop:
            raise RuntimeError("Browser belongs to a different event loop")  # noqa: EM101, TRY003
        if self.cancelled:
            raise KeyError(self)
        self.cancelled = True


class MockAsyncServiceInfo(AsyncServiceInfo):
    """AsyncServiceInfo with the details, that a device of the mocked network announces."""

    def __init__(self, type_: str, name: str, *, network: MockNetwork) -> None:
        """
        Initialize the service info as the device announces it. It stays empty, if the device does not answer.

        :param type_: Service type
        :param name: Service name
        :param network: Network to find the device in
        """
        self._network = network
        kwargs: dict[str, Any] = {}
        for device in network.devices:
            if name == f"{device.hostname}.{type_}" and type_ in device.device_info and device not in network.silent:
                info = device.device_info[type_]
                kwargs = {
                    "port": info.port,
                    "properties": info.properties,
                    "server": device.hostname,
                    "parsed_addresses": [device.ip],
                }
        super().__init__(type_, name, **kwargs)

    async def async_request(
        self,
        zc: Zeroconf,
        timeout: float,
        question_type: DNSQuestionType | None = None,
        addr: str | None = None,
        port: int = 5353,
    ) -> bool:
        """
        Request the details.

        Without an answer, ask like the real method until the timeout: at once, then with doubling delays starting at 200 ms.
        The parameters are those of the real method, so calls it would reject fail here, too.
        """
        if self.addresses:
            return True
        loop = asyncio.get_running_loop()
        last = loop.time() + timeout / 1000
        delay = 0.2
        while loop.time() < last:
            self._network.questions += 1
            await asyncio.sleep(min(delay, last - loop.time()))
            delay *= 2
        return False
