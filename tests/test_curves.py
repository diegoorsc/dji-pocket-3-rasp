import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "pc" / "controller"))

from curves import SlewRateLimiter, apply_deadzone, apply_expo, shape_axis


def test_deadzone_zeroes_small_input():
    assert apply_deadzone(0.05, deadzone=0.1) == 0.0
    assert apply_deadzone(-0.05, deadzone=0.1) == 0.0


def test_deadzone_rescales_remainder_to_full_range():
    # just past the deadzone edge should be near 0, full deflection -> 1.0
    assert apply_deadzone(0.1, deadzone=0.1) == 0.0
    assert abs(apply_deadzone(1.0, deadzone=0.1) - 1.0) < 1e-9
    assert 0.0 < apply_deadzone(0.55, deadzone=0.1) < 1.0


def test_deadzone_preserves_sign():
    assert apply_deadzone(-1.0, deadzone=0.1) < 0
    assert apply_deadzone(1.0, deadzone=0.1) > 0


def test_expo_zero_is_linear():
    assert apply_expo(0.5, expo=0.0) == 0.5
    assert apply_expo(-0.3, expo=0.0) == -0.3


def test_expo_one_is_slower_near_center_same_at_extremes():
    assert apply_expo(0.1, expo=1.0) == 0.1 ** 3
    assert abs(apply_expo(1.0, expo=1.0) - 1.0) < 1e-9
    assert abs(apply_expo(-1.0, expo=1.0) - (-1.0)) < 1e-9


def test_expo_10_50_100_percent_ordering_matches_brief():
    # 10% -> very slow, 50% -> medium, 100% -> fast: strictly increasing
    # magnitude, and 10%/50% should be well below their linear values.
    v10 = apply_expo(0.10, expo=0.7)
    v50 = apply_expo(0.50, expo=0.7)
    v100 = apply_expo(1.00, expo=0.7)
    assert 0 < v10 < v50 < v100 <= 1.0
    assert v10 < 0.10  # shaped slower than raw linear input


def test_shape_axis_combines_deadzone_and_expo():
    assert shape_axis(0.02, deadzone=0.1, expo=0.5) == 0.0
    assert shape_axis(1.0, deadzone=0.1, expo=0.5) > 0.9


def test_slew_rate_limiter_ramps_gradually():
    limiter = SlewRateLimiter(max_change_per_second=2.0)
    # target=1.0, dt=0.1s -> max step 0.2, shouldn't jump straight to 1.0
    out = limiter.update(target=1.0, dt=0.1)
    assert 0.0 < out <= 0.2 + 1e-9


def test_slew_rate_limiter_reaches_target_eventually():
    limiter = SlewRateLimiter(max_change_per_second=5.0)
    for _ in range(20):
        out = limiter.update(target=1.0, dt=0.05)
    assert abs(out - 1.0) < 1e-6


def test_slew_rate_limiter_ramps_down_on_release():
    limiter = SlewRateLimiter(max_change_per_second=2.0)
    limiter.reset(1.0)
    out = limiter.update(target=0.0, dt=0.1)
    assert out < 1.0
    assert out > 0.0  # doesn't snap to 0 instantly either
