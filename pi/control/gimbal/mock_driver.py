"""In-memory gimbal driver for developing/testing everything above the
hardware transport (network protocol, joystick curves, status UI, systemd
wiring) without a real Pocket 3 attached.
"""
from __future__ import annotations

import logging
import time

from .driver_base import GimbalDriver

logger = logging.getLogger(__name__)


class MockGimbalDriver(GimbalDriver):
    def __init__(self) -> None:
        self._connected = False
        self.last_pan = 0.0
        self.last_tilt = 0.0
        self.last_roll = 0.0
        self.last_command_ts = 0.0
        self.recenter_count = 0
        self.mode = "follow"

    def connect(self) -> None:
        self._connected = True
        logger.info("mock gimbal: connected")

    def disconnect(self) -> None:
        self._connected = False
        logger.info("mock gimbal: disconnected")

    def is_connected(self) -> bool:
        return self._connected

    def set_velocity(self, pan: float, tilt: float, roll: float = 0.0) -> None:
        self.last_pan, self.last_tilt, self.last_roll = pan, tilt, roll
        self.last_command_ts = time.monotonic()
        logger.debug("mock gimbal: velocity pan=%.3f tilt=%.3f roll=%.3f", pan, tilt, roll)

    def recenter(self) -> None:
        self.recenter_count += 1
        logger.info("mock gimbal: recenter (#%d)", self.recenter_count)

    def set_mode(self, mode: str) -> None:
        self.mode = mode
        logger.info("mock gimbal: mode=%s", mode)
