# Protocol research — controlling the Osmo Pocket 3 gimbal from Linux

Research performed before writing gimbal-control code, per the project brief
("no asumir que hay que implementar el protocolo DJI desde cero"). Summarizes
what's already publicly known, what's still a hypothesis, and exactly what
Phase 4 needs to verify against real hardware (which this sandboxed session
does not have access to).

## 1. DJI's internal protocol is DUML, and it's already community-documented

All DJI products (drones, gimbals, batteries, RC units) speak an internal
binary protocol commonly called **DUML**. It's transport-agnostic — the same
framing runs over UART, BLE, USB, and WiFi/IP depending on the product and
link — and has been public and documented for years via:

- `o-gs/dji-firmware-tools` and `fvantienen/dji_rev` — general DUML framing,
  used originally for firmware analysis.
- `hdnes/pyduml` / `MAVProxyUser/DUMLrub` — DUML client implementations.
- `danusha2345/dji-mavic4-battery-tester` — recent (2025) DUML-over-UART
  reverse engineering for a current-generation product, confirming the
  framing is still in active use unchanged.
- **`yigitkonur/lib-osmo-ble`** — the most directly relevant source: a
  reverse-engineered DUML client specifically for the **Osmo Pocket 3**,
  built by capturing and decoding Wireshark traces of the official DJI Mimo
  app, including the exact gimbal command opcodes. This is the primary
  source for the frame/CRC/opcode details below.

This matters practically: we are not starting from zero on "what bytes does
the Pocket 3 understand" — we're starting from zero on "which cable/link
those bytes travel over from a Raspberry Pi instead of a phone running Mimo."

## 2. DUML frame format

```
[0x55] [length:10bit] [version:6bit] [CRC8] [target:16 LE] [seq:16 BE] [flags] [cmdSet] [cmdId] [payload...] [CRC16 LE]
```

- Magic byte `0x55` starts every frame.
- `target` packs sender/receiver as `sender | (receiver << 8)`, little-endian.
- The sequence/message-ID field is the one field that's big-endian; everything
  else is little-endian.
- **CRC8**: poly `0x31`, init `0xEE`, reflected, computed over the first 3
  header bytes (magic+length+version byte, effectively validating the header
  before the receiver bothers parsing further).
- **CRC16**: poly `0x1021`, init `0x496C`, reflected, computed over the full
  frame excluding the CRC16 field itself.

Implemented in `pi/control/gimbal/duml.py`, unit-tested against known-good
vectors from the sources above (see `tests/test_duml.py`).

## 3. Gimbal command set (cmdSet `0x04`)

| cmdId | Function | Payload notes |
|---|---|---|
| `0x01` | Raw PWM | range 363–1685, center 1024 (direct motor drive — low-level, last resort) |
| `0x0A` | Absolute angle positioning | move to a specific pitch/roll/yaw |
| `0x0C` | **Velocity control** | the one we want: continuous pan/tilt *rate*, matches "proportional joystick speed" requirement directly |
| `0x14` | Absolute angle with duration | timed move to an angle |
| `0x15` | Incremental move | ±127 steps, relative nudge |
| `0x05` | Position telemetry | push notifications, ~20 Hz — useful for the status UI (Phase 8) |
| `0x4C` | Mode selection | lock / follow / FPV — maps to a future "change mode" button per the brief's control-mapping section |

`0x0C` (velocity) is the target for Phase 5's basic pan/tilt, since it maps
directly onto "joystick deflection → speed" rather than requiring us to
compute and stream absolute angles ourselves — the gimbal's own firmware
does the smoothing at the motor level, and our job (Phase 4/10) is just to
also smooth the *input* so we're not slamming the setpoint around.

Recentre is most simply cmdId `0x0A` (absolute angle) with pitch/roll/yaw
zeroed, though the exact "recenter" semantics (relative to gimbal-neutral vs.
last-follow-reference) need confirming empirically in Phase 5.

Related, not strictly gimbal:
- cmdSet `0x07` (wifi) `0x45`/`0x46`/`0x47` — set pairing PIN / pairing
  approved / WiFi connect. Relevant to Hypothesis B below (default pairing
  PIN reported as `"love"` in the BLE research — should still be confirmed,
  not hardcoded anywhere as a trust assumption).

## 4. Open question: which transport reaches the gimbal from a Pi?

This is the actual unknown Phase 4 exists to resolve. Three hypotheses,
ordered by how promising they are, based on how other DJI products handle
USB-tethered control:

### Hypothesis A — USB exposes a virtual network interface (most likely, check first)
Several DJI products (drone RC units talking to a phone over USB, for
example) present a **composite USB device** that includes not just
UVC/UAC but also a CDC-NCM/RNDIS-style virtual Ethernet interface, and the
controlling app then talks DUML **over IP** (UDP/TCP to a fixed private
address) across that virtual link — reusing the exact same DUML stack WiFi
uses, just tunneled over USB instead. If the Pocket 3 does this too, Phase 4
is simply: `lsusb -v` to enumerate every interface the composite device
exposes (not just the one `/dev/videoN` for UVC), bring up whatever network
function shows up (`rndis_host`/`cdc_ether` kernel driver), DHCP or
static-configure it, and then sniff (or directly probe with `duml.py`) for a
DUML responder on that link.

