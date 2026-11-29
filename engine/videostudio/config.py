"""Story loading, defaults, timing, and validation.

The story file is the only input the engine needs: a JSON document that
describes the deliverable (size, fps, palette, fonts), the audio bed, and an
ordered list of scenes. Everything path-like in the document is resolved
relative to the story file, so a project directory is portable.
"""

from __future__ import annotations

import json
import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

KINDS = {"title", "chapter", "bullets", "image", "formula", "quote", "end", "blank"}

DEFAULT_META: dict[str, Any] = {
    "width": 1920,
    "height": 1080,
    "fps": 30,
    "supersample": 2,
    "output": "build/video.mp4",
    "cover": True,
    "title": "Untitled",
    "subtitle": "",
    "kicker": "",
    "footer": "",
    "chapters": {},
}

DEFAULT_STYLE: dict[str, Any] = {
    "bg": "#16150F",
    "ink": "#F2EEE3",
    "dim": "#969084",
    "hair": "#38352C",
    "paper": "#F0EBDF",
    "paperInk": "#16150F",
    "accent": "#C8603C",
    "serif": "Noto Serif SC",
    "sans": "Noto Sans SC",
    "serifFile": "",
    "sansFile": "",
    "paperSeed": 7,
}

DEFAULT_AUDIO: dict[str, Any] = {
    "bgm": "",
    "bgmGain": 0.18,
    "fade": 2.0,
    "sfx": True,
    "narration": [],
}


class StoryError(Exception):
    """A story document that cannot be built as written."""


def _merge(base: dict[str, Any], override: dict[str, Any] | None) -> dict[str, Any]:
    out = dict(base)
    for key, value in (override or {}).items():
        if isinstance(value, dict) and isinstance(out.get(key), dict):
            out[key] = _merge(out[key], value)
        else:
            out[key] = value
    return out


def _number(value: Any, name: str, minimum: float | None = None) -> float:
    if not isinstance(value, (int, float)) or isinstance(value, bool):
        raise StoryError(f"{name} must be a number")
    if minimum is not None and value < minimum:
        raise StoryError(f"{name} must be >= {minimum}")
    return float(value)


def beat_duration(text: str) -> float:
    """Reading time for one subtitle line, in seconds."""
    return max(2.4, min(7.2, 0.55 + 0.205 * len(text)))


@dataclass
class Scene:
    raw: dict[str, Any]
    index: int
    id: str
    kind: str
    dur: float
    beats: list[dict[str, Any]]
    start: float = 0.0
    stamp: str = ""

    @property
    def title(self) -> str:
        return str(self.raw.get("title") or "")

    @property
    def chapter(self) -> str:
        return str(self.raw.get("chapter") or "")


@dataclass
class Story:
    path: Path
    root: Path
    data: dict[str, Any]
    meta: dict[str, Any]
    style: dict[str, Any]
    audio: dict[str, Any]
    scenes: list[Scene] = field(default_factory=list)

    @property
    def title(self) -> str:
        return str(self.meta.get("title") or "Untitled")

    @property
    def width(self) -> int:
        return int(self.meta["width"])

    @property
    def height(self) -> int:
        return int(self.meta["height"])

    @property
    def fps(self) -> int:
        return int(self.meta["fps"])

    @property
    def supersample(self) -> int:
        return max(1, min(3, int(self.meta.get("supersample", 2))))

    @property
    def total(self) -> float:
        if not self.scenes:
            return 0.0
        last = self.scenes[-1]
        return last.start + last.dur

    def resolve(self, value: str | os.PathLike[str]) -> Path:
        path = Path(value)
        if path.is_absolute():
            return path
        return (self.root / path).resolve()

    def chapter_name(self, key: str) -> str:
        chapters = self.meta.get("chapters") or {}
        return str(chapters.get(key, ""))

    def output_path(self) -> Path:
        return self.resolve(str(self.meta.get("output") or "build/video.mp4"))


def _normalize_beats(raw: dict[str, Any], scene_dur: float | None) -> tuple[list[dict[str, Any]], float]:
    beats_in = raw.get("beats") or []
    if not isinstance(beats_in, list):
        raise StoryError(f"scene {raw.get('id')!r}: beats must be an array")

    beats: list[dict[str, Any]] = []
    cursor = 0.0
    for i, item in enumerate(beats_in):
        if isinstance(item, str):
            item = {"text": item}
        if not isinstance(item, dict):
            raise StoryError(f"scene {raw.get('id')!r}: beat {i} must be a string or object")
        text = str(item.get("text") or "")
        if not text:
            raise StoryError(f"scene {raw.get('id')!r}: beat {i} has no text")
        style = str(item.get("style") or "norm")
        t0 = item.get("t0")
        dur = item.get("dur")
        if t0 is not None:
            t0 = _number(t0, f"scene {raw.get('id')!r} beat {i} t0", 0)
        else:
            t0 = cursor
        if dur is not None:
            dur = _number(dur, f"scene {raw.get('id')!r} beat {i} dur", 0.2)
        else:
            dur = beat_duration(text)
        beats.append({"text": text, "style": style, "t0": round(t0, 3), "dur": round(dur, 3)})
        cursor = max(cursor, t0 + dur + 0.15)

    computed = cursor + (0.45 if beats else 0.0)
    if scene_dur is None:
        scene_dur = computed if beats else 3.0
    if beats and scene_dur < beats[-1]["t0"] + beats[-1]["dur"]:
        scene_dur = beats[-1]["t0"] + beats[-1]["dur"] + 0.3
    return beats, max(1.0, float(scene_dur))


def scenario_stamp(index: int, total: int) -> str:
    return f"{index + 1:02d} / {total:02d}"


