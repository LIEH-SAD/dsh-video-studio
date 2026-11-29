"""Audio: narration fitting, synthesized SFX, and the mastered WAV bed."""

from __future__ import annotations

import math
import wave
from pathlib import Path

import numpy as np

from .config import Story, StoryError, narration_map
from .media import duration, find_ffmpeg, find_ffprobe, run

SAMPLE_RATE = 48000


def fit_narration(story: Story, ffprobe: Path | None = None) -> list[str]:
    """Extend scenes so each narration clip finishes before the scene cuts."""
    notes: list[str] = []
    mapping = narration_map(story)
    if not mapping:
        return notes
    exe = ffprobe or find_ffprobe(story)
    changed = False
    for scene in story.scenes:
        path = mapping.get(scene.id)
        if path is None:
            continue
        length = duration(path, exe)
        if length <= 0:
            notes.append(f"scene {scene.id}: cannot read narration duration for {path.name}")
            continue
        needed = length + 0.55
        if needed > scene.dur + 0.01:
            notes.append(f"scene {scene.id}: extended {scene.dur:.2f}s -> {needed:.2f}s for narration")
            scene.dur = round(needed, 3)
            changed = True
    if changed:
        cursor = 0.0
        for scene in story.scenes:
            scene.start = round(cursor, 3)
            cursor += scene.dur
    return notes


def _write_wav(path: Path, samples: np.ndarray) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    pcm = (np.clip(samples, -1.0, 1.0) * 32767.0).astype("<i2")
    with wave.open(str(path), "wb") as handle:
        handle.setnchannels(2)
        handle.setsampwidth(2)
        handle.setframerate(SAMPLE_RATE)
        handle.writeframes(pcm.tobytes())


def synth_sfx(story: Story, total: float, path: Path, seed: int = 5) -> Path:
    """A quiet paper/whoosh bed aligned to every scene boundary."""
    count = max(1, int(math.ceil(total * SAMPLE_RATE)))
    track = np.zeros((count, 2), dtype=np.float32)
    rng = np.random.default_rng(seed)

    def add_whoosh(start: float, gain: float = 0.075) -> None:
        length = int(0.55 * SAMPLE_RATE)
        begin = int(start * SAMPLE_RATE)
        if begin >= count:
            return
        length = min(length, count - begin)
        t = np.arange(length, dtype=np.float32) / SAMPLE_RATE
        envelope = (1.0 - np.exp(-t / 0.012)) * np.exp(-t / 0.22)
        for channel in range(2):
            noise = rng.standard_normal(length).astype(np.float32)
            kernel = np.ones(12, dtype=np.float32) / 12.0
            noise = np.convolve(noise, kernel, mode="same")
            track[begin : begin + length, channel] += noise * envelope * gain * (0.9 if channel else 1.0)

    def add_thump(start: float, gain: float = 0.09) -> None:
        length = int(0.7 * SAMPLE_RATE)
        begin = int(start * SAMPLE_RATE)
        if begin >= count:
            return
        length = min(length, count - begin)
        t = np.arange(length, dtype=np.float32) / SAMPLE_RATE
        tone = np.sin(2 * math.pi * 62.0 * t) * np.exp(-t / 0.18)
        track[begin : begin + length, 0] += tone * gain
        track[begin : begin + length, 1] += tone * gain

    if story.audio.get("sfx", True):
        for scene in story.scenes:
            if scene.start <= 0.01:
                continue
            add_whoosh(scene.start)
        if story.scenes:
            add_thump(min(0.35, story.scenes[0].dur * 0.1))

    _write_wav(path, track)
    return path


def silence(path: Path, total: float) -> Path:
    _write_wav(path, np.zeros((max(1, int(total * SAMPLE_RATE)), 2), dtype=np.float32))
    return path


def build_master(story: Story, total: float, work: Path) -> tuple[Path | None, list[str]]:
    """Mix BGM, narration, and SFX into one WAV; returns (path, notes)."""
    ffmpeg = find_ffmpeg(story)
    notes: list[str] = []
    mapping = narration_map(story)
    bgm = story.audio.get("bgm")
    bgm_path = story.resolve(str(bgm)) if bgm else None
    use_sfx = bool(story.audio.get("sfx", True))
    if not bgm_path and not mapping and not use_sfx:
        return None, ["no audio sources; writing a silent video"]

    sfx_path = synth_sfx(story, total, work / "sfx.wav") if use_sfx else None

    inputs: list[str] = []
    filters: list[str] = []
    labels: list[str] = []
    source_index = 0

    if bgm_path is not None:
        inputs.extend(["-stream_loop", "-1", "-i", str(bgm_path)])
        gain = float(story.audio.get("bgmGain", 0.18))
        fade = min(float(story.audio.get("fade", 2.0)), max(0.1, total / 3))
        filters.append(
            f"[0:a]atrim=0:{total:.3f},asetpts=PTS-STARTPTS,volume={gain:.3f},"
            f"afade=t=in:st=0:d={fade:.3f},afade=t=out:st={max(0.0, total - fade):.3f}:d={fade:.3f}[bgm]"
        )
        labels.append("[bgm]")
        source_index = 1

    narration_count = 0
    for scene in story.scenes:
        path = mapping.get(scene.id)
        if path is None:
            continue
        inputs.extend(["-i", str(path)])
        delay = int(round(scene.start * 1000))
        filters.append(f"[{source_index}:a]adelay={delay}|{delay},volume=1.0[n{narration_count}]")
        labels.append(f"[n{narration_count}]")
        source_index += 1
        narration_count += 1

    if sfx_path is not None:
        inputs.extend(["-i", str(sfx_path)])
        filters.append(f"[{source_index}:a]volume=0.9[sfx]")
        labels.append("[sfx]")

    if len(labels) > 1:
        filters.append(
            "".join(labels)
            + f"amix=inputs={len(labels)}:duration=longest:normalize=0,alimiter=limit=0.97,"
            + f"atrim=0:{total:.3f}[mix]"
        )
    else:
        filters.append(labels[0] + f"alimiter=limit=0.97,atrim=0:{total:.3f}[mix]")
    out = work / "master.wav"
    cmd = [
        str(ffmpeg),
        "-y",
        "-hide_banner",
        "-loglevel",
        "error",
        *inputs,
        "-filter_complex",
        ";".join(filters),
        "-map",
        "[mix]",
        "-t",
        f"{total:.3f}",
        "-ar",
        str(SAMPLE_RATE),
        "-ac",
        "2",
        "-c:a",
        "pcm_s16le",
        str(out),
    ]
    run(cmd, work / "audio.log")
    notes.append(f"audio bed: {total:.2f}s ({len(labels)} sources)")
    return out, notes


def concat_narration_preview(entries: list[Path], out: Path) -> Path:
    """Utility used by tests: concatenate narration clips into one file."""
    if not entries:
        raise StoryError("no narration entries")
    ffmpeg = find_ffmpeg()
    listing = out.with_suffix(".txt")
    listing.write_text(
        "\n".join(f"file '{path.as_posix()}'" for path in entries), encoding="utf-8"
    )
    run([str(ffmpeg), "-y", "-hide_banner", "-loglevel", "error", "-f", "concat", "-safe", "0", "-i", str(listing), "-c", "copy", str(out)])
    return out
