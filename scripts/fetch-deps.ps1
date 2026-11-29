#requires -Version 5.1
<#
.SYNOPSIS
    Fetch FFmpeg and the Noto fonts used by dsh-video-studio into vendor/.

.DESCRIPTION
    Downloads the official gyan.dev FFmpeg 9.0 essentials build (GPLv3) and
    copies Noto Serif SC / Noto Sans SC from the local Windows font folder.
    Files land in vendor/, which .gitignore keeps out of the repository; the
    release script packs them into the -full archive.

.EXAMPLE
    powershell -ExecutionPolicy Bypass -File scripts/fetch-deps.ps1
#>
[CmdletBinding()]
param(
    [string]$FfmpegVersion = "9.0",
    [string]$FfmpegUrl = "",
    [string]$FontSource = "$env:WINDIR\Fonts",
    [switch]$SkipFonts
)

$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $PSScriptRoot
$Vendor = Join-Path $Root "vendor"
$BinDir = Join-Path $Vendor "ffmpeg\bin"

function Write-Step([string]$Message) {
    Write-Host "[deps] $Message" -ForegroundColor Cyan
}

if (-not $FfmpegUrl) {
    $FfmpegUrl = "https://github.com/GyanD/codexffmpeg/releases/download/$FfmpegVersion/ffmpeg-$FfmpegVersion-essentials_build.zip"
}

$ffmpegExe = Join-Path $BinDir "ffmpeg.exe"
if (Test-Path $ffmpegExe) {
    Write-Step "FFmpeg already present at $ffmpegExe"
} else {
    $archive = Join-Path $env:TEMP "ffmpeg-$FfmpegVersion-essentials.zip"
    $extract = Join-Path $env:TEMP "ffmpeg-$FfmpegVersion-essentials"
    Write-Step "Downloading $FfmpegUrl"
    Invoke-WebRequest -Uri $FfmpegUrl -OutFile $archive -UseBasicParsing
    Write-Step "Extracting to $extract"
    if (Test-Path $extract) { Remove-Item -Recurse -Force $extract }
    Expand-Archive -Path $archive -DestinationPath $extract

    $ffmpeg = Get-ChildItem -Path $extract -Recurse -Filter "ffmpeg.exe" | Select-Object -First 1
    $ffprobe = Get-ChildItem -Path $extract -Recurse -Filter "ffprobe.exe" | Select-Object -First 1
    if (-not $ffmpeg -or -not $ffprobe) { throw "ffmpeg.exe/ffprobe.exe not found in the downloaded archive" }

    New-Item -ItemType Directory -Force -Path $BinDir | Out-Null
    Copy-Item $ffmpeg.FullName $ffmpegExe -Force
    Copy-Item $ffprobe.FullName (Join-Path $BinDir "ffprobe.exe") -Force

    $license = Get-ChildItem -Path $extract -Recurse -Filter "LICENSE" | Select-Object -First 1
    if ($license) {
        Copy-Item $license.FullName (Join-Path $Vendor "ffmpeg\FFmpeg-LICENSE.txt") -Force
    }
    Remove-Item -Recurse -Force $extract
    Remove-Item -Force $archive
    Write-Step "FFmpeg installed to $BinDir"
}

if ($SkipFonts) {
    Write-Step "Skipping fonts (-SkipFonts)"
    exit 0
}

$FontDir = Join-Path $Vendor "fonts"
New-Item -ItemType Directory -Force -Path $FontDir | Out-Null
$fonts = @(
    @{ Name = "NotoSerifSC-VF.ttf"; Url = "https://cdn.jsdelivr.net/gh/google/fonts@main/ofl/notoserifsc/NotoSerifSC%5Bwght%5D.ttf" },
    @{ Name = "NotoSansSC-VF.ttf";  Url = "https://cdn.jsdelivr.net/gh/google/fonts@main/ofl/notosanssc/NotoSansSC%5Bwght%5D.ttf" }
)

foreach ($font in $fonts) {
    $target = Join-Path $FontDir $font.Name
    if (Test-Path $target) {
        Write-Step "Font already present: $($font.Name)"
        continue
    }
    $local = Join-Path $FontSource $font.Name
    if (Test-Path $local) {
        Copy-Item $local $target -Force
        Write-Step "Copied $($font.Name) from $FontSource"
        continue
    }
    try {
        Write-Step "Downloading $($font.Name)"
        Invoke-WebRequest -Uri $font.Url -OutFile $target -UseBasicParsing
    } catch {
        Write-Warning "Could not fetch $($font.Name): $($_.Exception.Message). Install Noto Serif SC / Noto Sans SC manually, or pass -FontSource <folder>."
    }
}

if (-not (Test-Path (Join-Path $FontDir "NotoSerifSC-VF.ttf"))) {
    Write-Warning "Noto Serif SC is missing. The engine can still use an installed serif font, or set style.serifFile."
}
Write-Step "Done. Vendor directory: $Vendor"
