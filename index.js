/**
 * dsh-video-studio — Host plugin.
 *
 * Registers five model-facing tools that drive the bundled Python renderer:
 * environment check, storyboard validation, preview still, full build, and
 * background-build status. All heavy work happens in a child Python process so
 * the Host event loop is never blocked.
 */
import { spawn } from 'node:child_process'
import { closeSync, existsSync, mkdirSync, openSync, readFileSync } from 'node:fs'
import { homedir } from 'node:os'
import { dirname, isAbsolute, join, resolve } from 'node:path'
import { fileURLToPath } from 'node:url'

const HERE = dirname(fileURLToPath(import.meta.url))
const ENGINE_DIR = join(HERE, 'engine')
const PATH_SEP = process.platform === 'win32' ? ';' : ':'
const IS_WINDOWS = process.platform === 'win32'
const DEFAULT_TIMEOUT_SEC = 900

let cachedPython = ''

export const name = 'video-studio'
export const inject = ['tools']

export const Config = {
  '~standard': {
    version: 1,
    vendor: 'dsh-video-studio',
    validate(value) {
      if (value === undefined || value === null) return { value: {} }
      if (typeof value !== 'object' || Array.isArray(value)) {
        return { issues: [{ message: 'config must be an object' }] }
      }
      return { value }
    },
  },
}

function pythonCandidates(config) {
  const candidates = []
  if (config && typeof config.python === 'string' && config.python.trim()) candidates.push(config.python.trim())
  if (process.env.VIDEO_STUDIO_PYTHON) candidates.push(process.env.VIDEO_STUDIO_PYTHON)
  const home = process.env.DSH_HOME || join(homedir(), '.dsh')
  const runtime = join(home, 'dsh-runtimes', 'dsh-primary-runtime', 'dependencies', 'python')
  candidates.push(join(runtime, IS_WINDOWS ? 'python.exe' : 'bin/python3'))
  candidates.push(join(runtime, 'bin', 'python'))
  candidates.push(IS_WINDOWS ? 'python.exe' : 'python3')
  candidates.push('python')
  return [...new Set(candidates)]
}

function engineEnv(config) {
  const env = {
    ...process.env,
    PYTHONPATH: ENGINE_DIR + (process.env.PYTHONPATH ? PATH_SEP + process.env.PYTHONPATH : ''),
    PYTHONIOENCODING: 'utf-8',
    PYTHONUTF8: '1',
    NO_COLOR: '1',
  }
  const ffmpeg = (config && config.ffmpeg) || process.env.VIDEO_STUDIO_FFMPEG
  const ffprobe = (config && config.ffprobe) || process.env.VIDEO_STUDIO_FFPROBE
  if (ffmpeg) env.VIDEO_STUDIO_FFMPEG = ffmpeg
  if (ffprobe) env.VIDEO_STUDIO_FFPROBE = ffprobe
  const fonts = (config && config.fontsDir) || process.env.VIDEO_STUDIO_FONT_DIR
  if (fonts) env.VIDEO_STUDIO_FONT_DIR = fonts
  return env
}

function spawnCapture(command, args, options = {}) {
  return new Promise((resolvePromise, reject) => {
    let child
    try {
      child = spawn(command, args, {
        cwd: options.cwd || HERE,
        env: options.env || process.env,
        windowsHide: true,
        stdio: ['ignore', 'pipe', 'pipe'],
      })
    } catch (error) {
      reject(error)
      return
    }
    let stdout = ''
    let stderr = ''
    let settled = false
    const settle = (value, error) => {
      if (settled) return
      settled = true
      if (error) reject(error)
      else resolvePromise(value)
    }
    child.stdout.setEncoding('utf8')
    child.stderr.setEncoding('utf8')
    child.stdout.on('data', (chunk) => {
      stdout += chunk
    })
    child.stderr.on('data', (chunk) => {
      stderr += chunk
    })
    child.on('error', (error) => settle(null, error))
    child.on('close', (code) => settle({ code, stdout, stderr }))
    const signal = options.signal
    if (signal) {
      const onAbort = () => {
        try {
          child.kill()
        } catch {
          // already gone
        }
        settle(null, new Error('build cancelled'))
      }
      if (signal.aborted) onAbort()
      else signal.addEventListener('abort', onAbort, { once: true })
    }
  })
}

