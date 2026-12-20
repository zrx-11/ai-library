param(
    [int]$Port = 3000,
    [string]$LearnHarnessRoot = '',
    [string]$DataDir = '',
    [string]$AuthFile = '',
    [switch]$SkipInstall,
    [switch]$NoSetup,
    [switch]$RebuildPlugins
)

$ErrorActionPreference = 'Stop'
$aiRoot = Split-Path -Parent $MyInvocation.MyCommand.Path

if (-not $LearnHarnessRoot) {
    if ($env:LEARNHARNESS_ROOT) { $LearnHarnessRoot = $env:LEARNHARNESS_ROOT }
    else { $LearnHarnessRoot = Join-Path (Split-Path -Parent $aiRoot) 'LearnHarness' }
}
if (-not (Test-Path -LiteralPath (Join-Path $LearnHarnessRoot 'package.json'))) {
    Write-Host "[错误] 找不到 LearnHarness 源码目录：$LearnHarnessRoot" -ForegroundColor Red
    Write-Host "       请先下载 https://github.com/amosblomqvist/learnharness 到该目录，或用 -LearnHarnessRoot 指定。"
    exit 1
}

# 选择 Node：显式环境变量 LEARNHARNESS_NODE -> 同级 tools 下的 Node 24 便携版 -> 系统 PATH
$nodeExe = ''
if ($env:LEARNHARNESS_NODE -and (Test-Path -LiteralPath $env:LEARNHARNESS_NODE)) {
    $nodeExe = $env:LEARNHARNESS_NODE
}
if (-not $nodeExe) {
    $portableCandidates = @(
        (Join-Path (Split-Path -Parent $aiRoot) 'tools\node-v24.18.0-win-x64\node.exe'),
        (Join-Path $aiRoot 'tools\node-v24.18.0-win-x64\node.exe')
    )
    foreach ($candidate in $portableCandidates) {
        if (Test-Path -LiteralPath $candidate) { $nodeExe = $candidate; break }
    }
}
if (-not $nodeExe) {
    $nodeCmd = Get-Command node -ErrorAction SilentlyContinue
    if ($nodeCmd) { $nodeExe = $nodeCmd.Source }
}
if (-not $nodeExe) {
    Write-Host "[错误] 未找到 Node.js。请安装 Node.js 24 或更高版本（官方推荐 26），或设置 LEARNHARNESS_NODE 指向 node.exe。" -ForegroundColor Red
    exit 1
}

$nodeDir = Split-Path -Parent $nodeExe
$env:PATH = "$nodeDir;$env:PATH"
$nodeVer = (& $nodeExe -v).Trim()
$nodeMajor = 0
[void][int]::TryParse((($nodeVer -replace '^v', '').Split('.')[0]), [ref]$nodeMajor)
if ($nodeMajor -lt 24) {
    Write-Host "[错误] 当前使用 Node.js $nodeVer（$nodeExe）。Windows 上建议使用 Node.js 24+（官方推荐 26）：Node 22.23.2 的 fs.cpSync 构建 LearnHarness 内置插件时会崩溃。" -ForegroundColor Red
    Write-Host "       可把 Node 24 便携版解压到 ..\tools\node-v24.18.0-win-x64，或设置环境变量 LEARNHARNESS_NODE 指向其他 Node 24+ 的 node.exe。"
    exit 1
}

$npmCmd = Join-Path $nodeDir 'npm.cmd'
if (-not (Test-Path -LiteralPath $npmCmd)) {
    $npmFound = Get-Command npm -ErrorAction SilentlyContinue
    if (-not $npmFound) {
        Write-Host "[错误] 未找到 npm。" -ForegroundColor Red
        exit 1
    }
    $npmCmd = $npmFound.Source
}
Write-Host "使用 Node.js $nodeVer：$nodeExe"

if (-not $DataDir) {
    if ($env:LH_DATA_DIR) { $DataDir = $env:LH_DATA_DIR }
    else { $DataDir = Join-Path $LearnHarnessRoot 'data' }
}
if (-not $AuthFile) {
    if ($env:LH_AUTH_FILE) { $AuthFile = $env:LH_AUTH_FILE }
    else { $AuthFile = Join-Path $LearnHarnessRoot 'auth.json' }
}

$env:LH_DATA_DIR = $DataDir
$env:LH_AUTH_FILE = $AuthFile
if (-not $env:AILIB_URL) { $env:AILIB_URL = 'http://127.0.0.1:5077' }

Set-Location -LiteralPath $LearnHarnessRoot

