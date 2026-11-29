"""Font discovery and caching for the paper-style renderer.

Resolution order for each family: an explicit file in ``style.serifFile`` /
``style.sansFile``, ``VIDEO_STUDIO_FONT_DIR`` entries, the project's ``fonts/``
folder, fonts shipped inside this package, then the operating system's font
directories. Missing fonts fail early with the searched locations instead of
silently falling back to a bitmap font.
"""

from __future__ import annotations

import os
from pathlib import Path

from PIL import ImageFont

from .config import Story, StoryError

PACKAGE_FONTS = Path(__file__).resolve().parent / "fonts"

FAMILY_FALLBACKS = {
    "serif": [
        "notoserifsc",
        "sourcehanserifsc",
        "siyuansongti",
        "notoserifcjk",
        "simsun",
    ],
    "sans": [
        "notosanssc",
        "sourcehansanssc",
        "siyuanheiti",
        "notosanscjk",
        "msyh",
    ],
}

EXPLICIT_NAMES = {
    "serif": ["NotoSerifSC-VF.ttf", "NotoSerifSC-Regular.otf"],
    "sans": ["NotoSansSC-VF.ttf", "NotoSansSC-Regular.otf"],
}


def _font_dirs(story: Story) -> list[Path]:
    dirs: list[Path] = []
    env = os.environ.get("VIDEO_STUDIO_FONT_DIR", "")
    for entry in env.split(os.pathsep):
        if entry.strip():
            dirs.append(Path(entry.strip()))
    dirs.extend(
        [
            story.root / "fonts",
            story.root / "vendor" / "fonts",
            PACKAGE_FONTS,
            PACKAGE_FONTS.parents[2] / "vendor" / "fonts" if len(PACKAGE_FONTS.parents) > 2 else PACKAGE_FONTS,
        ]
    )
    windir = os.environ.get("WINDIR") or os.environ.get("SystemRoot")
    if windir:
        dirs.append(Path(windir) / "Fonts")
    home = Path.home()
    dirs.extend(
        [
            home / "AppData" / "Local" / "Microsoft" / "Windows" / "Fonts",
            home / ".local" / "share" / "fonts",
            Path("/usr/share/fonts"),
            Path("/usr/local/share/fonts"),
            Path("/System/Library/Fonts"),
        ]
    )
    seen: set[str] = set()
    unique: list[Path] = []
    for directory in dirs:
        key = str(directory).lower()
        if key not in seen and directory.is_dir():
            seen.add(key)
            unique.append(directory)
    return unique


def _match(directory: Path, family: str, kind: str) -> Path | None:
    wanted = family.replace(" ", "").replace("-", "").lower()
    files = sorted(
        (p for p in directory.iterdir() if p.suffix.lower() in {".ttf", ".otf", ".ttc"}),
        key=lambda p: p.name.lower(),
    )
    # Exact explicit names first, then name-substring, then generic fallbacks.
    for explicit in EXPLICIT_NAMES.get(kind, []):
        for path in files:
            if path.name.lower() == explicit.lower():
                return path
    for path in files:
        stem = path.stem.replace(" ", "").replace("-", "").lower()
        if wanted and wanted in stem:
            return path
    for token in FAMILY_FALLBACKS.get(kind, []):
        for path in files:
            stem = path.stem.replace(" ", "").replace("-", "").lower()
            if token in stem:
                return path
    return None


def find_font(story: Story, kind: str) -> Path:
    explicit = str(story.style.get("serifFile" if kind == "serif" else "sansFile") or "").strip()
    if explicit:
        path = story.resolve(explicit)
        if path.is_file():
            return path
        raise StoryError(f"{kind} font file not found: {path}")
    family = str(story.style.get(kind) or ("Noto Serif SC" if kind == "serif" else "Noto Sans SC"))
    searched: list[str] = []
    for directory in _font_dirs(story):
        searched.append(str(directory))
        match = _match(directory, family, kind)
        if match is not None:
            return match
    raise StoryError(
        f"cannot find a {kind} font ({family!r}). Install Noto Serif SC / Noto Sans SC, "
        "point style.serifFile / style.sansFile at a font file, or set "
        "VIDEO_STUDIO_FONT_DIR. Searched: " + ", ".join(searched)
    )


def _variation_axes(font: ImageFont.FreeTypeFont) -> list[dict[str, float]] | None:
    try:
        axes = font.get_variation_axes()
    except Exception:
        return None
    return list(axes) if axes else None


def _apply_weight(font: ImageFont.FreeTypeFont, weight: int) -> None:
    axes = _variation_axes(font)
    if not axes:
        return
    values: list[float] = []
    for axis in axes:
        name = str(axis.get("name", "")).lower()
        if "weight" in name or name == "wght":
            values.append(float(max(axis["minimum"], min(axis["maximum"], weight))))
        else:
            values.append(float(axis.get("default", axis["minimum"])))
    try:
        font.set_variation_by_axes(values)
    except Exception:
        pass


class FontBook:
    """Resolves the two families once and caches sized faces by weight."""

    def __init__(self, story: Story) -> None:
        self.paths = {"serif": find_font(story, "serif"), "sans": find_font(story, "sans")}
        self._cache: dict[tuple[str, int, int], ImageFont.FreeTypeFont] = {}

    def get(self, kind: str, weight: int, px: int) -> ImageFont.FreeTypeFont:
        key = (kind, int(weight), max(4, int(px)))
        cached = self._cache.get(key)
        if cached is not None:
            return cached
        font = ImageFont.truetype(str(self.paths[kind]), key[2])
        _apply_weight(font, key[1])
        self._cache[key] = font
        return font

    def info(self) -> dict[str, str]:
        return {kind: str(path) for kind, path in self.paths.items()}
