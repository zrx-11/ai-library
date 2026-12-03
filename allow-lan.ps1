# allow-lan.ps1 — 放行 AI-Library 的局域网端口（需要管理员权限）
# 用法：双击同目录的「开放局域网.bat」，或在管理员 PowerShell 里跑本文件

$ErrorActionPreference = 'Stop'
$port = 5077
$name = 'AI-Library Lan 5077'

Write-Host ''
Write-Host "给 TCP $port 加入站放行规则（域 / 专用 / 公用 三种网络都放行）" -ForegroundColor Cyan
Write-Host '只影响本机这一颗端口，不改别的防火墙设置。' -ForegroundColor DarkGray
Write-Host ''

$existing = Get-NetFirewallRule -DisplayName $name -ErrorAction SilentlyContinue
if ($existing) {
    Write-Host "已存在同名规则，先删掉重来（避免端口改了还留着旧规则）" -ForegroundColor Yellow
    $existing | Remove-NetFirewallRule
}

New-NetFirewallRule -DisplayName $name -Direction Inbound -Action Allow `
    -Protocol TCP -LocalPort $port -Profile Any | Out-Null

Write-Host "已添加规则：$name" -ForegroundColor Green

$ip = ''
try {
    $udp = New-Object System.Net.Sockets.UdpClient
    $udp.Connect('8.8.8.8', 80)
    $ip = $udp.Client.LocalEndPoint.Address.ToString()
    $udp.Close()
} catch {}
if (-not $ip -or $ip -like '127.*') {
    $ip = (Get-NetIPAddress -AddressFamily IPv4 |
        Where-Object { $_.IPAddress -notlike '127.*' -and $_.IPAddress -notlike '169.*' } |
        Select-Object -First 1 -ExpandProperty IPAddress)
}

Write-Host ''
Write-Host '规则已生效。手机连同一个 WiFi，访问：' -ForegroundColor Cyan
if ($ip) { Write-Host "    http://${ip}:$port/" -ForegroundColor White }
Write-Host ''
Write-Host '如果还是连不上，多半是路由器/校园网的设备隔离（AP isolation），不是 Windows 这边的事。' -ForegroundColor DarkGray
Write-Host ''
Read-Host '按回车关闭'
</content>
</invoke>
