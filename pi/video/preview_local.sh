#!/usr/bin/env bash
# Phase 2: confirm frames actually flow (not just that the device
# enumerates). Opens a local ffplay window if a display is available
# (e.g. HDMI or VNC with X forwarding); otherwise records a short test
# clip to disk so you can pull it off and inspect it.
set -euo pipefail

CAMERA_DEVICE="${CAMERA_DEVICE:-/dev/video0}"
WIDTH="${WIDTH:-1920}"
HEIGHT="${HEIGHT:-1080}"
FPS="${FPS:-30}"
PIXEL_FORMAT="${PIXEL_FORMAT:-mjpeg}"  # match what detect_camera.sh reported

if ! command -v ffmpeg >/dev/null 2>&1; then
  echo "ffmpeg not found. Install with: sudo apt install ffmpeg" >&2
  exit 1
fi

if [ -n "${DISPLAY:-}" ] && command -v ffplay >/dev/null 2>&1; then
  echo "Previewing $CAMERA_DEVICE locally (Ctrl+C to stop)..."
  exec ffplay -f v4l2 -input_format "$PIXEL_FORMAT" -video_size "${WIDTH}x${HEIGHT}" \
    -framerate "$FPS" -i "$CAMERA_DEVICE"
else
  OUT="${1:-/tmp/pocket3_test_clip.mp4}"
  echo "No DISPLAY detected; recording a 5s test clip to $OUT instead."
  ffmpeg -y -f v4l2 -input_format "$PIXEL_FORMAT" -video_size "${WIDTH}x${HEIGHT}" \
    -framerate "$FPS" -i "$CAMERA_DEVICE" -t 5 -c:v copy "$OUT"
  echo "Wrote $OUT — copy it off the Pi and confirm it's a real, non-corrupt clip."
fi
