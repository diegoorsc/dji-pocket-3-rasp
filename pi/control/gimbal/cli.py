"""Manual gimbal test CLI — Phase 5's first sanity check, before wiring up
the network server or joystick at all.

Usage:
    python -m pi.control.gimbal.cli --pan 0.3 --tilt 0 --duration 1
    python -m pi.control.gimbal.cli --recenter
    python -m pi.control.gimbal.cli --mock --pan 0.3   # no hardware needed
"""
from __future__ import annotations

import argparse
import logging
import time

from .driver_base import GimbalDriver
from .mock_driver import MockGimbalDriver
from .usb_driver import UsbGimbalDriver


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--mock", action="store_true", help="use MockGimbalDriver instead of real hardware")
    parser.add_argument("--host", default=None, help="override UsbGimbalDriver host")
    parser.add_argument("--port", type=int, default=None, help="override UsbGimbalDriver port")
    parser.add_argument("--pan", type=float, default=0.0, help="pan speed -1.0..1.0")
    parser.add_argument("--tilt", type=float, default=0.0, help="tilt speed -1.0..1.0")
    parser.add_argument("--duration", type=float, default=0.5, help="seconds to hold the velocity command")
    parser.add_argument("--recenter", action="store_true")
    parser.add_argument("--mode", choices=["lock", "follow", "fpv"], default=None)
    parser.add_argument("-v", "--verbose", action="store_true")
    args = parser.parse_args()

    logging.basicConfig(level=logging.DEBUG if args.verbose else logging.INFO)

    driver_kwargs = {}
    if args.host is not None:
        driver_kwargs["host"] = args.host
    if args.port is not None:
        driver_kwargs["port"] = args.port
    driver: GimbalDriver = MockGimbalDriver() if args.mock else UsbGimbalDriver(**driver_kwargs)
    driver.connect()
    try:
        if args.recenter:
            driver.recenter()
        if args.mode:
            driver.set_mode(args.mode)
        if args.pan or args.tilt:
            driver.set_velocity(args.pan, args.tilt)
            time.sleep(args.duration)
            driver.set_velocity(0.0, 0.0)
    finally:
        driver.disconnect()


if __name__ == "__main__":
    main()
