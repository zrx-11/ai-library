# -*- coding: utf-8 -*-
import json
import os

BASE = r"C:\Users\<user>\Desktop\1\11"
BOOKS = ["01-什么是数学", "02-数学手册", "03-普林斯顿数学指南"]

for b in BOOKS:
    p = os.path.join(BASE, b, "manifest.json")
    if not os.path.exists(p):
        print(b, "缺失")
        continue
    m = json.load(open(p, encoding="utf-8"))
    print("=" * 52)
    print(b)
    print("  顶层字段:", list(m.keys()))
    for k, v in m.items():
        if isinstance(v, list):
            print("   %-14s %d 项" % (k, len(v)))
            if v and isinstance(v[0], dict):
                print("      条目字段:", list(v[0].keys()))

    # 概念级字段检查
    concepts = m.get("concepts") or []
    if concepts:
        pr = sum(1 for c in concepts if c.get("prerequisites"))
        df = sum(1 for c in concepts if c.get("depthFragment"))
        print("  概念带 prerequisites: %d/%d" % (pr, len(concepts)))
        print("  概念带 depthFragment: %d/%d" % (df, len(concepts)))

    # 页面级
    pages = m.get("pages") or []
    if pages:
        print("  页面带 prerequisites: %d/%d" % (sum(1 for x in pages if x.get("prerequisites")), len(pages)))

    # claims
    cl = m.get("claims") or []
    print("  claims 条数: %d" % len(cl))

    q = m.get("quizzes") or m.get("quiz") or []
    print("  测验题数: %d" % (len(q) if isinstance(q, list) else 0))
