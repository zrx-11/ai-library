import io

BAT = r"C:\Users\<user>\Desktop\ai-library\start.bat"

content = (
"@echo off\r\n"
"chcp 65001 >nul\r\n"
"cd /d \"%~dp0\"\r\n"
"\r\n"
"if not exist \"venv\\Scripts\\python.exe\" (\r\n"
"    echo [错误] 没有找到 venv\\Scripts\\python.exe\r\n"
"    echo 请先在本目录执行：\r\n"
"    echo     python -m venv venv\r\n"
"    echo     venv\\Scripts\\pip install -r requirements.txt\r\n"
"    echo.\r\n"
"    pause\r\n"
"    exit /b 1\r\n"
")\r\n"
"\r\n"
"set AILIB_OPEN_BROWSER=1\r\n"
"title 个人书库（关闭本窗口即退出）\r\n"
"\r\n"
"echo ============================================\r\n"
"echo  个人书库启动中，浏览器稍后自动打开\r\n"
"echo  http://127.0.0.1:5000\r\n"
"echo  关闭本窗口即退出服务\r\n"
"echo ============================================\r\n"
"echo.\r\n"
"\r\n"
"\"venv\\Scripts\\python.exe\" app.py\r\n"
"\r\n"
"echo.\r\n"
"echo 服务已停止。\r\n"
"pause\r\n"
)

with io.open(BAT, "w", encoding="utf-8", newline="") as f:
    f.write(content)

print("written bytes:", len(content.encode("utf-8")))
