"""Test communicating with a the device API."""

from __future__ import annotations

import asyncio
from hashlib import sha256
from http import HTTPStatus
from typing import TYPE_CHECKING

import pytest
from httpx2 import ConnectTimeout

from devolo_plc_api.device_api.factoryreset_pb2 import FactoryResetStart
from devolo_plc_api.device_api.ledsettings_pb2 import LedSettingsGet, LedSettingsSetResponse
from devolo_plc_api.device_api.multiap_pb2 import WifiMultiApGetResponse
from devolo_plc_api.device_api.restart_pb2 import RestartResponse, UptimeGetResponse
from devolo_plc_api.device_api.support_pb2 import SupportInfoDump, SupportInfoDumpResponse
from devolo_plc_api.device_api.updatefirmware_pb2 import UpdateFirmwareCheck, UpdateFirmwareStart
from devolo_plc_api.device_api.wifinetwork_pb2 import (
    WifiConnectedStationsGet,
    WifiGuestAccessGet,
    WifiGuestAccessSetResponse,
    WifiNeighborAPsGet,
    WifiRepeatedAPsGet,
    WifiRepeaterWpsClonePbcStart,
    WifiResult,
    WifiWpsPbcStart,
)
from devolo_plc_api.exceptions import (
    DeviceCommunicationError,
    DevicePasswordProtected,
    DeviceRequestRejected,
    DeviceUnavailable,
    FeatureNotSupported,
)

from .mocks.protected_device import MockProtectedDevice

if TYPE_CHECKING:
    from pytest_httpx2 import HTTPXMock

    from devolo_plc_api.device_api import ConnectedStationInfo, DeviceApi, NeighborAPInfo, RepeatedAPInfo, SupportInfoItem


