# dji-pocket-3-rasp

Turn a Raspberry Pi 4B into a wireless NDI camera + remote gimbal
controller for a DJI Osmo Pocket 3, so it can sit courtside without a long
USB run to the production PC, and be panned/tilted from a DualShock 4 at
the operator's position.

```
DJI Osmo Pocket 3 --USB(UVC)--> Raspberry Pi 4B --WiFi(NDI)--> PC (OBS/DistroAV)
DualShock 4 --Bluetooth--> PC --WiFi(UDP)--> Raspberry Pi --USB/WiFi(DUML)--> DJI Osmo Pocket 3
```

Start with **[docs/ARCHITECTURE.md](docs/ARCHITECTURE.md)** for the system
design and risk analysis, **[docs/PROTOCOL_RESEARCH.md](docs/PROTOCOL_RESEARCH.md)**
for the DJI gimbal-protocol reverse-engineering findings and open
questions, and **[docs/PHASES.md](docs/PHASES.md)** for the build/test
order and what's verified vs. not.

## Layout

```
pi/            Everything that runs on the Raspberry Pi
  video/       UVC detection + ffmpeg/GStreamer capture -> NDI
  control/     DUML gimbal driver + UDP control server (protocol from PC)
  status/      Small status web UI
  tools/       USB capture/analysis helper for Phase 4 reverse engineering
  systemd/     Autostart unit files
  install.sh   Installs deps + systemd units on the Pi

pc/            Runs on the operator's production PC/Mac
  controller/  DualShock 4 reader (deadzone/expo/smoothing) -> UDP sender

docs/          Architecture, protocol research, phase checklist
tests/         Unit tests for the hardware-independent logic (DUML framing,
               control protocol, joystick curves)
```

## Status

Hardware-independent logic (DUML framing/CRC, control wire protocol,
joystick deadzone/expo/smoothing math) is implemented and unit-tested.
Hardware-facing pieces (UVC capture, NDI transmission, the actual DUML
transport to the gimbal, DS4 Bluetooth pairing) are implemented per the
architecture doc but **not yet verified against real hardware** — this
repo was built in a sandboxed session with no physical Pi, Pocket 3, or
DS4 available. See `docs/PHASES.md` for the on-site validation checklist.

The gimbal transport (USB vs. BLE-bootstrapped WiFi — see
`docs/PROTOCOL_RESEARCH.md` §4) is the one open question that needs a real
Pocket 3 to resolve; `pi/control/gimbal/usb_driver.py` is a skeleton ready
to receive that answer without touching anything else in the stack
(`mock_driver.py` stands in for it everywhere else in the meantime).

## Quick start (once hardware is available)

```
# On the Pi
sudo pi/install.sh
pi/video/detect_camera.sh          # Phase 1
pi/video/capture_ndi.sh &          # Phase 3 (needs NDI SDK, see pi/video/README.md)
python -m pi.control.server        # Phase 5/6 (uses mock driver until Phase 4 is resolved)

# On the PC
pip install -r pc/requirements.txt
python -m pc.controller.main --pi-host <raspberry-pi-ip>
```

See `docs/PHASES.md` for the recommended incremental test order instead of
running everything at once.

## Running the tests

The hardware-independent logic (`tests/`) needs only `pytest`, no Pi/Pocket
3/DS4 attached:

```
pip install pytest
python -m pytest tests/ -v
```
