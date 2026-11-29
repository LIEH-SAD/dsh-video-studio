"""Generate the demo diagram used by the example story.

Run from the demo folder:  python make_assets.py
"""

from __future__ import annotations

from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

HERE = Path(__file__).resolve().parent
OUT = HERE / "assets" / "diagram.png"

PAPER = (240, 235, 223)
INK = (22, 21, 15)
DIM = (120, 114, 102)
ACCENT = (200, 96, 60)


def main() -> None:
    width, height = 1280, 640
    image = Image.new("RGB", (width, height), PAPER)
    draw = ImageDraw.Draw(image)

    for y in range(0, height, 4):
        draw.line((0, y, width, y), fill=(236, 231, 219), width=1)

    font_path = Path("C:/Windows/Fonts/NotoSerifSC-VF.ttf")
    if not font_path.is_file():
        font_path = Path("C:/Windows/Fonts/msyh.ttc")
    title = ImageFont.truetype(str(font_path), 46)
    body = ImageFont.truetype(str(font_path), 30)
    small = ImageFont.truetype(str(font_path), 24)

    draw.text((80, 70), "从分镜到成片", font=title, fill=INK)
    draw.line((80, 140, 300, 142), fill=ACCENT, width=4)

    boxes = [
        ("01", "写分镜", "story.json"),
        ("02", "画帧", "Pillow"),
        ("03", "编码", "ffmpeg"),
    ]
    top = 260
    box_w, box_h, gap = 300, 190, 80
    for index, (number, label, tool) in enumerate(boxes):
        x = 80 + index * (box_w + gap)
        draw.rounded_rectangle((x, top, x + box_w, top + box_h), radius=12, outline=INK, width=3)
        draw.text((x + 28, top + 24), number, font=small, fill=ACCENT)
        draw.text((x + 28, top + 64), label, font=body, fill=INK)
        draw.text((x + 28, top + 126), tool, font=small, fill=DIM)
        if index < len(boxes) - 1:
            ax = x + box_w + 16
            ay = top + box_h // 2
            draw.line((ax, ay, ax + gap - 32, ay), fill=INK, width=3)
            draw.polygon(
                [(ax + gap - 32, ay), (ax + gap - 46, ay - 9), (ax + gap - 46, ay + 9)], fill=INK
            )

    draw.text((80, 520), "本地渲染 · 无云端依赖 · 可逐段重渲", font=small, fill=DIM)
    OUT.parent.mkdir(parents=True, exist_ok=True)
    image.save(OUT)
    print(OUT)


if __name__ == "__main__":
    main()
