"""Test network discovery."""

import asyncio
from functools import partial
from unittest.mock import Mock, patch

import pytest

from devolo_plc_api import network
from devolo_plc_api.device_api import SERVICE_TYPE
from devolo_plc_api.network import Network

from . import TestData
from .mocks.zeroconf import MockAsyncServiceInfo, MockAsyncZeroconf


@pytest.mark.usefixtures("discovery")
class TestNetwork:
    """Test devolo_plc_api.network functions."""

    @pytest.mark.asyncio
    async def test_async_discover_network(self, test_data: TestData, async_zeroconf: Mock):
        """Test that devices are discovered without sharing the zeroconf instance, which is closed afterwards."""
        zeroconf: MockAsyncZeroconf = async_zeroconf.return_value
        serial_number = test_data.device_info[SERVICE_TYPE].properties["SN"]
        discovered = await network.async_discover_network()
        assert discovered[serial_number].ip == test_data.ip
        assert discovered[serial_number].serial_number == serial_number
        assert discovered[serial_number]._zeroconf_instance is None
        assert async_zeroconf.call_count == 1
        assert zeroconf.async_close.call_count == 1

    def test_discover_network(self, test_data: TestData, async_zeroconf: Mock):
        """Test that devices are discovered synchronously without sharing the zeroconf instance, which is closed afterwards."""
        zeroconf: MockAsyncZeroconf = async_zeroconf.return_value
        serial_number = test_data.device_info[SERVICE_TYPE].properties["SN"]
        discovered = network.discover_network()
        assert serial_number in discovered
        assert discovered[serial_number]._zeroconf_instance is None
        assert async_zeroconf.call_count == 1
        assert zeroconf.async_close.call_count == 1

    @pytest.mark.asyncio
    async def test_network(self, test_data: TestData, async_zeroconf: Mock):
        """Test that devices discovered share the zeroconf instance of the network, which is closed when leaving it."""
        zeroconf: MockAsyncZeroconf = async_zeroconf.return_value
        serial_number = test_data.device_info[SERVICE_TYPE].properties["SN"]
        async with Network() as net:
            discovered = await net.async_discover()
            rediscovered = await net.async_discover()
            assert discovered[serial_number].ip == test_data.ip
            assert discovered[serial_number].serial_number == serial_number
            assert discovered[serial_number]._zeroconf_instance is zeroconf
            assert rediscovered[serial_number]._zeroconf_instance is zeroconf
            assert async_zeroconf.call_count == 1
            assert zeroconf.async_close.call_count == 0
        assert zeroconf.async_close.call_count == 1

    @pytest.mark.asyncio
    async def test_network_zeroconf_instance(self, async_zeroconf: Mock):
        """Test that devices discovered share a zeroconf instance given, which is not closed when leaving the network."""
        zeroconf = MockAsyncZeroconf()
        async with Network(zeroconf_instance=zeroconf) as net:  # type: ignore[arg-type]
            discovered = await net.async_discover()
        assert all(device._zeroconf_instance is zeroconf for device in discovered.values())
        assert async_zeroconf.call_count == 0
        assert zeroconf.async_close.call_count == 0

    @pytest.mark.asyncio
    async def test_no_answer(self, test_data: TestData):
        """Test that devices not answering the request for their service information are not discovered."""
        with patch(
            "devolo_plc_api.network.AsyncServiceInfo",
            partial(MockAsyncServiceInfo, test_data=test_data, parsed_addresses=[]),
        ):
            assert not await network.async_discover_network()

    @pytest.mark.asyncio
    async def test_duration(self):
        """Test that discovering takes the timeout."""
        loop = asyncio.get_running_loop()
        start = loop.time()
        await network.async_discover_network(timeout=3)
        assert loop.time() - start == pytest.approx(3)

    @pytest.mark.asyncio
    @pytest.mark.parametrize("mt", ["2600", "2601"])
    async def test_hcu(self, test_data: TestData, mt: str):
        """Test ignoring Home Control Central Units."""
        with patch(
            "devolo_plc_api.network.AsyncServiceInfo",
            partial(MockAsyncServiceInfo, test_data=test_data, changed_properties={"MT": mt}),
        ):
            assert not await network.async_discover_network()