async function ensurePython(config, env, signal) {
  if (cachedPython) return cachedPython
  const failures = []
  for (const candidate of pythonCandidates(config)) {
    if (isAbsolute(candidate) && !existsSync(candidate)) continue
    try {
      const probe = await spawnCapture(candidate, ['-c', 'import sys, PIL, numpy; print(sys.version.split()[0])'], {
        env,
        signal,
        cwd: HERE,
      })
      if (probe.code === 0) {
        cachedPython = candidate
        return candidate
      }
      failures.push(`${candidate}: ${probe.stderr.trim().split('\n').slice(-1)[0] || 'exit ' + probe.code}`)
    } catch (error) {
      failures.push(`${candidate}: ${error.message}`)
    }
  }
  throw new Error(
    'No Python with Pillow and NumPy was found. Run video_studio_doctor, install Pillow and NumPy, ' +
      'or set the plugin config `python`. Tried: ' +
      failures.join('; '),
  )
}

function parseResult(stdout) {
  const lines = stdout.split(/\r?\n/)
  for (let index = lines.length - 1; index >= 0; index -= 1) {
    const line = lines[index].trim()
    if (!line.startsWith('RESULT_JSON:')) continue
    try {
      return JSON.parse(line.slice('RESULT_JSON:'.length))
    } catch {
      return null
    }
  }
  return null
}

function tail(text, lines = 6) {
  const parts = text.trim().split(/\r?\n/).filter(Boolean)
  return parts.slice(-lines).join('\n')
}

async function runEngine(args, options = {}) {
  const config = options.config || {}
  const env = engineEnv(config)
  const python = await ensurePython(config, env, options.signal)
  const cwd = options.cwd || HERE
  const outcome = await spawnCapture(python, ['-m', 'videostudio', ...args], {
    env,
    cwd,
    signal: options.signal,
  })
  const result = parseResult(outcome.stdout)
  if (result && !result.error && outcome.code === 0) return result
  const message = (result && result.error) || tail(outcome.stderr, 8) || `engine exited with code ${outcome.code}`
  throw new Error(message)
}

function resolveStory(value) {
  if (!value || typeof value !== 'string') throw new Error('story path is required')
  const resolved = isAbsolute(value) ? value : resolve(process.cwd(), value)
  if (!existsSync(resolved)) {
    throw new Error(`story file not found: ${resolved} (pass an absolute path to the story.json)`)
  }
  return resolved
}

function formatDoctor(result) {
  const lines = []
  lines.push(`Python ${result.python || '?'} · Pillow ${result.pillow || '?'} · NumPy ${result.numpy || '?'}`)
  if (result.ffmpeg) {
    lines.push(`FFmpeg ${result.ffmpeg.header || result.ffmpeg.path} (${result.ffmpeg.license})`)
  } else {
    lines.push(`FFmpeg: ${result.ffmpeg_error || 'missing'}`)
  }
  if (result.fonts) {
    lines.push(`Fonts: serif=${result.fonts.serif}`)
    lines.push(`       sans=${result.fonts.sans}`)
  } else {
    lines.push(`Fonts: ${result.fonts_error || 'missing'}`)
  }
  lines.push(`Status: ${result.ok ? 'ready to render' : 'not ready'}`)
  return lines.join('\n')
}

function formatBuild(result) {
  if (!result || result.partial) {
    const segments = (result && result.segments) || []
    return `Rendered ${segments.length} segment(s):\n${segments.join('\n')}`
  }
  const lines = [
    `Video: ${result.video}`,
    `Size: ${result.width}×${result.height} @ ${result.fps}fps · ${result.duration.toFixed(2)}s · ${(result.bytes / 1048576).toFixed(1)} MB`,
    `Audio: ${result.audio ? 'yes' : 'no'} · Scenes: ${result.scenes} · Took ${result.elapsed}s`,
  ]
  if (result.covers && result.covers.length) {
    lines.push('Covers:')
    for (const cover of result.covers) lines.push(`  ${cover.ratio}: ${cover.path}`)
  }
  if (result.warnings && result.warnings.length) {
    lines.push('Warnings:')
    for (const warning of result.warnings) lines.push(`  - ${warning}`)
  }
  if (result.manifest) lines.push(`Manifest: ${result.manifest}`)
  return lines.join('\n')
}

