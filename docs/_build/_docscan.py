# -*- coding: utf-8 -*-
import io
import os
import re

ROOT = r"C:\Users\<user>\Desktop\ai-library"

print("== 路由 ==")
src = io.open(os.path.join(ROOT, "app.py"), encoding="utf-8").read()
routes = re.findall(r'@app\.(route|get|post|delete|put)\(([^\n]*)\)', src)
for verb, args in routes:
    print("%-6s %s" % (verb, args))
print("路由数:", len(routes))

print()
print("== 模块首行说明 ==")
for f in sorted(os.listdir(ROOT)):
    if not f.endswith(".py"):
        continue
    if f.startswith("_"):
        continue
    head = io.open(os.path.join(ROOT, f), encoding="utf-8").read()[:400]
    doc = ""
    m = re.search(r'"""(.*?)"""', head, re.S)
    if m:
        doc = " ".join(m.group(1).strip().split())
    lines = len(io.open(os.path.join(ROOT, f), encoding="utf-8").read().splitlines())
    print("%-14s %4d 行  %s" % (f, lines, doc[:110]))

print()
print("== db.py 建表 ==")
db = io.open(os.path.join(ROOT, "db.py"), encoding="utf-8").read()
for m in re.finditer(r"CREATE TABLE IF NOT EXISTS (\w+)\((.*?)\);", db, re.S):
    name = m.group(1)
    cols = [c.strip().split()[0] for c in m.group(2).split(",") if c.strip()]
    print("%-16s %d 列: %s" % (name, len(cols), ", ".join(cols)))

print()
print("== data 目录 ==")
d = os.path.join(ROOT, "data")
if os.path.isdir(d):
    for name in sorted(os.listdir(d)):
        p = os.path.join(d, name)
        if os.path.isdir(p):
            n = len(os.listdir(p))
            size = sum(os.path.getsize(os.path.join(p, x)) for x in os.listdir(p) if os.path.isfile(os.path.join(p, x)))
            print("  %-14s 目录 %5d 项 %8.1f MB" % (name, n, size / 1048576.0))
        else:
            print("  %-14s %8.1f KB" % (name, os.path.getsize(p) / 1024.0))

print()
print("== docs 目录 ==")
dd = os.path.join(ROOT, "docs")
for name in sorted(os.listdir(dd)):
    p = os.path.join(dd, name)
    if os.path.isdir(p):
        print("  %s/  (%d 项)" % (name, len(os.listdir(p))))
    else:
        print("  %-20s %8.1f KB" % (name, os.path.getsize(p) / 1024.0))

print()
print("== 报告章节 ==")
rep = io.open(os.path.join(dd, "项目报告.md"), encoding="utf-8").read()
print("字符:", len(rep), " 行:", len(rep.splitlines()))
for line in rep.splitlines():
    if line.startswith("## "):
        print(" ", line)
