"""Fixtures for network tests."""

from __future__ import annotations

from functools import partial
from typing import TYPE_CHECKING
from unittest.mock import Mock, patch

import pytest

from tests.mocks.zeroconf import MockAsyncServiceBrowser, MockAsyncServiceInfo, MockAsyncZeroconf

if TYPE_CHECKING:
    from collections.abc import Generator

    from tests import TestData


@pytest.fixture
def async_zeroconf() -> Generator[Mock, None, None]:
    """Patch zeroconf to create one AsyncZeroconf instance."""
    with patch("devolo_plc_api.network.AsyncZeroconf", return_value=MockAsyncZeroconf()) as async_zeroconf:
        yield async_zeroconf


@pytest.fixture
def discovery(
    test_data: TestData, unicast: list[str], async_zeroconf: Mock, virtual_clock_runner: None
) -> Generator[None, None, None]:
    """Let discovering the network find the device of the test data, also when discovering synchronously."""
    with (
        patch(
            "devolo_plc_api.network.AsyncServiceBrowser",
            partial(MockAsyncServiceBrowser, test_data=test_data, unicast=unicast),
        ),
        patch("devolo_plc_api.network.AsyncServiceInfo", partial(MockAsyncServiceInfo, test_data=test_data)),
    ):
        yield
