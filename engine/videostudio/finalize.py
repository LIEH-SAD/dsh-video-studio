"""Concatenate segments and mux the mastered audio bed."""

from __future__ import annotations

import shutil
from pathlib import Path

from .config import Story
from .media import find_ffmpeg, probe, run
from .render import Segment


def _concat_checked(story: Story, segments: list[Segment], work: Path, ffmpeg: Path) -> Path:
    listing = work / "segments.txt"
    listing.write_text(
        "\n".join(f"file '{segment.path.as_posix()}'" for segment in segments) + "\n",
        encoding="utf-8",
    )
    silent = work / "video_silent.mp4"
    try:
        run(
            [
                str(ffmpeg),
                "-y",
                "-hide_banner",
                "-loglevel",
                "error",
                "-f",
                "concat",
                "-safe",
                "0",
                "-i",
                str(listing),
                "-c",
                "copy",
                "-movflags",
                "+faststart",
                str(silent),
            ],
            work / "concat.log",
        )
        return silent
    except Exception:
        # Frame-accurate fallback when stream copy rejects mismatched timestamps.
        run(
            [
                str(ffmpeg),
                "-y",
                "-hide_banner",
                "-loglevel",
                "error",
                "-f",
                "concat",
                "-safe",
                "0",
                "-i",
                str(listing),
                "-c:v",
                "libx264",
                "-preset",
                "medium",
                "-crf",
                "18",
                "-pix_fmt",
                "yuv420p",
                "-movflags",
                "+faststart",
                str(silent),
            ],
            work / "concat-reencode.log",
        )
        return silent


def finalize(
    story: Story,
    segments: list[Segment],
    work: Path,
    output: Path,
    audio: Path | None = None,
) -> dict:
    if not segments:
        raise ValueError("no segments to finalize")
    ffmpeg = find_ffmpeg(story)
    silent = _concat_checked(story, segments, work, ffmpeg)

    output.parent.mkdir(parents=True, exist_ok=True)
    if audio is not None and audio.is_file():
        run(
            [
                str(ffmpeg),
                "-y",
                "-hide_banner",
                "-loglevel",
                "error",
                "-i",
                str(silent),
                "-i",
                str(audio),
                "-map",
                "0:v:0",
                "-map",
                "1:a:0",
                "-c:v",
                "copy",
                "-c:a",
                "aac",
                "-b:a",
                "192k",
                "-movflags",
                "+faststart",
                "-shortest",
                str(output),
            ],
            work / "mux.log",
        )
    else:
        run(
            [
                str(ffmpeg),
                "-y",
                "-hide_banner",
                "-loglevel",
                "error",
                "-i",
                str(silent),
                "-c",
                "copy",
                "-movflags",
                "+faststart",
                str(output),
            ],
            work / "mux-silent.log",
        )
        if not output.exists():
            shutil.copy2(silent, output)

    info = probe(output)
    video_stream = next(
        (stream for stream in info.get("streams", []) if stream.get("codec_type") == "video"), {}
    )
    return {
        "path": str(output),
        "size": output.stat().st_size,
        "duration": float((info.get("format") or {}).get("duration", 0.0)),
        "width": int(video_stream.get("width", 0)),
        "height": int(video_stream.get("height", 0)),
        "video_codec": video_stream.get("codec_name", ""),
        "audio": audio is not None and audio.is_file(),
    }
