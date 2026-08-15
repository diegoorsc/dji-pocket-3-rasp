# PC-side DualShock 4 controller (Phase 7)

Runs on the operator's production PC/Mac, next to OBS. Reads the DS4 over
Bluetooth (paired as an ordinary OS gamepad — no special driver needed on
any platform pygame/SDL2 supports) and sends UDP control packets to the Pi.

## Setup

1. Pair the DualShock 4 to the PC over Bluetooth using the OS's normal
   Bluetooth pairing UI (hold PS + Share until the light bar flashes).
2. `pip install -r ../requirements.txt` (from repo root: `pip install -r pc/requirements.txt`)
3. Confirm the DS4 is seen and check axis/button numbering for this
   specific OS/SDL version:
   ```
   python -m pc.controller.ds4_reader --calibrate
   ```
   If the printed axis values don't match physical stick movement (e.g.
   `right_x`/`right_y` move when you touch the left stick), adjust
   `AXIS_MAP`/`BUTTON_MAP` in `ds4_reader.py` accordingly — this varies
   slightly across Windows/macOS/Linux Bluetooth stacks. See
   `docs/PHASES.md` Phase 7.
4. Run the controller:
   ```
   python -m pc.controller.main --pi-host 192.168.1.50
   ```

## Default control mapping

| Input | Action |
|---|---|
| Left stick | Pan / tilt (proportional, deadzone + expo curve, smoothed) |
| L1 / R1 | Speed scale down / up (10% steps) |
| Triangle | Recenter gimbal |
| Square | Cycle mode (lock → follow → fpv) |
| Cross | Start/stop recording toggle |
| R2 | Zoom |

## Tuning (Phase 10)

`main.py --deadzone`, `--expo`, `--max-accel` control the feel:
- `--deadzone` (default 0.12): fraction of stick travel ignored near
  center.
- `--expo` (default 0.6, range 0-1): 0 = linear, 1 = cubic — higher values
  give finer control near center while still reaching full speed at full
  deflection, matching the "10%→slow, 50%→medium, 100%→fast" brief.
- `--max-accel` (default 3.0): max normalized speed change per second —
  lower values feel more cinematic/smoothed, higher values feel snappier.

See `pc/controller/curves.py` for the implementation and
`tests/test_curves.py` for the behavior these are tested against.
