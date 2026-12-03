param([string]$Vault = "D:\.md")

$ErrorActionPreference = "Stop"
$here = Split-Path -Parent $MyInvocation.MyCommand.Path
$src = Join-Path $here "obsidian-plugin"
$dst = Join-Path $Vault ".obsidian\plugins\ai-library"

if (-not (Test-Path (Join-Path $Vault ".obsidian"))) {
    Write-Host "找不到 Obsidian 配置：$Vault\.obsidian" -ForegroundColor Red
    Write-Host "用法：install-plugin.bat [-Vault D:\.md]"
    exit 1
}

New-Item -ItemType Directory -Path $dst -Force | Out-Null
Copy-Item (Join-Path $src "manifest.json") $dst -Force
Copy-Item (Join-Path $src "main.js") $dst -Force
Copy-Item (Join-Path $src "styles.css") $dst -Force

$list = Join-Path $Vault ".obsidian\community-plugins.json"
if (Test-Path $list) {
    $arr = Get-Content $list -Raw -Encoding UTF8 | ConvertFrom-Json
} else {
    $arr = @()
}
if ($arr -notcontains "ai-library") { $arr += "ai-library" }
[System.IO.File]::WriteAllText($list, ($arr | ConvertTo-Json -Compress), [System.Text.UTF8Encoding]::new($false))

Write-Host "已安装到 $dst" -ForegroundColor Green
Write-Host "重启 Obsidian 后生效；面板在右侧栏，命令面板搜「AI 书库」。"