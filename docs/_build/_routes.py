# -*- coding: utf-8 -*-
import io
import re

src = io.open(r"C:\Users\<user>\Desktop\ai-library\app.py", encoding="utf-8").read().splitlines()

rows = []
pending = None
for i, line in enumerate(src, 1):
    m = re.match(r'\s*@app\.(get|post|put|delete)\(\s*["\']([^"\']+)["\']', line)
    if m:
        pending = (m.group(1).upper(), m.group(2), i)
        continue
    if pending:
        fm = re.match(r"\s*def\s+(\w+)", line)
        if fm:
            rows.append((pending[0], pending[1], fm.group(1), pending[2]))
            pending = None

print("共 %d 条路由\n" % len(rows))
print("%-5s %-38s %-24s %s" % ("方法", "路径", "函数", "行"))
for r in rows:
    print("%-5s %-38s %-24s %d" % r)
