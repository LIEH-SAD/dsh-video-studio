"""Drawing primitives: logical-unit canvas, rich text, and hand-drawn strokes.

Coordinates are expressed in a 1920x1080 design space and multiplied by the
canvas unit, so a story renders identically at 720p, 1080p, or 4K.
"""

from __future__ import annotations

import math
import re
from dataclasses import dataclass

from PIL import Image, ImageColor, ImageDraw, ImageFont

from .fonts import FontBook

RICH_TOKEN = re.compile(r"([~^])(.+?)\1")


def parse_color(value: str, alpha: int = 255) -> tuple[int, int, int, int]:
    rgb = ImageColor.getrgb(str(value))
    return (rgb[0], rgb[1], rgb[2], alpha)


def parse_rich(text: str) -> list[tuple[str, str]]:
    """Split ``~sub~`` / ``^sup^`` markup into (kind, text) items."""
    items: list[tuple[str, str]] = []
    cursor = 0
    for match in RICH_TOKEN.finditer(text):
        if match.start() > cursor:
            items.append(("n", text[cursor : match.start()].replace("\\~", "~").replace("\\^", "^")))
        kind = "sub" if match.group(1) == "~" else "sup"
        items.append((kind, match.group(2)))
        cursor = match.end()
    if cursor < len(text):
        items.append(("n", text[cursor:].replace("\\~", "~").replace("\\^", "^")))
    return items or [("n", text)]


def rich_plain(text: str) -> str:
    return "".join(chunk for _, chunk in parse_rich(text))


@dataclass
class Layer:
    """A pre-rendered RGBA patch placed at a logical position."""

    image: Image.Image
    x: float
    y: float
    width: float
    height: float
    cw: list[float] | None = None


class Canvas:
    def __init__(self, image: Image.Image, palette: dict[str, str], fonts: FontBook, unit: float) -> None:
        self.image = image
        self.draw = ImageDraw.Draw(image)
        self.palette = palette
        self.fonts = fonts
        self.unit = unit

    # -- basics ---------------------------------------------------------
    def color(self, name: str, alpha: int = 255) -> tuple[int, int, int, int]:
        return parse_color(self.palette[name], alpha)

    def font(self, kind: str, weight: int, size: float) -> ImageFont.FreeTypeFont:
        return self.fonts.get(kind, weight, max(4, int(round(size * self.unit))))

    def text(
        self,
        x: float,
        y: float,
        text: str,
        kind: str = "sans",
        weight: int = 400,
        size: float = 24,
        color: str = "ink",
        anchor: str = "la",
        alpha: int = 255,
    ) -> None:
        self.draw.text(
            (x * self.unit, y * self.unit),
            text,
            font=self.font(kind, weight, size),
            fill=self.color(color, alpha),
            anchor=anchor,
        )

    def text_width(self, text: str, kind: str = "sans", weight: int = 400, size: float = 24) -> float:
        return self.font(kind, weight, size).getlength(text) / self.unit

    def rich_width(self, text: str, kind: str = "sans", weight: int = 400, size: float = 24) -> float:
        return rich_width(self.draw, parse_rich(text), kind, weight, size, self.fonts, self.unit)

    def rich(
        self,
        x: float,
        y: float,
        text: str,
        kind: str = "serif",
        weight: int = 400,
        size: float = 38,
        color: str = "ink",
        alpha: int = 255,
    ) -> float:
        """Draw rich text on a baseline; returns the advance width."""
        fill = self.color(color, alpha)
        cx = x
        for item_kind, chunk in parse_rich(text):
            if item_kind == "n":
                face = self.font(kind, weight, size)
                self.draw.text(
                    (cx * self.unit, y * self.unit), chunk, font=face, fill=fill, anchor="ls"
                )
            else:
                sub = self.font(kind, weight, max(6.0, size * 0.62))
                dy = size * (0.18 if item_kind == "sub" else -0.40)
                self.draw.text(
                    (cx * self.unit, (y + dy) * self.unit), chunk, font=sub, fill=fill, anchor="ls"
                )
            cx += self.text_width(chunk, kind, weight, size if item_kind == "n" else size * 0.62)
        return cx - x

    # -- strokes --------------------------------------------------------
    def hline(
        self,
        x0: float,
        x1: float,
        y: float,
        color: str = "hair",
        width: float = 1.4,
        alpha: int = 255,
        progress: float = 1.0,
    ) -> None:
        if progress <= 0:
            return
        x1 = x0 + (x1 - x0) * min(1.0, progress)
        self.draw.line(
            [(x0 * self.unit, y * self.unit), (x1 * self.unit, y * self.unit)],
            fill=self.color(color, alpha),
            width=max(1, int(width * self.unit)),
        )

    def hand_line(
        self,
        x0: float,
        y0: float,
        x1: float,
        y1: float,
        color: str = "hair",
        width: float = 1.5,
        seed: int = 1,
        alpha: int = 255,
        progress: float = 1.0,
        wobble: float = 0.9,
    ) -> None:
        if progress <= 0:
            return
        length = math.hypot(x1 - x0, y1 - y0)
        steps = max(2, int(length / 7))
        nx, ny = -(y1 - y0) / (length or 1), (x1 - x0) / (length or 1)
        points: list[tuple[float, float]] = []
        for i in range(steps + 1):
            u = i / steps
            offset = math.sin((seed % 17) + u * 9.3) * wobble + math.sin(u * 23.7 + seed) * wobble * 0.35
            points.append(
                (
                    (x0 + (x1 - x0) * u + nx * offset) * self.unit,
                    (y0 + (y1 - y0) * u + ny * offset) * self.unit,
                )
            )
        keep = max(2, int(len(points) * min(1.0, progress)))
        self.draw.line(
            points[:keep], fill=self.color(color, alpha), width=max(1, int(width * self.unit)), joint="curve"
        )

    def brush(self, x0: float, x1: float, y: float, color: str = "accent", seed: int = 4, progress: float = 1.0) -> None:
        """Two slightly offset strokes that read as an inked underline."""
        self.hand_line(x0, y, x1, y + 1.6, color=color, width=3.2, seed=seed, progress=progress, alpha=235)
        self.hand_line(x0 + 3, y + 2.2, x1 - 5, y + 3.0, color=color, width=1.2, seed=seed + 3, progress=progress, alpha=150)

    # -- shapes ---------------------------------------------------------
    def rect(self, box: tuple[float, float, float, float], color: str, alpha: int = 255) -> None:
        self.draw.rectangle(
            [box[0] * self.unit, box[1] * self.unit, box[2] * self.unit, box[3] * self.unit],
            fill=self.color(color, alpha),
        )

    def panel(self, box: tuple[float, float, float, float], radius: float = 10, color: str = "paper", alpha: int = 255) -> None:
        self.draw.rounded_rectangle(
            [box[0] * self.unit, box[1] * self.unit, box[2] * self.unit, box[3] * self.unit],
            radius=radius * self.unit,
            fill=self.color(color, alpha),
        )

    # -- composition ----------------------------------------------------
    def composite(self, layer: Image.Image, x: float, y: float) -> None:
        self.image.alpha_composite(layer, (int(round(x * self.unit)), int(round(y * self.unit))))


