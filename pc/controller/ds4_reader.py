"""DualShock 4 input via pygame's joystick API.

pygame (SDL2 underneath) sees a Bluetooth-paired DS4 as a standard OS
gamepad on Windows/macOS/Linux alike, so this works regardless of which OS
the operator's production PC runs — no DS4-specific driver needed. Axis
and button *indices* still vary a bit by OS/SDL version, so `AXIS_MAP` /
`BUTTON_MAP` below are the defaults for a typical SDL2 DS4 mapping and are
overridable; run `python -m pc.controller.ds4_reader --calibrate` on the
actual target machine to confirm/adjust them (Phase 7 on-site step, see
docs/PHASES.md).
"""
from __future__ import annotations

import argparse
import time
from dataclasses import dataclass

# Defaults for a typical SDL2 DS4 mapping (Linux hid-sony / macOS / most
# Windows setups via SDL's built-in game controller DB). Left stick only
# is mapped by default per the brief's initial config (pan/tilt); other
# axes/buttons are exposed for main.py to bind to speed/zoom/mode/etc.
AXIS_MAP = {
    "left_x": 0,
    "left_y": 1,
    "right_x": 2,
    "right_y": 3,
    "l2": 4,
    "r2": 5,
}
BUTTON_MAP = {
    "cross": 0,
    "circle": 1,
    "square": 2,
    "triangle": 3,
    "l1": 4,
    "r1": 5,
    "share": 6,
    "options": 7,
    "l3": 8,
    "r3": 9,
    "dpad_up": 11,
    "dpad_down": 12,
    "dpad_left": 13,
    "dpad_right": 14,
}


@dataclass
class ControllerState:
    left_x: float = 0.0
    left_y: float = 0.0
    right_x: float = 0.0
    right_y: float = 0.0
    l2: float = -1.0  # pygame reports triggers as -1 (released) .. 1 (full)
    r2: float = -1.0
    buttons: dict = None  # type: ignore[assignment]

    def __post_init__(self):
        if self.buttons is None:
            self.buttons = {}


class DS4Reader:
    """Thin wrapper around a pygame Joystick. `poll()` is the only method
    main.py needs; axis/button naming is normalized via AXIS_MAP/BUTTON_MAP
    so the rest of the app never deals with raw indices.
    """

    def __init__(self, joystick_index: int = 0, axis_map: dict = AXIS_MAP, button_map: dict = BUTTON_MAP):
        import pygame  # deferred import: keep pygame optional for pure-logic tests

        pygame.init()
        pygame.joystick.init()
        if pygame.joystick.get_count() == 0:
            raise RuntimeError("no joystick/controller detected — pair the DS4 over Bluetooth first")
        self._pygame = pygame
        self._joystick = pygame.joystick.Joystick(joystick_index)
        self._joystick.init()
        self._axis_map = axis_map
        self._button_map = button_map

    @property
    def name(self) -> str:
        return self._joystick.get_name()

    def poll(self) -> ControllerState:
        self._pygame.event.pump()
        j = self._joystick

        def axis(name: str, default: float = 0.0) -> float:
            idx = self._axis_map.get(name)
            if idx is None or idx >= j.get_numaxes():
                return default
            return j.get_axis(idx)

        buttons = {}
        for name, idx in self._button_map.items():
            if idx < j.get_numbuttons():
                buttons[name] = bool(j.get_button(idx))

        return ControllerState(
            left_x=axis("left_x"),
            left_y=axis("left_y"),
            right_x=axis("right_x"),
            right_y=axis("right_y"),
            l2=axis("l2", default=-1.0),
            r2=axis("r2", default=-1.0),
            buttons=buttons,
        )

    def close(self) -> None:
        self._joystick.quit()
        self._pygame.joystick.quit()


def _calibrate() -> None:
    reader = DS4Reader()
    print(f"Connected: {reader.name}")
    print("Move sticks / press buttons — Ctrl+C to stop.")
    try:
        while True:
            state = reader.poll()
            pressed = [name for name, down in state.buttons.items() if down]
            print(
                f"\rL=({state.left_x:+.2f},{state.left_y:+.2f}) "
                f"R=({state.right_x:+.2f},{state.right_y:+.2f}) "
                f"L2={state.l2:+.2f} R2={state.r2:+.2f} buttons={pressed}    ",
                end="",
                flush=True,
            )
            time.sleep(0.05)
    except KeyboardInterrupt:
        print()
    finally:
        reader.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--calibrate", action="store_true", help="print live axis/button values")
    args = parser.parse_args()
    if args.calibrate:
        _calibrate()
    else:
        parser.print_help()
