"""Mock methods from the Zeroconf module."""

from __future__ import annotations

import asyncio
import socket
from typing import TYPE_CHECKING, Any, ClassVar
from unittest.mock import AsyncMock, Mock

from zeroconf import ServiceStateChange, Zeroconf
from zeroconf.asyncio import AsyncServiceInfo

from devolo_plc_api.plcnet_api import SERVICE_TYPE

if TYPE_CHECKING:
    from collections.abc import Callable

    from tests import TestData


class MockServiceBrowser:
    """Mock of the ServiceBrowser."""

    cancel = Mock()

    def __init__(
        self,
        zeroconf: Zeroconf,
        type_: list[str] | str,
        handlers: list[Callable],
        *,
        test_data: TestData | None = None,
        unicast: list[str] | None = None,
        **kwargs: Any,
    ) -> None:
        """
        Report the browsed service types as found, the plcnet API one event loop iteration after the others.

        :param zeroconf: Zeroconf instance to pass to the handler
        :param type_: Service types to browse for
        :param handlers: Handlers to report found services to, of which only the first one is used
        :param test_data: If given, only report service types the test data contains
        :param unicast: If given, only report these service types when browsing via unicast, i.e. with an addr
        :param kwargs: Further arguments of the real service browser, of which only addr is used
        """
        if isinstance(type_, str):
            type_ = [type_]
        if test_data:
            type_ = [service_type for service_type in type_ if service_type in test_data.device_info]
        if kwargs.get("addr") and unicast is not None:
            type_ = [service_type for service_type in type_ if service_type in unicast]
        for service_type in type_:
            if service_type == SERVICE_TYPE:
                # Devices answer each service type on its own, so the plcnet API is found after the device API.
                asyncio.get_running_loop().call_soon(
                    handlers[0], zeroconf, service_type, service_type, ServiceStateChange.Added
                )
            else:
                handlers[0](zeroconf, service_type, service_type, ServiceStateChange.Added)


class MockAsyncServiceBrowser(MockServiceBrowser):
    """Mock of the AsyncServiceBrowser, which belongs to the event loop it was started in."""

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        """Start browsing in the running event loop."""
        super().__init__(*args, **kwargs)
        self._loop = asyncio.get_running_loop()

    async def async_cancel(self) -> None:
        """Cancel browsing, which fails like the real one, if called from a different event loop than it was started in."""
        if asyncio.get_running_loop() is not self._loop:
            raise RuntimeError("Browser attached to a different loop")  # noqa: EM101, TRY003


class MockAsyncServiceInfo(AsyncServiceInfo):
    """AsyncServiceInfo object with pre-filled information."""

    async_request = AsyncMock()
    test_data: ClassVar[TestData]
    ip: str | None = None
    changed_properties: ClassVar[dict[str, str]] = {}

    def __init__(self, service_type: str, name: str) -> None:
        """Initialize the service info."""
        test_data = self.test_data
        info = test_data.device_info[service_type]
        super().__init__(
            service_type,
            name,
            port=info.port,
            properties={**info.properties, **{k: v for k, v in self.changed_properties.items() if k in info.properties}},
            server=test_data.hostname,
            addresses=[socket.inet_aton(self.ip or test_data.ip)],
        )

    @classmethod
    def at(cls, ip: str, **properties: str) -> type[MockAsyncServiceInfo]:
        """
        Answer like the test device, but at a different IP address and with different properties.

        :param ip: IP address the service is announced at
        :param properties: Properties to change, if the service announces them
        """
        return type(cls.__name__, (cls,), {"ip": ip, "changed_properties": properties})
