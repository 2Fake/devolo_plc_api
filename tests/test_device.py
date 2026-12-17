"""Test communicating with a devolo device."""

import asyncio
from functools import partial
from unittest.mock import AsyncMock, Mock, patch

import pytest
from pytest_httpx2 import HTTPXMock
from syrupy.assertion import SnapshotAssertion
from zeroconf import ServiceStateChange

from devolo_plc_api.device import Device
from devolo_plc_api.device_api import SERVICE_TYPE as DEVICEAPI
from devolo_plc_api.exceptions import DeviceNotFound
from devolo_plc_api.plcnet_api import SERVICE_TYPE as PLCNETAPI
from devolo_plc_api.plcnet_api.identifydevice_pb2 import IdentifyDeviceResponse

from . import DeviceType, TestData
from .mocks.zeroconf import MockAsyncServiceBrowser, MockAsyncServiceInfo, MockAsyncZeroconf


@pytest.mark.usefixtures("block_communication")
class TestDevice:
    """Test devolo_plc_api.device.Device class."""

    @pytest.mark.asyncio
    @pytest.mark.parametrize(
        ("device_type", "unicast"),
        [
            (DeviceType.PLC, [DEVICEAPI, PLCNETAPI]),
            (DeviceType.PLC, [DEVICEAPI]),
            (DeviceType.PLC, [PLCNETAPI]),
            (DeviceType.PLC, []),
            (DeviceType.REPEATER, [DEVICEAPI]),
            (DeviceType.REPEATER, []),
        ],
        ids=[
            "plc-unicast_both",
            "plc-unicast_deviceapi",
            "plc-unicast_plcnetapi",
            "plc-unicast_none",
            "repeater-unicast_deviceapi",
            "repeater-unicast_none",
        ],
    )
    @pytest.mark.usefixtures("http_client", "service_browser")
    async def test_async_connect(self, mock_device: Device, device_type: DeviceType, snapshot: SnapshotAssertion):
        """Test that connecting collects information from APIs, whichever answer via unicast, and disconnecting cleans up."""
        await mock_device.async_connect()
        connected = mock_device._connected
        assert connected
        assert mock_device == snapshot(name=device_type.name)
        await mock_device.async_disconnect()
        connected = mock_device._connected
        assert not connected
        assert mock_device._zeroconf.async_close.call_count == 1  # type: ignore[attr-defined]
        assert mock_device._session.aclose.call_count == 1  # type: ignore[attr-defined]

        await mock_device.async_connect(session_instance=AsyncMock())
        connected = mock_device._connected
        assert connected
        assert mock_device == snapshot(name=f"{device_type.name}_session_instance", diff=device_type.name)
        await mock_device.async_disconnect()
        connected = mock_device._connected
        assert not connected
        assert mock_device._zeroconf.async_close.call_count == 1  # type: ignore[attr-defined]
        assert mock_device._session.aclose.call_count == 0  # type: ignore[attr-defined]

    @pytest.mark.asyncio
    @pytest.mark.usefixtures("service_browser")
    async def test_async_connect_not_found(self):
        """Test that an exception is raised after asking via unicast and via multicast, if no device is there."""
        loop = asyncio.get_running_loop()
        start = loop.time()
        device = Device(ip="192.0.2.2")
        with pytest.raises(DeviceNotFound):
            await device.async_connect()
        assert not device._connected
        assert loop.time() - start == pytest.approx(2 * Device.MDNS_TIMEOUT * 0.01)  # Unicast and multicast

    @pytest.mark.usefixtures("service_browser")
    def test_connect(self, mock_device: Device, httpx2_mock: HTTPXMock):
        """Test using a device synchronously: connecting, calling its APIs and disconnecting."""
        mock_device.connect()
        connected = mock_device._connected
        assert connected
        assert mock_device.plcnet
        httpx2_mock.add_response(content=IdentifyDeviceResponse().SerializeToString())
        assert mock_device.plcnet.identify_device_start()
        mock_device.disconnect()
        connected = mock_device._connected
        assert not connected
        browser = mock_device._browser
        assert isinstance(browser, MockAsyncServiceBrowser)
        assert browser.cancelled_in is browser.started_in

    @pytest.mark.asyncio
    @pytest.mark.usefixtures("service_browser")
    async def test_sync_call_connected_asynchronously(self, mock_device: Device):
        """Test that calling the APIs synchronously requires connecting synchronously."""
        await mock_device.async_connect()
        assert mock_device.plcnet
        with pytest.raises(RuntimeError, match="async_identify_device_start"):
            mock_device.plcnet.identify_device_start()
        await mock_device.async_disconnect()

    @pytest.mark.asyncio
    @pytest.mark.usefixtures("service_browser")
    async def test_set_password(self, mock_device: Device):
        """Test setting a device password is also reflected in the APIs."""
        await mock_device.async_connect()
        assert mock_device.device
        assert mock_device.plcnet
        mock_device.password = "super_secret"
        assert mock_device.device.password == "super_secret"
        assert mock_device.plcnet.password == "super_secret"

    @pytest.mark.asyncio
    @pytest.mark.usefixtures("service_browser")
    async def test_async_context_manager(self, test_data: TestData):
        """Test the async context manager."""
        async with Device(test_data.ip) as device:
            connected = device._connected
            assert connected
        connected = device._connected
        assert not connected

    @pytest.mark.usefixtures("service_browser")
    def test_context_manager(self, test_data: TestData):
        """Test the sync context manager."""
        with Device(test_data.ip) as device:
            connected = device._connected
            assert connected
        connected = device._connected
        assert not connected
        browser = device._browser
        assert isinstance(browser, MockAsyncServiceBrowser)
        assert browser.cancelled_in is browser.started_in

    @pytest.mark.asyncio
    @pytest.mark.usefixtures("http_client")
    async def test_async_disconnect_while_asking_other_devices(self, test_data: TestData):
        """Test that disconnecting stops asking other devices found via multicast, which do not answer."""
        zeroconf = MockAsyncZeroconf()
        with patch(
            "devolo_plc_api.device.AsyncServiceBrowser",
            partial(MockAsyncServiceBrowser, test_data=test_data, unicast=[], others=["other"]),
        ):
            device = Device(ip=test_data.ip, zeroconf_instance=zeroconf)  # type: ignore[arg-type]
            await device.async_connect()
            await device.async_disconnect()
            send = zeroconf.zeroconf.async_send
            assert isinstance(send, Mock)
            asked = send.call_count
            await asyncio.sleep(1)
        assert send.call_count == asked

    @pytest.mark.asyncio
    async def test_state_change_removed(self, mock_device: Device):
        """Test that service information are not processed on state change to removed."""
        with (
            patch("devolo_plc_api.device.Device._retry_zeroconf_info"),
            patch("devolo_plc_api.device.Device._get_service_info") as gsi,
        ):
            mock_device._state_change(Mock(), PLCNETAPI, PLCNETAPI, ServiceStateChange.Removed)
            assert gsi.call_count == 0

    @pytest.mark.asyncio
    @pytest.mark.usefixtures("service_browser")
    async def test_async_connect_serial_number(self, test_data: TestData):
        """Test that a device given by serial number is found by it instead of by its IP address."""
        with pytest.raises(DeviceNotFound, match="9876543210987654"):
            await Device(ip=test_data.ip, serial_number="9876543210987654").async_connect()

        serial_number = test_data.device_info[DEVICEAPI].properties["SN"]
        async with Device(ip="192.0.2.2", serial_number=serial_number) as device:
            assert device.ip == test_data.ip
            assert device.device
            assert device.device.url.startswith(f"http://{test_data.ip}:")
            assert device.plcnet
            assert device.plcnet.url.startswith(f"http://{test_data.ip}:")

    @pytest.mark.asyncio
    @pytest.mark.usefixtures("service_browser")
    async def test_follow_device(self, mock_device: Device, test_data: TestData):
        """Test that the APIs follow the device, if it announces a new IP address or path, but not a different device."""
        await mock_device.async_connect()
        mock_device.password = "super_secret"
        serial_number = mock_device.serial_number

        # A different device at the IP address: its device API is ignored, its plcnet API is taken over until the device moves
        different_device = partial(
            MockAsyncServiceInfo,
            test_data=test_data,
            changed_properties={"SN": "9876543210987654", "PlcMacAddress": "AABBCCDDEE00"},
        )
        with patch("devolo_plc_api.device.AsyncServiceInfo", different_device):
            await mock_device._get_service_info(Mock(), DEVICEAPI, DEVICEAPI)
            await mock_device._get_service_info(Mock(), PLCNETAPI, PLCNETAPI)
        assert mock_device.serial_number == serial_number
        assert mock_device.mac == "AABBCCDDEE00"

        moved_device = partial(
            MockAsyncServiceInfo,
            test_data=test_data,
            parsed_addresses=["192.0.2.3"],
            changed_properties={"Path": "fedcba0987654321"},
        )
        with patch("devolo_plc_api.device.AsyncServiceInfo", moved_device):
            await mock_device._get_service_info(Mock(), PLCNETAPI, PLCNETAPI)  # Ignored, as the device API did not move yet
            assert mock_device.mac == "AABBCCDDEE00"
            await mock_device._get_service_info(Mock(), DEVICEAPI, DEVICEAPI)
            await asyncio.sleep(0)  # The plcnet API is found after the device API
            await asyncio.gather(*mock_device._background_tasks)

        assert mock_device.ip == "192.0.2.3"
        assert mock_device.mac == test_data.device_info[PLCNETAPI].properties["PlcMacAddress"]
        assert mock_device.device
        assert mock_device.device.url.startswith("http://192.0.2.3:")
        assert "/fedcba0987654321/" in mock_device.device.url
        assert mock_device.device.password == "super_secret"
        assert mock_device.plcnet
        assert mock_device.plcnet.url.startswith("http://192.0.2.3:")
        assert mock_device.plcnet.password == "super_secret"
        await mock_device.async_disconnect()
