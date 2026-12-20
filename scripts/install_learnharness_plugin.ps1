param(
    [string]$LearnHarnessRoot = '',
    [string]$DataDir = ''
)

$ErrorActionPreference = 'Stop'

$aiRoot = Split-Path -Parent (Split-Path -Parent $MyInvocation.MyCommand.Path)
$srcDist = Join-Path $aiRoot 'integrations\learnharness-plugin\dist'
if (-not (Test-Path -LiteralPath (Join-Path $srcDist 'manifest.json'))) {
    throw "找不到插件源文件：$srcDist"
}

if (-not $LearnHarnessRoot) {
    if ($env:LEARNHARNESS_ROOT) { $LearnHarnessRoot = $env:LEARNHARNESS_ROOT }
    else { $LearnHarnessRoot = Join-Path (Split-Path -Parent $aiRoot) 'LearnHarness' }
}
if (-not (Test-Path -LiteralPath $LearnHarnessRoot)) {
    throw "找不到 LearnHarness 目录：$LearnHarnessRoot。请先下载 LearnHarness，或用 -LearnHarnessRoot 指定路径。"
}

if (-not $DataDir) {
    if ($env:LH_DATA_DIR) { $DataDir = $env:LH_DATA_DIR }
    else { $DataDir = Join-Path $LearnHarnessRoot 'data' }
}

$pluginRoot = Join-Path $DataDir 'plugins\zhishu-library'
$targetDist = Join-Path $pluginRoot 'dist'
$files = @('backend.cjs', 'main.js', 'styles.css', 'manifest.json')
$manifest = Get-Content -LiteralPath (Join-Path $srcDist 'manifest.json') -Raw -Encoding UTF8 | ConvertFrom-Json
if ($manifest.id -ne 'zhishu-library' -or $manifest.apiVersion -ne 1) {
    throw "插件清单校验失败：$srcDist"
}
# 仅更新插件的四个文件，保留设置、个人资料和额外文件。
foreach ($name in $files) {
    if (-not (Test-Path -LiteralPath (Join-Path $srcDist $name) -PathType Leaf)) { throw "缺少插件文件：$name" }
}
$targets = @((Join-Path $DataDir 'plugins'), $pluginRoot, $targetDist)
foreach ($name in $files) { $targets += (Join-Path $targetDist $name) }
foreach ($target in $targets) {
    if (Test-Path -LiteralPath $target) {
        $item = Get-Item -LiteralPath $target -Force
        if ($item.Attributes -band [IO.FileAttributes]::ReparsePoint) {
            throw "目标含符号链接/重解析点，拒绝替换：$target"
        }
    }
}
New-Item -ItemType Directory -Force -Path $targetDist | Out-Null
foreach ($name in $files) {
    Copy-Item -LiteralPath (Join-Path $srcDist $name) -Destination (Join-Path $targetDist $name) -Force
}
$manifestPath = Join-Path $targetDist 'manifest.json'

Write-Host "[OK] 已安装 LearnHarness 插件「知枢书库」：$manifestPath" -ForegroundColor Green
Write-Host "数据目录：$DataDir"
Write-Host "下一步：重启 LearnHarness；首次启用需到 Settings -> Community plugins 退出 Restricted mode -> Refresh -> 启用「知枢书库」。启用后点击侧栏「打开知枢书库桥接」即可。"
Write-Host "更新已加载的插件代码后需要重启 LearnHarness 进程。"
