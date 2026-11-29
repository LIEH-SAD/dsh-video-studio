# Video studio

把一段分镜 JSON 渲染成成片：纸面风格画面、逐字字幕、背景音乐/旁白/音效混音、三种比例封面。所有渲染都在本机完成，不依赖云端服务。

## 提供的工具

| 工具 | 用途 |
| --- | --- |
| `video_studio_doctor` | 检查 Python、Pillow、NumPy、FFmpeg 与字体，构建失败时先跑它 |
| `video_studio_validate` | 只校验分镜，输出每场时间轴与警告，不渲染 |
| `video_studio_still` | 渲染单场单帧 PNG，用来看排版 |
| `video_studio_build` | 渲染分段 → 混音 → 拼接 → 封面；长片可 `wait: false` 后台跑 |
| `video_studio_status` | 用 `video_studio_build` 返回的 pid 与日志查看后台进度 |

## 分镜格式

```json
{
  "meta": { "title": "标题", "output": "build/video.mp4", "width": 1920, "height": 1080, "fps": 30 },
  "audio": { "bgm": "assets/bgm.mp3", "sfx": true },
  "scenes": [
    { "id": "s00", "kind": "title", "title": "标题", "subtitle": "副标题", "beats": ["一句字幕"] },
    { "id": "s01", "kind": "chapter", "chapter": "01" },
    { "id": "s02", "kind": "bullets", "chapter": "01", "title": "要点", "items": ["第一条", "第二条"] }
  ]
}
```

场景类型：`title`、`chapter`、`bullets`、`image`、`formula`、`quote`、`end`、`blank`。
字幕的 `beats` 会自动排时间；写了 `dur` 时以 `dur` 为准。`chapter` 需要在 `meta.chapters` 里登记名称。

完整的字段说明与示例见仓库的 `README.md` 和 `engine/examples/demo/story.json`。

## 依赖与许可

- 本插件与引擎代码：**GPL-3.0-or-later**（见 `LICENSE`）。
- FFmpeg：独立可执行文件，按 **GPLv3** 分发（essentials 构建含 libx264）。从 Release 的 `-full` 包安装时已附带 `FFmpeg-LICENSE.txt`；源码获取方式见 `THIRD-PARTY-NOTICES.md`。
- 字体：Noto Serif SC / Noto Sans SC，**SIL OFL 1.1**。也可改用本机已安装字体，或在 `style.serifFile` / `style.sansFile` 指定字体文件。

## 已知限制

- 只支持本机运行；需要 Python 3.10+（Pillow、NumPy）与 FFmpeg。DSH 内置 Python 已带 Pillow 和 NumPy，插件会自动使用。
- 渲染速度约为成片时长的 1–2 倍（1080p、4 进程）；4K 更慢，建议先用 `still` 检查再整片渲染。
- 画面风格固定在纸面/衬线体体系内，不提供任意 CSS/HTML 布局。
- 不支持转场特效、关键帧动画编辑器或时间轴 GUI；动画只有逐字字幕、线条延伸、元素淡入和缓慢推近。
