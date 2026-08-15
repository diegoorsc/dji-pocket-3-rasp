#!/usr/bin/env bash
# Phase 3: UVC capture -> NDI, published on the local network as
# "${NDI_NAME}". Requires an ffmpeg build with libndi_newtek support and
# the NDI SDK for Linux ARM64 installed — see pi/video/README.md.
#
# Deliberately a thin wrapper, not a custom daemon: ffmpeg already does
# "capture device -> encode -> NDI sink" in one process, and systemd
# (pi/systemd/dji-ndi-capture.service) handles restart-on-failure. See
# docs/ARCHITECTURE.md §2.3 for the reasoning.
set -euo pipefail

CAMERA_DEVICE="${CAMERA_DEVICE:-/dev/video0}"
WIDTH="${WIDTH:-1920}"
HEIGHT="${HEIGHT:-1080}"
FPS="${FPS:-30}"
PIXEL_FORMAT="${PIXEL_FORMAT:-mjpeg}"
NDI_NAME="${NDI_NAME:-DJI Osmo Pocket 3}"

if ! command -v ffmpeg >/dev/null 2>&1; then
  echo "ffmpeg not found. Install with: sudo apt install ffmpeg" >&2
  exit 1
fi

if ! ffmpeg -hide_banner -muxers 2>/dev/null | grep -qi 'libndi_newtek'; then
  echo "This ffmpeg build lacks libndi_newtek support." >&2
  echo "See pi/video/README.md for how to build ffmpeg with NDI support," >&2
  echo "or use capture_ndi_gst.sh (GStreamer's ndisink) instead." >&2
  exit 1
fi

STATUS_FILE="${VIDEO_STATUS_FILE:-/run/dji-pocket3/video_status.json}"
mkdir -p "$(dirname "$STATUS_FILE")" 2>/dev/null || true
cat > "$STATUS_FILE" <<EOF 2>/dev/null || true
{
  "camera_device": "$CAMERA_DEVICE",
  "width": $WIDTH,
  "height": $HEIGHT,
  "fps": $FPS,
  "ndi_name": "$NDI_NAME",
  "backend": "ffmpeg",
  "started_at": $(date +%s)
}
EOF

echo "Publishing $CAMERA_DEVICE as NDI source '$NDI_NAME' (${WIDTH}x${HEIGHT}@${FPS})..."
exec ffmpeg -hide_banner -loglevel warning \
  -f v4l2 -input_format "$PIXEL_FORMAT" -video_size "${WIDTH}x${HEIGHT}" -framerate "$FPS" \
  -i "$CAMERA_DEVICE" \
  -pix_fmt uyvy422 \
  -f libndi_newtek -ndi_name "$NDI_NAME" -
