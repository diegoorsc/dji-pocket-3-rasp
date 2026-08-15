# Phase-by-phase build & test plan

Mirrors the 10 phases from the project brief. Each phase lists what's in
this repo for it, how to test it, and — importantly — whether it's
testable in a plain dev environment or needs the real Raspberry Pi +
Pocket 3 + DS4 hardware (none of which is available in the sandboxed
session that wrote this code, so hardware phases are implemented but
**unverified against real devices**).

| Phase | What | Repo location | Needs real hardware? |
|---|---|---|---|
| 1 | Detect Pocket 3 as UVC device | `pi/video/detect_camera.sh` | Yes (Pi + Pocket 3) |
| 2 | Capture & view locally | `pi/video/preview_local.sh` | Yes |
| 3 | ffmpeg/GStreamer → NDI, receive in OBS | `pi/video/capture_ndi.sh`, `pi/video/capture_ndi_gst.sh` | Yes (+ NDI SDK installed) |
| 4 | Investigate gimbal transport | `pi/tools/usb_capture_helper.py`, `docs/PROTOCOL_RESEARCH.md` §4 | Yes — this is the reverse-engineering phase |
| 5 | Pan/Tilt/Recenter from Linux | `pi/control/gimbal/*.py` | Yes for real motion; driver logic unit-testable via `mock_driver.py` now |
| 6 | PC↔Pi network control service | `pi/control/server.py`, `pi/control/protocol.py` | No — testable now with `mock_driver.py` |
| 7 | DS4 over Bluetooth on the PC | `pc/controller/*.py` | Partially — curve/deadzone math unit-testable now; real DS4 input needs the PC + controller |
| 8 | Integrate video + control, status UI | `pi/status/status_server.py` | Yes for full integration; status server itself runs standalone now |
| 9 | Autostart + reconnection | `pi/systemd/*.service`, `pi/install.sh` | Yes (Pi) |
| 10 | Latency/stability/smoothness tuning | tunables documented inline (env vars / config), no separate code | Yes — this is field tuning |

## What's actually been tested in this session

No physical Raspberry Pi, DJI Osmo Pocket 3, or DualShock 4 was available in
this development session. What *was* run and verified:

- `pytest` over `tests/` — DUML frame encode/decode + CRC8/CRC16 against
  known-good vectors, control-protocol JSON encode/decode, and the
  deadzone/expo/smoothing math used for joystick input — all pure-Python
  logic with no hardware dependency.
- `pi/control/server.py` manually exercised against `mock_driver.py` and a
  script sending crafted UDP control packets, confirming the failsafe
  (stop-on-silence) behavior and packet sequencing.

Everything hardware-facing (UVC enumeration, NDI transmission, actual DUML
transport to a real gimbal, actual DS4 Bluetooth pairing) is implemented per
the architecture in `docs/ARCHITECTURE.md` and ready to run, but needs to be
validated on-site per the checklist below.

## Suggested on-site test order (Phase 1 → 10)

1. **Phase 1**: `ssh` into the Pi, plug in the Pocket 3 (Webcam Mode on),
   run `pi/video/detect_camera.sh`. Expect a `/dev/videoN` and its
   supported formats printed.
2. **Phase 2**: `pi/video/preview_local.sh` — opens a local ffplay window
   over VNC/HDMI, or writes a 5s test file if no display, to confirm frames
   are actually flowing (not just the device enumerating).
3. **Phase 3**: install the NDI SDK for Linux ARM64 on the Pi (see
   `pi/video/README.md`), run `pi/video/capture_ndi.sh`, and confirm the
   source shows up in OBS/DistroAV on the PC as `DJI Osmo Pocket 3 - NDI`.
4. **Phase 4**: with video already confirmed working, run
   `pi/tools/usb_capture_helper.py --describe` while the Pocket 3 is
   attached, and follow `docs/PROTOCOL_RESEARCH.md` §4's decision tree.
   Record findings back into that doc — this phase's output is knowledge,
   which then drives the one code change in `usb_driver.py`.
5. **Phase 5**: once §4 gives a transport, fill in `usb_driver.py`'s
   `send()`; test pan/tilt/recenter directly via
   `python -m pi.control.gimbal.cli --pan 0.3` before wiring up the network
   or joystick layers at all.
6. **Phase 6**: run `pi/control/server.py`, send it test UDP packets from a
   dev machine using `pi/control/protocol.py`'s encoder, confirm it drives
   the real driver now instead of mock.
7. **Phase 7**: pair the DS4 to the PC over Bluetooth (standard OS
   pairing), run `pc/controller/main.py`, confirm `pygame` sees the pad and
   printed pan/tilt values track stick movement with the expected deadzone
   and curve.
8. **Phase 8**: run everything together, watch `pi/status/status_server.py`'s
   page for live state, confirm end-to-end DS4 → gimbal movement while OBS
   shows the NDI feed.
9. **Phase 9**: `sudo pi/install.sh` to install the systemd units, reboot the
   Pi cold, confirm all three services come up without manual intervention,
   and confirm a mid-session Pocket 3 USB unplug/replug recovers instead of
   requiring a service restart.
10. **Phase 10**: tune `speed_scale`, deadzone, and accel/decel constants
    (documented in `pc/controller/README.md`) against how the gimbal
    actually feels; tune NDI resolution/FPS against actual Wi-Fi
    performance at the venue (`docs/ARCHITECTURE.md` §2.2).
