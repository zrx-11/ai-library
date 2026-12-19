param([string]$Name, [switch]$Restart)

$ErrorActionPreference = 'Stop'
$dtRoot = if ($env:DEEPTUTOR_ROOT) { $env:DEEPTUTOR_ROOT } else { Join-Path (Split-Path -Parent $PSScriptRoot) 'DeepTutor' }
$catalog = Join-Path $dtRoot 'data\user\settings\model_catalog.json'

if (-not (Test-Path $catalog)) {
    Write-Host "[错误] 没找到 $catalog" -ForegroundColor Red
    exit 1
}

$json = Get-Content $catalog -Raw -Encoding UTF8 | ConvertFrom-Json
$llm = $json.services.llm
$profiles = @($llm.profiles)

if (-not $Name) {
    Write-Host "当前模型：" -ForegroundColor Cyan
    foreach ($p in $profiles) {
        $mark = if ($p.id -eq $llm.active_profile_id) { ' *' } else { '  ' }
        $model = if ($p.models) { $p.models[0].model } else { '(none)' }
        Write-Host ("{0} {1,-26} {2,-30} {3}" -f $mark, $p.name, $model, $p.base_url)
    }
    Write-Host ""
    Write-Host "切换：switch-model.bat deepseek   或   switch-model.bat thirdparty" -ForegroundColor Gray
    exit 0
}

$target = $profiles | Where-Object {
    $_.id -like "*$Name*" -or $_.name -like "*$Name*" -or
    ($_.models -and $_.models[0].model -like "*$Name*")
} | Select-Object -First 1

if (-not $target) {
    Write-Host "[错误] 没有匹配 '$Name' 的配置。可选：" -ForegroundColor Red
    foreach ($p in $profiles) { Write-Host ("  - " + $p.name) }
    exit 1
}

$json.services.llm.active_profile_id = $target.id
$json.services.llm.active_model_id = $target.models[0].id
$text = $json | ConvertTo-Json -Depth 12
[System.IO.File]::WriteAllText($catalog, $text, (New-Object System.Text.UTF8Encoding($false)))

Write-Host ("已切到：" + $target.name + " / " + $target.models[0].model) -ForegroundColor Green

$running = Get-NetTCPConnection -LocalPort 5077 -State Listen -ErrorAction SilentlyContinue
if (-not $running) { exit 0 }

if ($Restart) {
    & (Join-Path $PSScriptRoot 'stop-ailib.bat') | Out-Null
    Start-Sleep -Seconds 3
    & "$env:SystemRoot\System32\wscript.exe" (Join-Path $PSScriptRoot 'start-ailib-silent.vbs')
    Write-Host '已重启服务（预热约 100 秒）' -ForegroundColor Green
} else {
    Write-Host '[提示] 服务正在运行，重启后才生效：加 -Restart 或手动 stop-ailib.bat / start-ailib.bat' -ForegroundColor Yellow
}