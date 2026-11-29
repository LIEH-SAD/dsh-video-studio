"""Deterministic paper texture.

The visual identity of the studio is a dark, slightly fibrous paper rather than
flat vector fills. The texture is generated once per story from a fixed seed so
every frame and every cover share the exact same surface.
"""

from __future__ import annotations

import random

import numpy as np
from PIL import Image, ImageColor, ImageDraw, ImageFilter

from .config import Story


def _smooth_noise(rng: np.random.Generator, size: tuple[int, int], cells: int, scale: float) -> np.ndarray:
    width, height = size
    small = rng.random((max(2, cells), max(2, cells))).astype(np.float32)
    field = Image.fromarray((small * 255).astype(np.uint8), mode="L").resize(
        (width, height), Image.BICUBIC
    )
    return (np.asarray(field, dtype=np.float32) / 255.0 - 0.5) * scale


_PAPER_CACHE: dict[tuple[int, int, int], Image.Image] = {}


def make_paper(size: tuple[int, int], story: Story) -> Image.Image:
    """Render the paper surface at the given pixel size (cached per process)."""
    seed = int(story.style.get("paperSeed", 7))
    key = (size[0], size[1], seed)
    cached = _PAPER_CACHE.get(key)
    if cached is not None:
        return cached
    paper = _render_paper(size, story, seed)
    if len(_PAPER_CACHE) >= 3:
        _PAPER_CACHE.clear()
    _PAPER_CACHE[key] = paper
    return paper


def _render_paper(size: tuple[int, int], story: Story, seed: int) -> Image.Image:
    width, height = size
    rng = np.random.default_rng(int(story.style.get("paperSeed", 7)))
    base = np.array(ImageColor.getrgb(str(story.style["bg"])), dtype=np.float32)

    grain = rng.normal(0.0, 2.0, (height, width)).astype(np.float32)
    blotch = _smooth_noise(rng, (width, height), 48, 7.0)
    field = base[None, None, :] + grain[:, :, None] + blotch[:, :, None]

    nx = (np.arange(width, dtype=np.float32) / max(width - 1, 1)) * 2.0 - 1.0
    ny = (np.arange(height, dtype=np.float32) / max(height - 1, 1)) * 2.0 - 1.0
    vignette = np.clip((ny[:, None] ** 2 + nx[None, :] ** 2) * 0.5, 0.0, 1.0)
    field *= (1.0 - vignette * 0.10)[:, :, None]

    paper = Image.fromarray(np.clip(field, 0, 255).astype(np.uint8), mode="RGB")

    # Fibres: short, low-contrast strokes that read as paper at 100% zoom.
    draw = ImageDraw.Draw(paper, "RGBA")
    local = random.Random(int(story.style.get("paperSeed", 7)) + 11)
    ink = ImageColor.getrgb(str(story.style["ink"]))
    fibre_count = max(120, int(width * height / 42000))
    for _ in range(fibre_count):
        x = local.uniform(0, width)
        y = local.uniform(0, height)
        length = local.uniform(4, 26) * max(1.0, width / 1920)
        angle = local.uniform(-0.12, 0.12) + (3.14159 if local.random() < 0.5 else 0.0)
        x2 = x + length * np.cos(angle)
        y2 = y + length * np.sin(angle)
        alpha = local.randint(4, 11)
        draw.line((x, y, x2, y2), fill=(*ink, alpha), width=1)

    # A whisper of blur keeps the grain from flickering under H.264.
    paper = paper.filter(ImageFilter.GaussianBlur(0.35))
    return paper
