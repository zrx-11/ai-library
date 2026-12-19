# -*- coding: utf-8 -*-
"""打交付包：源码 + 脚本 + 模板 + 静态 + 文档。排除个人数据与构建产物。"""
import os
import zipfile

ROOT = r"C:\Users\<user>\Desktop\ai-library"
OUT_DIR = r"C:\Users\<user>\DoubaoWork\chats\2026-11-24\new-chat"
OUT = os.path.join(OUT_DIR, "ai-library-src-20261124.zip")

FILES = [
    "app.py", "db.py", "books.py", "links.py", "weread.py", "fanqie.py",
    "problems.py", "agent.py", "agent_dt.py", "selfcheck.py",
    "start.bat", "install.bat", "build.spec",
    "requirements.txt", "README.md", "LICENSE", ".gitignore", "DEEPTUTOR_SETUP.md",
]

DIRS = ["templates", "static"]
SKIP_NAMES = {"__pycache__", ".DS_Store", "Thumbs.db", "Desktop.ini"}
SKIP_FILES = {"_dl.py"}
SKIP_EXT = {".pyc", ".pyo", ".tmp"}

os.makedirs(OUT_DIR, exist_ok=True)
count = 0
total = 0

with zipfile.ZipFile(OUT, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as z:
    for name in FILES:
        p = os.path.join(ROOT, name)
        if not os.path.exists(p):
            print("跳过（不存在）：" + name)
            continue
        z.write(p, name)
        count += 1
        total += os.path.getsize(p)

    for d in DIRS:
        base = os.path.join(ROOT, d)
        for dirpath, dirnames, filenames in os.walk(base):
            dirnames[:] = [x for x in dirnames if x not in SKIP_NAMES]
            for f in filenames:
                if f in SKIP_FILES or os.path.splitext(f)[1].lower() in SKIP_EXT:
                    continue
                full = os.path.join(dirpath, f)
                rel = os.path.relpath(full, ROOT).replace("\\", "/")
                z.write(full, rel)
                count += 1
                total += os.path.getsize(full)

    for rel in ["docs/项目报告.md"]:
        p = os.path.join(ROOT, rel.replace("/", "\\"))
        if os.path.exists(p):
            z.write(p, rel)
            count += 1
            total += os.path.getsize(p)

    graph = os.path.join(ROOT, "docs", "graph")
    for f in sorted(os.listdir(graph)):
        if f in SKIP_NAMES:
            continue
        full = os.path.join(graph, f)
        if os.path.isfile(full):
            z.write(full, "docs/graph/" + f)
            count += 1
            total += os.path.getsize(full)

print("打包完成：%s" % OUT)
print("文件数 %d，原始合计 %.2f MB，压缩后 %.2f MB" % (
    count, total / 1024 / 1024, os.path.getsize(OUT) / 1024 / 1024))

print("\n== 包内清单 ==")
with zipfile.ZipFile(OUT) as z:
    for info in z.infolist():
        print("%9d  %s" % (info.file_size, info.filename))
