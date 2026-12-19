# 全屏截图，用于实验过程留证
# 用法：pwsh -File scripts\snap.ps1 -Label "e0_开始"

param(
    [string]$Label = "snap"
)

Add-Type -AssemblyName System.Windows.Forms
Add-Type -AssemblyName System.Drawing

$dir = "D:\03-AI\codex\人工智能导论_大作业\ai-library\docs\实验记录\screenshots"
New-Item -ItemType Directory -Force -Path $dir | Out-Null

$bounds = [System.Windows.Forms.SystemInformation]::VirtualScreen
if ($bounds.Width -le 0 -or $bounds.Height -le 0) {
    Write-Output "FAIL: 无法获取屏幕尺寸"
    exit 1
}

$bmp = New-Object System.Drawing.Bitmap($bounds.Width, $bounds.Height)
$g = [System.Drawing.Graphics]::FromImage($bmp)
$g.CopyFromScreen($bounds.X, $bounds.Y, 0, 0, $bmp.Size)

$stamp = Get-Date -Format "yyyyMMdd-HHmmss"
$safe = $Label -replace '[\\/:*?"<>|]', '_'
$path = Join-Path $dir "$stamp`_$safe.png"
$bmp.Save($path, [System.Drawing.Imaging.ImageFormat]::Png)
$g.Dispose()
$bmp.Dispose()

# 检查是否全黑（服务会话常见）
$size = (Get-Item -LiteralPath $path).Length
Write-Output "$path|bytes=$size"
