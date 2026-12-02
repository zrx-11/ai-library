"""E11 版本组：同一本书的多个副本 / 多语言版本 / 多版次，按书级向量余弦聚类。

E8 抓"内容完全相同但书名不同"，E9 抓"块级完全重复"，两者都依赖块级指纹。
剩下的一类块边界或排版不同、指纹对不上，语义上却是同一本书：

  - 周志华《机器学习》两份 PDF（884 / 914 块，OCR 与目录页不同）
  - hello-algo 的 13 个语言版本（讲解相同、代码不同）
  - 《Python 程序设计基础》第 4 版 / 第 5 版

做法：每本书取块向量的均值并归一化，两两余弦；cos >= 0.98 且块数比 <= 4 视为同组。
块数比这一条用来挡掉"教材 vs 习题解答"这类同主题不同书（305 vs 2206 块）。

产物：data/book_versions.json
"""
import io
import json
import time
from collections import defaultdict

import numpy as np

from . import config

COS_TH = 0.98
RATIO_TH = 4.0
OUT = config.DATA / "book_versions.json"


def book_means():
    meta = [json.loads(l) for l in io.open(config.INDEX_V2 / "meta.jsonl", encoding="utf-8")]
    vec = np.load(config.INDEX_V2 / "dense.npy", mmap_mode="r")
    drop = set()
    man = config.DATA / "dedup_manifest.json"
    if man.exists():
        drop = set(json.load(io.open(man, encoding="utf-8")).get("drop_books", []))
    books = sorted({m["book"] for m in meta
                    if m.get("type") == "book" and m.get("book") and m["book"] not in drop})
    idx = {b: i for i, b in enumerate(books)}
    acc = np.zeros((len(books), vec.shape[1]), dtype=np.float64)
    cnt = np.zeros(len(books), dtype=np.int64)
    B = 20000
    for s in range(0, len(meta), B):
        chunk = np.asarray(vec[s:s + B], dtype=np.float32)
        chunk = chunk / (np.linalg.norm(chunk, axis=1, keepdims=True) + 1e-9)
        for k in range(chunk.shape[0]):
            m = meta[s + k]
            if m.get("type") != "book" or not m.get("book"):
                continue
            b = m["book"]
            if b not in idx:
                continue
            acc[idx[b]] += chunk[k]
            cnt[idx[b]] += 1
    mean = acc / np.maximum(cnt, 1)[:, None]
    mean /= (np.linalg.norm(mean, axis=1, keepdims=True) + 1e-9)
    return books, mean, cnt


def main():
    t0 = time.time()
    books, mean, cnt = book_means()
    n = len(books)
    sim = mean @ mean.T
    np.fill_diagonal(sim, -1)

    edges = []
    for i in range(n):
        for j in range(i + 1, n):
            c = float(sim[i, j])
            if c < COS_TH:
                continue
            ratio = max(cnt[i], cnt[j]) / max(1, min(cnt[i], cnt[j]))
            if ratio > RATIO_TH:
                continue
            edges.append((c, books[i], books[j]))
    edges.sort(key=lambda x: -x[0])

    par = {}

    def find(x):
        while par.setdefault(x, x) != x:
            par[x] = par[par[x]]
            x = par[x]
        return x

    def union(a, b):
        ra, rb = find(a), find(b)
        if ra != rb:
            par[ra] = rb

    for _, a, b in edges:
        union(a, b)
    cmp = defaultdict(list)
    for b in books:
        if b in par:
            cmp[find(b)].append(b)

    groups = []
    for gid, (_, members) in enumerate(sorted(cmp.items(), key=lambda kv: -len(kv[1])), 1):
        members = sorted(members, key=lambda m: -int(cnt[books.index(m)]))
        rep = members[0]
        cmin = min(c for c, a, b in edges if a in members and b in members)
        groups.append({"group": gid, "rep": rep, "members": members,
                       "blocks": {m: int(cnt[books.index(m)]) for m in members},
                       "cos_min": round(cmin, 4)})
    json.dump({"cos_th": COS_TH, "ratio_th": RATIO_TH, "n_books": n,
               "n_groups": len(groups), "n_members": sum(len(g["members"]) for g in groups),
               "groups": groups},
              io.open(OUT, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    print("[done] books=%d edges=%d groups=%d members=%d %.1fs"
          % (n, len(edges), len(groups), sum(len(g["members"]) for g in groups),
             time.time() - t0), flush=True)
    for g in groups:
        print("  G%d cos>=%.3f n=%d rep=%s" % (g["group"], g["cos_min"], len(g["members"]), g["rep"][:40]))
        for m in g["members"][:4]:
            print("      %5d  %s" % (g["blocks"][m], m[:56]))


if __name__ == "__main__":
    main()