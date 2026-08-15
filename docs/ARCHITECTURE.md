# Architecture Analysis — DJI Osmo Pocket 3 as a wireless NDI PTZ camera

This document is the analysis requested before writing "definitive" code: it
breaks the system into independently buildable/testable pieces, flags the
parts that genuinely require reverse engineering, and states which approach
we're betting on and why. See `PROTOCOL_RESEARCH.md` for the DJI-protocol
deep dive and `PHASES.md` for the phase-by-phase test plan.

## 1. Two independent pipelines, one shared risk

The system is really **two loosely-coupled pipelines** that happen to share
one physical USB cable:

```
VIDEO   Pocket 3 --USB(UVC)--> Pi (ffmpeg/gstreamer) --NDI/WiFi--> PC (OBS)
CONTROL DS4 --BT--> PC --UDP/WiFi--> Pi --USB or WiFi/BLE (DUML)--> Pocket 3
```

Video and control are engineered, tested, and can fail **independently** —
this is deliberate. A gimbal-protocol dead end must not block shipping a
working NDI camera, and vice versa. Phases 1-3 (video) and 4-7 (control) are
ordered so each pipeline produces a usable artifact on its own before Phase 8
integrates them.

The one real shared risk: **does the Pocket 3's firmware accept gimbal
commands at all while UVC webcam-mode video is streaming?** Some cameras
strip down to a "dumb webcam" state when in UVC mode. This is unknown until
tested on real hardware and is called out as the top risk in
`PROTOCOL_RESEARCH.md` §5 — resolve it early in Phase 4, before investing
further effort in the control path.

## 2. Video pipeline design

### 2.1 Capture
The Pocket 3 in Webcam Mode exposes a standard UVC interface. `v4l2` on
Raspberry Pi OS enumerates it as `/dev/videoN` with no custom driver needed.
Capture is a solved problem — Phase 1/2 is mostly about confirming the exact
mode (resolution/FPS/pixel format) the Pocket 3 advertises via
`v4l2-ctl --list-formats-ext`, since UVC webcam modes on gimbal cameras
often only offer MJPEG or a specific YUY2 mode rather than every resolution
the "real" camera supports.

### 2.2 Encode/transport: NDI vs alternatives
The user's requirement is NDI into OBS/DistroAV, so that's the target, but
it's worth naming the bandwidth trade-off explicitly:

- **Full NDI** (SpeedHQ, near-lossless) at 1080p60 is roughly 100-130 Mbps.
  Over Wi-Fi at ~10 m that's plausible on clean 5 GHz with few clients, but
  it leaves very little margin — a single retransmission storm will show up
  as visible glitches in OBS. This is the default target because it's the
  literal ask ("NDI") and DistroAV expects it natively.
- **NDI|HX** (H.264/HEVC, ~4-12 Mbps) is far more Wi-Fi-friendly, but the
  HX SDK/codec is licensed to hardware partners and isn't something we can
  freely embed in an ffmpeg/gstreamer pipeline on a Pi without a license —
  not pursued unless full NDI proves unstable in practice.
- **Fallback if full-NDI bandwidth is unstable in the field**: drop
  resolution/FPS (e.g. 1080p30 or 720p60) before abandoning NDI. If that's
  still not enough, a documented escape hatch is an RTP/SRT H.264 stream
  that OBS ingests via a Media Source instead of DistroAV — same
  ffmpeg/gstreamer capture stage, different sink. Noted in
  `pi/video/README.md`, not built unless Phase 3 testing shows it's needed.

Either way, capture and encode happen on the Pi via **ffmpeg or GStreamer**,
not OBS — OBS only runs on the PC, satisfying the "don't run full OBS on the
Pi" constraint. ffmpeg needs a build with `--enable-libndi_newtek`, or
GStreamer's `ndisink` (from the `gst-plugin-ndi` project) — both require the
proprietary-but-free NDI SDK for Linux ARM64 installed on the Pi. This is a
one-time setup step documented in `pi/video/README.md`; `capture_ndi.sh`
assumes it's present and fails fast with a clear message if not.

### 2.3 Why shell scripts, not a custom app, for video
The video path is "glue a capture device to an NDI sender" — ffmpeg already
does this in one process. Wrapping it in a custom daemon would add a layer
that can crash independently of ffmpeg for no benefit. Instead:
`capture_ndi.sh` is a thin, restart-on-failure wrapper (via systemd
`Restart=on-failure`) around a single ffmpeg invocation, with resolution/FPS
as environment-variable overrides. This keeps Phase 10 (robustness) mostly a
matter of tuning systemd restart/backoff, not writing recovery logic.

## 3. Control pipeline design

### 3.1 Why UDP, not TCP/WebSocket
Gimbal control is a real-time streaming-setpoint problem, not a
request/response problem: the PC sends "pan speed = 0.4, tilt speed = -0.2"
roughly 30-60 times/second, and a dropped packet just means the next one
(50-16ms later) supersedes it — there's nothing to retransmit. TCP's
head-of-line blocking would inject exactly the kind of judder we're trying
to avoid with the accel/decel smoothing in Phase 4/10. UDP with a compact,
versioned, monotonically-sequenced payload (see
`docs/PROTOCOL_RESEARCH.md` §7 / `pi/control/protocol.py`) is the right
tool. A WebSocket is offered only for the *status* channel (Phase 6/8, PC
optionally polling Pi health), where request/response semantics and
ordering guarantees are actually useful and the traffic is low-rate.

