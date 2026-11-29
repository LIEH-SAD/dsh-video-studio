"""Cover art: the same paper and type system at three aspect ratios."""

from __future__ import annotations

from pathlib import Path

from PIL import Image

from .config import Story
from .draw import Canvas, wrap_text
from .fonts import FontBook
from .paper import make_paper

RATIOS: list[tuple[str, int, int]] = [
    ("16x9", 1920, 1080),
    ("4x3", 1440, 1080),
    ("9x16", 1080, 1920),
]

PALETTE_KEYS = ("bg", "ink", "dim", "hair", "paper", "paperInk", "accent")


def _render_one(story: Story, fonts: FontBook, width: int, height: int) -> Image.Image:
    palette = {key: str(story.style[key]) for key in PALETTE_KEYS}
    paper = make_paper((width, height), story).convert("RGBA")
    canvas = Canvas(paper, palette, fonts, 1.0)
    margin = int(min(width, height) * 0.085)

    canvas.draw.rectangle(
        [margin * 0.5, margin * 0.5, width - margin * 0.5, height - margin * 0.5],
        outline=canvas.color("hair", 150),
        width=1,
    )

    kicker = str(story.meta.get("kicker") or "视频讲解")
    title = str(story.meta.get("title") or story.title)
    subtitle = str(story.meta.get("subtitle") or "")

    title_size = int(min(width, height) * (0.088 if width >= height else 0.072))
    title_lines = wrap_text(canvas, title, "serif", 600, title_size, width - 2 * margin, 3)
    sub_size = int(min(width, height) * 0.026)
    sub_lines = wrap_text(canvas, subtitle, "sans", 400, sub_size, width - 2 * margin, 2) if subtitle else []

    title_line_height = int(title_size * 1.24)
    title_block = len(title_lines) * title_line_height
    sub_block = len(sub_lines) * int(sub_size * 1.6)
    total = 60 + title_block + 34 + sub_block + 26
    top = int(height * 0.46 - total / 2)
    if height > width:
        top = int(height * 0.40 - total / 2)

    canvas.hline(margin, margin + min(180, width * 0.16), top + 10, "accent", 2.4, 220)
    canvas.text(margin, top + 42, kicker, "sans", 500, int(sub_size * 0.8), "dim", "ls")

    y = top + 60 + title_size
    widest = 0.0
    for line in title_lines:
        canvas.text(margin, y, line, "serif", 600, title_size, "ink", "ls")
        widest = max(widest, canvas.text_width(line, "serif", 600, title_size))
        y += title_line_height

    brush_width = min(widest, width - 2 * margin) * 0.62
    canvas.brush(margin, margin + max(160.0, brush_width), y - title_line_height * 0.28, "accent", 77, 1.0)

    y += int(sub_size * 0.9)
    for line in sub_lines:
        canvas.text(margin, y, line, "sans", 400, sub_size, "dim", "ls")
        y += int(sub_size * 1.6)

    footer = str(story.meta.get("footer") or title)
    stats_y = height - margin * 1.9
    canvas.hline(margin, width - margin, stats_y, "hair", 1.2, 170)
    minutes, seconds = divmod(int(round(story.total)), 60)
    meta_line = f"{story.width}×{story.height}  ·  {story.fps} fps  ·  {minutes:02d}:{seconds:02d}"
    canvas.text(margin, stats_y + 34, meta_line, "sans", 400, int(sub_size * 0.68), "dim", "ls")
    canvas.text(margin, height - margin, footer, "sans", 400, int(sub_size * 0.68), "hair", "ls")
    badge = "4K" if story.height >= 2000 else f"{story.height}P"
    canvas.text(width - margin, height - margin, badge, "sans", 500, int(sub_size * 0.68), "hair", "rs")
    return paper.convert("RGB")


def render_covers(story: Story, fonts: FontBook, out_dir: Path) -> list[dict]:
    requested = story.meta.get("cover")
    if requested is False:
        return []
    out_dir.mkdir(parents=True, exist_ok=True)
    covers: list[dict] = []
    for label, width, height in RATIOS:
        image = _render_one(story, fonts, width, height)
        path = out_dir / f"cover_{label}.png"
        image.save(path, optimize=True)
        covers.append({"ratio": label, "path": str(path), "width": width, "height": height})
    return covers
