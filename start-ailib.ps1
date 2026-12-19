param([switch]$Silent)

$ErrorActionPreference = 'Continue'
$root = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location $root
$port = 5077

function Say($text, $color = 'Gray') {
    if (-not $Silent) { Write-Host $text -ForegroundColor $color }
}

$py = Join-Path $root 'venv\Scripts\python.exe'
if (-not (Test-Path $py)) {
    Say '[错误] 没找到 venv\Scripts\python.exe' 'Red'
    Say '       请先双击 install.bat 完成首次安装。'
    if (-not $Silent) { Read-Host '按回车退出' }
    exit 1
}

$dt = if ($env:DEEPTUTOR_ROOT) { $env:DEEPTUTOR_ROOT } else { Join-Path (Split-Path -Parent $root) 'DeepTutor' }
$dtPy = Join-Path $dt '.venv-dt\Scripts\python.exe'
if (-not (Test-Path $dtPy)) {
    Say "[警告] 没找到 DeepTutor：$dt" 'Yellow'
    Say '       检索照常可用，只是问 DeepTutor 会报错。'
    Say ''
}

$old = Get-NetTCPConnection -LocalPort $port -State Listen -ErrorAction SilentlyContinue |
       Select-Object -First 1 -ExpandProperty OwningProcess
if ($old) {
    Say "[提示] $port 已被进程 $old 占用，正在结束" 'Yellow'
    Stop-Process -Id $old -Force -ErrorAction SilentlyContinue
    Start-Sleep -Seconds 2
}

$env:PORT = "$port"
$env:PYTHONIOENCODING = 'utf-8'
$env:AILIB_OPEN_BROWSER = '1'
$env:DEEPTUTOR_ROOT = $dt
$env:DEEPTUTOR_PYTHON = $dtPy
$env:AILIB_DT_HOME = $dt
$env:AILIB_DT_PYTHON = $dtPy
# DeepTutor 会话进程空闲多久自己退出（秒）。不设默认 360；想更"来去匆匆"可以改小。
$env:AILIB_SIDECAR_IDLE = '360'
# 单次模型调用等多久没新字就判失败并重试（秒）。DeepTutor 默认写死 90，
# 第三方中转偶尔排队 60s+，收紧后能更快断开重来。
$env:DEEPTUTOR_LLM_IDLE_TIMEOUT = '20'

Say '============================================' 'Cyan'
Say ' 个人书库'
Say "  http://127.0.0.1:$port/rag" 'White'
Say ' 浏览器几秒后自动打开，关掉本窗口即退出'
Say '============================================' 'Cyan'
Say ''

& $py app.py

Say ''
Say '服务已停止。'
if (-not $Silent) { Read-Host '按回车退出' }