# dsh-video-studio

把分镜 JSON 渲染成一支完整的视频：纸面风格画面、逐字字幕、背景音乐 / 旁白 / 音效混音，外加 16:9、4:3、9:16 三张封面。渲染全程在本机完成，不调用任何云端服务。

它有两种用法：

- **DeepSeek Harness 插件**：在对话里用 `video_studio_build` 等工具直接出片；
- **独立 Python 引擎**：`python -m videostudio build story.json`，任何环境都能用。

> 项目代码以 **GPL-3.0-or-later** 开源。FFmpeg 作为独立可执行文件随 Release 的 `-full` 包分发，按 GPLv3 授权；第三方组件的许可见 [THIRD-PARTY-NOTICES.md](THIRD-PARTY-NOTICES.md)。

## 特性

- **一个 JSON 说清一支片**：场景、文案、字幕时间轴、配色、字体、音频都在同一个文件里。
- **七种场景**：`title`、`chapter`、`bullets`、`image`、`formula`、`quote`、`end`（外加 `blank`）。
- **4K 就绪**：按 1920×1080 设计坐标排版，2× 超采样绘制后降采样输出，边缘干净；改 `meta.width/height` 即可输出 4K。
- **字幕自动排时**：按字数推算每句停留时长，支持逐字浮现。
- **声音一条链路**：BGM 循环 + 淡入淡出、逐场旁白按时间轴对齐、合成音效、统一限幅。
- **分段并行渲染**：每场独立渲染、独立重渲，改一句文案不用整片重来。
- **三张封面**：和正片同一套纸面与字体系统。

## 安装

### 作为 DSH 插件

