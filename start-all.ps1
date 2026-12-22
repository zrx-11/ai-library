$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $MyInvocation.MyCommand.Path
$powershell = (Get-Process -Id $PID).Path
if (-not $powershell) { $powershell = 'powershell.exe' }

function Test-PortListening {
    param([int]$Port)
    $conn = Get-NetTCPConnection -LocalPort $Port -State Listen -ErrorAction SilentlyContinue | Select-Object -First 1
    return [bool]$conn
}

$aiPort = 5077
$lhPort = 3000
$aiRunning = Test-PortListening -Port $aiPort
$lhRunning = Test-PortListening -Port $lhPort

if ($aiRunning) {
    Write-Host "知枢已在运行：http://127.0.0.1:$aiPort/（跳过重复启动）" -ForegroundColor Green
} else {
    Write-Host "正在打开知枢窗口：http://127.0.0.1:$aiPort/ …" -ForegroundColor Cyan
    Start-Process -FilePath $powershell -ArgumentList @('-NoExit', '-ExecutionPolicy', 'Bypass', '-File', ('"' + (Join-Path $root 'start-ailib.ps1') + '"'))
    Start-Sleep -Milliseconds 800
}

if ($lhRunning) {
    Write-Host "LearnHarness 已在运行：http://localhost:$lhPort/（跳过重复启动）" -ForegroundColor Green
} else {
    Write-Host "正在打开 LearnHarness 窗口：http://localhost:$lhPort/ …" -ForegroundColor Cyan
    Start-Process -FilePath $powershell -ArgumentList @('-NoExit', '-ExecutionPolicy', 'Bypass', '-File', ('"' + (Join-Path $root 'start-learnharness.ps1') + '"'))
}

Write-Host '两个服务分别在自己的窗口运行；关闭对应窗口即可停止。'
if (-not $aiRunning -or -not $lhRunning) {
    Write-Host 'LearnHarness 首次运行时可能需要几分钟安装依赖；启动后到 Settings -> Community plugins 启用「知枢书库」。'
}