def load_story(path: str | os.PathLike[str]) -> Story:
    story_path = Path(path).resolve()
    if not story_path.is_file():
        raise StoryError(f"story file not found: {story_path}")
    try:
        data = json.loads(story_path.read_text(encoding="utf-8-sig"))
    except json.JSONDecodeError as exc:
        raise StoryError(f"invalid JSON in {story_path.name}: {exc}") from exc
    if not isinstance(data, dict):
        raise StoryError("story root must be a JSON object")

    meta = _merge(DEFAULT_META, data.get("meta"))
    style = _merge(DEFAULT_STYLE, data.get("style"))
    audio = _merge(DEFAULT_AUDIO, data.get("audio"))
    if isinstance(audio.get("narration"), dict):
        audio["narration"] = [
            dict(value, scene=key) for key, value in audio["narration"].items()
        ]
    if not isinstance(audio.get("narration"), list):
        raise StoryError("audio.narration must be an array")

    width = int(_number(meta["width"], "meta.width", 320))
    height = int(_number(meta["height"], "meta.height", 240))
    if width % 2 or height % 2:
        raise StoryError("meta.width and meta.height must be even")
    fps = int(_number(meta["fps"], "meta.fps", 1))
    if fps > 120:
        raise StoryError("meta.fps must be <= 120")

    scenes_in = data.get("scenes")
    if not isinstance(scenes_in, list) or not scenes_in:
        raise StoryError("story needs a non-empty scenes array")

    story = Story(
        path=story_path,
        root=story_path.parent,
        data=data,
        meta=meta,
        style=style,
        audio=audio,
    )

    scenes: list[Scene] = []
    cursor = 0.0
    seen: set[str] = set()
    for index, raw in enumerate(scenes_in):
        if not isinstance(raw, dict):
            raise StoryError(f"scene {index} must be an object")
        kind = str(raw.get("kind") or "").strip()
        if kind not in KINDS:
            raise StoryError(f"scene {index}: unknown kind {kind!r}; expected one of {sorted(KINDS)}")
        scene_id = str(raw.get("id") or f"s{index:02d}")
        if scene_id in seen:
            raise StoryError(f"duplicate scene id {scene_id!r}")
        seen.add(scene_id)
        explicit = raw.get("dur")
        if explicit is not None:
            explicit = _number(explicit, f"scene {scene_id} dur", 1.0)
        beats, dur = _normalize_beats(raw, explicit)
        scene = Scene(
            raw=raw,
            index=index,
            id=scene_id,
            kind=kind,
            dur=dur,
            beats=beats,
            start=cursor,
            stamp=scenario_stamp(index, len(scenes_in)),
        )
        scenes.append(scene)
        cursor += dur

    story.scenes = scenes
    _validate(story)
    return story


def _validate(story: Story) -> None:
    for scene in story.scenes:
        raw = scene.raw
        if scene.kind in {"image"}:
            image = raw.get("image")
            if not image:
                raise StoryError(f"scene {scene.id}: image scene needs an image path")
            if not story.resolve(str(image)).is_file():
                raise StoryError(f"scene {scene.id}: image not found: {story.resolve(str(image))}")
        if scene.kind == "chapter" and raw.get("chapter"):
            if story.chapter_name(str(raw["chapter"])) == "":
                raise StoryError(
                    f"scene {scene.id}: chapter {raw['chapter']!r} is not in meta.chapters"
                )
        if scene.kind == "bullets":
            items = raw.get("items")
            if not isinstance(items, list) or not items:
                raise StoryError(f"scene {scene.id}: bullets scene needs a non-empty items array")

    bgm = str(story.audio.get("bgm") or "")
    if bgm and not story.resolve(bgm).is_file():
        raise StoryError(f"audio.bgm not found: {story.resolve(bgm)}")
    for entry in story.audio.get("narration") or []:
        if isinstance(entry, str):
            continue
        if not isinstance(entry, dict):
            raise StoryError("audio.narration entries must be strings or objects")
        target = entry.get("file")
        if not target:
            raise StoryError("audio.narration entry has no file")
        if not story.resolve(str(target)).is_file():
            raise StoryError(f"audio.narration file not found: {story.resolve(str(target))}")


def narration_map(story: Story) -> dict[str, Path]:
    """Scene id -> narration file, accepting both string and object entries."""
    mapping: dict[str, Path] = {}
    entries = story.audio.get("narration") or []
    if isinstance(entries, dict):
        entries = [dict(value, scene=key) for key, value in entries.items()]
    fallback: list[Path] = []
    for entry in entries:
        if isinstance(entry, str):
            fallback.append(story.resolve(entry))
            continue
        scene = str(entry.get("scene") or "")
        path = story.resolve(str(entry["file"]))
        if scene:
            mapping[scene] = path
        else:
            fallback.append(path)
    if fallback:
        for scene, path in zip(story.scenes, fallback):
            mapping.setdefault(scene.id, path)
    return mapping


def summary(story: Story) -> dict[str, Any]:
    return {
        "story": str(story.path),
        "title": story.title,
        "size": [story.width, story.height],
        "fps": story.fps,
        "supersample": story.supersample,
        "duration": round(story.total, 3),
        "scenes": [
            {
                "id": scene.id,
                "kind": scene.kind,
                "start": round(scene.start, 3),
                "dur": round(scene.dur, 3),
                "beats": len(scene.beats),
            }
            for scene in story.scenes
        ],
        "audio": {
            "bgm": bool(story.audio.get("bgm")),
            "narration": len(narration_map(story)),
            "sfx": bool(story.audio.get("sfx")),
        },
    }
