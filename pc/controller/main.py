"""Phase 7/8 entrypoint: DS4 -> curves -> UDP control packets -> Pi.

Default button mapping (left stick = pan/tilt, per the brief's initial
config):
  Left stick X/Y  -> pan/tilt (proportional, deadzone + expo + slew-limited)
  L1/R1           -> speed_scale down/up (10% steps, clamped 0.1..1.0)
  Triangle        -> recenter gimbal
  Square          -> cycle mode (lock -> follow -> fpv -> lock)
  Cross           -> record start/stop toggle
  R2 (trigger)    -> zoom (proportional, released=-1 -> mapped to 0..1)

Run:
    python -m pc.controller.main --pi-host 192.168.1.50
"""
from __future__ import annotations

import argparse
import logging
import time

import os
import sys

from .curves import SlewRateLimiter, shape_axis
from .ds4_reader import DS4Reader
from .network_sender import NetworkSender

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", ".."))
from pi.control import protocol  # noqa: E402

logger = logging.getLogger(__name__)

TICK_RATE_HZ = 50
MODES = ["lock", "follow", "fpv"]


class ControllerApp:
    def __init__(
        self,
        pi_host: str,
        pi_port: int,
        deadzone: float = 0.12,
        expo: float = 0.6,
        max_accel: float = 3.0,
    ):
        self.reader = DS4Reader()
        self.sender = NetworkSender(pi_host, pi_port)
        self.deadzone = deadzone
        self.expo = expo
        self.pan_limiter = SlewRateLimiter(max_change_per_second=max_accel)
        self.tilt_limiter = SlewRateLimiter(max_change_per_second=max_accel)
        self.speed_scale = 0.5
        self.mode_index = 1  # "follow"
        self.recording = False
        self._prev_buttons: dict = {}

    def _button_pressed_edge(self, buttons: dict, name: str) -> bool:
        """True only on the frame a button transitions from up to down —
        avoids re-triggering recenter/mode/record every tick it's held."""
        now = buttons.get(name, False)
        was = self._prev_buttons.get(name, False)
        return now and not was

    def run(self) -> None:
        logger.info("connected to controller: %s", self.reader.name)
        logger.info("sending control packets to %s", self.sender._addr)
        period = 1.0 / TICK_RATE_HZ
        last_tick = time.monotonic()
        try:
            while True:
                now = time.monotonic()
                dt = now - last_tick
                last_tick = now

                state = self.reader.poll()

                pan_raw = shape_axis(state.left_x, self.deadzone, self.expo)
                tilt_raw = shape_axis(-state.left_y, self.deadzone, self.expo)  # up = positive
                pan = self.pan_limiter.update(pan_raw, dt)
                tilt = self.tilt_limiter.update(tilt_raw, dt)

                recenter = self._button_pressed_edge(state.buttons, "triangle")
                mode_changed = self._button_pressed_edge(state.buttons, "square")
                if mode_changed:
                    self.mode_index = (self.mode_index + 1) % len(MODES)
                record_toggle = self._button_pressed_edge(state.buttons, "cross")
                if record_toggle:
                    self.recording = not self.recording
                if self._button_pressed_edge(state.buttons, "r1"):
                    self.speed_scale = min(1.0, self.speed_scale + 0.1)
                if self._button_pressed_edge(state.buttons, "l1"):
                    self.speed_scale = max(0.1, self.speed_scale - 0.1)

                zoom = (state.r2 + 1.0) / 2.0  # -1..1 -> 0..1

                packet = protocol.ControlPacket(
                    seq=0,  # overwritten by NetworkSender
                    pan=pan,
                    tilt=tilt,
                    speed_scale=self.speed_scale,
                    recenter=recenter,
                    mode=MODES[self.mode_index] if mode_changed else None,
                    record_toggle=record_toggle,
                    zoom=zoom,
                )
                self.sender.send(packet)
                self._prev_buttons = state.buttons

                elapsed = time.monotonic() - now
                time.sleep(max(0.0, period - elapsed))
        except KeyboardInterrupt:
            logger.info("stopping (Ctrl+C)")
        finally:
            # explicit stop packet so the Pi's failsafe doesn't have to
            # wait out its timeout on a clean shutdown
            self.sender.send(protocol.ControlPacket(seq=0, pan=0.0, tilt=0.0))
            self.reader.close()
            self.sender.close()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--pi-host", required=True, help="Raspberry Pi IP address")
    parser.add_argument("--pi-port", type=int, default=52351)
    parser.add_argument("--deadzone", type=float, default=0.12)
    parser.add_argument("--expo", type=float, default=0.6)
    parser.add_argument("--max-accel", type=float, default=3.0, help="max speed change per second (smoothing)")
    parser.add_argument("-v", "--verbose", action="store_true")
    args = parser.parse_args()

    logging.basicConfig(level=logging.DEBUG if args.verbose else logging.INFO)

    app = ControllerApp(
        pi_host=args.pi_host,
        pi_port=args.pi_port,
        deadzone=args.deadzone,
        expo=args.expo,
        max_accel=args.max_accel,
    )
    app.run()


if __name__ == "__main__":
    main()
