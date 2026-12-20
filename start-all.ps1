$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $MyInvocation.MyCommand.Path
$powershell = (Get-Process -Id $PID).Path
if (-not $powershell) { $powershell = 'powershell.exe' }

Write-Host '正在打开两个终端：知枢（http://127.0.0.1:5077）与 LearnHarness（http://localhost:3000）…'
Start-Process -FilePath $powershell -ArgumentList @('-NoExit', '-ExecutionPolicy', 'Bypass', '-File', ('"' + (Join-Path $root 'start-ailib.ps1') + '"'))
Start-Sleep -Milliseconds 800
Start-Process -FilePath $powershell -ArgumentList @('-NoExit', '-ExecutionPolicy', 'Bypass', '-File', ('"' + (Join-Path $root 'start-learnharness.ps1') + '"'))
Write-Host '两个服务分别在自己的窗口运行；关闭对应窗口即可停止。'
Write-Host 'LearnHarness 首次运行时可能需要几分钟安装依赖；启动后到 Settings -> Community plugins 启用「知枢书库」。'