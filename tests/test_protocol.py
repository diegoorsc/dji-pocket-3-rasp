import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import pytest

from pi.control import protocol


def test_encode_decode_round_trip():
    packet = protocol.ControlPacket(seq=1, pan=0.5, tilt=-0.25, speed_scale=0.8, recenter=True, mode="follow")
    decoded = protocol.decode(protocol.encode(packet))
    assert decoded.seq == 1
    assert decoded.pan == 0.5
    assert decoded.tilt == -0.25
    assert decoded.speed_scale == 0.8
    assert decoded.recenter is True
    assert decoded.mode == "follow"


def test_clamp_out_of_range_values():
    packet = protocol.ControlPacket(seq=1, pan=5.0, tilt=-5.0, speed_scale=2.0, zoom=-9.0).clamp()
    assert packet.pan == 1.0
    assert packet.tilt == -1.0
    assert packet.speed_scale == 1.0
    assert packet.zoom == -1.0


def test_decode_missing_seq_raises():
    import json
    with pytest.raises(protocol.ProtocolError):
        protocol.decode(json.dumps({"pan": 0.1}).encode())


def test_decode_malformed_json_raises():
    with pytest.raises(protocol.ProtocolError):
        protocol.decode(b"not json {{{")


def test_decode_wrong_version_raises():
    import json
    with pytest.raises(protocol.ProtocolError):
        protocol.decode(json.dumps({"seq": 1, "version": 999}).encode())


def test_decode_fills_defaults():
    import json
    decoded = protocol.decode(json.dumps({"seq": 5}).encode())
    assert decoded.pan == 0.0
    assert decoded.speed_scale == 1.0
    assert decoded.mode is None


def test_is_newer_basic_ordering():
    assert protocol.is_newer(5, None) is True
    assert protocol.is_newer(5, 4) is True
    assert protocol.is_newer(4, 5) is False
    assert protocol.is_newer(5, 5) is False


def test_is_newer_handles_counter_reset():
    # PC-side process restarted, seq counter dropped back to a low number
    assert protocol.is_newer(2, 50000) is True
    # small out-of-order jitter should NOT look like a reset
    assert protocol.is_newer(99, 100) is False