class TestDeviceApi:
    """Test devolo_plc_api.device_api.deviceapi.DeviceApi class."""

    @pytest.mark.parametrize("feature", ["[]"])
    def test_unsupported_feature(self, sync_device_api: DeviceApi):
        """Test raising on using unsupported feature."""
        with pytest.raises(FeatureNotSupported):
            sync_device_api.get_led_setting()

    @pytest.mark.parametrize("feature", [""])
    def test_feature(self, device_api: DeviceApi):
        """Test list of default features."""
        assert device_api.features == ["reset", "update", "led", "intmtg"]

    @pytest.mark.asyncio
    @pytest.mark.parametrize("feature", ["led"])
    async def test_hashed_password(self, device_api: DeviceApi, httpx2_mock: HTTPXMock):
        """Test that a device expecting the hashed password can be used, also with simultaneous requests."""
        device_api.password = "password"
        device = MockProtectedDevice(sha256(b"password").hexdigest())
        httpx2_mock.add_callback(device, is_reusable=True)
        assert await asyncio.gather(device_api.async_get_led_setting(), device_api.async_get_led_setting()) == [True, True]

        requests = len(httpx2_mock.get_requests())
        assert await device_api.async_get_led_setting()
        assert len(httpx2_mock.get_requests()) - requests == 2  # The hash is known, so only the digest challenge is added

    @pytest.mark.asyncio
    @pytest.mark.parametrize("feature", ["led"])
    async def test_password_temporarily_rejected(self, device_api: DeviceApi, httpx2_mock: HTTPXMock):
        """Test that the correct password still works after the device rejected it for a while."""
        device_api.password = "password"
        device = MockProtectedDevice(None)
        httpx2_mock.add_callback(device, is_reusable=True)
        with pytest.raises(DevicePasswordProtected):
            await device_api.async_get_led_setting()

        device.password = "password"
        assert await device_api.async_get_led_setting()

    @pytest.mark.asyncio
    @pytest.mark.parametrize("feature", ["led"])
    async def test_change_password_while_requesting(self, device_api: DeviceApi, httpx2_mock: HTTPXMock):
        """Test that a password set during a request is not overwritten by the hash of the former one."""
        device_api.password = "password"
        device = MockProtectedDevice(sha256(b"password").hexdigest())
        httpx2_mock.add_callback(device, is_reusable=True)
        request = asyncio.create_task(device_api.async_get_led_setting())
        await asyncio.sleep(0.05)
        device_api.password = "new_password"
        assert await request

        device.password = "new_password"
        assert await device_api.async_get_led_setting()

    @pytest.mark.asyncio
    @pytest.mark.parametrize("feature", ["wifi1"])
    @pytest.mark.parametrize(
        "status_code", [HTTPStatus.SERVICE_UNAVAILABLE, HTTPStatus.REQUEST_TIMEOUT, HTTPStatus.TOO_MANY_REQUESTS]
    )
    async def test_temporary_http_error(self, device_api: DeviceApi, httpx2_mock: HTTPXMock, status_code: HTTPStatus):
        """Test raising DeviceUnavailable after retrying, if the device answers with a temporary HTTP error."""
        httpx2_mock.add_response(status_code=status_code, is_reusable=True)
        with pytest.raises(DeviceUnavailable):
            await device_api.async_get_wifi_connected_station()
        assert len(httpx2_mock.get_requests()) == 3

    @pytest.mark.asyncio
    @pytest.mark.parametrize("feature", ["wifi1"])
    @pytest.mark.parametrize("status_code", [HTTPStatus.BAD_REQUEST, HTTPStatus.NOT_FOUND])
    async def test_request_rejected(self, device_api: DeviceApi, httpx2_mock: HTTPXMock, status_code: HTTPStatus):
        """Test raising DeviceRequestRejected without retrying, if the device rejects the request."""
        httpx2_mock.add_response(status_code=status_code)
        with pytest.raises(DeviceRequestRejected, match=str(status_code.value)) as exc_info:
            await device_api.async_get_wifi_connected_station()
        assert isinstance(exc_info.value, DeviceCommunicationError)
        assert not isinstance(exc_info.value, DeviceUnavailable)
        assert len(httpx2_mock.get_requests()) == 1

    @pytest.mark.asyncio
    @pytest.mark.parametrize("feature", ["wifi1"])
    async def test_follow_redirect(
        self, device_api: DeviceApi, httpx2_mock: HTTPXMock, connected_station: ConnectedStationInfo
    ):
        """Test following redirects of the device."""
        new_url = "http://192.0.2.1/redirected"
        httpx2_mock.add_response(status_code=HTTPStatus.TEMPORARY_REDIRECT, headers={"Location": new_url})
        wifi_connected_stations_get = WifiConnectedStationsGet(connected_stations=[connected_station])
        httpx2_mock.add_response(url=new_url, content=wifi_connected_stations_get.SerializeToString())
        assert await device_api.async_get_wifi_connected_station() == [connected_station]

    @pytest.mark.asyncio
    @pytest.mark.parametrize("feature", ["wifi1"])
    async def test_too_many_redirects(self, device_api: DeviceApi, httpx2_mock: HTTPXMock):
        """Test raising DeviceRequestRejected without retrying, if the device redirects in a loop."""
        httpx2_mock.add_response(status_code=HTTPStatus.TEMPORARY_REDIRECT, headers={"Location": "/loop"}, is_reusable=True)
        with pytest.raises(DeviceRequestRejected, match="too many redirects"):
            await device_api.async_get_wifi_connected_station()

    @pytest.mark.asyncio
    @pytest.mark.parametrize("feature", ["led"])
    async def test_async_get_led_setting(self, device_api: DeviceApi, httpx2_mock: HTTPXMock):
        """Test getting LED settings asynchronously."""
        led_setting_get = LedSettingsGet(state=LedSettingsGet.LED_ON)
        httpx2_mock.add_response(content=led_setting_get.SerializeToString())
        assert await device_api.async_get_led_setting()

    @pytest.mark.parametrize("feature", ["led"])
    def test_get_led_setting(self, sync_device_api: DeviceApi, httpx2_mock: HTTPXMock):
        """Test getting LED settings synchronously."""
        led_setting_get = LedSettingsGet(state=LedSettingsGet.LED_ON)
        httpx2_mock.add_response(content=led_setting_get.SerializeToString())
        assert sync_device_api.get_led_setting()

    @pytest.mark.asyncio
    @pytest.mark.parametrize("feature", ["led"])
    async def test_async_set_led_setting(self, device_api: DeviceApi, httpx2_mock: HTTPXMock):
        """Test setting LED settings asynchronously."""
        led_setting_set = LedSettingsSetResponse()
        httpx2_mock.add_response(content=led_setting_set.SerializeToString())
        assert await device_api.async_set_led_setting(enable=True)

    @pytest.mark.parametrize("feature", ["led"])
    def test_set_led_setting(self, sync_device_api: DeviceApi, httpx2_mock: HTTPXMock):
        """Test setting LED settings synchronously."""
        led_setting_set = LedSettingsSetResponse()
        httpx2_mock.add_response(content=led_setting_set.SerializeToString())
        assert sync_device_api.set_led_setting(enable=True)

    @pytest.mark.asyncio
    @pytest.mark.parametrize("feature", ["multiap"])
    async def test_async_get_wifi_multi_ap(self, device_api: DeviceApi, httpx2_mock: HTTPXMock):
        """Test setting LED settings asynchronously."""
        multi_ap_details = WifiMultiApGetResponse(enabled=True)
        httpx2_mock.add_response(content=multi_ap_details.SerializeToString())
        details = await device_api.async_get_wifi_multi_ap()
        assert details.enabled

    @pytest.mark.parametrize("feature", ["multiap"])
    def test_get_wifi_multi_ap(self, sync_device_api: DeviceApi, httpx2_mock: HTTPXMock):
        """Test setting LED settings synchronously."""
        multi_ap_details = WifiMultiApGetResponse(enabled=True)
        httpx2_mock.add_response(content=multi_ap_details.SerializeToString())
        details = sync_device_api.get_wifi_multi_ap()
        assert details.enabled

    @pytest.mark.asyncio
    @pytest.mark.parametrize("feature", ["repeater0"])
    async def test_async_get_wifi_repeated_access_points(
        self, device_api: DeviceApi, httpx2_mock: HTTPXMock, repeated_ap: RepeatedAPInfo
    ):
        """Test getting AP settings asynchronously."""
        wifi_repeated_accesspoints_get = WifiRepeatedAPsGet(repeated_aps=[repeated_ap])
        httpx2_mock.add_response(content=wifi_repeated_accesspoints_get.SerializeToString())
        wifi_repeated_access_points = await device_api.async_get_wifi_repeated_access_points()
        assert wifi_repeated_access_points == [repeated_ap]

    @pytest.mark.parametrize("feature", ["repeater0"])
    def test_get_wifi_repeated_access_points(
        self, sync_device_api: DeviceApi, httpx2_mock: HTTPXMock, repeated_ap: RepeatedAPInfo
    ):
        """Test getting AP settings synchronously."""
        wifi_repeated_accesspoints_get = WifiRepeatedAPsGet(repeated_aps=[repeated_ap])
        httpx2_mock.add_response(content=wifi_repeated_accesspoints_get.SerializeToString())
        wifi_repeated_access_points = sync_device_api.get_wifi_repeated_access_points()
        assert wifi_repeated_access_points == [repeated_ap]

    @pytest.mark.asyncio
    @pytest.mark.parametrize("feature", ["repeater0"])
    async def test_async_start_wps_clone(self, device_api: DeviceApi, httpx2_mock: HTTPXMock):
        """Test starting WPS clone mode asynchronously."""
        wps = WifiRepeaterWpsClonePbcStart()
        httpx2_mock.add_response(content=wps.SerializeToString())
        assert await device_api.async_start_wps_clone()

    @pytest.mark.parametrize("feature", ["repeater0"])
    def test_start_wps_clone(self, sync_device_api: DeviceApi, httpx2_mock: HTTPXMock):
        """Test starting WPS clone mode synchronously."""
        wps = WifiRepeaterWpsClonePbcStart()
        httpx2_mock.add_response(content=wps.SerializeToString())
        assert sync_device_api.start_wps_clone()

    @pytest.mark.parametrize("feature", ["reset"])
    async def test_async_factory_reset(self, device_api: DeviceApi, httpx2_mock: HTTPXMock):
        """Test factory reset asynchronously."""
        reset = FactoryResetStart()
        httpx2_mock.add_response(content=reset.SerializeToString())
        assert await device_api.async_factory_reset()

    @pytest.mark.parametrize("feature", ["reset"])
    def test_factory_reset(self, sync_device_api: DeviceApi, httpx2_mock: HTTPXMock):
        """Test factory reset synchronously."""
        reset = FactoryResetStart()
        httpx2_mock.add_response(content=reset.SerializeToString())
        assert sync_device_api.factory_reset()

    @pytest.mark.asyncio
    @pytest.mark.parametrize("feature", ["restart"])
    async def test_async_restart(self, device_api: DeviceApi, httpx2_mock: HTTPXMock):
        """Test restarting a device asynchronously."""
        restart = RestartResponse()
        httpx2_mock.add_response(content=restart.SerializeToString())
        assert await device_api.async_restart()

    @pytest.mark.parametrize("feature", ["restart"])
    def test_restart(self, sync_device_api: DeviceApi, httpx2_mock: HTTPXMock):
        """Test restarting a device synchronously."""
        restart = RestartResponse()
        httpx2_mock.add_response(content=restart.SerializeToString())
        assert sync_device_api.restart()

    @pytest.mark.asyncio
    @pytest.mark.parametrize("feature", ["restart"])
    async def test_async_uptime(self, device_api: DeviceApi, httpx2_mock: HTTPXMock, runtime: int):
        """Test getting a device's update asynchronously."""
        uptime = UptimeGetResponse(uptime=runtime)
        httpx2_mock.add_response(content=uptime.SerializeToString())
        assert await device_api.async_uptime() == runtime

    @pytest.mark.parametrize("feature", ["restart"])
    def test_uptime(self, sync_device_api: DeviceApi, httpx2_mock: HTTPXMock, runtime: int):
        """Test getting a device's update synchronously."""
        uptime = UptimeGetResponse(uptime=runtime)
        httpx2_mock.add_response(content=uptime.SerializeToString())
        assert sync_device_api.uptime() == runtime

    @pytest.mark.asyncio
    @pytest.mark.parametrize("feature", ["support"])
    async def test_async_get_support_info(self, device_api: DeviceApi, httpx2_mock: HTTPXMock, support_item: SupportInfoItem):
        """Test getting a device's support information asynchronously."""
        support_info = SupportInfoDumpResponse(info=SupportInfoDump(items=[support_item]))
        httpx2_mock.add_response(content=support_info.SerializeToString())
        assert await device_api.async_get_support_info() == support_info.info

    @pytest.mark.parametrize("feature", ["support"])
    def test_get_support_info(self, sync_device_api: DeviceApi, httpx2_mock: HTTPXMock, support_item: SupportInfoItem):
        """Test getting a device's support information synchronously."""
        support_info = SupportInfoDumpResponse(info=SupportInfoDump(items=[support_item]))
        httpx2_mock.add_response(content=support_info.SerializeToString())
        assert sync_device_api.get_support_info() == support_info.info

    @pytest.mark.asyncio
    @pytest.mark.parametrize("feature", ["update"])
    async def test_async_check_firmware_available(
        self, device_api: DeviceApi, httpx2_mock: HTTPXMock, firmware_update: UpdateFirmwareCheck
    ):
        """Test checking for firmware updates asynchronously."""
        httpx2_mock.add_response(content=firmware_update.SerializeToString())
        firmware = await device_api.async_check_firmware_available()
        assert firmware == firmware_update

    @pytest.mark.parametrize("feature", ["update"])
    def test_check_firmware_available(
        self, sync_device_api: DeviceApi, httpx2_mock: HTTPXMock, firmware_update: UpdateFirmwareCheck
    ):
        """Test checking for firmware updates synchronously."""
        httpx2_mock.add_response(content=firmware_update.SerializeToString())
        firmware = sync_device_api.check_firmware_available()
        assert firmware == firmware_update

    @pytest.mark.asyncio
    @pytest.mark.parametrize("feature", ["update"])
    async def test_async_start_firmware_update(self, device_api: DeviceApi, httpx2_mock: HTTPXMock):
        """Test firmware update asynchronously."""
        firmware_update = UpdateFirmwareStart(result=UpdateFirmwareStart.UPDATE_STARTED)
        httpx2_mock.add_response(content=firmware_update.SerializeToString())
        assert await device_api.async_start_firmware_update()

    @pytest.mark.parametrize("feature", ["update"])
    def test_start_firmware_update(self, sync_device_api: DeviceApi, httpx2_mock: HTTPXMock):
        """Test firmware update synchronously."""
        firmware_update = UpdateFirmwareStart(result=UpdateFirmwareStart.UPDATE_STARTED)
        httpx2_mock.add_response(content=firmware_update.SerializeToString())
        assert sync_device_api.start_firmware_update()

    @pytest.mark.asyncio
    @pytest.mark.parametrize("feature", ["wifi1"])
    async def test_async_get_wifi_connected_station(
        self, device_api: DeviceApi, httpx2_mock: HTTPXMock, connected_station: ConnectedStationInfo
    ):
        """Test getting connected wifi clients asynchronously."""
        wifi_connected_stations_get = WifiConnectedStationsGet(connected_stations=[connected_station])
        httpx2_mock.add_response(content=wifi_connected_stations_get.SerializeToString())
        connected_stations = await device_api.async_get_wifi_connected_station()
        assert connected_stations == [connected_station]

    @pytest.mark.parametrize("feature", ["wifi1"])
    def test_get_wifi_connected_station(
        self, sync_device_api: DeviceApi, httpx2_mock: HTTPXMock, connected_station: ConnectedStationInfo
    ):
        """Test getting connected wifi clients synchronously."""
        wifi_connected_stations_get = WifiConnectedStationsGet(connected_stations=[connected_station])
        httpx2_mock.add_response(content=wifi_connected_stations_get.SerializeToString())
        connected_stations = sync_device_api.get_wifi_connected_station()
        assert connected_stations == [connected_station]

    @pytest.mark.asyncio
    @pytest.mark.parametrize("feature", ["wifi1"])
    async def test_async_get_wifi_guest_access(self, device_api: DeviceApi, httpx2_mock: HTTPXMock):
        """Test getting wifi guest access status asynchronously."""
        wifi_guest_access_get = WifiGuestAccessGet(enabled=True)
        httpx2_mock.add_response(content=wifi_guest_access_get.SerializeToString())
        wifi_guest_access = await device_api.async_get_wifi_guest_access()
        assert wifi_guest_access == wifi_guest_access_get

    @pytest.mark.parametrize("feature", ["wifi1"])
    def test_get_wifi_guest_access(self, sync_device_api: DeviceApi, httpx2_mock: HTTPXMock):
        """Test getting wifi guest access status synchronously."""
        wifi_guest_access_get = WifiGuestAccessGet(enabled=True)
        httpx2_mock.add_response(content=wifi_guest_access_get.SerializeToString())
        wifi_guest_access = sync_device_api.get_wifi_guest_access()
        assert wifi_guest_access == wifi_guest_access_get

    @pytest.mark.asyncio
    @pytest.mark.parametrize("feature", ["wifi1"])
    async def test_async_set_wifi_guest_access(self, device_api: DeviceApi, httpx2_mock: HTTPXMock):
        """Test setting wifi guest access status asynchronously."""
        wifi_guest_access_set = WifiGuestAccessSetResponse(result=WifiResult.WIFI_SUCCESS)
        httpx2_mock.add_response(content=wifi_guest_access_set.SerializeToString())
        assert await device_api.async_set_wifi_guest_access(enable=True)

    @pytest.mark.parametrize("feature", ["wifi1"])
    def test_set_wifi_guest_access(self, sync_device_api: DeviceApi, httpx2_mock: HTTPXMock):
        """Test setting wifi guest access status synchronously."""
        wifi_guest_access_set = WifiGuestAccessSetResponse(result=WifiResult.WIFI_SUCCESS)
        httpx2_mock.add_response(content=wifi_guest_access_set.SerializeToString())
        assert sync_device_api.set_wifi_guest_access(enable=True)

    @pytest.mark.asyncio
    @pytest.mark.parametrize("feature", ["wifi1"])
    async def test_async_get_wifi_neighbor_access_points(
        self, device_api: DeviceApi, httpx2_mock: HTTPXMock, neighbor_ap: NeighborAPInfo
    ):
        """Test getting neighboring wifi access points asynchronously."""
        wifi_neighbor_accesspoints_get = WifiNeighborAPsGet(neighbor_aps=[neighbor_ap])
        httpx2_mock.add_response(content=wifi_neighbor_accesspoints_get.SerializeToString())
        wifi_neighbor_access_points = await device_api.async_get_wifi_neighbor_access_points()
        assert wifi_neighbor_access_points == [neighbor_ap]

    @pytest.mark.parametrize("feature", ["wifi1"])
    def test_get_wifi_neighbor_access_points(
        self, sync_device_api: DeviceApi, httpx2_mock: HTTPXMock, neighbor_ap: NeighborAPInfo
    ):
        """Test getting neighboring wifi access points synchronously."""
        wifi_neighbor_accesspoints_get = WifiNeighborAPsGet(neighbor_aps=[neighbor_ap])
        httpx2_mock.add_response(content=wifi_neighbor_accesspoints_get.SerializeToString())
        wifi_neighbor_access_points = sync_device_api.get_wifi_neighbor_access_points()
        assert wifi_neighbor_access_points == [neighbor_ap]

    @pytest.mark.asyncio
    @pytest.mark.parametrize("feature", ["wifi1"])
    async def test_async_start_wps(self, device_api: DeviceApi, httpx2_mock: HTTPXMock):
        """Test starting WPS asynchronously."""
        wps = WifiWpsPbcStart(result=WifiResult.WIFI_SUCCESS)
        httpx2_mock.add_response(content=wps.SerializeToString())
        assert await device_api.async_start_wps()

    @pytest.mark.parametrize("feature", ["wifi1"])
    def test_start_wps(self, sync_device_api: DeviceApi, httpx2_mock: HTTPXMock):
        """Test starting WPS synchronously."""
        wps = WifiWpsPbcStart(result=WifiResult.WIFI_SUCCESS)
        httpx2_mock.add_response(content=wps.SerializeToString())
        assert sync_device_api.start_wps()

    @pytest.mark.asyncio
    @pytest.mark.parametrize("feature", ["wifi1"])
    async def test_device_unavailable(self, device_api: DeviceApi, httpx2_mock: HTTPXMock):
        """Test device being unavailable."""
        httpx2_mock.add_exception(ConnectTimeout(""), is_reusable=True)
        with pytest.raises(DeviceUnavailable):
            await device_api.async_get_wifi_connected_station()
        assert len(httpx2_mock.get_requests()) == 3

    @pytest.mark.asyncio
    @pytest.mark.parametrize("feature", ["wifi1"])
    async def test_attribute_error(self, device_api: DeviceApi):
        """Test raising on calling not existing method."""
        with pytest.raises(AttributeError):
            device_api.test()  # type: ignore[attr-defined]
