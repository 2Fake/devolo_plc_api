"""Test communicating with a the plcnet API."""

from http import HTTPStatus

import pytest
from httpx2 import ConnectTimeout
from pytest_httpx2 import HTTPXMock

from devolo_plc_api.exceptions import DevicePasswordProtected, DeviceUnavailable
from devolo_plc_api.plcnet_api import LogicalNetwork, PlcNetApi
from devolo_plc_api.plcnet_api.getnetworkoverview_pb2 import GetNetworkOverview
from devolo_plc_api.plcnet_api.identifydevice_pb2 import IdentifyDeviceResponse
from devolo_plc_api.plcnet_api.pairdevice_pb2 import PairDeviceStart
from devolo_plc_api.plcnet_api.setuserdevicename_pb2 import SetUserDeviceNameResponse


class TestPlcApi:
    """Test devolo_plc_api.plcnet_api.plcnetapi.PlcNetApi class."""

    @pytest.mark.asyncio
    async def test_wrong_password(self, plcnet_api: PlcNetApi, httpx2_mock: HTTPXMock):
        """Test raising DevicePasswordProtected, if the device rejects the password."""
        httpx2_mock.add_response(status_code=HTTPStatus.UNAUTHORIZED, is_reusable=True)
        with pytest.raises(DevicePasswordProtected):
            await plcnet_api.async_set_user_device_name("Test")

    @pytest.mark.asyncio
    async def test_async_get_network_overview(self, plcnet_api: PlcNetApi, httpx2_mock: HTTPXMock, network: LogicalNetwork):
        """Test getting the network overview asynchronously."""
        network_overview = GetNetworkOverview(network=network)
        httpx2_mock.add_response(content=network_overview.SerializeToString())
        overview = await plcnet_api.async_get_network_overview()
        assert overview == network

    def test_get_network_overview(self, sync_plcnet_api: PlcNetApi, httpx2_mock: HTTPXMock, network: LogicalNetwork):
        """Test getting the network overview synchronously."""
        network_overview = GetNetworkOverview(network=network)
        httpx2_mock.add_response(content=network_overview.SerializeToString())
        overview = sync_plcnet_api.get_network_overview()
        assert overview == network

    @pytest.mark.asyncio
    async def test_async_identify_device_start(self, plcnet_api: PlcNetApi, httpx2_mock: HTTPXMock):
        """Test starting identifying a device asynchronously."""
        identify_device = IdentifyDeviceResponse()
        httpx2_mock.add_response(content=identify_device.SerializeToString())
        assert await plcnet_api.async_identify_device_start()

    def test_identify_device_start(self, sync_plcnet_api: PlcNetApi, httpx2_mock: HTTPXMock):
        """Test starting identifying a device synchronously."""
        identify_device = IdentifyDeviceResponse()
        httpx2_mock.add_response(content=identify_device.SerializeToString())
        assert sync_plcnet_api.identify_device_start()

    @pytest.mark.asyncio
    async def test_async_identify_device_stop(self, plcnet_api: PlcNetApi, httpx2_mock: HTTPXMock):
        """Test stopping identifying a device asynchronously."""
        identify_device = IdentifyDeviceResponse()
        httpx2_mock.add_response(content=identify_device.SerializeToString())
        assert await plcnet_api.async_identify_device_stop()

    def test_identify_device_stop(self, sync_plcnet_api: PlcNetApi, httpx2_mock: HTTPXMock):
        """Test stopping identifying a device synchronously."""
        identify_device = IdentifyDeviceResponse()
        httpx2_mock.add_response(content=identify_device.SerializeToString())
        assert sync_plcnet_api.identify_device_stop()

    @pytest.mark.asyncio
    async def test_async_pair_device(self, plcnet_api: PlcNetApi, httpx2_mock: HTTPXMock):
        """Test pairing a device asynchronously."""
        pair_device = PairDeviceStart()
        httpx2_mock.add_response(content=pair_device.SerializeToString())
        assert await plcnet_api.async_pair_device()

    def test_pair_device(self, sync_plcnet_api: PlcNetApi, httpx2_mock: HTTPXMock):
        """Test pairing a device synchronously."""
        pair_device = PairDeviceStart()
        httpx2_mock.add_response(content=pair_device.SerializeToString())
        assert sync_plcnet_api.pair_device()

    @pytest.mark.asyncio
    async def test_async_set_user_device_name(self, plcnet_api: PlcNetApi, httpx2_mock: HTTPXMock):
        """Test setting a device name asynchronously."""
        user_device_name_set = SetUserDeviceNameResponse()
        httpx2_mock.add_response(content=user_device_name_set.SerializeToString())
        assert await plcnet_api.async_set_user_device_name("Test")

    def test_set_user_device_name(self, sync_plcnet_api: PlcNetApi, httpx2_mock: HTTPXMock):
        """Test setting a device name synchronously."""
        user_device_name_set = SetUserDeviceNameResponse()
        httpx2_mock.add_response(content=user_device_name_set.SerializeToString())
        assert sync_plcnet_api.set_user_device_name("Test")

    @pytest.mark.asyncio
    async def test_device_unavailable(self, plcnet_api: PlcNetApi, httpx2_mock: HTTPXMock):
        """Test device being unavailable."""
        httpx2_mock.add_exception(ConnectTimeout(""), is_reusable=True)
        with pytest.raises(DeviceUnavailable):
            await plcnet_api.async_get_network_overview()
        assert len(httpx2_mock.get_requests()) == 3

    @pytest.mark.asyncio
    async def test_attribute_error(self, plcnet_api: PlcNetApi):
        """Test raising on calling not existing method."""
        with pytest.raises(AttributeError):
            plcnet_api.test()  # type: ignore[attr-defined]
