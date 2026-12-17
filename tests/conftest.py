"""Test configuration."""

from __future__ import annotations

import asyncio
from collections import OrderedDict
from functools import partial
from typing import TYPE_CHECKING
from unittest.mock import AsyncMock, Mock, patch

import pytest
import pytest_asyncio
from ifaddr import IP, Adapter

from devolo_plc_api import Device

from . import DeviceType, DifferentDirectoryExtension, TestData, load_test_data
from .mocks.loop import TestEventLoop
from .mocks.zeroconf import MockAsyncServiceBrowser, MockAsyncServiceInfo, MockServiceBrowser

if TYPE_CHECKING:
    from collections.abc import AsyncGenerator, Generator

    from syrupy.assertion import SnapshotAssertion

pytest_plugins = [
    "tests.fixtures.device_api",
    "tests.fixtures.plcnet_api",
    "tests.fixtures.postprocessing",
]


def pytest_asyncio_loop_factories() -> dict[str, type[TestEventLoop]]:
    """Run async tests in an event loop, in which time passes instantly."""
    return {"test_loop": TestEventLoop}


@pytest.fixture
def device_type() -> DeviceType:
    """Type of the device to test with, unless a test parametrizes it."""
    return DeviceType.PLC


@pytest.fixture
def test_data(device_type: DeviceType) -> TestData:
    """Load test data of the device type."""
    return load_test_data(device_type)


@pytest.fixture
def block_communication(test_data: TestData) -> Generator[None, None, None]:
    """Block external communication and answer mDNS requests from the test data."""
    adapter = OrderedDict()
    adapter["eth0"] = Adapter(name="eth0", nice_name="eth0", ips=[IP("192.0.2.100", network_prefix=24, nice_name="eth0")])
    with (
        patch("devolo_plc_api.device.get_adapters", return_value=adapter.values()),
        patch("devolo_plc_api.device.AsyncZeroconf", AsyncMock),
        patch("devolo_plc_api.device.AsyncServiceInfo", MockAsyncServiceInfo),
        patch.object(MockAsyncServiceInfo, "test_data", test_data, create=True),
    ):
        yield


@pytest_asyncio.fixture
async def http_client() -> AsyncGenerator[None, None]:
    """Patch HTTP client."""
    with patch("devolo_plc_api.device.AsyncClient", autospec=True):
        yield


@pytest.fixture
def mock_device(test_data: TestData) -> Device:
    """Generate a device from test data."""
    return Device(ip=test_data.ip)


@pytest.fixture
def mock_info_from_service() -> Generator[Mock, None, None]:
    """Patch reading info from mDNS entries."""
    with patch("devolo_plc_api.device.Device.info_from_service") as ifs:
        yield ifs


@pytest.fixture
def unicast(test_data: TestData) -> list[str]:
    """Service types the device answers via unicast, unless a test parametrizes it."""
    return list(test_data.device_info)


@pytest.fixture
def service_browser(test_data: TestData, unicast: list[str]) -> Generator[None, None, None]:
    """Patch mDNS service browser to find the services of the test data."""
    with (
        patch(
            "devolo_plc_api.device.AsyncServiceBrowser", partial(MockAsyncServiceBrowser, test_data=test_data, unicast=unicast)
        ),
        patch("devolo_plc_api.network.ServiceBrowser", partial(MockServiceBrowser, test_data=test_data, unicast=unicast)),
    ):
        yield


@pytest.fixture
def runner() -> Generator[asyncio.Runner, None, None]:
    """Runner for synchronous calls, in which time passes instantly."""
    with asyncio.Runner(loop_factory=TestEventLoop) as runner:
        yield runner


@pytest.fixture
def snapshot(snapshot: SnapshotAssertion) -> SnapshotAssertion:
    """Return snapshot assertion fixture with nicer path."""
    return snapshot.use_extension(DifferentDirectoryExtension)
