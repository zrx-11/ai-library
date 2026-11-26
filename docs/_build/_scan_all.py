# -*- coding: utf-8 -*-
"""扫描 zrx-11 名下知枢站点的规模：章 / 概念 / 题 / 卡 / 术语。"""
import re
import urllib.request
from urllib.parse import quote

REPOS = [
    "hello-ai-zhishu", "ai-enlighten", "ai-ml-dl-rl-enlighten", "ai-architecture-handbook",
    "advanced-math-zhishu", "math-physical-methods", "math-basics-enlighten", "math-analysis",
    "analysis-handbook", "math-modeling-handbook", "math-competition-derivation",
    "gaokao-math", "kaoyan-math-66000", "exam-solver", "additive-combinatorics-enlighten",
    "discrete-geometry-enlighten", "combinatorial-optimization-game-theory", "probability-statistics",
    "complex-analysis-visual", "odes-from-scratch", "ode-enlighten", "ODE",
    "chem-zhishu", "food-zhishu", "shanghai-chem-lab",
    "algorithm-enlighten", "taocp-enlighten", "cpu-enlighten", "first-push-enlighten",
    "agentic-design-patterns-handbook", "economics-principles-handbook",
    "sudoku-zhishu", "llm-model-catalog", "alpoge-remark-book", "transformer",
    "neural-net-zero", "mathmap", "MATH", "SVM", "MATLAB", "C-true", "C-",
    "bws-bilingual-reader", "AI-Study-Notes", "AI-courses", "show", "ai-history-site",
    "ACM-XCPC-Notes", "CourseVault-OfflineCourseMap", "meeting-129600years", "pages-index",
]

opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))

PATS = {
    "章": re.compile(r"(\d+)\s*章"),
    "概念": re.compile(r"(\d+)\s*(?:个)?概念"),
    "题": re.compile(r"(\d+)\s*(?:道)?(?:测验|自测题|题目|题)"),
    "卡": re.compile(r"(\d+)\s*张\s*(?:抽认)?卡"),
    "术语": re.compile(r"(\d+)\s*条?\s*术语"),
}


def fetch(url):
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
        return opener.open(req, timeout=20).read().decode("utf-8", "replace")
    except Exception:
        return None


print("%-32s %5s %5s %5s %5s %6s  %s" % ("repo", "章", "概念", "题", "卡", "术语", "来源"))
print("-" * 96)

totals = {"章": 0, "概念": 0, "题": 0, "卡": 0, "术语": 0}
found = 0

for repo in REPOS:
    text = None
    src = ""
    for f in ("交付说明.md", "README.md", "index.md"):
        text = fetch("https://raw.githubusercontent.com/zrx-11/%s/main/%s" % (repo, quote(f)))
        if text and len(text) > 200:
            src = f
            break
        text = None
    if not text:
        print("%-32s %s" % (repo, "无说明文件"))
        continue

    found += 1
    vals = {}
    for k, pat in PATS.items():
        m = pat.search(text)
        vals[k] = int(m.group(1)) if m else 0
        totals[k] += vals[k]

    print("%-32s %5d %5d %5d %5d %6d  %s" % (
        repo, vals["章"], vals["概念"], vals["题"], vals["卡"], vals["术语"], src))

print("-" * 96)
print("%-32s %5d %5d %5d %5d %6d" % ("合计（%d 个站有说明）" % found,
                                    totals["章"], totals["概念"], totals["题"],
                                    totals["卡"], totals["术语"]))
