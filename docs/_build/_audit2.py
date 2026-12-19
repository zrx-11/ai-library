# -*- coding: utf-8 -*-
import os
import re

ROOT = r"C:\Users\<user>\Desktop\ai-library"

src = open(os.path.join(ROOT, "app.py"), encoding="utf-8").read()

print("== app.py 路由装饰器实际写法 ==")
for pat_name, pat in [
    ("@app.route", r"@app\.route\("),
    ("@app.get", r"@app\.get\("),
    ("@app.post", r"@app\.post\("),
    ("@app.put", r"@app\.put\("),
    ("@app.delete", r"@app\.delete\("),
    ("add_url_rule", r"add_url_rule\("),
    ("Blueprint", r"Blueprint\("),
]:
    print("%-14s %d" % (pat_name, len(re.findall(pat, src))))

routes = re.findall(r"@app\.(?:route|get|post|put|delete)\(\s*[\"']([^\"']+)[\"']", src)
print("\n路由路径共 %d 条：" % len(routes))
for i, r in enumerate(routes, 1):
    print("  %2d. %s" % (i, r))

print("\n== 报告正文敏感词扫描 ==")
rep = os.path.join(ROOT, "docs", "项目报告.md")
text = open(rep, encoding="utf-8").read()
checks = {
    "手机号": re.compile(r"1[3-9]\d{9}"),
    "身份证": re.compile(r"\d{17}[\dXx]"),
    "邮箱": re.compile(r"[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}"),
    "学号": re.compile(r"学\s*号[^\d]{0,6}(\d{6,})"),
    "姓名占位": re.compile(r"姓\s*名"),
    "API Key": re.compile(r"sk-[A-Za-z0-9]{12,}"),
}
for label, pat in checks.items():
    ms = pat.findall(text)
    print("%-8s %d 处 %s" % (label, len(ms), str(ms[:5]) if ms else ""))

print("\n== 报告首 30 行 ==")
for i, line in enumerate(text.splitlines()[:30], 1):
    print("%3d| %s" % (i, line))
