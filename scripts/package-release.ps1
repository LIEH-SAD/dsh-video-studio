#requires -Version 5.1
<#
.SYNOPSIS
    Build the release archives for dsh-video-studio.

.DESCRIPTION
    Produces:
      dist/dsh-video-studio-<version>.zip            source archive, no binaries
      dist/dsh-video-studio-<version>-full-win64.zip source + FFmpeg + fonts
      dist/SHA256SUMS.txt

    Run scripts/fetch-deps.ps1 first so vendor/ contains FFmpeg and fonts.

.EXAMPLE
    powershell -ExecutionPolicy Bypass -File scripts/package-release.ps1
#>
[CmdletBinding()]
param(
    [string]$OutDir = "dist",
    [switch]$SkipFull,
    [switch]$IncludeDemo
)

$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $PSScriptRoot
$Version = (Get-Content (Join-Path $Root "package.json") -Raw | ConvertFrom-Json).version
$Name = "dsh-video-studio-$Version"
$Work = Join-Path $env:TEMP "dsh-vs-pack-$Version"
$Source = Join-Path $Work $Name
$Dist = Join-Path $Root $OutDir

function Write-Step([string]$Message) {
    Write-Host "[pack] $Message" -ForegroundColor Cyan
}

function Compress-Directory([string]$Path, [string]$ZipPath) {
    if (Test-Path $ZipPath) { Remove-Item -Force $ZipPath }
    Push-Location (Split-Path -Parent $Path)
    try {
        $leaf = Split-Path -Leaf $Path
        if (Get-Command tar -ErrorAction SilentlyContinue) {
            & tar -a -c -f $ZipPath $leaf
            if ($LASTEXITCODE -ne 0) { throw "tar failed with exit code $LASTEXITCODE" }
        } else {
            Compress-Archive -Path $Path -DestinationPath $ZipPath -CompressionLevel Optimal
        }
    } finally {
        Pop-Location
    }
}

if (Test-Path $Work) { Remove-Item -Recurse -Force $Work }
New-Item -ItemType Directory -Force -Path $Source | Out-Null
New-Item -ItemType Directory -Force -Path $Dist | Out-Null

Write-Step "Staging source tree"
$excludeDirs = @(".git", "build", "dist", "vendor", "node_modules", "__pycache__", "preview", "covers", ".venv", "*.egg-info")
$robocopyArgs = @($Root, $Source, "/E", "/XD") + $excludeDirs + @("/XF", "*.pyc", "*.pyo", "/NFL", "/NDL", "/NJH", "/NJS", "/NP")
& robocopy @robocopyArgs | Out-Null
if ($LASTEXITCODE -ge 8) { throw "robocopy failed with exit code $LASTEXITCODE" }

# Make sure shipped docs and licenses are present even if a filter missed them.
foreach ($required in @("LICENSE", "README.md", "THIRD-PARTY-NOTICES.md", "licenses\OFL-1.1.txt")) {
    if (-not (Test-Path (Join-Path $Source $required))) {
        throw "Required release file missing from staging: $required"
    }
}

$sourceZip = Join-Path $Dist "$Name.zip"
Write-Step "Compressing $sourceZip"
Compress-Directory -Path $Source -ZipPath $sourceZip

if (-not $SkipFull) {
    $full = Join-Path $Work "$Name-full-win64"
    Write-Step "Staging full package"
    Copy-Item -Recurse -Force $Source $full

    $ffmpegDir = Join-Path $Root "vendor\ffmpeg"
    if (Test-Path (Join-Path $ffmpegDir "bin\ffmpeg.exe")) {
        New-Item -ItemType Directory -Force -Path (Join-Path $full "vendor") | Out-Null
        Copy-Item -Recurse -Force $ffmpegDir (Join-Path $full "vendor\ffmpeg")
    } elseif (-not $SkipFull) {
        throw "vendor/ffmpeg is missing. Run scripts/fetch-deps.ps1 first."
    }

    $fontDir = Join-Path $Root "vendor\fonts"
    if (Test-Path $fontDir) {
        Copy-Item -Recurse -Force $fontDir (Join-Path $full "vendor\fonts")
    } else {
        Write-Warning "vendor/fonts is missing; the full archive will rely on system fonts."
    }

    $fullZip = Join-Path $Dist "$Name-full-win64.zip"
    Write-Step "Compressing $fullZip (this can take a few minutes)"
    Compress-Directory -Path $full -ZipPath $fullZip
}

if ($IncludeDemo) {
    $demo = Join-Path $Root "engine\examples\demo\build\demo.mp4"
    if (Test-Path $demo) {
        Copy-Item $demo (Join-Path $Dist "demo-1080p.mp4") -Force
        $covers = Join-Path $Root "engine\examples\demo\build\covers"
        if (Test-Path $covers) {
            $coverZip = Join-Path $Dist "demo-covers.zip"
            Compress-Directory -Path $covers -ZipPath $coverZip
        }
    } else {
        Write-Warning "Demo video not found; run the demo build first."
    }
}

Write-Step "Writing SHA256SUMS.txt"
$lines = Get-ChildItem $Dist -File | Where-Object { $_.Extension -in ".zip", ".mp4" } | ForEach-Object {
    $hash = (Get-FileHash $_.FullName -Algorithm SHA256).Hash.ToLower()
    "$hash  $($_.Name)"
}
$lines | Set-Content -Path (Join-Path $Dist "SHA256SUMS.txt") -Encoding utf8

Write-Step "Release artifacts:"
Get-ChildItem $Dist -File | Select-Object Name, @{Name = "MB"; Expression = { [math]::Round($_.Length / 1MB, 1) } } | Format-Table -AutoSize