if (-not $SkipInstall) {
    Write-Host '同步「知枢书库」插件到 LearnHarness 数据目录…'
    & (Join-Path $aiRoot 'scripts\install_learnharness_plugin.ps1') -LearnHarnessRoot $LearnHarnessRoot -DataDir $DataDir
    if (-not $?) { exit 1 }
}

$needInstall = -not (Test-Path -LiteralPath (Join-Path $LearnHarnessRoot 'node_modules\next'))
if ($needInstall) {
    Write-Host '首次运行：安装 LearnHarness 依赖（npm ci，可能需要几分钟）…' -ForegroundColor Cyan
    & $npmCmd ci
    if ($LASTEXITCODE -ne 0) {
        Write-Host '[错误] npm ci 失败；请检查网络或 Node.js 版本（建议 24+，官方推荐 26）。' -ForegroundColor Red
        exit $LASTEXITCODE
    }
}

$needSetup = $false
if (-not $NoSetup) {
    $pluginDirs = Get-ChildItem -LiteralPath (Join-Path $LearnHarnessRoot 'plugins') -Directory -ErrorAction SilentlyContinue
    foreach ($dir in $pluginDirs) {
        if ($dir.Name -eq '.sdk') { continue }
        if (-not (Test-Path -LiteralPath (Join-Path $dir.FullName 'node_modules'))) {
            $needSetup = $true
            break
        }
    }
}
if ($needSetup) {
    Write-Host '准备内置插件 SDK 与依赖（npm run plugins:setup）…' -ForegroundColor Cyan
    & $npmCmd run plugins:setup
    if ($LASTEXITCODE -ne 0) {
        Write-Host '[错误] npm run plugins:setup 失败。' -ForegroundColor Red
        exit $LASTEXITCODE
    }
}

Write-Host '============================================' -ForegroundColor Cyan
Write-Host ' LearnHarness（知枢书库插件已就位）'
Write-Host "  数据目录：$DataDir"
Write-Host "  访问地址：http://localhost:$Port"
Write-Host "  知枢地址：$env:AILIB_URL"
Write-Host ' 首次启用插件：Settings -> Community plugins -> 退出 Restricted mode -> Refresh -> 启用「知枢书库」'
Write-Host ' 关掉本窗口即停止 LearnHarness'
Write-Host '============================================' -ForegroundColor Cyan

# 内置插件已构建过就跳过重复的 plugins:build-*（每次启动可省约 1 分钟）；上游插件源码更新后加 -RebuildPlugins。
$coreCatalog = Join-Path $LearnHarnessRoot 'core-plugins.json'
$coreReady = $false
if (Test-Path -LiteralPath $coreCatalog) {
    $coreIds = @(Get-Content -LiteralPath $coreCatalog -Raw -Encoding UTF8 | ConvertFrom-Json)
    $coreReady = $coreIds.Count -gt 0
    foreach ($id in $coreIds) {
        if (-not (Test-Path -LiteralPath (Join-Path $LearnHarnessRoot "core-plugins\$id\manifest.json"))) { $coreReady = $false; break }
    }
}
$authoringReady = (Test-Path -LiteralPath (Join-Path $LearnHarnessRoot 'dist\plugin-authoring')) -and
    (Test-Path -LiteralPath (Join-Path $LearnHarnessRoot 'public\plugin-authoring\learnharness-plugins.zip'))

if ($RebuildPlugins -or -not $coreReady) {
    Write-Host '构建 LearnHarness 内置插件（plugins:build-core）…' -ForegroundColor Cyan
    & $npmCmd run plugins:build-core
    if ($LASTEXITCODE -ne 0) {
        Write-Host '[错误] plugins:build-core 失败；请确认使用 Node.js 24+ 且已完成 plugins:setup。' -ForegroundColor Red
        exit $LASTEXITCODE
    }
}
if ($RebuildPlugins -or -not $authoringReady) {
    Write-Host '构建 LearnHarness 出题资料包（plugins:build-authoring）…' -ForegroundColor Cyan
    & $npmCmd run plugins:build-authoring
    if ($LASTEXITCODE -ne 0) {
        Write-Host '[错误] plugins:build-authoring 失败。' -ForegroundColor Red
        exit $LASTEXITCODE
    }
}
if (-not $RebuildPlugins -and $coreReady -and $authoringReady) {
    Write-Host '内置插件构建产物已存在，跳过重复构建（更新 LearnHarness 插件源码后用 -RebuildPlugins 重建）。'
}

$nextBin = Join-Path $LearnHarnessRoot 'node_modules\next\dist\bin\next'
if (Test-Path -LiteralPath $nextBin) {
    & $nodeExe $nextBin dev -H localhost -p $Port
} else {
    & $npmCmd run dev -- -p $Port
}