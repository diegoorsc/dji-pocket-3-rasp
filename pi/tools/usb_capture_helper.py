"""Phase 4 helper: describe the Pocket 3's full USB interface set and
(optionally) probe a candidate host:port for a DUML responder.

This does not do anything DJI-protocol-magic — it automates the two
mechanical steps in docs/PROTOCOL_RESEARCH.md §4 step 1-2 so whoever runs
Phase 4 on real hardware isn't hand-typing `lsusb -v` parsing:

  --describe        dump full USB descriptors + currently-up network
                     interfaces, so you can compare "UVC-mode Pocket 3"
                     against "non-UVC-mode Pocket 3" and spot any extra
                     interface (network-class especially) that appears.
  --probe-duml HOST PORT
                     send a harmless DUML telemetry-request frame
                     (gimbal cmdSet, telemetry cmdId, empty payload) to
                     HOST:PORT over UDP and report whether anything
                     answers within a short timeout — a positive hit
                     confirms Hypothesis A/B's transport guess.

Run on the Raspberry Pi with the Pocket 3 attached.
"""
from __future__ import annotations

import argparse
import os
import socket
import subprocess
import sys
import time

# allow running directly (`python pi/tools/usb_capture_helper.py`) as well
# as via `python -m pi.tools.usb_capture_helper`
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", ".."))
from pi.control.gimbal import duml  # noqa: E402


def describe() -> None:
    print("== lsusb ==")
    _run(["lsusb"])
    print("\n== lsusb -v (full descriptors, look for non-UVC/UAC interfaces) ==")
    _run(["lsusb", "-v"])
    print("\n== network interfaces (look for a new one after plugging in) ==")
    _run(["ip", "-brief", "address"])
    print("\n== dmesg tail (kernel driver binding messages) ==")
    _run(["dmesg"], tail=40)


def _run(cmd: list[str], tail: int | None = None) -> None:
    try:
        out = subprocess.run(cmd, capture_output=True, text=True, check=False).stdout
    except FileNotFoundError:
        print(f"  ({cmd[0]} not installed)")
        return
    lines = out.splitlines()
    if tail:
        lines = lines[-tail:]
    print("\n".join(lines))


def probe_duml(host: str, port: int, timeout: float = 2.0) -> None:
    frame = duml.encode_frame(
        duml.DumlFrame(
            sender=0x0A,
            receiver=0x14,
            seq=1,
            flags=0,
            cmd_set=duml.CMD_SET_GIMBAL,
            cmd_id=duml.CMD_GIMBAL_TELEMETRY,
            payload=b"",
        )
    )
    print(f"Sending {len(frame)}-byte DUML telemetry-request frame to {host}:{port} (UDP)...")
    print(f"  hex: {frame.hex()}")
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    sock.settimeout(timeout)
    sent_at = time.monotonic()
    sock.sendto(frame, (host, port))
    try:
        data, addr = sock.recvfrom(4096)
    except socket.timeout:
        print(f"No response within {timeout}s. Either wrong host/port, wrong transport, "
              "or the device doesn't speak DUML here (see Hypothesis C).")
        return
    elapsed = (time.monotonic() - sent_at) * 1000
    print(f"Got {len(data)} bytes from {addr} in {elapsed:.1f} ms: {data.hex()}")
    try:
        reply = duml.decode_frame(data)
        print(f"Parsed as DUML: cmdSet=0x{reply.cmd_set:02x} cmdId=0x{reply.cmd_id:02x} "
              f"payload={reply.payload.hex()}")
    except duml.DumlError as e:
        print(f"Response did not parse as a DUML frame ({e}) — may be a different protocol "
              "on this port, still worth investigating.")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--describe", action="store_true")
    parser.add_argument("--probe-duml", nargs=2, metavar=("HOST", "PORT"))
    args = parser.parse_args()

    if args.describe:
        describe()
    if args.probe_duml:
        host, port = args.probe_duml
        probe_duml(host, int(port))
    if not args.describe and not args.probe_duml:
        parser.print_help()


if __name__ == "__main__":
    main()
