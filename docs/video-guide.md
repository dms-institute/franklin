# Assembly video

Install FFmpeg with libx264, DejaVu Sans, a working OpenGL 3.3 context (EGL on headless Linux), and the Python packages in requirements-video.txt. Open the current design in local Studio, choose Build guide and click Generate assembly video (MP4). The browser downloads a silent, captioned video. The server accepts same-origin local requests only. Use the CLI for a saved device and reproducibility manifest.

```bash
python -m pip install -r requirements-video.txt
pa build-guide chair --video artifacts/chair.mp4
pa build-guide device.fdev.zip --video artifacts/device.mp4
```

For device-specific chapters add --annotations notes.json. The notes object must contain the traveler's artifact SHA-256 under traveler. Optional keys include title, footer and steps. Each numeric step string maps to a list of chapters with title, body and items (instance IDs). Each part belongs to its original step and appears once. A defer list may reserve parts for a final preview with final_title and final_note. Hand-written hints need human review. If notes are absent, the current traveler supplies the text.

The exporter checks archive validation, the traveler digest, the sequence finding, step order, coverage and the tutorial acceptance rule. Highlighted parts move along a schematic vertical path. This illustrates sequence only. No collision-free insertion, screw torque, cable routing, physical fit or operating safety is inferred. The companion .video.json lists chapters, absent geometry and hashes. For a stale traveler, regenerate the device package and review any annotations before reuse.