function formatSummary(result) {
  const lines = [
    `${result.title} · ${result.size[0]}×${result.size[1]} @ ${result.fps}fps · ${result.duration.toFixed(2)}s · ${result.scenes.length} scenes`,
  ]
  for (const scene of result.scenes) {
    lines.push(
      `  ${scene.id.padEnd(10)} ${scene.kind.padEnd(8)} ${String(scene.start).padStart(6)}s +${scene.dur}s  beats=${scene.beats}`,
    )
  }
  if (result.warnings && result.warnings.length) {
    lines.push('Warnings:')
    for (const warning of result.warnings) lines.push(`  - ${warning}`)
  }
  return lines.join('\n')
}

function delay(ms) {
  return new Promise((resolvePromise) => setTimeout(resolvePromise, ms))
}

function isAlive(pid) {
  try {
    process.kill(pid, 0)
    return true
  } catch {
    return false
  }
}

function makeTool(definition) {
  return {
    name: definition.name,
    description: definition.description,
    parameters: {
      type: 'object',
      properties: definition.parameters || {},
      required: definition.required || [],
      additionalProperties: false,
    },
    output: {
      schema: { type: 'string' },
      render: (_args, value) => [{ type: 'text', text: String(value) }],
    },
    timeoutMs: definition.timeoutMs,
    async execute(args, exec) {
      const text = await definition.execute(args, exec)
      return text
    },
  }
}

