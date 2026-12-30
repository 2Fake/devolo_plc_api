"""Test configuration."""

from __future__ import annotations

import asyncio
from contextlib import ExitStack
from functools import partial
from typing import TYPE_CHECKING
from unittest.mock import patch

import pytest
from ifaddr import IP, Adapter

from devolo_plc_api.zeroconf import DEVICEAPI, PLCNETAPI

from . import DeviceType, DifferentDirectoryExtension, TestData, load_test_data
from .mocks.loop import TestEventLoop
from .mocks.zeroconf import MockAsyncServiceBrowser, MockAsyncServiceInfo, MockAsyncZeroconf, MockNetwork

if TYPE_CHECKING:
    from collections.abc import Generator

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
def other_device() -> TestData:
    """Load test data of a different PLC device, that is not part of the network yet."""
    other_device = load_test_data(DeviceType.PLC)
    other_device.ip = "192.0.2.4"
    other_device.hostname = "other.local"
    other_device.device_info[DEVICEAPI].properties["SN"] = "9876543210987654"
    other_device.device_info[PLCNETAPI].properties["PlcMacAddress"] = "AABBCCDDEE00"
    return other_device


@pytest.fixture
def virtual_clock_runner() -> Generator[None, None, None]:
    """Let synchronous calls run in an event loop with a virtual clock. Patching asyncio.Runner applies everywhere."""
    with patch("asyncio.Runner", partial(asyncio.Runner, loop_factory=TestEventLoop)):
        yield


@pytest.fixture
def unicast(test_data: TestData) -> list[str]:
    """Service types the device answers via unicast, unless a test parametrizes it."""
    return list(test_data.device_info)


@pytest.fixture
def mock_network(test_data: TestData, unicast: list[str], virtual_clock_runner: None) -> Generator[MockNetwork, None, None]:
    """Network containing the device of the test data, that is used instead of the real one."""
    network = MockNetwork([test_data], unicast)
    adapter = Adapter(name="eth0", nice_name="eth0", ips=[IP("192.0.2.100", network_prefix=24, nice_name="eth0")])
    with ExitStack() as patches:
        for module in ("devolo_plc_api.network", "devolo_plc_api.zeroconf.locator"):
            patches.enter_context(patch(f"{module}.get_adapters", return_value=[adapter]))
            patches.enter_context(patch(f"{module}.AsyncZeroconf", partial(MockAsyncZeroconf, network=network)))
            patches.enter_context(patch(f"{module}.AsyncServiceBrowser", partial(MockAsyncServiceBrowser, network=network)))
            patches.enter_context(patch(f"{module}.AsyncServiceInfo", partial(MockAsyncServiceInfo, network=network)))
        yield network


@pytest.fixture
def snapshot(snapshot: SnapshotAssertion) -> SnapshotAssertion:
    """Return snapshot assertion fixture with nicer path."""
    return snapshot.use_extension(DifferentDirectoryExtension)
