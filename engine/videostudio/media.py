"""FFmpeg/ffprobe discovery, probing, and process helpers."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
from pathlib import Path
from typing import Any

from .config import Story, StoryError

PACKAGE_DIR = Path(__file__).resolve().parent
VENDOR_DIR = PACKAGE_DIR.parents[1] / "vendor"

EXE = ".exe" if os.name == "nt" else ""


def _candidates(name: str, story: Story | None) -> list[Path]:
    env_key = "VIDEO_STUDIO_FFMPEG" if name == "ffmpeg" else "VIDEO_STUDIO_FFPROBE"
    paths: list[Path] = []
    explicit = os.environ.get(env_key, "").strip()
    if explicit:
        paths.append(Path(explicit))
    if story is not None:
        paths.append(story.root / "vendor" / "ffmpeg" / "bin" / f"{name}{EXE}")
        paths.append(story.root / "ffmpeg" / "bin" / f"{name}{EXE}")
    paths.append(VENDOR_DIR / "ffmpeg" / "bin" / f"{name}{EXE}")
    found = shutil.which(name)
    if found:
        paths.append(Path(found))
    return paths


def find_tool(name: str, story: Story | None = None) -> Path:
    for path in _candidates(name, story):
        if path.is_file():
            return path
    raise StoryError(
        f"{name} not found. Install FFmpeg, set VIDEO_STUDIO_FFMPEG / VIDEO_STUDIO_FFPROBE, "
        "or place the binaries in <project>/vendor/ffmpeg/bin/."
    )


def find_ffmpeg(story: Story | None = None) -> Path:
    return find_tool("ffmpeg", story)


def find_ffprobe(story: Story | None = None) -> Path:
    return find_tool("ffprobe", story)


def version(ffmpeg: Path) -> dict[str, Any]:
    completed = subprocess.run(
        [str(ffmpeg), "-hide_banner", "-version"],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    lines = (completed.stdout or completed.stderr).splitlines()
    header = lines[0] if lines else ""
    configuration = ""
    for line in lines:
        if line.startswith("configuration:"):
            configuration = line
            break
    gpl = "--enable-gpl" in configuration
    return {
        "path": str(ffmpeg),
        "header": header,
        "gpl": gpl,
        "license": "GPLv3" if gpl else "LGPLv2.1+",
    }


def probe(path: Path, ffprobe: Path | None = None) -> dict[str, Any]:
    exe = ffprobe or find_ffprobe()
    completed = subprocess.run(
        [
            str(exe),
            "-v",
            "error",
            "-print_format",
            "json",
            "-show_format",
            "-show_streams",
            str(path),
        ],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    if completed.returncode != 0:
        raise StoryError(f"ffprobe failed for {path}: {completed.stderr.strip()}")
    return json.loads(completed.stdout or "{}")


def duration(path: Path, ffprobe: Path | None = None) -> float:
    info = probe(path, ffprobe)
    raw = (info.get("format") or {}).get("duration")
    try:
        return float(raw)
    except (TypeError, ValueError):
        return 0.0


def run(cmd: list[str], log_path: Path | None = None) -> subprocess.CompletedProcess[str]:
    completed = subprocess.run(
        cmd,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    if log_path is not None:
        log_path.parent.mkdir(parents=True, exist_ok=True)
        log_path.write_text(
            " ".join(cmd) + "\n\n" + (completed.stdout or "") + "\n" + (completed.stderr or ""),
            encoding="utf-8",
        )
    if completed.returncode != 0:
        tail = (completed.stderr or "").strip().splitlines()[-12:]
        raise StoryError("command failed: " + " ".join(cmd) + "\n" + "\n".join(tail))
    return completed
