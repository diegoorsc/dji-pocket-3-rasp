"""Integration-style test of ControlServer against MockGimbalDriver — no
hardware, no real sockets to another host (loopback UDP), exercises the
failsafe behavior called out in docs/ARCHITECTURE.md §3.2."""
import socket
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from pi.control import protocol
from pi.control.gimbal.mock_driver import MockGimbalDriver
from pi.control.server import ControlServer


def _free_port() -> int:
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()
    return port


def _send(port: int, packet: protocol.ControlPacket) -> None:
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    s.sendto(protocol.encode(packet), ("127.0.0.1", port))
    s.close()


def test_control_packet_drives_mock_gimbal():
    driver = MockGimbalDriver()
    port = _free_port()
    server = ControlServer(driver, host="127.0.0.1", port=port, failsafe_timeout=1.0)
    server.start()
    try:
        _send(port, protocol.ControlPacket(seq=1, pan=0.4, tilt=-0.2, speed_scale=1.0))
        server._tick()
        assert driver.last_pan == 0.4
        assert driver.last_tilt == -0.2
    finally:
        server.stop()


def test_speed_scale_is_applied():
    driver = MockGimbalDriver()
    port = _free_port()
    server = ControlServer(driver, host="127.0.0.1", port=port, failsafe_timeout=1.0)
    server.start()
    try:
        _send(port, protocol.ControlPacket(seq=1, pan=1.0, tilt=1.0, speed_scale=0.5))
        server._tick()
        assert driver.last_pan == 0.5
        assert driver.last_tilt == 0.5
    finally:
        server.stop()


def test_stale_packet_is_ignored():
    driver = MockGimbalDriver()
    port = _free_port()
    server = ControlServer(driver, host="127.0.0.1", port=port, failsafe_timeout=1.0)
    server.start()
    try:
        _send(port, protocol.ControlPacket(seq=10, pan=0.9, tilt=0.0))
        server._tick()
        _send(port, protocol.ControlPacket(seq=3, pan=-0.9, tilt=0.0))  # older seq
        server._tick()
        assert driver.last_pan == 0.9  # stale packet must not override
    finally:
        server.stop()


def test_recenter_and_mode_commands():
    driver = MockGimbalDriver()
    port = _free_port()
    server = ControlServer(driver, host="127.0.0.1", port=port, failsafe_timeout=1.0)
    server.start()
    try:
        _send(port, protocol.ControlPacket(seq=1, recenter=True, mode="lock"))
        server._tick()
        assert driver.recenter_count == 1
        assert driver.mode == "lock"
    finally:
        server.stop()


def test_failsafe_stops_gimbal_on_silence():
    driver = MockGimbalDriver()
    port = _free_port()
    server = ControlServer(driver, host="127.0.0.1", port=port, failsafe_timeout=0.05)
    server.start()
    try:
        _send(port, protocol.ControlPacket(seq=1, pan=0.7, tilt=0.7))
        server._tick()
        assert driver.last_pan == 0.7

        time.sleep(0.15)
        server._tick()  # times out on recv, should trigger failsafe check
        assert driver.last_pan == 0.0
        assert driver.last_tilt == 0.0
    finally:
        server.stop()


def test_malformed_packet_does_not_crash_server():
    driver = MockGimbalDriver()
    port = _free_port()
    server = ControlServer(driver, host="127.0.0.1", port=port, failsafe_timeout=1.0)
    server.start()
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.sendto(b"garbage not json", ("127.0.0.1", port))
        s.close()
        server._tick()
        assert server._packets_discarded == 1
    finally:
        server.stop()
