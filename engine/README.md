# videostudio engine

Python engine behind the `dsh-video-studio` plugin. It turns a storyboard JSON
into scene segments, an audio bed, a concatenated MP4, and three cover images.

```text
python -m videostudio doctor
python -m videostudio build examples/demo/story.json --quality standard
```

Requirements: Python 3.10+, Pillow, NumPy, and an FFmpeg/ffprobe binary
(`VIDEO_STUDIO_FFMPEG` / `VIDEO_STUDIO_FFPROBE`, `vendor/ffmpeg/bin`, or PATH).

Install as a package:

```powershell
pip install -e .
```

The storyboard format, scene types, and CLI options are documented in the
repository root [`README.md`](../README.md). This package is part of
`dsh-video-studio` and is licensed GPL-3.0-or-later.