export function apply(ctx, config = {}) {
  const tools = [
    makeTool({
      name: 'video_studio_doctor',
      description:
        'Check the video studio toolchain (Python, Pillow, NumPy, FFmpeg, fonts). Run it first when a build fails; pass a story to also test that story\'s fonts and audio paths.',
      parameters: {
        story: { type: 'string', description: 'Optional story.json path to test against' },
      },
      async execute(args) {
        const cli = ['doctor']
        if (args.story) cli.push('--story', resolveStory(args.story))
        return formatDoctor(await runEngine(cli, { config }))
      },
    }),
    makeTool({
      name: 'video_studio_validate',
      description:
        'Validate a storyboard JSON and report scene timing, output size, and warnings without rendering anything.',
      parameters: {
        story: { type: 'string', description: 'Absolute path to story.json' },
      },
      required: ['story'],
      async execute(args) {
        const story = resolveStory(args.story)
        return formatSummary(await runEngine(['validate', story], { config, cwd: dirname(story) }))
      },
    }),
    makeTool({
      name: 'video_studio_still',
      description:
        'Render a single scene frame to PNG. Use it to check layout and typography before committing to a full render.',
      parameters: {
        story: { type: 'string', description: 'Absolute path to story.json' },
        scene: { type: 'string', description: 'Scene id from the storyboard' },
        time: { type: 'number', description: 'Seconds into the scene; defaults to 1' },
        out: { type: 'string', description: 'PNG output path; defaults to preview/<scene>.png next to the story' },
      },
      required: ['story', 'scene'],
      async execute(args) {
        const story = resolveStory(args.story)
        const cli = ['still', story, '--scene', args.scene, '--time', String(args.time ?? 1)]
        if (args.out) cli.push('--out', isAbsolute(args.out) ? args.out : resolve(process.cwd(), args.out))
        const result = await runEngine(cli, { config, cwd: dirname(story) })
        return `Preview: ${result.still}`
      },
    }),
    makeTool({
      name: 'video_studio_build',
      description:
        'Render a storyboard into an MP4 (segments, audio mix, concat, covers). Set wait=false for long renders, then poll video_studio_status with the returned pid and log path.',
      parameters: {
        story: { type: 'string', description: 'Absolute path to story.json' },
        out: { type: 'string', description: 'Output MP4 path; defaults to meta.output next to the story' },
        quality: {
          type: 'string',
          enum: ['draft', 'standard', 'high'],
          description: 'draft=veryfast/crf23, standard=faster/crf19 (default), high=slow/crf16',
        },
        workers: { type: 'number', description: 'Parallel scene processes; defaults to min(4, scenes)' },
        scenes: { type: 'string', description: 'Comma separated scene ids for a partial segment render' },
        audio: { type: 'boolean', description: 'Mix BGM, narration, and SFX; defaults to true' },
        cover: { type: 'boolean', description: 'Draw the three cover images; defaults to true' },
        wait: { type: 'boolean', description: 'Wait for completion; defaults to true' },
        timeoutSec: { type: 'number', description: 'Seconds to wait before returning a still-running status; defaults to 900' },
      },
      required: ['story'],
      timeoutMs: 1800000,
      async execute(args, exec) {
        const story = resolveStory(args.story)
        const cwd = dirname(story)
        const cli = ['build', story]
        if (args.out) cli.push('--out', isAbsolute(args.out) ? args.out : resolve(cwd, args.out))
        if (args.quality) cli.push('--quality', args.quality)
        if (args.workers) cli.push('--workers', String(args.workers))
        if (args.scenes) cli.push('--scenes', args.scenes)
        if (args.audio === false) cli.push('--no-audio')
        if (args.cover === false) cli.push('--no-cover')

        const env = engineEnv(config)
        const python = await ensurePython(config, env, exec.signal)

        if (args.wait === false) {
          const logDir = join(cwd, 'build')
          mkdirSync(logDir, { recursive: true })
          const logPath = join(logDir, `studio-build-${Date.now()}.log`)
          const fd = openSync(logPath, 'a')
          const child = spawn(python, ['-m', 'videostudio', ...cli], {
            cwd,
            env,
            detached: true,
            windowsHide: true,
            stdio: ['ignore', fd, fd],
          })
          closeSync(fd)
          child.unref()
          return `Started background build.\npid: ${child.pid}\nlog: ${logPath}\nPoll with video_studio_status (pid + log).`
        }

        const run = spawnCapture(python, ['-m', 'videostudio', ...cli], {
          env,
          cwd,
          signal: exec.signal,
        })
        const timeout = Math.max(30, Number(args.timeoutSec ?? DEFAULT_TIMEOUT_SEC)) * 1000
        const outcome = await Promise.race([run, delay(timeout).then(() => ({ timedOut: true }))])
        if (outcome && outcome.timedOut) {
          return `Build is still running after ${Math.round(timeout / 1000)}s. Use wait=false next time, or check the output directory for progress.`
        }
        const result = parseResult(outcome.stdout)
        if (!result || result.error || outcome.code !== 0) {
          const message = (result && result.error) || tail(outcome.stderr, 10) || `engine exited with code ${outcome.code}`
          throw new Error(message)
        }
        return formatBuild(result)
      },
    }),
    makeTool({
      name: 'video_studio_status',
      description:
        'Check a background build started with video_studio_build wait=false. Reports whether the process is alive and prints the result or the log tail.',
      parameters: {
        pid: { type: 'number', description: 'Process id returned by video_studio_build' },
        log: { type: 'string', description: 'Absolute log path returned by video_studio_build' },
      },
      required: ['pid', 'log'],
      async execute(args) {
        const logPath = isAbsolute(args.log) ? args.log : resolve(process.cwd(), args.log)
        if (!existsSync(logPath)) throw new Error(`log file not found: ${logPath}`)
        const text = readFileSync(logPath, 'utf8')
        const result = parseResult(text)
        const alive = isAlive(args.pid)
        if (result && !result.error) return `Finished.\n${formatBuild(result)}`
        if (result && result.error) return `Failed: ${result.error}\n\nLog tail:\n${tail(text, 12)}`
        if (alive) return `Still running (pid ${args.pid}).\n\nLog tail:\n${tail(text, 12)}`
        return `Process ${args.pid} exited without a result. Log tail:\n${tail(text, 16)}`
      },
    }),
  ]

  ctx.effect(() => {
    const disposers = tools.map((tool) => ctx.tools.register(tool))
    return () => {
      for (const dispose of disposers) {
        if (typeof dispose === 'function') dispose()
      }
    }
  })
}
