# -*- coding: utf-8 -*-
"""项目体检：语法、规模、敏感信息、可交付内容盘点。"""
import os
import py_compile
import re
import sys

ROOT = r"C:\Users\<user>\Desktop\ai-library"

PY_FILES = [
    "app.py", "db.py", "books.py", "links.py", "weread.py", "fanqie.py",
    "problems.py", "agent.py", "agent_dt.py", "selfcheck.py",
]

PATTERNS = [
    ("API_KEY", re.compile(r"sk-[A-Za-z0-9]{12,}")),
    ("KEY_ASSIGN", re.compile(r"(?i)(api[_-]?key|cookie|password|passwd|secret|access[_-]?token|Authorization)\s*[=:]\s*['\"][^'\"]{6,}")),
    ("BEARER", re.compile(r"Bearer\s+[A-Za-z0-9._\-]{10,}")),
    ("PHONE", re.compile(r"[^0-9]1[3-9]\d{9}[^0-9]")),
    ("IDCARD", re.compile(r"\b\d{17}[\dXx]\b")),
    ("EMAIL", re.compile(r"[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}")),
]

print("== 1. 语法编译 ==")
for name in PY_FILES:
    p = os.path.join(ROOT, name)
    try:
        py_compile.compile(p, doraise=True, cfile=os.path.join(os.environ.get("TEMP", "."), name + "c"))
        print("OK   " + name)
    except Exception as e:
        print("FAIL " + name + " -> " + str(e))

print()
print("== 2. 规模 ==")
total = 0
for name in PY_FILES:
    p = os.path.join(ROOT, name)
    with open(p, encoding="utf-8") as f:
        n = sum(1 for _ in f)
    total += n
    print("%-14s %5d 行" % (name, n))
print("Python 合计 %d 行" % total)

for rel in ("templates/index.html", "templates/reader.html"):
    p = os.path.join(ROOT, rel)
    with open(p, encoding="utf-8") as f:
        n = sum(1 for _ in f)
    print("%-22s %5d 行  %.1f KB" % (rel, n, os.path.getsize(p) / 1024))

print()
print("== 3. 路由数 ==")
with open(os.path.join(ROOT, "app.py"), encoding="utf-8") as f:
    src = f.read()
routes = re.findall(r"@app\.route\(", src)
print("app.py @app.route 共 %d 处" % len(routes))

print()
print("== 4. 敏感信息扫描（源码 + 脚本 + 文档）==")
targets = []
for name in PY_FILES:
    targets.append(name)
targets += ["start.bat", "install.bat", "build.spec", "requirements.txt", "README.md", "DEEPTUTOR_SETUP.md", ".gitignore"]

hits = 0
for name in targets:
    p = os.path.join(ROOT, name)
    if not os.path.exists(p):
        continue
    with open(p, encoding="utf-8", errors="replace") as f:
        lines = f.readlines()
    for i, line in enumerate(lines, 1):
        for label, pat in PATTERNS:
            if pat.search(line):
                print("%s:%d [%s] %s" % (name, i, label, line.strip()[:110]))
                hits += 1
print("命中 %d 条（需逐条确认是否真实泄露）" % hits)

print()
print("== 5. docs 目录 ==")
docs = os.path.join(ROOT, "docs")
for dirpath, dirnames, filenames in os.walk(docs):
    dirnames[:] = [d for d in dirnames if d not in ("__pycache__",)]
    rel = os.path.relpath(dirpath, ROOT)
    files = sorted(filenames)
    if len(files) > 12:
        print("%-28s %d 个文件，共 %.1f KB" % (rel, len(files), sum(os.path.getsize(os.path.join(dirpath, f)) for f in files) / 1024))
    else:
        for f in files:
            print("%-28s %8.1f KB  %s" % (rel, os.path.getsize(os.path.join(dirpath, f)) / 1024, f))

print()
print("== 6. data 目录（不进交付包）==")
data = os.path.join(ROOT, "data")
for d in sorted(os.listdir(data)):
    p = os.path.join(data, d)
    if os.path.isdir(p):
        n = sum(len(fs) for _, _, fs in os.walk(p))
        sz = sum(os.path.getsize(os.path.join(dp, f)) for dp, _, fs in os.walk(p) for f in fs)
        print("%-14s %5d 个文件  %8.1f MB" % (d, n, sz / 1024 / 1024))
    else:
        print("%-14s %8.1f MB" % (d, os.path.getsize(p) / 1024 / 1024))
