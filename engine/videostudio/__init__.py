"""videostudio — storyboard JSON to a finished video.

The package is deliberately dependency-light: Pillow draws every frame, NumPy
synthesizes the SFX bed, and an existing FFmpeg binary handles encoding, audio
mixing, and concatenation.
"""

from __future__ import annotations

__version__ = "0.1.0"

from .config import Scene, Story, StoryError, load_story  # noqa: E402

__all__ = ["__version__", "Story", "Scene", "StoryError", "load_story"]
