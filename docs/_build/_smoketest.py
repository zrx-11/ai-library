# -*- coding: utf-8 -*-
"""交付包冒烟测试：解压到干净目录，用 venv 解释器跑自检 + 启动 + 请求首页。"""
import os
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.request
import zipfile

ZIP = r"C:\Users\<user>\DoubaoWork\chats\2026-11-24\new-chat\ai-library-src-20261124.zip"
PY = r"C:\Users\<user>\Desktop\ai-library\venv\Scripts\python.exe"

tmp = os.path.join(tempfile.gettempdir(), "ailib_pack_test")
if os.path.exists(tmp):
    shutil.rmtree(tmp)
os.makedirs(tmp)

print("== 解压到 %s ==" % tmp)
with zipfile.ZipFile(ZIP) as z:
    z.extractall(tmp)
print("解压完成，文件数 %d" % len(os.listdir(tmp)))

print("\n== 干净目录自检 ==")
r = subprocess.run([PY, "selfcheck.py"], cwd=tmp, capture_output=True,
                   text=True, encoding="utf-8", errors="replace", timeout=60)
print(r.stdout)
print("返回码 %d" % r.returncode)

print("\n== 启动 app.py ==")
env = dict(os.environ)
env.pop("AILIB_OPEN_BROWSER", None)
proc = subprocess.Popen([PY, "app.py"], cwd=tmp, env=env,
                        stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
                        encoding="utf-8", errors="replace")

opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
ok = False
t0 = time.time()
for i in range(60):
    if proc.poll() is not None:
        print("进程提前退出，输出：")
        print(proc.stdout.read())
        break
    try:
        body = opener.open("http://127.0.0.1:5000/", timeout=10).read()
        print("第 %d 次请求成功：%.1fs 返回 %d 字节" % (i + 1, time.time() - t0, len(body)))
        ok = True
        break
    except Exception as e:
        time.sleep(1)

if not ok:
    print("请求未成功")
    if proc.poll() is not None:
        print(proc.stdout.read())

# 再请求一次 API，确认路由表工作
try:
    body = opener.open("http://127.0.0.1:5000/api/categories", timeout=10).read()
    print("API /api/categories 返回 %s" % body[:120].decode("utf-8", "replace"))
except Exception as e:
    print("API 请求失败：%s" % e)

proc.kill()
try:
    proc.wait(timeout=10)
except Exception:
    pass
print("\n进程已结束，退出码 %s" % proc.returncode)
print("测试目录保留：%s" % tmp)
