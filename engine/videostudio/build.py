"""High-level build orchestration and environment diagnostics."""

from __future__ import annotations

import json
import platform
import sys
import time
from pathlib import Path
from typing import Callable

from . import __version__
from .audio import build_master, fit_narration
from .config import (
    DEFAULT_AUDIO,
    DEFAULT_META,
    DEFAULT_STYLE,
    Story,
    StoryError,
    load_story,
    narration_map,
    summary,
)
from .cover import render_covers
from .finalize import finalize
from .fonts import FontBook
from .media import find_ffmpeg, find_ffprobe, probe, version
from .render import QUALITY, render_segments

Log = Callable[[str], None]


def _quiet(message: str) -> None:  # pragma: no cover - default sink
    print(message, file=sys.stderr, flush=True)


def doctor(story_path: str | None = None, log: Log = _quiet) -> dict:
    report: dict = {
        "ok": False,
        "version": __version__,
        "python": sys.version.split()[0],
        "platform": platform.platform(),
    }
    try:
        import numpy
        import PIL

        report["pillow"] = PIL.__version__
        report["numpy"] = numpy.__version__
    except Exception as exc:  # pragma: no cover - broken environment
        report["python_error"] = str(exc)

    if story_path:
        story = load_story(story_path)
    else:
        story = Story(
            path=Path.cwd() / "story.json",
            root=Path.cwd(),
            data={},
            meta=dict(DEFAULT_META),
            style=dict(DEFAULT_STYLE),
            audio=dict(DEFAULT_AUDIO),
        )
    try:
        report["fonts"] = FontBook(story).info()
    except Exception as exc:
        report["fonts_error"] = str(exc)

    try:
        ffmpeg = find_ffmpeg(story)
        report["ffmpeg"] = version(ffmpeg)
        try:
            report["ffprobe"] = str(find_ffprobe(story))
        except StoryError:
            report["ffprobe"] = ""
    except Exception as exc:
        report["ffmpeg_error"] = str(exc)

    report["ok"] = bool(report.get("fonts") and report.get("ffmpeg"))
    log(
        "doctor: "
        + ("ready" if report["ok"] else "not ready")
        + f" (python {report['python']}, pillow {report.get('pillow', '?')})"
    )
    return report


def validate(story: Story) -> dict:
    warnings: list[str] = []
    for scene in story.scenes:
        if scene.dur < 2.0:
            warnings.append(f"scene {scene.id}: only {scene.dur:.2f}s long")
        for beat in scene.beats:
            if len(beat["text"]) > 64:
                warnings.append(f"scene {scene.id}: subtitle is {len(beat['text'])} chars; split it")
        if scene.kind == "bullets" and len(scene.raw.get("items") or []) > 7:
            warnings.append(f"scene {scene.id}: {len(scene.raw.get('items'))} bullets may overflow")
    if story.total > 3600:
        warnings.append(f"total runtime {story.total / 60:.1f} min is above one hour")
    narration = narration_map(story)
    for scene in story.scenes:
        if scene.id not in narration and scene.beats:
            continue
    if story.audio.get("bgm") and not story.resolve(str(story.audio["bgm"])).is_file():
        warnings.append("bgm file is missing")
    if not story.meta.get("chapters") and any(scene.kind == "chapter" for scene in story.scenes):
        warnings.append("chapter scenes exist but meta.chapters is empty")
    payload = summary(story)
    payload["warnings"] = warnings
    return payload


def build(
    story_path: str,
    out: str | None = None,
    quality: str = "standard",
    workers: int = 0,
    only: set[str] | None = None,
    with_audio: bool = True,
    with_cover: bool = True,
    work_dir: str | None = None,
    log: Log = _quiet,
) -> dict:
    started = time.time()
    story = load_story(story_path)
    fonts = FontBook(story)
    warnings: list[str] = []
    if with_audio:
        warnings.extend(fit_narration(story))

    output = story.resolve(out) if out else story.output_path()
    work = Path(work_dir).resolve() if work_dir else output.parent / "work"
    work.mkdir(parents=True, exist_ok=True)

    log(
        f"build: {story.title}  {story.width}x{story.height}@{story.fps}  "
        f"{story.total:.2f}s  {len(story.scenes)} scenes  quality={quality}"
    )
    segments = render_segments(
        story,
        work / "segments",
        quality=quality,
        workers=workers,
        only=only,
        progress=log,
    )
    if only:
        result = {
            "partial": True,
            "segments": [str(segment.path) for segment in segments],
            "scenes": story.scenes and [segment.scene_id for segment in segments],
        }
        log("build: partial render finished (no concat, audio, or cover)")
        return result

    # Re-time the story from the frame-quantized segments before mixing audio.
    cursor = 0.0
    durations = {segment.scene_id: segment.duration for segment in segments}
    for scene in story.scenes:
        scene.start = round(cursor, 4)
        scene.dur = durations.get(scene.id, scene.dur)
        cursor += scene.dur
    actual_total = round(cursor, 4)

    audio_path = None
    if with_audio:
        audio_path, audio_notes = build_master(story, actual_total, work)
        warnings.extend(audio_notes)
        log(f"audio: {audio_notes[-1] if audio_notes else 'none'}")

    log("finalize: concatenating segments")
    video = finalize(story, segments, work, output, audio_path)

    covers = []
    if with_cover and story.meta.get("cover", True):
        covers = render_covers(story, fonts, output.parent / "covers")
        log(f"covers: {len(covers)} written to {output.parent / 'covers'}")

    elapsed = round(time.time() - started, 2)
    result = {
        "partial": False,
        "story": str(story.path),
        "video": video["path"],
        "covers": covers,
        "duration": video["duration"],
        "width": video["width"],
        "height": video["height"],
        "fps": story.fps,
        "quality": quality,
        "scenes": len(story.scenes),
        "bytes": video["size"],
        "audio": video["audio"],
        "elapsed": elapsed,
        "warnings": warnings,
        "work": str(work),
    }
    manifest = work / "build.json"
    manifest.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    result["manifest"] = str(manifest)
    log(f"done: {video['path']}  {video['duration']:.2f}s  {video['size'] / 1048576:.1f} MB  {elapsed:.1f}s")
    return result


def probe_file(path: str) -> dict:
    target = Path(path).resolve()
    if not target.is_file():
        raise StoryError(f"file not found: {target}")
    info = probe(target)
    fmt = info.get("format") or {}
    streams = []
    for stream in info.get("streams", []):
        streams.append(
            {
                "type": stream.get("codec_type"),
                "codec": stream.get("codec_name"),
                "width": stream.get("width"),
                "height": stream.get("height"),
                "fps": stream.get("r_frame_rate"),
                "bitrate": stream.get("bit_rate"),
            }
        )
    return {
        "path": str(target),
        "duration": float(fmt.get("duration", 0.0)),
        "size": int(fmt.get("size", 0) or 0),
        "bitrate": int(fmt.get("bit_rate", 0) or 0),
        "streams": streams,
    }