从 [Releases](https://github.com/LIEH-SAD/dsh-video-studio/releases) 下载：

- `dsh-video-studio-<版本>.zip`：源码包，需要自备 FFmpeg 与中文字体；
- `dsh-video-studio-<版本>-full-win64.zip`：**推荐**，内置 FFmpeg 9.0（GPLv3）与 Noto Serif/Sans SC 字体，解压即用（约 100 MB）。

解压后在 DSH 的 **Plugins → Add plugin** 选择解压目录，或：

```powershell
dsh plugin add "C:\path\to\dsh-video-studio"
```

要求：Python 3.10+，且已安装 Pillow 与 NumPy。DSH 自带运行时已包含两者，插件会自动使用。

### 作为独立引擎

```powershell
cd engine
pip install -e .          # 或 pip install -r requirements.txt
python -m videostudio doctor
```

引擎需要系统里有 `ffmpeg` / `ffprobe`，或用环境变量 `VIDEO_STUDIO_FFMPEG` / `VIDEO_STUDIO_FFPROBE` 指定，或放到 `<项目>/vendor/ffmpeg/bin/`。

## 快速开始

仓库自带一个 35 秒的示例分镜：

```powershell
cd engine
python -m videostudio doctor --story examples/demo/story.json
python -m videostudio validate examples/demo/story.json
python -m videostudio still examples/demo/story.json --scene s02 --time 3.5
python -m videostudio build examples/demo/story.json --quality standard --workers 4
```

产出：

```
examples/demo/build/demo.mp4
examples/demo/build/covers/cover_16x9.png
examples/demo/build/covers/cover_4x3.png
examples/demo/build/covers/cover_9x16.png
examples/demo/build/work/build.json     # 构建清单
```

## 分镜格式

```json
{
  "meta": {
    "title": "纸面叙事",
    "subtitle": "副标题",
    "kicker": "栏目标签",
    "footer": "页脚文字",
    "output": "build/video.mp4",
    "width": 1920,
    "height": 1080,
    "fps": 30,
    "supersample": 2,
    "cover": true,
    "chapters": { "01": "第一章 标题" }
  },
  "style": {
    "bg": "#16150F", "ink": "#F2EEE3", "dim": "#969084",
    "hair": "#38352C", "paper": "#F0EBDF", "accent": "#C8603C",
    "serif": "Noto Serif SC", "sans": "Noto Sans SC",
    "serifFile": "", "sansFile": "", "paperSeed": 7
  },
  "audio": {
    "bgm": "assets/bgm.mp3", "bgmGain": 0.18, "fade": 2.0, "sfx": true,
    "narration": [{ "scene": "s02", "file": "tts/s02.mp3" }]
  },
  "scenes": []
}
```

### 场景通用字段

| 字段 | 说明 |
| --- | --- |
| `id` | 唯一 id，缺省 `s00`、`s01`… |
| `kind` | 场景类型 |
| `dur` | 时长（秒）。不写则按 `beats` 自动推算 |
| `chapter` | 章节号，需在 `meta.chapters` 里登记 |
| `title` | 页面标题（`title` 场景里是主标题） |
| `beats` | 字幕数组，元素为字符串或 `{ "text", "t0", "dur", "style" }` |
| `camera` | 缓慢推近：`{ "from": 1.0, "to": 1.06 }`；或关键帧 `[[t,x,y,z], ...]` */

字幕排版规则：每句 `max(2.4, min(7.2, 0.55 + 0.205 × 字数))` 秒；`style` 含 `none` 则不显示，含 `block` 则画在浅色纸上。文本支持 `~下标~` 与 `^上标^`。

### 各场景字段

| kind | 必填 | 可选 |
| --- | --- | --- |
| `title` | `title` | `subtitle`、`kicker` |
| `chapter` | `chapter` | — |
| `bullets` | `items` | `stagger`（默认 `true`）；item 可为字符串或 `{ "text", "note" }` |
| `image` | `image` | `caption`、`fit`（`contain`/`cover`）、`annotations: [{x,y,w,h,label}]`（0–1 相对坐标） |
| `formula` | `formula` | `note`、`size` |
| `quote` | `text` | `attribution` |
| `end` | — | `title`、`subtitle` |
| `blank` | — | — |

## 命令行

```text
videostudio doctor   [--story story.json]
videostudio validate story.json
videostudio build    story.json [--out out.mp4] [--quality draft|standard|high]
                     [--workers N] [--scenes s01,s02] [--work DIR]
                     [--no-audio] [--no-cover]
videostudio render   story.json [--out-dir DIR] [--quality ...] [--workers N]
videostudio still    story.json --scene s02 [--time 1.0] [--out frame.png]
videostudio cover    story.json [--out-dir DIR]
videostudio probe    file.mp4
```

- 进度写在 stderr，最终结果以 `RESULT_JSON:{...}` 写在 stdout，便于脚本调用。
- `--scenes` 只渲染指定场景分段，用于快速重渲。
- `build` 的中间产物在 `<输出目录>/work/`，可整体删除。

## DSH 工具

| 工具 | 说明 |
| --- | --- |
| `video_studio_doctor` | 检查 Python、Pillow、NumPy、FFmpeg、字体 |
| `video_studio_validate` | 校验分镜并输出时间轴 |
| `video_studio_still` | 渲染单帧 PNG |
| `video_studio_build` | 完整出片；`wait: false` 可后台执行 |
| `video_studio_status` | 用 pid + 日志路径查询后台构建 |

插件配置（可选）：`python`、`ffmpeg`、`ffprobe`、`fontsDir`，写在 bundle 行的 `config` 里即可。

## 渲染流程

```
story.json
  ├─ 字体/纸张：Noto SC 可变字重 + 程序化纸纹
  ├─ 逐场准备：静态层（页眉、标题、正文、页脚）+ 动画层（字幕、线条、淡入）
  ├─ 逐帧：2× 超采样绘制 → box 降采样 → 首尾淡入淡出 → rgb24 管道进 libx264
  ├─ 音频：BGM 循环/淡入淡出 + 旁白 adelay 对齐 + 合成音效 → master.wav
  ├─ 合成：concat 无损拼接 + AAC 混流 + faststart
  └─ 封面：16:9 / 4:3 / 9:16 三张 PNG
```

性能参考（i7、4 进程、1920×1080、`standard`）：35.3 秒成片约 66 秒渲完，约 1.9× 实时。4K 约慢 3–4 倍。`draft` 质量可再快约 30%。

## 目录结构

```
dsh-video-studio/
├── index.js                # DSH Host 插件：注册 5 个工具
├── cordis.patch.yml        # bundle 挂载点
├── engine/
│   ├── videostudio/        # Python 引擎
│   │   ├── config.py       # 分镜加载、默认值、时间轴
│   │   ├── fonts.py        # 字体发现与可变字重
│   │   ├── paper.py        # 纸纹
│   │   ├── draw.py         # 画布、富文本、手绘线
│   │   ├── scenes.py       # 场景排版与动画
│   │   ├── render.py       # 分段渲染（多进程）
│   │   ├── audio.py        # 旁白对齐、音效合成、混音
│   │   ├── finalize.py     # 拼接与混流
│   │   ├── cover.py        # 三比例封面
│   │   └── cli.py          # 命令行
│   └── examples/demo/      # 示例分镜与素材
├── docs/DETAIL.md          # 插件详情页
├── scripts/                # 依赖下载与 Release 打包
├── LICENSE                 # GPL-3.0
└── THIRD-PARTY-NOTICES.md  # 第三方组件与合规说明
```

## 开发与发布

```powershell
# 下载 FFmpeg 与 Noto 字体到 vendor/（不提交进 git）
powershell -File scripts/fetch-deps.ps1

# 生成源码包 + 含 FFmpeg 的完整包 + SHA256
powershell -File scripts/package-release.ps1
```

推送 `v*` 标签会触发 GitHub Actions 构建并发布 Release。

## 已知限制

- 只在本机渲染；无云端队列、无分布式。
- 画面风格固定在纸面 / 衬线体系内，不提供任意 HTML/CSS 布局。
- 无转场特效与时间轴 GUI；动画仅限逐字字幕、线条延伸、元素淡入、缓慢推近。
- 音频仅做叠加与限幅，不做自动 ducking、降噪或母带处理。
- Windows 为主要目标平台；Linux/macOS 需要自备 FFmpeg 与中文字体。

## 许可

- 本项目：**GNU General Public License v3.0 or later**，见 [LICENSE](LICENSE)。
- FFmpeg、Python、Pillow、NumPy、Noto 字体等第三方组件：见 [THIRD-PARTY-NOTICES.md](THIRD-PARTY-NOTICES.md)。
