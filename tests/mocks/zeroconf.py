"""Mock methods from the Zeroconf module."""

from __future__ import annotations

import asyncio
from functools import partial
from typing import TYPE_CHECKING, Any
from unittest.mock import AsyncMock, Mock

from zeroconf import ServiceStateChange, Zeroconf
from zeroconf.asyncio import AsyncServiceInfo

if TYPE_CHECKING:
    from collections.abc import Callable
    from typing import Self

    from zeroconf import DNSQuestionType

    from tests import TestData


class MockAsyncZeroconf:
    """AsyncZeroconf instance wrapping a mocked Zeroconf instance."""

    def __init__(self) -> None:
        """Initialize the instance."""
        self.zeroconf = Mock(spec=Zeroconf)
        self.async_close = AsyncMock()

    async def __aenter__(self) -> Self:
        """Enter the instance."""
        return self

    async def __aexit__(self, *_: object) -> None:
        """Close the instance when leaving a context manager."""
        await self.async_close()


class MockAsyncServiceBrowser:
    """Mock of the AsyncServiceBrowser, that keeps track of the event loops it was started and cancelled in."""

    def __init__(
        self,
        zeroconf: Zeroconf,
        type_: list[str] | str,
        handlers: list[Callable],
        *,
        test_data: TestData,
        unicast: list[str],
        **kwargs: Any,
    ) -> None:
        """
        Report the browsed service types as found, once the browser is started.

        :param zeroconf: Zeroconf instance to pass to the handler
        :param type_: Service types to browse for
        :param handlers: Handlers to report found services to via keyword arguments, of which only the first one is used
        :param test_data: Test data of the device, whose service types are reported
        :param unicast: Service types the device answers when browsing via unicast, i.e. with an addr
        :param kwargs: Further arguments of the real service browser, of which only addr is used
        """
        self.started_in = asyncio.get_running_loop()
        self.cancelled_in: asyncio.AbstractEventLoop | None = None
        if isinstance(type_, str):
            type_ = [type_]
        type_ = [service_type for service_type in type_ if service_type in test_data.device_info]
        if kwargs.get("addr"):
            type_ = [service_type for service_type in type_ if service_type in unicast]
        for service_type in type_:
            self.started_in.call_soon(
                partial(
                    handlers[0],
                    zeroconf=zeroconf,
                    service_type=service_type,
                    name=service_type,
                    state_change=ServiceStateChange.Added,
                )
            )

    async def async_cancel(self) -> None:
        """Cancel browsing."""
        self.cancelled_in = asyncio.get_running_loop()


class MockAsyncServiceInfo(AsyncServiceInfo):
    """AsyncServiceInfo object with the information of the test device."""

    def __init__(
        self, type_: str, name: str, *, test_data: TestData, changed_properties: dict[str, str] | None = None, **kwargs: Any
    ) -> None:
        """
        Initialize the service info as the test device announces it.

        :param type_: Service type
        :param name: Service name
        :param test_data: Test data of the device
        :param changed_properties: Properties to change, if the service announces them
        :param kwargs: Further arguments of the real service info, overriding the ones of the test device
        """
        info = test_data.device_info[type_]
        changed = {key: value for key, value in (changed_properties or {}).items() if key in info.properties}
        kwargs.setdefault("port", info.port)
        kwargs.setdefault("properties", {**info.properties, **changed})
        kwargs.setdefault("server", test_data.hostname)
        kwargs.setdefault("parsed_addresses", [test_data.ip])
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
        Request the information, which are complete as given, if there are addresses.

        The parameters are those of the real method, so calls it would reject fail here, too.
        """
        return bool(self.addresses)
