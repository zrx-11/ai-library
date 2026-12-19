param([switch]$Quiet)

$port = 5077
$old = Get-NetTCPConnection -LocalPort $port -State Listen -ErrorAction SilentlyContinue |
       Select-Object -First 1 -ExpandProperty OwningProcess

if (-not $old) {
    if (-not $Quiet) { Write-Host "服务没有在运行（$port 端口无监听）。" }
    exit 0
}

Stop-Process -Id $old -Force -ErrorAction SilentlyContinue
for ($i = 0; $i -lt 20; $i++) {
    Start-Sleep -Milliseconds 300
    if (-not (Get-NetTCPConnection -LocalPort $port -State Listen -ErrorAction SilentlyContinue)) { break }
}
if (-not $Quiet) { Write-Host "已停止（PID $old）。" }