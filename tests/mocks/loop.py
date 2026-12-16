"""Event loop for tests, in which time passes instantly."""

import asyncio
import selectors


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
    """Event loop, in which waiting for a timer advances a virtual clock instead of taking real time."""

    __test__ = False

    def __init__(self) -> None:
        """Initialize the event loop with the virtual clock."""
        self._clock = _VirtualClockSelector()
        super().__init__(self._clock)

    def time(self) -> float:
        """Return the time of the virtual clock."""
        return self._clock.time
