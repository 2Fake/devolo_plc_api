"""Exceptions used by the package."""

from .device import (
    DeviceCommunicationError,
    DeviceNotFound,
    DevicePasswordProtected,
    DeviceRequestRejected,
    DeviceUnavailable,
)
from .feature import FeatureNotSupported

__all__ = [
    "DeviceCommunicationError",
    "DeviceNotFound",
    "DevicePasswordProtected",
    "DeviceRequestRejected",
    "DeviceUnavailable",
    "FeatureNotSupported",
]
