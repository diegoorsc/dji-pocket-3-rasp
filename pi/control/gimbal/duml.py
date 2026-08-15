"""DUML frame encode/decode — DJI's internal binary protocol.

Frame/CRC parameters are from public reverse-engineering of the Osmo
Pocket 3 (see docs/PROTOCOL_RESEARCH.md for sources), not derived here.
The CRC *algorithm* is verified in tests/test_duml.py against standard
CRC-8/MAXIM and CRC-16/KERMIT check vectors (same reflected-CRC structure,
different init value) — DJI's specific init constants are applied on top
of that verified engine, since no real captured DUML frame was available
in this sandboxed session to check byte-for-byte against a known-good
example.

Frame layout::

    [0x55] [length:10 bit][version:6 bit] [CRC8] [target:16 LE] [seq:16 BE]
    [flags] [cmdSet] [cmdId] [payload...] [CRC16 LE]

- ``target`` packs sender/receiver as ``sender | (receiver << 8)``.
- ``seq`` is the one big-endian field; everything else is little-endian.
- CRC8 covers the first 3 header bytes only. CRC16 covers the whole frame
  excluding the CRC16 field itself.
"""
from __future__ import annotations

import struct
from dataclasses import dataclass

MAGIC = 0x55

CRC8_POLY = 0x31
CRC8_INIT = 0xEE
CRC16_POLY = 0x1021
CRC16_INIT = 0x496C

# Gimbal command set (cmdSet 0x04) — see docs/PROTOCOL_RESEARCH.md §3.
CMD_SET_GIMBAL = 0x04
CMD_GIMBAL_PWM = 0x01
CMD_GIMBAL_ABS_ANGLE = 0x0A
CMD_GIMBAL_VELOCITY = 0x0C
CMD_GIMBAL_ABS_ANGLE_TIMED = 0x14
CMD_GIMBAL_INCREMENTAL = 0x15
CMD_GIMBAL_TELEMETRY = 0x05
CMD_GIMBAL_MODE = 0x4C

# WiFi/pairing command set (cmdSet 0x07) — needed for Hypothesis B in
# docs/PROTOCOL_RESEARCH.md §4 if USB doesn't expose a control channel.
CMD_SET_WIFI = 0x07
CMD_WIFI_SET_PAIRING_PIN = 0x45
CMD_WIFI_PAIRING_APPROVED = 0x46
CMD_WIFI_CONNECT = 0x47

# PWM-adjacent raw range documented for cmdId 0x01 (raw PWM). Reused as a
# placeholder scale for velocity commands until Phase 5 calibrates the
# actual cmdId 0x0C payload against real hardware — see
# docs/PROTOCOL_RESEARCH.md §6.
_RAW_CENTER = 1024
_RAW_MIN = 363
_RAW_MAX = 1685
_RAW_SPAN = min(_RAW_MAX - _RAW_CENTER, _RAW_CENTER - _RAW_MIN)  # symmetric


def _reflect(value: int, width: int) -> int:
    result = 0
    for i in range(width):
        if value & (1 << i):
            result |= 1 << (width - 1 - i)
    return result


def _crc_reflected(data: bytes, width: int, poly: int, init: int) -> int:
    """Bitwise reflected CRC (RefIn=RefOut=true), table-free."""
    poly_r = _reflect(poly, width)
    mask = (1 << width) - 1
    reg = init & mask
    for byte in data:
        reg ^= byte
        for _ in range(8):
            if reg & 1:
                reg = (reg >> 1) ^ poly_r
            else:
                reg >>= 1
        reg &= mask
    return reg


def crc8(data: bytes, init: int = CRC8_INIT) -> int:
    return _crc_reflected(data, 8, CRC8_POLY, init)


def crc16(data: bytes, init: int = CRC16_INIT) -> int:
    return _crc_reflected(data, 16, CRC16_POLY, init)


class DumlError(Exception):
    pass


class DumlCrcError(DumlError):
    pass


@dataclass
class DumlFrame:
    sender: int
    receiver: int
    seq: int
    flags: int
    cmd_set: int
    cmd_id: int
    payload: bytes = b""
    version: int = 0


