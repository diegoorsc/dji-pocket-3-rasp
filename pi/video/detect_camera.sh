#!/usr/bin/env bash
# Phase 1: confirm the Pocket 3 enumerates as a UVC device and list what
# modes it actually offers. Run this with the Pocket 3 plugged in via USB
# and set to Webcam Mode.
set -euo pipefail

echo "== USB devices (look for a DJI entry) =="
lsusb

echo
echo "== Video capture devices =="
if ! command -v v4l2-ctl >/dev/null 2>&1; then
  echo "v4l2-ctl not found. Install with: sudo apt install v4l-utils" >&2
  exit 1
fi

shopt -s nullglob
devices=(/dev/video*)
if [ ${#devices[@]} -eq 0 ]; then
  echo "No /dev/video* devices found. Is the Pocket 3 in Webcam Mode and plugged in?" >&2
  exit 1
fi

for dev in "${devices[@]}"; do
  echo "--- $dev ---"
  v4l2-ctl --device="$dev" --info || true
  echo
  echo "Supported formats for $dev:"
  v4l2-ctl --device="$dev" --list-formats-ext || true
  echo
done

echo "== Done =="
echo "Note which /dev/videoN is the Pocket 3's actual video-capture node"
echo "(a UVC camera often exposes more than one /dev/video* node, only one"
echo "of which streams frames) — use that one in capture_ndi.sh / CAMERA_DEVICE."
