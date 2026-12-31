"""Test network discovery."""

import asyncio

import pytest

from devolo_plc_api.network import Network, async_discover_network, discover_network
from devolo_plc_api.zeroconf import DEVICEAPI

from . import TestData
from .mocks.zeroconf import MockAsyncZeroconf, MockNetwork


class TestNetwork:
    """Test devolo_plc_api.network functions."""

    @pytest.mark.asyncio
    async def test_async_discover_network(self, mock_network: MockNetwork, test_data: TestData, other_device: TestData):
        """Test discovering all devices and connecting to one of them, while nothing is left open in the network."""
        mock_network.devices.append(other_device)
        discovered = await async_discover_network()
        assert {serial_number: device.ip for serial_number, device in discovered.items()} == {
            test_data.serial_number: test_data.ip,
            other_device.serial_number: other_device.ip,
        }
        assert not mock_network.browsing
        assert not mock_network.open_zeroconfs

        async with discovered[other_device.serial_number] as device:
            assert device.serial_number == other_device.serial_number
            assert device.device
            assert device.plcnet
        assert not mock_network.browsing
        assert not mock_network.open_zeroconfs

    def test_discover_network(self, mock_network: MockNetwork, test_data: TestData):
        """Test discovering devices and connecting to one of them synchronously."""
        with discover_network()[test_data.serial_number] as device:
            assert device.ip == test_data.ip
            assert device.device
            assert device.plcnet
        assert not mock_network.browsing
        assert not mock_network.open_zeroconfs

    @pytest.mark.asyncio
    async def test_network(self, mock_network: MockNetwork, test_data: TestData, other_device: TestData):
        """Test that the devices discovered share one zeroconf instance, which is closed when leaving the network."""
        async with Network() as network:
            discovered = await network.async_discover()
            assert set(discovered) == {test_data.serial_number}
            mock_network.devices.append(other_device)
            discovered = await network.async_discover()
            assert set(discovered) == {test_data.serial_number, other_device.serial_number}

            async with discovered[test_data.serial_number] as first, discovered[other_device.serial_number] as second:
                assert first.mac != second.mac
            assert not mock_network.browsing
            assert len(mock_network.open_zeroconfs) == 1
        assert len(mock_network.zeroconfs) == 1
        assert not mock_network.open_zeroconfs

    @pytest.mark.asyncio
    async def test_network_zeroconf_instance(self, mock_network: MockNetwork, test_data: TestData):
        """Test that a zeroconf instance given is used for discovering and connecting, but not closed."""
        zeroconf = MockAsyncZeroconf(network=mock_network)
        async with Network(zeroconf_instance=zeroconf) as network:
            discovered = await network.async_discover()
            async with discovered[test_data.serial_number] as device:
                assert device.device
        assert mock_network.zeroconfs == mock_network.open_zeroconfs == [zeroconf]

    @pytest.mark.asyncio
    async def test_no_answer(self, mock_network: MockNetwork, test_data: TestData, other_device: TestData):
        """Test that a device not answering does not prevent discovering the others."""
        mock_network.devices.insert(0, other_device)
        mock_network.silent.append(other_device)
        assert set(await async_discover_network()) == {test_data.serial_number}

    @pytest.mark.asyncio
    async def test_incomplete_answer(self, mock_network: MockNetwork, test_data: TestData, other_device: TestData):
        """Test that a device answering without its properties does not prevent discovering the others."""
        other_device.device_info[DEVICEAPI].properties = {}
        mock_network.devices.insert(0, other_device)
        assert set(await async_discover_network()) == {test_data.serial_number}

    @pytest.mark.asyncio
    @pytest.mark.usefixtures("mock_network")
    async def test_duration(self):
        """Test that discovering takes the timeout."""
        loop = asyncio.get_running_loop()
        start = loop.time()
        await async_discover_network(timeout=3)
        assert loop.time() - start == pytest.approx(3)

    @pytest.mark.asyncio
    @pytest.mark.parametrize("mt", ["2600", "2601"])
    async def test_hcu(self, mock_network: MockNetwork, test_data: TestData, other_device: TestData, mt: str):
        """Test ignoring Home Control Central Units."""
        other_device.device_info[DEVICEAPI].properties["MT"] = mt
        mock_network.devices.append(other_device)
        assert set(await async_discover_network()) == {test_data.serial_number}
