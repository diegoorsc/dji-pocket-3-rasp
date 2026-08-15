"""Phase 6: UDP control server running on the Pi.

Receives ControlPacket datagrams from the PC (pi/control/protocol.py),
drives a GimbalDriver, and fails safe: if no packet arrives within
`failsafe_timeout`, gimbal velocity is zeroed rather than left at its last
value (see docs/ARCHITECTURE.md §3.2 — this is the one non-negotiable
safety property of the control loop).

Also periodically writes a small status snapshot to a JSON file for the
Phase 8 status UI to read, decoupled from this process (docs/ARCHITECTURE.md
§5) so a status page can report "control server is down" instead of
depending on it.

Usage:
    python -m pi.control.server --mock                     # no hardware needed
    python -m pi.control.server --usb-host 192.168.42.2 --usb-port 6000
"""
from __future__ import annotations

import argparse
import json
import logging
import socket
import time
from pathlib import Path
from typing import Optional

from .gimbal.driver_base import GimbalDriver
from .gimbal.mock_driver import MockGimbalDriver
from .gimbal.usb_driver import UsbGimbalDriver
from . import protocol

logger = logging.getLogger(__name__)

DEFAULT_PORT = 52351
DEFAULT_FAILSAFE_TIMEOUT = 0.3  # seconds of silence before gimbal is stopped
SOCKET_POLL_INTERVAL = 0.1      # how often we wake up to check the failsafe
STATUS_WRITE_INTERVAL = 1.0


class ControlServer:
    def __init__(
        self,
        driver: GimbalDriver,
        host: str = "0.0.0.0",
        port: int = DEFAULT_PORT,
        failsafe_timeout: float = DEFAULT_FAILSAFE_TIMEOUT,
        status_path: Optional[Path] = None,
    ):
        self.driver = driver
        self.host = host
        self.port = port
        self.failsafe_timeout = failsafe_timeout
        self.status_path = status_path

        self._sock: Optional[socket.socket] = None
        self._last_seq: Optional[int] = None
        self._last_packet_ts: Optional[float] = None  # local monotonic time
        self._last_client_addr: Optional[tuple] = None
        self._stopped_for_silence = True
        self._running = False
        self._last_status_write = 0.0
        self._packets_received = 0
        self._packets_discarded = 0

    def start(self) -> None:
        self.driver.connect()
        self._sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self._sock.bind((self.host, self.port))
        self._sock.settimeout(SOCKET_POLL_INTERVAL)
        self._running = True
        logger.info("control server listening on %s:%d", self.host, self.port)

    def stop(self) -> None:
        self._running = False
        if self._sock is not None:
            self._sock.close()
            self._sock = None
        self.driver.disconnect()

    def run_forever(self) -> None:
        self.start()
        try:
            while self._running:
                self._tick()
        finally:
            self.stop()

    def _tick(self) -> None:
        assert self._sock is not None
        try:
            data, addr = self._sock.recvfrom(2048)
            self._handle_packet(data, addr)
        except socket.timeout:
            pass
        except OSError:
            if self._running:
                raise
            return

        self._check_failsafe()
        self._maybe_write_status()

    def _handle_packet(self, data: bytes, addr: tuple) -> None:
        try:
            packet = protocol.decode(data)
        except protocol.ProtocolError as e:
            logger.warning("dropping malformed packet from %s: %s", addr, e)
            self._packets_discarded += 1
            return

        if not protocol.is_newer(packet.seq, self._last_seq):
            logger.debug("dropping stale/duplicate packet seq=%d (last=%s)", packet.seq, self._last_seq)
            self._packets_discarded += 1
            return

        self._last_seq = packet.seq
        self._last_packet_ts = time.monotonic()
        self._last_client_addr = addr
        self._packets_received += 1
        self._stopped_for_silence = False

        pan = packet.pan * packet.speed_scale
        tilt = packet.tilt * packet.speed_scale
        self.driver.set_velocity(pan, tilt)

        if packet.recenter:
            self.driver.recenter()
        if packet.mode:
            self.driver.set_mode(packet.mode)
        # packet.record_toggle / packet.zoom: left for the driver/hardware
        # to wire up once Phase 4/5 confirms those DUML opcodes on real
        # hardware — no-ops today rather than silently-wrong behavior.

    def _check_failsafe(self) -> None:
        if self._stopped_for_silence or self._last_packet_ts is None:
            return
        elapsed = time.monotonic() - self._last_packet_ts
        if elapsed > self.failsafe_timeout:
            logger.warning("no control packet for %.2fs, stopping gimbal (failsafe)", elapsed)
            self.driver.set_velocity(0.0, 0.0)
            self._stopped_for_silence = True

    def status(self) -> dict:
        now = time.monotonic()
        return {
            "connected_to_gimbal": self.driver.is_connected(),
            "client_addr": self._last_client_addr[0] if self._last_client_addr else None,
            "seconds_since_last_packet": (
                round(now - self._last_packet_ts, 3) if self._last_packet_ts is not None else None
            ),
            "failsafe_active": self._stopped_for_silence,
            "packets_received": self._packets_received,
            "packets_discarded": self._packets_discarded,
            "last_seq": self._last_seq,
            "updated_at": time.time(),
        }

    def _maybe_write_status(self) -> None:
        if self.status_path is None:
            return
        now = time.monotonic()
        if now - self._last_status_write < STATUS_WRITE_INTERVAL:
            return
        self._last_status_write = now
        try:
            self.status_path.parent.mkdir(parents=True, exist_ok=True)
            tmp = self.status_path.with_suffix(".tmp")
            tmp.write_text(json.dumps(self.status(), indent=2))
            tmp.replace(self.status_path)
        except OSError as e:
            logger.warning("failed to write status file %s: %s", self.status_path, e)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--host", default="0.0.0.0", help="address to listen on for PC control packets")
    parser.add_argument("--port", type=int, default=DEFAULT_PORT)
    parser.add_argument("--mock", action="store_true", help="use MockGimbalDriver instead of real hardware")
    parser.add_argument("--usb-host", default=None, help="override UsbGimbalDriver host")
    parser.add_argument("--usb-port", type=int, default=None, help="override UsbGimbalDriver port")
    parser.add_argument("--failsafe-timeout", type=float, default=DEFAULT_FAILSAFE_TIMEOUT)
    parser.add_argument("--status-file", default="/run/dji-pocket3/control_status.json")
    parser.add_argument("-v", "--verbose", action="store_true")
    args = parser.parse_args()

    logging.basicConfig(level=logging.DEBUG if args.verbose else logging.INFO)

    driver_kwargs = {}
    if args.usb_host:
        driver_kwargs["host"] = args.usb_host
    if args.usb_port:
        driver_kwargs["port"] = args.usb_port
    driver: GimbalDriver = MockGimbalDriver() if args.mock else UsbGimbalDriver(**driver_kwargs)

    server = ControlServer(
        driver=driver,
        host=args.host,
        port=args.port,
        failsafe_timeout=args.failsafe_timeout,
        status_path=Path(args.status_file) if args.status_file else None,
    )
    try:
        server.run_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
