"""Sends ControlPacket datagrams to the Pi. Reuses pi/control/protocol.py
as the single source of truth for the wire format rather than
duplicating it — both sides of the link are cloned from the same repo, so
there's no separate-deploy reason to fork the definition. See
docs/PROTOCOL_RESEARCH.md §7.
"""
from __future__ import annotations

import os
import socket
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", ".."))
from pi.control import protocol  # noqa: E402
from pi.control.server import DEFAULT_PORT  # noqa: E402


class NetworkSender:
    def __init__(self, host: str, port: int = DEFAULT_PORT):
        self._addr = (host, port)
        self._sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self._seq = 0

    def send(self, packet: protocol.ControlPacket) -> None:
        self._seq += 1
        packet.seq = self._seq
        self._sock.sendto(protocol.encode(packet.clamp()), self._addr)

    def close(self) -> None:
        self._sock.close()
