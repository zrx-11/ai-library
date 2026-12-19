# -*- coding: utf-8 -*-
import io
import os
import re

BASE = r"C:\Users\<user>\Desktop\1\11"

FILES = [
    ("总入口", "index.html"),
    ("什么是数学", r"01-什么是数学\what-is-mathematics学习伴侣.html"),
    ("数学手册", r"02-数学手册\bronstein-handbook学习伴侣.html"),
    ("普林斯顿数学指南", r"03-普林斯顿数学指南\princeton-guide学习伴侣.html"),
]

for label, rel in FILES:
    p = os.path.join(BASE, rel)
    if not os.path.exists(p):
        print("%-18s 缺失" % label)
        continue
    html = io.open(p, encoding="utf-8", errors="replace").read()
    size = os.path.getsize(p) / 1024
    print("%-18s %7.0f KB" % (label, size))
    print("     页面数据对象 : %s" % ("有" if "const DATA" in html or "DATA =" in html else "未见"))
    print("     诊断页       : %s" % ("有" if "__diagnosis__" in html else "无"))
    print("     深度推导折叠 : %d 处 details" % html.count("<details"))
    print("     公式标记     : %d 处 katex 类名, %d 处 $ 符号块" % (html.count("katex"), html.count("$$") // 2))
    print("     诊断倒推链接 : %d 处" % html.count("diagnosis"))
    print("     离线内联     : %s" % (re.search(r'data-offline="([^"]+)"', html).group(1) if re.search(r'data-offline="([^"]+)"', html) else "未标注（走 CDN）"))
    print("     外链          : %d 个 http 引用" % len(re.findall(r"https?://", html)))
    print()
