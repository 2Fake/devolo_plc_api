"""Event loop for tests, in which time passes instantly."""

import asyncio
import selectors
from typing import Any

import pytest


class _VirtualClockSelector(selectors.DefaultSelector):
    """Selector, that does not wait for timers, but advances the virtual clock instead."""

    def __init__(self) -> None:
        """Initialize the selector with the virtual clock at zero."""
        super().__init__()
        self.time = 0.0

    def select(self, timeout: float | None = None) -> list[tuple[selectors.SelectorKey, int]]:
        """Return the events ready right now. Without any, advance the virtual clock by the timeout instead of waiting."""
        events = super().select(0)
        if not events and timeout:
            self.time += timeout
        return events


class TestEventLoop(asyncio.SelectorEventLoop):
    """
    Event loop, in which waiting for a timer advances a virtual clock instead of taking real time.

    Errors nobody handled, like those of tasks nobody awaited, make closing the loop fail, so the test fails, too.
    """

    __test__ = False

    def __init__(self) -> None:
        """Initialize the event loop with the virtual clock."""
        self._clock = _VirtualClockSelector()
        self._unhandled_errors: list[dict[str, Any]] = []
        super().__init__(self._clock)

    def time(self) -> float:
        """Return the time of the virtual clock."""
        return self._clock.time

    def call_exception_handler(self, context: dict[str, Any]) -> None:
        """Remember the error nobody handled, before handling it as usual."""
        self._unhandled_errors.append(context)
        super().call_exception_handler(context)

    def close(self) -> None:
        """Close the event loop and fail, if errors were left unhandled."""
        super().close()
        if self._unhandled_errors:
            pytest.fail("\n".join(f"{context['message']}: {context.get('exception')!r}" for context in self._unhandled_errors))
