"""Scene composition: paper surface, typography, layout, and reveal animation.

Each scene is prepared once into a static frame plus a short list of animated
overlays. Per-frame work is therefore a copy plus a few composites, which keeps
4K rendering affordable.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

from PIL import Image, ImageDraw, ImageFilter

from .config import Scene, Story
from .draw import Canvas, Layer, build_text_layer, parse_color, parse_rich, wrap_text, zoom
from .fonts import FontBook
from .paper import make_paper

DESIGN_W = 1920.0
DESIGN_H = 1080.0
MARGIN_L = 140.0
MARGIN_R = 1782.0
HEAD_Y = 196.0
FOOT_Y = 1026.0
BEAT_Y = 966.0

PALETTE_KEYS = ("bg", "ink", "dim", "hair", "paper", "paperInk", "accent")


def _smoothstep(value: float) -> float:
    value = max(0.0, min(1.0, value))
    return value * value * (3.0 - 2.0 * value)


@dataclass
class Anim:
    t0: float
    dur: float
    draw: Callable[[Canvas, float], None]
    fade_out: float = 0.0


@dataclass
class SceneRenderer:
    story: Story
    scene: Scene
    fonts: FontBook
    unit: float = field(init=False)
    palette: dict[str, str] = field(init=False)
    canvas: Canvas = field(init=False)
    anims: list[Anim] = field(default_factory=list)
    beats: list[dict] = field(default_factory=list)

    def __post_init__(self) -> None:
        self.unit = self.story.width / DESIGN_W * self.story.supersample
        self.palette = {key: str(self.story.style[key]) for key in PALETTE_KEYS}
        size = (int(self.story.width * self.story.supersample), int(self.story.height * self.story.supersample))
        paper = make_paper(size, self.story).convert("RGBA")
        self.canvas = Canvas(paper, self.palette, self.fonts, self.unit)
        self._build()

    # -- public ---------------------------------------------------------
    @property
    def static(self) -> Image.Image:
        return self.canvas.image

    def frame(self, t: float) -> Image.Image:
        image = self.static.copy()
        canvas = Canvas(image, self.palette, self.fonts, self.unit)
        for anim in self.anims:
            if t < anim.t0:
                continue
            progress = min(1.0, (t - anim.t0) / max(anim.dur, 1e-4))
            alpha = 1.0
            if anim.fade_out and t > self.scene.dur - anim.fade_out:
                alpha = max(0.0, (self.scene.dur - t) / anim.fade_out)
            if alpha <= 0:
                continue
            anim.draw(canvas, progress)
        self._draw_beats(canvas, t)
        return self._camera(image, t)

    # -- layout ---------------------------------------------------------
    def _build(self) -> None:
        kind = self.scene.kind
        if kind not in {"title", "chapter", "end"}:
            self._header()
        if kind not in {"title", "end"}:
            self._footer()
        getattr(self, f"_body_{kind}")()
        self._prepare_beats()

    def _header(self) -> None:
        scene = self.scene
        if scene.chapter:
            self.canvas.text(MARGIN_L, 92, scene.chapter, "serif", 600, 22, "ink", "lm")
            self.canvas.text(MARGIN_L + 56, 92, self.story.chapter_name(scene.chapter), "sans", 400, 22, "dim", "lm")
        if scene.title:
            self.canvas.text(MARGIN_L, 148, scene.title, "serif", 600, 40, "ink", "lm")
        self.canvas.hline(MARGIN_L, MARGIN_R, HEAD_Y, "hair", 1.4, 255, 1.0)

    def _footer(self) -> None:
        footer = str(self.story.meta.get("footer") or self.story.title)
        self.canvas.hline(MARGIN_L, MARGIN_R, FOOT_Y, "hair", 1.4, 255, 1.0)
        self.canvas.text(MARGIN_L, FOOT_Y + 20, footer, "sans", 400, 15, "hair", "lm")
        self.canvas.text(MARGIN_R, FOOT_Y + 20, self.scene.stamp, "sans", 400, 15, "hair", "rm")

    # -- scenes ---------------------------------------------------------
    def _body_title(self) -> None:
        raw = self.scene.raw
        kicker = str(raw.get("kicker") or self.story.meta.get("kicker") or "")
        title = str(raw.get("title") or self.story.title)
        subtitle = str(raw.get("subtitle") or self.story.meta.get("subtitle") or "")
        if kicker:
            self.canvas.text(960, 400, kicker, "sans", 400, 26, "dim", "mm")
        lines = wrap_text(self.canvas, title, "serif", 600, 96, 1400, 2)
        y = 470 if len(lines) > 1 else 505
        for line in lines:
            self.canvas.text(960, y, line, "serif", 600, 96, "ink", "mm")
            y += 116
        width = min(760.0, max(self.canvas.text_width(line, "serif", 600, 96) for line in lines))
        y = 470 + len(lines) * 58 + 56
        self.anims.append(
            Anim(0.45, 0.9, lambda c, p, w=width, yy=y: c.brush(960 - w / 2, 960 + w / 2, yy, "accent", 21, p))
        )
        if subtitle:
            self.canvas.text(960, y + 92, subtitle, "sans", 400, 30, "dim", "mm")

    def _body_chapter(self) -> None:
        raw = self.scene.raw
        number = str(raw.get("chapter") or "")
        name = self.story.chapter_name(number) if number else str(raw.get("title") or "")
        big_number = number
        self.canvas.text(MARGIN_L, 430, big_number, "serif", 700, 150, "ink", "ls")
        self.canvas.text(MARGIN_L, 560, name, "serif", 600, 64, "ink", "ls")
        self.anims.append(
            Anim(0.25, 0.7, lambda c, p: c.hand_line(MARGIN_L, 616, MARGIN_L + 420, 616, "accent", 2.4, 31, 235, p))
        )

    def _body_bullets(self) -> None:
        raw = self.scene.raw
        items = raw.get("items") or []
        width = 1440.0
        size, note_size = 40.0, 25.0
        prepared: list[dict] = []
        for i, item in enumerate(items):
            if isinstance(item, str):
                item = {"text": item}
            text = str(item.get("text") or "")
            note = str(item.get("note") or "")
            lines = wrap_text(self.canvas, text, "serif", 500, size, width, 3)
            note_lines = wrap_text(self.canvas, note, "sans", 400, note_size, width, 2) if note else []
            height = len(lines) * size * 1.42 + (len(note_lines) * note_size * 1.55 + 8 if note_lines else 0) + 34
            prepared.append({"lines": lines, "note_lines": note_lines, "height": height})

        total = sum(item["height"] for item in prepared)
        available = FOOT_Y - 250 - 70
        if total > available:
            factor = max(0.68, available / total)
            size *= factor
            note_size *= factor
            for item in prepared:
                item["lines"] = wrap_text(self.canvas, "".join(item["lines"]), "serif", 500, size, width, 4)
                item["note_lines"] = wrap_text(self.canvas, "".join(item["note_lines"]), "sans", 400, note_size, width, 2) if item["note_lines"] else []
                item["height"] = len(item["lines"]) * size * 1.42 + (len(item["note_lines"]) * note_size * 1.55 + 8 if item["note_lines"] else 0) + 30

        total = sum(item["height"] for item in prepared)
        y = max(250.0, 250.0 + (available - total) * 0.18)
        stagger = bool(raw.get("stagger", True))
        for i, (item, prep) in enumerate(zip(items, prepared)):
            item_y = y
            number = f"{i + 1:02d}"
            self.canvas.text(MARGIN_L, item_y + size * 0.9, number, "sans", 400, 19, "dim", "ls")
            text_x = MARGIN_L + 62
            text_kind = "serif"
            weight = 500
            # Static full block when stagger is off; animated otherwise.
            if stagger:
                start = 0.35 + i * 0.5
                for li, line in enumerate(prep["lines"]):
                    layer = build_text_layer(line, text_kind, weight, size, parse_color(self.palette["ink"]), self.fonts, self.unit)
                    self.anims.append(
                        Anim(
                            start + li * 0.08,
                            0.35,
                            lambda c, p, lay=layer, x=text_x, yy=item_y + size * 1.02 + li * size * 1.42: c.composite(
                                _alpha(lay.image, p), x, yy - lay.height + 6
                            ),
                        )
                    )
                if prep["note_lines"]:
                    note_layer = build_text_layer(
                        prep["note_lines"][0], "sans", 400, note_size, parse_color(self.palette["dim"]), self.fonts, self.unit
                    )
                    ny = item_y + size * 1.02 + len(prep["lines"]) * size * 1.42 + 4
                    self.anims.append(
                        Anim(
                            start + 0.18,
                            0.4,
                            lambda c, p, lay=note_layer, yy=ny: c.composite(_alpha(lay.image, p), text_x, yy - lay.height + 8),
                        )
                    )
            else:
                for li, line in enumerate(prep["lines"]):
                    self.canvas.rich(text_x, item_y + size * 1.02 + li * size * 1.42, line, text_kind, weight, size, "ink")
                for li, line in enumerate(prep["note_lines"]):
                    self.canvas.text(
                        text_x,
                        item_y + size * 1.02 + len(prep["lines"]) * size * 1.42 + note_size * 1.2 + li * note_size * 1.55,
                        line,
                        "sans",
                        400,
                        note_size,
                        "dim",
                        "ls",
                    )
            y += prep["height"]

    def _body_image(self) -> None:
        raw = self.scene.raw
        path = self.story.resolve(str(raw.get("image")))
        try:
            source = Image.open(path).convert("RGB")
        except Exception as exc:  # pragma: no cover - surfaced as a build failure
            raise RuntimeError(f"cannot open image {path}: {exc}") from exc
        box = (MARGIN_L, 236.0, MARGIN_R, 878.0)
        max_w, max_h = box[2] - box[0], box[3] - box[1]
        fit = str(raw.get("fit") or "contain").lower()
        scale = min(max_w / source.width, max_h / source.height) if fit != "cover" else max(max_w / source.width, max_h / source.height)
        draw_w = int(source.width * scale)
        draw_h = int(source.height * scale)
        if fit == "cover":
            left = (source.width - int(max_w / scale)) // 2
            top = (source.height - int(max_h / scale)) // 2
            source = source.crop((left, top, left + int(max_w / scale), top + int(max_h / scale)))
            draw_w, draw_h = int(max_w), int(max_h)
        art = source.resize((draw_w, draw_h), Image.LANCZOS)
        x = int((DESIGN_W - art.width / self.unit) / 2)
        y = int(236 + (max_h - art.height / self.unit) / 2)

        # Soft shadow, then the screenshot itself.
        shadow = Image.new("RGBA", (art.width + 40, art.height + 40), (0, 0, 0, 0))
        ImageDraw.Draw(shadow).rounded_rectangle(
            [20, 20, shadow.width - 1, shadow.height - 1], radius=8, fill=(0, 0, 0, 110)
        )
        shadow = shadow.filter(ImageFilter.GaussianBlur(14))
        self.canvas.image.alpha_composite(shadow, (int(x * self.unit) - 14, int(y * self.unit) - 10))
        self.canvas.image.paste(art, (int(x * self.unit), int(y * self.unit)))

        caption = str(raw.get("caption") or "")
        if caption:
            self.canvas.text(960, 900, caption, "sans", 400, 22, "dim", "mm")

        for note in raw.get("annotations") or []:
            if not isinstance(note, dict):
                continue
            nx = float(note.get("x", 0)) * art.width
            ny = float(note.get("y", 0)) * art.height
            nw = float(note.get("w", 0.1)) * art.width
            nh = float(note.get("h", 0.1)) * art.height
            pad = 6 * self.unit
            self.canvas.draw.rectangle(
                [x * self.unit + nx - pad, y * self.unit + ny - pad, x * self.unit + nx + nw + pad, y * self.unit + ny + nh + pad],
                outline=self.canvas.color("accent", 235),
                width=max(2, int(2.2 * self.unit)),
            )
            label = str(note.get("label") or "")
            if label:
                self.canvas.text(
                    (x + nx / self.unit) / 1.0,
                    (y * self.unit + ny - 10 * self.unit) / self.unit,
                    label,
                    "sans",
                    500,
                    20,
                    "accent",
                    "ls",
                )

    def _body_formula(self) -> None:
        raw = self.scene.raw
        formula = str(raw.get("formula") or raw.get("text") or "")
        note = str(raw.get("note") or "")
        size = float(raw.get("size") or 54)
        width = self.canvas.rich_width(formula, "serif", 500, size)
        if width > 1500:
            size *= 1500 / width
            width = 1500
        x = (DESIGN_W - width) / 2
        self.canvas.rich(x, 470, formula, "serif", 500, size, "ink")
        self.anims.append(
            Anim(0.4, 0.8, lambda c, p, x0=x, w=width: c.brush(x0, x0 + w, 516, "accent", 41, p))
        )
        if note:
            self.canvas.text(960, 570, note, "sans", 400, 26, "dim", "mm")

    def _body_quote(self) -> None:
        raw = self.scene.raw
        text = str(raw.get("text") or "")
        attribution = str(raw.get("attribution") or "")
        self.canvas.text(960, 300, "“", "serif", 700, 150, "accent", "mm")
        lines = wrap_text(self.canvas, text, "serif", 500, 44, 1280, 6)
        y = 430
        for line in lines:
            self.canvas.text(960, y, line, "serif", 500, 44, "ink", "mm")
            y += 68
        if attribution:
            self.canvas.text(960, y + 18, attribution, "sans", 400, 24, "dim", "mm")

    def _body_end(self) -> None:
        raw = self.scene.raw
        title = str(raw.get("title") or "完")
        subtitle = str(raw.get("subtitle") or "")
        self.canvas.text(960, 470, title, "serif", 600, 76, "ink", "mm")
        width = min(520.0, self.canvas.text_width(title, "serif", 600, 76) + 120)
        self.anims.append(
            Anim(0.3, 0.7, lambda c, p, w=width: c.brush(960 - w / 2, 960 + w / 2, 540, "accent", 51, p))
        )
        if subtitle:
            self.canvas.text(960, 590, subtitle, "sans", 400, 26, "dim", "mm")

    def _body_blank(self) -> None:
        return

    # -- subtitles ------------------------------------------------------
    def _prepare_beats(self) -> None:
        for beat in self.scene.beats:
            style = beat["style"]
            if "none" in style:
                continue
            color = self.palette["paperInk"] if "block" in style else self.palette["ink"]
            layer = build_text_layer(beat["text"], "serif", 400, 38, parse_color(color), self.fonts, self.unit)
            if "block" in style:
                layer = _in_block(layer, self.palette["paper"], self.unit)
            self.beats.append(
                {
                    "t0": beat["t0"],
                    "dur": beat["dur"],
                    "layer": layer,
                    "chars": sum(len(chunk) for _, chunk in parse_rich(beat["text"])),
                }
            )

    def _draw_beats(self, canvas: Canvas, t: float) -> None:
        for beat in self.beats:
            t0, dur = beat["t0"], beat["dur"]
            if t < t0:
                continue
            end = t0 + dur + 0.25
            if t > end:
                continue
            layer: Layer = beat["layer"]
            alpha_in = min(1.0, (t - t0) / 0.14)
            alpha_out = min(1.0, (end - t) / 0.22)
            alpha = alpha_in * alpha_out
            if alpha <= 0:
                continue
            reveal = min(1.4, 0.5 + 0.045 * beat["chars"], dur * 0.7)
            progress = min(1.0, (t - t0) / reveal)
            count = max(1, int(progress * len(layer.cw)))
            crop_x = layer.cw[count - 1] + 8
            image = layer.image.crop((0, 0, min(layer.image.width, int(crop_x * self.unit)), layer.image.height))
            image = _alpha(image, alpha)
            x = (DESIGN_W - layer.width) / 2
            y = BEAT_Y - layer.height / 2
            canvas.composite(image, x, y)

    # -- camera ---------------------------------------------------------
    def _camera(self, image: Image.Image, t: float) -> Image.Image:
        cam = self.scene.raw.get("camera")
        if not cam:
            return image
        if isinstance(cam, dict):
            z0 = float(cam.get("from", 1.0))
            z1 = float(cam.get("to", 1.0))
            progress = _smoothstep(t / max(self.scene.dur, 1e-6))
            factor = z0 + (z1 - z0) * progress
            center = (float(cam.get("cx", DESIGN_W / 2)), float(cam.get("cy", DESIGN_H / 2)))
        elif isinstance(cam, list) and cam:
            keyframes = sorted((float(k[0]), float(k[1]), float(k[2]), float(k[3])) for k in cam)
            if t <= keyframes[0][0]:
                _, cx, cy, factor = keyframes[0]
            elif t >= keyframes[-1][0]:
                _, cx, cy, factor = keyframes[-1]
            else:
                factor = keyframes[-1][3]
                cx, cy = keyframes[-1][1], keyframes[-1][2]
                for (t0, x0, y0, z0), (t1, x1, y1, z1) in zip(keyframes, keyframes[1:]):
                    if t0 <= t <= t1:
                        u = _smoothstep((t - t0) / max(t1 - t0, 1e-6))
                        cx, cy = x0 + (x1 - x0) * u, y0 + (y1 - y0) * u
                        factor = z0 + (z1 - z0) * u
                        break
            center = (cx, cy)
        else:
            return image
        return zoom(image, factor, (center[0] * self.unit, center[1] * self.unit))


def _alpha(image: Image.Image, factor: float) -> Image.Image:
    if factor >= 0.999:
        return image
    out = image.copy()
    out.putalpha(out.split()[3].point(lambda value: int(value * factor)))
    return out


def _in_block(layer: Layer, paper: str, unit: float) -> Layer:
    pad_x, pad_y = 22 * unit, 12 * unit
    block = Image.new(
        "RGBA",
        (int(layer.image.width + pad_x * 2), int(layer.image.height + pad_y * 2)),
        (0, 0, 0, 0),
    )
    draw = ImageDraw.Draw(block)
    draw.rounded_rectangle(
        [0, 0, block.width - 1, block.height - 1],
        radius=6 * unit,
        fill=parse_color(paper),
    )
    block.alpha_composite(layer.image, (int(pad_x), int(pad_y)))
    return Layer(image=block, x=0, y=0, width=block.width / unit, height=block.height / unit, cw=layer.cw)


def renderer_for(story: Story, scene: Scene, fonts: FontBook) -> SceneRenderer:
    return SceneRenderer(story=story, scene=scene, fonts=fonts)
