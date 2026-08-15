#!/usr/bin/env bash
# Alternative to capture_ndi.sh using GStreamer's ndisink (gst-plugin-ndi)
# instead of an NDI-enabled ffmpeg build. Same NDI SDK dependency either
# way — see pi/video/README.md. Prefer this path if building ffmpeg with
# --enable-libndi_newtek proves troublesome on Raspberry Pi OS.
set -euo pipefail

CAMERA_DEVICE="${CAMERA_DEVICE:-/dev/video0}"
WIDTH="${WIDTH:-1920}"
HEIGHT="${HEIGHT:-1080}"
FPS="${FPS:-30}"
NDI_NAME="${NDI_NAME:-DJI Osmo Pocket 3}"

if ! command -v gst-launch-1.0 >/dev/null 2>&1; then
  echo "gst-launch-1.0 not found. Install with: sudo apt install gstreamer1.0-tools gstreamer1.0-plugins-base gstreamer1.0-plugins-good" >&2
  exit 1
fi

if ! gst-inspect-1.0 ndisink >/dev/null 2>&1; then
  echo "ndisink element not found. Build/install gst-plugin-ndi against the NDI SDK." >&2
  echo "See pi/video/README.md." >&2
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
  "backend": "gstreamer",
  "started_at": $(date +%s)
}
EOF

echo "Publishing $CAMERA_DEVICE as NDI source '$NDI_NAME' (${WIDTH}x${HEIGHT}@${FPS}) via GStreamer..."
exec gst-launch-1.0 -e \
  v4l2src device="$CAMERA_DEVICE" ! \
  image/jpeg,width="$WIDTH",height="$HEIGHT",framerate="${FPS}/1" ! \
  jpegdec ! videoconvert ! video/x-raw,format=UYVY ! \
  ndisink ndi-name="$NDI_NAME"
