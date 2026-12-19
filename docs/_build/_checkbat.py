# -*- coding: utf-8 -*-
import io
import os

ROOT = r"C:\Users\<user>\Desktop\ai-library"

print("== 文件字节检查 ==")
for name in ("start.bat", "install.bat", "selfcheck.py", "README.md"):
    p = os.path.join(ROOT, name)
    data = open(p, "rb").read()
    bom = data[:3] == b"\xef\xbb\xbf"
    crlf = data.count(b"\r\n")
    bare_lf = data.count(b"\n") - crlf
    print("%-14s %7d bytes  BOM=%s  CRLF=%d  bare_LF=%d" % (name, len(data), bom, crlf, bare_lf))

print()
print("== start.bat ==")
print(open(os.path.join(ROOT, "start.bat"), encoding="utf-8").read())

print("== install.bat 前 40 行 ==")
with io.open(os.path.join(ROOT, "install.bat"), encoding="utf-8") as f:
    for i, line in enumerate(f):
        if i >= 40:
            break
        print(line.rstrip("\r\n"))

print()
print("== README 结构 ==")
lines = open(os.path.join(ROOT, "README.md"), encoding="utf-8").read().splitlines()
print("总行数:", len(lines))
for i, line in enumerate(lines, 1):
    if line.startswith("## ") or line.startswith("### "):
        print("%5d  %s" % (i, line))