### Hypothesis B — BLE-bootstrapped WiFi, no USB control channel
If UVC mode strips the USB descriptor down to video/audio only (plausible —
some cameras do reduce their USB profile in "dumb webcam" mode), the
fallback is the path `lib-osmo-ble` documents for the Mimo app itself: pair
over BLE (cmdSet `0x07`), which hands off to a WiFi connection, and DUML
then runs over that WiFi link at full rate. Notably, `lib-osmo-ble` observed
gimbal commands being *silently ignored over BLE alone* — its author's
working theory is the firmware requires **active WiFi streaming** before it
honors motor commands, which independently supports "WiFi carries gimbal
control, BLE is only pairing bootstrap" as the real architecture, USB or
not. If this is the actual mechanism, the Pi would use its one WiFi radio to
also reach the Pocket 3 (either by joining the Pocket 3's own AP, or — if
supported — configuring the Pocket 3 as a station on the same router the
Pi's already on, which is simpler operationally and avoids a second SSID).

### Hypothesis C — UVC mode disables control entirely
The risk flagged in `ARCHITECTURE.md` §1: firmware might simply not accept
any control input, from any transport, while UVC webcam mode is active. This
is the one hypothesis that isn't "which transport" but "does this project's
premise hold at all," which is exactly why it must be tested **first**, on
day one of Phase 4, before deeper transport archaeology.

### How Phase 4 actually resolves this (needs real hardware — not doable here)
1. Connect Pocket 3 to the Pi via USB in Webcam Mode. Run `lsusb -v` and
   diff against the device's descriptor with UVC mode off, to see the full
   interface list (helper: `pi/tools/usb_capture_helper.py --describe`).
2. If a network-class interface appears, bring it up and probe for a DUML
   responder (helper's `--probe-duml` mode sends a harmless telemetry-request
   frame built with `duml.py` and reports whether anything answers).
3. In parallel, capture the **real Mimo app's** traffic against the same
   unit (Wireshark + USBPcap on a laptop the Pocket 3 is tethered to, or an
   Android phone with USB debugging + tcpdump if Mimo is used over WiFi) to
   confirm the transport and pairing sequence empirically rather than
   guessing from the Pi side alone. This is the same technique
   `lib-osmo-ble`'s author used.
4. Only after the transport is confirmed does `usb_driver.py` get its real
   `send()` implementation — everything above it (deadzone curves, network
   protocol, systemd wiring) is already built and tested against
   `mock_driver.py` by that point, so this is a localized change.

## 5. Fallback if no control transport is ever found

Worth stating up front: if Phase 4 lands on Hypothesis C (no control
possible during UVC video), the fallback isn't "abandon the project," it's
"decouple video and control physically" — e.g. run Mimo on a phone
physically taped to the rig for gimbal control over its own link, while the
Pi still does its independent UVC→NDI job. Not built now (Hypothesis C isn't
confirmed), but worth having in mind as the audience/venue is livestream
production, where "camera still points somewhere reasonable" beats a
completely blocked control path.

## 6. Velocity → command scaling (Phase 5 detail)

`0x0C`'s payload almost certainly encodes signed speed per axis in whatever
units the firmware's motor loop expects (rev/lib-osmo-ble suggests the same
general PWM-adjacent range family as cmdId `0x01`'s 363–1685/center-1024,
but this needs confirming — the *opcode* is known, the *payload byte
layout* for this specific cmdId was not fully published in the sources
found). `pi/control/gimbal/duml.py` exposes a `build_velocity_frame(pan,
tilt, roll=0)` taking normalized `-1.0..1.0` floats and isolates the
raw-value mapping behind one small function (`_scale_velocity`) so Phase 4/5
hardware testing only has to calibrate that one function, not the framing.

## 7. PC↔Pi control wire protocol (not DJI-specific, our own design)

This is a protocol *we* define for the PC→Pi hop — unrelated to DUML, which
only runs on the Pi→Pocket3 hop. See `pi/control/protocol.py` for the
authoritative implementation; summarized here:

- Transport: UDP, one socket, PC is always the sender for control, Pi is
  always the sender for status/telemetry replies (simple, avoids NAT-ish
  bidirectional-flow headaches on a flat LAN).
- Each control packet: compact JSON (readable, easy to extend, and at this
  packet rate/size the overhead vs. a hand-rolled binary struct is
  irrelevant on a LAN) with a monotonically increasing `seq`, so the Pi can
  discard an out-of-order/late packet instead of applying stale joystick
  data — same principle as the video pipeline preferring freshness over
  completeness.
- Fields: `pan`, `tilt` (normalized -1..1, post deadzone/expo, computed on
  the PC), `speed_scale`, discrete command fields (`recenter`,
  `mode`, `record_toggle`, `zoom`), a `seq`, and a `ts` for latency
  measurement in the status UI.
- No encryption/auth — explicitly out of scope per the brief ("no necesito
  acceso desde Internet... todo dentro de la red local").

## Sources

- [yigitkonur/lib-osmo-ble](https://github.com/yigitkonur/lib-osmo-ble) — primary source for frame format, CRCs, and gimbal opcode table.
- [o-gs/dji-firmware-tools](https://github.com/o-gs/dji-firmware-tools) — general DUML background.
- [fvantienen/dji_rev](https://github.com/fvantienen/dji_rev) — general DUML background.
- [hdnes/pyduml](https://github.com/hdnes/pyduml), [MAVProxyUser/DUMLrub](https://github.com/MAVProxyUser/DUMLrub) — existing DUML client implementations, useful reference for edge cases.
- [danusha2345/dji-mavic4-battery-tester](https://github.com/danusha2345/dji-mavic4-battery-tester) — confirms DUML framing is current as of 2025 hardware.
- Middle Things ["Middle Control"](https://www.middlethings.co/product-middle-control/) / [Gimbal Control Overview](https://www.middlethings.co/support/docs/gimbal-control/) — likely the existing Windows program referenced in the brief; commercial/closed-source, so it confirms USB-joystick-to-DJI-gimbal control is a solved commercial problem but doesn't publish its wire protocol. Treated as validation that the goal is achievable, not as a protocol source.
