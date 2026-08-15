"""Phase 8: small status web UI for the Pi.

Deliberately stdlib-only (http.server) — no Flask/etc — per the brief's
"minimize consumption, avoid unnecessary processes" power constraint
(Phase 7) and per docs/ARCHITECTURE.md §5: the status page must not
depend on the same things it's reporting on, so it reads state from disk
(status files the other services write) and does cheap live system
checks, rather than importing/embedding the control server or video
pipeline in-process.

Run:
    python -m pi.status.status_server
Then browse to http://<pi-ip>:8080/
"""
from __future__ import annotations

import argparse
import json
import os
import socket
import subprocess
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

CONTROL_STATUS_FILE = Path(os.environ.get("CONTROL_STATUS_FILE", "/run/dji-pocket3/control_status.json"))
VIDEO_STATUS_FILE = Path(os.environ.get("VIDEO_STATUS_FILE", "/run/dji-pocket3/video_status.json"))
CAMERA_DEVICE = os.environ.get("CAMERA_DEVICE", "/dev/video0")
SYSTEMD_UNITS = {
    "video": "dji-ndi-capture.service",
    "control": "dji-gimbal-control.service",
}
CONTROL_STALE_AFTER = 2.0  # seconds; PC/DS4 considered disconnected past this


def get_pi_ip() -> str:
    # standard no-packets-sent trick to find the outbound-facing local IP
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.connect(("8.8.8.8", 80))
        return s.getsockname()[0]
    except OSError:
        return "unknown"
    finally:
        s.close()


def systemd_unit_active(unit: str) -> str:
    try:
        result = subprocess.run(
            ["systemctl", "is-active", unit], capture_output=True, text=True, timeout=2
        )
        return result.stdout.strip() or "unknown"
    except (FileNotFoundError, subprocess.TimeoutExpired):
        return "unknown (not running under systemd)"


def _read_json(path: Path) -> dict | None:
    try:
        return json.loads(path.read_text())
    except (OSError, json.JSONDecodeError):
        return None


def build_status() -> dict:
    control = _read_json(CONTROL_STATUS_FILE)
    video = _read_json(VIDEO_STATUS_FILE)

    pc_connected = False
    if control and control.get("seconds_since_last_packet") is not None:
        pc_connected = control["seconds_since_last_packet"] < CONTROL_STALE_AFTER

    return {
        "pi_ip": get_pi_ip(),
        "usb_camera_present": os.path.exists(CAMERA_DEVICE),
        "camera_device": CAMERA_DEVICE,
        "video": {
            "service_state": systemd_unit_active(SYSTEMD_UNITS["video"]),
            "resolution": f"{video['width']}x{video['height']}" if video else None,
            "fps": video.get("fps") if video else None,
            "ndi_name": video.get("ndi_name") if video else None,
            "backend": video.get("backend") if video else None,
        },
        "control": {
            "service_state": systemd_unit_active(SYSTEMD_UNITS["control"]),
            "gimbal_connected": control.get("connected_to_gimbal") if control else None,
            "pc_connected": pc_connected,
            "pc_address": control.get("client_addr") if control else None,
            "seconds_since_last_packet": control.get("seconds_since_last_packet") if control else None,
            "failsafe_active": control.get("failsafe_active") if control else None,
        },
        "generated_at": time.time(),
    }


PAGE_TEMPLATE = """<!doctype html>
<html>
<head>
<meta charset="utf-8">
<title>DJI Pocket 3 Rig Status</title>
<meta http-equiv="refresh" content="3">
<style>
body {{ font-family: system-ui, sans-serif; background: #111; color: #eee; padding: 2rem; }}
h1 {{ font-size: 1.3rem; }}
table {{ border-collapse: collapse; margin-bottom: 1.5rem; }}
td {{ padding: 0.3rem 1rem; border-bottom: 1px solid #333; }}
.ok {{ color: #4caf50; }}
.bad {{ color: #f44336; }}
.unknown {{ color: #999; }}
</style>
</head>
<body>
<h1>DJI Osmo Pocket 3 rig — {pi_ip}</h1>
<table>
<tr><td>Pi IP</td><td>{pi_ip}</td></tr>
<tr><td>USB camera present</td><td class="{usb_class}">{usb_camera_present}</td></tr>
<tr><td>Video service</td><td class="{video_svc_class}">{video_service_state}</td></tr>
<tr><td>NDI source name</td><td>{ndi_name}</td></tr>
<tr><td>Resolution / FPS</td><td>{resolution} @ {fps}</td></tr>
<tr><td>Control service</td><td class="{control_svc_class}">{control_service_state}</td></tr>
<tr><td>Gimbal connected</td><td class="{gimbal_class}">{gimbal_connected}</td></tr>
<tr><td>PC / controller connected</td><td class="{pc_class}">{pc_connected}</td></tr>
<tr><td>PC address</td><td>{pc_address}</td></tr>
<tr><td>Failsafe active</td><td class="{failsafe_class}">{failsafe_active}</td></tr>
</table>
<p><a href="/status.json">raw JSON</a> — auto-refreshes every 3s.</p>
</body>
</html>
"""


def _cls(value, good_value=True) -> str:
    if value is None:
        return "unknown"
    return "ok" if value == good_value else "bad"


def render_html(status: dict) -> str:
    v, c = status["video"], status["control"]
    return PAGE_TEMPLATE.format(
        pi_ip=status["pi_ip"],
        usb_camera_present=status["usb_camera_present"],
        usb_class=_cls(status["usb_camera_present"]),
        video_service_state=v["service_state"],
        video_svc_class=_cls(v["service_state"], "active"),
        ndi_name=v["ndi_name"] or "-",
        resolution=v["resolution"] or "-",
        fps=v["fps"] or "-",
        control_service_state=c["service_state"],
        control_svc_class=_cls(c["service_state"], "active"),
        gimbal_connected=c["gimbal_connected"],
        gimbal_class=_cls(c["gimbal_connected"]),
        pc_connected=c["pc_connected"],
        pc_class=_cls(c["pc_connected"]),
        pc_address=c["pc_address"] or "-",
        failsafe_active=c["failsafe_active"],
        failsafe_class=_cls(c["failsafe_active"], False),
    )


class StatusHandler(BaseHTTPRequestHandler):
    def log_message(self, format, *args):  # noqa: A002 - stdlib signature
        pass  # keep the status page quiet in logs; it's polled every 3s

    def do_GET(self) -> None:
        status = build_status()
        if self.path == "/status.json":
            body = json.dumps(status, indent=2).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
        else:
            body = render_html(status).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--host", default="0.0.0.0")
    parser.add_argument("--port", type=int, default=8080)
    args = parser.parse_args()

    server = ThreadingHTTPServer((args.host, args.port), StatusHandler)
    print(f"Status UI on http://{args.host}:{args.port}/")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
