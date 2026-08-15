"""PC -> Pi control wire protocol.

Not DJI-specific — this is a protocol *we* define for the network hop
between the operator's PC and the Pi. See docs/PROTOCOL_RESEARCH.md §7 for
the design rationale (UDP, freshness over completeness, compact JSON).
"""
from __future__ import annotations

import json
import time
from dataclasses import asdict, dataclass, field
from typing import Optional

PROTOCOL_VERSION = 1


class ProtocolError(Exception):
    pass


@dataclass
class ControlPacket:
    seq: int
    pan: float = 0.0            # normalized -1.0..1.0, post deadzone/expo
    tilt: float = 0.0           # normalized -1.0..1.0, post deadzone/expo
    speed_scale: float = 1.0    # 0.0..1.0, applied on top of pan/tilt
    recenter: bool = False
    mode: Optional[str] = None  # "lock" | "follow" | "fpv" | None
    record_toggle: bool = False
    zoom: float = 0.0           # normalized -1.0..1.0
    ts: float = field(default_factory=time.time)
    version: int = PROTOCOL_VERSION

    def clamp(self) -> "ControlPacket":
        self.pan = max(-1.0, min(1.0, self.pan))
        self.tilt = max(-1.0, min(1.0, self.tilt))
        self.speed_scale = max(0.0, min(1.0, self.speed_scale))
        self.zoom = max(-1.0, min(1.0, self.zoom))
        return self


def encode(packet: ControlPacket) -> bytes:
    return json.dumps(asdict(packet), separators=(",", ":")).encode("utf-8")


def decode(data: bytes) -> ControlPacket:
    try:
        obj = json.loads(data.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as e:
        raise ProtocolError(f"malformed packet: {e}") from e

    if not isinstance(obj, dict) or "seq" not in obj:
        raise ProtocolError("missing required field 'seq'")

    if obj.get("version", PROTOCOL_VERSION) != PROTOCOL_VERSION:
        raise ProtocolError(f"unsupported protocol version {obj.get('version')}")

    try:
        return ControlPacket(
            seq=int(obj["seq"]),
            pan=float(obj.get("pan", 0.0)),
            tilt=float(obj.get("tilt", 0.0)),
            speed_scale=float(obj.get("speed_scale", 1.0)),
            recenter=bool(obj.get("recenter", False)),
            mode=obj.get("mode"),
            record_toggle=bool(obj.get("record_toggle", False)),
            zoom=float(obj.get("zoom", 0.0)),
            ts=float(obj.get("ts", time.time())),
            version=int(obj.get("version", PROTOCOL_VERSION)),
        ).clamp()
    except (TypeError, ValueError) as e:
        raise ProtocolError(f"invalid field value: {e}") from e


def is_newer(seq: int, last_seq: Optional[int], reset_gap: int = 1000) -> bool:
    """True if `seq` should supersede `last_seq` — newer, or the sender's
    counter clearly restarted (e.g. PC-side process was relaunched)."""
    if last_seq is None:
        return True
    if seq > last_seq:
        return True
    return (last_seq - seq) > reset_gap