def encode_frame(frame: DumlFrame) -> bytes:
    target = (frame.sender & 0xFF) | ((frame.receiver & 0xFF) << 8)

    # header: magic + 10-bit length/6-bit version packed LE, + CRC8
    # command block: target(LE16) + seq(BE16) + flags + cmdSet + cmdId + payload
    command_block = (
        struct.pack("<H", target)
        + struct.pack(">H", frame.seq & 0xFFFF)
        + struct.pack("<BBB", frame.flags & 0xFF, frame.cmd_set & 0xFF, frame.cmd_id & 0xFF)
        + frame.payload
    )

    total_len = 4 + len(command_block) + 2  # header(4) + command_block + crc16(2)
    if total_len > 0x3FF:
        raise DumlError(f"frame too long ({total_len} bytes, max 1023)")
    length_version = (total_len & 0x3FF) | ((frame.version & 0x3F) << 10)

    header_no_crc = struct.pack("<BH", MAGIC, length_version)
    header_crc = crc8(header_no_crc)
    header = header_no_crc + bytes([header_crc])

    frame_no_crc16 = header + command_block
    trailer_crc = crc16(frame_no_crc16)
    return frame_no_crc16 + struct.pack("<H", trailer_crc)


def decode_frame(data: bytes) -> DumlFrame:
    if len(data) < 13:
        raise DumlError(f"frame too short ({len(data)} bytes)")
    if data[0] != MAGIC:
        raise DumlError(f"bad magic byte 0x{data[0]:02x}")

    length_version = struct.unpack_from("<H", data, 1)[0]
    length = length_version & 0x3FF
    version = (length_version >> 10) & 0x3F
    header_crc = data[3]

    if crc8(data[0:3]) != header_crc:
        raise DumlCrcError("header CRC8 mismatch")
    if length > len(data):
        raise DumlError(f"declared length {length} exceeds buffer {len(data)}")

    frame_bytes = data[:length]
    trailer_crc = struct.unpack_from("<H", frame_bytes, length - 2)[0]
    if crc16(frame_bytes[: length - 2]) != trailer_crc:
        raise DumlCrcError("frame CRC16 mismatch")

    target = struct.unpack_from("<H", frame_bytes, 4)[0]
    sender = target & 0xFF
    receiver = (target >> 8) & 0xFF
    seq = struct.unpack_from(">H", frame_bytes, 6)[0]
    flags = frame_bytes[8]
    cmd_set = frame_bytes[9]
    cmd_id = frame_bytes[10]
    payload = frame_bytes[11 : length - 2]

    return DumlFrame(
        sender=sender,
        receiver=receiver,
        seq=seq,
        flags=flags,
        cmd_set=cmd_set,
        cmd_id=cmd_id,
        payload=bytes(payload),
        version=version,
    )


def _scale_velocity(normalized: float) -> int:
    """Map -1.0..1.0 to a signed raw speed value.

    Placeholder mapping pending Phase 4/5 hardware calibration — see
    docs/PROTOCOL_RESEARCH.md §6. Clamped defensively even though callers
    are expected to pass already-clamped input.
    """
    normalized = max(-1.0, min(1.0, normalized))
    return round(normalized * _RAW_SPAN)


def build_velocity_frame(
    pan: float,
    tilt: float,
    roll: float = 0.0,
    sender: int = 0x0A,
    receiver: int = 0x14,
    seq: int = 0,
) -> bytes:
    """Continuous pan/tilt/roll speed command (cmdId 0x0C).

    ``pan``/``tilt``/``roll`` are normalized -1.0..1.0. Payload byte layout
    is a placeholder (3x signed int16 LE) — the opcode is confirmed by
    public research, the exact payload encoding is not; calibrate in
    Phase 5. See docs/PROTOCOL_RESEARCH.md §6.
    """
    payload = struct.pack(
        "<hhh",
        _scale_velocity(pan),
        _scale_velocity(tilt),
        _scale_velocity(roll),
    )
    frame = DumlFrame(
        sender=sender,
        receiver=receiver,
        seq=seq,
        flags=0,
        cmd_set=CMD_SET_GIMBAL,
        cmd_id=CMD_GIMBAL_VELOCITY,
        payload=payload,
    )
    return encode_frame(frame)


def build_recenter_frame(sender: int = 0x0A, receiver: int = 0x14, seq: int = 0) -> bytes:
    """Absolute-angle-to-zero recenter command (cmdId 0x0A).

    Payload byte layout is a placeholder (3x signed int16 LE, centidegrees)
    — needs confirming against real hardware in Phase 5, including whether
    "zero" is gimbal-neutral or last-follow-reference.
    """
    payload = struct.pack("<hhh", 0, 0, 0)
    frame = DumlFrame(
        sender=sender,
        receiver=receiver,
        seq=seq,
        flags=0,
        cmd_set=CMD_SET_GIMBAL,
        cmd_id=CMD_GIMBAL_ABS_ANGLE,
        payload=payload,
    )
    return encode_frame(frame)
