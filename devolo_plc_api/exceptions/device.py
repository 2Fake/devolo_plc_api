"""Exceptions that can occur when communicating with a devolo device."""


class DeviceNotFound(Exception):
    """The device was not found."""

    def __init__(self, ip: str, serial_number: str | None = None) -> None:
        """Initialize error."""
        if serial_number:
            super().__init__(f"The device with serial number {serial_number} was found neither at {ip} nor elsewhere.")
        else:
            super().__init__(f"The device {ip} did not answer.")


class DeviceCommunicationError(Exception):
    """Communication with the device failed."""


class DeviceUnavailable(DeviceCommunicationError):
    """The device is not available, e.g. in standby."""

    def __init__(self) -> None:
        """Initialize error."""
        super().__init__("The device is currently not available. Maybe on standby?")


class DeviceRequestRejected(DeviceCommunicationError):
    """
    The device rejected the request. Repeating it will not help.

    :param status_code: HTTP status code the device answered with, None if it redirected in a loop
    """

    def __init__(self, status_code: int | None = None) -> None:
        """Initialize error."""
        reason = f"HTTP status {status_code}" if status_code else "too many redirects"
        super().__init__(f"The device rejected the request: {reason}.")


class DevicePasswordProtected(Exception):
    """The device is password protected."""

    def __init__(self) -> None:
        """Initialize error."""
        super().__init__("The used password is wrong.")
