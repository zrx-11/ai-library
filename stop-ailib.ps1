param([switch]$Quiet)

$port = 5077
$old = Get-NetTCPConnection -LocalPort $port -State Listen -ErrorAction SilentlyContinue |
       Select-Object -First 1 -ExpandProperty OwningProcess

if (-not $old) {
    if (-not $Quiet) { Write-Host "服务没有在运行（$port 端口无监听）。" }
    exit 0
}

$entry = [regex]::Escape((Join-Path $PSScriptRoot 'app.py'))
$pattern = '^(?:"[^"]+"|\S+)\s+(?:"' + $entry + '"|' + $entry + ')\s*$'
try {
    $owner = Get-Process -Id $old -ErrorAction Stop
    $null = $owner.Handle
    $info = Get-CimInstance Win32_Process -Filter "ProcessId=$old" -ErrorAction Stop
    if ($owner.HasExited -or $info.Name -ne 'python.exe' -or $info.CommandLine -notmatch $pattern) {
        Write-Warning "未确认进程 $old 属于本书库，已保留。旧版书库请关闭原窗口。"
        exit 2
    }
    $owner.Kill()
    if (-not $owner.WaitForExit(6000)) { throw '等待退出超时' }
} catch {
    Write-Warning "书库停止失败，$($_.Exception.Message)"
    exit 1
}
if (-not $Quiet) { Write-Host "已停止书库（PID $old）。" }
exit 0
