# Video pipeline (Phases 1-3)

## One-time setup on the Pi

1. `sudo apt install v4l-utils ffmpeg gstreamer1.0-tools gstreamer1.0-plugins-base gstreamer1.0-plugins-good`
2. Install the **NDI SDK for Linux (ARM64)** from ndi.video — free to
   download/use, but proprietary, so it's not vendored in this repo. Note
   its install prefix (commonly `/usr/local` or `/opt/NDI SDK for Linux`);
   both `capture_ndi.sh` (ffmpeg) and `capture_ndi_gst.sh` (GStreamer) need
   a build that links against it:
   - **ffmpeg**: needs `--enable-libndi_newtek` at build time — the
     Raspberry Pi OS package doesn't ship this, so this means building
     ffmpeg from source once (`./configure --enable-libndi_newtek ...`
     plus your usual codec flags). Check with
     `ffmpeg -muxers 2>/dev/null | grep libndi_newtek` after building.
   - **GStreamer**: build `gst-plugin-ndi` (github: `teltek/gst-plugin-ndi`
     or `notedit/gst-plugin-ndi`) against the same SDK, then confirm with
     `gst-inspect-1.0 ndisink`.

   Pick **one** of the two paths — `capture_ndi.sh` or
   `capture_ndi_gst.sh` — based on which build goes more smoothly on your
   Pi; both produce the same NDI output.

## Order of operations

1. `./detect_camera.sh` — confirms UVC enumeration and prints the exact
   modes the Pocket 3 offers in Webcam Mode (Phase 1). **Read the
   `--list-formats-ext` output carefully** — gimbal-camera UVC modes often
   only offer MJPEG, not raw YUY2, at higher resolutions; set
   `PIXEL_FORMAT`/`WIDTH`/`HEIGHT`/`FPS` env vars for the other scripts to
   match what's actually reported here rather than assuming 1080p60/YUY2.
2. `./preview_local.sh` — confirms frames actually flow (Phase 2).
3. `./capture_ndi.sh` or `./capture_ndi_gst.sh` — publishes NDI (Phase 3).
   On the PC, open OBS with the DistroAV/NDI plugin installed, add an
   "NDI Source", and it should list `DJI Osmo Pocket 3` (or whatever
   `NDI_NAME` was set to).

## If full NDI bandwidth is unstable over Wi-Fi

See `docs/ARCHITECTURE.md` §2.2. First thing to try: lower `WIDTH`/
`HEIGHT`/`FPS` (e.g. `FPS=30` or `HEIGHT=720`) before concluding NDI itself
won't work over the link — full NDI at 1080p60 wants ~100+ Mbps, which is a
lot to ask of a 10 m Wi-Fi hop with other clients on the same router.
