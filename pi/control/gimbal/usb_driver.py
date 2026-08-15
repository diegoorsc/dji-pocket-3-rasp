"""Real gimbal driver — the one piece that needs Phase 4's findings.

This is a skeleton, not a finished driver: the DUML *framing* is
implemented and tested (see duml.py), but which transport actually
carries those frames to the Pocket 3 is the open question in
docs/PROTOCOL_RESEARCH.md §4. Both leading hypotheses land on the same
shape — a socket to a small private IP range — so this class is written
against that shape now:

- Hypothesis A (USB exposes a CDC-NCM/RNDIS network interface): once
  `pi/tools/usb_capture_helper.py --describe` identifies the interface and
  its IP, bring it up with the kernel's `rndis_host`/`cdc_ether` driver and
  pass that interface's peer IP/port here.
- Hypothesis B (BLE-bootstrapped WiFi, no USB control channel): same
  socket-based send path, just reached over the Pi's WiFi interface
  instead of a USB-network one, after a one-time BLE pairing handshake
  (cmdSet 0x07) — not implemented here yet, would live in a sibling
  `ble_pairing.py` if Phase 4 lands on this hypothesis.

If Phase 4 finds neither (Hypothesis C — no control channel while UVC
video is active), this class doesn't get finished at all and the fallback
in docs/PROTOCOL_RESEARCH.md §5 applies instead.

**Not usable as-is** — `host`/`port` are placeholders and `connect()`
deliberately raises until they're filled in from real hardware findings.
"""
from __future__ import annotations

import logging
import socket

from . import duml
from .driver_base import GimbalDriver

logger = logging.getLogger(__name__)

# Placeholders — replace once Phase 4 identifies the real transport.
DEFAULT_HOST = "192.168.42.2"  # common DJI USB-tethered peer address pattern
DEFAULT_PORT = 0  # unknown; fill in from Phase 4 capture


class UsbGimbalDriver(GimbalDriver):
    def __init__(self, host: str = DEFAULT_HOST, port: int = DEFAULT_PORT, seq_start: int = 1):
        self._host = host
        self._port = port
        self._sock: socket.socket | None = None
        self._seq = seq_start
        self._connected = False

    def connect(self) -> None:
        if not self._port:
            raise RuntimeError(
                "UsbGimbalDriver is a Phase-4 skeleton: no confirmed transport/port yet. "
                "See docs/PROTOCOL_RESEARCH.md §4. Use MockGimbalDriver until this is filled in."
            )
        self._sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self._sock.connect((self._host, self._port))
        self._connected = True
        logger.info("usb gimbal driver: connected to %s:%d", self._host, self._port)

    def disconnect(self) -> None:
        if self._sock is not None:
            self._sock.close()
            self._sock = None
        self._connected = False

    def is_connected(self) -> bool:
        return self._connected

    def _next_seq(self) -> int:
        self._seq = (self._seq + 1) & 0xFFFF
        return self._seq

    def _send(self, frame_bytes: bytes) -> None:
        if not self._connected or self._sock is None:
            raise RuntimeError("not connected")
        self._sock.send(frame_bytes)

    def set_velocity(self, pan: float, tilt: float, roll: float = 0.0) -> None:
        frame = duml.build_velocity_frame(pan, tilt, roll, seq=self._next_seq())
        self._send(frame)

    def recenter(self) -> None:
        frame = duml.build_recenter_frame(seq=self._next_seq())
        self._send(frame)

    def set_mode(self, mode: str) -> None:
        # cmdId 0x4C payload encoding (lock/follow/fpv -> byte value) is
        # not yet confirmed against real hardware; placeholder mapping.
        mode_byte = {"lock": 0, "follow": 1, "fpv": 2}.get(mode)
        if mode_byte is None:
            raise ValueError(f"unknown mode {mode!r}")
        frame = duml.encode_frame(
            duml.DumlFrame(
                sender=0x0A,
                receiver=0x14,
                seq=self._next_seq(),
                flags=0,
                cmd_set=duml.CMD_SET_GIMBAL,
                cmd_id=duml.CMD_GIMBAL_MODE,
                payload=bytes([mode_byte]),
            )
        )
        self._send(frame)
