"""Mock a devolo device, that is protected by a password."""

import asyncio
from hashlib import md5
from http import HTTPStatus
from urllib.request import parse_http_list, parse_keqv_list

from httpx2 import Request, Response


class MockProtectedDevice:
    """
    Device, that requires digest authentication and checks the password. To be used as callback of the HTTP mock.

    The password itself is never sent, but a checksum of it. So the device calculates the checksum, too, and compares.
    """

    def __init__(self, password: str | None) -> None:
        """
        Initialize the device.

        :param password: Password to accept, None to reject every password
        """
        self.password = password

    async def __call__(self, request: Request) -> Response:
        """Answer a request with an empty message, if the password is correct."""
        # Without a response time, requests sent at once would be answered one after the other instead of overlapping.
        await asyncio.sleep(0.1)
        if self.password is not None and "Authorization" in request.headers:
            auth = parse_keqv_list(parse_http_list(request.headers["Authorization"].removeprefix("Digest ")))
            user = md5(f"devolo:devolo-api:{self.password}".encode()).hexdigest()
            query = md5(f"{request.method}:{auth['uri']}".encode()).hexdigest()
            if auth["response"] == md5(f"{user}:nonce:{query}".encode()).hexdigest():
                return Response(HTTPStatus.OK)
        return Response(HTTPStatus.UNAUTHORIZED, headers={"WWW-Authenticate": 'Digest realm="devolo-api", nonce="nonce"'})
