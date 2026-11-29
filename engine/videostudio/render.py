"""Segment rendering: Pillow frames piped into libx264.

Each scene becomes one MP4 segment. Segments are rendered in parallel
processes, then concatenated without re-encoding by :mod:`videostudio.finalize`.
"""

from __future__ import annotations

import subprocess
import time
from concurrent.futures import ProcessPoolExecutor, as_completed
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

from PIL import Image

from .config import Story, StoryError, load_story
from .draw import parse_color
from .fonts import FontBook
from .media import find_ffmpeg
from .scenes import SceneRenderer, renderer_for

QUALITY: dict[str, tuple[str, int]] = {
    "draft": ("veryfast", 23),
    "standard": ("faster", 19),
    "high": ("slow", 16),
}

Print = Callable[[str], None]


@dataclass
class Segment:
    index: int
    scene_id: str
    path: Path
    duration: float
    frames: int


def _render_job(job: dict) -> dict:
    story = load_story(job["story"])
    scene = story.scenes[job["index"]]
    # The caller may have extended the scene for narration after loading.
    scene.dur = float(job["dur"])
    fonts = FontBook(story)
    renderer: SceneRenderer = renderer_for(story, scene, fonts)
    ffmpeg = job["ffmpeg"]
    width, height = story.width, story.height
    fps = story.fps
    preset, crf = QUALITY.get(job["quality"], QUALITY["standard"])
    frames = max(1, int(round(scene.dur * fps)))
    out = Path(job["out"])
    out.parent.mkdir(parents=True, exist_ok=True)
    background = parse_color(str(story.style["bg"]))[:3]

    cmd = [
        ffmpeg,
        "-y",
        "-hide_banner",
        "-loglevel",
        "error",
        "-f",
        "rawvideo",
        "-pix_fmt",
        "rgb24",
        "-s",
        f"{width}x{height}",
        "-r",
        str(fps),
        "-i",
        "-",
        "-an",
        "-c:v",
        "libx264",
        "-preset",
        preset,
        "-crf",
        str(crf),
        "-tune",
        "stillimage",
        "-pix_fmt",
        "yuv420p",
        "-g",
        "60",
        "-keyint_min",
        "60",
        "-sc_threshold",
        "0",
        "-movflags",
        "+faststart",
        str(out),
    ]
    process = subprocess.Popen(cmd, stdin=subprocess.PIPE)
    started = time.time()
    background_image = Image.new("RGB", (width, height), background)
    supersample = story.supersample
    try:
        assert process.stdin is not None
        for frame_index in range(frames):
            t = frame_index / fps
            image = renderer.frame(t)
            if image.size != (width, height):
                if supersample > 1 and image.size == (width * supersample, height * supersample):
                    image = image.reduce(supersample)
                else:
                    image = image.resize((width, height), Image.LANCZOS)
            image = image.convert("RGB")
            fade_in = min(1.0, t / 0.28)
            fade_out = min(1.0, (scene.dur - t) / 0.24)
            fade = fade_in * fade_out
            if fade < 1.0:
                image = Image.blend(background_image, image, max(0.0, fade))
            process.stdin.write(image.tobytes())
    finally:
        if process.stdin is not None:
            process.stdin.close()
        code = process.wait()
    if code != 0:
        raise StoryError(f"ffmpeg failed for scene {scene.id} (exit {code})")
    elapsed = time.time() - started
    return {
        "index": job["index"],
        "scene": scene.id,
        "path": str(out),
        "duration": frames / fps,
        "frames": frames,
        "seconds": round(elapsed, 2),
    }


def render_segments(
    story: Story,
    out_dir: Path,
    quality: str = "standard",
    workers: int = 0,
    only: set[str] | None = None,
    progress: Print = print,
) -> list[Segment]:
    ffmpeg = find_ffmpeg(story)
    out_dir.mkdir(parents=True, exist_ok=True)
    scenes = [(i, scene) for i, scene in enumerate(story.scenes) if not only or scene.id in only]
    if not scenes:
        raise StoryError("no scenes selected")

    jobs = [
        {
            "story": str(story.path),
            "index": index,
            "dur": scene.dur,
            "out": str(out_dir / f"seg_{index:02d}.mp4"),
            "ffmpeg": str(ffmpeg),
            "quality": quality,
        }
        for index, scene in scenes
    ]
    workers = workers or min(4, len(jobs))
    workers = max(1, min(workers, len(jobs)))
    if quality not in QUALITY:
        raise StoryError(f"unknown quality {quality!r}; expected {sorted(QUALITY)}")

    if len(jobs) == 1 or workers == 1:
        results = []
        for job in jobs:
            result = _render_job(job)
            progress(
                f"  scene {result['scene']:<10} {result['frames']:4d}f  {result['duration']:6.2f}s  "
                f"{result['seconds']:6.1f}s"
            )
            results.append(result)
    else:
        results = []
        with ProcessPoolExecutor(max_workers=workers) as pool:
            futures = {pool.submit(_render_job, job): job for job in jobs}
            for future in as_completed(futures):
                result = future.result()
                progress(
                    f"  scene {result['scene']:<10} {result['frames']:4d}f  {result['duration']:6.2f}s  "
                    f"{result['seconds']:6.1f}s"
                )
                results.append(result)

    results.sort(key=lambda item: item["index"])
    return [
        Segment(
            index=item["index"],
            scene_id=item["scene"],
            path=Path(item["path"]),
            duration=item["duration"],
            frames=item["frames"],
        )
        for item in results
    ]


def render_still(story: Story, scene_id: str, timestamp: float, out: Path) -> Path:
    scene = next((item for item in story.scenes if item.id == scene_id), None)
    if scene is None:
        raise StoryError(f"unknown scene id {scene_id!r}")
    fonts = FontBook(story)
    renderer = renderer_for(story, scene, fonts)
    image = renderer.frame(max(0.0, min(scene.dur - 1e-3, timestamp)))
    if image.size != (story.width, story.height):
        if story.supersample > 1 and image.size == (
            story.width * story.supersample,
            story.height * story.supersample,
        ):
            image = image.reduce(story.supersample)
        else:
            image = image.resize((story.width, story.height), Image.LANCZOS)
    out.parent.mkdir(parents=True, exist_ok=True)
    image.convert("RGB").save(out)
    return out
