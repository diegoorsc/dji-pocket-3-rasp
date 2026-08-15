"""Joystick response shaping: deadzone, expo curve, and accel/decel
smoothing (slew-rate limiting) for cinematic gimbal movement.

Pure math, no pygame/hardware dependency — this is the piece the brief's
Phase 4/10 "10% -> slow, 50% -> medium, 100% -> fast, with a dead zone and
smooth acceleration" requirement lives in, and it's fully unit-testable
without a controller attached.
"""
from __future__ import annotations

import math
from dataclasses import dataclass


def apply_deadzone(value: float, deadzone: float) -> float:
    """Zero out input inside `deadzone`, then rescale the remainder back
    to the full -1..1 range so there's no output jump at the deadzone edge.
    """
    if deadzone <= 0.0:
        return max(-1.0, min(1.0, value))
    if deadzone >= 1.0:
        return 0.0
    magnitude = abs(value)
    if magnitude <= deadzone:
        return 0.0
    sign = math.copysign(1.0, value)
    rescaled = (magnitude - deadzone) / (1.0 - deadzone)
    return sign * min(1.0, rescaled)


def apply_expo(value: float, expo: float) -> float:
    """Blend linear and cubic response, sign-preserving.

    expo=0.0 -> perfectly linear (10% stick = 10% output).
    expo=1.0 -> fully cubic (fine control near center, still reaches full
    speed at full deflection) — this is what makes 10% deflection feel
    "very slow" and 100% feel "fast" per the brief, rather than a harsh
    linear ramp.
    """
    expo = max(0.0, min(1.0, expo))
    sign = math.copysign(1.0, value)
    magnitude = min(1.0, abs(value))
    shaped = (1.0 - expo) * magnitude + expo * (magnitude ** 3)
    return sign * shaped


def shape_axis(raw: float, deadzone: float, expo: float) -> float:
    return apply_expo(apply_deadzone(raw, deadzone), expo)


@dataclass
class SlewRateLimiter:
    """Accel/decel smoothing: limits how fast the output can change per
    second, producing a ramped (not instant) response to stick movement —
    the "aceleración/desaceleración suave" requirement.

    A single linear rate rather than separate accel/decel constants is
    deliberate: for a gimbal, ramping *into* and *out of* a move at the
    same bounded rate already removes the jerk in both directions, and a
    second tunable knob wouldn't change the felt behavior enough to
    justify the extra configuration surface.
    """

    max_change_per_second: float = 3.0  # e.g. 3.0 = 0->full speed in ~0.33s
    _current: float = 0.0

    def reset(self, value: float = 0.0) -> None:
        self._current = value

    @property
    def current(self) -> float:
        return self._current

    def update(self, target: float, dt: float) -> float:
        if dt <= 0:
            return self._current
        max_delta = self.max_change_per_second * dt
        delta = target - self._current
        if abs(delta) <= max_delta:
            self._current = target
        else:
            self._current += math.copysign(max_delta, delta)
        return self._current
