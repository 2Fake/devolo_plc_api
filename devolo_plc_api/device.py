"""Representation of your devolo device."""

from __future__ import annotations

import asyncio
import logging
from datetime import date
from typing import TYPE_CHECKING

from httpx2 import AsyncClient

from .device_api import DeviceApi
from .exceptions import DeviceNotFound
from .plcnet_api import PlcNetApi
from .zeroconf import DEVICEAPI, PLCNETAPI, Locator

if TYPE_CHECKING:
    from types import TracebackType
    from typing import Self

    from zeroconf import Zeroconf
    from zeroconf.asyncio import AsyncZeroconf


class Device:
    """
    Representing object for your devolo PLC device. It stores all properties and functionalities discovered during setup.

    :param ip: IP address of the device to communicate with.
    :param zeroconf_instance: Zeroconf instance to be potentially reused.
    :param serial_number: Serial number of the expected device. If given, the device is found by it even if its IP address
        changed. If omitted, the device answering at the IP address on first connect is the expected one from then on.
    """

    def __init__(
        self,
        ip: str,
        zeroconf_instance: AsyncZeroconf | Zeroconf | None = None,
        serial_number: str | None = None,
    ) -> None:
        """Initialize the device."""
        self._connected = False
        self._device_api: DeviceApi | None = None
        self._locator = Locator(ip, zeroconf_instance, serial_number)
        self._logger = logging.getLogger(f"{self.__class__.__module__}.{self.__class__.__name__}")
        self._password = ""
        self._plcnet_api: PlcNetApi | None = None
        self._runner: asyncio.Runner | None = None
        self._session: AsyncClient | None = None
        self._session_instance: AsyncClient | None = None
        logging.captureWarnings(capture=True)

    def __del__(self) -> None:
        """Warn user, if the connection was not properly closed."""
        if self._connected and self._session_instance is None:
            self._logger.warning("Please disconnect properly from the device.")

    async def __aenter__(self) -> Self:
        """Connect to a device asynchronously when entering a context manager."""
        await self.async_connect()
        return self

    async def __aexit__(
        self, exc_type: type[BaseException] | None, exc_val: BaseException | None, exc_tb: TracebackType | None
    ) -> None:
        """Disconnect to a device asynchronously when entering a context manager."""
        await self.async_disconnect()

    def __enter__(self) -> Self:
        """Connect to a device synchronously when leaving a context manager."""
        self.connect()
        return self

    def __exit__(
        self, exc_type: type[BaseException] | None, exc_val: BaseException | None, exc_tb: TracebackType | None
    ) -> None:
        """Disconnect to a device synchronously when leaving a context manager."""
        self.disconnect()

    @property
    def device(self) -> DeviceApi | None:
        """The device API, if the device was found."""
        return self._device_api if self._locator.info[DEVICEAPI].properties else None

    @property
    def firmware_date(self) -> date:
        """Date the firmware was built."""
        return date.fromisoformat(self._locator.info[DEVICEAPI].properties.get("FirmwareDate", "1970-01-01")[:10])

    @property
    def firmware_version(self) -> str:
        """Firmware version currently installed."""
        return self._locator.info[DEVICEAPI].properties.get("FirmwareVersion", "")

    @property
    def hostname(self) -> str:
        """mDNS hostname of the device."""  # noqa: D403
        return self._locator.info[DEVICEAPI].hostname

    @property
    def ip(self) -> str:
        """IP address of the device."""
        return self._locator.ip

    @property
    def mac(self) -> str:
        """PLC MAC address of the device."""
        return self._locator.info[PLCNETAPI].properties.get("PlcMacAddress", "")

    @property
    def mt_number(self) -> str:
        """Material number of the device."""
        return self._locator.info[DEVICEAPI].properties.get("MT", "0")

    @property
    def password(self) -> str:
        """The currently set device password."""
        return self._password

    @password.setter
    def password(self, password: str | None) -> None:
        """Change the currently set device password."""
        self._password = password or ""
        if self._device_api:
            self._device_api.password = self._password
        if self._plcnet_api:
            self._plcnet_api.password = self._password

    @property
    def plcnet(self) -> PlcNetApi | None:
        """The plcnet API, if the device has one and it was found."""
        return self._plcnet_api if self._locator.info[PLCNETAPI].properties else None

    @property
    def product(self) -> str:
        """Product name of the device."""
        return self._locator.info[DEVICEAPI].properties.get("Product", "")

    @property
    def serial_number(self) -> str:
        """Serial number of the device."""
        return self._locator.serial_number or "0"

    @property
    def technology(self) -> str:
        """PLC technology of the device."""
        return self._locator.info[PLCNETAPI].properties.get("PlcTechnology", "")

    async def async_connect(self, session_instance: AsyncClient | None = None) -> None:
        """
        Connect to a device asynchronous.

        :param: session_instance: Session client instance to be potentially reused.
        """
        self._session_instance = session_instance
        self._session = self._session_instance or AsyncClient()
        self._device_api = DeviceApi(self._locator, self._session, self._runner)
        self._device_api.password = self.password
        self._plcnet_api = PlcNetApi(self._locator, self._session, self._runner)
        self._plcnet_api.password = self.password
        try:
            await self._locator.async_start()
        except (DeviceNotFound, asyncio.CancelledError):
            await self.async_disconnect()
            raise
        self._connected = True

    def connect(self) -> None:
        """Connect to a device synchronous."""
        self._runner = self._runner or asyncio.Runner()
        try:
            self._runner.run(self.async_connect())
        except DeviceNotFound:
            self._runner.close()
            self._runner = None
            raise

    async def async_disconnect(self) -> None:
        """Disconnect from a device asynchronous."""
        await self._locator.async_stop()
        if self._session and not self._session_instance:
            await self._session.aclose()
        self._connected = False

    def disconnect(self) -> None:
        """Disconnect from a device synchronous."""
        if self._runner:
            self._runner.run(self.async_disconnect())
            self._runner.close()
            self._runner = None
