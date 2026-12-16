"""Fixtures for plcnet API tests."""

import asyncio
from collections.abc import AsyncGenerator, Generator

import pytest
import pytest_asyncio
from httpx2 import AsyncClient

from devolo_plc_api.plcnet_api import SERVICE_TYPE, LogicalNetwork, PlcNetApi

from tests import TestData


@pytest_asyncio.fixture()
async def plcnet_api(test_data: TestData) -> AsyncGenerator[PlcNetApi, None]:
    """Yield a prepared PlcNetApi object."""
    async with AsyncClient() as client:
        yield PlcNetApi(test_data.ip, client, test_data.device_info[SERVICE_TYPE])


@pytest.fixture
def sync_plcnet_api(test_data: TestData, runner: asyncio.Runner) -> Generator[PlcNetApi, None, None]:
    """Yield a prepared PlcNetApi object to be used synchronously."""
    client = AsyncClient()
    yield PlcNetApi(test_data.ip, client, test_data.device_info[SERVICE_TYPE], runner)
    runner.run(client.aclose())


@pytest.fixture
def network() -> LogicalNetwork:
    """Mock a PLC network."""
    return LogicalNetwork(devices=[], data_rates=[])
