"""Unit tests for story loading, timing, and validation.

Run with:  PYTHONPATH=engine python -m unittest discover -s engine/tests -v
"""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from videostudio.build import validate
from videostudio.config import StoryError, beat_duration, load_story

BASE_STORY = {
    "meta": {
        "title": "Test story",
        "output": "build/out.mp4",
        "width": 1280,
        "height": 720,
        "fps": 30,
        "chapters": {"01": "Chapter one"},
    },
    "audio": {"sfx": False},
    "scenes": [
        {"id": "s00", "kind": "title", "title": "Hello", "beats": ["one two three"]},
        {"id": "s01", "kind": "chapter", "chapter": "01"},
        {"id": "s02", "kind": "bullets", "chapter": "01", "title": "Points", "items": ["a", "b"]},
        {"id": "s03", "kind": "end", "title": "Bye"},
    ],
}


def write_story(directory: Path, story: dict) -> Path:
    path = directory / "story.json"
    path.write_text(json.dumps(story, ensure_ascii=False), encoding="utf-8")
    return path


class StoryTests(unittest.TestCase):
    def test_timing_and_summary(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = write_story(Path(tmp), BASE_STORY)
            story = load_story(path)
            self.assertEqual(len(story.scenes), 4)
            self.assertEqual(story.scenes[0].beats[0]["dur"], round(beat_duration("one two three"), 3))
            self.assertGreater(story.total, 10)
            self.assertEqual(story.scenes[1].start, story.scenes[0].dur)
            summary = validate(story)
            self.assertEqual(summary["title"], "Test story")
            self.assertEqual(summary["size"], [1280, 720])
            self.assertIsInstance(summary["warnings"], list)

    def test_unknown_kind_is_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            bad = json.loads(json.dumps(BASE_STORY))
            bad["scenes"][0]["kind"] = "slideshow"
            path = write_story(Path(tmp), bad)
            with self.assertRaises(StoryError):
                load_story(path)

    def test_missing_chapter_is_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            bad = json.loads(json.dumps(BASE_STORY))
            bad["scenes"][1]["chapter"] = "09"
            path = write_story(Path(tmp), bad)
            with self.assertRaises(StoryError):
                load_story(path)

    def test_narration_object_form(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            narration = Path(tmp) / "s00.wav"
            narration.write_bytes(b"")
            data = json.loads(json.dumps(BASE_STORY))
            data["audio"]["narration"] = {"s00": {"file": "s00.wav"}}
            path = write_story(Path(tmp), data)
            story = load_story(path)
            self.assertEqual(story.audio["narration"][0]["scene"], "s00")

    def test_explicit_duration_wins(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            data = json.loads(json.dumps(BASE_STORY))
            data["scenes"][0]["dur"] = 12
            path = write_story(Path(tmp), data)
            story = load_story(path)
            self.assertEqual(story.scenes[0].dur, 12.0)

    def test_image_scene_requires_existing_file(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            data = json.loads(json.dumps(BASE_STORY))
            data["scenes"].append({"id": "s09", "kind": "image", "image": "missing.png"})
            path = write_story(Path(tmp), data)
            with self.assertRaises(StoryError):
                load_story(path)


if __name__ == "__main__":
    unittest.main()