### 3.2 Failsafe behavior
Because control is UDP and "fire and forget", the Pi-side server treats
**silence as stop**: if no control packet arrives within a short timeout
(default 300 ms, configurable), the gimbal driver is commanded to zero
velocity. This means a Wi-Fi hiccup or a crashed PC-side controller process
fails safe (gimbal stops moving) rather than fails dangerous (gimbal keeps
executing the last velocity command indefinitely). This is implemented in
`pi/control/server.py` and is not optional — it's the single most important
safety property of the control loop.

### 3.3 Gimbal driver abstraction
`pi/control/gimbal/driver_base.py` defines an abstract `GimbalDriver`
interface (`set_velocity(pan, tilt)`, `recenter()`, `set_mode()`, etc.)
implemented by:
- `mock_driver.py` — logs commands, used for developing/testing the network
  and joystick-curve code without hardware.
- `usb_driver.py` — the real driver; a *skeleton* today. Its job is to
  serialize DUML frames (built with `duml.py`, whose framing/CRC are already
  known from public reverse-engineering — see `PROTOCOL_RESEARCH.md`) onto
  whatever transport Phase 4 determines actually reaches the gimbal
  (candidates: a USB CDC-NCM/RNDIS network interface, or DUML-over-WiFi
  after a BLE-bootstrapped pairing — both produce the *same* DUML gimbal
  opcodes, only the transport differs).

This split means Phases 1-3, 6, and 7 can be fully built and tested against
`mock_driver.py` before any real Pocket 3 hardware is involved, and Phase 4's
job is narrowed to exactly one thing: find the transport, then swap
`usb_driver.py`'s send method to use it.

## 4. Network topology

Both Pi and PC join the **same existing router**, per the user's
constraint — no ad-hoc Wi-Fi, no direct Pi↔PC link. This keeps the design
simple (mDNS/broadcast discovery, or a static-IP config for a fixed venue
setup) and matches "10 m to the camera corner, PC in another corner, same
LAN throughout."

Two sub-questions Phase 4 needs to resolve about the *Pocket 3's* own
network posture (not the Pi/PC's, which is fixed):
1. Can the Pocket 3 join the same router as a Wi-Fi station (so the Pi can
   reach it over ordinary IP for control), or does it only ever act as its
   own AP?
2. Does a wired (USB) control channel exist at all when in UVC mode, making
   the Wi-Fi question moot for control (only relevant for video then)?

Both are covered in `PROTOCOL_RESEARCH.md` §4.

## 5. Process layout on the Pi

Four independent systemd units (Phase 9), each restart-on-failure, each
optional so partial hardware failures degrade gracefully instead of taking
the whole box down:

| Unit | Runs | Depends on |
|---|---|---|
| `dji-ndi-capture.service` | `capture_ndi.sh` (ffmpeg) | `/dev/video*` present |
| `dji-gimbal-control.service` | `pi/control/server.py` | USB/BLE to Pocket 3 |
| `dji-status.service` | `pi/status/status_server.py` | none (reads a shared status file the other two write) |
| (PC side, not systemd) | `pc/controller/main.py` | DS4 paired, Pi reachable |

`dji-status.service` is deliberately decoupled from the other two — a web
UI for "what's broken" must not itself depend on the things it reports on.

## 6. What's genuinely unknown vs. engineering-as-usual

To be explicit about where the risk actually is, since that's what this
document was asked to identify:

**Solved / well-trodden (build directly):**
- UVC capture on Linux (Phase 1-2).
- ffmpeg/GStreamer → NDI (Phase 3), modulo the bandwidth tuning in §2.2.
- UDP control protocol, deadzone/expo/smoothing math, DS4 reading via a
  standard gamepad API (Phases 6-7) — none of this is DJI-specific.
- systemd process supervision (Phase 9).

**Needs empirical reverse engineering on real hardware (Phase 4, cannot be
done from this sandboxed session — no physical Pi or Pocket 3 available
here):**
- Whether gimbal control is reachable at all while UVC video is active.
- Which transport carries DUML to/from the Pocket 3 when connected via
  USB-C to a non-phone host (RNDIS/CDC-NCM network interface vs. nothing).
- If USB doesn't expose control, the BLE pairing → WiFi handoff flow
  (opcodes are known from public research, but the exact pairing sequence
  needs to be captured against a real unit).
- Exact scaling/units for the velocity command payload (opcode is known;
  the mapping from "joystick 0-100%" to the raw command range needs
  confirming against real gimbal response).

`duml.py` and the driver abstraction are written so that once Phase 4
answers these empirically, the fix is localized to `usb_driver.py`'s
transport code and a couple of constants — not a redesign.
