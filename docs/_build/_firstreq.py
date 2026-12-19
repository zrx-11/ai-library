# -*- coding: utf-8 -*-
"""测：从按下启动到端口可连、到首页真正返回，各花多久。"""
import os
import shutil
import socket
import subprocess
import tempfile
import threading
import time
import urllib.request
import zipfile

PY = r"C:\Users\<user>\Desktop\ai-library\venv\Scripts\python.exe"
ZIP = r"C:\Users\<user>\DoubaoWork\chats\2026-11-24\new-chat\ai-library-src-20261124.zip"

tmp = os.path.join(tempfile.gettempdir(), "ailib_firstreq")
if os.path.exists(tmp):
    shutil.rmtree(tmp)
os.makedirs(tmp)
with zipfile.ZipFile(ZIP) as z:
    z.extractall(tmp)

env = dict(os.environ)
env.pop("AILIB_OPEN_BROWSER", None)
t_start = time.time()
proc = subprocess.Popen([PY, "app.py"], cwd=tmp, env=env,
                        stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                        text=True, encoding="utf-8", errors="replace")

# 后台收集输出
out_lines = []
def _reader():
    for line in proc.stdout:
        out_lines.append(line.rstrip())
        print("  [app] " + line.rstrip())
threading.Thread(target=_reader, daemon=True).start()

# 等端口可连
t_listen = None
for _ in range(120):
    try:
        with socket.socket() as s:
            s.settimeout(0.3)
            if s.connect_ex(("127.0.0.1", 5000)) == 0:
                t_listen = time.time() - t_start
                break
    except Exception:
        pass
    time.sleep(0.5)
print("\n端口可连：%s" % ("%.1fs" % t_listen if t_listen else "未监听"))

opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
for i in (1, 2, 3):
    t = time.time()
    try:
        body = opener.open("http://127.0.0.1:5000/", timeout=180).read()
        print("请求 %d：%.1fs，%d 字节" % (i, time.time() - t, len(body)))
    except Exception as e:
        print("请求 %d：%.1fs 失败 %s" % (i, time.time() - t, e))

proc.kill()
try:
    proc.wait(timeout=10)
except Exception:
    pass
print("\n总耗时 %.1fs" % (time.time() - t_start))
