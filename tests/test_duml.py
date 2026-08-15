"""Tests for pi/control/gimbal/duml.py.

The reflected-CRC *engine* is validated against standard, independently
published check vectors (CRC-8/MAXIM and CRC-16/KERMIT use the same
reflected structure DJI's CRC8/CRC16 use, just different init constants).
DJI's specific init constants (0xEE / 0x496C) come from public
reverse-engineering of the Osmo Pocket 3 (see docs/PROTOCOL_RESEARCH.md)
and are exercised here via round-trip + corruption-detection tests, since
no real captured DUML frame was available to check byte-for-byte.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from pi.control.gimbal import duml  # noqa: E402


def test_crc8_matches_maxim_check_vector():
    # CRC-8/MAXIM: poly=0x31, init=0x00, refin=refout=true, xorout=0x00,
    # check("123456789") == 0xA1
    assert duml.crc8(b"123456789", init=0x00) == 0xA1


def test_crc16_matches_kermit_check_vector():
    # CRC-16/KERMIT: poly=0x1021, init=0x0000, refin=refout=true,
    # xorout=0x0000, check("123456789") == 0x2189
    assert duml.crc16(b"123456789", init=0x0000) == 0x2189


def test_encode_decode_round_trip():
    frame = duml.DumlFrame(
        sender=0x0A,
        receiver=0x14,
        seq=42,
        flags=0,
        cmd_set=duml.CMD_SET_GIMBAL,
        cmd_id=duml.CMD_GIMBAL_VELOCITY,
        payload=b"\x01\x02\x03\x04",
    )
    encoded = duml.encode_frame(frame)
    decoded = duml.decode_frame(encoded)

    assert decoded.sender == frame.sender
    assert decoded.receiver == frame.receiver
    assert decoded.seq == frame.seq
    assert decoded.flags == frame.flags
    assert decoded.cmd_set == frame.cmd_set
    assert decoded.cmd_id == frame.cmd_id
    assert decoded.payload == frame.payload


def test_round_trip_with_empty_payload():
    frame = duml.DumlFrame(
        sender=1, receiver=2, seq=0, flags=0,
        cmd_set=duml.CMD_SET_GIMBAL, cmd_id=duml.CMD_GIMBAL_TELEMETRY,
    )
    decoded = duml.decode_frame(duml.encode_frame(frame))
    assert decoded.payload == b""


def test_decode_rejects_bad_magic():
    frame = duml.encode_frame(duml.DumlFrame(sender=1, receiver=2, seq=0, flags=0, cmd_set=0, cmd_id=0))
    corrupted = bytes([0x00]) + frame[1:]
    try:
        duml.decode_frame(corrupted)
        assert False, "expected DumlError"
    except duml.DumlError:
        pass


def test_decode_detects_header_crc_corruption():
    frame = bytearray(duml.encode_frame(duml.DumlFrame(sender=1, receiver=2, seq=5, flags=0, cmd_set=1, cmd_id=1)))
    frame[3] ^= 0xFF  # flip the header CRC8 byte
    try:
        duml.decode_frame(bytes(frame))
        assert False, "expected DumlCrcError"
    except duml.DumlCrcError:
        pass


def test_decode_detects_payload_corruption():
    frame = bytearray(duml.encode_frame(
        duml.DumlFrame(sender=1, receiver=2, seq=5, flags=0, cmd_set=1, cmd_id=1, payload=b"\x10\x20")
    ))
    frame[11] ^= 0xFF  # flip a payload byte, leaving CRC16 stale
    try:
        duml.decode_frame(bytes(frame))
        assert False, "expected DumlCrcError"
    except duml.DumlCrcError:
        pass


def test_build_velocity_frame_is_valid_duml():
    encoded = duml.build_velocity_frame(pan=0.5, tilt=-0.25, seq=7)
    decoded = duml.decode_frame(encoded)
    assert decoded.cmd_set == duml.CMD_SET_GIMBAL
    assert decoded.cmd_id == duml.CMD_GIMBAL_VELOCITY
    assert len(decoded.payload) == 6  # 3x int16


def test_scale_velocity_clamps_and_centers():
    assert duml._scale_velocity(0.0) == 0
    assert duml._scale_velocity(1.0) == duml._RAW_SPAN
    assert duml._scale_velocity(-1.0) == -duml._RAW_SPAN
    assert duml._scale_velocity(2.0) == duml._scale_velocity(1.0)  # clamped
    assert duml._scale_velocity(-2.0) == duml._scale_velocity(-1.0)


def test_build_recenter_frame_is_valid_duml():
    encoded = duml.build_recenter_frame(seq=3)
    decoded = duml.decode_frame(encoded)
    assert decoded.cmd_set == duml.CMD_SET_GIMBAL
    assert decoded.cmd_id == duml.CMD_GIMBAL_ABS_ANGLE