def rich_width(draw: ImageDraw.ImageDraw, items: list[tuple[str, str]], kind: str, weight: int, size: float, fonts: FontBook, unit: float) -> float:
    total = 0.0
    for item_kind, chunk in items:
        face = fonts.get(kind, weight, int(round((size if item_kind == "n" else size * 0.62) * unit)))
        total += draw.textlength(chunk, font=face) / unit
    return total


def wrap_text(
    canvas: Canvas,
    text: str,
    kind: str,
    weight: int,
    size: float,
    max_width: float,
    max_lines: int | None = None,
) -> list[str]:
    """Greedy character wrap that treats CJK and spaces alike."""
    face = canvas.font(kind, weight, size)
    measure = lambda s: face.getlength(s) / canvas.unit  # noqa: E731
    lines: list[str] = []
    current = ""
    for char in text:
        candidate = current + char
        if current and measure(candidate) > max_width:
            lines.append(current.rstrip())
            current = char.lstrip() if char == " " else char
        else:
            current = candidate
    if current:
        lines.append(current.rstrip())
    if max_lines is not None and len(lines) > max_lines:
        lines = lines[:max_lines]
        last = lines[-1]
        while last and measure(last + "…") > max_width:
            last = last[:-1]
        lines[-1] = last + "…"
    return lines or [""]


def build_text_layer(
    text: str,
    kind: str,
    weight: int,
    size: float,
    color: tuple[int, int, int, int],
    fonts: FontBook,
    unit: float,
    pad: tuple[float, float] = (12.0, 6.0),
) -> Layer:
    """Pre-render rich text to an RGBA patch plus per-character advances."""
    probe = ImageDraw.Draw(Image.new("RGBA", (8, 8), (0, 0, 0, 0)))
    items = parse_rich(text)
    face = fonts.get(kind, weight, int(round(size * unit)))
    widths = []
    for item_kind, chunk in items:
        sub = fonts.get(kind, weight, int(round((size if item_kind == "n" else size * 0.62) * unit)))
        widths.append(probe.textlength(chunk, font=sub))
    advance = sum(widths)
    ascent, descent = face.getmetrics()
    padx, pady = pad[0] * unit, pad[1] * unit
    layer = Image.new("RGBA", (int(advance + padx * 2 + 4), int(ascent + descent + pady * 2)), (0, 0, 0, 0))
    draw = ImageDraw.Draw(layer)
    cx = padx
    baseline = pady + ascent
    for (item_kind, chunk), width in zip(items, widths):
        if item_kind == "n":
            sub = fonts.get(kind, weight, int(round(size * unit)))
            draw.text((cx, baseline), chunk, font=sub, fill=color, anchor="ls")
        else:
            sub = fonts.get(kind, weight, int(round(max(6.0, size * 0.62) * unit)))
            dy = (size * (0.18 if item_kind == "sub" else -0.40)) * unit
            draw.text((cx, baseline + dy), chunk, font=sub, fill=color, anchor="ls")
        cx += width
    cw: list[float] = []
    total = 0.0
    for width in widths:
        total += width / unit
        cw.append(total + 2.0)
    return Layer(
        image=layer,
        x=0.0,
        y=0.0,
        width=layer.size[0] / unit,
        height=layer.size[1] / unit,
        cw=cw,
    )


def zoom(image: Image.Image, factor: float, center: tuple[float, float] | None = None) -> Image.Image:
    if factor <= 1.0005:
        return image
    width, height = image.size
    z = min(factor, 1.6)
    box_w, box_h = width / z, height / z
    cx, cy = center or (width / 2, height / 2)
    x0 = min(max(cx - box_w / 2, 0), width - box_w)
    y0 = min(max(cy - box_h / 2, 0), height - box_h)
    return image.crop((int(x0), int(y0), int(x0 + box_w), int(y0 + box_h))).resize(
        (width, height), Image.LANCZOS
    )
