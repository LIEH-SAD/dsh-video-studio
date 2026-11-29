"""Command line interface for the video studio engine."""

from __future__ import annotations

import argparse
import json
import multiprocessing
import sys
import traceback
from pathlib import Path

from . import __version__
from .build import build, doctor, validate
from .config import StoryError, load_story
from .cover import render_covers
from .fonts import FontBook
from .render import QUALITY, render_segments, render_still

RESULT_PREFIX = "RESULT_JSON:"


def _log(message: str) -> None:
    print(message, file=sys.stderr, flush=True)


def _emit(payload: dict) -> None:
    print(RESULT_PREFIX + json.dumps(payload, ensure_ascii=False, separators=(",", ":")), flush=True)


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="videostudio",
        description="Storyboard JSON to a finished 4K video, audio bed, and covers.",
    )
    parser.add_argument("--version", action="version", version=f"videostudio {__version__}")
    parser.add_argument("--debug", action="store_true", help="print tracebacks on failure")
    sub = parser.add_subparsers(dest="command", required=True)

    doctor_cmd = sub.add_parser("doctor", help="check Python packages, fonts, and FFmpeg")
    doctor_cmd.add_argument("--story", help="also resolve fonts for this story")

    validate_cmd = sub.add_parser("validate", help="validate a story and print its timing")
    validate_cmd.add_argument("story")

    build_cmd = sub.add_parser("build", help="render, mix audio, concatenate, and draw covers")
    build_cmd.add_argument("story")
    build_cmd.add_argument("--out", help="output MP4 path (default: meta.output)")
    build_cmd.add_argument("--quality", choices=sorted(QUALITY), default="standard")
    build_cmd.add_argument("--workers", type=int, default=0, help="parallel scene processes")
    build_cmd.add_argument("--scenes", help="comma separated scene ids for a partial render")
    build_cmd.add_argument("--work", help="intermediate directory")
    build_cmd.add_argument("--no-audio", action="store_true")
    build_cmd.add_argument("--no-cover", action="store_true")

    render_cmd = sub.add_parser("render", help="render scene segments only")
    render_cmd.add_argument("story")
    render_cmd.add_argument("--out-dir", help="segment directory (default: build/segments)")
    render_cmd.add_argument("--quality", choices=sorted(QUALITY), default="standard")
    render_cmd.add_argument("--workers", type=int, default=0)
    render_cmd.add_argument("--scenes", help="comma separated scene ids")

    still_cmd = sub.add_parser("still", help="render one frame as PNG for review")
    still_cmd.add_argument("story")
    still_cmd.add_argument("--scene", required=True)
    still_cmd.add_argument("--time", type=float, default=1.0)
    still_cmd.add_argument("--out", help="PNG path")

    cover_cmd = sub.add_parser("cover", help="draw 16:9, 4:3, and 9:16 covers")
    cover_cmd.add_argument("story")
    cover_cmd.add_argument("--out-dir")

    probe_cmd = sub.add_parser("probe", help="inspect a media file with ffprobe")
    probe_cmd.add_argument("path")

    return parser


def _scene_filter(value: str | None) -> set[str] | None:
    if not value:
        return None
    ids = {part.strip() for part in value.split(",") if part.strip()}
    return ids or None


def main(argv: list[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    try:
        if args.command == "doctor":
            _emit(doctor(args.story, _log))
            return 0
        if args.command == "validate":
            _emit(validate(load_story(args.story)))
            return 0
        if args.command == "build":
            result = build(
                args.story,
                out=args.out,
                quality=args.quality,
                workers=args.workers,
                only=_scene_filter(args.scenes),
                with_audio=not args.no_audio,
                with_cover=not args.no_cover,
                work_dir=args.work,
                log=_log,
            )
            _emit(result)
            return 0
        if args.command == "render":
            story = load_story(args.story)
            out_dir = Path(args.out_dir).resolve() if args.out_dir else story.output_path().parent / "segments"
            segments = render_segments(
                story,
                out_dir,
                quality=args.quality,
                workers=args.workers,
                only=_scene_filter(args.scenes),
                progress=_log,
            )
            _emit(
                {
                    "segments": [str(segment.path) for segment in segments],
                    "duration": round(sum(segment.duration for segment in segments), 3),
                }
            )
            return 0
        if args.command == "still":
            story = load_story(args.story)
            out = Path(args.out).resolve() if args.out else story.root / "preview" / f"{args.scene}_{args.time:.1f}s.png"
            path = render_still(story, args.scene, args.time, out)
            _emit({"still": str(path), "scene": args.scene, "time": args.time})
            return 0
        if args.command == "cover":
            story = load_story(args.story)
            fonts = FontBook(story)
            out_dir = Path(args.out_dir).resolve() if args.out_dir else story.root / "covers"
            _emit({"covers": render_covers(story, fonts, out_dir)})
            return 0
        if args.command == "probe":
            from .build import probe_file

            _emit(probe_file(args.path))
            return 0
    except StoryError as exc:
        _log(f"error: {exc}")
        if args.debug:
            traceback.print_exc()
        _emit({"error": str(exc), "kind": "StoryError"})
        return 1
    except Exception as exc:  # pragma: no cover - unexpected failure
        _log(f"error: {exc}")
        if args.debug:
            traceback.print_exc()
        _emit({"error": str(exc), "kind": type(exc).__name__})
        return 1
    return 2


if __name__ == "__main__":  # pragma: no cover
    multiprocessing.freeze_support()
    raise SystemExit(main())
