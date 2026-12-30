"""Google Protobuf client."""

from __future__ import annotations

import logging
from abc import ABC, abstractmethod
from hashlib import sha256
from http import HTTPStatus
from typing import TYPE_CHECKING, Any

from httpx2 import AsyncClient, DigestAuth, HTTPStatusError, Response, TooManyRedirects, TransportError
from tenacity import RetryCallState, retry, retry_if_exception_type, stop_after_attempt, wait_exponential

from devolo_plc_api.exceptions import DevicePasswordProtected, DeviceRequestRejected, DeviceUnavailable

if TYPE_CHECKING:
    import asyncio
    from collections.abc import Callable

    from devolo_plc_api.zeroconf import Locator, ZeroconfServiceInfo

TIMEOUT = 10.0


def _log_retry(retry_state: RetryCallState) -> None:
    """Log which request failed for which time, before it is retried."""
    _, method, sub_url, *_ = retry_state.args
    logging.getLogger("devolo_plc_api.clients.protobuf.Protobuf").debug(
        "Attempt %s of %s %s failed. Retrying in %s seconds.",
        retry_state.attempt_number,
        method,
        sub_url,
        retry_state.upcoming_sleep,
    )


class Protobuf(ABC):
    """
    Google Protobuf client as ground work.

    :param service_type: mDNS service type the API is announced as
    :param locator: Locator knowing where the device offers the API
    :param session: HTTP client session
    :param runner: Runner to call the methods synchronously in, if the device was connected synchronously
    """

    @abstractmethod
    def __init__(self, service_type: str, locator: Locator, session: AsyncClient, runner: asyncio.Runner | None) -> None:
        """Initialize the client."""
        self._logger = logging.getLogger(f"{self.__class__.__module__}.{self.__class__.__name__}")

        self.password = ""

        self._locator = locator
        self._runner = runner
        self._service_type = service_type
        self._session = session

    def __getattr__(self, attr: str) -> Callable[..., Any]:
        """Catch attempts to call methods synchronously."""

        def method(*args: Any, **kwargs: Any) -> Any:
            if not self._runner:
                raise RuntimeError(f"Use {async_method} or connect to the device synchronously to use {attr}")  # noqa: EM102, TRY003
            return self._runner.run(getattr(self, async_method)(*args, **kwargs))

        async_method = f"async_{attr}"
        if hasattr(self.__class__, async_method):
            return method
        raise AttributeError(f"{self.__class__.__name__} object has no attribute {attr}")  # noqa: EM102, TRY003

    @property
    def _info(self) -> ZeroconfServiceInfo:
        """The information the device currently announces for this API."""
        return self._locator.info[self._service_type]

    async def _async_get(self, sub_url: str, timeout: float = TIMEOUT) -> Response:
        """Query URL asynchronously."""
        return await self._async_request("GET", sub_url, None, timeout)

    async def _async_post(self, sub_url: str, content: bytes, timeout: float = TIMEOUT) -> Response:
        """Post data asynchronously."""
        return await self._async_request("POST", sub_url, content, timeout)

    @retry(
        stop=stop_after_attempt(3),
        wait=wait_exponential(multiplier=5),
        retry=retry_if_exception_type(DeviceUnavailable),
        reraise=True,
        before_sleep=_log_retry,
    )
    async def _async_request(self, method: str, sub_url: str, content: bytes | None, timeout: float) -> Response:
        """Request data asynchronously."""
        try:
            response = await self._async_send(method, sub_url, content, timeout)
            response.raise_for_status()
        except HTTPStatusError as e:
            if e.response.status_code == HTTPStatus.UNAUTHORIZED:
                raise DevicePasswordProtected from None
            if e.response.is_server_error or e.response.status_code in (
                HTTPStatus.REQUEST_TIMEOUT,
                HTTPStatus.TOO_MANY_REQUESTS,
            ):
                raise DeviceUnavailable from e
            raise DeviceRequestRejected(e.response.status_code) from e
        except TooManyRedirects as e:
            raise DeviceRequestRejected from e
        except TransportError:
            raise DeviceUnavailable from None
        else:
            return response

    async def _async_send(self, method: str, sub_url: str, content: bytes | None, timeout: float) -> Response:
        """Send a request with the password or, as old Magic LAN devices expect it, with its hash."""
        url = f"{self._info.url}{sub_url}"
        self._logger.debug("Sending %s request to %s", method, url)
        password = self.password
        for candidate in (password, sha256(password.encode("utf-8")).hexdigest()):
            response = await self._session.request(
                method,
                url,
                auth=DigestAuth("devolo", candidate),
                content=content,
                timeout=timeout,
                follow_redirects=True,
            )
            if response.status_code != HTTPStatus.UNAUTHORIZED:
                if self.password == password:  # Not changed in the meantime
                    self.password = candidate
                break
        return response
