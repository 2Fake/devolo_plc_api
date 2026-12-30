"""Fixtures for plcnet API tests."""

from collections.abc import AsyncGenerator, Generator

import pytest
import pytest_asyncio

from devolo_plc_api import Device
from devolo_plc_api.plcnet_api import LogicalNetwork, PlcNetApi

from tests import TestData
from tests.mocks.zeroconf import MockNetwork


@pytest_asyncio.fixture()
async def plcnet_api(mock_network: MockNetwork, test_data: TestData) -> AsyncGenerator[PlcNetApi, None]:
    """Plcnet API of a connected device."""
    async with Device(test_data.ip) as device:
        assert device.plcnet
        yield device.plcnet


@pytest.fixture
def sync_plcnet_api(mock_network: MockNetwork, test_data: TestData) -> Generator[PlcNetApi, None, None]:
    """Plcnet API of a synchronously connected device."""
    with Device(test_data.ip) as device:
        assert device.plcnet
        yield device.plcnet


@pytest.fixture
def network() -> LogicalNetwork:
    """Mock a PLC network."""
    return LogicalNetwork(devices=[], data_rates=[])
