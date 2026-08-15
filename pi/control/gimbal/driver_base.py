"""Abstract gimbal driver interface.

Everything above this (network protocol, joystick curves, status UI) is
built and tested against `MockGimbalDriver`. `UsbGimbalDriver` is the only
piece that needs real Pocket 3 hardware to finish — see
docs/PROTOCOL_RESEARCH.md §4 and usb_driver.py.
"""
from __future__ import annotations

from abc import ABC, abstractmethod


class GimbalDriver(ABC):
    """One instance owns the connection to a single Pocket 3 gimbal."""

    @abstractmethod
    def connect(self) -> None:
        """Establish the underlying transport. Idempotent."""

    @abstractmethod
    def disconnect(self) -> None:
        """Tear down the underlying transport. Idempotent."""

    @abstractmethod
    def is_connected(self) -> bool:
        ...

    @abstractmethod
    def set_velocity(self, pan: float, tilt: float, roll: float = 0.0) -> None:
        """Continuous speed command. pan/tilt/roll normalized -1.0..1.0."""

    @abstractmethod
    def recenter(self) -> None:
        ...

    @abstractmethod
    def set_mode(self, mode: str) -> None:
        """mode is one of "lock", "follow", "fpv" — see cmdId 0x4C."""
