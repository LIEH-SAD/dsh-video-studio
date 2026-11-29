# Changelog

All notable changes to this project are documented here. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and the project
adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [0.1.0] - 2026-11-29

### Added

- `videostudio` Python engine: storyboard JSON loader with timing inference,
  paper-texture renderer, seven scene kinds, rich-text subscripts/superscripts,
  camera push-in, typed beats, and multi-process segment rendering.
- Audio pipeline: BGM loop with fades, per-scene narration alignment with
  automatic scene extension, synthesized paper/whoosh SFX, limiter, and muxing.
- Cover art at 16:9, 4:3, and 9:16 with kicker, brush underline, and metadata line.
- DSH Host plugin with five tools: `video_studio_doctor`,
  `video_studio_validate`, `video_studio_still`, `video_studio_build`,
  `video_studio_status` (background builds).
- CLI: `doctor`, `validate`, `build`, `render`, `still`, `cover`, `probe`.
- Example storyboard and asset generator under `engine/examples/demo`.
- Release scripts: `scripts/fetch-deps.ps1` (FFmpeg + Noto fonts) and
  `scripts/package-release.ps1` (source and full archives with SHA256).
- GitHub Actions release workflow for `v*` tags.
- GPL-3.0 license, third-party notices, and OFL text for bundled fonts.
