"""Test communicating with a devolo device."""

import asyncio
import re
from unittest.mock import patch

import pytest
from httpx2 import AsyncClient, ConnectTimeout
from pytest_httpx2 import HTTPXMock
from syrupy.assertion import SnapshotAssertion

from devolo_plc_api import Device
from devolo_plc_api.exceptions import DeviceNotFound, DevicePasswordProtected, FeatureNotSupported
from devolo_plc_api.zeroconf import DEVICEAPI, PLCNETAPI, Locator

from . import DeviceType, TestData
from .mocks.protected_device import MockProtectedDevice
from .mocks.zeroconf import MockAsyncZeroconf, MockNetwork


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
    async def test_async_connect(
        self,
        mock_network: MockNetwork,
        test_data: TestData,
        unicast: list[str],
        device_type: DeviceType,
        snapshot: SnapshotAssertion,
    ):
        """Test that connecting finds the APIs, whichever answer via unicast, and disconnecting leaves nothing open."""
        device = Device(test_data.ip)
        loop = asyncio.get_running_loop()
        start = loop.time()
        await device.async_connect()
        # Only wait for the timeout, if something is missing after asking via unicast
        assert loop.time() - start == pytest.approx(0 if unicast == list(test_data.device_info) else Locator.MDNS_TIMEOUT)
        assert device == snapshot(name=device_type.name)

        await device.async_disconnect()
        assert not mock_network.browsing
        assert not mock_network.open_zeroconfs
        assert device.device
        with pytest.raises(RuntimeError, match="closed"):
            await device.device.async_get_wifi_connected_station()

    @pytest.mark.asyncio
    @pytest.mark.usefixtures("mock_network")
    async def test_async_connect_not_found(self):
        """Test that an exception is raised after asking via unicast and via multicast, if no device is there."""
        loop = asyncio.get_running_loop()
        start = loop.time()
        with pytest.raises(DeviceNotFound):
            await Device("192.0.2.2").async_connect()
        assert loop.time() - start == pytest.approx(2 * Locator.MDNS_TIMEOUT)  # Unicast and multicast

    @pytest.mark.asyncio
    @pytest.mark.parametrize(
        ("ip", "timeout", "error"),
        [
            ("192.0.2.2", None, DeviceNotFound),
            ("192.0.2.2", 1, TimeoutError),
            ("192.0.2.1", 1, TimeoutError),
            ("192.0.2.256", None, DeviceNotFound),
        ],
        ids=["not_found", "cancelled", "cancelled_waiting_for_plcnetapi", "invalid_ip"],
    )
    async def test_async_connect_fails(
        self, mock_network: MockNetwork, test_data: TestData, ip: str, timeout: float | None, error: type[Exception]
    ):
        """Test that nothing is left open, if the device is not found or the caller does not want to wait any longer."""
        del test_data.device_info[PLCNETAPI]
        session = AsyncClient()
        with patch("devolo_plc_api.device.AsyncClient", return_value=session), pytest.raises(error):
            async with asyncio.timeout(timeout):
                await Device(ip).async_connect()
        assert session.is_closed
        assert not mock_network.browsing
        assert not mock_network.open_zeroconfs

    @pytest.mark.asyncio
    async def test_async_disconnect_not_connected(self, test_data: TestData):
        """Test that disconnecting does not raise an exception, if the device was never connected."""
        await Device(test_data.ip).async_disconnect()

    def test_connect_not_found(self, mock_network: MockNetwork):
        """Test that the event loop is closed as well, if the device is not found when connecting synchronously."""
        with pytest.raises(DeviceNotFound):
            Device("192.0.2.2").connect()
        assert mock_network.browsers
        assert all(browser.loop.is_closed() for browser in mock_network.browsers)

    @pytest.mark.asyncio
    async def test_reconnect(self, mock_network: MockNetwork, test_data: TestData, httpx2_mock: HTTPXMock):
        """Test connecting the same device again, after its firmware was updated and after it was switched off."""
        device = Device(test_data.ip)
        async with device:
            assert device.firmware_version == test_data.device_info[DEVICEAPI].properties["FirmwareVersion"]

        test_data.device_info[DEVICEAPI].properties["FirmwareVersion"] = "5.6.0"
        async with device:
            assert device.firmware_version == "5.6.0"

        mock_network.devices.remove(test_data)
        with pytest.raises(DeviceNotFound):
            await device.async_connect()

        mock_network.devices.append(test_data)
        async with device:
            assert device.device
            httpx2_mock.add_response()
            assert await device.device.async_get_wifi_connected_station() == []
        assert not mock_network.browsing
        assert not mock_network.open_zeroconfs

    @pytest.mark.asyncio
    @pytest.mark.parametrize("wrapped", [True, False], ids=["AsyncZeroconf", "Zeroconf"])
    async def test_shared_instances(
        self, mock_network: MockNetwork, test_data: TestData, httpx2_mock: HTTPXMock, wrapped: bool
    ):
        """Test that a session and a zeroconf instance given are used, but not closed."""
        zeroconf = MockAsyncZeroconf(network=mock_network)
        async with AsyncClient(headers={"User-Agent": "shared"}) as session:
            device = Device(test_data.ip, zeroconf_instance=zeroconf if wrapped else zeroconf.zeroconf)
            await device.async_connect(session_instance=session)
            assert device.device
            httpx2_mock.add_response(match_headers={"User-Agent": "shared"})
            assert await device.device.async_get_wifi_connected_station() == []
            await device.async_disconnect()
            assert not session.is_closed
        assert not mock_network.browsing
        assert mock_network.open_zeroconfs == mock_network.zeroconfs

    @pytest.mark.asyncio
    async def test_async_context_manager(self, mock_network: MockNetwork, test_data: TestData, httpx2_mock: HTTPXMock):
        """Test using a device in the async context manager."""
        async with Device(test_data.ip) as device:
            assert device.plcnet
            httpx2_mock.add_response()
            assert await device.plcnet.async_identify_device_start()
        assert not mock_network.browsing
        assert not mock_network.open_zeroconfs

    def test_context_manager(self, mock_network: MockNetwork, test_data: TestData, httpx2_mock: HTTPXMock):
        """Test using a device in the sync context manager."""
        with Device(test_data.ip) as device:
            assert device.plcnet
            httpx2_mock.add_response()
            assert device.plcnet.identify_device_start()
        assert not mock_network.browsing
        assert not mock_network.open_zeroconfs

    @pytest.mark.asyncio
    @pytest.mark.usefixtures("mock_network")
    async def test_sync_call_connected_asynchronously(self, test_data: TestData):
        """Test that calling the APIs synchronously requires connecting synchronously."""
        async with Device(test_data.ip) as device:
            assert device.plcnet
            with pytest.raises(RuntimeError, match="async_identify_device_start"):
                device.plcnet.identify_device_start()

    @pytest.mark.asyncio
    @pytest.mark.usefixtures("mock_network")
    async def test_set_password(self, test_data: TestData, httpx2_mock: HTTPXMock):
        """Test that both APIs use the password, whether it is set before or after connecting."""
        protected_device = MockProtectedDevice("secret")
        httpx2_mock.add_callback(protected_device, is_reusable=True)
        device = Device(test_data.ip)
        device.password = "secret"
        async with device:
            assert device.device
            assert device.plcnet
            assert await device.device.async_get_wifi_connected_station() == []
            assert await device.plcnet.async_identify_device_start()

            protected_device.password = device.password = "super_secret"
            assert await device.device.async_get_wifi_connected_station() == []
            assert await device.plcnet.async_identify_device_start()

    @pytest.mark.asyncio
    @pytest.mark.usefixtures("mock_network")
    async def test_no_password(self, test_data: TestData, httpx2_mock: HTTPXMock):
        """Test that no password can be set, which is sufficient until the device gets protected by one."""
        async with Device(test_data.ip) as device:
            device.password = None
            assert device.device
            assert device.plcnet
            assert device.device.password == device.plcnet.password == ""

            httpx2_mock.add_response()
            assert await device.device.async_get_wifi_connected_station() == []
            httpx2_mock.add_response()
            assert await device.plcnet.async_identify_device_start()

            httpx2_mock.add_callback(MockProtectedDevice("secret"), is_reusable=True)
            with pytest.raises(DevicePasswordProtected):
                await device.device.async_get_wifi_connected_station()

    @pytest.mark.asyncio
    @pytest.mark.parametrize("unicast", [[]], ids=["multicast"])
    async def test_async_disconnect_while_asking_other_devices(
        self, mock_network: MockNetwork, test_data: TestData, other_device: TestData
    ):
        """Test that disconnecting stops asking other devices found via multicast, which do not answer, at once."""
        mock_network.devices.append(other_device)
        mock_network.silent.append(other_device)
        loop = asyncio.get_running_loop()
        async with Device(test_data.ip):
            await asyncio.sleep(0.1)
            assert mock_network.questions
            start = loop.time()
        assert loop.time() == start
        questions = mock_network.questions
        await asyncio.sleep(1)
        assert mock_network.questions == questions

    @pytest.mark.asyncio
    async def test_device_leaves(self, mock_network: MockNetwork, test_data: TestData, httpx2_mock: HTTPXMock):
        """Test that a device leaving the network, e.g. to restart, is not asked and can be used again afterwards."""
        async with Device(test_data.ip) as device:
            await mock_network.leave(test_data)
            assert mock_network.questions == 0

            mock_network.devices.append(test_data)
            await mock_network.announce(test_data)
            assert device.device
            httpx2_mock.add_response()
            assert await device.device.async_get_wifi_connected_station() == []

    @pytest.mark.asyncio
    @pytest.mark.usefixtures("mock_network")
    async def test_serial_number_not_found(self, test_data: TestData, other_device: TestData):
        """Test that a different device at the IP address is not mistaken for the one given by serial number."""
        with pytest.raises(DeviceNotFound, match=other_device.serial_number):
            await Device(test_data.ip, serial_number=other_device.serial_number).async_connect()

    @pytest.mark.asyncio
    @pytest.mark.usefixtures("mock_network")
    async def test_serial_number_new_ip(self, test_data: TestData, httpx2_mock: HTTPXMock):
        """Test that a device given by serial number is found, if its IP address changed since the last time."""
        async with Device("192.0.2.2", serial_number=test_data.serial_number) as device:
            assert device.ip == test_data.ip
            assert device.device
            assert device.plcnet
            httpx2_mock.add_response(url=re.compile(rf"http://{test_data.ip}[:/].*/WifiConnectedStationsGet"))
            assert await device.device.async_get_wifi_connected_station() == []
            httpx2_mock.add_response(url=re.compile(rf"http://{test_data.ip}[:/].*/IdentifyDeviceStart"))
            assert await device.plcnet.async_identify_device_start()

    @pytest.mark.asyncio
    async def test_serial_number_ip_reassigned(self, mock_network: MockNetwork, test_data: TestData, other_device: TestData):
        """Test that a device given by serial number is found, if a different one got its former IP address."""
        mock_network.devices.append(other_device)
        async with Device(other_device.ip, serial_number=test_data.serial_number) as device:
            assert device.ip == test_data.ip
            assert device.mac == test_data.device_info[PLCNETAPI].properties["PlcMacAddress"]

    @pytest.mark.asyncio
    async def test_new_ip(
        self, mock_network: MockNetwork, test_data: TestData, other_device: TestData, httpx2_mock: HTTPXMock
    ):
        """Test that a connected device is followed to a new IP address, even if a different one takes the former address."""
        async with Device(test_data.ip) as device:
            assert device.device
            assert device.plcnet
            # The device is gone, so this request is retried until the device is back
            httpx2_mock.add_exception(ConnectTimeout(""), url=re.compile(rf"http://{test_data.ip}[:/]"))
            request = asyncio.create_task(device.device.async_get_wifi_connected_station())
            await asyncio.sleep(1)

            other_device.ip = test_data.ip
            test_data.ip = "192.0.2.3"
            mock_network.devices.append(other_device)
            await mock_network.announce(other_device)
            assert device.serial_number == test_data.serial_number

            await mock_network.announce(test_data)
            assert device.ip == test_data.ip
            assert device.mac == test_data.device_info[PLCNETAPI].properties["PlcMacAddress"]
            httpx2_mock.add_response(url=re.compile(rf"http://{test_data.ip}[:/].*/WifiConnectedStationsGet"))
            assert await request == []
            httpx2_mock.add_response(url=re.compile(rf"http://{test_data.ip}[:/].*/IdentifyDeviceStart"))
            assert await device.plcnet.async_identify_device_start()

    @pytest.mark.asyncio
    async def test_firmware_update(self, mock_network: MockNetwork, test_data: TestData, httpx2_mock: HTTPXMock):
        """Test that a connected device reflects a new firmware bringing a new path and a new feature."""
        async with Device(test_data.ip) as device:
            assert device.device
            with pytest.raises(FeatureNotSupported):
                await device.device.async_get_led_setting()

            test_data.device_info[DEVICEAPI].properties.update(
                {"FirmwareVersion": "5.6.0", "Features": "wifi1,led", "Path": "fedcba0987654321"}
            )
            await mock_network.announce(test_data)
            assert device.firmware_version == "5.6.0"
            httpx2_mock.add_response(url=re.compile(r"http://.*/fedcba0987654321/.*/LedSettingsGet"))
            assert await device.device.async_get_led_setting()

    @pytest.mark.asyncio
    async def test_late_plcnet_api(self, mock_network: MockNetwork, test_data: TestData, httpx2_mock: HTTPXMock):
        """Test that the plcnet API can be used, if it shows up after connecting, e.g. because the device is still starting."""
        plcnet = test_data.device_info.pop(PLCNETAPI)
        async with Device(test_data.ip) as device:
            assert device.device
            assert device.plcnet is None

            test_data.device_info[PLCNETAPI] = plcnet
            await mock_network.announce(test_data)
            assert device.plcnet
            httpx2_mock.add_response()
            assert await device.plcnet.async_identify_device_start()

    @pytest.mark.asyncio
    async def test_incomplete_answer(self, mock_network: MockNetwork, test_data: TestData, httpx2_mock: HTTPXMock):
        """Test that a connected device stays usable, if it answers without the properties of its APIs."""
        async with Device(test_data.ip) as device:
            for info in test_data.device_info.values():
                info.properties = {}
            await mock_network.announce(test_data)
            assert device.device
            assert device.plcnet
            httpx2_mock.add_response(is_reusable=True)
            assert await device.device.async_get_wifi_connected_station() == []
            assert await device.plcnet.async_identify_device_start()
